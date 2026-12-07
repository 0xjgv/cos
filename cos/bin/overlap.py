#!/usr/bin/env python3
"""cos overlap [--repo <dir>] --brief <file> | <path>...: which open work of a repo touches the files a lead's brief
names, the one lookup (overlaps()) that `cos start` refuses on and a session drafting a brief runs first.

A path given or listed shares with another when they are equal or one is a directory above the other; the shared path
printed is the longer. Matching is on the text, so a directory covers what lies under it and a new file that exists
nowhere yet still matches. The work it reads, on git and the ledger only (no fetch, no GitHub):
  each open task on the board whose `repo` is a folder of the same repository (one git common directory; a `repo`
  missing, not a folder or not one git reads is no task of it, and one git cannot read is left out with a warning on
  stderr, `cannot read repo <dir> of task <task>: <why>`):
    declared     the `files:` line of the brief its `brief` field names, read now through spec.py; none when that
                 file is missing or unreadable;
    committed    the files its `branch` (the local branch, else origin's) changed since its merge-base with the default
                 branch; when the two share no history, every file its tip holds, or, in a shallow clone, where the
                 history may only be cut off, none and a warning on stderr, `branch <branch> has no merge base with
                 <default> in this shallow clone: its commits are not compared`;
    uncommitted  the files its `worktree` holds changed by content (a file only touched is not), staged or untracked,
                 when that is one of the repo's worktrees (`git worktree list`) that git does not mark prunable, that
                 git there reads as itself (its top level that folder, its common directory the repo's) and, when the
                 task records a branch, on that branch; less, while a merge is in progress there, each file that
                 merge brings in whose index entry is the merge head's (blob and mode; a conflict never is) and whose
                 worktree file is the index's, so a worktree merging the default branch reports none of that branch's
                 files and still reports its own change to one, staged or not; a merge that ends during the read has
                 the worktree read once more;
  each worktree of the repo whose directory exists and that git does not mark prunable, on a branch that is not the
  default branch and that no task of the same repository on the board names, open or ended, as `other`, read for
  committed and uncommitted files the same way, or left out with a warning when git there reads another repository.
  A branch with no worktree is never read.
The default branch is the first of origin/HEAD, origin/main, origin/master, main and master that resolves. A git read
of the repo or a task's work that fails or times out is an error (GitError), never "no files"; a worktree no task names
that git cannot read is left out with a warning on stderr, `cannot read worktree <path> (<branch>): <why>`; a missing
ref, worktree directory or merge is none. Every read drops the caller's git context: GIT_DIR and the other variables
that pick a repository, and each that `git rev-parse --local-env-vars` names (config passed on, a shallow file, ...),
but GIT_NO_REPLACE_OBJECTS, so objects read as `git status` reads them there.

It prints one line per task or other that shares a path, tasks first, each kind by name:
  <task>: <path> (<source>[, <source>]), <path> (...)
  other: <branch> at <worktree>: <path> (...)
`cos overlap` reads the ledger of --repo (default: the current directory) as `cos flag` resolves a directory, whatever
LEDGER_DIR says. --brief takes its paths from the brief's `files:` line and leaves out the open task whose brief is
that file, or a `.recover-<n>.md` brief cos start --recover wrote from it; paths given are read as that line's words
are. It writes nothing. Exit 0 with no line, 1 with one or more (task or other), 2 for a usage error, a bad path, a
brief with no `files:` line, a ledger it cannot resolve, a board it cannot read or a failed git read of the repo or a
task's work.

cos start runs start() before any change, --dry-run included, and refuses (exit 1) while an open task of its ledger
shares a path with the brief and no decision names it, or such a git read fails; it prints the ledger fields that
record the decisions this run changes.

Runs under the system python3 (3.9); stdlib only.
"""
import argparse
import functools
import os
import re
import subprocess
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
# A caller's git context (a hook's GIT_DIR, say) would point every lookup at its repository instead of the one named:
# what `git rev-parse --local-env-vars` names (git 2.56), plus GIT_NAMESPACE and GIT_CEILING_DIRECTORIES. context()
# adds any name a newer git prints.
CONTEXT = ("GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_CONFIG", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT",
           "GIT_OBJECT_DIRECTORY", "GIT_DIR", "GIT_WORK_TREE", "GIT_IMPLICIT_WORK_TREE", "GIT_GRAFT_FILE",
           "GIT_INDEX_FILE", "GIT_NO_REPLACE_OBJECTS", "GIT_REPLACE_REF_BASE", "GIT_PREFIX", "GIT_SHALLOW_FILE",
           "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_CEILING_DIRECTORIES")
