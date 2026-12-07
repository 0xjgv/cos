#!/usr/bin/env python3
"""cos's hold on a lead's git push, which cos/shims/git asks for the push's scope and, for a push it reports held, runs
as git's config-defined pre-push hook cos-push-hold-<the shim's pid>-<16 random hex digits>
(hook.<that name>.command): the push leaves only when each commit it sends is ready, as cos queue asks of a ready PR
(review_queue.readiness). git runs the repo's own configured pre-push hooks before it and the file-backed one after
it, whatever it decides, and fails the push when any of them fails.

  argv: scope [<git option>...]: prints held when the push, git run with those options before `push`, is the lead's
  (below); the shim gives git the hook, and refuses --no-verify and a git before 2.54, only on that output.
  argv: hook <remote> <url> (the mode first, so no remote name selects another); stdin: `<local ref> <local sha>
  <remote ref> <remote sha>` and a line end per ref the push updates. Each refusal is one line on stderr, exit 1.

The hold stops a lead's mistake and is no boundary: it holds only a push it identifies as the lead's, and passes any
other as git would (cos queue still holds the PR). A push is the lead's when the ledger `ledger` reads ($LEDGER_DIR's)
names the open task $LEDGER_AS within 30 s, found as cos verify finds it (verify.task: `ledger show` reads an
all-digit name as an inbox item, so such a task is not held), readiness holds that task (it has a check field or a
brief), the push is from the repository of the task's worktree, which is that repository's worktree root or, bare,
the repository itself, and git's effective push.recurseSubmodules is not `only`. The hook asks that again in the
repository git runs it in, so a submodule's push, which git gives the push's -c and so cos's hook, passes. For a push
it holds, it refuses each commit that readiness gives a reason against, a tag read as its commit; a delete and an
object that points at no commit give it no commit to judge, so they pass.
"""
import os
import re
import subprocess
import sys

import review_queue
import verify

# What a lead runs for each gate readiness fails, by the start of its reason.
RUNS = (("not verified", "cos verify"), ("rules not checked", "the brief check (step 3 of your terms)"))
ZERO = "0" * 40
# One record of git's pre-push input, `<local ref> <local sha> <remote ref> <remote sha>` and a line end: the local ref
# is the source as the caller wrote it (HEAD@{1 hour ago}, a newline in it too), so a record ends at the first line end
# after the fields that cannot hold a space or a line end, two object names around the remote's full ref name.
RECORD = re.compile(rb"(.*?) ([0-9a-f]{40}|[0-9a-f]{64}) ([^ \n]+) ([0-9a-f]{40}|[0-9a-f]{64})\n", re.S)


def task(name):
    """The fields of the open task called name, found as cos verify finds it (verify.task), so the hold asks only for
    a receipt cos verify can write; None when the ledger names no such task, cannot be read, gives no answer in 30 s
    or gives fields that are no dict."""
    try:
        fields = verify.task(name, timeout=30).get("fields")
    except verify.Refused:
        return None
    return fields if isinstance(fields, dict) else None


def rev_parse(args, env, *what):
    """What git rev-parse prints for what, git run with args and env: its bytes less their line end; None when it
    fails."""
    done = subprocess.run(["git", *args, "rev-parse", *what], env=env, capture_output=True, stdin=subprocess.DEVNULL)
    return done.stdout[:-1] if done.returncode == 0 and done.stdout.endswith(b"\n") else None


