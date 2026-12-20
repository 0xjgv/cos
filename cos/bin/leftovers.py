#!/usr/bin/env python3
"""cos leftovers [--remove]: what older cos versions left on this machine that no cos code uses now. It lists, and writes
nothing; --remove deletes the rows marked remove. The installer runs the listing last.

Removed only with proof cos made it: a name only cos writes (GONE, or an old wheel's), a regular file of this user, no
process holding its lock, and in it nothing or what cos wrote (WROTE, or JSON); or a dead skill link into an installed cos.
One without that proof is named and stays. KEPT is never removed, since no rerun can make it again.

Runs under the system python3 (3.9); stdlib only."""
import fcntl
import json
import os
import re
import stat
import sys
from contextlib import suppress
from pathlib import Path

import actions
import effects
from verify import escaped

# Under the state root; */ is a ledger.
GONE = (".doctor-alerted.json", ".doctor-alerted.lock", ".sweeps/*", ".sessions/stops-*.lock", ".sessions/failover.json",
        ".sessions/failover.lock", *(f".sessions/{w}revives.{x}" for w in ("", "chief-", "asker-") for x in ("json", "lock")),
        ".sessions/revive-since", ".sessions/revive-all-leads-since", ".sessions/claims/*.json", "*/heartbeat.lock",
        "*/pr-state.json", "*/chief-address.json", "*/chief-address.json.lock", "*/chief.lock")
KEPT = ("doctor-launchd.log", "heartbeat-launchd.log", "restate-server-launchd.log", ".sessions/stops.jsonl",
        "*/doorbell.log", "*/agy", "*/actions.jsonl", "distill", ".distill-*", "improve", ".canary", ".verify", ".restate",
        "profiles/*/memory")
WROTE = re.compile(rb"|[\d.]+ [\d.]+\n|PK\x03\x04.*", re.S)  # nothing, a loop's pass, a wheel's first bytes


def doubt(path, remove):
    """Why path stays, else None: proven cos's, and gone when remove."""
    try:
        st = path.lstat()
        if stat.S_ISLNK(st.st_mode) and os.readlink(path).endswith(f"/site-packages/cos/skills/{path.name}"):
            return path.unlink() if remove else None
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid():
            return "not a file of yours"
        with open(path, "rb") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            data = f.read()
            if not WROTE.fullmatch(data):
                json.loads(data)
            if remove:
                os.unlink(path)
    except FileNotFoundError:  # another run took it
        return None
    except BlockingIOError:
        return "a process holds its lock"
    except ValueError:
        return "not what cos wrote there"
    except OSError as e:
        return f"failed: {e.strerror}"
    return None


def closed():
    """How many worktrees, and how many branches, of every ledger's done and dropped tasks are still there."""
    trees, branches = set(), set()
    for ledger in effects.ledgers()[1]:
        board = effects.read_board(dict(os.environ, LEDGER_DIR=ledger))
        if board is None:
            print(f"cos leftovers: {escaped(ledger)}: ledger read failed, so its tasks are not counted", file=sys.stderr)
        for t in (board or {"tasks": []})["tasks"]:
            f = t.get("fields") or {}
            if t.get("state") in ("done", "dropped") and f.get("repo") and f.get("branch"):
                trees.update(w for w in [f.get("worktree")] if w and os.path.isdir(w))
                if effects.git(f["repo"], "show-ref", "-q", "--verify", f"refs/heads/{f['branch']}")[0]:
                    branches.add((f["repo"], f["branch"]))
    return len(trees), len(branches)


def main(argv):
    if argv not in ([], ["--remove"]):
        print("usage: cos leftovers [--remove]", file=sys.stderr)
        return 2
    root, failed = Path(effects.state_root()), False
    releases = Path(os.environ.get("COS_HOME") or Path.home() / ".local/share/cos") / "releases"
    version = re.search(r'__version__ = "(.*)"', (Path(__file__).parents[1] / "__init__.py").read_text())[1]
    wheels, mine = "cos-[0-9]*-py3-none-any.whl", releases / f"cos-{version}-py3-none-any.whl"
    rows = {root / name: [p for p in sorted(root.glob(name)) if name[0] != "*" or (p.parent / "events.jsonl").exists()]
            for name in GONE}
    rows[releases / wheels] = [p for p in sorted(releases.glob(wheels)) if p != mine and mine.exists()]
    for home in dict.fromkeys((*actions.homes(), os.path.expanduser("~/.agents"))):
        rows[Path(home, "skills/*")] = [p for p in sorted(Path(home).glob("skills/*")) if not p.exists()]
    for name, found in rows.items():
        why = {p: doubt(p, argv) for p in found}
        if n := sum(w is None for w in why.values()):
            print(f"{'removed' if argv else 'remove'} {n}: {escaped(str(name))}")
        for p, w in why.items():
            if w:
                print(f"kept {escaped(str(p))}: {w}", file=sys.stderr if w.startswith("failed") else sys.stdout)
                failed |= w.startswith("failed")
    for empty in (".sweeps", ".sessions/claims") if argv else ():
        with suppress(OSError):  # gone, or holding what stays
            (root / empty).rmdir()
    for p in (p for name in KEPT for p in sorted(root.glob(name))):
        print(f"kept {escaped(str(p))}: a record or a folder of an older cos, yours to delete")
    trees, branches = closed()
    print(f"cos keeps {sum(1 for _ in (root / 'verify').glob('*'))} files of verify records, {len(effects.ledgers()[1])} "
          f"ledgers, and {trees} worktrees and {branches} branches of closed tasks")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
