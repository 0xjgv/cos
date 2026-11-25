#!/usr/bin/env python3
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

try:
    import subs
    from identities import as_conversation, conversation
    from prstate import now_iso, pr_key
except ImportError:
    from . import subs
    from .identities import as_conversation, conversation
    from .prstate import now_iso, pr_key

FRESH_S = 600
REPO = re.compile(r"[\w-][\w.-]*/[\w.-]+")
GIT_VALUE = ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--attr-source",
             "--shallow-file")
GH_VALUE = ("-R", "--repo", "--hostname")
PUSH_VALUE = ("-o", "--push-option", "--repo", "--receive-pack", "--exec")
# github.com over https, ssh://, scp-style, or an ssh host alias (github.com-work), as cos-gh accepts.
GITHUB = re.compile(r"(?:[\w.+-]+://)?(?:[^@/]+@)?github\.com(?:-[\w.-]+)?[:/]")
PR_URL = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/[0-9]+")


def state_root():
    if os.environ.get("LEDGER_DIR"):
        return os.path.dirname(os.path.realpath(os.environ["LEDGER_DIR"]))
    return os.environ.get("COS_STATE") or str(Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "cos")


def claim_path(root, repo, branch):
    name = hashlib.sha256(f"{repo.lower()}\n{branch}".encode()).hexdigest()[:16]
    return Path(root) / ".sessions" / "claims" / f"{name}.json"


def read_claims(root):
    found = {}
    for path in sorted((Path(root) / ".sessions" / "claims").glob("*.json")):
        try:
            c = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if (isinstance(c, dict) and isinstance(c.get("repo"), str) and REPO.fullmatch(c["repo"])
                and isinstance(c.get("branch"), str) and c["branch"] and conversation(c.get("conv"))
                and path == claim_path(root, c["repo"], c["branch"])):
            found[(c["repo"].lower(), c["branch"])] = c
    return found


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


def segments(command, cwd):
    """Each command of a shell line as (words, directory), following `cd`."""
    lex = shlex.shlex(command, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    here, words = cwd, []
    for token in [*lex, ";"]:
        if not re.fullmatch(r"[;&|()<>]+", token):
            words.append(token)
            continue
        if token[0] in "<>" and words and words[-1].isdigit():
            words.pop()  # the fd of 2>&1
        if words[:1] == ["cd"] and len(words) > 1:
            here = os.path.join(here, os.path.expanduser(words[1]))
        yield words, here
        words = []


def pushes(command, cwd):
    return [push for words, here in segments(command, cwd) if (push := git_push(words, here))]


def gh_words(args):
    """gh's subcommand words: its flags (and the values of -R, --repo, --hostname) skipped, as cos/shims/gh does."""
    words, value = [], False
    for w in args:
        if value:
            value = False
        elif w in GH_VALUE:
            value = True
        elif not w.startswith("-"):
            words.append(w)
    return words


def creates_pr(command, cwd):
    """The directory of each `gh pr create` in the line."""
    found = []
    for words, here in segments(command, cwd):
        i = 0
        while i < len(words) and re.match(r"[A-Za-z_]\w*=", words[i]):
            i += 1
        if words[i:i + 1] and os.path.basename(words[i]) == "gh" and gh_words(words[i + 1:])[:2] == ["pr", "create"]:
            found.append(here)
    return found


def proven(here, remote, refspecs):
    head = git(here, "symbolic-ref", "--short", "-q", "HEAD")
    if remote is None:
        remote = head and git(here, "for-each-ref", "--format=%(push:remotename)", f"refs/heads/{head}")
    url = remote and git(here, "remote", "get-url", "--push", remote)
    if not (url and GITHUB.match(url)):
        return []  # a local or other remote never gets a PR on github.com
    default = (git(here, "symbolic-ref", "-q", "--short", f"refs/remotes/{remote}/HEAD") or "").removeprefix(f"{remote}/")
    m = re.search(r"([^/:]+)/([^/:]+?)(?:\.git)?/*$", url)
    repo = f"{m[1]}/{m[2]}".lower() if m else ""
    if not REPO.fullmatch(repo):
        return []
    found = []
    for spec in refspecs or ["HEAD"]:
        src, _, dst = spec.lstrip("+").partition(":")
        dst = head if (dst or src) == "HEAD" else dst or src
        if dst and dst.startswith("refs/heads/"):
            dst = dst[len("refs/heads/"):]
        if not src or not dst or dst.startswith("refs/"):
            continue
        # A push to the default branch opens no PR. Unknown default (no refs/remotes/<r>/HEAD, as after
        # `git remote add`): refuse main and master, the two usual names.
        if (dst == default) if default else dst in ("main", "master"):
            continue
        tracking = f"refs/remotes/{remote}/{dst}"
        entry = git(here, "reflog", "show", "-n1", "--date=unix", "--format=%gd%x00%gs", tracking) or ""
        at = re.search(r"@\{(\d+)\}\x00update by push$", entry)
        shas = (at and time.time() - int(at[1]) < FRESH_S
                and (git(here, "rev-parse", tracking, f"{src}^{{commit}}") or "").split())
        if shas and len(shas) == 2 and shas[0] == shas[1]:
            found.append((repo, dst, shas[0], int(at[1])))
    return found


def reason_address(conv):
    """The Reason address of this conversation, or None: `who --json` as the conversation, its is_me session."""
    exe = os.environ.get("REASON_NETWORK") or str(Path.home() / ".reason/bin/reason-network")
    base = {k: os.environ[k] for k in ("PATH", "HOME", "REASON_NETWORK_HOME") if k in os.environ}
    try:
        done = subprocess.run([exe, "who", "--json"], capture_output=True, text=True, timeout=2,
                              stdin=subprocess.DEVNULL, env=as_conversation(conv, base))
        sessions = json.loads(done.stdout)["sessions"] if done.returncode == 0 else []
        live = [x for x in sessions if x.get("is_me") and x.get("status") != "offline"]
        return max(reversed(live), key=lambda s: s.get("since") or 0).get("address") if live else None
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError, AttributeError):
        return None  # the heartbeat fills the address in