def same(a, b):
    """Whether paths a and b name one file, whatever their case or links."""
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def own_repository(worktree, opts):
    """Whether the push, git run with opts before `push`, is from the repository of the task's worktree: the worktree
    exists and is that repository's worktree root or, bare, the repository itself (a plain directory inside a checkout
    is neither), and each one's common git directory is the same file. The worktree is read with none of the caller's
    repository-local git variables (verify.env)."""
    if not isinstance(worktree, str) or "\0" in worktree:
        return False
    at, plain = ["-C", worktree], verify.env()
    root = rev_parse(at, plain, "--show-toplevel")
    if root is None and rev_parse(at, plain, "--is-bare-repository") == b"true":
        root = rev_parse(at, plain, "--absolute-git-dir")
    if root is None or not same(root, worktree):
        return False
    there = rev_parse(at, plain, "--path-format=absolute", "--git-common-dir")
    here = rev_parse(opts, os.environ, "--path-format=absolute", "--git-common-dir")
    return there is not None and here is not None and same(here, there)


def submodules_only(opts):
    """Whether git's effective push.recurseSubmodules, git run with opts, is `only`, which publishes no commit of this
    repository; read as git push reads it, without GIT_CONFIG, a file only git config reads. A command-line
    --recurse-submodules that overrides it is not seen here, so such a push passes unheld."""
    env = {k: v for k, v in os.environ.items() if k != "GIT_CONFIG"}
    done = subprocess.run(["git", *opts, "config", "--get", "push.recurseSubmodules"], env=env, capture_output=True,
                          text=True, stdin=subprocess.DEVNULL)
    return done.stdout.strip() == "only"


def held(fields, opts):
    """Whether the push, git run with opts before `push`, of the lead of a task with fields (None: no task) is held:
    readiness gives the task a reason at the zero sha, which neither cos verify nor the brief check writes a receipt
    for, as for a task with a check field or a brief; the push is from its worktree's repository (own_repository); and
    it publishes commits of that repository (submodules_only). False when git cannot be asked (it does not start or
    list its local variables, or the worktree is no path a command line carries), so such a push passes as one not
    identified as the lead's does."""
    try:
        return (fields is not None and bool(review_queue.readiness(fields, ZERO)[0])
                and own_repository(fields.get("worktree"), opts) and not submodules_only(opts))
    except (verify.Refused, OSError, ValueError):
        return False


def peel(sha):
    """The commit object sha names, itself or the commit a tag of it points at, read as git sends them, with no replace
    ref; None when it points at none (the zero sha of a delete too)."""
    done = subprocess.run(["git", "--no-replace-objects", "rev-parse", "--verify", "-q", f"{sha}^{{commit}}"],
                          capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return done.stdout.strip() if done.returncode == 0 else None


def refused(fields, data):
    """One line per ref of data (git's pre-push input) that the lead of a task with fields may not push: a commit that
    readiness gives a reason against."""
    found = []
    for m in RECORD.finditer(data):
        local_ref, sha = (f.decode("utf-8", "backslashreplace") for f in m.groups()[:2])
        commit = peel(sha)
        why = review_queue.readiness(fields, commit)[0] if commit else []
        if why:
            runs = " and ".join(run for gate, run in RUNS if any(w.startswith(gate) for w in why))
            found.append(f"cos: {local_ref} at {commit[:7]} is not ready: {'; '.join(why)}. Run {runs} at it, then push "
                         "again; cos holds a lead's push until its head is ready, and there is no bypass")
    return found


def refuse(lines):
    """Print lines on stderr, each one physical line (a character that does not print, such as a newline in a ref name
    or a terminal escape, shows escaped as Python writes it in a string), and return 1, which refuses the push."""
    for line in lines:
        print("".join(c if c.isprintable() else c.encode("unicode_escape").decode() for c in line), file=sys.stderr)
    return 1


def main():
    lead = os.environ.get("LEDGER_AS", "")
    if sys.argv[1:2] == ["scope"]:
        if held(task(lead), sys.argv[2:]):
            print("held")
        return 0
    if sys.argv[1:2] != ["hook"]:
        sys.exit("usage: prepush.py scope [<git option>...], or prepush.py hook <remote> <url>")
    data = sys.stdin.buffer.read()
    fields = task(lead)
    found = refused(fields, data) if held(fields, []) else []
    return refuse(found) if found else 0


if __name__ == "__main__":
    sys.exit(main())
