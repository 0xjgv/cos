#!/usr/bin/env python3
"""Hold a per-ledger lease while the heartbeat runs, and ensure one runs.

--ensure [--all] makes sure one healthy heartbeat runs for $LEDGER_DIR (with
--all, for every ledger under $COS_STATE with an open task or inbox item), the way cos start
and rex-agents launch are idempotent: under $LEDGER_DIR/ensure.lock it exits 0
with the owner when the lease is held and the loop touched heartbeat.beat
within 3 intervals; replaces a wedged owner (TERM, then KILL, every heartbeat
process holding the lease file open, by lsof); and otherwise starts one detached (its own session, output
to heartbeat.log). The flock lease alone decides who acts, so never two.
"""

import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone

from leases import lease_status, read_owner, write_owner


# The starting session's identity: a conversation, its Reason session, its Rex pane, its task.
STARTER = ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "CLAUDECODE", "REASON_NETWORK_AGENT",
           "REASON_NETWORK_SESSION", "REX_SESSION", "REX_BLOCK", "LEDGER_AS", "COS_CHIEF_TOKEN")


def interval():
    try:
        return int(os.environ.get("COS_HEARTBEAT_INTERVAL", "300"))
    except ValueError:
        return 300


def wait_until(check, seconds):
    deadline = time.monotonic() + seconds
    while not check():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


def heartbeat_pid(pid):
    """Whether pid is a heartbeat process (supervisor, Bash entry or heartbeat.py)."""
    try:
        command = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True,
                                 text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    return "cos-heartbeat" in command or "heartbeat.py" in command


def holders(lock, owner):
    """The heartbeat processes that hold this ledger's lease open: whoever lsof finds on
    the lock file, so a reused or dead recorded pid, or another ledger's heartbeat, is
    never signalled, and an orphaned member of the group still is. Without lsof, the
    recorded supervisor and worker."""
    try:
        done = subprocess.run(["lsof", "-t", str(lock)], capture_output=True, text=True, timeout=10)
        found = [int(p) for p in done.stdout.split()] if done.returncode in (0, 1) else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        found = None
    if found is None:
        found = [p for p in (owner.get("pid"), owner.get("worker")) if isinstance(p, int)]
    return [p for p in found if p != os.getpid() and heartbeat_pid(p)]


def ensure_one(worker, ledger):
    """Print the ledger's heartbeat state after making sure one healthy one runs; 0 when one does."""
    ledger.mkdir(parents=True, exist_ok=True)
    name = f"heartbeat {ledger}"
    with (ledger / "ensure.lock").open("a") as serial:
        fcntl.flock(serial, fcntl.LOCK_EX)
        running, owner = lease_status(ledger / "heartbeat.lock")
        if running:
            beat = ledger / "heartbeat.beat"
            try:
                started = datetime.fromisoformat(owner["started_at"]).timestamp()
            except (KeyError, TypeError, ValueError):
                started = time.time()
            last = max(started, beat.stat().st_mtime if beat.exists() else 0)
            age = time.time() - last
            if age < 3 * int(owner.get("interval") or 300):
                print(f"{name}: running, pid {owner.get('pid')}, last cycle {int(age)}s ago")
                return 0
            print(f"{name}: wedged, no cycle for {int(age)}s; stopping pid {owner.get('pid')}")
            free = lambda: not lease_status(ledger / "heartbeat.lock")[0]
            lock = ledger / "heartbeat.lock"
            for signum in (signal.SIGTERM, signal.SIGKILL):
                for pid in holders(lock, owner):
                    for sig in (signum, signal.SIGCONT):  # a stopped process acts on TERM once continued
                        try:
                            os.kill(pid, sig)
                        except (ProcessLookupError, PermissionError):
                            pass
                if wait_until(free, 5):
                    break
            if not free():
                print(f"{name}: could not stop pid {owner.get('pid')}; rerun: cos heartbeat --ensure",
                      file=sys.stderr)
                return 1
        log = (ledger / "heartbeat.log").open("a")
        # The heartbeat outlives its starter: it must not act or send as that session.
        env = {k: v for k, v in os.environ.items() if k not in STARTER}
        env["LEDGER_DIR"] = str(ledger)
        process = subprocess.Popen([sys.executable, __file__, worker], env=env, stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=log, start_new_session=True)
        log.close()
        # Read the record without a lock: a probe's shared lock could make the new owner's lock fail.
        def recorded():
            try:
                return json.loads((ledger / "heartbeat.lock").read_text()).get("pid") == process.pid
            except (OSError, ValueError, AttributeError):
                return False
        started = wait_until(lambda: process.poll() is not None or recorded(), 5)
        if not started or process.poll() is not None:
            print(f"{name}: start failed (exit {process.poll()}); see {ledger / 'heartbeat.log'}; "
                  "rerun: cos heartbeat --ensure", file=sys.stderr)
            return 1
        print(f"{name}: started, pid {process.pid}")
        return 0


