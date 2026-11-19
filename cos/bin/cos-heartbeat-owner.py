#!/usr/bin/env python3
"""Hold a per-ledger lease while the heartbeat runs.

The lease belongs to the ledger, not to a chief: a heartbeat runs whether or not
a chief is live. `cos heartbeat --once --all` (launchd's job) takes each
ledger's lease itself, for one cycle.
"""

import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from datetime import datetime, timezone

from leases import read_owner, write_owner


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
                            # `cos doctor` warns when a heartbeat was started by an old name.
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
        return result if result >= 0 else 128 - result


if __name__ == "__main__":
    sys.exit(main())
