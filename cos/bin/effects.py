"""Subprocess, git, ledger, Rex and Reason helpers and the WAKE packet's fallback, shared by
cos/durable and the CLI's scripts; it imports neither."""
import contextlib
import fcntl
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

import leadpane
import machine
import prstate
from claim import state_root
import identities
from identities import OWNER, REASON, as_conversation, owner_hash
from leases import lease_status


def minutes(name, default):
    return int(os.environ.get(name) or default) * 60


HUNG_S = minutes("COS_HUNG_MIN", 30)
SILENT_S = minutes("COS_SILENT_MIN", 90)
WAIT_S = minutes("COS_HUMAN_WAIT_MIN", 60)
STALLED_S = minutes("COS_STALLED_MIN", 120)
PANE_READ_S = 10
RESUME_TEXT = ('Your pane ended and cos reopened this conversation. Check your worktree, your PR '
               '(cos pr "$LEDGER_AS") and ledger show "$LEDGER_AS", then carry on.')
CHASE_TEXT = (f"cos: no ledger event from you for {SILENT_S // 60} minutes. Record where you are with "
              'ledger say "$LEDGER_AS" "<status>"; do not answer this message.')
RELEASE_TEXT = ("cos: dependency {w} is done; cos set you active and cleared wait_for. "
                "Verify its result; if it does not unblock you, set state=blocked wait_for={w} again.")
HINTS = {
    "no-worker": "resume failed or its live pane has no Reason session: cos start --recover <lead> to see why",
    "silent": "the chase failed or was ignored three ticks: reach it with list_team",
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
    "vanished": "over half its leads left rex-agents status --all in one tick, so none was resumed: check REX_SERVER "
                "and Rex; if they ended, cos revive",
}
DECISION_ALERTS = ("pr-ready", "evidence", "human-wait", "waiting")


def alert_line(alerts):
    decision = [a for a in sorted(alerts) if a.split(":", 1)[0] in DECISION_ALERTS]
    ops = [a for a in sorted(alerts) if a not in decision]
    return " ".join(([f"decision: {' '.join(decision)}"] if decision else [])
                    + ([f"ops: {' '.join(ops)}"] if ops else []))


def since(iso, now):
    at = prstate.epoch(iso)
    if at is None:
        raise ValueError(f"not a timestamp: {iso!r}")
    return now - at


def run(*command, env=None, timeout=None):
    try:
        done = subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env,
                              timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, "", str(exc)
    return done.returncode == 0, done.stdout, done.stderr


def request_reviewers(pr, number, who, timeout=None):
    m = re.search(r"github\.com/([^/]+)/([^/]+)/pull/", pr)
    args = [a for r in who for a in ("-f", f"reviewers[]={r}")]
    return bool(m) and run(str(Path(__file__).resolve().parent / "cos-gh"), pr, "api", "-X", "POST",
                           f"repos/{m[1]}/{m[2]}/pulls/{number}/requested_reviewers", *args, timeout=timeout)[0]


HUMAN_MERGED_S = 600


def human_merged(s, now):
    """Whether the human (the gh viewer) merged s in the last HUMAN_MERGED_S, so no pop-up tells them."""
    at = prstate.epoch(s.get("merged_at") or "")
    return (s.get("state") == "MERGED" and bool(s.get("merged_by")) and s.get("merged_by") == s.get("viewer")
            and at is not None and now - at < HUMAN_MERGED_S)


def item_key(key):
    """key as a ledger ask --key accepts it."""
    return re.sub(r"[^A-Za-z0-9._:/@#+=-]", "-", key)[:128]


def ask(task, text, to, key, env=None, timeout=None):
    """ledger ask with an idempotency key, so a repeated ask reuses its open item; its number, or None."""
    ok, out, err = run("ledger", "ask", task, text, "--to", to, "--as", "heartbeat", "--json", "--key", item_key(key),
                       env=env, timeout=timeout)
    try:
        item = json.loads(out) if ok else {}
        return int(item.get("n") or item.get("seq"))
    except (ValueError, TypeError, AttributeError):
        print(f"cos: ledger ask {task} --to {to} failed: {err.strip()}", file=sys.stderr)
        return None

