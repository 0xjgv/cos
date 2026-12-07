#!/usr/bin/env python3
"""cos overlap [--repo <dir>] --brief <file> | <path>...: which open work of a repo touches the files a lead's brief
names, the one lookup (overlaps()) that `cos start` refuses on and a session drafting a brief runs first.

A path given or listed shares with another when they are equal or one is a directory above the other; the shared path
printed is the longer. Matching is on the text, so a directory covers what lies under it and a new file that exists
nowhere yet still matches. The work it reads, on git and the ledger only (no fetch, no GitHub):
  each open task on the board whose `repo` is the same repository (one git common directory):
    declared     the `files:` line of the brief its `brief` field names, read now through spec.py; none when that
                 file is missing or unreadable;
    committed    the files its `branch` (the local branch, else origin's) changed since its merge-base with the default
                 branch;
    uncommitted  the files its `worktree`, when it is a checkout of the same repository, holds changed, staged or
                 untracked, less, while a merge is in progress there, each file that merge brings in and the worktree
                 holds as the merge's head has it, so a worktree merging the default branch reports none of that
                 branch's files and still reports its own edit to one of them;
  each worktree of the repo whose directory exists, on a branch that is not the default branch and that no task of the
  same repository on the board names, open or ended, as `other`, read for committed and uncommitted files the same
  way. A branch with no worktree is never read.
The default branch is the first of origin/HEAD, origin/main, origin/master, main and master that resolves. A git read
that fails or times out is an error (GitError), never "no files"; a missing ref, worktree directory or merge is none.

It prints one line per task or other that shares a path, tasks first, each kind by name:
  <task>: <path> (<source>[, <source>]), <path> (...)
  other: <branch> at <worktree>: <path> (...)
`cos overlap` reads the ledger of --repo (default: the current directory) as `cos flag` resolves a directory, whatever
LEDGER_DIR says. --brief takes its paths from the brief's `files:` line and leaves out the open task whose brief is
that file, or a `.recover-<n>.md` brief cos start --recover wrote from it; paths given are read as that line's words
are. It writes nothing. Exit 0 with no line, 1 with one or more (task or other), 2 for a usage error, a bad path, a
brief with no `files:` line, a ledger it cannot resolve, a board it cannot read or a git read that fails.

cos start runs start() before any change, --dry-run included, and refuses (exit 1) while an open task of its ledger
shares a path with the brief and no decision names it, or a git read fails; it prints the ledger fields that record
the decisions this run changes.

Runs under the system python3 (3.9); stdlib only.
"""
import argparse
import os
import re
import subprocess
import sys
from collections import namedtuple
from contextlib import contextmanager

import effects
import flag
import spec

USAGE = """usage: cos overlap [--repo <dir>] --brief <file>
       cos overlap [--repo <dir>] <path>..."""
SOURCES = ("declared", "committed", "uncommitted")
ENDED = ("done", "dropped")
DEFAULTS = ("refs/remotes/origin/HEAD", "refs/remotes/origin/main", "refs/remotes/origin/master", "refs/heads/main",
            "refs/heads/master")
# A caller's git context (a hook's GIT_DIR, say) would point every lookup at its repository instead of the one named.
CONTEXT = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_PREFIX")
RECOVERED = re.compile(r"^(.*)\.recover-[0-9]+\.md$")
# kind: task or other; name: the task or the branch; where: an other's worktree; shared: {path: [source]}, by path.
Hit = namedtuple("Hit", "kind name where shared")


class GitError(Exception):
    """A git lookup that failed or timed out, so what open work touches is unknown."""


def git(where, *args, missing=False):
    """git's output in where, decoded so a path of any bytes survives; None when missing and git exits 1 (no such
    ref); GitError for any other failure or a timeout. It writes nothing: no index refresh, no optional lock, no fetch,
    no prompt."""
    env = {k: v for k, v in os.environ.items() if k not in CONTEXT}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1")
    command = ("git", "-C", where, "-c", "diff.autoRefreshIndex=false", "-c", "diff.relative=false", *args)
    what = f"git {' '.join(args)} in {where}"
    try:
        done = subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL, env=env, timeout=effects.GIT_S)
    except subprocess.TimeoutExpired:
        raise GitError(f"{what} timed out after {effects.GIT_S} s") from None
    except OSError as e:
        raise GitError(f"{what}: {e}") from None
    if missing and done.returncode == 1:
        return None
    if done.returncode:
        err = done.stderr.decode(errors="replace").strip().splitlines()
        raise GitError(f"{what} failed: {err[-1] if err else f'exit {done.returncode}'}")
    return done.stdout.decode(errors="surrogateescape")


@contextmanager
def naming(what):
    """A GitError raised inside, its message led by what."""
    try:
        yield
    except GitError as e:
        raise GitError(f"{what}: {e}") from None


def names(where, *args):
    """The NUL-separated paths git prints for args in where."""
    return set(filter(None, git(where, *args).split("\0")))


def diff(where, *revisions):
    return names(where, "diff", "--name-only", "--no-renames", "-z", *revisions, "--")


