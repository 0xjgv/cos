#!/usr/bin/env python3
"""Hold a per-ledger lease while the heartbeat runs."""

import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from datetime import datetime, timezone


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
        lease.seek(0)
        try:
            owner = json.load(lease)
        except (ValueError, OSError):
            owner = {}
        if args == ["--owner"]:
            print(json.dumps({**owner, "ledger": str(ledger), "running": running}))
            return 0
        if running:
            print(f"cos-heartbeat: already running for {ledger}; owner PID {owner.get('pid', 'starting')}",
                  file=sys.stderr)
            return 1
        owner = {"pid": os.getpid(), "ledger": str(ledger),
                 "session": os.environ.get("REX_SESSION"),
                 # `cos doctor` warns when a heartbeat was started by an old name.
                 "invoked_as": os.environ.get("COS_INVOKED_AS", "cos-heartbeat"),
                 "started_at": datetime.now(timezone.utc).isoformat()}
        lease.seek(0)
        lease.truncate()
        json.dump(owner, lease)
        lease.flush()
        # The child retains the lease if this supervisor is killed abruptly.
        process = subprocess.Popen(["bash", worker, "--owned", *args],
                                   pass_fds=(lease.fileno(),), start_new_session=True)

        def forward(signum, _frame):
            try:
                os.killpg(process.pid, signum)
            except ProcessLookupError:
                pass

        signal.signal(signal.SIGTERM, forward)
        signal.signal(signal.SIGINT, forward)
        result = process.wait()
        return result if result >= 0 else 128 - result


if __name__ == "__main__":
    sys.exit(main())
