import fcntl
import hashlib
import json
import os
import shlex
import re
import signal
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

import pace
import prstate
import subs
from claim import state_root
from identities import OWNER, as_conversation, owner_hash, remember_worker, worker_conversation
from leases import lease_status, write_owner

HERE = Path(__file__).resolve().parent
LEDGER = os.environ.get("LEDGER_DIR") or "."
REASON = os.environ.get("REASON_NETWORK") or str(Path.home() / ".reason/bin/reason-network")


def minutes(name, default):
    return int(os.environ.get(name) or default) * 60


SILENT_S = minutes("COS_SILENT_MIN", 90)
STALLED_S = minutes("COS_STALLED_MIN", 120)
WAIT_S = minutes("COS_HUMAN_WAIT_MIN", 60)
# shortcut: a ledger's wakes.jsonl is pruned only at the end of a cycle that runs for it, so an
# idle ledger (which --once --all skips) keeps its old lines, at most WAKES_MAX_LINES; prune
# the skipped ledgers in the --all loop if idle ledgers matter.
WAKES_KEPT_S = 90 * 24 * 3600
WAKES_MAX_LINES = 20000
HUNG_S = minutes("COS_HUNG_MIN", 30)
STALE_S = minutes("COS_WAKE_STALE_MIN", 120)
PANE_READ_S = 10
RESUME_TEXT = ('Your pane ended and cos-heartbeat reopened this conversation. Check your worktree, your PR '
               '(cos pr "$LEDGER_AS") and ledger show "$LEDGER_AS", then carry on.')


NUDGE_TEXT = ('cos-heartbeat: your PR is ready to merge and your task has no lesson: line, though it was woken. '
              'Record one per correction you took (a review thread, a red CI run, an overruled assumption, a '
              'blocked command) now: ledger say "$LEDGER_AS" "lesson: <what was wrong> -> <what was right>; '
              '<link or file:line>". The merge closes you.')
HUMAN_MERGED_S = 600
WHO_HOLD = 3


def human_merged(s):
    at = prstate.epoch(s.get("merged_at") or "")
    return (s.get("state") == "MERGED" and bool(s.get("merged_by")) and s.get("merged_by") == s.get("viewer")
            and at is not None and time.time() - at < HUMAN_MERGED_S)


CHASE_TEXT = (f"cos-heartbeat: no ledger event from you for {SILENT_S // 60} minutes. Record where you are with "
              'ledger say "$LEDGER_AS" "<status>"; do not answer this message.')


def run(*command, env=None, timeout=None):
    try:
        done = subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env,
                              timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, "", str(exc)
    return done.returncode == 0, done.stdout, done.stderr


GIT_S = 30


def git(where, *args):
    return run("git", "-C", where, *args, env=dict(os.environ, GIT_TERMINAL_PROMPT="0"), timeout=GIT_S)


def main_checkout(where):
    ok, out, _ = git(where, "rev-parse", "--path-format=absolute", "--git-common-dir") if where else (False, "", "")
    return str(Path(out.strip()).parent) if ok and out.strip() else None