def resolves(where, ref):
    return git(where, "rev-parse", "-q", "--verify", ref, missing=True) is not None


def common(where):
    """The repository where is in, as its git common directory, so its checkout, a worktree of it and a folder in
    either are one."""
    return os.path.realpath(git(where, "rev-parse", "--path-format=absolute", "--git-common-dir").rstrip("\n"))


def default_branch(repo):
    """(the default branch's ref, its branch name), or (None, None) when none resolves."""
    ref = next((r for r in DEFAULTS if resolves(repo, r)), None)
    return ref, ref and git(repo, "rev-parse", "--abbrev-ref", ref).rstrip("\n").removeprefix("origin/")


def declared(brief):
    if not brief:
        return []
    try:
        with open(brief, encoding="utf-8", errors="replace") as f:
            return spec.files(f.read())[0]
    except OSError:
        return []


def committed(repo, base, branch):
    if not (base and branch):
        return set()
    ref = next((r for r in (f"refs/heads/{branch}", f"refs/remotes/origin/{branch}") if resolves(repo, r)), None)
    return diff(repo, f"{base}...{ref}") if ref else set()


def uncommitted(worktree):
    found = diff(worktree, "HEAD") | diff(worktree, "--cached", "HEAD") \
        | names(worktree, "ls-files", "--others", "--exclude-standard", "-z")
    if resolves(worktree, "MERGE_HEAD"):
        found -= diff(worktree, "HEAD...MERGE_HEAD") - diff(worktree, "MERGE_HEAD")
    return found


def worktrees(repo):
    """(path, branch) of each worktree of repo whose directory exists, checked out on a branch."""
    found, where = [], None
    for field in git(repo, "worktree", "list", "--porcelain", "-z").split("\0"):
        if field.startswith("worktree "):
            where = field[len("worktree "):]
        elif field.startswith("branch refs/heads/") and os.path.isdir(where):
            found.append((where, field[len("branch refs/heads/"):]))
    return found


def shared(paths, found):
    """{path: [source]} for each pair of a path of paths and one found under a source that share, by path."""
    out = {}
    for source in SOURCES:
        for other in found.get(source, ()):
            for path in paths:
                if path == other or other.startswith(path + "/") or path.startswith(other + "/"):
                    out.setdefault(max(path, other, key=len), set()).add(source)
    return {path: sorted(out[path], key=SOURCES.index) for path in sorted(out)}


def overlaps(board, repo, paths, skip=None):
    """The Hits of repo's open work on paths: each open task of board (a ledger's `board --all --json`) in repo's
    repository but skip, then each worktree on a branch no task of board in that repository names. GitError, naming
    the task or worktree, when a git read fails."""
    repo = git(repo, "rev-parse", "--show-toplevel").rstrip("\n")
    mine, (base, base_name), seen = common(repo), default_branch(repo), {}

    def ours(where):
        """Whether where is a directory in repo's repository; a missing one is not."""
        if where not in seen:
            seen[where] = bool(where) and os.path.isdir(where) and common(where) == mine
        return seen[where]

    def read(brief, branch, worktree):
        return shared(paths, {"declared": declared(brief), "committed": committed(repo, base, branch),
                              "uncommitted": uncommitted(worktree) if ours(worktree) else ()})

    fields, hits = [t.get("fields") or {} for t in board["tasks"]], []
    for t, f in zip(board["tasks"], fields):
        with naming(f"task {t.get('id')}"):
            if t.get("state") not in ENDED and t.get("id") != skip and ours(f.get("repo")):
                hits.append(Hit("task", t["id"], None, read(f.get("brief"), f.get("branch"), f.get("worktree"))))
    for where, branch in worktrees(repo):
        with naming(f"other {branch} at {where}"):
            if branch != base_name and not any(f.get("branch") == branch and ours(f.get("repo")) for f in fields):
                hits.append(Hit("other", branch, where, read(None, branch, where)))
    return sorted((h for h in hits if h.shared), key=lambda h: (h.kind != "task", h.name))


def line(hit):
    head = f"{hit.name}:" if hit.kind == "task" else f"other: {hit.name} at {hit.where}:"
    return head + " " + ", ".join(f"{path} ({', '.join(sources)})" for path, sources in hit.shared.items())


def refuse(*lines):
    print(*lines, sep="\n", file=sys.stderr)
    return 1


