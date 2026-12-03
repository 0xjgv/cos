#!/usr/bin/env python3
"""This machine's identity, {"reason": <its Reason machine name>, "person": <its Reason person, or null>,
"rex": <its Rex tailnet URL, or null>, "orchestrator": <the Reason person whose deliver requests `cos teammate host`
runs here, or null>, "notify": <the Reason person the human's pop-ups and doctor alerts go to, or null for this
machine's own>, "stop_gate": <block: the Stop hook refuses a stop that leaves a wake unanswered, on the orchestrator;
else off>, "auto_revive", "auto_restart", "auto_watchdog", "auto_failover", "auto_canary" and "auto_merge": <off:
`cos serve` stops running `cos revive --auto`, `cos restart-stale --auto`, `cos watchdog --auto`, `cos failover --auto`,
the canary or `cos merge-verified --auto`; else on>, "auto_chief_revive": <off: `cos revive --auto` reopens no dead
chief; else on>, "merge_repos": <the repos, <owner>/<repo> comma-separated, whose PRs the human may approve to merge
when verified and `cos merge-verified` merges (human.merge_repos), never a Corgea one, which a write refuses; off or
null: none; a write that adds one passes human.not_human, one that removes them does not>}, kept in
<state root>/machine.json so the hooks and the host name their machine with no network call.

usage: cos machine [--write [--orchestrator <person>] [--notify <person>] [--stop-gate block|off] [--auto-revive on|off] [--auto-restart on|off] [--auto-watchdog on|off] [--auto-failover on|off] [--auto-canary on|off] [--auto-merge on|off] [--auto-chief-revive on|off] [--merge-repos <owner>/<repo>,...|off]]
"""
import json
import os
import sys
import tempfile
from pathlib import Path

import effects
import human
from claim import state_root

USAGE = ("usage: cos machine [--write [--orchestrator <person>] [--notify <person>] [--stop-gate block|off] "
         "[--auto-revive on|off] [--auto-restart on|off] [--auto-watchdog on|off] [--auto-failover on|off] "
         "[--auto-canary on|off] [--auto-merge on|off] [--auto-chief-revive on|off] "
         "[--merge-repos <owner>/<repo>,...|off]]")
NAMED = ("orchestrator", "notify", "stop_gate", "auto_revive", "auto_restart", "auto_watchdog", "auto_failover",
         "auto_canary", "auto_merge", "auto_chief_revive", "merge_repos")
CHOICES = {"stop_gate": ("block", "off"), "auto_revive": ("on", "off"), "auto_restart": ("on", "off"),
           "auto_watchdog": ("on", "off"), "auto_failover": ("on", "off"), "auto_canary": ("on", "off"),
           "auto_merge": ("on", "off"), "auto_chief_revive": ("on", "off")}


def flag(key):
    return "--" + key.replace("_", "-")


def path():
    return Path(state_root()) / "machine.json"


def valid(m):
    return isinstance(m, dict) and isinstance(m.get("reason"), str) and bool(m["reason"]) \
        and all(m.get(k) is None or isinstance(m[k], str) and bool(m[k]) for k in ("person", "rex", *NAMED))


def read():
    """machine.json as {reason, person, rex, orchestrator, notify, stop_gate, auto_revive, auto_restart,
    auto_watchdog, auto_failover, auto_canary, auto_merge, auto_chief_revive, merge_repos}, or None when it is missing
    or malformed."""
    try:
        m = json.loads(path().read_text())
    except (OSError, ValueError):
        return None
    return {k: m.get(k) for k in ("reason", "person", "rex", *NAMED)} if valid(m) else None


def notify_to():
    """Where the human's pop-ups go: the notify person's cos-actions session, or None for this machine's own person.
    Reason takes a bare person only as your own name, so another person's pop-up rides to a session it runs."""
    m = read() or {}
    other = m.get("notify")
    return f"{other}/cos-actions" if other and other != m.get("person") else None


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
    named = dict(zip(args[1::2], args[2::2]))
    if args and not (args[0] == "--write" and len(args) % 2 and len(named) == len(args) // 2
                     and set(named) <= {flag(k) for k in NAMED}
                     # A person or a switch holds no slash; the merge list's repos each hold one.
                     and all(v and not v.startswith("-") and ("/" not in v or k == flag("merge_repos"))
                             for k, v in named.items())
                     and all(named.get(flag(k), v[0]) in v for k, v in CHOICES.items())):
        print(USAGE, file=sys.stderr)
        return 2
    # Every reader drops a Corgea repo, so one written would read as listed here and merge nowhere.
    corgea = [r.strip() for r in named.get(flag("merge_repos"), "").split(",") if human.corgea(r)]
    if corgea:
        print(f"cos machine: cos never merges a Corgea repo's PRs, so {', '.join(corgea)} goes on no merge list; "
              "nothing written", file=sys.stderr)
        return 1
    # Shrinking the merge list is safe; only the human widens it.
    added = human.repos(named.get(flag("merge_repos"))) - human.repos((read() or {}).get("merge_repos"))
    why = human.not_human() if added else None
    if why:
        print(f"cos machine: only the human adds {', '.join(sorted(added))} to the merge list, and {why}; "
              "nothing written", file=sys.stderr)
        return 1
    # A write with Reason down keeps the recorded identity, so a switch still lands.
    m = (probe() or read() if args else read() or probe())
    if m is None:
        print("cos machine: reason-network who --json names no machine", file=sys.stderr)
        return 1
    if args:
        kept = read() or {}
        m.update({k: named.get(flag(k), kept.get(k)) for k in NAMED})
        write(m)
    print(json.dumps(m, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