def fast_forward(repo):
    """Fast-forwards repo's main checkout to origin's default branch; returns why not, or ''."""
    root = main_checkout(repo)
    if root is None:
        return f"root {repo} left alone: not a git checkout"
    ok, out, _ = git(root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    base = out.strip()[len("origin/"):] if ok and out.startswith("origin/") else "main"
    on = git(root, "symbolic-ref", "--quiet", "--short", "HEAD")[1].strip()
    if on != base:
        return f"root {root} left alone: on {on or 'a detached HEAD'}, not {base}"
    ok, out, _ = git(root, "status", "--porcelain", "--untracked-files=no")
    if not ok or out.strip():
        return f"root {root} left alone: it has tracked changes"
    ok, _, err = git(root, "fetch", "--quiet", "origin", base)
    if not ok:
        return f"root {root} left alone: git fetch origin {base} failed: {(err.strip().splitlines() or ['?'])[-1][:200]}"
    if not git(root, "merge-base", "--is-ancestor", "HEAD", f"origin/{base}")[0]:
        return f"root {root} left alone: {base} has diverged from origin/{base}"
    ok, _, err = git(root, "merge", "--ff-only", "--no-overwrite-ignore", "--quiet", f"origin/{base}")
    return "" if ok else f"root {root} left alone: git merge --ff-only failed: {(err.strip().splitlines() or ['?'])[-1][:200]}"


def refresh_includes(t, live):
    """Reruns wt-impl for the lead's worktree, which recopies the root's updated include files."""
    f = t.get("fields") or {}
    wt, branch = f.get("worktree") or "", f.get("branch") or ""
    if not (wt and branch and Path(wt).is_dir()):
        return
    root = main_checkout(wt)
    if root is None:
        return
    # A rerun fast-forwards the worktree to origin/<branch>, so a live lead is refreshed only
    # when that moves nothing: no uncommitted change and HEAD at origin/<branch> as last fetched.
    # shortcut: a push to origin between this check and wt-impl's own fetch still fast-forwards
    # a clean live worktree; drop the check when wt-impl gets an include-only mode.
    if live:
        ok, out, _ = git(wt, "status", "--porcelain")
        if not ok or out.strip():
            return
        heads = [git(wt, "rev-parse", "--verify", "-q", ref) for ref in ("HEAD", f"refs/remotes/origin/{branch}")]
        if not all(ok for ok, _, _ in heads) or heads[0][1] != heads[1][1]:
            return
    try:
        done = subprocess.run(["wt-impl", branch], cwd=root, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=120)
        err = "" if done.returncode == 0 else done.stderr.strip()[-300:] or f"exit {done.returncode}"
    except (OSError, subprocess.TimeoutExpired) as exc:
        err = str(exc)
    if err:
        print(f"cos-heartbeat: {t.get('id')}: wt-impl {branch} failed in {root}: {err}", file=sys.stderr)


def read_json(check, *command, env=None, timeout=None):
    ok, out, _ = run(*command, env=env, timeout=timeout)
    try:
        data = json.loads(out) if ok else None
    except ValueError:
        return None
    return data if data is not None and check(data) else None


def read_board(env=None):
    return read_json(lambda b: isinstance(b, dict) and isinstance(b.get("tasks"), list),
                     "ledger", "board", "--all", "--json", env=env)


def read_directory_cache(ledger):
    try:
        return prstate.directory_cache(ledger)
    except (OSError, ValueError) as exc:
        print(f"cos-heartbeat: {ledger}: cannot read directory PR cache: {exc}", file=sys.stderr)
        return None


def active_urls(board):
    return [t["fields"]["pr"] for t in board["tasks"]
            if t.get("state") not in ("done", "dropped") and (t.get("fields") or {}).get("pr")]


def since(iso):
    at = prstate.epoch(iso)
    if at is None:
        raise ValueError(f"not a timestamp: {iso!r}")
    return time.time() - at


def live_workers(env=None):
    data = read_json(lambda d: isinstance(d, dict) and isinstance(d.get("workers"), list),
                     "rex-agents", "status", "--all", env=env)
    if data is None:
        return None
    return [{"name": str(w.get("name")), "owner": str(w.get("owner")), "session": str(w.get("session") or ""),
             "block": str(w.get("block") or "")} for w in data["workers"] if isinstance(w, dict)]


def pane_records(w, env=None):
    # shortcut: calls rex directly; switch when rex-agents status prints the state.
    if not (w.get("session") and w.get("block")):
        return None
    data = read_json(lambda d: isinstance(d, dict) and isinstance(d.get("records"), list) and all(
                         isinstance(r, dict) and isinstance(r.get("state"), str)
                         and isinstance(r.get("id", ""), str)
                         and prstate.epoch(r.get("updated_at")) is not None for r in d["records"]),
                     "rex", "--autostart=false", "block", "call", "-s", w["session"], "-b", w["block"],
                     "program_status", env=env, timeout=PANE_READ_S)
    return None if data is None else data["records"]


def root(records):
    return next((r for r in records if isinstance(r, dict) and not r.get("id")), {})


def classify(records):
    state = root(records).get("state")
    if state == "blocked":
        return "waiting_input"
    if state == "working":
        newest = max(prstate.epoch(r["updated_at"]) for r in records)
        return "hung" if time.time() - newest >= HUNG_S else "working"
    return {"done": "idle", "idle": "idle", "error": "error"}.get(state, "unknown")


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def resume_hint(t):
    f = t.get("fields") or {}
    kind, conv = OWNER.fullmatch(f.get("owner") or "").groups()
    resume = f"codex resume {conv}" if kind == "codex" else f"claude --resume {conv}"
    return f"cd {shlex.quote(f['cwd']) if f.get('cwd') else '~'} && {resume}"


def open_rows(board):
    tasks = board["tasks"]
    is_open = lambda t: t.get("state") not in ("done", "dropped")

    def wait_state(t, seen):
        w = (t.get("fields") or {}).get("wait_for") or ""
        if not w:
            return "none"
        if t.get("state") != "blocked" or w in seen:
            return "invalid"
        d = next((x for x in tasks if x.get("id") == w), None)
        if d is None or d.get("state") == "dropped":
            return "invalid"
        if d.get("state") == "done":
            return "ready"
        return "invalid" if wait_state(d, seen + [w]) == "invalid" else "waiting"

    rows = []
    for t in filter(is_open, tasks):
        f = t.get("fields") or {}
        a = f.get("after") or ""
        after = a if any(x.get("id") == a and is_open(x) for x in tasks) else "-"
        rows.append([t, after, f.get("wait_for") or "-", wait_state(t, [t.get("id")])])
    return rows


READ_FAILED = object()


def as_reason(conv):
    env = {k: os.environ[k] for k in ("PATH", "HOME", "REASON_NETWORK_HOME") if k in os.environ}
    return as_conversation(conv, env)


def conversation_address(conv, timeout=None):
    who = read_json(lambda d: isinstance(d, dict) and isinstance(d.get("sessions"), list),
                    REASON, "who", "--json", env=as_reason(conv), timeout=timeout)
    if who is None:
        return READ_FAILED
    live = [x for x in who["sessions"] if x.get("is_me") and x.get("status") != "offline"]
    return max(reversed(live), key=lambda s: s.get("since") or 0).get("address") if live else None


def complete_outcome(r):
    def num(x):
        return isinstance(x, (int, float)) and not isinstance(x, bool)
    return (isinstance(r, dict) and num(r.get("v")) and r["v"] == 1 and r.get("kind") == "outcome"
            and all(isinstance(r.get(k), str) for k in ("wake", "at", "state", "sha"))
            and num(r.get("after_s")) and isinstance(r.get("pushed"), bool)
            and all(isinstance(r.get(k), list) for k in ("cleared", "still"))
            and isinstance(r.get("next", ""), str))


class Cycle:
    def __init__(self, home=None, who=None):
        home = Path(home or LEDGER)
        self.sent_path = home / "heartbeat-sent.json"
        self.wakes_path = home / "wakes.jsonl"
        self.sent = prstate.load(self.sent_path)
        self.changed = False
        self.who = who
        self.read = None
        self.directory_only = False
        self.name = Path(LEDGER).name or "cos"
        self.alerts = set()
        self.notes = {}
        self.inbox, self.live = [], []
        self.addresses = {}
        self.pane_reads = {}
        self.chief_read = None
        self.unread = set()
        self.vanished = set()

    def was(self, key):
        v = self.sent.get(key)
        return "" if v is None or v is False else str(v)

    def resumed(self, task, owner):
        return self.was(f"resume:{task}") in ("1", owner) and bool(owner)

    def mark(self, key, value):
        if self.sent.get(key) != str(value):
            self.sent[key] = str(value)
            self.changed = True

    def save_mark(self, key, value):
        self.mark(key, value)
        self.save()

    def new_wake(self, pr, key, s):
        return self.was(f"{pr}:wake") not in (key, s.get("wake_key"))

    def woke(self, pr, key, t, s, via, to=None):
        now = int(time.time())
        if self.new_wake(pr, key, s):
            wake = digest(f"{pr} {key} {time.time()}")
            ok = self.log_wake({
                "v": 1, "kind": "wake", "id": wake, "at": prstate.now_iso(), "task": t["id"],
                "lead": t.get("lead") or t["id"], "owner": (t.get("fields") or {}).get("owner") or "",
                "conv": t.get("conv"), "via": via, "pr": pr, "number": s["number"], "sha": s["sha"],
                "flags": s["flags"], "failed": [c["name"] for c in s["checks"]["failed"]],
                "threads": len(s["threads"]), **({"to": to} if to else {})})
            self.observe(pr, s, replaced=True, next_id=wake if ok else None)
            self.mark(f"{pr}:wake-open", f"{wake} {now}" if ok else "")
            self.mark(f"{pr}:woken-at", now)
        self.mark(f"{pr}:wake", key)

    def observe(self, pr, s, replaced=False, next_id=None):
        # shortcut: times are accurate to one cycle (330 s), and cleared means no longer
        # flagged, not fixed; read the PR between cycles if a reader needs either.
        wake, _, at = self.was(f"{pr}:wake-open").partition(" ")
        if not s or not wake:
            return
        key = self.was(f"{pr}:wake").split("/")
        if len(key) < 2 or not at.isdigit():
            self.mark(f"{pr}:wake-open", "")
            return
        sha, flags = key[0], key[1].split("+")
        if not replaced and (s["sha"], s["flags"], s["state"]) == (sha, flags, "OPEN"):
            return
        line = {"v": 1, "kind": "outcome", "wake": wake, "at": prstate.now_iso(),
                "after_s": int(time.time()) - int(at), "state": s["state"], "sha": s["sha"],
                "pushed": s["sha"] != sha, "cleared": [f for f in flags if f not in s["flags"]],
                "still": [f for f in flags if f in s["flags"]]}
        if next_id:
            line["next"] = next_id
        if self.has_outcome(wake) or self.log_wake(line):
            self.mark(f"{pr}:wake-open", "")

    def observe_all(self, pr, s):
        self.observe(pr, s)
        for k in [k for k in self.sent if k.startswith(f"{pr} ") and k.endswith(":wake-open")]:
            self.observe(k[:-len(":wake-open")], s)

    def has_outcome(self, wake):
        try:
            with open(self.wakes_path, "rb") as fh:
                for line in fh:
                    if not line.endswith(b"\n") or wake.encode() not in line:
                        continue
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if complete_outcome(r) and r["wake"] == wake:
                        return True
        except OSError:
            pass
        return False

    def log_wake(self, record):
        try:
            with open(self.wakes_path, "a+b") as fh:
                size = fh.seek(0, os.SEEK_END)
                if size:
                    fh.seek(size - 1)
                    if fh.read(1) != b"\n":
                        fh.seek(0)
                        fh.truncate(fh.read().rfind(b"\n") + 1)
                fh.write(json.dumps(record, sort_keys=True).encode() + b"\n")
                fh.flush()
                os.fsync(fh.fileno())
        except OSError as exc:
            print(f"cos-heartbeat: cannot write {self.wakes_path}: {exc}", file=sys.stderr)
            return False
        return True

    def prune_wakes(self):
        path, cutoff = self.wakes_path, time.time() - WAKES_KEPT_S

        def fresh(line):
            try:
                at = prstate.epoch(json.loads(line).get("at"))
            except (ValueError, AttributeError):
                return False
            return at is not None and at >= cutoff

        try:
            with open(path, "rb") as fh:
                lines = fh.readlines()
            if not lines or (fresh(lines[0]) and len(lines) <= WAKES_MAX_LINES):
                return
            keep = [line for line in lines if fresh(line)][-WAKES_MAX_LINES:]
            fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".wakes.")
            try:
                with os.fdopen(fd, "wb") as f:
                    f.writelines(keep)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, path)
            except BaseException:
                os.unlink(tmp)
                raise
        except (FileNotFoundError, IsADirectoryError):
            return
        except OSError as exc:
            print(f"cos-heartbeat: cannot prune {path}: {exc}", file=sys.stderr)

    def save(self):
        if not self.changed:
            return True
        try:
            prstate.save(self.sent_path, self.sent)
        except OSError as exc:
            print(f"cos-heartbeat: cannot write {self.sent_path}: {exc}", file=sys.stderr)
            return False
        self.changed = False
        return True

    def sessions(self):
        if self.who is None:
            self.who = read_json(lambda d: isinstance(d, dict) and isinstance(d.get("sessions"), list),
                                 REASON, "who", "--json")
        # A `reason-network listen` mailbox (agent "cli") answers each message with a paid model run.
        return [x for x in self.who["sessions"] if not isinstance(x, dict) or x.get("agent") != "cli"] if self.who else None

    def notify(self, text):
        me = self.sessions() is not None and self.who.get("person")
        if not me:
            return False
        return run(REASON, "send", "--notify", me, f"{self.name} {text}")[0]

    def chief(self):
        if self.chief_read is None:
            self.chief_read = chief_address()
        return self.chief_read

    def address(self, conv):
        if conv not in self.addresses:
            self.addresses[conv] = conversation_address(conv)
        return self.addresses[conv]

    def records(self, w):
        if w["block"] not in self.pane_reads:
            self.pane_reads[w["block"]] = pane_records(w)
        return self.pane_reads[w["block"]]

    def to_lead(self, t, text):
        conv = t.get("conv")
        to = conv and self.address(conv)
        return isinstance(to, str) and bool(to) and run(REASON, "send", to, text)[0]

    def locate(self, t):
        f = t.get("fields") or {}
        owner = f.get("owner") or ""
        h = owner_hash(owner)
        if h is None:
            return "owner", []
        rows, mine = self.panes(t, h)
        if len(mine) > 1 or (rows and not mine):
            return "owner", mine
        if t["id"] in self.vanished:
            return "vanished", mine
        t["conv"] = worker_conversation(owner, t.get("lead") or t["id"])
        return ("live" if mine else "gone"), mine

    def reopen(self, t, text):
        lead, f = t.get("lead") or t["id"], t.get("fields") or {}
        refresh_includes(t, live=False)
        return run("rex-agents", "resume", "--name", lead, "--task", text, env=as_conversation(f["owner"]))[0]

    def reach(self, t, text, key):
        where = self.locate(t)[0] if self.live is not None else "unread"
        if where == "live" and self.to_lead(t, text):
            return True, "sent to its session"
        if where == "gone" and self.reopen(t, text):
            return True, "reopened with it"
        n = self.ask(t["id"], text, t.get("lead") or t["id"], key)
        return False, "no inbox item either" if n is None else f"left as inbox item #{n}, which it reads only when told"

    def on_branch(self, pr, s):
        sessions, m = self.sessions(), prstate.URL.search(pr)
        if sessions is None:
            return None
        repo = (s.get("head_repo") or (f"{m[1]}/{m[2]}" if m else "")).lower()
        return {x["address"] for x in sessions if isinstance(x, dict) and x.get("address")
                and x.get("machine") == self.who.get("machine") and x.get("status") != "offline"
                and s.get("branch") and x.get("branch") == s["branch"] and str(x.get("repo") or "").lower() == repo
                and isinstance(x.get("cwd"), str) and x["cwd"]
                and run("git", "-C", x["cwd"], "symbolic-ref", "--short", "-q", "HEAD")[1].strip() == s["branch"]}

    def tell_ended(self, pr, s, label, recipients):
        state, told = s["state"].lower(), True
        for to in sorted(x for x in recipients if isinstance(x, str) and x):
            if self.was(f"{pr}:ended-told:{to}"):
                continue
            if run(REASON, "send", to, f"cos-heartbeat: {label} {pr} {state}; nothing more comes for it. "
                                       "Carry on with what waited on it, if anything.")[0]:
                self.save_mark(f"{pr}:ended-told:{to}", 1)
            else:
                told = False
        return told

    def pop_ended(self, pr, s, label, tail=""):
        if self.was(f"{pr}:ended-popped"):
            return
        if human_merged(s) or self.notify(f"{label} {s['state'].lower()}: {pr}{tail}"):
            self.save_mark(f"{pr}:ended-popped", 1)

    def lessons(self, task):
        t = read_json(lambda d: isinstance(d, dict) and isinstance(d.get("history"), list),
                      "ledger", "show", task, "--json")
        return None if t is None else sum(1 for e in t["history"] if isinstance(e, dict) and e.get("kind") == "say"
                                          and str(e.get("text") or "").startswith("lesson:"))

    def show(self, t):
        doing = f"cos {t['id']} ({t.get('state')}): {t.get('title')}"
        ok, _, err = run(REASON, "status", doing, env=as_reason(t["conv"]))
        if not ok:
            print(f"cos-heartbeat: {t['id']}: reason-network status failed: {err.strip()}", file=sys.stderr)

    def ask(self, task, text, to, key):
        key = re.sub(r"[^A-Za-z0-9._:/@#+=-]", "-", key)[:128]
        ok, out, err = run("ledger", "ask", task, text, "--to", to, "--as", "heartbeat", "--json", "--key", key)
        try:
            item = json.loads(out) if ok else {}
            return int(item.get("n") or item.get("seq"))
        except (ValueError, TypeError, AttributeError):
            print(f"cos-heartbeat: ledger ask {task} --to {to} failed: {err.strip()}", file=sys.stderr)
            return None

    def remind(self, n):
        text = next((i.get("text") for i in self.inbox if i.get("n") == n), None)
        return text not in (None, False) and self.notify(f"#{n} waits on you: {text}")

    def due_reminders(self, t):
        return [(r["n"], r["text"]) for r in t.get("reminders") or []
                if since(r["due"]) >= 0 and not self.was(f"remind:#{r['n']}")]

    def ci_round(self, task, pr, owner, s):
        if "ci-failed" not in s["flags"]:
            return None
        m = prstate.ci_rounds(self.sent, task, pr)
        m = m if m and m.get("owner") == owner else None
        if m and m["sha"] == s["sha"]:
            return m
        failed = sorted({c["name"] for c in s["checks"]["failed"]})
        k = m["round"] + 1 if m and (set(m["failed"]) & set(failed)) - {"checks failed"} else 1
        return {"pr": pr, "owner": owner, "sha": s["sha"], "failed": failed, "round": k}

    def escalate(self, task, pr, owner, s, wake_id):
        at, sha, flags = self.was(f"{pr}:woken-at"), s["sha"][:7], "+".join(s["flags"])
        if flags and not self.new_wake(pr, wake_id, s) and at.isdigit() and time.time() - int(at) >= STALE_S:
            a = f"unresolved:{task}@{sha}"
            self.alerts.add(a)
            self.notes[a] = f"WAKE {flags} · PR #{s['number']} delivered {prstate.ago(time.time() - int(at))} ago"
        rounds = prstate.ci_rounds(self.sent, task, pr)
        if rounds and rounds.get("owner") == owner and rounds["round"] >= prstate.CI_ROUNDS_ALERT:
            a = f"ci-rounds:{task}@{rounds['sha'][:7]}"
            self.alerts.add(a)
            self.notes[a] = (f"round {rounds['round']}: {', '.join(rounds['failed'])} failed again on "
                             f"PR #{s['number']} @ {rounds['sha'][:7]}")

    def counted(self, task, ci):
        if ci:
            self.mark(f"ci-rounds:{task}", json.dumps(ci, sort_keys=True))

    def evidence(self, t, pr, s):
        task, f = t["id"], t.get("fields") or {}
        ev = f.get("evidence") or ""
        try:
            stamp = Path(f.get("worktree") or "", ev).stat().st_mtime_ns if ev else "-"
        except (OSError, TypeError):
            stamp = "-"
        key = f"{s['sha']} {ev} {stamp}"
        m = prstate.evidence(self.sent, pr)
        if not m or m["key"] != key:
            ok, out, err = run("cos", "evidence", task, timeout=60)
            lines = [line[len("cos-evidence: "):] for line in err.splitlines() if line.startswith("cos-evidence: ")][:10]
            if not ok and (not lines or re.fullmatch(rf"{re.escape(task)}: (no open task|gh pr view \S+ failed)", lines[0])):
                if self.was(f"alert:evidence:{task}"):
                    self.alerts.add(f"evidence:{task}")
                return False
            m = {"pr": pr, "key": key, "sha": s["sha"], "ok": ok, "lines": [] if ok else lines,
                 **{k: [prstate.one_line(x[len(k) + 2:]) for x in out.splitlines() if x.startswith(f"{k}: ")][:5]
                    for k in ("review", "unproven")}}
            self.save_mark(f"{pr}:evidence", json.dumps(m, sort_keys=True))
        if m["ok"]:
            return True
        a, sha = f"evidence:{task}", s["sha"][:7]
        self.alerts.add(a)
        self.notes[a] = f"PR #{s['number']} is ready but cos evidence fails at {sha}: {'; '.join(m['lines'])}"
        if self.was(f"{pr}:evidence-told") != s["sha"] and self.to_lead(t, (
                f"cos-heartbeat: PR #{s['number']} @ {sha} is ready to merge, but cos evidence fails, so the "
                "human is not told:\n" + "\n".join(m["lines"]) + '\ndo: fix .cos/evidence.json at the PR head '
                'until cos evidence "$LEDGER_AS" passes; the ready notice goes out then.')):
            self.save_mark(f"{pr}:evidence-told", s["sha"])
        return False

    def rerequest(self, task, pr, s):
        m = re.search(r"github\.com/([^/]+)/([^/]+)/pull/", pr)
        sha = s["sha"][:7]
        who = [r for r in s["rerequest"] if m and not self.was(f"{pr}:rerequested:{r}").startswith(f"{sha} ")]
        if not who:
            return
        args = [a for r in who for a in ("-f", f"reviewers[]={r}")]
        if run(str(HERE / "cos-gh"), pr, "api", "-X", "POST",
               f"repos/{m[1]}/{m[2]}/pulls/{s['number']}/requested_reviewers", *args)[0]:
            for r in who:
                self.mark(f"{pr}:rerequested:{r}", f"{sha} {int(time.time())}")
            self.save()
        else:
            self.alerts.add(f"rerequest:{task}")

    def check(self, read=None, live=None, untracked=None):
        board = read_board()
        if board is None:
            return None
        extra = []
        if untracked:
            try:
                extra = untracked.keys([board])
            except Exception:
                traceback.print_exc()
            self.who = self.who or untracked.cycle.who
        snap_path = Path(LEDGER) / "pr-state.json"
        cache = read_directory_cache(LEDGER)
        urls = active_urls(board)
        full = [*urls, *extra]
        keys = {prstate.pr_key(url) for url in urls}
        history = [url for url in prstate.directory_urls(board, cache or {}) if url not in keys]
        read = dict(read or {})
        read.update(prstate.states([url for url in full if url not in read or
                                    (read[url] is not None and "checks" not in read[url])],
                                   [url for url in history if url not in read]))
        if extra:
            self.read = read
        if cache is not None:
            try:
                prstate.observe_directory(LEDGER, cache, urls + history, read, prstate.load(snap_path))
            except (OSError, ValueError, TypeError, AttributeError) as exc:
                print(f"cos-heartbeat: {LEDGER}: cannot save directory PR observations: {exc}", file=sys.stderr)
        rows = open_rows(board)
        if not rows and not any((board.get("inbox") or {}).values()) and board.get("pr_urls"):
            self.directory_only = True
            return set()
        self.inbox = read_json(lambda d: isinstance(d, list), "ledger", "inbox", "--for", "human", "--as", "heartbeat", "--json")
        if self.inbox is None:
            return None
        self.live = live if live is not None else live_workers()
        if self.live is None or self.live is False:
            return None
        try:
            snap = prstate.refresh(snap_path, board, read)
        except OSError as exc:
            print(f"cos-heartbeat: cannot write {snap_path}: {exc}", file=sys.stderr)
            return None
        for i in self.inbox:
            try:
                if i.get("status") == "open" and i.get("to") == "human" and since(i.get("at")) >= WAIT_S:
                    self.alerts.add(f"human-wait:#{i.get('n')}")
            except ValueError as exc:
                self.bad(f"#{i.get('n')}", exc)
        self.vanished = self.gone_together(rows, snap)
        released = []
        try:
            for t, after, wait_for, wait_status in rows:
                try:
                    owner = (t.get("fields") or {}).get("owner")
                    key = owner_hash(owner)
                    if key and len(self.panes(t, key)[1]) == 1:
                        if not remember_worker(LEDGER, t):
                            print(f"cos-heartbeat: {t['id']}: could not record lead identity", file=sys.stderr)
                    if self.act(t, after, wait_for, wait_status, snap):
                        released.append(t["id"])
                except Exception as exc:
                    self.bad(t.get("id"), exc)
        finally:
            saved = self.save()
        self.prune_wakes()
        if not saved:
            self.alerts.update(f"dependency:{task}" for task in released)
        return self.alerts

    def panes(self, t, h):
        rows = [w for w in self.live if w["name"] == (t.get("lead") or t["id"])]
        return rows, [w for w in rows if w["owner"] == h]

    def gone_together(self, rows, snap):
        seen = {}
        for t, _, _, wait_status in rows:
            try:
                task, f = t.get("id"), t.get("fields") or {}
                h, s = owner_hash(f.get("owner") or ""), snap["prs"].get(task) or {}
                if (h is None or t.get("state") not in ("active", "review", "blocked")
                        or wait_status in ("waiting", "invalid") or self.resumed(task, f["owner"])
                        or (f.get("pr") and s.get("cycle") == snap["cycle"] and s.get("state") in ("MERGED", "CLOSED"))):
                    continue
                named, mine = self.panes(t, h)
                if len(mine) <= 1 and not (named and not mine):
                    seen[task] = not mine
            except Exception:
                continue
        gone = {task for task, g in seen.items() if g}
        return gone if len(gone) >= 2 and 2 * len(gone) > len(seen) else set()

    def bad(self, what, exc):
        print(f"cos-heartbeat: {what}: skipped, bad data: {exc!r}", file=sys.stderr)
        self.alerts.add(f"bad-data:{what}")

    def act(self, t, after, wait_for, wait_status, snap):
        task, lead, tstate = t["id"], t.get("lead") or t["id"], t.get("state")
        silent = tstate == "active" and since(t.get("updated")) >= SILENT_S
        f = t.get("fields") or {}
        pr, owner = f.get("pr") or "", f.get("owner") or ""
        s = (snap["prs"].get(task) or {}) if pr else {}
        updated = prstate.epoch(s.get("updated_at") or "")
        if s.get("cycle") != snap["cycle"] or updated is None:
            s = {}
            if pr:
                self.unread.add(task)
        self.observe_all(pr, s)
        state = s.get("state") or ""
        if state in ("MERGED", "CLOSED"):
            if self.was(f"ci-rounds:{task}"):
                self.mark(f"ci-rounds:{task}", "")
            held = int(self.was(f"{pr}:who-held") or 0)
            if self.sessions() is None and held < WHO_HOLD:
                self.mark(f"{pr}:who-held", held + 1)
                return False
            h = owner_hash(owner)
            mine = self.panes(t, h)[1] if h else []
            conv = worker_conversation(owner, lead) if len(mine) == 1 else None
            lead_to = self.address(conv) if conv else None
            self.tell_ended(pr, s, task, {lead_to})
            if state == "MERGED" and f.get("repo") and not self.was(f"{pr}:root"):
                self.save_mark(f"{pr}:root", fast_forward(f["repo"]) or "-")
            left = self.was(f"{pr}:root")
            left = "" if left == "-" else left
            n = self.was(f"{pr}:ended")
            if not n:
                n = self.ask("-", f"ended:{task}: {pr} {state.lower()}; the heartbeat closes its lead. "
                             + (f"{left}; fast-forward it yourself once that is settled. " if left else "")
                             + "Record its lessons, start what waited on it, then answer this item.",
                             "driver", f"{pr}:ended")
                if n is not None:
                    self.save_mark(f"{pr}:ended", n)
            chief = self.chief()[1]
            if (chief or n is None) and not self.was(f"{pr}:ended-rang"):
                line = f"ended:{task} {pr} {state.lower()}" + \
                    ("; its ledger inbox item failed" + (f"; {left}" if left else "") if n is None
                     else f" (ledger inbox #{n})")
                if not ((chief and run(REASON, "send", chief, f"cos-heartbeat {Path(LEDGER).name}: {line}")[0])
                        or self.notify(f"the chief was not rung: {line}")):
                    return False
                if n is None:
                    self.mark(f"{pr}:ended", "-")
                self.save_mark(f"{pr}:ended-rang", 1)
            ok, out, err = run("cos", "close", task)
            if ok:
                self.pop_ended(pr, s, task, f"; {out.strip()}")
                release(pr, s)
            else:
                self.alerts.add(f"close-failed:{task}")
                if isinstance(lead_to, str) and lead_to and not self.was(f"{pr}:close-told") and run(
                        REASON, "send", lead_to, f"cos-heartbeat: cos close {task} refused: "
                        f"{(err or out).strip()[:300]}. Fix what it names; the heartbeat runs it again each cycle.")[0]:
                    self.save_mark(f"{pr}:close-told", 1)
            return False
        where, mine = self.locate(t)
        blind, gone = where in ("owner", "vanished", "unread"), where == "gone"
        activity, observed = "unknown", False
        if where in ("owner", "vanished"):
            self.alerts.add(f"{where}:{task}")
        elif where == "live":
            records = self.records(mine[0])
            observed = records is not None
            activity = classify(records) if observed else "unknown"
            if t["conv"]:
                self.show(t)
        if activity == "waiting_input" or (not (gone or observed) and self.was(f"alert:waiting:{task}")):
            self.alerts.add(f"waiting:{task}")

        wake_id = f"{s.get('wake_key')}@{owner}"
        rounds = prstate.ci_rounds(self.sent, task, pr)
        if self.was(f"ci-rounds:{task}") and (not rounds or rounds.get("owner") != owner
                                              or (s.get("checks") or {}).get("rollup") == "SUCCESS"):
            self.mark(f"ci-rounds:{task}", "")

        reminders = self.due_reminders(t)

        def resume(text):
            if reminders:
                text += "\nReminders you set, now due:\n" + "\n".join(f"#{n}: {r}" for n, r in reminders)
            ok = self.reopen(t, text)
            if ok:
                for n, _ in reminders:
                    self.mark(f"remind:#{n}", 1)
            return ok
        if reminders and not gone and not blind:
            for n, text in reminders:
                if self.to_lead(t, f"cos-heartbeat: reminder #{n}: {text}"):
                    self.save_mark(f"remind:#{n}", 1)
                else:
                    self.alerts.add(f"no-worker:{task}")
        if state == "OPEN" and wait_status in ("waiting", "invalid"):
            self.escalate(task, pr, owner, s, wake_id)
        if wait_status == "waiting":
            if self.was(f"resume:{task}"):
                self.mark(f"resume:{task}", "")
            return False
        if wait_status == "invalid":
            self.alerts.add(f"dependency:{task}")
            return False
        flags = "+".join(s.get("flags") or [])
        if wait_status == "ready" and not blind:
            if gone and self.resumed(task, owner):
                self.alerts.add(f"no-worker:{task}")
                return False
            held = ("--if", f"wait_for={wait_for}", "--if", "state=blocked")
            if not run("ledger", "set", task, *held, "state=active", "wait_for=", "--as", "heartbeat")[0]:
                return False
            wake = (f"cos-heartbeat: dependency {wait_for} is done; cos-heartbeat set you active and cleared wait_for. "
                    f"Verify its result; if it does not unblock you, set state=blocked wait_for={wait_for} again.")
            # shortcut: a kill between the set and the send, or a failed re-park below, leaves
            # the lead active and untold; the silent chase reaches it. Upgrade to a pending-release mark.
            if not gone:
                refresh_includes(t, live=True)
            if not (resume(wake) if gone else self.to_lead(t, wake)):
                run("ledger", "set", task, "--if", "state=active", "--if", "wait_for=",
                    "state=blocked", f"wait_for={wait_for}", "--as", "heartbeat")
                self.alerts.add(f"no-worker:{task}")
                return False
            if gone:
                self.mark(f"resume:{task}", owner)
            if state == "OPEN" and flags:
                self.woke(pr, wake_id, t, s, "release")
            if state == "OPEN":
                self.escalate(task, pr, owner, s, wake_id)
            self.save()
            return True
        due = not blind and state == "OPEN" and bool(flags) and self.new_wake(pr, wake_id, s)
        ci = self.ci_round(task, pr, owner, s) if due else None
        if gone and tstate in ("active", "review", "blocked"):
            if self.resumed(task, owner):
                self.alerts.add(f"no-worker:{task}")
            elif resume(self.packet(s, ci) if due else RESUME_TEXT):
                self.mark(f"resume:{task}", owner)
                if due:
                    self.woke(pr, wake_id, t, s, "resume")
                    self.counted(task, ci)
                self.save()
            else:
                self.alerts.add(f"no-worker:{task}")
            due = False
        elif not gone and not blind and self.was(f"resume:{task}"):
            self.mark(f"resume:{task}", "")
        chased = self.was(f"chase:{task}")
        if not silent:
            if chased:
                self.mark(f"chase:{task}", "")
        elif gone or blind or activity in ("working", "waiting_input"):
            pass
        elif not chased:
            if self.to_lead(t, CHASE_TEXT):
                self.save_mark(f"chase:{task}", 1)
            else:
                self.alerts.add(f"silent:{task}")
        else:
            self.mark(f"chase:{task}", int(chased) + 1)
            if int(chased) >= 3:
                self.alerts.add(f"silent:{task}")
        if state != "OPEN":
            return False
        if s["rerequest"]:
            self.rerequest(task, pr, s)
        if due and not gone:
            refresh_includes(t, live=True)
            if self.to_lead(t, self.packet(s, ci)):
                self.woke(pr, wake_id, t, s, "lead")
                self.counted(task, ci)
                self.save()
            else:
                self.alerts.add(f"no-worker:{task}")
        sha = s["sha"][:7]
        self.escalate(task, pr, owner, s, wake_id)
        if s["ready"]:
            if after != "-" or not self.evidence(t, pr, s):
                pass
            elif self.was(f"{pr}:ready") != sha and not self.notify(
                    f"{task}: #{s['number']} {s['title']} {pr} is ready to merge (review {s['review']}, "
                    f"{'no checks' if s['checks']['rollup'] == 'NONE' else 'checks green'})"
                    + prstate.focus(prstate.evidence(self.sent, pr))):
                self.alerts.add(f"pr-ready:{task}")
            else:
                if self.was(f"{pr}:ready") != sha:
                    self.mark(f"{pr}:ready-said", f"due {sha}")
                    self.mark(f"{pr}:ready-told", f"due {sha}")
                self.save_mark(f"{pr}:ready", sha)
                if self.was(f"{pr}:ready-said") == f"due {sha}" and \
                        run("ledger", "say", task, f"ready: #{s['number']} @ {sha}")[0]:
                    self.save_mark(f"{pr}:ready-said", sha)
                chief = self.chief()[1]
                if chief and self.was(f"{pr}:ready-told") == f"due {sha}" and run(
                        REASON, "send", chief, f"cos-heartbeat {Path(LEDGER).name}: ready to merge, told the human: "
                                               f"{task} #{s['number']} {pr} @ {sha}")[0]:
                    self.save_mark(f"{pr}:ready-told", sha)
            if (self.was(f"{pr}:ready") == sha and self.was(f"{pr}:lessons-asked") != sha
                    and not gone and not blind and self.was(f"{pr}:wake")):
                n = self.lessons(task)
                if n is not None and (n or self.to_lead(t, NUDGE_TEXT)):
                    self.save_mark(f"{pr}:lessons-asked", sha)
        elif time.time() - updated >= STALLED_S and not flags and self.was(f"{pr}:stalled") != sha:
            if self.notify(f"PR {pr} has had no GitHub activity for {STALLED_S // 60} minutes: "
                           f"checks {s['checks']['rollup']}, review {s['review']}"):
                self.save_mark(f"{pr}:stalled", sha)
            else:
                self.alerts.add(f"stalled:{task}")
        return False

    @staticmethod
    def packet(s, ci=None):
        k = ci["round"] if ci else 0
        try:
            return prstate.packet(s, k)
        except Exception:
            return (f"WAKE {'+'.join(s['flags'])} · PR #{s['number']} @ {s['sha'][:7]}\n"
                    + (prstate.round_line(k) + "\n" if k >= 2 else "")
                    + 'do: run cos pr "$LEDGER_AS" and fix what it shows; push once, then end your turn.')