def chief_address(ledger, timeout=None):
    """(whether a chief holds the ledger's lease, its Reason address or None)."""
    ok, out, _ = run(sys.executable, str(Path(__file__).resolve().parent / "chiefaddr.py"), "lookup",
                     env=dict(os.environ, LEDGER_DIR=str(ledger)), timeout=timeout)
    if ok and out.strip():
        return True, out.strip()
    try:
        return lease_status(Path(ledger) / "chief.lock")[0], None
    except OSError:
        return False, None


def ci_round(m, pr, owner, s):
    """The CI round a wake of s counts: after m, the round its owner last counted, one more when the new head
    shares a named failed check with m's, else 1; m itself at m's head; None for a wake with no ci-failed flag."""
    if "ci-failed" not in s["flags"]:
        return None
    m = m if m and m.get("owner") == owner else None
    if m and m["sha"] == s["sha"]:
        return m
    failed = sorted({c["name"] for c in s["checks"]["failed"]})
    k = m["round"] + 1 if m and (set(m["failed"]) & set(failed)) - {"checks failed"} else 1
    return {"pr": pr, "owner": owner, "sha": s["sha"], "failed": failed, "round": k}


def wake_record(wake, at, t, conv, via, pr, s):
    """wakes.jsonl's v1 line for a delivered WAKE: via is lead, resume or release."""
    return {"v": 1, "kind": "wake", "id": wake, "at": at, "task": t["id"], "lead": t.get("lead") or t["id"],
            "owner": (t.get("fields") or {}).get("owner") or "", "conv": conv, "via": via, "pr": pr,
            "number": s["number"], "sha": s["sha"], "flags": s["flags"],
            "failed": [c["name"] for c in s["checks"]["failed"]], "threads": len(s["threads"])}


def outcome_record(wake, at, after_s, sha, flags, s, next_id=None):
    """wakes.jsonl's v1 outcome line for the wake delivered at (sha, flags), read again as s."""
    line = {"v": 1, "kind": "outcome", "wake": wake, "at": at, "after_s": after_s, "state": s["state"],
            "sha": s["sha"], "pushed": s["sha"] != sha, "cleared": [f for f in flags if f not in s["flags"]],
            "still": [f for f in flags if f in s["flags"]]}
    if next_id:
        line["next"] = next_id
    return line


WAKES_KEPT_S = 90 * 24 * 3600
WAKES_MAX_LINES = 20000


def append_log(path, record):
    """Appends record as one JSON line, first cutting a torn last line; False, with one stderr line, on failure."""
    try:
        with open(path, "a+b") as fh:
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
        print(f"cos: cannot write {path}: {exc}", file=sys.stderr)
        return False
    return True


def prune_log(path, now):
    """Keeps a wakes.jsonl's lines from the last WAKES_KEPT_S, at most WAKES_MAX_LINES; a fresh log is left alone."""
    path, cutoff = Path(path), now - WAKES_KEPT_S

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
            with contextlib.suppress(FileNotFoundError):
                os.unlink(tmp)
            raise
    except (FileNotFoundError, IsADirectoryError):
        return
    except OSError as exc:
        print(f"cos: cannot prune {path}: {exc}", file=sys.stderr)


GIT_S = 30


def git(where, *args):
    return run("git", "-C", where, *args, env=dict(os.environ, GIT_TERMINAL_PROMPT="0"), timeout=GIT_S)


def main_checkout(where):
    ok, out, _ = git(where, "rev-parse", "--path-format=absolute", "--git-common-dir") if where else (False, "", "")
    return str(Path(out.strip()).parent) if ok and out.strip() else None