def open_ledgers():
    """Every ledger under $COS_STATE whose board lists an open task or inbox item."""
    root = Path(os.environ.get("COS_STATE") or
                Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "cos")
    found = []
    for ledger in sorted(p for p in root.glob("*") if (p / "events.jsonl").exists()):
        try:
            done = subprocess.run(["ledger", "board", "--json"], env=dict(os.environ, LEDGER_DIR=str(ledger)),
                                  capture_output=True, text=True, timeout=20)
            board = json.loads(done.stdout)
            if board["tasks"] or any((board.get("inbox") or {}).values()):
                found.append(ledger.resolve())
        except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
            print(f"heartbeat {ledger}: ledger board failed; skipped", file=sys.stderr)
    return found


def main():
    worker, *args = sys.argv[1:]
    if args[:1] == ["--ensure"]:
        ledgers = open_ledgers() if args[1:] == ["--all"] else \
            [Path(os.environ.get("LEDGER_DIR", ".")).resolve()]
        return max([ensure_one(worker, ledger) for ledger in ledgers], default=0)
    ledger = Path(os.environ.get("LEDGER_DIR", ".")).resolve()
    ledger.mkdir(parents=True, exist_ok=True)
    with (ledger / "heartbeat.lock").open("a+") as lease:
        try:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
            running = False
        except BlockingIOError:
            running = True
        owner = read_owner(lease)
        if args == ["--owner"]:
            print(json.dumps({**owner, "ledger": str(ledger), "running": running}))
            return 0
        if running:
            print(f"cos-heartbeat: already running for {ledger}; owner PID {owner.get('pid', 'starting')}",
                  file=sys.stderr)
            return 1
        write_owner(lease, {"pid": os.getpid(), "ledger": str(ledger),
                            "session": os.environ.get("REX_SESSION"),
                            "block": os.environ.get("REX_BLOCK"),
                            # `cos doctor` warns when a heartbeat was started by an old install's command.
                            "invoked_as": os.environ.get("COS_INVOKED_AS", "cos-heartbeat"),
                            "interval": interval(),
                            "started_at": datetime.now(timezone.utc).isoformat()})
        process = pending_signal = None

        def forward(signum, _frame):
            nonlocal pending_signal
            if process is None:
                pending_signal = signum
                return
            try:
                os.killpg(process.pid, signum)
            except ProcessLookupError:
                pass

        signal.signal(signal.SIGTERM, forward)
        signal.signal(signal.SIGINT, forward)
        # The child retains the lease if this supervisor is killed abruptly.
        process = subprocess.Popen(["bash", worker, "--owned", *args],
                                   pass_fds=(lease.fileno(),), start_new_session=True)
        # --ensure kills a wedged owner's whole group: the worker leads its own.
        write_owner(lease, {**read_owner(lease), "worker": process.pid})
        if pending_signal:
            forward(pending_signal, None)
        result = process.wait()
        return result if result >= 0 else 128 - result


if __name__ == "__main__":
    sys.exit(main())