HINTS = {
    "no-worker": "resume failed or its live pane has no Reason session: rex-agents resume --name <lead> to see why",
    "silent": "the chase failed or was ignored three cycles: reach it with list_team",
    "stalled": "telling the human its PR waits on review failed: request the review",
    "rerequest": "re-requesting a reviewer failed: cos pr <lead>, then request it",
    "close-failed": "cos close refused: run it to see why",
    "pr-ready": "telling the human its PR is ready failed: tell them",
    "human-wait": "the reminder to the human failed: remind them",
    "waiting": "its pane waits on a prompt: tell the human, do not answer it; cos board shows the prompt",
    "dependency": "its wait_for is missing, dropped or cyclic: repair it",
    "bad-data": "a field it reads is malformed: ledger show it and fix the field",
    "owner": "no owner field, or its lead's pane is another conversation's or not one: ledger show it",
    "unresolved": "a WAKE it was sent is still its PR's state: read the PR (cos pr <lead>) and ledger show <lead>, "
                  "then re-brief it, take it over or tell the human",
    "ci-rounds": "the same CI check failed on 3 or more of its heads in a row: read the PR (cos pr <lead>) and "
                 "ledger show <lead>, then re-brief it, take it over or tell the human",
    "evidence": "its PR is ready but cos evidence fails at the head, so the human was not told; the lead has "
                "the failing lines: check it fixes them (cos evidence <lead>), or tell the human",
    "vanished": "over half its leads left rex-agents status --all in one cycle, so none was resumed: check REX_SERVER "
                "and Rex; if they ended, rex-agents resume --name <lead>",
}


