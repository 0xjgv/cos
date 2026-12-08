#!/usr/bin/env python3
"""This machine's identity, {"reason": <its Reason machine name>, "person": <its Reason person, or null>,
"rex": <its Rex tailnet URL, or null>, "orchestrator": <the Reason person whose deliver requests `cos teammate host`
runs here, or null>, "notify": <the Reason person the human's pop-ups and doctor alerts go to, or null for this
machine's own>, "stop_gate": <block: the Stop hook refuses a stop that leaves a wake unanswered, on the orchestrator;
else off>, "auto_restart", "auto_watchdog" and "auto_promises": <off: `cos serve` stops running
`cos restart-stale --auto`, `cos watchdog --auto` or `cos promises --auto`; else on>}, kept in
<state root>/machine.json so the hooks and the host name their machine with no network call. A read keeps only
these keys, and "land_repos" while it is valid: {"0xjgv/cos": {"remote", "default", "check", "ledger"}}, the one repo
`cos land` lands on, which only the human enrolls, with --land. A write probes first, then holds the flock on
machine.lock beside it from its one read to its replace, so two writes never drop each other's keys, and keeps the
file's land_repos as it is, valid or not; it refuses, writing nothing, a file that is there but cannot be read or is
no UTF-8, which a read takes as none.

--land 0xjgv/cos --remote <url> --check <command> --ledger <dir> refuses, writing nothing, any session an agent runs
(human.py), any repo but 0xjgv/cos, a remote that is not that repo on github.com (git@github.com:0xjgv/cos[.git],
ssh://git@github.com[:22]/0xjgv/cos[.git] or https://github.com[:443]/0xjgv/cos[.git][/]), a ledger that is not a
directory directly in the state root and a remote whose HEAD git ls-remote --symref cannot read; it records the remote
as typed and that branch as "default". --off removes land_repos while it holds
<state root>/land/0xjgv-cos/land.lock, so never during a pass, and refuses while one runs.

usage: cos machine [--write [--orchestrator <person>] [--notify <person>] [--stop-gate block|off] [--auto-restart on|off] [--auto-watchdog on|off] [--auto-promises on|off]]
       cos machine --write --land 0xjgv/cos (--remote <url> --check <command> --ledger <dir> | --off)
"""
import fcntl
import json
import os
import re
import sys
import tempfile
from pathlib import Path

import effects
import human
from claim import state_root

USAGE = ("usage: cos machine [--write [--orchestrator <person>] [--notify <person>] [--stop-gate block|off] "
         "[--auto-restart on|off] [--auto-watchdog on|off] [--auto-promises on|off]]\n"
         "       cos machine --write --land 0xjgv/cos (--remote <url> --check <command> --ledger <dir> | --off)")
NAMED = ("orchestrator", "notify", "stop_gate", "auto_restart", "auto_watchdog", "auto_promises")
CHOICES = {"stop_gate": ("block", "off"), "auto_restart": ("on", "off"), "auto_watchdog": ("on", "off"),
           "auto_promises": ("on", "off")}
LAND_KEY = "0xjgv/cos"
LAND_FIELDS = ("remote", "default", "check", "ledger")
LAND_FLAGS = ("--land", "--remote", "--check", "--ledger")
# Only https takes a trailing slash: git asks for <path>/info/refs with one or without, but sends an ssh path as typed.
REMOTE = re.compile(r"(?:git@github\.com:|ssh://git@github\.com(?::22)?/|(?P<https>https://github\.com(?::443)?/))"
                    r"(?P<owner>[A-Za-z0-9-]+)/(?P<repo>[A-Za-z0-9._-]+?)(?:\.git)?(?(https)/?)", re.ASCII)
SYMREF = re.compile(rb"^ref: refs/heads/(\S+)\tHEAD$", re.M)
LS_REMOTE_S = 60
NO_MACHINE = "reason-network who --json names no machine"


def flag(key):
    return "--" + key.replace("_", "-")


def path():
    return Path(state_root()) / "machine.json"


def land_dir(key):
    """<state root>/land/<owner>-<repo>, where cos land keeps repo key's clone, lock and checkouts."""
    return path().parent / "land" / key.replace("/", "-")


def valid(m):
    return isinstance(m, dict) and isinstance(m.get("reason"), str) and bool(m["reason"]) \
        and all(m.get(k) is None or isinstance(m[k], str) and bool(m[k]) for k in ("person", "rex", *NAMED))


def land_valid(repos):
    """Whether repos is a land_repos value cos land acts on: LAND_KEY alone, its fields LAND_FIELDS, each a string,
    the remote no option and the ledger an absolute path."""
    e = repos.get(LAND_KEY) if isinstance(repos, dict) and list(repos) == [LAND_KEY] else None
    return isinstance(e, dict) and sorted(e) == sorted(LAND_FIELDS) \
        and all(isinstance(e[k], str) and e[k] for k in LAND_FIELDS) \
        and not e["remote"].startswith("-") and os.path.isabs(e["ledger"])


def load():
    """machine.json's object as written, {} when it is missing or is no JSON object; OSError when it cannot be read,
    UnicodeDecodeError when it is no UTF-8, whatever the locale."""
    try:
        text = path().read_bytes().decode()
    except FileNotFoundError:
        return {}
    try:
        m = json.loads(text)
    except ValueError:
        return {}
    return m if isinstance(m, dict) else {}


