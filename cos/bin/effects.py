"""Subprocess, git, ledger, Rex and Reason helpers and the WAKE packet's fallback, shared by
heartbeat.py and cos/durable; it imports neither."""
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

import prstate
from identities import OWNER, as_conversation
from leases import lease_status

REASON = os.environ.get("REASON_NETWORK") or str(Path.home() / ".reason/bin/reason-network")


def minutes(name, default):
    return int(os.environ.get(name) or default) * 60


HUNG_S = minutes("COS_HUNG_MIN", 30)
PANE_READ_S = 10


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


def ask(task, text, to, key, env=None, timeout=None):
    """ledger ask with an idempotency key, so a repeated ask reuses its open item; its number, or None."""
    key = re.sub(r"[^A-Za-z0-9._:/@#+=-]", "-", key)[:128]
    ok, out, err = run("ledger", "ask", task, text, "--to", to, "--as", "heartbeat", "--json", "--key", key,
                       env=env, timeout=timeout)
    try:
        item = json.loads(out) if ok else {}
        return int(item.get("n") or item.get("seq"))
    except (ValueError, TypeError, AttributeError):
        print(f"cos-heartbeat: ledger ask {task} --to {to} failed: {err.strip()}", file=sys.stderr)
        return None


def lessons(task, env=None, timeout=None):
    """How many lesson: lines the task holds, or None when ledger show fails."""
    t = read_json(lambda d: isinstance(d, dict) and isinstance(d.get("history"), list),
                  "ledger", "show", task, "--json", env=env, timeout=timeout)
    return None if t is None else sum(1 for e in t["history"] if isinstance(e, dict) and e.get("kind") == "say"
                                      and str(e.get("text") or "").startswith("lesson:"))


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
        print(f"cos-heartbeat: cannot write {path}: {exc}", file=sys.stderr)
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
        print(f"cos-heartbeat: cannot prune {path}: {exc}", file=sys.stderr)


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
                     "ledger", "board", "--all", "--json", env=env, timeout=20)


def live_workers(env=None):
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


READ_FAILED = object()


def as_reason(conv):
    env = {k: os.environ[k] for k in ("PATH", "HOME", "REASON_NETWORK_HOME") if k in os.environ}
    return as_conversation(conv, env)


def conversation_address(conv, timeout=60):
    who = read_json(lambda d: isinstance(d, dict) and isinstance(d.get("sessions"), list),
                    REASON, "who", "--json", env=as_reason(conv), timeout=timeout)
    if who is None:
        return READ_FAILED
    live = [x for x in who["sessions"] if x.get("is_me") and x.get("status") != "offline"]
    return max(reversed(live), key=lambda s: s.get("since") or 0).get("address") if live else None


def packet(s, ci=None):
    k = ci["round"] if ci else 0
    try:
        return prstate.packet(s, k)
    except Exception:
        return (f"WAKE {'+'.join(s['flags'])} · PR #{s['number']} @ {s['sha'][:7]}\n"
                + (prstate.round_line(k) + "\n" if k >= 2 else "")
                + 'do: run cos pr "$LEDGER_AS" and fix what it shows; push once, then end your turn.')