PR_ALERTS = ("pr-ready", "stalled", "rerequest", "close-failed", "unresolved", "ci-rounds", "evidence")


DECISION_ALERTS = ("pr-ready", "evidence", "human-wait", "waiting")


def alert_line(alerts):
    decision = [a for a in sorted(alerts) if a.split(":", 1)[0] in DECISION_ALERTS]
    ops = [a for a in sorted(alerts) if a not in decision]
    return " ".join(([f"decision: {' '.join(decision)}"] if decision else [])
                    + ([f"ops: {' '.join(ops)}"] if ops else []))


def chief_address():
    ok, out, _ = run(sys.executable, str(HERE / "chiefaddr.py"), "lookup")
    if ok and out.strip():
        return True, out.strip()
    try:
        return lease_status(Path(LEDGER) / "chief.lock")[0], None
    except OSError:
        return False, None


def deliver(cycle, found):
    held = {k[6:] for k in cycle.sent if k.startswith("alert:")}
    for a in sorted(held - found):
        kind, _, subject = a.partition(":")
        if kind in PR_ALERTS and subject.split("@")[0] in cycle.unread:
            continue
        n = cycle.was(f"alert:{a}")
        if n.isdigit():
            ok, out, err = run("ledger", "answer", n, "cleared", "--as", "heartbeat")
            if not ok and not re.search(r"is (answered|closed)|[Uu]nknown", out + err):
                continue
        for key in (f"alert:{a}", f"rang:{a}"):
            cycle.sent.pop(key, None)
        cycle.changed = True
    new = []
    for a in sorted(found):
        if a in held and cycle.was(f"alert:{a}") != "?":
            continue
        if a.startswith("human-wait:#") and a[12:].isdigit() and cycle.remind(int(a[12:])):
            cycle.mark(f"alert:{a}", "-")
            cycle.mark(f"rang:{a}", 1)
            continue
        if a not in held:
            new.append(a)
            cycle.mark(f"count:{a}", int(cycle.was(f"count:{a}") or 0) + 1)
            cycle.save_mark(f"alert:{a}", "?")
        occurrence = cycle.was(f"count:{a}")
        note = f"{cycle.notes[a]}; " if a in cycle.notes else ""
        n = cycle.ask("-", f"{a}: {note}{HINTS.get(a.split(':')[0], '')}", "driver", f"alert:{a}#{occurrence}")
        if n is not None:
            cycle.save_mark(f"alert:{a}", n)
    ring = sorted(a for a in found if not cycle.was(f"rang:{a}") and cycle.was(f"alert:{a}"))
    live, chief = cycle.chief()
    if ring:
        items = " ".join(f"#{cycle.was(f'alert:{a}')}" for a in ring if cycle.was(f"alert:{a}").isdigit())
        line = f"cos-heartbeat {Path(LEDGER).name}: {alert_line(ring)}" + (f" (ledger inbox {items})" if items else "")
        to_human = f"{'the chief has no Reason address' if live else 'no chief is live'}: {alert_line(ring)}" + \
            (f"; ledger inbox {items}" if items else "")
        if (chief and run(REASON, "send", chief, line)[0]) or cycle.notify(to_human):
            for a in ring:
                cycle.mark(f"rang:{a}", 1)
            cycle.save()
    items = read_json(lambda d: isinstance(d, list), "ledger", "inbox", "--for", "driver", "--as", "heartbeat", "--json") or []
    for i in items:
        try:
            waited = since(i.get("at"))
            due = i.get("status") == "open" and i.get("to") == "driver" and i.get("from") != "heartbeat" \
                and waited >= WAIT_S and not cycle.was(f"driver-wait:#{i.get('n')}")
        except ValueError:
            continue
        if not due:
            continue
        text = str(i.get("text"))[:300]
        line = f"cos-heartbeat {Path(LEDGER).name}: #{i.get('n')} from {i.get('from')} has waited {int(waited // 60)}m in your inbox: {text}"
        to_human = f"{'the chief has no Reason address' if live else 'no chief is live'}: #{i.get('n')} from {i.get('from')} waits: {text}"
        if (chief and run(REASON, "send", chief, line)[0]) or cycle.notify(to_human):
            cycle.save_mark(f"driver-wait:#{i.get('n')}", 1)
    cycle.save()
    if new:
        print(alert_line(found), flush=True)


