#!/usr/bin/env python3
import time

# SessionEnd's budget counts from here, before the imports: on a loaded machine
# the hook took 0.5-1 s to send its first request.
STARTED = time.monotonic()

import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

try:
    import ingress
    import machine
    from identities import address, conversation
    from prstate import now_iso
except ImportError:
    from . import ingress, machine
    from .identities import address, conversation
    from .prstate import now_iso

FRESH_S = 600
END_S = 0.8
WHO_S = 10
REPO = re.compile(r"[\w-][\w.-]*/[\w.-]+")
GITHUB = re.compile(r"(?:^|[@/.])github\.com[^:/]*(?::\d+)?[:/]([^/:]+)/([^/:]+?)(?:\.git)?/*$")
GIT_VALUE = ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--attr-source",
             "--shallow-file")
PUSH_VALUE = ("-o", "--push-option", "--repo", "--receive-pack", "--exec")
# rex-agents' launch flags (RECORDED in rex_agents/core.py) but env, which can hold secrets: the host's record keeps it.
LAUNCH_FLAGS = ("cwd", "model", "effort", "tab", "beside", "new_session", "permission_mode", "disallowed_tools",
                "group", "append_system_prompt", "settings")


def state_root():
    if os.environ.get("LEDGER_DIR"):
        return os.path.dirname(os.path.realpath(os.environ["LEDGER_DIR"]))
    return os.environ.get("COS_STATE") or str(Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "cos")


