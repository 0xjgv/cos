#!/usr/bin/env python3
"""This machine's identity, {"reason": <its Reason machine name>, "rex": <its Rex tailnet URL, or null>}, kept in
<state root>/machine.json so the hooks and cos start name their machine with no network call.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    from .identities import REASON
except ImportError:
    from identities import REASON


def path():
    # claim imports this module, so its state_root is imported here, once both are loaded.
    try:
        from .claim import state_root
    except ImportError:
        from claim import state_root
    return Path(state_root()) / "machine.json"


def valid(m):
    return isinstance(m, dict) and isinstance(m.get("reason"), str) and bool(m["reason"]) \
        and (m.get("rex") is None or isinstance(m["rex"], str) and bool(m["rex"]))


def read():
    """machine.json as {reason, rex}, or None when it is missing or malformed."""
    try:
        m = json.loads(path().read_text())
    except (OSError, ValueError):
        return None
    return {"reason": m["reason"], "rex": m.get("rex")} if valid(m) else None


def probe():
    """{reason, rex} from reason-network who --json (machine) and rex whoami --json (tailscale.https.url), or None
    when Reason names no machine; rex is null when Rex has no tailnet URL."""
    def read_json(*argv):
        try:
            done = subprocess.run(argv, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=20)
            return json.loads(done.stdout) if done.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired, ValueError):
            return None
    who = read_json(REASON, "who", "--json")
    name = who.get("machine") if isinstance(who, dict) else None
    if not isinstance(name, str) or not name:
        return None
    me = read_json("rex", "--autostart=false", "whoami", "--json")
    url = (((me or {}).get("tailscale") or {}).get("https") or {}).get("url") if isinstance(me, dict) else None
    return {"reason": name, "rex": url if isinstance(url, str) and url else None}


def write(m):
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".machine.")
    with os.fdopen(fd, "w") as f:
        json.dump(m, f, sort_keys=True)
        f.write("\n")
    os.replace(tmp, target)


def main(args):
    if args in ([], ["--write"]):
        m = probe() if args else read() or probe()
        if m is None:
            print("cos machine: reason-network who --json names no machine", file=sys.stderr)
            return 1
        if args:
            write(m)
        print(json.dumps(m, sort_keys=True))
        return 0
    print("usage: cos machine [--write]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
