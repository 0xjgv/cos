#!/usr/bin/env python3
"""cos's pre-push hook for a lead's git push, which cos/shims/git runs as git's config-defined hook
cos-push-hold-<the shim's pid> (hook.cos-push-hold-<pid>.command): the push leaves only when each commit it sends is
ready, as cos queue asks of a ready PR (review_queue.readiness). git runs the repo's own configured pre-push hooks
before it and the file-backed one after it, whatever it decides, and fails the push when any of them fails.

  argv: hook <remote> <url> (the mode first, so no remote name selects another); stdin: `<local ref> <local sha>
  <remote ref> <remote sha>` and a line end per ref the push updates. Each refusal is one line on stderr, exit 1.
  argv: --exempt [<git option>...]: exit 0 when the push, git run with those options before `push`, is not held, else
  1; the shim asks it before it passes on an option that skips this hook.

Its task is $LEDGER_AS in the ledger `ledger` reads ($LEDGER_DIR's), looked up in `ledger board --all --json`, which
names a task unambiguously where `ledger show` reads an all-digit name as an inbox item. A push is held when readiness
holds that task (it has a check field or a brief) and the push is from the task's repository (its worktree's, or its
repo's once the worktree is gone). A ledger with events but no task named $LEDGER_AS (a test's own, one holding only
requests) holds nothing. One with no event at all, one it cannot read and one that gives no answer in 30 s hold the
push, since in a lead's session that is a lost ledger; a push for which git gives no ref update reads no ledger. For a
held task a delete (a local sha of zeros) and an object that points at no commit (a tag of a tree) are refused, and so
is a commit readiness gives a reason against, a tag read as its commit.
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
    """The task called name, None when the ledger has events but no task called name (a test's own ledger, one holding
    only requests); raises ValueError when the ledger cannot be read, gives no answer in 30 s or has no event at all
    (its board's head is 0), which in a lead's session is a lost ledger."""
    try:
        done = subprocess.run(["ledger", "board", "--all", "--json"], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=30)
    except subprocess.TimeoutExpired:
        raise ValueError("no answer in 30 s") from None
    except OSError as e:
        raise ValueError(e) from None
    try:
        board = json.loads(done.stdout) if done.returncode == 0 else None
        head, found = board["head"], next((t for t in board["tasks"] if t["id"] == name), None)
    except (ValueError, KeyError, TypeError):
        raise ValueError((done.stderr.strip().splitlines() or [f"exit {done.returncode}"])[-1]) from None
    if not head:
        raise ValueError("it has no events")
    return found


def common_dir(args, env):
    """The common git directory git finds when run with args and env, the bytes it prints less their line end; None
    when it finds none."""
    done = subprocess.run(["git", *args, "rev-parse", "--path-format=absolute", "--git-common-dir"], env=env,
                          capture_output=True, stdin=subprocess.DEVNULL)
    return done.stdout[:-1] if done.returncode == 0 and done.stdout.endswith(b"\n") else None


def other_repository(fields, opts):
    """Whether the push, git run with opts before `push`, is from another repository than the task's with fields (a
    test's scratch repository, say): each one's common git directory is another file. The task's is its worktree's, or
    its repo's once the worktree is gone; False when either side cannot be read, so a task with neither is held."""
    plain = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR")}
    paths = [p for p in (fields.get("worktree"), fields.get("repo")) if isinstance(p, str) and p]
    there = next(filter(None, (common_dir(["-C", p], plain) for p in paths)), None)
    if there is None:
        return False
    here = common_dir(opts, os.environ)
    try:
        return here is not None and not os.path.samefile(here, there)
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


def exempt(t, opts):
    """Whether the push of task t's lead, git run with opts before `push`, is not held: t is None (a ledger with events
    but no task of the lead's), readiness does not hold it, or the push is from another repository than the task's."""
    return t is None or not holds(t["fields"]) or other_repository(t["fields"], opts)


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
                     "push; there is no bypass. Push in the plain form: git push origin HEAD:refs/heads/<branch>")
    return found


def refuse(lines):
    """Print lines on stderr, each one physical line (a character that does not print, such as a newline in a worktree
    path or a terminal escape, shows escaped as Python writes it in a string), and return 1, which refuses the push."""
    for line in lines:
        print("".join(c if c.isprintable() else c.encode("unicode_escape").decode() for c in line), file=sys.stderr)
    return 1


def main():
    lead = os.environ.get("LEDGER_AS", "")
    if sys.argv[1:2] == ["--exempt"]:
        try:
            return 0 if exempt(task(lead), sys.argv[2:]) else 1
        except ValueError:
            return 1
    if sys.argv[1:2] != ["hook"]:
        sys.exit("usage: prepush.py hook <remote> <url>, or prepush.py --exempt [<git option>...]")
    data = sys.stdin.buffer.read()
    if not data:
        return 0
    try:
        t = task(lead)
    except ValueError as e:
        return refuse([f"cos: cannot read task {lead} from the ledger (ledger board --all --json: {e}), so cos holds "
                       "this push; there is no bypass"])
    found = [] if exempt(t, []) else refused(t["fields"], data)
    return refuse(found) if found else 0


if __name__ == "__main__":
    sys.exit(main())
