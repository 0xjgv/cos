#!/usr/bin/env python3
"""cos's pre-push hook for a lead's git push, which cos/hooks/pre-push runs (cos/shims/git points a lead's push at that
directory with core.hooksPath): the push leaves only when each commit it sends is ready, as cos queue asks of a ready
PR (review_queue.readiness), and then the repo's own pre-push hook decides.

  argv: <remote> <url>; stdin: one `<local ref> <local sha> <remote ref> <remote sha>` line per ref the push updates

Its task is $LEDGER_AS in the ledger `ledger` reads ($LEDGER_DIR's), looked up in `ledger board --all --json`, which
names a task unambiguously where `ledger show` reads an all-digit name as an inbox item. The shim runs this hook only
in a lead's session, so a name no task has means a lost or wrong ledger, which holds the push as a ledger it cannot read
does. A push from another repository than the task's worktree (a test's scratch repository) is not the lead's and is not
held. For a task readiness holds, a delete (a local sha of zeros) and an object that points at no commit (a tag of a tree)
are refused, and so is a commit readiness gives a reason against, a tag read as its commit. Each refusal is one line on
stderr, exit 1.
"""
import errno
import json
import os
import subprocess
import sys

import review_queue

# What a lead runs for each gate readiness fails, by the start of its reason.
RUNS = (("not verified", "cos verify"), ("rules not checked", "the brief check (step 3 of your terms)"))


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


def other_repository(wt):
    """Whether the repository this hook runs in is not worktree wt's (a test's scratch repository, say), read by each
    one's common git directory; False when wt names none it can read, so a gone worktree is held."""
    if not isinstance(wt, str) or not wt:
        return False
    plain = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR")}
    here, there = (subprocess.run(["git", *args, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                  env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL)
                   for args, env in (([], os.environ), (["-C", wt], plain)))
    if here.returncode or there.returncode:
        return False
    return os.path.realpath(here.stdout.strip()) != os.path.realpath(there.stdout.strip())


def peel(sha):
    """The commit object sha names, itself or the commit a tag of it points at; None when it points at none."""
    done = subprocess.run(["git", "rev-parse", "--verify", "-q", f"{sha}^{{commit}}"], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL)
    return done.stdout.strip() if done.returncode == 0 else None


def held(t, data):
    """One line per ref of data (git's pre-push input) that t's lead may not push."""
    found = []
    for line in data.split(b"\n"):
        if not line:
            continue
        # Only the local ref can hold a space (HEAD@{1 hour ago}): an object name or the remote's full ref name cannot.
        fields = line.rsplit(b" ", 3)
        if len(fields) != 4:
            found.append(f"cos: cannot read git's line {line.decode('utf-8', 'backslashreplace')}, so cos holds this "
                         "push; there is no bypass")
            continue
        local_ref, sha, remote_ref = (f.decode("utf-8", "backslashreplace") for f in fields[:3])
        # A delete sends no commit: readiness holds its sha of zeros as it would any commit nothing checked, so a task
        # with neither a check nor a brief deletes freely.
        if not sha.strip("0"):
            if review_queue.readiness(t["fields"], sha)[0]:
                found.append(f"cos: a lead does not delete a remote branch ({remote_ref}); ask your chief")
            continue
        # An object that points at no commit is held as a delete is, by readiness at git's own sha.
        commit = peel(sha)
        why = review_queue.readiness(t["fields"], commit or sha)[0]
        if why and commit is None:
            found.append(f"cos: {local_ref} at {sha[:7]} points at no commit, so no check can make it ready; ask your "
                         "chief")
        elif why:
            runs = " and ".join(run for gate, run in RUNS if any(w.startswith(gate) for w in why))
            found.append(f"cos: {local_ref} at {commit[:7]} is not ready: {'; '.join(why)}. Run {runs} at it, then push "
                         "again; cos holds a lead's push until its head is ready, and there is no bypass")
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
    found = [] if other_repository(t["fields"].get("worktree")) else held(t, data)
    if found:
        return refuse(found)
    # shortcut: of the hooks git runs in a push only pre-push is chained, so a repo's reference-transaction hook does
    # not run for a lead's push; chain it too when a repo needs it.
    # The hooks directory the repo uses without the shim's -c (git passes it in GIT_CONFIG_PARAMETERS), relative to the
    # directory git runs hooks in, this hook's cwd; a name may end in a space, so only git's line end comes off.
    # shortcut: all of GIT_CONFIG_PARAMETERS goes, so a hooks directory the caller's own -c (an include.path=) selects is
    # not seen, and the repo's hook still sees cos's core.hooksPath in its config; carry the caller's -c over when a
    # repo needs either.
    env = {k: v for k, v in os.environ.items() if k != "GIT_CONFIG_PARAMETERS"}
    hooks = subprocess.run(["git", "rev-parse", "--git-path", "hooks"], env=env, capture_output=True,
                           stdin=subprocess.DEVNULL, check=True).stdout
    own = os.path.join(os.fsdecode(hooks.removesuffix(b"\n")), "pre-push")
    # cos's own hook as the repo's (its core.hooksPath at cos's hooks) would run this hook again, forever.
    mine = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "hooks", "pre-push")
    if not (os.path.isfile(own) and os.access(own, os.X_OK)) or os.path.samefile(own, mine):
        return 0
    args = [own, *sys.argv[1:]]
    try:
        return subprocess.run(args, input=data).returncode
    except OSError as e:  # a script with no #! line, which git runs with /bin/sh
        if e.errno != errno.ENOEXEC:
            raise
        return subprocess.run(["/bin/sh", *args], input=data).returncode


if __name__ == "__main__":
    sys.exit(main())