def post_tool(hook, conv):
    command, cwd = hook["tool_input"]["command"], hook["cwd"]
    if not (isinstance(command, str) and isinstance(cwd, str)):
        return
    added = []
    if "push" in command:
        for here, remote, refspecs in pushes(command, cwd):
            worktree = git(here, "rev-parse", "--show-toplevel")
            for repo, branch, sha, pushed in proven(here, remote, refspecs) if worktree else []:
                # shortcut: the first hook to see a push owns it, so a pusher with no hook installed loses
                # its push to the next session that runs `git push` here within FRESH_S; snapshot the
                # reflog in a PreToolUse hook if that happens.
                added.append((repo, branch, worktree, {"sha": sha, "at": pushed}))
    out = hook.get("tool_response")
    # shortcut: tool_response is probably {"stdout": ...} but is unconfirmed (docs checked 2026-11-25); a
    # string is read as the output too. Log one real payload and drop the guess.
    text = out.get("stdout") if isinstance(out, dict) else out
    urls = PR_URL.findall(text) if isinstance(text, str) and "create" in command else []
    creates = creates_pr(command, cwd)
    if creates and not urls:
        log_failure("PostToolUse", ValueError("gh pr create printed no PR URL in tool_response"))
    # One create takes the last URL; several pair with the URLs in order, or none do.
    pairs = zip(creates, urls) if len(creates) == len(urls) else [(creates[0], urls[-1])] if len(creates) == 1 and urls else []
    for here, url in pairs:
        added.append((url, None, git(here, "rev-parse", "--show-toplevel") or cwd, None))
    if not added:
        return
    address = reason_address(conv)

    def write(st):
        for a, branch, worktree, push in added:
            if branch:
                subs.add_branch(st, a, branch, subs.subscriber(conv, address, worktree, "push", push))
            elif not any(s["conv"] == conv and s["status"] == "declined"
                         for s in (st["prs"].get(pr_key(a)) or {}).get("subscribers", [])):
                # add_pr would revive a declined subscriber; only an explicit watch may.
                subs.add_pr(st, a, subs.subscriber(conv, address, worktree, "pr-create"))
    subs.update(write, wait=5)


def session_end(hook, conv):
    if subs.store().exists():
        subs.update(lambda st: subs.set_status(st, conv, "offline", why="session ended"), wait=1)  # SessionEnd has 1.5 s


def session_start(hook, conv):
    if hook.get("source") != "resume" or not subs.store().exists():
        return
    address, packets = reason_address(conv), []

    def back(st):
        subs.set_status(st, conv, "active")
        for entry in [*st["prs"].values(), *st["branches"].values()]:
            for sub in entry["subscribers"]:
                if sub["conv"] == conv and sub["status"] != "declined" and address:
                    sub.update(address=address, address_at=now_iso())
        for url, pr in st["prs"].items():
            mine = any(s["conv"] == conv and s["status"] != "declined" for s in pr["subscribers"])
            # A returning subscriber never takes over a live owner: it replays only an unowned PR's packet.
            if (mine and pr.get("owner") in (None, conv)
                    and isinstance(pr.get("missed"), dict) and isinstance(pr["missed"].get("packet"), str)):
                packets.append(pr["missed"]["packet"])
                subs.set_owner(st, url, conv)
                # The heartbeat records this as the key's delivery, so it does not send the packet again.
                pr["replayed"] = {"key": pr["missed"].get("key"), "conv": conv, "address": address, "at": now_iso()}
                pr["missed"] = None
    subs.update(back, wait=5)
    if packets:
        print("\n\n".join(packets))  # Claude Code adds SessionStart stdout to the resumed session's context


HANDLERS = {"PostToolUse": post_tool, "SessionEnd": session_end, "SessionStart": session_start}


def log_failure(event, err):
    # shortcut: hook.log only grows; rotate it if failures ever pile up.
    line = f"{now_iso()} {event} {type(err).__name__}: {err}".replace("\n", " ")
    try:
        file = Path(state_root()) / ".sessions" / "hook.log"
        file.parent.mkdir(parents=True, exist_ok=True)
        with open(file, "a") as f:
            f.write(line + "\n")
    except OSError:
        pass


def main():
    event = "?"
    try:
        hook = json.load(sys.stdin)
        event = hook["hook_event_name"]
        conv = f"claude-code:{hook.get('session_id') or os.environ.get('CLAUDE_CODE_SESSION_ID') or ''}"
        if conversation(conv) and event in HANDLERS:
            HANDLERS[event](hook, conv)
    except Exception as err:
        log_failure(event, err)


if __name__ == "__main__":
    if sys.argv[1:]:
        print("usage: cos claim-hook", file=sys.stderr)
        sys.exit(2)
    main()
    sys.exit(0)
