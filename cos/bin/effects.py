"""Subprocess, git, ledger, Rex and Reason helpers and the WAKE packet's fallback, shared by
heartbeat.py and cos/durable; it imports neither."""
import fcntl
import json
import os
import re
import shlex
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import prstate
from identities import OWNER, as_conversation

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


def request_reviewers(pr, number, who):
    m = re.search(r"github\.com/([^/]+)/([^/]+)/pull/", pr)
    args = [a for r in who for a in ("-f", f"reviewers[]={r}")]
    return bool(m) and run(str(Path(__file__).resolve().parent / "cos-gh"), pr, "api", "-X", "POST",
                           f"repos/{m[1]}/{m[2]}/pulls/{number}/requested_reviewers", *args)[0]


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
