#!/usr/bin/env python3
"""cos check [<task>]: run the task's check in its worktree at HEAD and write <worktree>/.cos/check/<sha>.log: a header,
the check's output and a footer with its exit status, which cos check exits with.

Runs under the system python3 (3.9); stdlib only."""
import functools
import json
import os
import signal
import subprocess
import sys
import tempfile
import time


# Commands start as the shell started them: with the fds it was given and the signals it was told to ignore.
run = functools.partial(subprocess.run, close_fds=False, restore_signals=False)
Popen = functools.partial(subprocess.Popen, close_fds=False, restore_signals=False)


def die(text, cause=None):
    """Exit 1 with text, after the OSError cause when there is one."""
    if cause is not None:
        print(cause, file=sys.stderr)
    print(f"cos-check: {text}", file=sys.stderr)
    sys.exit(1)


def git(wt, *args, quiet=False):
    """git's stdout in wt, its bytes as a path's (os.fsdecode), its last newlines cut, and whether it exited 0; its
    stderr discarded when quiet."""
    try:
        done = run(["git", "-C", wt, *args], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL if quiet else None)
    except OSError:
        return "", False
    return os.fsdecode(done.stdout).rstrip("\n"), done.returncode == 0


def text(value):
    """value as text: "" for null and false, a string as is, else its JSON; its last newlines cut, as the shell cut
    them."""
    if value is None or value is False:
        return ""
    return (value if isinstance(value, str) else json.dumps(value, indent=2, ensure_ascii=False)).rstrip("\n")


def dirty(wt):
    return bool(git(wt, "status", "--porcelain", "--untracked-files=all")[0])


def remove(tmp):
    """Remove the temp log, saying why when it stays; one moved to the log is gone already."""
    try:
        os.unlink(tmp)
    except FileNotFoundError:
        pass
    except OSError as exc:
        if sys.stderr is not None:  # with fd 2 closed at launch, fd 2 may now be a file of ours
            write(2, f"{exc}\n")


def write(fd, text):
    """Write all of text to fd unbuffered, as the shell wrote each line, so nothing is left to fail at exit. A write
    error (a reader gone, a closed fd) is said on stderr and is no failure of the check's: `cos check` runs with
    SIGPIPE ignored, as cli.py passes it on, so the shell's echo failed and its status stood."""
    data = os.fsencode(text)
    try:
        while data:
            data = data[os.write(fd, data):]
    except OSError as exc:
        if fd != 2 and sys.stderr is not None:
            write(2, f"{exc}\n")


def append(path, text):
    with open(path, "a") as fh:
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

    if dirty(wt):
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
    """Foot the log at tmp with status, failed when the check moved HEAD or left wt dirty; the status cos check exits
    with."""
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
    elif dirty(wt):
        why = f"the check left {wt} dirty, so {sha[:7]} is not what it checked"
    if why:
        append(tmp, f"# failed: {why}\n")
        print(f"cos-check: {tid}: {why}", file=sys.stderr)
        status = status or 1
    append(tmp, f"# exit: {status} wall_seconds: {wall}\n")
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
