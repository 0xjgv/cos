"""The `cos teammate ask`s in flight on this machine, so a lead that waits on a teammate's answer is not read as stuck.

A lead's ask (LEDGER_AS and LEDGER_DIR set) holds <LEDGER_DIR>/teammate-waits/<teammate>/<id>.json, {"lead":
LEDGER_AS, "since": its start}, under an exclusive flock for as long as it runs; an ask with either unset records
nothing. It is the asker's record, kept in its own ledger, so its waits move with the ledger and go with it, and out
of teammates/<teammate>/, which an ask of a teammate on another machine never writes. The kernel drops the lock when the
ask ends or dies, SIGKILL included, so a file whose lock no one holds is a dead ask's: no reader counts it, and the
next ask on that teammate from that ledger removes it. cos watchdog, cos doctor and cos board read the live ones of
every ledger beside theirs.

entries is the one reader of a teammate's log, <state root>/teammates/<name>/requests.jsonl, for cos teammate and
cos evidence.

Runs under the system python3 (3.9); stdlib only, and imports no sibling, since cos/teammate.py imports it too.
"""
import contextlib
import fcntl
import json
import os
import time
import uuid
from pathlib import Path

WAIT_S = 3600  # a wait this old silences nothing: a lead still waiting then is chased as any other
STAGED_S = 60  # an unlocked staging file this old is a dead ask's: a live one locks its own as soon as it makes it


def held(f):
    """Whether a live ask holds f's lock. The probe is shared, so two probes never read each other as live."""
    try:
        fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    return False


def sweep(waits, now):
    """Remove each dead ask's file in waits: a record no one holds, and a staging file no one holds older than
    STAGED_S."""
    for other in [*waits.glob("*.json"), *waits.glob("*.tmp")]:
        with contextlib.suppress(OSError), other.open() as g:
            if not held(g) and (other.suffix == ".json" or now - os.fstat(g.fileno()).st_mtime > STAGED_S):
                other.unlink()


@contextlib.contextmanager
def hold(ledger, name, lead):
    """Record in ledger that lead waits on the teammate name while the block runs; nothing without a ledger and a lead,
    or once the ledger's folder is gone. The file is locked before it takes its name, so no reader sees a live ask's
    file unlocked; a staging file a sweep removed before it was locked is made once more. Best effort: an OSError
    leaves the ask unrecorded, never failed or held up."""
    f = at = None
    if ledger and lead:
        waits = Path(ledger) / "teammate-waits" / name
        mine = waits / f"{uuid.uuid4().hex}.json"
        with contextlib.suppress(OSError):
            waits.parent.mkdir(exist_ok=True)  # no parents: a ledger whose folder is gone is not made again
            waits.mkdir(exist_ok=True)
            sweep(waits, time.time())
            at = mine.with_suffix(".tmp")
            f = at.open("w")
            fcntl.flock(f, fcntl.LOCK_EX)
            if not os.fstat(f.fileno()).st_nlink:  # swept before its lock: an ask stalled over STAGED_S in between
                f.close()
                f = at.open("w")
                fcntl.flock(f, fcntl.LOCK_EX)
            json.dump({"lead": lead, "since": time.time()}, f)
            f.flush()
            os.replace(at, mine)
            at = mine
    try:
        yield
    finally:
        # Unlinked first, so no reader sees it unlocked; a close whose flush failed writes again, and raises again.
        with contextlib.suppress(OSError):
            if at:
                at.unlink()
        with contextlib.suppress(OSError):
            if f:
                f.close()


def live(root):
    """Each recorded ask in flight in the ledgers under root, as {teammate, ledger (its folder's name), lead, since,
    queue}: queue counts the recorded asks in flight on the same teammate, from any ledger under root, that started
    before it, each file once, so a ledger reached twice (a symlink beside it) is listed under both names and counted
    once. A ledger or file that cannot be read is skipped."""
    found, files, ledgers = [], {}, []
    with contextlib.suppress(OSError):
        ledgers = list(Path(root).iterdir())
    for ledger in ledgers:
        try:
            paths = list(ledger.glob("teammate-waits/*/*.json"))
        except OSError:
            continue
        for path in paths:
            with contextlib.suppress(OSError, ValueError, KeyError, TypeError), path.open() as f:
                if held(f):
                    w, st = json.load(f), os.fstat(f.fileno())
                    found.append({"teammate": path.parent.name, "ledger": ledger.name, "lead": str(w["lead"]),
                                  "since": float(w["since"])})
                    files[st.st_dev, st.st_ino] = found[-1]
    for w in found:
        w["queue"] = sum(o["teammate"] == w["teammate"] and o["since"] < w["since"] for o in files.values())
    return found


def current(found, ledger, lead, now):
    """The newest of found's waits of lead in ledger (a ledger's folder, matched by its name), when it started under
    WAIT_S before now, else None."""
    name = Path(ledger).name
    return max((w for w in found if w["lead"] == lead and w["ledger"] == name and now - w["since"] < WAIT_S),
               key=lambda w: w["since"], default=None)


def line(w):
    return f"waiting on {w['teammate']} since {time.strftime('%H:%M', time.gmtime(w['since']))}Z (queue {w['queue']})"


def entries(log):
    """The log's records, each line that holds a JSON object in UTF-8, and how many other non-blank lines it skipped: a
    line cut short by a killed ask, or any other. One lost record never hides the rest from a thread,
    tidy, the report or cos evidence."""
    found, skipped = [], 0
    for line in log.read_bytes().split(b"\n") if log.exists() else []:
        if not line.strip():
            continue
        try:
            e = json.loads(line.decode())
        except (ValueError, RecursionError):
            e = None
        if isinstance(e, dict):
            found.append(e)
        else:
            skipped += 1
    return found, skipped
