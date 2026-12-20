#!/usr/bin/env python3
"""cos leftovers [--remove]: what older cos versions left on this machine that no cos code uses now. It lists, and writes
nothing; --remove deletes the rows marked remove. The installer runs the listing last.

Removed only with proof cos made it: a regular file of this user, in no linked folder, under a name only cos writes, that
holds what cos wrote there (GONE, or a wheel older than this cos), with no process holding its lock; or a dead skill link
into an installed cos. One without that proof is named and stays. KEPT is never removed: no rerun can make it again.

Runs under the system python3 (3.9); stdlib only."""
import fcntl
import json
import os
import re
import stat
import sys
from pathlib import Path

import actions
import effects
from verify import escaped

HEX = "[0-9a-f]" * 16
# What cos wrote in a file: the files that hold it, under the state root; */ is a ledger. A lock goes after what it guards.
GONE = {
    rb"[\d.]+ [\d.]+\n": " ".join(f".sweeps/{loop}" for loop in (
        "canary", "doctor", "failover", "merge-verified", "promises", "restart-stale", "revive", "wakes", "watchdog")),
    rb"[\[{].*": ".doctor-alerted.json .sessions/failover.json .sessions/revives.json .sessions/chief-revives.json "
                f".sessions/asker-revives.json .sessions/claims/{HEX}.json */pr-state.json */chief-address.json */chief.lock",
    rb"": f".doctor-alerted.lock .sessions/stops-{HEX}.lock .sessions/failover.lock .sessions/revives.lock "
          ".sessions/chief-revives.lock .sessions/asker-revives.lock .sessions/revive-since "
          ".sessions/revive-all-leads-since */heartbeat.lock */chief-address.json.lock"}
KEPT = ("doctor-launchd.log", "heartbeat-launchd.log", "restate-server-launchd.log", ".sessions/stops.jsonl",
        ".sessions/stops-*.lock", ".sessions/claims", ".sweeps", "*/doorbell.log", "*/agy", "*/actions.jsonl", "distill",
        ".distill-*", "improve", ".canary", ".verify", ".restate", "profiles/*/memory")
WHEEL = re.compile(r"cos-(\d+)\.(\d+)\.(\d+)-py3-none-any\.whl")


def doubt(path, base, wrote, remove):
    """Why path, under base, stays, else None: proven cos's, and gone when remove. wrote matches what cos wrote in it;
    None for a skill link."""
    try:
        if wrote is None:
            if not os.readlink(path).endswith(f"/site-packages/cos/skills/{path.name}"):
                return "not a link cos made"
            return "its target is there" if path.exists() else path.unlink() if remove else None
        if any(d.is_symlink() for d in path.parents if base in d.parents):
            return "its folder is a link"
        st = path.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid():
            return "not a file of yours"
        # The lock its writer held: x.json.lock or x.lock beside it, else its own.
        lock = next(p for p in (path.with_name(path.name + ".lock"), path.with_suffix(".lock"), path) if p.exists())
        with open(path, "rb") as f, open(lock, "rb") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            data = f.read()
            if not re.fullmatch(wrote, data, re.S) or data[:1] in (b"[", b"{") and json.loads(data) is None:
                return "not what cos wrote there"
            if remove:
                path.unlink()
    except (FileNotFoundError, StopIteration):  # another run took it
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
            if t.get("state") in ("done", "dropped"):
                trees.update(w for w in [f.get("worktree")] if w and os.path.isdir(w))
                if f.get("repo") and f.get("branch") and effects.git(
                        f["repo"], "show-ref", "-q", "--verify", f"refs/heads/{f['branch']}")[0]:
                    branches.add((f["repo"], f["branch"]))
    return len(trees), len(branches)


def main(argv):
    if argv not in ([], ["--remove"]):
        print("usage: cos leftovers [--remove]", file=sys.stderr)
        return 2
    os.environ.pop("LEDGER_DIR", None)  # the machine's state root, not one ledger's parent
    root, failed = Path(effects.state_root()), False
    releases = Path(os.environ.get("COS_HOME") or Path.home() / ".local/share/cos") / "releases"
    mine = re.search(r'__version__ = "(\d+)\.(\d+)\.(\d+)', (Path(__file__).parents[1] / "__init__.py").read_text())

    def found(name):
        return [p for p in sorted(root.glob(name)) if name[0] != "*" or (p.parent / "events.jsonl").exists()]
    rows = [(root, name, wrote, found(name)) for wrote, names in GONE.items() for name in names.split()]
    rows.append((releases, "cos-*-py3-none-any.whl", rb"PK\x03\x04.*", [  # newer: an install under way
        p for p in sorted(releases.glob("cos-*.whl"))
        if (releases / f"cos-{'.'.join(mine.groups())}-py3-none-any.whl").exists() and (v := WHEEL.fullmatch(p.name)) and tuple(map(int, v.groups())) < tuple(map(int, mine.groups()))]))
    for home in {os.path.realpath(h): Path(h) for h in (*actions.homes(), os.path.expanduser("~/.agents"))}.values():
        rows.append((home, "skills/*", None, [p for p in sorted(home.glob("skills/*")) if not p.exists()]))
    for base, name, wrote, paths in rows:
        why = {p: doubt(p, base, wrote, argv) for p in paths}
        if n := sum(w is None for w in why.values()):
            print(f"{'removed' if argv else 'remove'} {n}: {escaped(str(base / name)).replace(HEX, '*')}")
        for p, w in why.items():
            if w:
                print(f"kept {escaped(str(p))}: {w}", file=sys.stderr if w.startswith("failed") else sys.stdout)
                failed |= w.startswith("failed")
    judged = {p for *_, paths in rows for p in paths}
    for p in (p for name in KEPT for p in found(name) if p not in judged):
        print(f"kept {escaped(str(p))}: cos never removes it; it is yours to keep or delete")
    trees, branches = closed()
    print(f"cos keeps {sum(1 for _ in (root / 'verify').glob('*.*'))} files of verify records, {len(effects.ledgers()[1])} "
          f"ledgers, and {trees} worktrees and {branches} branches of closed tasks")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
