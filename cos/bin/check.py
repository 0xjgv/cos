#!/usr/bin/env python3
"""cos check [<task>]: run the task's check in its worktree at HEAD and write <worktree>/.cos/check/<sha>.log: a header,
the check's output and a footer with its exit status, which cos check exits with.

Runs under the system python3 (3.9); stdlib only."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time

from shell import Popen, run, text, write


def die(line, cause=None):
    """Exit 1 with line, after its cause (an OSError, or what git said) when there is one."""
    if cause is not None:
        write(2, f"{cause}\n")
    write(2, f"cos-check: {line}\n")
    sys.exit(1)


def git(wt, *args, quiet=False):
    """git's stdout in wt, its bytes as a path's (os.fsdecode), its last newlines cut, and whether it exited 0; its
    stderr discarded when quiet."""
    try:
        done = run(["git", "-C", wt, *args], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL if quiet else None)
    except OSError:
        return "", False
    return os.fsdecode(done.stdout).rstrip("\n"), done.returncode == 0


def dirty(wt):
    """(whether wt holds a change or an untracked file, ""), else (None, why git status could not say: its last stderr
    line, else its exit status). What git warns of beside an answer goes to stderr, as it always did."""
    try:
        done = run(["git", "-C", wt, "status", "--porcelain", "--untracked-files=all"], stdout=subprocess.PIPE,
                   stderr=subprocess.PIPE)
    except OSError as exc:
        return None, str(exc)
    said = os.fsdecode(done.stderr)
    if done.returncode:
        return None, (said.strip().splitlines() or [f"git status exited {done.returncode}"])[-1]
    if said:
        write(2, said)
    return bool(done.stdout), ""


def remove(tmp):
    """Remove the temp log, saying why when it stays; one moved to the log is gone already."""
    try:
        os.unlink(tmp)
    except FileNotFoundError:
        pass
    except OSError as exc:
        write(2, f"{exc}\n")


def append(path, text):
    with open(path, "a", encoding="utf-8", errors="surrogateescape") as fh:
        fh.write(text)


def main(argv):
    if len(argv) > 1:
        die("usage: cos check [<task>]")
    tid = (argv[0] if argv else "") or os.environ.get("LEDGER_AS", "")
    if not tid:
        die("usage: cos check [<task>]")
    try:
        done = run(["ledger", "show", "--json", tid], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        t = json.loads(done.stdout) if done.returncode == 0 else None
    except (OSError, ValueError):
        t = None
    if not isinstance(t, dict) or t.get("id") != tid or t.get("state") in ("done", "dropped"):
        die(f"{tid}: no open task")
    fields = t.get("fields") if isinstance(t.get("fields"), dict) else {}
    check, wt = text(fields.get("check")), text(fields.get("worktree"))
    if not check:
        die(f'{tid}: no check field: cos start --check "<cmd>", or ledger set {tid} check=<cmd>')
    if not wt:
        die(f"{tid}: no worktree field")
    sha, ok = git(wt, "rev-parse", "--verify", "-q", "HEAD", quiet=True)
    if not ok:
        die(f"{tid}: {wt} is not a git worktree with a commit")
    # The log lives in .cos/, which git must ignore, or the log would dirty the tree and land in the lead's next commit.
    exclude = git(wt, "rev-parse", "--path-format=absolute", "--git-common-dir")[0] + "/info/exclude"
    try:
        with open(exclude, "rb") as fh:
            excluded = b".cos/" in fh.read().split(b"\n")
    except OSError:
        excluded = False
    if not excluded:
        try:
            os.makedirs(os.path.dirname(exclude), exist_ok=True)
            append(exclude, ".cos/\n")
        except OSError as exc:
            die(f"{tid}: cannot write {exclude}", exc)

    changed, cause = dirty(wt)
    if changed is None:  # a tree it could not read is not a clean one
        die(f"{tid}: git status failed in {wt}, so the check did not run", cause)
    if changed:
        die(f"{tid}: {wt} has uncommitted changes: commit first")

    logs = f"{wt}/.cos/check"
    log = f"{logs}/{sha}.log"
    try:
        os.makedirs(logs, exist_ok=True)
    except OSError as exc:
        die(f"{tid}: cannot create {logs}", exc)
    # A killed run leaves only this temp file, which is removed on the way out, never a log at the SHA.
    try:
        fd, tmp = tempfile.mkstemp(prefix=f".{sha}.", dir=os.path.realpath(logs))  # mkstemp joins dir lexically
    except OSError as exc:
        die(f"{tid}: cannot write in {logs}", exc)
    os.close(fd)

    def killed(sig, _frame):
        if sig == signal.SIGINT and child is not None and child.returncode is None:
            interrupted.append(sig)  # as the shell, wait for the check: an interrupt ends cos check if it ended it
            return
        try:
            remove(tmp)
        finally:
            signal.signal(sig, signal.SIG_DFL)
            os.kill(os.getpid(), sig)
    child, interrupted = None, []
    for sig in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        if signal.getsignal(sig) != signal.SIG_IGN:  # a signal the caller ignores (nohup) stays ignored
            signal.signal(sig, killed)
    try:
        uname = os.uname()
        append(tmp, f"# sha: {sha}\n# tree: {git(wt, 'rev-parse', 'HEAD^{tree}')[0]}\n# command: {check}\n"
                    f"# host: {uname.sysname} {uname.release} {uname.machine}\n"
                    f"# started: {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}\n")
        start = int(time.time())
        with open(tmp, "ab") as out:
            # A shell's cd, which resolves the worktree's path as typed, and its report of a check a signal killed.
            try:
                child = Popen(["bash", "-c", '(cd "$1" && bash -o pipefail -c "$2")', "cos-check", wt, check],
                              stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)
            except OSError as exc:  # logged, and the status a shell gives a command it cannot find or run
                out.write(f"{exc}\n".encode())
                status = 127 if isinstance(exc, FileNotFoundError) else 126
            else:
                status = child.wait()
                if interrupted and status == -signal.SIGINT:
                    killed(signal.SIGINT, None)
        status = 128 - status if status < 0 else status  # killed by a signal, as bash's $? says it
        wall = int(time.time()) - start
        try:
            status = finish(tid, wt, sha, tmp, status, wall)
        except OSError as exc:  # the check removed the temp file, or its folder
            die(f"{tid}: cannot write {log}", exc)
        # mv, as the log was always moved: it asks on a terminal before it replaces a log it may not write, and a
        # directory at the log's path takes the log inside it.
        try:
            moved = run(["mv", tmp, log]).returncode == 0
        except OSError as exc:
            die(f"{tid}: cannot write {log}", exc)
        if not moved:
            die(f"{tid}: cannot write {log}")
        write(1, f"exit {status} at {sha[:7]} in {wall}s: {log}\n")
    finally:
        remove(tmp)
    return status


def finish(tid, wt, sha, tmp, status, wall):
    """Foot the log at tmp with status, failed when the check moved HEAD, left wt dirty or left it so that git status
    cannot say; the status cos check exits with."""
    try:
        with open(tmp, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            if fh.tell():
                fh.seek(-1, os.SEEK_END)
                if fh.read() not in (b"\n", b"\0"):  # the shell read a last NUL as no character, so as a line's end
                    append(tmp, "\n")
    except FileNotFoundError:
        pass  # the check removed it: the lines below write it anew, as the shell's appends did
    now = git(wt, "rev-parse", "--verify", "-q", "HEAD")[0]
    why = ""
    if now != sha:
        why = f"the check moved HEAD from {sha[:7]} to {now[:7]}"
    else:
        changed, cause = dirty(wt)
        if changed is None:
            why = f"git status failed in {wt} after the check ({cause}), so {sha[:7]} may not be what it checked"
        elif changed:
            why = f"the check left {wt} dirty, so {sha[:7]} is not what it checked"
    if why:
        write(2, f"cos-check: {tid}: {why}\n")
        append(tmp, f"# failed: {why}\n")
        status = status or 1
    append(tmp, f"# exit: {status} wall_seconds: {wall}\n")
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
