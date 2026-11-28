#!/usr/bin/env python3
"""This machine's identity, {"reason": <its Reason machine name>, "person": <its Reason person, or null>,
"rex": <its Rex tailnet URL, or null>, "orchestrator": <the Reason person whose deliver requests `cos teammate host`
runs here, or null>}, kept in <state root>/machine.json so the hooks and the host name their machine with no network
call.

usage: cos machine [--write [--orchestrator <person>]]
"""
import json
import os
import sys
import tempfile
from pathlib import Path

import effects
from claim import state_root

USAGE = "usage: cos machine [--write [--orchestrator <person>]]"


def path():
    return Path(state_root()) / "machine.json"


def valid(m):
    return isinstance(m, dict) and isinstance(m.get("reason"), str) and bool(m["reason"]) \
        and all(m.get(k) is None or isinstance(m[k], str) and bool(m[k]) for k in ("person", "rex", "orchestrator"))


def read():
    """machine.json as {reason, person, rex, orchestrator}, or None when it is missing or malformed."""
    try:
        m = json.loads(path().read_text())
    except (OSError, ValueError):
        return None
    return {k: m.get(k) for k in ("reason", "person", "rex", "orchestrator")} if valid(m) else None


def probe():
    """{reason, person, rex} from reason-network who --json (machine, person) and rex whoami --json
    (tailscale.https.url), or None when Reason names no machine; person and rex are null when unknown."""
    who = effects.read_json(lambda d: isinstance(d, dict), effects.REASON, "who", "--json", timeout=20)
    name = who.get("machine") if who else None
    if not isinstance(name, str) or not name:
        return None
    person = who.get("person")
    me = effects.read_json(lambda d: isinstance(d, dict), "rex", "--autostart=false", "whoami", "--json", timeout=20)
    url = (((me or {}).get("tailscale") or {}).get("https") or {}).get("url")
    return {"reason": name, "person": person if isinstance(person, str) and person else None,
            "rex": url if isinstance(url, str) and url else None}


def write(m):
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".machine.")
    with os.fdopen(fd, "w") as f:
        json.dump(m, f, sort_keys=True)
        f.write("\n")
    os.replace(tmp, target)


def main(args):
    if args not in ([], ["--write"]) and not (len(args) == 3 and args[:2] == ["--write", "--orchestrator"]
                                              and args[2] and not args[2].startswith("-") and "/" not in args[2]):
        print(USAGE, file=sys.stderr)
        return 2
    m = (probe() if args else read() or probe())
    if m is None:
        print("cos machine: reason-network who --json names no machine", file=sys.stderr)
        return 1
    if args:
        m["orchestrator"] = args[2] if len(args) == 3 else (read() or {}).get("orchestrator")
        write(m)
    print(json.dumps(m, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
