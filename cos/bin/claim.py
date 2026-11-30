#!/usr/bin/env python3
import time

# SessionEnd's and Stop's budgets count from here, before the imports: on a loaded machine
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

if __package__:
    from . import ingress
    from .herdr import HC_LOCATION, HerdrError, label_conversation, valid_hc_location
    from .identities import conversation
    from .prstate import now_iso
else:
    import ingress
    from herdr import HC_LOCATION, HerdrError, label_conversation, valid_hc_location
    from identities import conversation
    from prstate import now_iso

FRESH_S = 600
END_S = 0.8
STOP_S = 1.5
REPO = re.compile(r"[\w-][\w.-]*/[\w.-]+")
GITHUB = re.compile(r"(?:^|[@/.])github\.com[^:/]*(?::\d+)?[:/]([^/:]+)/([^/:]+?)(?:\.git)?/*$")
GIT_VALUE = ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--attr-source",
             "--shallow-file")
PUSH_VALUE = ("-o", "--push-option", "--repo", "--receive-pack", "--exec")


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


def hc_where():
    route = {"hc_name": os.environ.get("COS_HC_NAME", ""), "hc_terminal": os.environ.get("HC_TERMINAL_ID", ""),
             "hc_machine": os.environ.get("COS_HC_MACHINE", ""), "hc_launch": os.environ.get("COS_HC_LAUNCH", "")}
    return dict(route, person="", pane=route["hc_name"]) if valid_hc_location(route) else None


def rex_block(value):
    return isinstance(value, str) and re.fullmatch(r"block:[a-zA-Z0-9_-]+", value)


def hc_pane(route):
    """The verified launch's recorded Rex viewer, or the shared name when headless."""
    task = os.environ.get("LEDGER_AS")
    if os.environ.get("COS_ROLE") == "lead" and task and os.environ.get("LEDGER_DIR"):
        try:
            result = subprocess.run(["ledger", "show", "--json", task], capture_output=True, text=True,
                                    timeout=2, stdin=subprocess.DEVNULL)
            entry = json.loads(result.stdout) if result.returncode == 0 else {}
            fields = entry.get("fields") or {}
            if (entry.get("id"), entry.get("lead") or entry.get("id")) == (task, route["hc_name"]) \
                    and fields.get("runner") == "hc" \
                    and all(fields.get(f"lead_{key}") == route[f"hc_{key}"] for key in ("machine", "terminal", "launch")):
                pane = fields.get("lead_pane")
                if rex_block(pane):
                    return pane
        except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
            pass
    block = os.environ.get("REX_BLOCK")
    if os.environ.get("COS_ROLE") == "chief" and rex_block(block):
        try:
            result = subprocess.run(["rex", "--autostart=false", "block", "inspect", block, "--json"],
                                    capture_output=True, text=True, timeout=2, stdin=subprocess.DEVNULL)
            if result.returncode == 0 and json.loads(result.stdout).get("block", {}).get("label") == route["hc_name"]:
                return block
        except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
            pass
    return route["hc_name"]


def where(cwd, conv=None, *, session_start=False):
    """The session location used to deliver PR events."""
    if os.environ.get("COS_HC_NAME"):
        if not (route := hc_where()):
            raise ingress.Error("incomplete Herdr session location")
        if conv:
            try:
                label_conversation(route, conv, session_start=session_start)
            except HerdrError as exc:
                raise ingress.Error(f"Herdr did not register {conv}: {exc}") from exc
        return dict(route, cwd=os.path.realpath(cwd), pane=hc_pane(route))
    try:
        person = json.loads((Path(state_root()) / "machine.json").read_text()).get("person")
    except (OSError, ValueError, AttributeError):
        person = None
    if not (isinstance(person, str) and person):
        reason = os.environ.get("REASON_NETWORK") or str(Path.home() / ".reason/bin/reason-network")
        try:
            person = json.loads(subprocess.run([reason, "who", "--json"], capture_output=True, text=True, timeout=10,
                                               stdin=subprocess.DEVNULL).stdout).get("person")
        except (OSError, subprocess.TimeoutExpired, ValueError, AttributeError):
            person = None
    return {"person": person if isinstance(person, str) else "", "pane": os.environ.get("REX_BLOCK") or "",
            "cwd": os.path.realpath(cwd)}


