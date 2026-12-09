"""The one live read of a change's state: its facts from their source (prstate.states, GitHub's), then
prstate.derive, the one derivation the wakes loop's observe runs too.

  python3 change.py read <key> [--timeout N]   print the key's state as JSON; exit 1 with one line on stderr when it
                                               cannot be read (no change key, or a compare key: nothing reads one
                                               yet), 2 on bad usage

Runs under the system python3 (3.9); stdlib only."""
import argparse
import json
import sys
import time

try:
    from .keys import change_ref  # as cos.bin.change: its sibling, never a top-level keys module
except ImportError:
    from keys import change_ref


def read(keys, priors=None, now=None, timeout=60):
    """{key: state or None} for keys: each one's facts (as prstate.check_facts passes them) derived with priors' entry
    for it as its prior (prstate.prior's; {} for none) at now (epoch seconds, the clock's once the facts are read by
    default); None for a key unread, or one whose facts derive no state, which stderr names. gh waits timeout seconds
    for each read."""
    try:
        from . import prstate
    except ImportError:
        import prstate
    found = prstate.states(keys, timeout)
    now = time.time() if now is None else now
    got = {}
    for key, facts in found.items():
        try:
            # Beside the state, as wakes.observed stores it: the login that read it (states' viewer).
            got[key] = facts and dict(prstate.derive(prstate.check_facts(facts), (priors or {}).get(key) or {}, now),
                                      **({"viewer": facts["viewer"]} if "viewer" in facts else {}))
        except Exception as exc:
            print(f"change: {key}: {exc!r}", file=sys.stderr)
            got[key] = None
    return got


def live(key, timeout=60):
    """(key's state, None) from read, else (None, why it cannot be read, one line: no change key, a compare key, which
    nothing reads yet, or no read)."""
    ref = change_ref(key)
    if not ref or ref[0] == "compare":
        return None, f"change: {key} " + ("is a compare key; nothing reads one yet" if ref else "is no change key")
    s = read([key], timeout=timeout)[key]
    return (s, None) if s is not None else (None, f"change: no read of {key}")


def main(argv):
    parser = argparse.ArgumentParser(prog="change.py")
    verbs = parser.add_subparsers(dest="verb", required=True)
    verb = verbs.add_parser("read")
    verb.add_argument("key")
    verb.add_argument("--timeout", type=float, default=60)
    args = parser.parse_args(argv)
    s, why = live(args.key, args.timeout)
    if why:
        print(why, file=sys.stderr)
        return 1
    print(json.dumps(s))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
