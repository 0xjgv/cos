#!/usr/bin/env python3
"""cos overlap [--repo <dir>] --brief <file> | <path>...: which open work of a repo touches the files a lead's brief
names, the one lookup (overlaps()) that `cos start` refuses on and a session drafting a brief runs first.

A path given or listed shares with another when they are equal or one is a directory above the other; the shared path
printed is the longer. Matching is on the text, so a directory covers what lies under it and a new file that exists
nowhere yet still matches. The work it reads, on git and the ledger only (no fetch, no GitHub):
  each open task on the board whose `repo` is the same repository (one git common directory):
    declared     the `files:` line of the brief its `brief` field names, read now through spec.py;
    committed    the files its `branch` changed since its merge-base with the default branch;
    uncommitted  its `worktree`'s changed and untracked files, less, while a merge is in progress there, the files
                 that merge brings in, so a worktree merging the default branch reports none of that branch's;
  each worktree of the repo on a branch that no task on the board names, open or ended, that is not the default branch
  and not merged into it, as `other`, read for committed and uncommitted files the same way. An unmerged branch with
  no worktree is never read.
The default branch is the first of origin/HEAD, origin/main, origin/master, main and master that resolves.

It prints one line per task or other that shares a path, tasks first, each kind by name:
  <task>: <path> (<source>[, <source>]), <path> (...)
  other: <branch> at <worktree>: <path> (...)
`cos overlap` reads the ledger of --repo (default: the current directory) as `cos flag` resolves a directory, whatever
LEDGER_DIR says. --brief takes its paths from the brief's `files:` line and leaves out the open task whose brief is
that file; paths given are read as that line's words are. It writes nothing. Exit 0 with no task line (other lines
alone included), 1 with one or more, 2 for a usage error, a bad path, a brief with no `files:` line, a ledger it cannot
resolve or a board it cannot read.

cos start runs start() before any change, --dry-run included, and refuses (exit 1) while an open task of its ledger
shares a path with the brief and no decision names it; it prints the ledger fields that record the decisions.

Runs under the system python3 (3.9); stdlib only.
"""
import argparse
import os
import sys
from collections import namedtuple

import effects
import flag
import spec

USAGE = """usage: cos overlap [--repo <dir>] --brief <file>
       cos overlap [--repo <dir>] <path>..."""
SOURCES = ("declared", "committed", "uncommitted")
ENDED = ("done", "dropped")
DEFAULTS = ("refs/remotes/origin/HEAD", "refs/remotes/origin/main", "refs/remotes/origin/master", "refs/heads/main",
            "refs/heads/master")
# kind: task or other; name: the task or the branch; where: an other's worktree; shared: {path: [source]}, by path.
Hit = namedtuple("Hit", "kind name where shared")


def names(where, *args):
    """The NUL-separated paths git prints for args in where; none when it fails."""
    ok, out, _ = effects.git(where, *args)
    return set(filter(None, out.split("\0"))) if ok else set()


def default_branch(repo):
    """(the default branch's ref, its branch name), or (None, None) when none resolves."""
    ref = next((r for r in DEFAULTS if effects.git(repo, "rev-parse", "-q", "--verify", r)[0]), None)
    return ref, ref and effects.git(repo, "rev-parse", "--abbrev-ref", ref)[1].strip().removeprefix("origin/")


def declared(brief):
    if not brief:
        return []
    try:
        with open(brief, encoding="utf-8", errors="replace") as f:
            return spec.files(f.read())[0]
    except OSError:
        return []


def committed(repo, base, branch):
    return names(repo, "diff", "--name-only", "-z", f"{base}...refs/heads/{branch}") if base and branch else set()


def uncommitted(worktree):
    if not (worktree and os.path.isdir(worktree)):
        return set()
    found = names(worktree, "diff", "--name-only", "-z", "HEAD") \
        | names(worktree, "ls-files", "--others", "--exclude-standard", "-z")
    if effects.git(worktree, "rev-parse", "-q", "--verify", "MERGE_HEAD")[0]:
        found -= names(worktree, "diff", "--name-only", "-z", "HEAD...MERGE_HEAD")
    return found


