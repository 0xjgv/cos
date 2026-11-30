"""Subprocess, git, ledger, Rex and Reason helpers and the WAKE packet's fallback, shared by
cos/durable and the CLI's scripts; it imports neither."""
import fcntl
import json
import os
import re
import shlex
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import leadpane
import prstate
from claim import state_root
from identities import OWNER, as_conversation, owner_hash

REASON = os.environ.get("REASON_NETWORK") or str(Path.home() / ".reason/bin/reason-network")


def minutes(name, default):
    return int(os.environ.get(name) or default) * 60


HUNG_S = minutes("COS_HUNG_MIN", 30)
STALLED_S = minutes("COS_STALLED_MIN", 120)
PANE_READ_S = 10


def run(*command, env=None, timeout=None):
    try:
        done = subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env,
                              timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, "", str(exc)
    return done.returncode == 0, done.stdout, done.stderr


def pr_state(url, timeout=30):
    """The PR's state on GitHub, OPEN, MERGED or CLOSED; None when it cannot be read."""
    ok, out, _ = run(str(Path(__file__).resolve().parent / "cos-gh"), url, "pr", "view", url, "--json", "state",
                     "-q", ".state", timeout=timeout)
    return out.strip() if ok and out.strip() in ("OPEN", "MERGED", "CLOSED") else None


def branch_has_pr(t, timeout=30):
    """Whether the lead's branch has its PR on GitHub, one its task does not record yet: an open one, or one at the
    worktree's head (an older PR from a reused branch is not its). None when it cannot be read."""
    import claim
    f = t.get("fields") or {}
    wt, branch = f.get("worktree") or "", f.get("branch") or ""
    repo = claim.github_repo(wt, "origin") if wt and branch else ""
    ok, head, _ = git(wt, "rev-parse", "HEAD") if repo else (False, "", "")
    prs = read_json(lambda d: isinstance(d, list) and all(isinstance(p, dict) for p in d),
                    str(Path(__file__).resolve().parent / "cos-gh"), f"https://github.com/{repo}", "pr", "list",
                    "-R", repo, "--head", branch, "--state", "all", "--json",
                    "state,headRefOid,headRepository,headRepositoryOwner", timeout=timeout) if ok else None
    if prs is None:
        return None
    # A fork's PR from a branch of the same name is not the lead's.
    ours = [p for p in prs if f"{(p.get('headRepositoryOwner') or {}).get('login')}/"
            f"{(p.get('headRepository') or {}).get('name')}".lower() == repo]
    return any(p.get("state") == "OPEN" or p.get("headRefOid") == head.strip() for p in ours)


def running(native):
    """Whether a process on this machine runs the agent session native (its id in the command line: --resume or
    --session-id); None when ps cannot be read."""
    ok, out, _ = run("ps", "-axo", "args=", timeout=10)
    return any(native in line.split() for line in out.splitlines()) if ok else None  # a whole argument, not a path


def request_reviewers(pr, number, who, timeout=None):
    m = re.search(r"github\.com/([^/]+)/([^/]+)/pull/", pr)
    args = [a for r in who for a in ("-f", f"reviewers[]={r}")]
    return bool(m) and run(str(Path(__file__).resolve().parent / "cos-gh"), pr, "api", "-X", "POST",
                           f"repos/{m[1]}/{m[2]}/pulls/{number}/requested_reviewers", *args, timeout=timeout)[0]


def ask(task, text, to, key, env=None, timeout=None):
    """ledger ask with an idempotency key, so a repeated ask reuses its open item; its number, or None."""
    key = re.sub(r"[^A-Za-z0-9._:/@#+=-]", "-", key)[:128]
    ok, out, err = run("ledger", "ask", task, text, "--to", to, "--as", "heartbeat", "--json", "--key", key,
                       env=env, timeout=timeout)
    try:
        item = json.loads(out) if ok else {}
        return int(item.get("n") or item.get("seq"))
    except (ValueError, TypeError, AttributeError):
        print(f"cos: ledger ask {task} --to {to} failed: {err.strip()}", file=sys.stderr)
        return None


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


def refresh_includes(t):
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


def resume_lead(ledger, t, text, timeout=None):
    """Refreshes the lead's include files, then reopens its conversation beside its parent as the task's owner, unless
    its PR is no longer open by then."""
    refresh_includes(t)
    pr = t["fields"].get("pr")
    if pr and pr_state(pr) != "OPEN":
        print(f"cos: {t['id']}: its PR {pr} is not open now, so it is not resumed", file=sys.stderr)
        return False
    owner, beside = t["fields"]["owner"], t["fields"].get("parent_pane")
    resume = ["rex-agents", "resume", "--name", t.get("lead") or t["id"], "--task", text]
    try:
        return leadpane.run(ledger, resume, lambda argv: run(*argv, env=as_conversation(owner), timeout=timeout)[0],
                            owner, beside=beside)
    except (leadpane.Error, OSError) as exc:
        print(f"cos: {t['id']}: no pane to resume it beside: {exc}", file=sys.stderr)
        return False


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