# A task name as the ledger takes one (cos/ledger/cli.py NAME).
NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,62}")
# The caller's opt-out of `git replace`, which a read keeps, so it sees the objects `git status` would.
KEPT = frozenset({"GIT_NO_REPLACE_OBJECTS"})
RECOVERED = re.compile(r"^(.*)\.recover-[0-9]+\.md$")
# kind: task or other; name: the task or the branch; where: an other's worktree; shared: {path: [source]}, by path.
Hit = namedtuple("Hit", "kind name where shared")


class GitError(Exception):
    """A git lookup that failed or timed out, so what open work touches is unknown."""


@functools.lru_cache(maxsize=None)
def context():
    """CONTEXT and each variable `git rev-parse --local-env-vars` names, less KEPT; CONTEXT alone when that git
    fails."""
    try:
        done = subprocess.run(("git", "rev-parse", "--local-env-vars"), cwd="/", stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=effects.GIT_S,
                              env={k: v for k, v in os.environ.items() if k not in CONTEXT})
    except (OSError, subprocess.SubprocessError):
        return frozenset(CONTEXT) - KEPT
    return frozenset(CONTEXT).union(done.stdout.split() if done.returncode == 0 else ()) - KEPT


def forget_context():
    """Drop the caller's git context from this process's environment, so flag.resolve, effects and every git here
    read the repository each is given."""
    for name in context():
        os.environ.pop(name, None)


def git(where, *args, missing=False):
    """git's output in where, decoded so a path of any bytes survives; None when missing and git exits 1 (no such ref,
    no merge base); GitError for any other failure or a timeout. It writes nothing: no optional lock (so status
    refreshes the index without writing it), no fetch, no prompt."""
    env = {k: v for k, v in os.environ.items() if k not in context()}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1")
    command = ("git", "-C", where, "-c", "diff.relative=false", *args)
    what = f"git {' '.join(args)} in {where}"
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, env=env, timeout=effects.GIT_S)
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


def entries(out):
    """The paths in git's NUL-separated output."""
    return set(filter(None, out.split("\0")))


def since(where, base, ref, whole=True):
    """The files ref changed since its merge base with base; when the two share no history, every file ref holds, or
    None when not whole."""
    fork = git(where, "merge-base", base, ref, missing=True)
    if not fork:
        return entries(git(where, "ls-tree", "-r", "--name-only", "-z", ref)) if whole else None
    return entries(git(where, "diff", "--name-only", "--no-renames", "-z", fork.rstrip("\n"), ref, "--"))


def committed(repo, base, branch, shallow):
    """The files branch (local, else origin's) changed; None when it shares no history with base in a shallow clone,
    whose history may only be cut off."""
    if not (base and branch):
        return set()
    ref = next((r for r in (f"refs/heads/{branch}", f"refs/remotes/origin/{branch}") if resolves(repo, r)), None)
    return since(repo, base, ref, whole=not shallow) if ref else set()


