"""The chief's live Reason address, recorded under $LEDGER_DIR/chief-address.json.

Reason keeps an offline session's name for a day, so a restarted chief registers
as cos-x-2 and mail to cos-x waits in a dead mailbox. The record keeps the chief's
Claude session id, which Reason resolves to that session's live address: run with
only CLAUDE_CODE_SESSION_ID set, `reason-network who --json` marks it `is_me`.
The record also keeps the chief's lease token (COS_CHIEF_TOKEN, from `cos chief`):
a record whose token is not the one in the held chief.lock came from an ended
chief, and lookup reports it instead of resolving it.

  chiefaddr.py record [<address>]  write the record. The chief's SessionStart hook
                                   (`cos chief`) passes the hook's JSON on stdin, which
                                   names the session; `cos start` passes the address it
                                   resolved, with the session from CLAUDE_CODE_SESSION_ID.
  chiefaddr.py lookup              print the live chief's address and refresh the
                                   record's; exit 1 with the reason when no chief is live.

Runs under the system python3 (3.9) from cos start; stdlib only.
"""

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
except ImportError:  # run as a script: its directory is on sys.path
    from leases import lease_status

NAME = "chief-address.json"


def _path():
    ledger = os.environ.get("LEDGER_DIR")
    if not ledger:
        raise SystemExit("cos chief-address: LEDGER_DIR is not set")
    return Path(ledger) / NAME


def _update(path, change):
    """Write change(the current record, or {}) unless it returns None, under one lock,
    so a lookup's refresh never writes over a record the hook wrote meanwhile."""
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
    # Keep this chief's last address: an offline report names it, and lookup falls
    # back to it when Reason does not resolve a new session id (after /clear).
    _update(path, lambda old: {
        "session_id": session, "token": token,
        "address": address or (old.get("address") if old.get("token") == token else None),
        "recorded_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
    return 0


def _sessions(session):
    """Reason's live sessions, as the given Claude session sees them; None when who fails."""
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
    # A managed chief holds the lease; a record not from its generation is stale.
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
    # The session, else the address: cos start's environment may hold no or an older session id.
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