def run_cycle(cycle, *args, untracked=None):
    try:
        found = cycle.check(*args, untracked=untracked)
        if found is not None and not cycle.directory_only:
            deliver(cycle, found)
    except Exception:
        traceback.print_exc()
        return None
    if untracked and cycle.read:
        try:
            untracked.act(cycle.read)
        except Exception:
            traceback.print_exc()
    return found


def release(pr, s):
    try:
        subs.update(lambda st: subs.end(st, pr, s["state"]), state_root())
    except (subs.Busy, subs.Corrupt, OSError, ValueError) as exc:
        print(f"cos-heartbeat: {pr}: cannot end its subscriptions: {exc}", file=sys.stderr)


SOLO = "solo"  # the retired solo-watch ledger: imported into the store once, never read as a board


def ledgers():
    """The state root and its ledgers, never the solo one: a legacy solo task is no lead (the heartbeat
    imports it by reading <root>/solo directly)."""
    root = state_root()
    dirs = sorted(d for d in Path(root).iterdir() if d.is_dir() and not d.name.startswith(".") and d.name != SOLO) \
        if Path(root).is_dir() else []
    return root, [f"{root}/{d.name}" for d in dirs if (d / "events.jsonl").exists()]


LEAD_STATUS = re.compile(r"cos \S+ \(\w+\): ")
OFFER_TEXT = ("cos-heartbeat: PR {url} has new review or CI activity and no owner. If it is yours, run "
              "`cos watch {url}`; otherwise ignore this, you will not be asked again.")


