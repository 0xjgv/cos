"""The `cos teammate ask`s in flight on this machine, so a lead that waits on a teammate's answer is not read as stuck.

A lead's ask (LEDGER_AS and LEDGER_DIR set) holds <state root>/.teammate-waits/<teammate>/<id>.json, {"task":
LEDGER_AS, "ledger": LEDGER_DIR's real path, "since": its start}, under an exclusive flock for as long as it runs. It
is the asker's record, kept out of teammates/<teammate>/, which an ask of a teammate on another machine never writes.
The kernel drops the lock when the ask ends or dies, SIGKILL included, so a file whose lock no one holds is a dead
ask's: no reader counts it, and the next ask on that teammate removes it. cos watchdog, cos doctor and cos board read
the live ones.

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


def held(f):
    """Whether a live ask holds f's lock. The probe is shared, so two probes never read each other as live."""
    try:
        fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    return False


@contextlib.contextmanager
def hold(root, name, task, ledger):
    """Record that task in ledger waits on the teammate name while the block runs, and nothing without a task and a
    ledger. The file is locked before it takes its name, so no reader sees a live ask's file unlocked. Best effort: an
    OSError leaves the ask unrecorded, never failed or held up."""
    f = None
    if task and ledger:
        waits = Path(root) / ".teammate-waits" / name
        mine = waits / f"{uuid.uuid4().hex}.json"
        try:
            waits.mkdir(parents=True, exist_ok=True)
            for other in waits.glob("*.json"):
                with contextlib.suppress(OSError), other.open() as g:
                    if not held(g):
                        other.unlink()
            f = mine.with_suffix(".tmp").open("w")
            fcntl.flock(f, fcntl.LOCK_EX)
            json.dump({"task": task, "ledger": os.path.realpath(ledger), "since": time.time()}, f)
            f.flush()
            os.replace(f.name, mine)
        except OSError:
            if f:
                with contextlib.suppress(OSError):
                    os.unlink(f.name)
                f.close()
                f = None
    try:
        yield
    finally:
        if f:
            with contextlib.suppress(OSError):
                mine.unlink()
            f.close()


def live(root):
    """Each ask in flight under root, as {teammate, task, ledger, since, queue}: queue counts the asks in flight on the
    same teammate that started before it. A file that cannot be read is skipped."""
    found = []
    for path in Path(root).glob(".teammate-waits/*/*.json"):
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError), path.open() as f:
            if held(f):
                w = json.load(f)
                found.append({"teammate": path.parent.name, "task": str(w["task"]),
                              "ledger": str(w["ledger"]), "since": float(w["since"])})
    for w in found:
        w["queue"] = sum(o["teammate"] == w["teammate"] and o["since"] < w["since"] for o in found)
    return found


def current(found, ledger, task, now):
    """The newest of found's waits of task in ledger, when it started under WAIT_S before now, else None."""
    ledger = os.path.realpath(ledger)
    return max((w for w in found if w["task"] == task and w["ledger"] == ledger and now - w["since"] < WAIT_S),
               key=lambda w: w["since"], default=None)


def line(w):
    return f"waiting on {w['teammate']} since {time.strftime('%H:%M', time.gmtime(w['since']))}Z (queue {w['queue']})"
