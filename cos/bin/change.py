"""The one live read of a change's state: its facts from their source (prstate.states, GitHub's), then
prstate.derive, the one derivation the PR object's observe runs too.

Runs under the system python3 (3.9); stdlib only."""
import sys
import time

import prstate


def read(keys, priors=None, now=None, timeout=60):
    """{key: state or None} for keys: each one's facts derived with priors' entry for it as its last state ({} for
    none) at now (epoch seconds, the clock's by default); None for a key unread, or one whose facts derive no state,
    which stderr names. gh waits timeout seconds for each read."""
    now = time.time() if now is None else now
    got = {}
    for key, facts in prstate.states(keys, timeout).items():
        try:
            got[key] = facts and prstate.derive(facts, (priors or {}).get(key) or {}, now)
        except Exception as exc:
            print(f"change: {key}: {exc!r}", file=sys.stderr)
            got[key] = None
    return got