def start(argv):
    """cos start's check: start(<lead> <repo> <branch> <brief> [--after <task>] [--beside <task>]...), LEDGER_DIR the
    ledger. A flag naming a done or dropped task is dropped. The newest choice wins: --after X sets after= to X and
    takes X out of beside=; --beside X adds X to beside= and clears an after= of X. A task is decided when it is the
    lead's after= or among its beside= (the task's fields, changed by the flags), or its own after= or beside= names
    the lead. Refuses (exit 1, on stderr) a task named by both flags, a name that is no open task it overlaps, and an
    overlapping task no decision names; else prints, on stdout, each field this run changes, one per line:
    after=[<task>] and beside=[<task>[,<task>]]. Every outcome that reads the work prints each hit line on stderr."""
    p = argparse.ArgumentParser(prog="cos-start", add_help=False)
    for name in ("lead", "repo", "branch", "brief"):
        p.add_argument(name)
    p.add_argument("--after")
    p.add_argument("--beside", action="append", default=[])
    a = p.parse_args(argv)
    if a.after in a.beside:
        return refuse(f"cos-start: --after and --beside both name {a.after}: pick one")
    board = effects.read_board()
    if board is None:
        return refuse(f"cos-start: the board of {os.environ.get('LEDGER_DIR')} cannot be read, so whether an open "
                      f"task touches {a.lead}'s files is unknown")
    try:
        hits = [h for h in overlaps(board, a.repo, declared(a.brief), a.lead) if (h.kind, h.name) != ("other", a.branch)]
    except GitError as e:
        return refuse(f"cos-start: whether open work touches {a.lead}'s files is unknown: {e}")
    lines = [line(h) for h in hits]
    tasks = [h.name for h in hits if h.kind == "task"]
    by_id = {t.get("id"): t.get("fields") or {} for t in board["tasks"]}
    ended = {t.get("id") for t in board["tasks"] if t.get("state") in ENDED}
    stray = [n for n in [a.after, *a.beside] if n is not None and n not in ended and n not in tasks]
    if stray:
        return refuse(f"cos-start: {', '.join(stray)} shares no file with {a.lead}'s brief: --after and --beside name "
                      f"only the open tasks it overlaps ({', '.join(tasks) or 'none'})", *lines)
    own = by_id.get(a.lead, {})
    was_after, was_beside = own.get("after") or "", [n for n in (own.get("beside") or "").split(",") if n]
    after, beside = was_after, list(was_beside)
    if a.after and a.after not in ended:
        after, beside = a.after, [n for n in beside if n != a.after]
    for n in a.beside:
        if n in ended:
            continue
        if n not in beside:
            beside.append(n)
        if after == n:
            after = ""

    def decision(n):
        theirs = by_id[n]
        if n == after:
            return f"after {n}"
        if n in beside or a.lead in (theirs.get("beside") or "").split(","):
            return f"beside {n}"
        return f"before {n}" if theirs.get("after") == a.lead else None

    undecided = [n for n in tasks if decision(n) is None]
    if undecided:
        return refuse(f"cos-start: {a.lead} shares files with open tasks {', '.join(undecided)}, which no --after or "
                      f"--beside names:", *lines,
                      f"cos-start: answer each: --after <task> merges {a.lead} after that task's PR (one task), "
                      f"--beside <task> runs it beside that task; then rerun")
    if hits:
        answers = f" and goes {', '.join(map(decision, tasks))}" if tasks else ""
        others = "; an other: line needs no answer" if len(tasks) < len(hits) else ""
        print(f"cos-start: {a.lead} shares files with open work{answers}{others}:", *lines, sep="\n", file=sys.stderr)
    if after != was_after:
        print(f"after={after}")
    if beside != was_beside:
        print(f"beside={','.join(beside)}")
    return 0


def first_brief(brief):
    """The brief cos start --recover wrote brief from (brief.md.recover-<n>.md), else brief, as a real path."""
    return os.path.realpath(RECOVERED.sub(r"\1", brief))


def main(argv):
    p = argparse.ArgumentParser(prog="cos overlap", usage=USAGE[len("usage: "):], add_help=False)
    p.add_argument("--repo", default=".")
    p.add_argument("--brief")
    p.add_argument("paths", nargs="*")
    a = p.parse_args(argv)
    if bool(a.brief) == bool(a.paths):
        print(USAGE, file=sys.stderr)
        return 2
    if a.brief:
        try:
            with open(a.brief, encoding="utf-8", errors="replace") as f:
                paths, bad = spec.files(f.read())
        except OSError as e:
            paths, bad = [], [e.strerror]
        bad = [f"{a.brief}: {problem}" for problem in bad]
    else:
        paths, bad = spec.paths(" ".join(a.paths))
    if not bad:
        try:
            git(a.repo, "rev-parse", "--git-dir")
        except GitError:
            bad = [f"not a git repo: {a.repo}"]
    if not bad:
        ledger, why = flag.resolve(os.path.abspath(a.repo))
        board = ledger and effects.read_board(dict(os.environ, LEDGER_DIR=ledger))
        if not board:
            # flag.resolve's refusal names its own command.
            bad = [why.replace("cos flag", "cos overlap") if why else f"the board of {ledger} cannot be read"]
    if not bad:
        mine = a.brief and first_brief(a.brief)
        skip = next((t["id"] for t in board["tasks"] if mine and t.get("state") not in ENDED
                     and (t.get("fields") or {}).get("brief") and first_brief(t["fields"]["brief"]) == mine), None)
        try:
            hits = overlaps(board, a.repo, paths, skip)
        except GitError as e:
            bad = [str(e)]
    if bad:
        print(*[f"cos overlap: {problem}" for problem in bad], sep="\n", file=sys.stderr)
        return 2
    # A path git printed in bytes that are no UTF-8 prints as those bytes.
    sys.stdout.reconfigure(errors="surrogateescape")
    for hit in hits:
        print(line(hit))
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