TREE = re.compile(r"https://github\.com/([^/]+/[^/]+)/tree/(.+)")


class Unread(Exception):
    """Reason could not say whether a subscriber is live: skip the PR this cycle."""


def _sub_fields(st, url, conv, **fields):
    for sub in st["prs"][url]["subscribers"]:
        if sub["conv"] == conv:
            sub.update(fields)


def _missed(st, url, missed):
    st["prs"][url]["missed"] = missed


def _replayed(st, url, replayed):
    st["prs"][url]["replayed"] = replayed


def _reopen(st, url):
    """An ended PR the heartbeat reads as OPEN again: the subscribers stay, the owner is for failover to pick."""
    st["prs"][url].update(state="OPEN", ended_at=None, owner=None, missed=None)
    subs.log(st, {"kind": "reopen", "url": url, "conv": None})


# What the pop-up says of the offline subscribers, by the `why` they went offline with: (one, several).
OFFLINE = {"gone": ("the session that pushed it is gone", "the sessions that pushed it are gone"),
           "send failed": ("its session did not take the send", "its sessions did not take the send"),
           "session ended": ("its session ended", "its sessions ended"),
           None: ("its session is offline", "its sessions are offline")}


def _reopen_text(subs_):
    # Newest subscriber first.
    hints = [resume_hint({"fields": {"owner": x["conv"], "cwd": x.get("worktree")}})
             for x in sorted(subs_, key=lambda x: x.get("since") or "", reverse=True)]
    whys = {(x.get("offline") or {}).get("why") for x in subs_}  # mixed or unknown reasons read as offline
    one, several = OFFLINE.get(whys.pop() if len(whys) == 1 else None, OFFLINE[None])
    if len(hints) == 1:
        return one, f"Reopen it with: {hints[0]}"
    return several, "Reopen one with: " + "; or ".join(hints)


