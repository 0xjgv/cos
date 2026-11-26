#!/usr/bin/env python3
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone

from leases import read_owner, write_owner

STOP_WAIT_S = 5


def main():
    worker, *args = sys.argv[1:]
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
                            "invoked_as": os.environ.get("COS_INVOKED_AS", "cos-heartbeat"),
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
        if pending_signal:
            forward(pending_signal, None)
        result = process.wait()
        # The worker's bash dies on a signal before heartbeat.py finishes unwinding, which still holds the lease.
        # The wait is capped: on Linux a zombie nobody reaps keeps the group alive though it holds no lease.
        deadline = time.monotonic() + STOP_WAIT_S
        while group_alive(process.pid) and time.monotonic() < deadline:
            time.sleep(0.05)
        return result if result >= 0 else 128 - result


def group_alive(pgid):
    try:
        os.killpg(pgid, 0)
    except (ProcessLookupError, PermissionError):  # macOS answers EPERM for a group of zombies
        return False
    return True


if __name__ == "__main__":
    sys.exit(main())