def git(here, *args):
    try:
        done = subprocess.run(["git", "-C", here, *args], capture_output=True, text=True, timeout=10,
                              stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def git_push(words, here):
    i = 0
    while i < len(words) and re.match(r"[A-Za-z_]\w*=", words[i]):
        i += 1
    if i == len(words) or os.path.basename(words[i]) != "git":
        return None
    i += 1
    while i < len(words) and words[i].startswith("-"):
        if words[i] in GIT_VALUE:
            if words[i] == "-C" and i + 1 < len(words):
                here = os.path.join(here, os.path.expanduser(words[i + 1]))
            i += 1
        i += 1
    if words[i:i + 1] != ["push"]:
        return None
    args, value = [], False
    for w in words[i + 1:]:
        if value:
            value = False
        elif w in ("-d", "--delete"):
            return None
        elif w in PUSH_VALUE:
            value = True
        elif not w.startswith("-"):
            args.append(w)
    return here, (args[0] if args else None), args[1:]


def pushes(command, cwd):
    lex = shlex.shlex(command, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    here, found, words = cwd, [], []
    for token in [*lex, ";"]:
        if not re.fullmatch(r"[;&|()<>]+", token):
            words.append(token)
            continue
        if token[0] in "<>" and words and words[-1].isdigit():
            words.pop()  # the fd of 2>&1
        if words[:1] == ["cd"] and len(words) > 1:
            here = os.path.join(here, os.path.expanduser(words[1]))
        push = git_push(words, here)
        if push:
            found.append(push)
        words = []
    return found


def github_repo(here, remote):
    m = GITHUB.search(git(here, "remote", "get-url", "--push", remote) or "")
    repo = f"{m[1]}/{m[2]}".lower() if m else ""
    return repo if REPO.fullmatch(repo) else ""


def defaults(here, remote):
    head = git(here, "symbolic-ref", "-q", f"refs/remotes/{remote}/HEAD") or ""
    return [head[len(f"refs/remotes/{remote}/"):]] if head else ["main", "master"]


def proven(here, remote, refspecs):
    head = git(here, "symbolic-ref", "--short", "-q", "HEAD")
    if remote is None:
        remote = head and git(here, "for-each-ref", "--format=%(push:remotename)", f"refs/heads/{head}")
    repo = remote and github_repo(here, remote)
    if not repo:
        return []
    default = defaults(here, remote)
    found = []
    for spec in refspecs or ["HEAD"]:
        src, _, dst = spec.lstrip("+").partition(":")
        dst = head if (dst or src) == "HEAD" else dst or src
        if dst and dst.startswith("refs/heads/"):
            dst = dst[len("refs/heads/"):]
        if not src or not dst or dst.startswith("refs/") or dst in default:
            continue
        tracking = f"refs/remotes/{remote}/{dst}"
        entry = git(here, "reflog", "show", "-n1", "--date=unix", "--format=%gd%x00%gs", tracking) or ""
        at = re.search(r"@\{(\d+)\}\x00update by push$", entry)
        shas = (at and time.time() - int(at[1]) < FRESH_S
                and (git(here, "rev-parse", tracking, f"{src}^{{commit}}") or "").split())
        if shas and len(shas) == 2 and shas[0] == shas[1]:
            found.append((repo, dst, shas[0], int(at[1])))
    return found


def first(root, repo, branch, sha, pushed):
    seen = Path(root) / ".sessions" / "pushes"
    seen.mkdir(parents=True, exist_ok=True)
    for old in seen.iterdir():
        try:
            if old.stat().st_mtime < time.time() - FRESH_S:
                old.unlink()
        except OSError:
            pass
    try:
        (seen / hashlib.sha256(f"{repo}\n{branch}\n{sha}\n{pushed}".encode()).hexdigest()[:16]).open("x").close()
    except FileExistsError:
        return False
    return True


def log(line):
    path = Path(state_root()) / ".sessions" / "hook.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        f.write(f"{now_iso()} {line}\n")


def subscribed(conv, status, timeout, with_pinned=False):
    found = []
    for row in ingress.query("SELECT service_key, value_utf8 FROM state WHERE service_name = 'PR' AND key = 'subscribers' "
                             f"AND strpos(value_utf8, {ingress.lit(json.dumps(conv))}) > 0", timeout=timeout):
        try:
            subs = json.loads(row["value_utf8"])
        except (KeyError, TypeError, ValueError):
            continue
        if isinstance(subs, list) and any(isinstance(s, dict) and (s.get("conv"), s.get("status")) == (conv, status)
                                          and (with_pinned or not s.get("pinned")) for s in subs):
            found.append(row["service_key"])
    return found


def ended(conv):
    stop = STARTED + END_S
    left = lambda: max(stop - time.monotonic(), 0.01)
    for key in subscribed(conv, "active", left(), with_pinned=True):
        ingress.send("PR", key, "session", {"conv": conv, "live": False}, timeout=left())


def own_address(conv):
    """This session's Reason address, which only its own machine resolves, so the orchestrator can reach it."""
    found = address(conv, WHO_S)
    return {"address": found} if found else {}


def recipe(cwd):
    """What reopens this session on its own machine: rex-agents' record of its launch (REX_AGENTS_RECORD) when it
    launched it, CLAUDE_CONFIG_DIR, the cwd and this machine."""
    record = os.environ.get("REX_AGENTS_RECORD") or ""
    try:
        rec = json.loads(Path(record).read_text()) if record else {}
    except (OSError, ValueError):
        rec = {}
    rec = rec if isinstance(rec, dict) else {}
    flags = {k: rec[k] for k in LAUNCH_FLAGS if k in rec}
    return {"name": Path(record).stem if rec else None, "launcher": None, "harness": "claude-code",
            "cwd": rec["cwd"] if isinstance(rec.get("cwd"), str) else cwd,
            "config_dir": os.environ.get("CLAUDE_CONFIG_DIR") or None, "recorded": flags or None,
            "machine": machine.read()}


def remember(conv, cwd, mine):
    """Owner.remember: the session's own address, Rex pane and recipe, which only its machine knows."""
    pane = {"session": os.environ.get("REX_SESSION") or "", "block": os.environ.get("REX_BLOCK") or ""}
    ingress.send("Owner", conv, "remember", {**mine, **({"pane": pane} if all(pane.values()) else {}),
                                             "recipe": recipe(cwd)})


def task_of():
    """{ledger, id}: the ledger task this session's environment names (LEDGER or LEDGER_DIR, and LEDGER_AS), or
    None; the chief (driver) has none."""
    ledger = os.environ.get("LEDGER") or (os.environ.get("LEDGER_DIR") and
                                          os.path.basename(os.path.realpath(os.environ["LEDGER_DIR"])))
    task = {"ledger": ledger, "id": os.environ.get("LEDGER_AS") or ""} if ledger else None
    if task and (task["id"] == "driver" or not all(re.fullmatch(r"[\w.-]+", v, re.ASCII) for v in task.values())):
        return None
    return task


def started(conv, task, source, cwd):
    """A task session's start: at its first start (startup) it claims the task while the task names no
    conversation, so a conv cleared by hand stays cleared when that session is resumed; each start remembers it."""
    if source == "startup":
        ingress.send("Ledger", task["ledger"], "append",
                     {"argv": ["set", task["id"], "--if", "conv=", f"conv={conv}"], "actor": task["id"]},
                     idem=f"conv:{task['ledger']}/{task['id']}:{conv}")
    remember(conv, cwd, own_address(conv))


def resumed(conv):
    keys = subscribed(conv, "offline", 5)
    mine = own_address(conv) if keys else {}
    for key in keys:
        got = ingress.call("PR", key, "session", {"conv": conv, "live": True, **mine})
        if isinstance(got, dict) and isinstance(got.get("packet"), str):
            print(f"cos: a WAKE for {key} came while this session was closed:\n{got['packet']}")


def main():
    hook = json.load(sys.stdin)
    conv = f"claude-code:{hook.get('session_id') or os.environ.get('CLAUDE_CODE_SESSION_ID') or ''}"
    event = hook.get("hook_event_name")
    if event in ("SessionStart", "SessionEnd"):
        if not conversation(conv):
            return
        task = task_of() if event == "SessionStart" else None
        try:
            if task:
                started(conv, task, hook.get("source"), hook.get("cwd") if isinstance(hook.get("cwd"), str) else "")
            if event == "SessionEnd" or hook.get("source") == "resume":
                (ended if event == "SessionEnd" else resumed)(conv)
        except ingress.Error as e:
            log(f"{conv} {event}: {e}")
        return
    command, cwd = hook["tool_input"]["command"], hook["cwd"]
    if not (isinstance(command, str) and "push" in command and isinstance(cwd, str)):
        return
    if not conversation(conv):
        return
    root = state_root()
    # A task's push names it, so its PR pins this session for the task before any read.
    task = task_of()
    mine = None
    for here, remote, refspecs in pushes(command, cwd):
        worktree = git(here, "rev-parse", "--show-toplevel")
        for repo, branch, sha, pushed in proven(here, remote, refspecs) if worktree else []:
            # shortcut: the first hook to see a push owns it, so a pusher with no hook installed loses
            # its push to the next session that runs `git push` here within FRESH_S; snapshot the
            # reflog in a PreToolUse hook if that happens.
            if not first(root, repo, branch, sha, pushed):
                continue
            mine = own_address(conv) if mine is None else mine
            sub = {"conv": conv, **mine, "worktree": worktree, "via": "push", "push": {"sha": sha, "at": pushed},
                   **({"task": task} if task else {})}
            try:
                ingress.send("Branch", f"{repo} {branch}", "subscribe", {"sub": sub},
                             idem=f"sub:{repo}:{branch}:{conv}:{sha}:{pushed}")
                remember(conv, worktree, mine)
            except ingress.Error as e:
                log(f"{conv} {repo} {branch} {sha}: {e}")


if __name__ == "__main__":
    if sys.argv[1:]:
        print("usage: cos claim-hook", file=sys.stderr)
        sys.exit(2)
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