def remember_conversation(route, conv):
    task = os.environ.get("LEDGER_AS")
    if os.environ.get("COS_ROLE") != "lead" or not task or not os.environ.get("LEDGER_DIR"):
        return
    try:
        result = subprocess.run(["ledger", "set", task, "--as", "directory", "--if", "runner=hc",
                                 "--if", f"lead_launch={route['hc_launch']}", f"lead_conversation={conv}"],
                                capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        log(f"could not record {conv} on {task}: {exc}")
        return
    if result.returncode:
        log(f"could not record {conv} on {task}: {result.stderr.strip()}")


def subscribed(conv, statuses, timeout, obj="PR"):
    found = []
    for row in ingress.query(f"SELECT service_key, value_utf8 FROM state WHERE service_name = {ingress.lit(obj)} "
                             "AND key = 'subscribers' "
                             f"AND strpos(value_utf8, {ingress.lit(json.dumps(conv))}) > 0", timeout=timeout):
        try:
            subs = json.loads(row["value_utf8"])
        except (KeyError, TypeError, ValueError):
            continue
        if any(s["conv"] == conv and s["status"] in statuses for s in ingress.subscribers({"subscribers": subs})):
            found.append(row["service_key"])
    return found


def ended(conv):
    stop = STARTED + END_S
    left = lambda: max(stop - time.monotonic(), 0.01)
    route = hc_where()
    if os.environ.get("COS_HC_NAME") and not route:
        return
    ended_at = {key: route[key] for key in HC_LOCATION} if route else {}
    for key in subscribed(conv, ("active",), left()):
        ingress.send("PR", key, "session", {"conv": conv, "live": False, **ended_at}, timeout=left())


def stopped(conv):
    """Owner.stop names each wake the session leaves unanswered: one stops.jsonl row each, and with its reason the
    stop is refused."""
    got = ingress.call("Owner", conv, "stop", timeout=max(STARTED + STOP_S - time.monotonic(), 0.01))
    owed = got.get("owed") if isinstance(got, dict) else None
    if not isinstance(owed, list):
        raise ingress.Error(f"Owner.stop answered {str(got)[:300]}")
    reason = got["reason"] if isinstance(got.get("reason"), str) else None
    if owed:
        path = Path(state_root()) / ".sessions" / "stops.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a") as f:
            f.write("".join(json.dumps({"v": 1, "at": now_iso(), "conv": conv, "pr": o["pr"], "key": o["key"],
                                        "flags": o["flags"], "blocked": bool(reason)}) + "\n" for o in owed))
    if reason:
        print(json.dumps({"decision": "block", "reason": reason}))


def resumed(conv, cwd):
    at = where(cwd, conv, session_start=True)
    request = {"conv": conv, "live": True, **at}
    if at.get("hc_name"):
        remember_conversation(at, conv)
        for branch in subscribed(conv, ("active", "offline"), 5, "Branch"):
            got = ingress.call("Branch", branch, "session", request)
            if isinstance(got, dict) and isinstance(got.get("packet"), str):
                print(f"cos: a WAKE for {got['pr']} came while this session was closed:\n{got['packet']}")
    for key in subscribed(conv, ("active", "offline"), 5):
        got = ingress.call("PR", key, "session", request)
        if isinstance(got, dict) and isinstance(got.get("packet"), str):
            print(f"cos: a WAKE for {key} came while this session was closed:\n{got['packet']}")


def main(kind="claude-code"):
    hook = json.load(sys.stdin)
    managed = bool(os.environ.get("COS_HC_NAME"))
    env_id = "CODEX_THREAD_ID" if kind == "codex" else "CLAUDE_CODE_SESSION_ID"
    conv = f"{kind}:{hook.get('session_id') or os.environ.get(env_id) or ''}"
    event = hook.get("hook_event_name")
    if event in ("SessionStart", "SessionEnd", "Stop"):
        # A subagent's session events are not its lead's. Its pushes are: they carry the lead's session_id.
        if managed and hook.get("agent_id"):
            return
        # A stop the gate refused comes back with stop_hook_active: it stands.
        wanted = {"SessionStart": managed or hook.get("source") == "resume", "SessionEnd": True,
                  "Stop": not hook.get("stop_hook_active")}[event]
        if conversation(conv) and wanted:
            try:
                if event == "Stop":
                    stopped(conv)
                elif event == "SessionEnd":
                    ended(conv)
                else:
                    resumed(conv, hook.get("cwd") or os.getcwd())
            except ingress.Error as e:
                log(f"{conv} {event}: {e}")
        return
    tool = hook.get("tool_input") or {}
    command = tool.get("command") or (tool.get("cmd") if kind == "codex" else None)
    cwd = (tool.get("workdir") if kind == "codex" else None) or hook.get("cwd")
    if not (isinstance(command, str) and "push" in command and isinstance(cwd, str)):
        return
    if not conversation(conv):
        return
    root, at = state_root(), None
    for here, remote, refspecs in pushes(command, cwd):
        worktree = git(here, "rev-parse", "--show-toplevel")
        for repo, branch, sha, pushed in proven(here, remote, refspecs) if worktree else []:
            try:
                if managed and at is None:
                    at = where(cwd, conv)
                    remember_conversation(at, conv)
                # shortcut: the first hook to see a push owns it, so a pusher with no hook installed loses
                # its push to the next session that runs `git push` here within FRESH_S; snapshot the
                # reflog in a PreToolUse hook if that happens.
                if not first(root, repo, branch, sha, pushed):
                    continue
                at = at or where(cwd, conv)
                sub = {"conv": conv, "worktree": worktree, "via": "push", "push": {"sha": sha, "at": pushed}, **at}
                ingress.send("Branch", f"{repo} {branch}", "subscribe", {"sub": sub},
                             idem=f"sub:{repo}:{branch}:{conv}:{sha}:{pushed}")
            except ingress.Error as e:
                log(f"{conv} {repo} {branch} {sha}: {e}")


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["codex"]):
        print("usage: cos claim-hook [codex]", file=sys.stderr)
        sys.exit(2)
    try:
        main("codex" if sys.argv[1:] else "claude-code")
    except Exception:
        pass
    sys.exit(0)