def worktrees(repo):
    """(path, branch) of each worktree of repo checked out on a branch."""
    found, where = [], None
    for line in effects.git(repo, "worktree", "list", "--porcelain")[1].splitlines():
        if line.startswith("worktree "):
            where = line[len("worktree "):]
        elif line.startswith("branch refs/heads/"):
            found.append((where, line[len("branch refs/heads/"):]))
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
    repository but skip, then each worktree on an unmerged branch no task of board names."""
    common, (base, base_name) = effects.git_common(repo), default_branch(repo)
    hits = []
    for t in board["tasks"]:
        f = t.get("fields") or {}
        if t.get("state") in ENDED or t.get("id") == skip or not f.get("repo") or effects.git_common(f["repo"]) != common:
            continue
        hits.append(Hit("task", t["id"], None, shared(paths, {
            "declared": declared(f.get("brief")), "committed": committed(repo, base, f.get("branch")),
            "uncommitted": uncommitted(f.get("worktree"))})))
    named = {(t.get("fields") or {}).get("branch") for t in board["tasks"]} | {base_name}
    for where, branch in worktrees(repo):
        if branch in named or base and effects.git(repo, "merge-base", "--is-ancestor", f"refs/heads/{branch}", base)[0]:
            continue
        hits.append(Hit("other", branch, where, shared(paths, {
            "committed": committed(repo, base, branch), "uncommitted": uncommitted(where)})))
    return sorted((h for h in hits if h.shared), key=lambda h: (h.kind != "task", h.name))


def line(hit):
    head = f"{hit.name}:" if hit.kind == "task" else f"other: {hit.name} at {hit.where}:"
    return head + " " + ", ".join(f"{path} ({', '.join(sources)})" for path, sources in hit.shared.items())


def refuse(*lines):
    print(*lines, sep="\n", file=sys.stderr)
    return 1


def start(argv):
    """cos start's check: start(<lead> <repo> <branch> <brief> [--after <task>] [--beside <task>]...), LEDGER_DIR the
    ledger. A task is decided when it is the lead's after= (--after, else the task's field) or among its beside= (the
    field and each --beside). Refuses (exit 1, on stderr) a name that is no overlapping task, a task named by both
    flags, and an overlapping task no decision names, printing every hit line; else prints each other line on stderr
    and, on stdout, the fields to record, one per line: after=<task> and beside=<task>[,<task>]."""
    p = argparse.ArgumentParser(prog="cos-start", add_help=False)
    for name in ("lead", "repo", "branch", "brief"):
        p.add_argument(name)
    p.add_argument("--after")
    p.add_argument("--beside", action="append", default=[])
    a = p.parse_args(argv)
    board = effects.read_board()
    if board is None:
        return refuse(f"cos-start: the board of {os.environ.get('LEDGER_DIR')} cannot be read, so whether an open "
                      f"task touches {a.lead}'s files is unknown")
    hits = [h for h in overlaps(board, a.repo, declared(a.brief), a.lead) if (h.kind, h.name) != ("other", a.branch)]
    tasks = [h.name for h in hits if h.kind == "task"]
    stray = [n for n in [a.after, *a.beside] if n is not None and n not in tasks]
    if stray:
        return refuse(f"cos-start: {', '.join(stray)} shares no file with {a.lead}'s brief: --after and --beside name "
                      f"only the open tasks it overlaps ({', '.join(tasks) or 'none'})")
    if a.after in a.beside:
        return refuse(f"cos-start: --after and --beside both name {a.after}: pick one")
    own = next((t.get("fields") or {} for t in board["tasks"] if t.get("id") == a.lead), {})
    after = a.after or own.get("after")
    beside = list(dict.fromkeys([*filter(None, (own.get("beside") or "").split(",")), *a.beside]))
    undecided = [n for n in tasks if n != after and n not in beside]
    if undecided:
        return refuse(f"cos-start: {a.lead} shares files with open tasks {', '.join(undecided)}, which no --after or "
                      f"--beside names:", *map(line, hits),
                      f"cos-start: answer each: --after <task> merges {a.lead} after that task's PR (one task), "
                      f"--beside <task> runs it beside that task; then rerun")
    others = [line(h) for h in hits if h.kind == "other"]
    if others:
        print(f"cos-start: worktrees on unmerged branches no task names share {a.lead}'s files (no answer needed):",
              *others, sep="\n", file=sys.stderr)
    if after:
        print(f"after={after}")
    if beside:
        print(f"beside={','.join(beside)}")
    return 0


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
    if not bad and not effects.git(a.repo, "rev-parse", "--git-dir")[0]:
        bad = [f"not a git repo: {a.repo}"]
    if not bad:
        ledger, why = flag.resolve(os.path.abspath(a.repo))
        board = ledger and effects.read_board(dict(os.environ, LEDGER_DIR=ledger))
        if not board:
            # flag.resolve's refusal names its own command.
            bad = [why.replace("cos flag", "cos overlap") if why else f"the board of {ledger} cannot be read"]
    if bad:
        print(*[f"cos overlap: {problem}" for problem in bad], sep="\n", file=sys.stderr)
        return 2
    mine = a.brief and os.path.realpath(a.brief)
    skip = next((t["id"] for t in board["tasks"] if mine and t.get("state") not in ENDED
                 and (t.get("fields") or {}).get("brief") and os.path.realpath(t["fields"]["brief"]) == mine), None)
    hits = overlaps(board, a.repo, paths, skip)
    for hit in hits:
        print(line(hit))
    return 1 if any(h.kind == "task" for h in hits) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
