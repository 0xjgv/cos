"""The one live read of a change's state: its facts from their source (prstate.states, GitHub's), then
prstate.derive, the one derivation the wakes loop's observe runs too.

  python3 change.py read <key> [--timeout N]   print the key's state as JSON; exit 1 with one line on stderr when it
                                               cannot be read (no change key, or a compare key: nothing reads one
                                               yet), 2 on bad usage
  python3 change.py key <url>                  print url's change key (keys.change_key); exit 1 with one line on
                                               stderr when it is none

Runs under the system python3 (3.9); stdlib only."""
import argparse
import json
import sys
import time

try:
    from .keys import change_key, change_ref  # as cos.bin.change: its sibling, never a top-level keys module
except ImportError:
    from keys import change_key, change_ref


def read(keys, priors=None, now=None, timeout=60):
    """{key: state or None} for keys: each one's facts (as prstate.check_facts passes them) derived with priors' entry
    for it as its prior (prstate.prior's; {} for none) at now (epoch seconds, the clock's once the facts are read by
    default); None for a key unread, or one whose facts derive no state, which stderr names. gh waits timeout seconds
    for each read."""
    # Here, not at load: prstate's import reads the wakes loop's settings, which `change.py key` never needs.
    try:
        from . import prstate
    except ImportError:
        import prstate
    found = prstate.states(keys, timeout)
    now = time.time() if now is None else now
    got = {}
    for key, facts in found.items():
        try:
            # Beside the state, as PR.observe stores it: the login that read it (states' viewer).
            got[key] = facts and dict(prstate.derive(prstate.check_facts(facts), (priors or {}).get(key) or {}, now),
                                      **({"viewer": facts["viewer"]} if "viewer" in facts else {}))
        except Exception as exc:
            print(f"change: {key}: {exc!r}", file=sys.stderr)
            got[key] = None
    return got


def main(argv):
    parser = argparse.ArgumentParser(prog="change.py")
    verbs = parser.add_subparsers(dest="verb", required=True)
    verb = verbs.add_parser("read")
    verb.add_argument("key")
    verb.add_argument("--timeout", type=float, default=60)
    verbs.add_parser("key").add_argument("url")
    args = parser.parse_args(argv)
    if args.verb == "key":
        key = change_key(args.url)
        if not key:
            print(f"change: {args.url} is no change key", file=sys.stderr)
            return 1
        print(key)
        return 0
    ref = change_ref(args.key)
    if not ref or ref[0] == "compare":
        print(f"change: {args.key} " + ("is a compare key; nothing reads one yet" if ref else "is no change key"),
              file=sys.stderr)
        return 1
    s = read([args.key], timeout=args.timeout)[args.key]
    if s is None:
        print(f"change: no read of {args.key}", file=sys.stderr)
        return 1
    print(json.dumps(s))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