@contextmanager
def root_lock(root):
    """Holds <root>/.git/cos-root.lock, so two callers changing one root take turns."""
    with open(Path(root) / ".git" / "cos-root.lock", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def fast_forward(repo):
    """Fast-forwards repo's main checkout to origin's default branch; returns why not, or ''."""
    root = main_checkout(repo)
    if root is None:
        return f"root {repo} left alone: not a git checkout"
    try:
        with root_lock(root):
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
    except OSError as exc:
        return f"root {root} left alone: cannot lock it: {exc}"


def refresh_includes(t, live):
    """Reruns wt-impl for the lead's worktree, which recopies the root's updated include files."""
    f = t.get("fields") or {}
    wt, branch = f.get("worktree") or "", f.get("branch") or ""
    if not (wt and branch and Path(wt).is_dir()):
        return
    root = main_checkout(wt)
    if root is None:
        return
    try:
        with root_lock(root):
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
            done = subprocess.run(["wt-impl", branch], cwd=root, capture_output=True, text=True,
                                  stdin=subprocess.DEVNULL, timeout=120)
            err = "" if done.returncode == 0 else done.stderr.strip()[-300:] or f"exit {done.returncode}"
    except (OSError, subprocess.TimeoutExpired) as exc:
        err = str(exc)
    if err:
        print(f"cos: {t.get('id')}: wt-impl {branch} failed in {root}: {err}", file=sys.stderr)


def read_json(check, *command, env=None, timeout=None):
    ok, out, _ = run(*command, env=env, timeout=timeout)
    try:
        data = json.loads(out) if ok else None
    except ValueError:
        return None
    return data if data is not None and check(data) else None


def ledgers():
    """(the state root, each ledger directory under it: a named folder holding events.jsonl)."""
    root = state_root()
    dirs = sorted(d for d in Path(root).iterdir() if d.is_dir() and not d.name.startswith(".")) \
        if Path(root).is_dir() else []
    return root, [f"{root}/{d.name}" for d in dirs if (d / "events.jsonl").exists()]


def read_board(env=None):
    return read_json(lambda b: isinstance(b, dict) and isinstance(b.get("tasks"), list),
                     "ledger", "board", "--all", "--json", env=env, timeout=20)


def live_workers(env=None):
    """rex-agents status --all's workers, or None when it could not be read."""
    data = read_json(lambda d: isinstance(d, dict) and isinstance(d.get("workers"), list),
                     "rex-agents", "status", "--all", env=env, timeout=10)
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


def classify(records, now):
    state = root(records).get("state")
    if state == "blocked":
        return "waiting_input"
    if state == "working":
        newest = max(prstate.epoch(r["updated_at"]) for r in records)
        return "hung" if now - newest >= HUNG_S else "working"
    return {"done": "idle", "idle": "idle", "error": "error"}.get(state, "unknown")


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


def lead_panes(t, workers):
    """(the panes named for t's lead, those of them its owner's conversation runs)."""
    h = owner_hash((t.get("fields") or {}).get("owner") or "")
    named = [w for w in workers if w["name"] == (t.get("lead") or t["id"])]
    return named, [w for w in named if h and w["owner"] == h]


def gone_together(rows, workers, held):
    """The tasks of open_rows rows whose leads all left workers (rex-agents status --all) at once: more than half
    of the resumable leads, 2 at least, else none. held(t) leaves out a task already resumed or whose PR ended."""
    seen = {}
    for t, _, _, wait_status in rows:
        try:
            if (owner_hash((t.get("fields") or {}).get("owner") or "") is None
                    or t.get("state") not in ("active", "review", "blocked")
                    or wait_status in ("waiting", "invalid") or held(t)):
                continue
            named, mine = lead_panes(t, workers)
            if len(mine) <= 1 and not (named and not mine):
                seen[t.get("id")] = not mine
        except Exception:
            continue
    gone = {task for task, g in seen.items() if g}
    return gone if len(gone) >= 2 and 2 * len(gone) > len(seen) else set()


def due_reminders(t, now, done):
    """[(n, text)] of t's reminders due at now that done(n) has not seen; raises on a malformed reminder."""
    return [(r["n"], r["text"]) for r in t.get("reminders") or [] if since(r["due"], now) >= 0 and not done(r["n"])]


def row_problem(t):
    """Why a board task cannot be supervised (a field the tick reads is malformed), or None."""
    if not isinstance(t.get("fields") or {}, dict):
        return "fields is not an object"
    if not all(isinstance(v, str) for v in (t.get("fields") or {}).values()):
        return "a field is not text"
    if not isinstance(t.get("lead") or "", str) or not isinstance(t.get("title") or "", str):
        return "lead or title is not text"
    if t.get("state") == "active" and prstate.epoch(t.get("updated")) is None:
        return f"updated {t.get('updated')!r} is not a time"
    reminders = t.get("reminders") or []
    if not isinstance(reminders, list) or not all(
            isinstance(r, dict) and isinstance(r.get("n"), int) and isinstance(r.get("text"), str)
            and prstate.epoch(r.get("due")) is not None for r in reminders):
        return "a reminder is not {n, due, text}"
    return None


def set_status(t, conv, timeout=None):
    """The lead's Reason status, set as its own conversation; a failure costs one stderr line."""
    ok, _, err = run(REASON, "status", f"cos {t['id']} ({t.get('state')}): {t.get('title')}",
                     env=identities.as_reason(conv), timeout=timeout)
    if not ok:
        print(f"cos: {t['id']}: reason-network status failed: {err.strip()}", file=sys.stderr)
    return ok


def resume_lead(ledger, t, text, timeout=None):
    """Refreshes the lead's include files, then reopens its conversation beside the chief as the task's owner."""
    refresh_includes(t, live=False)
    owner = t["fields"]["owner"]
    resume = ["rex-agents", "resume", "--name", t.get("lead") or t["id"], "--task", text]
    try:
        return leadpane.run(ledger, resume, lambda argv: run(*argv, env=as_conversation(owner), timeout=timeout)[0],
                            owner)
    except (leadpane.Error, OSError) as exc:
        print(f"cos: {t['id']}: no pane to resume it beside: {exc}", file=sys.stderr)
        return False
READ_FAILED = object()


def conversation_address(conv, timeout=60, stored=None):
    found = identities.address(conv, timeout, stored)
    return READ_FAILED if found is False else found


def packet(s, ci=None):
    k = ci["round"] if ci else 0
    try:
        return prstate.packet(s, k)
    except Exception:
        return (f"WAKE {'+'.join(s['flags'])} · PR #{s['number']} @ {s['sha'][:7]}\n"
                + (prstate.round_line(k) + "\n" if k >= 2 else "")
                + 'do: run cos pr "$LEDGER_AS" and fix what it shows; push once, then end your turn.')


def cos_verb(ledger, verb, task, timeout=None):
    """cos <verb> <task> (evidence, close) for a task of the ledger directory ledger: {ok, out, err}."""
    env = {k: v for k, v in os.environ.items() if k != "LEDGER_AS"}
    ok, out, err = run("cos", verb, task, env=dict(env, LEDGER_DIR=ledger), timeout=timeout)
    return {"ok": ok, "out": out, "err": err}


def machine_of(f):
    """The machine a task's agent runs on, from its machine field: None for this one (no field, or machine.json's
    own name), else that machine's Reason name."""
    name = (f or {}).get("machine") or ""
    return None if not name or name == (machine.read() or {}).get("reason") else name


# The actions the orchestrator takes on the machine a task's agent runs on, by name, each with what it gives when
# that machine cannot be reached: a read that failed, so the agent's liveness is unknown and nothing resumes.
VERBS = {
    "workers": (live_workers, lambda *a: None),
    "pane": (pane_records, lambda *a: None),
    "status": (set_status, lambda *a: False),
    "resume": (resume_lead, lambda *a: False),
    "refresh-includes": (refresh_includes, lambda *a: None),
    "fast-forward": (fast_forward, lambda where, repo: f"root {repo} left alone: {where} cannot be reached from here"),
    "evidence": (lambda ledger, task, timeout=None: cos_verb(ledger, "evidence", task, timeout),
                 lambda where, *a: {"ok": False, "out": "", "err": f"{where} cannot be reached from here"}),
    "close": (lambda ledger, task, timeout=None: cos_verb(ledger, "close", task, timeout),
              lambda where, *a: {"ok": False, "out": "", "err": f"{where} cannot be reached from here"}),
}


def act(where, verb, *args, **kw):
    """VERBS[verb] run on where, a machine_of name: here when None. The one seam a transport to another machine
    plugs into.
    shortcut: no transport reaches another machine yet, so a verb there gives its failure with one stderr line;
    plug the transport in here once the user picks it (one-orchestrator.md 5)."""
    run_it, failed = VERBS[verb]
    if where is None:
        return run_it(*args, **kw)
    print(f"cos: {verb} on {where}: no transport to that machine yet", file=sys.stderr)
    return failed(where, *args)