def uncommitted(worktree, again=True):
    """The files worktree holds changed, staged or untracked, by content, so one only touched is not, less, while a
    merge is in progress there, each file the merge brings in whose index entry is the merge head's (blob and mode,
    conflicts never) and whose worktree file is the index's, so a change of the lead's to one, staged or not, stays.
    A merge that ends during the read has it read once more, from the start."""
    # A record is `XY <path>`, Y the worktree against the index (`?` untracked); with no renames, no second path.
    status = [r for r in git(worktree, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames")
              .split("\0") if r]
    found = {r[3:] for r in status}
    if resolves(worktree, "MERGE_HEAD"):
        try:
            changed = {r[3:] for r in status if r[1] != " "} | entries(
                git(worktree, "diff", "--cached", "--name-only", "-z", "--no-renames", "MERGE_HEAD", "--"))
            found -= since(worktree, "HEAD", "MERGE_HEAD") - changed
        except GitError:
            if again and not resolves(worktree, "MERGE_HEAD"):
                return uncommitted(worktree, again=False)
            raise
    return found


def worktrees(repo):
    """{path: its branch, or None when detached} of each worktree of repo whose directory exists and that git does
    not mark prunable (its link to the repository broken, so git in it reads the folder above), the main checkout
    among them."""
    found = {}
    # A record is its fields, each ending in NUL, then one NUL more.
    for record in git(repo, "worktree", "list", "--porcelain", "-z").split("\0\0"):
        about = dict(field.partition(" ")[::2] for field in record.split("\0") if field)
        if about.get("worktree") and "prunable" not in about and os.path.isdir(about["worktree"]):
            found[about["worktree"]] = about.get("branch", "").removeprefix("refs/heads/") or None
    return found


def itself(where, mine):
    """Whether git in where reads that worktree of the repository whose common directory is mine, not a repository
    put in its folder."""
    top, _, gitdir = git(where, "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-common-dir") \
        .partition("\n")
    return same(top, where) and same(gitdir.rstrip("\n"), mine)


def same(a, b):
    """Whether paths a and b name one file, whatever their case or links."""
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def shared(paths, found):
    """{path: [source]} for each pair of a path of paths and one found under a source that share, by path."""
    out = {}
    for source in SOURCES:
        for other in found.get(source, ()):
            for path in paths:
                if path == other or other.startswith(path + "/") or path.startswith(other + "/"):
                    out.setdefault(max(path, other, key=len), set()).add(source)
    return {path: sorted(out[path], key=SOURCES.index) for path in sorted(out)}


def overlaps(board, repo, paths, skip=None, skip_branch=None):
    """(the Hits of repo's open work on paths, a warning line per task or worktree left out): each open task of board
    (a ledger's `board --all --json`) in repo's repository but skip, then each worktree on a branch, but skip_branch,
    no task of board in that repository names. GitError, naming the task, when a read of a task's work fails; an open
    task whose repo is a folder git cannot read, and a worktree no task names that git cannot read or reads as another
    repository, are left out with a warning, as are the commits of a branch a shallow clone holds no merge base of."""
    repo = git(repo, "rev-parse", "--show-toplevel").rstrip("\n")
    mine, (base, base_name), trees = common(repo), default_branch(repo), worktrees(repo)
    shallow = git(repo, "rev-parse", "--is-shallow-repository").strip() == "true"
    registered, seen, unreadable = {os.path.realpath(where): where for where in trees}, {}, {}

    def ours(where):
        """Whether where is a directory in repo's repository; one missing, another's or git cannot read (its GitError
        kept in unreadable) is not."""
        if where not in seen:
            try:
                seen[where] = bool(where) and os.path.isdir(where) and common(where) == mine
            except GitError as e:
                seen[where], unreadable[where] = False, e
        return seen[where]

    def read(brief, branch, worktree):
        done = committed(repo, base, branch, shallow)
        if done is None:
            unread.append(f"branch {branch} has no merge base with {base_name} in this shallow clone: its commits are "
                          f"not compared")
        return shared(paths, {"declared": declared(brief), "committed": done or (),
                              "uncommitted": uncommitted(worktree) if worktree else ()})

    fields, hits, unread = [t.get("fields") or {} for t in board["tasks"]], [], []
    for t, f in zip(board["tasks"], fields):
        if t.get("state") in ENDED or t.get("id") == skip:
            continue
        if not ours(f.get("repo")):
            if f.get("repo") in unreadable:
                unread.append(f"cannot read repo {f['repo']} of task {t['id']}: {unreadable[f['repo']]}")
            continue
        # Its worktree only as registered on the branch it records, so no other branch's checkout counts as its.
        worktree = registered.get(os.path.realpath(f["worktree"])) if f.get("worktree") else None
        if worktree and f.get("branch") and trees[worktree] != f["branch"]:
            worktree = None
        try:
            if worktree and not itself(worktree, mine):
                worktree = None
            hits.append(Hit("task", t["id"], None, read(f.get("brief"), f.get("branch"), worktree)))
        except GitError as e:
            raise GitError(f"task {t['id']}: {e}") from None
    for where, branch in trees.items():
        if branch and branch not in (base_name, skip_branch) \
                and not any(f.get("branch") == branch and ours(f.get("repo")) for f in fields):
            try:
                if not itself(where, mine):
                    unread.append(f"cannot read worktree {where} ({branch}): git there reads another repository")
                    continue
                hits.append(Hit("other", branch, where, read(None, branch, where)))
            except GitError as e:
                unread.append(f"cannot read worktree {where} ({branch}): {e}")
    return sorted((h for h in hits if h.shared), key=lambda h: (h.kind != "task", h.name)), unread


def line(hit):
    head = f"{hit.name}:" if hit.kind == "task" else f"other: {hit.name} at {hit.where}:"
    return head + " " + ", ".join(f"{path} ({', '.join(sources)})" for path, sources in hit.shared.items())


def refuse(*lines):
    print(*lines, sep="\n", file=sys.stderr)
    return 1


def listed(beside):
    """The task names a beside= value holds, split on commas and newlines; an entry that, stripped, is no task name is
    dropped whole."""
    return [n for n in (entry.strip() for entry in re.split(r"[,\n]", beside or "")) if NAME.fullmatch(n)]


def circle(board, lead, after):
    """[lead, after, ..., lead] when the after= fields of board's open tasks, followed from after, come back to lead;
    [] when they end, reach a task that is not open or repeat one first."""
    waits = {t.get("id"): (t.get("fields") or {}).get("after") for t in board["tasks"] if t.get("state") not in ENDED}
    chain, n = [lead], after
    while n and n in waits and n not in chain:
        chain.append(n)
        n = waits[n]
    return chain + [lead] if n == lead else []


def start(argv):
    """cos start's check: start(<lead> <repo> <branch> <brief> [--after <task>] [--beside <task>]...), LEDGER_DIR the
    ledger. The newest choice wins: --after X sets the lead's after= to X and takes X out of its beside=; --beside X
    adds X to beside= and clears an after= of X. A task is decided when it is the lead's after= or among its beside=
    (the lead's fields, changed by the flags, a stored beside= read for its task names alone); another task's fields
    decide nothing. Refuses (exit 1, on stderr) a task named by both flags, a name that is no open task it overlaps
    (an ended task's included), an after= that, followed through the board's open tasks, comes back to the lead (none
    of those PRs could merge first), and an overlapping task no decision names; else prints, on stdout, each field
    this run changes, one per line: after=[<task>] and beside=[<task>[,<task>]]. Every outcome that reads the work
    prints each hit line, and each task or worktree it left out, on stderr; the lead's own branch is never an
    other."""
    p = argparse.ArgumentParser(prog="cos-start", add_help=False)
    for name in ("lead", "repo", "branch", "brief"):
        p.add_argument(name)
    p.add_argument("--after")
    p.add_argument("--beside", action="append", default=[])
    a = p.parse_args(argv)
    forget_context()
    if a.after in a.beside:
        return refuse(f"cos-start: --after and --beside both name {a.after}: pick one")
    board = effects.read_board()
    if board is None:
        return refuse(f"cos-start: the board of {os.environ.get('LEDGER_DIR')} cannot be read, so whether an open "
                      f"task touches {a.lead}'s files is unknown")
    try:
        hits, unread = overlaps(board, a.repo, declared(a.brief), a.lead, a.branch)
    except GitError as e:
        return refuse(f"cos-start: whether open work touches {a.lead}'s files is unknown: {e}")
    for why in unread:
        print(f"cos-start: {why}", file=sys.stderr)
    lines = [line(h) for h in hits]
    tasks = [h.name for h in hits if h.kind == "task"]
    stray = [n for n in [a.after, *a.beside] if n is not None and n not in tasks]
    if stray:
        return refuse(f"cos-start: {', '.join(stray)} shares no file with {a.lead}'s brief: --after and --beside name "
                      f"only the open tasks it overlaps ({', '.join(tasks) or 'none'})", *lines)
    own = {t.get("id"): t.get("fields") or {} for t in board["tasks"]}.get(a.lead, {})
    was_after, was_beside = own.get("after") or "", listed(own.get("beside"))
    after, beside = was_after, list(was_beside)
    if a.after:
        after, beside = a.after, [n for n in beside if n != a.after]
    for n in a.beside:
        if n not in beside:
            beside.append(n)
        if after == n:
            after = ""
    chain = circle(board, a.lead, after)
    if chain:
        # --beside breaks only the lead's own link, and takes only a task the lead overlaps.
        answer = f"answer {after} with --beside instead, or " if after in tasks else ""
        clear = [n for n in chain[:-1] if n != a.lead or not answer]
        return refuse(f"cos-start: after= would run in a circle, {' after '.join(chain)}, so none of those PRs could "
                      f"merge first: {answer}clear one after= on that circle: "
                      f"{' or '.join(f'ledger set {n} after=' for n in clear)}", *lines)
    undecided = [n for n in tasks if n != after and n not in beside]
    if undecided:
        return refuse(f"cos-start: {a.lead} shares files with open tasks {', '.join(undecided)}, which no --after or "
                      f"--beside names:", *lines,
                      f"cos-start: answer each: --after <task> merges {a.lead} after that task's PR (one task), "
                      f"--beside <task> runs it beside that task; then rerun")
    if hits:
        goes = [f"after {n}" if n == after else f"beside {n}" for n in tasks]
        answers = f" and goes {', '.join(goes)}" if goes else ""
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
    forget_context()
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
            hits, unread = overlaps(board, a.repo, paths, skip)
        except GitError as e:
            bad = [str(e)]
    if bad:
        print(*[f"cos overlap: {problem}" for problem in bad], sep="\n", file=sys.stderr)
        return 2
    for why in unread:
        print(f"cos overlap: {why}", file=sys.stderr)
    # A path git printed in bytes that are no UTF-8 prints as those bytes.
    sys.stdout.reconfigure(errors="surrogateescape")
    for hit in hits:
        print(line(hit))
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
