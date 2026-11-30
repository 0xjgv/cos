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
from urllib.parse import quote

try:
    import ingress
    from identities import conversation
    from prstate import now_iso
except ImportError:
    from . import ingress
    from .identities import conversation
    from .prstate import now_iso

FRESH_S = 600
END_S = 0.8
STOP_S = 1.5
REPO = re.compile(r"[\w-][\w.-]*/[\w.-]+")
GITHUB = re.compile(r"(?:^|[@/.])github\.com[^:/]*(?::\d+)?[:/]([^/:]+)/([^/:]+?)(?:\.git)?/*$")
GIT_VALUE = ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--attr-source",
             "--shallow-file")
PUSH_VALUE = ("-o", "--push-option", "--repo", "--receive-pack", "--exec")
CONTINUED = re.compile(r"(?<!\\)((?:\\\\)*)\\\n")
HEREDOC = re.compile(r"(?<!<)<<(-?)(?!<)\s*\\?(?:'([^']+)'|\"([^\"]+)\"|([\w.-]+))")


def state_root():
    if os.environ.get("LEDGER_DIR"):
        return os.path.dirname(os.path.realpath(os.environ["LEDGER_DIR"]))
    return os.environ.get("COS_STATE") or str(Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "cos")


def end_mark(conv):
    """The file a clean SessionEnd of conv leaves, holding its reason, and its next SessionStart removes: cos revive
    --auto never resumes a session that exited cleanly. A hangup (a closed or killed pane) ends with reason other,
    which is not clean."""
    return Path(state_root()) / ".sessions" / "ended" / quote(conv, safe=":")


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


def tokens(text):
    lex = shlex.shlex(text, posix=True, punctuation_chars=";&|()<>\n")
    lex.whitespace, lex.whitespace_split = " \t\r", True
    try:
        return list(lex)
    except ValueError:
        return []


def scan(lexed, here, found, cd=True):
    words = []
    for token in [*lexed, ";"]:
        if not re.fullmatch(r"[;&|()<>\n]+", token):
            words.append(token)
            continue
        if token[0] in "<>" and words and words[-1].isdigit():
            words.pop()  # the fd of 2>&1
        if cd and words[:1] == ["cd"] and len(words) > 1:
            here = os.path.join(here, os.path.expanduser(words[1]))
        push = git_push(words, here)
        if push and push not in found:
            found.append(push)
        words = []
    return here


def bodies(lines):
    """The indexes of lines inside a heredoc, terminator included: a `cd` there is text, not a move.
    shortcut: a quoted `<< word` reads as a heredoc, which only stops later lines from moving the cwd."""
    inside, ends = set(), []
    for i, line in enumerate(lines):
        if ends:
            inside.add(i)
            tabs, end = ends[0]
            if (line.lstrip("\t") if tabs else line) == end:
                ends.pop(0)
            continue
        for m in HEREDOC.finditer(line):
            if line[:m.start()].count("$((") <= line[:m.start()].count("))"):
                ends.append((m[1] == "-", m[2] or m[3] or m[4]))
    return inside


def pushes(command, cwd):
    """The command lexes whole, so a quote may span lines, and each line lexes alone, so a heredoc body or a comment
    that breaks the whole costs only its own line; proven() drops a push such text names that did not happen."""
    text, found = CONTINUED.sub(r"\1", command), []
    scan(tokens(text), cwd, found)
    here, lines = cwd, text.split("\n")
    inside = bodies(lines)
    for i, line in enumerate(lines):
        here = scan(tokens(line), here, found, cd=i not in inside)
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


def where(cwd):
    """This session's machine (its Reason person: machine.json's, else reason-network who's), its Rex pane (REX_BLOCK)
    and its real cwd, for its PR entries: the orchestrator delivers each wake through that machine's cos-actions."""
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


def subscribed(conv, statuses, timeout):
    found = []
    for row in ingress.query("SELECT service_key, value_utf8 FROM state WHERE service_name = 'PR' AND key = 'subscribers' "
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
    for key in subscribed(conv, ("active",), left()):
        ingress.send("PR", key, "session", {"conv": conv, "live": False}, timeout=left())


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
    at = where(cwd)
    for key in subscribed(conv, ("active", "offline"), 5):
        got = ingress.call("PR", key, "session", {"conv": conv, "live": True, **at})
        if isinstance(got, dict) and isinstance(got.get("packet"), str):
            print(f"cos: a WAKE for {key} came while this session was closed:\n{got['packet']}")


def main():
    hook = json.load(sys.stdin)
    conv = f"claude-code:{hook.get('session_id') or os.environ.get('CLAUDE_CODE_SESSION_ID') or ''}"
    event = hook.get("hook_event_name")
    if event in ("SessionStart", "SessionEnd", "Stop"):
        # A stop the gate refused comes back with stop_hook_active: it stands.
        wanted = {"SessionStart": hook.get("source") == "resume", "SessionEnd": True,
                  "Stop": not hook.get("stop_hook_active")}[event]
        if conversation(conv) and event != "Stop":
            mark = end_mark(conv)
            try:
                if event == "SessionEnd" and hook.get("reason") != "other":
                    mark.parent.mkdir(parents=True, exist_ok=True)
                    mark.write_text(str(hook.get("reason") or ""))
                elif mark.exists():
                    mark.unlink()
            except OSError as e:
                log(f"{conv} {event}: {e}")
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
    command, cwd = hook["tool_input"]["command"], hook["cwd"]
    if not (isinstance(command, str) and "push" in command and isinstance(cwd, str)):
        return
    if not conversation(conv):
        return
    root, at = state_root(), None
    for here, remote, refspecs in pushes(command, cwd):
        worktree = git(here, "rev-parse", "--show-toplevel")
        for repo, branch, sha, pushed in proven(here, remote, refspecs) if worktree else []:
            # shortcut: the first hook to see a push owns it, so a pusher with no hook installed loses
            # its push to the next session that runs `git push` here within FRESH_S; snapshot the
            # reflog in a PreToolUse hook if that happens.
            if not first(root, repo, branch, sha, pushed):
                continue
            at = at or where(cwd)
            sub = {"conv": conv, "worktree": worktree, "via": "push", "push": {"sha": sha, "at": pushed}, **at}
            try:
                ingress.send("Branch", f"{repo} {branch}", "subscribe", {"sub": sub},
                             idem=f"sub:{repo}:{branch}:{conv}:{sha}:{pushed}")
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
