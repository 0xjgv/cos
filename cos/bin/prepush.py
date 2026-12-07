#!/usr/bin/env python3
"""cos's pre-push hook for a lead's git push, which cos/shims/git runs as git's config-defined hook `cos`
(hook.cos.command): the push leaves only when each commit it sends is ready, as cos queue asks of a ready PR
(review_queue.readiness). git runs the repo's own pre-push hooks after it, whatever it decides, and fails the push when
any of them fails.

  argv: <remote> <url>; stdin: one `<local ref> <local sha> <remote ref> <remote sha>` line per ref the push updates

Its task is $LEDGER_AS in the ledger `ledger` reads ($LEDGER_DIR's), looked up in `ledger board --all --json`, which
names a task unambiguously where `ledger show` reads an all-digit name as an inbox item. The shim runs this hook only
in a lead's session, so a name no task has means a lost or wrong ledger, which holds the push as a ledger it cannot read
does. A push from another repository than the task's worktree (a test's scratch repository) is not the lead's and is not
held. For a task readiness holds, a delete (a local sha of zeros) and an object that points at no commit (a tag of a tree)
are refused, and so is a commit readiness gives a reason against, a tag read as its commit. Each refusal is one line on
stderr, exit 1.
"""
import json
import os
import re
import subprocess
import sys

import review_queue

# What a lead runs for each gate readiness fails, by the start of its reason.
RUNS = (("not verified", "cos verify"), ("rules not checked", "the brief check (step 3 of your terms)"))
ZERO = "0" * 40
# One record of git's pre-push input, `<local ref> <local sha> <remote ref> <remote sha>` and a line end: the local ref
# is the source as the caller wrote it (HEAD@{1 hour ago}, a newline in it too), so a record ends at the first line end
# after the fields that cannot hold a space or a line end, two object names around the remote's full ref name.
RECORD = re.compile(rb"(.*?) ([0-9a-f]{40}|[0-9a-f]{64}) ([^ \n]+) ([0-9a-f]{40}|[0-9a-f]{64})\n", re.S)


def task(name):
    """The task called name, None when the ledger has none; raises ValueError when the ledger cannot be read, or gives
    no answer in 30 s."""
    try:
        done = subprocess.run(["ledger", "board", "--all", "--json"], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=30)
    except subprocess.TimeoutExpired:
        raise ValueError("no answer in 30 s") from None
    except OSError as e:
        raise ValueError(e) from None
    try:
        tasks = json.loads(done.stdout)["tasks"] if done.returncode == 0 else None
        return next((t for t in tasks if t["id"] == name), None)
    except (ValueError, KeyError, TypeError):
        raise ValueError((done.stderr.strip().splitlines() or [f"exit {done.returncode}"])[-1]) from None


def common_dir(args, env):
    """The common git directory git finds when run with args and env, the bytes it prints less their line end; None
    when it finds none."""
    done = subprocess.run(["git", *args, "rev-parse", "--path-format=absolute", "--git-common-dir"], env=env,
                          capture_output=True, stdin=subprocess.DEVNULL)
    return done.stdout[:-1] if done.returncode == 0 and done.stdout.endswith(b"\n") else None


def other_repository(wt):
    """Whether the repository this hook runs in is not worktree wt's (a test's scratch repository, say): each one's
    common git directory is another file; False when either cannot be read, so a gone worktree is held."""
    if not isinstance(wt, str) or not wt:
        return False
    plain = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR")}
    here, there = common_dir([], os.environ), common_dir(["-C", wt], plain)
    try:
        return here is not None and there is not None and not os.path.samefile(here, there)
    except OSError:
        return False


def peel(sha):
    """The commit object sha names, itself or the commit a tag of it points at, read as git sends them, with no replace
    ref; None when it points at none."""
    done = subprocess.run(["git", "--no-replace-objects", "rev-parse", "--verify", "-q", f"{sha}^{{commit}}"],
                          capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return done.stdout.strip() if done.returncode == 0 else None


def holds(fields):
    """Whether readiness holds a task with fields at all: it gives a reason at the zero sha, which neither cos verify nor
    the brief check writes a receipt for, so a task with a check field or a brief is held."""
    return bool(review_queue.readiness(fields, ZERO)[0])


def refused(fields, data):
    """One line per ref of data (git's pre-push input) that the lead of a held task with fields may not push."""
    found, end = [], 0
    for m in RECORD.finditer(data):
        end = m.end()
        local_ref, sha, remote_ref = (f.decode("utf-8", "backslashreplace") for f in m.groups()[:3])
        if not sha.strip("0"):
            found.append(f"cos: a lead does not delete a remote branch ({remote_ref}); ask your chief")
            continue
        commit = peel(sha)
        if commit is None:
            found.append(f"cos: {local_ref} at {sha[:7]} points at no commit, so no check can make it ready; ask your "
                         "chief")
            continue
        why = review_queue.readiness(fields, commit)[0]
        if why:
            runs = " and ".join(run for gate, run in RUNS if any(w.startswith(gate) for w in why))
            found.append(f"cos: {local_ref} at {commit[:7]} is not ready: {'; '.join(why)}. Run {runs} at it, then push "
                         "again; cos holds a lead's push until its head is ready, and there is no bypass")
    if end != len(data):
        found.append(f"cos: cannot read git's input {data[end:].decode('utf-8', 'backslashreplace')}, so cos holds this "
                     "push; there is no bypass")
    return found


def refuse(lines):
    """Print lines on stderr, each one physical line (a character that does not print, such as a newline in a worktree
    path or a terminal escape, shows escaped as Python writes it in a string), and return 1, which refuses the push."""
    for line in lines:
        print("".join(c if c.isprintable() else c.encode("unicode_escape").decode() for c in line), file=sys.stderr)
    return 1


def main():
    lead, data = os.environ.get("LEDGER_AS", ""), sys.stdin.buffer.read()
    try:
        t = task(lead)
    except ValueError as e:
        return refuse([f"cos: cannot read task {lead} from the ledger (ledger board --all --json: {e}), so cos holds "
                       "this push; there is no bypass"])
    if t is None:
        return refuse([f"cos: task {lead} is not in the ledger (ledger board --all --json), so cos holds this push; "
                       "there is no bypass"])
    if not holds(t["fields"]) or other_repository(t["fields"].get("worktree")):
        return 0
    found = refused(t["fields"], data)
    return refuse(found) if found else 0


if __name__ == "__main__":
    sys.exit(main())