# shortcut: a fork's PR is matched by the session's own repo only, so a session on a
# fork never matches; read the session's upstream if forks matter.
class Untracked:
    def __init__(self, lease, home):
        self.lease, self.cycle = lease, Cycle(home)
        self.cycle.name = "cos"
        self.tracked, self.keys_read, self.leads, self.state = set(), [], set(), None

    @classmethod
    def take(cls):
        home = Path(state_root()) / ".sessions"
        try:
            home.mkdir(parents=True, exist_ok=True)
            lease = open(home / "lock", "a+")
        except OSError as exc:
            print(f"cos-heartbeat: cannot open {home}/lock: {exc}", file=sys.stderr)
            return None
        try:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            lease.close()
            return None
        return cls(lease, home)

    def close(self):
        self.cycle.save()
        self.cycle.prune_wakes()
        self.lease.close()

    @staticmethod
    def solo_tasks(root):
        """The old solo ledger's tasks, for subs.migrate_solo; None when it is absent or cannot be read."""
        ledger = Path(root) / SOLO
        if not (ledger / "events.jsonl").exists():
            return None
        board = read_board(dict(os.environ, LEDGER_DIR=str(ledger)))
        if board is None:
            print(f"cos-heartbeat: {ledger}: ledger read failed; its watches are imported next cycle", file=sys.stderr)
        return board and board["tasks"]

    def load(self):
        """The subscriptions store, with old claims and solo watches imported once; None, and no dispatch,
        when it cannot be read."""
        root = state_root()
        try:
            # shortcut: a solo ledger that cannot be read is retried next cycle, and the heartbeat never reads it
            # as a board (ledgers()); one an old cos creates after migrated.solo is set is never imported.
            tasks = None if "solo" in subs.read(root)["migrated"] else self.solo_tasks(root)

            def migrate(st):
                subs.migrate_claims(st, root)
                if tasks is not None:
                    subs.migrate_solo(st, tasks)
            subs.update(migrate, root)
            return subs.read(root)
        except subs.Corrupt as exc:
            print(f"cos-heartbeat: subscriptions: {exc}", file=sys.stderr)
            try:
                stamp = str(subs.store(root).stat().st_mtime_ns)
            except OSError:
                stamp = "?"
            c = self.cycle
            if c.was("subscriptions:corrupt") != stamp and c.notify(
                    f"subscriptions: {exc}; no PR wake goes out until it is fixed or moved away. "
                    "Nothing overwrites it."):
                c.save_mark("subscriptions:corrupt", stamp)
        except (subs.Busy, OSError) as exc:
            print(f"cos-heartbeat: subscriptions: {exc}; no dispatch this cycle", file=sys.stderr)
        return None

    def keys(self, boards):
        self.state = None
        sessions = self.cycle.sessions()
        if sessions is None:
            return []
        pairs = set()
        for b in boards:
            for t in b.get("tasks") or []:
                f = t.get("fields") or {}
                m = prstate.URL.search(f.get("pr") or "")
                if t.get("state") in ("done", "dropped"):
                    continue
                if m:
                    self.tracked.add(f["pr"])
                    if f.get("branch"):
                        pairs.add((f"{m[1]}/{m[2]}".lower(), f["branch"]))
        for ledger in ledgers()[1]:
            snap = prstate.load(Path(ledger) / "pr-state.json")
            for e in (snap.get("prs") or {}).values():
                url = str(e.get("task_url") or e.get("url") or "") if isinstance(e, dict) else ""
                m = prstate.URL.search(url)
                if m and (e.get("cycle") == snap.get("cycle") or e.get("read_failed")):
                    self.tracked.add(url)
                    if e.get("branch"):
                        pairs.add(((e.get("head_repo") or f"{m[1]}/{m[2]}").lower(), e["branch"]))
        keys = set()
        for x in sessions:
            if not isinstance(x, dict):
                continue
            repo, branch = str(x.get("repo") or ""), str(x.get("branch") or "")
            if LEAD_STATUS.match(str(x.get("doing") or "")):
                self.leads.add(x.get("address"))
                continue
            if (x.get("machine") != self.cycle.who.get("machine") or x.get("status") == "offline"
                    or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or not branch or branch == "HEAD"
                    or (repo.lower(), branch) in pairs):
                continue
            keys.add(f"https://github.com/{repo}/tree/{branch}")
        # shortcut: a branch entry whose branch never shows an open PR (none opened yet, or merged before
        # a cycle read it) is read every cycle until its `expires` (7 days after the last push).
        self.state = self.load()
        # A closed PR is read until subs.prune drops it, so one that reopens is seen (a merged one cannot).
        ended = [u for u, pr in self.state["prs"].items() if pr.get("ended_at") and pr.get("state") == "CLOSED"] \
            if self.state else []
        for k in [*subs.keys(self.state), *ended] if self.state else []:
            m = TREE.fullmatch(k)
            if k not in self.tracked and not (m and (m[1].lower(), m[2]) in pairs):
                keys.add(k)
        watched = {k[len("watch:"):] for k in self.cycle.sent if k.startswith("watch:")}
        self.keys_read = sorted(keys | watched)
        return self.keys_read

    def unwatch(self, url, ended):
        for k in [k for k in self.cycle.sent if k in (f"watch:{url}", f"ci-rounds:{url}") or
                  (ended and k.startswith((f"{url}:", f"{url} ")))]:
            del self.cycle.sent[k]
            self.cycle.changed = True

    def act(self, read):
        c, prs = self.cycle, {}
        for key in self.keys_read:
            s = read.get(key)
            if isinstance(s, dict) and s.get("url"):
                prs.setdefault(s["url"], s)
        # The PRs read for subscriptions, watches and sessions' branches, for cos watches to show. A watched
        # PR's own URL whose read failed keeps its last good entry, marked read_failed (a branch read
        # that finds nothing may just have no open PR, so it keeps nothing).
        checked, path = prstate.now_iso(), c.sent_path.parent / "pr-state.json"
        failed = {prstate.pr_key(k) for k in self.keys_read if prstate.pr_key(k) and read.get(k) is None}
        old = prstate.load(path).get("prs") or {}
        for url in prs:
            prs[url] = dict(prs[url])  # the read is shared with the ledger cycles
            prstate.age_no_checks(prs[url], old.get(url) if isinstance(old.get(url), dict) else {}, checked)
        try:
            prstate.save(path, {"schema": prstate.SCHEMA, "checked_at": checked, "prs": {
                **{url: dict(e, read_failed=True) for url, e in old.items()
                   if isinstance(e, dict) and prstate.pr_key(url) in failed},
                **{url: dict(s, checked_at=checked) for url, s in prs.items()}}})
        except (OSError, TypeError, ValueError) as exc:
            print(f"cos-heartbeat: cannot write {c.sent_path.parent}/pr-state.json: {exc}", file=sys.stderr)
        st, sessions = self.state, c.sessions()
        if st is None or sessions is None:
            c.save()
            return
        # Every store change is decided on this copy of the store and replayed in one update at the end
        # (a hook may have written since the read): ops is [(function, args, fields)] of subs and the helpers above.
        ops = []

        def do(fn, *args, **fields):
            ops.append((fn, args, fields))
            fn(st, *args, **fields)

        self.promote(prs, st, do)
        live = {x["address"] for x in sessions
                if isinstance(x, dict) and x.get("address") and x.get("status") != "offline"}
        for url, s in sorted(prs.items()):
            try:
                if url in self.tracked:
                    self.unwatch(url, False)
                    continue
                m = prstate.URL.search(url)
                label = f"{m[1]}/{m[2]}#{s['number']}"
                c.observe_all(url, s)
                pr = st["prs"].get(url)
                if pr and pr.get("ended_at") and s["state"] == "OPEN":
                    do(_reopen, url)
                if pr is None:
                    self.unsubscribed(url, s, label)
                elif not pr.get("ended_at"):
                    self.subscribed(url, s, label, pr, live, do)
            except Unread:
                continue
            except Exception as exc:
                print(f"cos-heartbeat: {url}: skipped, bad data: {exc!r}", file=sys.stderr)

        def apply(fresh):
            for fn, args, fields in ops:
                try:
                    fn(fresh, *args, **fields)
                except (KeyError, ValueError):
                    pass  # the PR or subscriber is gone, or declined since the read
            subs.prune(fresh, time.time())

        try:
            subs.update(apply, state_root())
        except subs.Corrupt as exc:
            print(f"cos-heartbeat: subscriptions: {exc}", file=sys.stderr)
        except (subs.Busy, OSError, ValueError) as exc:
            print(f"cos-heartbeat: subscriptions: not saved: {exc}", file=sys.stderr)
        c.save()

    @staticmethod
    def promote(prs, st, do):
        """Moves each branch entry to the PR its branch shows: the one at a subscriber's pushed sha, else the
        newest open one (watches.find_pr's rule); an ended PR at another sha is an older PR on a reused branch."""
        for entry in list(st["branches"].values()):
            shas = {x["push"]["sha"] for x in entry["subscribers"] if x.get("push")}
            hits = []
            for s in prs.values():
                m = prstate.URL.search(s["url"])
                if (s.get("branch") == entry["branch"]
                        and (s.get("head_repo") or f"{m[1]}/{m[2]}").lower() == entry["repo"]
                        and (s.get("sha") in shas or s.get("state") == "OPEN")):
                    hits.append(s)
            if hits:
                s = max(hits, key=lambda s: (s.get("sha") in shas, s.get("state") == "OPEN", s["number"]))
                do(subs.promote, entry["repo"], entry["branch"], s["url"],
                   {"number": s["number"], "state": s["state"]})

    def unsubscribed(self, url, s, label):
        c = self.cycle
        if s["state"] == "OPEN":
            near = (c.on_branch(url, s) or set()) - self.leads
            if not near:
                self.unwatch(url, False)  # shortcut: its wake marks stay until it ends
                return
            c.mark(f"watch:{url}", 1)
            if s["flags"]:
                self.offer(url, near)
        elif s["state"] in ("MERGED", "CLOSED"):
            told = c.tell_ended(url, s, label, set())
            c.pop_ended(url, s, label)
            if told and c.was(f"{url}:ended-popped"):
                self.unwatch(url, True)

    def subscribed(self, url, s, label, pr, live, do):
        c = self.cycle
        everyone = [x for x in pr["subscribers"] if x["status"] != "declined"]

        def probe(sub):
            """The address the subscriber answers at now: its stored one when live, else its conversation's."""
            to = sub.get("address") if sub.get("address") in live else c.address(sub["conv"])
            if isinstance(to, str) and to and to != sub.get("address"):
                do(_sub_fields, url, sub["conv"], address=to, address_at=prstate.now_iso())
            return to

        def recipient(sub):
            return {"id": label, "lead": "-", "conv": sub["conv"], "fields": {"owner": sub["conv"]}}

        if s["state"] in ("MERGED", "CLOSED"):
            tell = set()
            for sub in everyone:
                to = probe(sub) if sub["status"] == "active" else None
                if to is READ_FAILED:
                    raise Unread
                tell.add(to)
            if everyone:
                told = c.tell_ended(url, s, label, tell)
                c.pop_ended(url, s, label)
            if not everyone or (told and c.was(f"{url}:ended-popped")):  # declined-only ends silently
                do(subs.end, url, s["state"])
                self.unwatch(url, True)
            return
        if s["state"] != "OPEN":
            return
        back = []
        for sub in everyone:
            to = probe(sub) if sub["status"] == "offline" else None
            if isinstance(to, str) and to:
                do(subs.set_status, sub["conv"], "active", None, url)
                back.append(sub)
        rounds = prstate.ci_rounds(c.sent, url, url)
        if c.was(f"ci-rounds:{url}") and (not rounds or (pr.get("owner") and rounds.get("owner") != pr.get("owner"))
                                          or (s.get("checks") or {}).get("rollup") == "SUCCESS"):
            c.mark(f"ci-rounds:{url}", "")
        rep = pr.get("replayed")
        if isinstance(rep, dict):
            # The hook replayed a missed packet to a resumed session: that delivery counts, so the same key is
            # not sent again (a newer key, with new activity, still is).
            if rep.get("key") == s["wake_key"] and c.new_wake(url, s["wake_key"], s):
                c.woke(url, s["wake_key"], recipient({"conv": rep.get("conv")}), s, "sub", to=rep.get("address"))
                c.save()
            do(_replayed, url, None)
        if everyone and s["flags"] and c.new_wake(url, s["wake_key"], s):
            self.walk(url, s, label, pr, everyone, probe, recipient, do)
        elif back and pr.get("missed") and not pr.get("owner"):
            first = back[0]
            to = probe(first)
            if not (isinstance(to, str) and to):
                raise Unread
            if run(REASON, "send", to, pr["missed"]["packet"])[0]:
                c.woke(url, pr["missed"]["key"], recipient(first), s, "sub", to=to)
                c.save()
                do(subs.set_owner, url, first["conv"])
                do(_missed, url, None)
            else:
                do(subs.set_status, first["conv"], "offline", "send failed", url)
        if everyone:
            self.tell_human(url, s, label, pr)
        c.mark(f"watch:{url}", 1)

    def tell_human(self, url, s, label, pr):
        """The pop-ups for a subscribed PR, each once per head: ready to merge, the same CI check red for
        CI_ROUNDS_ALERT heads in a row under one owner, and a delivered WAKE whose flags stand after STALE_S.
        shortcut: a failed pop-up is tried again next cycle and never raises an inbox item; no evidence
        check, no stalled notice."""
        c, sha = self.cycle, s["sha"][:7]
        if s["ready"] and c.was(f"{url}:ready") != sha and c.notify(
                f"{label} {s['title']} is ready to merge (review {s['review']}, "
                f"{'no checks' if s['checks']['rollup'] == 'NONE' else 'checks green'}): {url}"):
            c.save_mark(f"{url}:ready", sha)
        rounds = prstate.ci_rounds(c.sent, url, url)
        if (rounds and rounds.get("owner") == pr.get("owner") and rounds["round"] >= prstate.CI_ROUNDS_ALERT
                and c.was(f"{url}:ci-rounds-told") != rounds["sha"] and c.notify(
                    f"{label} CI round {rounds['round']}: {', '.join(rounds['failed'])} failed again at "
                    f"{rounds['sha'][:7]}: {url}. Read the PR (cos pr {url}), then re-brief its owner, take it "
                    "over or tell the human.")):
            c.save_mark(f"{url}:ci-rounds-told", rounds["sha"])
        at, flags = c.was(f"{url}:woken-at"), "+".join(s["flags"])
        if (flags and not c.new_wake(url, s["wake_key"], s) and at.isdigit() and time.time() - int(at) >= STALE_S
                and c.was(f"{url}:unresolved-told") != sha and c.notify(
                    f"{label} still needs {flags}: its WAKE went out {prstate.ago(time.time() - int(at))} ago and "
                    f"nothing changed: {url}. Read the PR (cos pr {url}), then re-brief its owner, take it over "
                    "or tell the human.")):
            c.save_mark(f"{url}:unresolved-told", sha)

    def walk(self, url, s, label, pr, everyone, probe, recipient, do):
        """Sends the WAKE to the owner while it is active and live; on gone or a failed send, marks it offline and
        tries the other active subscribers in array order. The first that takes it becomes owner."""
        c = self.cycle
        order = [x for x in everyone if x["status"] == "active"]
        held = next((x for x in order if x["conv"] == pr.get("owner")), None)
        if held:
            order.insert(0, order.pop(order.index(held)))

        def packet(rest, ci=None):
            nxt = next((a for a in (probe(x) for x in rest) if isinstance(a, str) and a), None)
            return (f"{c.packet(s, ci)}\nYou own this wake. Next if you don't answer: {nxt or 'nobody'}.\n"
                    f"cos unwatch {url} stops these.")

        for i, sub in enumerate(order):
            to = probe(sub)
            if to is READ_FAILED:
                raise Unread
            if to is None:
                do(subs.set_status, sub["conv"], "offline", "gone", url)
                continue
            ci = c.ci_round(url, url, sub["conv"], s)
            if not run(REASON, "send", to, packet(order[i + 1:], ci))[0]:
                do(subs.set_status, sub["conv"], "offline", "send failed", url)
                continue
            c.woke(url, s["wake_key"], recipient(sub), s, "sub", to=to)
            c.counted(url, ci)
            c.save()
            do(subs.set_owner, url, sub["conv"])
            do(_missed, url, None)
            return
        do(subs.set_owner, url, None)
        do(_missed, url, {"key": s["wake_key"], "packet": packet([])})  # shortcut: no CI round line, and none counted
        gone = [x for x in everyone if x["status"] == "offline"]
        who, how = _reopen_text(gone)
        if gone and c.was(f"{url}:owner-gone") != s["sha"] and c.notify(
                f"{label} needs {'+'.join(s['flags'])} and {who}: {url}. {how}"):
            c.save_mark(f"{url}:owner-gone", s["sha"])

    def offer(self, url, near):
        c = self.cycle
        for to in sorted(near):
            if not c.was(f"{url}:offered:{to}") and run(REASON, "send", to, OFFER_TEXT.format(url=url))[0]:
                c.save_mark(f"{url}:offered:{to}", 1)