def identity(m):
    """machine.json's object m as {reason, person, rex, orchestrator, notify, stop_gate, auto_restart, auto_watchdog,
    auto_promises}, with land_repos while it is valid, or None when it is malformed."""
    if not valid(m):
        return None
    kept = {k: m.get(k) for k in ("reason", "person", "rex", *NAMED)}
    return dict(kept, land_repos=m["land_repos"]) if land_valid(m.get("land_repos")) else kept


def read():
    """machine.json's identity, or None when it is missing, unreadable or malformed."""
    try:
        return identity(load())
    except (OSError, UnicodeDecodeError):
        return None


def orchestrating(m):
    """Whether machine.json's m names this machine's own Reason person as the orchestrator."""
    return bool(m.get("person")) and m["person"] == m.get("orchestrator")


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
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".machine.")
    with os.fdopen(fd, "w") as f:
        json.dump(m, f, sort_keys=True)
        f.write("\n")
    os.replace(tmp, target)


KEEP = object()


def save(named, repos=KEEP):
    """(the identity written, None): the probe, else the recorded one, with each NAMED switch named, else as recorded,
    and land_repos repos (None: none), else as the file holds it, valid or not. (None, why), writing nothing, when
    machine.json cannot be read or there is neither a probe nor a recorded identity."""
    # Probe before the lock: Reason and Rex take up to 20 s each, which no other write should wait on.
    probed = probe()
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    # One write at a time from its read to its replace, so two writes never drop each other's keys.
    with open(target.with_suffix(".lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            raw = load()
        except OSError as e:
            return None, f"cannot read {target}: {e.strerror or e}; nothing written"
        except UnicodeDecodeError as e:
            return None, f"cannot read {target}: {e}; nothing written"
        kept = identity(raw) or {}
        # A write with Reason down keeps the recorded identity, so a switch still lands.
        m = probed or {k: v for k, v in kept.items() if k != "land_repos"}
        if not m:
            return None, NO_MACHINE
        m.update({k: named.get(flag(k), kept.get(k)) for k in NAMED})
        if repos is KEEP and "land_repos" in raw:
            m["land_repos"] = raw["land_repos"]
        elif repos is not KEEP and repos is not None:
            m["land_repos"] = repos
        write(m)
    return m, None


def enrolled(key, remote, check, ledger):
    """(the land_repos entry --land records, None), else (None, why it refuses)."""
    if key != LAND_KEY:
        return None, f"cos land lands on {LAND_KEY} alone, not {key}"
    found = REMOTE.fullmatch(remote)
    if not found or f"{found['owner']}/{found['repo']}".lower() != LAND_KEY:
        return None, f"{remote} is not {LAND_KEY} on github.com"
    ledger = os.path.abspath(ledger)
    try:
        inside = os.path.isdir(ledger) and os.path.samefile(os.path.dirname(os.path.realpath(ledger)), state_root())
    except OSError:
        inside = False
    if not inside:
        return None, f"{ledger} is not a ledger directory in {state_root()}"
    ok, out, err = effects.run("git", "ls-remote", "--symref", remote, "HEAD", timeout=LS_REMOTE_S,
                               env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    default = SYMREF.search(out.encode()) if ok else None
    if not default:
        last = (err.strip().splitlines() or ["no HEAD branch"])[-1]
        return None, f"cannot read {remote}'s HEAD branch: {last}"
    return {"remote": remote, "default": default[1].decode(), "check": check, "ledger": ledger}, None


def land(args):
    """cos machine --write --land <key> ...: the human enrolls key, or with --off removes land_repos under its land
    lock; 0 once written, 1 refused, 2 bad usage."""
    named = dict(zip(args[::2], args[1::2]))
    off = len(args) == 3 and args[2] == "--off"
    if not off and not (len(args) == 8 and sorted(named) == sorted(LAND_FLAGS) and all(named.values())):
        print(USAGE, file=sys.stderr)
        return 2
    why = human.not_human()
    if why:
        print(f"cos machine: only the human enrolls a repo in cos land, and {why}; nothing written", file=sys.stderr)
        return 1
    if off:
        if args[1] != LAND_KEY:
            print(f"cos machine: cos land lands on {LAND_KEY} alone, not {args[1]}", file=sys.stderr)
            return 1
        lock_path = land_dir(LAND_KEY) / "land.lock"
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        with open(lock_path, "a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                print(f"cos machine: a land pass holds {lock_path}; nothing written, run it again once it ends",
                      file=sys.stderr)
                return 1
            m, why = save({}, None)
    else:
        entry, why = enrolled(named["--land"], named["--remote"], named["--check"], named["--ledger"])
        if why:
            print(f"cos machine: {why}; nothing written", file=sys.stderr)
            return 1
        m, why = save({}, {LAND_KEY: entry})
    if why:
        print(f"cos machine: {why}", file=sys.stderr)
        return 1
    print(json.dumps(m, sort_keys=True))
    return 0


def main(args):
    if args[:2] == ["--write", "--land"]:
        return land(args[1:])
    named = dict(zip(args[1::2], args[2::2]))
    if args and not (args[0] == "--write" and len(args) % 2 and len(named) == len(args) // 2
                     and set(named) <= {flag(k) for k in NAMED}
                     # A person or a switch holds no slash.
                     and all(v and not v.startswith("-") and "/" not in v for v in named.values())
                     and all(named.get(flag(k), v[0]) in v for k, v in CHOICES.items())):
        print(USAGE, file=sys.stderr)
        return 2
    m, why = save(named) if args else (read() or probe(), NO_MACHINE)
    if not m:
        print(f"cos machine: {why}", file=sys.stderr)
        return 1
    print(json.dumps(m, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
