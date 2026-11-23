#!/usr/bin/env python3
"""cos claim-hook: record the session that pushed a branch, so the heartbeat wakes it for the PR.

A Claude Code PostToolUse hook on Bash runs it with the hook's JSON on stdin. For each `git push`
the command ran, git must show the push: the remote-tracking ref's newest reflog entry is
`update by push`, under FRESH_S old, and the ref names the commit that was pushed. Each pushed
branch gets <state root>/.sessions/claims/<name>.json; the last push wins. It never stores the
command, prints nothing and exits 0 on any error, so a wrong parse only misses a claim.
"""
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
    from identities import conversation
    from prstate import now_iso, save
except ImportError:
    from .identities import conversation
    from .prstate import now_iso, save

FRESH_S = 600
REPO = re.compile(r"[\w-][\w.-]*/[\w.-]+")
GIT_VALUE = ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--attr-source",
             "--shallow-file")  # the global options cos/shims/git skips the value of
PUSH_VALUE = ("-o", "--push-option", "--repo", "--receive-pack", "--exec")


def state_root():
    if os.environ.get("LEDGER_DIR"):
        return os.path.dirname(os.path.realpath(os.environ["LEDGER_DIR"]))
    return os.environ.get("COS_STATE") or str(Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "cos")


def claim_path(root, repo, branch):
    name = hashlib.sha256(f"{repo.lower()}\n{branch}".encode()).hexdigest()[:16]
    return Path(root) / ".sessions" / "claims" / f"{name}.json"


def read_claims(root):
    """Each well-formed claim, keyed by (repo, branch)."""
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
    """(dir, remote or None, refspecs) when words run `git push`, else None."""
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
    """Each `git push` in a shell command, its dir resolved through `cd` and `-C` from cwd."""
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


def proven(here, remote, refspecs):
    """(repo, branch, sha) for each branch this push updated, as git shows it."""
    head = git(here, "symbolic-ref", "--short", "-q", "HEAD")
    if remote is None:
        remote = head and git(here, "for-each-ref", "--format=%(push:remotename)", f"refs/heads/{head}")
    url = remote and git(here, "remote", "get-url", "--push", remote)
    m = url and re.search(r"([^/:]+)/([^/:]+?)(?:\.git)?/*$", url)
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
        tracking = f"refs/remotes/{remote}/{dst}"
        entry = git(here, "reflog", "show", "-n1", "--date=unix", "--format=%gd%x00%gs", tracking) or ""
        at = re.search(r"@\{(\d+)\}\x00update by push$", entry)
        shas = (at and time.time() - int(at[1]) < FRESH_S
                and (git(here, "rev-parse", tracking, f"{src}^{{commit}}") or "").split())
        if shas and len(shas) == 2 and shas[0] == shas[1]:
            found.append((repo, dst, shas[0]))
    return found


def main():
    hook = json.load(sys.stdin)
    command, cwd = hook["tool_input"]["command"], hook["cwd"]
    if not (isinstance(command, str) and "push" in command and isinstance(cwd, str)):
        return
    conv = f"claude-code:{hook.get('session_id') or os.environ.get('CLAUDE_CODE_SESSION_ID') or ''}"
    if not conversation(conv):
        return
    root = state_root()
    for here, remote, refspecs in pushes(command, cwd):
        worktree = git(here, "rev-parse", "--show-toplevel")
        for repo, branch, sha in proven(here, remote, refspecs) if worktree else []:
            save(claim_path(root, repo, branch), {"v": 1, "repo": repo, "branch": branch, "conv": conv,
                                                  "worktree": worktree, "sha": sha, "at": now_iso(), "via": "push"})


if __name__ == "__main__":
    try:
        main()
    except Exception:  # a hook must never disturb the session it runs in
        pass
    sys.exit(0)