def use_ledger(ledger):
    global LEDGER
    LEDGER = ledger
    os.environ["LEDGER_DIR"] = ledger


def sent_bytes(ledger, name="heartbeat-sent.json"):
    try:
        return (Path(ledger) / name).read_bytes()
    except OSError:
        return None


def once_all():
    boards, started = {}, int(time.time())
    for ledger in ledgers()[1]:
        board = read_board(dict(os.environ, LEDGER_DIR=ledger))
        if board is None:
            print(f"cos-heartbeat: {prstate.now_iso()} {ledger}: ledger read failed; skipped", file=sys.stderr)
            continue
        if (open_rows(board) or any((board.get("inbox") or {}).values())
                or prstate.directory_urls(board, read_directory_cache(ledger) or {})):
            due = pace.skip(ledger, board, started)
            if due:
                print(f"cos-heartbeat: {prstate.now_iso()} {ledger}: paced: next {pace.hhmm(due)}", file=sys.stderr)
                continue
            boards[ledger] = board
    untracked = Untracked.take()
    try:
        return once_all_read(boards, untracked, started)
    finally:
        if untracked:
            untracked.close()


def once_all_read(boards, untracked, started):
    global LEDGER
    extra = []
    try:
        extra = untracked.keys(list(boards.values())) if untracked else []
    except Exception:
        traceback.print_exc()
    if not boards and not extra:
        return 0
    acting = any(open_rows(b) or any((b.get("inbox") or {}).values()) for b in boards.values())
    live = live_workers() if acting else []
    if live is None:
        print(f"cos-heartbeat: {prstate.now_iso()} rex-agents status --all failed; lead actions skipped", file=sys.stderr)
    def version(ledger):
        return sent_bytes(ledger), sent_bytes(ledger, prstate.DIRECTORY_FILE)
    marks = {ledger: version(ledger) for ledger in boards}
    urls = [url for b in boards.values() for url in active_urls(b)]
    keys = {prstate.pr_key(url) for url in urls}
    history = [url for ledger, board in boards.items()
               for url in prstate.directory_urls(board, read_directory_cache(ledger) or {}) if url not in keys]
    # A ledger may use a canonical URL that another ledger polls with different casing.
    counterparts = {prstate.pr_key(url): url for url in urls}
    read = prstate.states(urls + extra, history)
    read.update({key: read[url] for key, url in counterparts.items() if key})
    who = untracked.cycle.who if untracked else None
    for ledger in boards:
        try:
            with open(Path(ledger) / "heartbeat.lock", "a+") as lease:
                try:
                    fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    print(f"cos-heartbeat: {prstate.now_iso()} {ledger}: another heartbeat holds it; skipped", file=sys.stderr)
                    continue
                write_owner(lease, {"pid": os.getpid(), "ledger": ledger, "invoked_as": "cos heartbeat --once --all",
                                    "started_at": prstate.now_iso()})
                use_ledger(ledger)
                print(f"== {Path(ledger).name} {prstate.now_iso()}", flush=True)
                fresh = version(ledger) == marks[ledger]
                cycle = Cycle(who=who)
                found = run_cycle(cycle, read if fresh else None, live if live is not None else False)
                if found is not None:
                    pace.ran(ledger, boards[ledger].get("head"), started, not cycle.unread and all(
                        cycle.was(k) == "-" for k in cycle.sent if k.startswith("alert:")))
        except OSError as exc:
            print(f"cos-heartbeat: {prstate.now_iso()} {ledger}: {exc}; skipped", file=sys.stderr)
    if untracked:
        try:
            untracked.act(read)
        except Exception:
            traceback.print_exc()
    return 1 if live is None else 0


def loop(once, handled):
    interval = float(os.environ.get("COS_HEARTBEAT_INTERVAL") or 330)
    # SIGTERM (the lease owner's stop) unwinds, so the cycle saves what it sent.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(128 + signal.SIGTERM))
    cycle = Cycle()
    for a in handled.split():
        if not a.endswith(":"):
            cycle.mark(f"alert:{a}", cycle.was(f"alert:{a}") or "-")
            cycle.mark(f"rang:{a}", 1)
    while True:
        untracked = Untracked.take()
        try:
            run_cycle(cycle, untracked=untracked)
        finally:
            if untracked:
                untracked.close()
        if once:
            return 0
        time.sleep(interval)
        cycle = Cycle()


def lead_pane(t, live, reads, env=None):
    owner = owner_hash((t.get("fields") or {}).get("owner"))
    mine = [w for w in live if (w["name"], w["owner"]) == (t.get("lead") or t["id"], owner)]
    if len(mine) != 1:
        return mine, None
    if mine[0]["block"] not in reads:
        reads[mine[0]["block"]] = pane_records(mine[0], env)
    return mine, reads[mine[0]["block"]]


def show_board(ledger, live_read, env=None):
    one_line = env is not None
    snap = Path(ledger) / "pr-state.json"
    board = read_board(env)
    if board is None:
        print("cos-heartbeat: ledger read failed", file=sys.stderr)
        return 1
    if live_read:
        try:
            prstate.refresh(snap, board)
        except OSError:
            print(f"cos-heartbeat: cannot write {snap}", file=sys.stderr)
            return 1
    paced = pace.board_line(ledger, time.time())
    if paced:
        print(paced)
    rows = open_rows(board)
    pending = "\n" + prstate.inbox_line(board["inbox"]) if board.get("inbox") else ""
    if one_line and not rows:
        print("no open tasks" + pending)
        return 0
    if one_line and not snap.exists():
        print("no pr-state.json: its heartbeat is older than cos 0.2.0 or not running; cos board --all --live reads GitHub" + pending)
        return 0
    live = live_workers(env)
    if live is None:
        print("cos-heartbeat: Rex read failed", file=sys.stderr)
        return 1
    ids, activity, reads = [], {}, {}
    for r in rows:
        t = r[0]
        mine, records = lead_pane(t, live, reads, env)
        if records is not None:
            state = classify(records)
            activity[t["id"]] = (f"working (no Rex status update for {HUNG_S // 60}+ min)" if state == "hung" else state,
                                 root(records).get("msg"))
        if mine:
            ids.append(t["id"])
    print(prstate.board(snap, Path(ledger) / "heartbeat-sent.json", " ".join(ids), rows,
                         board.get("inbox"), activity))
    return 0


def show_all(live_read):
    root, found = ledgers()
    status, sep = 0, ""
    for ledger in found:
        print(f"{sep}== {Path(ledger).name} ({ledger})")
        sep = "\n"
        status |= show_board(ledger, live_read, dict(os.environ, LEDGER_DIR=ledger))
    if not sep:
        print(f"no ledgers under {root}")
    return status


def main(argv):
    if argv[:1] == ["--board"]:
        if "--all" in argv:
            return show_all("--live" in argv)
        return show_board(LEDGER, "--live" in argv)
    if sorted(argv) == ["--all", "--once"]:
        return once_all()
    unknown = [a for a in argv if a.startswith("--") and a != "--once"]
    if unknown:
        print(f"cos heartbeat: unknown option {unknown[0]}; usage: cos heartbeat [--once] [<handled-line>] "
              "| --once --all | --owner | --board [--all] [--live]", file=sys.stderr)
        return 2
    once = argv[:1] == ["--once"]
    if once:
        argv = argv[1:]
    return loop(once, argv[0] if argv else "")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
