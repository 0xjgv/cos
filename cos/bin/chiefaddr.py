import fcntl
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

try:
    from .leases import lease_status
except ImportError:
    from leases import lease_status

NAME = "chief-address.json"


def _path():
    ledger = os.environ.get("LEDGER_DIR")
    if not ledger:
        raise SystemExit("cos chief-address: LEDGER_DIR is not set")
    return Path(ledger) / NAME


def _update(path, change):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_name(NAME + ".lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            current = json.loads(path.read_text())
        except (OSError, ValueError):
            current = {}
        new = change(current if isinstance(current, dict) else {})
        if new is None:
            return
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{NAME}.")
        with os.fdopen(fd, "w") as f:
            json.dump(new, f)
        os.replace(tmp, path)


def record(args):
    path = _path()
    address = args[0] if args else None
    session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not args and not sys.stdin.isatty():
        try:
            session = json.load(sys.stdin).get("session_id") or session
        except (ValueError, AttributeError):
            pass
    if not (session or address):
        print("cos chief-address: no session id and no address to record", file=sys.stderr)
        return 1
    token = os.environ.get("COS_CHIEF_TOKEN")
    _update(path, lambda old: {
        "session_id": session, "token": token,
        "address": address or (old.get("address") if old.get("token") == token else None),
        "recorded_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
    return 0


def _sessions(session):
    reason = os.environ.get("REASON_NETWORK") or str(Path.home() / ".reason/bin/reason-network")
    # Only the session id: the caller's own agent variables (a lead's) would mark it `is_me`.
    env = {k: os.environ[k] for k in ("PATH", "HOME", "REASON_NETWORK_HOME") if k in os.environ}
    if session:
        env["CLAUDE_CODE_SESSION_ID"] = session
    try:
        done = subprocess.run([reason, "who", "--json"], env=env, capture_output=True, text=True,
                              timeout=20, stdin=subprocess.DEVNULL)
        return json.loads(done.stdout)["sessions"] if done.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        return None


def lookup(_args):
    path = _path()
    try:
        rec = json.loads(path.read_text())
    except FileNotFoundError:
        print(f"cos chief-address: no chief recorded in {path}", file=sys.stderr)
        return 1
    except ValueError:
        print(f"cos chief-address: unreadable {path}", file=sys.stderr)
        return 1
    session, address = rec.get("session_id"), rec.get("address")
    held, owner = lease_status(path.parent / "chief.lock")
    if rec.get("token") != (owner.get("token") if held else None):
        who = address or f"session {session}"
        state = "the live chief has not recorded its address yet" if held else "no chief holds the lease"
        print(f"cos chief-address: the record names {who} of an ended chief "
              f"(recorded {rec.get('recorded_at')}); {state}", file=sys.stderr)
        return 1
    sessions = _sessions(session)
    if sessions is None:
        print("cos chief-address: reason-network who failed", file=sys.stderr)
        return 1
    live = [s for s in sessions if s.get("status") != "offline"]
    live = [s for s in live if s.get("is_me")] or [s for s in live if address and s.get("address") == address]
    if not live:
        who = address or f"session {session}"
        print(f"cos chief-address: the chief {who} is offline (recorded {rec.get('recorded_at')})",
              file=sys.stderr)
        return 1
    found = live[0]["address"]
    if found != address:
        _update(path, lambda current: dict(rec, address=found) if current == rec else None)
    print(found)
    return 0


if __name__ == "__main__":
    commands = {"record": record, "lookup": lookup}
    if len(sys.argv) < 2 or sys.argv[1] not in commands:
        print("usage: chiefaddr.py record [<address>] | lookup", file=sys.stderr)
        sys.exit(2)
    sys.exit(commands[sys.argv[1]](sys.argv[2:]))
