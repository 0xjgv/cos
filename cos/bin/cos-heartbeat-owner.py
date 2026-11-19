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

from leases import lease_status, read_owner, write_owner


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
        token = os.environ.get("COS_CHIEF_TOKEN")

        def chief_status():
            active, chief = lease_status(ledger / "chief.lock")
            return active, active and bool(token) and chief.get("token") == token

        active, ours = chief_status()
        if (active or token) and not ours:
            print(f"cos-heartbeat: {ledger} requires its owning chief to start the heartbeat",
                  file=sys.stderr)
            return 1
        write_owner(lease, {"pid": os.getpid(), "ledger": str(ledger),
                            "session": os.environ.get("REX_SESSION"),
                            "block": os.environ.get("REX_BLOCK"),
                            # `cos doctor` warns when a heartbeat was started by an old install's command.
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
        if token:
            signal.signal(signal.SIGHUP, forward)
        # The child retains the lease if this supervisor is killed abruptly.
        process = subprocess.Popen(["bash", worker, "--owned", *args],
                                   pass_fds=(lease.fileno(),), start_new_session=True)
        if pending_signal:
            forward(pending_signal, None)

        if token:
            result = 0
            try:
                while chief_status()[1]:
                    try:
                        result = process.wait(timeout=0.25)
                        break
                    except subprocess.TimeoutExpired:
                        continue
            finally:
                if process.poll() is None:
                    forward(signal.SIGTERM, None)
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        forward(signal.SIGKILL, None)
                        process.wait()
        else:
            result = process.wait()
        return result if result >= 0 else 128 - result


if __name__ == "__main__":
    sys.exit(main())
