"""Where a lead's Rex pane opens: beside the chief's pane, in the chief's tab.

The chief's pane is the block `cos chief` wrote to the ledger's chief.lock, kept after the chief quits so its
leads stay together. When that pane is gone, or no chief ever ran in Rex, leads open beside the ledger's seat:
a shell pane in a tab labeled cos-seat of the Rex session <ledger>-seat, made when missing, where a new chief
can start. A launch that does not fit the anchor's tab opens in its own tab of the anchor's session.

usage: LEDGER_DIR=<ledger> leadpane.py rex-agents <launch|resume> ...
Runs rex-agents with --session and --block of that pane, holding the ledger's leadpane.lock through it."""
import fcntl
import json
import os
import re
import subprocess
import sys
from pathlib import Path

try:
    from .identities import owner_hash, worker_record
    from .leases import lease_status
except ImportError:
    from identities import owner_hash, worker_record
    from leases import lease_status

SEAT = "cos-seat"
SEAT_SUFFIX = "-seat"  # not the ledger's name, which older --new-session leads' sessions carry
LEAD_PANES = 6
WORKER = "rex-agents:"
NOT_FOUND = re.compile(r'(block|session) target "[^"\n]+" not found')


class Error(Exception):
    pass


def rex(*args):
    try:
        done = subprocess.run(["rex", "--autostart=false", "--timeout", "8s", *args], capture_output=True, text=True,
                              timeout=10, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Error(f"rex {args[0]} failed: {exc}") from exc
    if done.returncode:
        lines = done.stderr.strip().splitlines()
        raise Error(lines[0] if lines else f"rex {args[0]} exited {done.returncode}")
    try:
        return json.loads(done.stdout)
    except ValueError as exc:
        raise Error(f"rex {args[0]}: {exc}") from exc


def view(target):
    """The session holding target (a block or session id), or None when Rex has no such target."""
    try:
        return rex("session", "inspect", target, "--json")
    except Error as exc:
        if NOT_FOUND.search(str(exc)):
            return None
        raise


def tab(found, block):
    """The blocks of the tab that holds block, or None when it is in none."""
    for window in found.get("windows", []):
        blocks = [b for layer in window.get("layers", []) for b in layer.get("blocks", [])]
        if any(b.get("block_id") == block for b in blocks):
            return blocks
    return None


def seat(label):
    """The seat: the pane in a tab labeled cos-seat that is no worker's, in a Rex session labeled label.

    Old --new-session launches left several sessions with one label, so they are listed, not named."""
    try:
        ids = [s["session_id"] for s in rex("ls", "--json")["sessions"] if s.get("label") == label]
    except (LookupError, TypeError) as exc:
        raise Error(f"cannot read Rex's sessions: {exc}") from exc
    views = [v for v in map(view, ids) if v]
    for found in views:
        for window in found.get("windows", []):
            if window.get("label") == SEAT:
                for layer in window.get("layers", []):
                    for b in layer.get("blocks", []):
                        if not str(b.get("label") or "").startswith(WORKER):
                            return found, b["block_id"]
    try:
        if views:
            block = rex("window", "new", "-s", views[0]["session_id"], SEAT, "--focus=false", "--json")["block_ids"][0]
        else:
            block = rex("new", label, "--window", SEAT, "--json")["initial_windows"][0]["block_ids"][0]
    except (LookupError, TypeError) as exc:
        raise Error(f"cannot read the seat Rex made in {label}: {exc}") from exc
    return view(block), block


def lock(ledger):
    """Held from the placement through the rex-agents call, so two never pick the same slot or make two seats."""
    held = open(Path(ledger) / "leadpane.lock", "a")
    fcntl.flock(held, fcntl.LOCK_EX)
    return held


def caller():
    """The calling conversation as rex-agents names it: Codex's thread first, then Claude Code's session."""
    for key, kind in (("CODEX_THREAD_ID", "codex"), ("CLAUDE_CODE_SESSION_ID", "claude-code")):
        if os.environ.get(key):
            return f"{kind}:{os.environ[key]}"
    return ""


def pane(ledger, owner):
    """(session, block, fits): the pane leads open beside, and whether its tab takes another of owner's panes.

    rex-agents grids only its caller's own workers, so a tab fits while every other pane in it is one of owner's
    workers and they number under LEAD_PANES; any other pane makes rex-agents split the anchor again."""
    _, held = lease_status(Path(ledger) / "chief.lock")
    block = held.get("block")
    found = view(block) if isinstance(block, str) and block.startswith("block:") else None
    if not (found and tab(found, block)):
        found, block = seat(Path(ledger).name + SEAT_SUFFIX)
    blocks = tab(found or {}, block)
    if not blocks:
        raise Error(f"pane {block} is in no Rex tab")
    others = [b for b in blocks if b.get("block_id") != block]
    mine = f"{WORKER}{owner_hash(owner)}:"
    fits = all(str(b.get("label") or "").startswith(mine) for b in others) and len(others) < LEAD_PANES
    return found["session_id"], block, fits


def placed(ledger, command, owner=None):
    """command, a rex-agents launch or resume argv, aimed at the lead pane with --session and --block.

    A launch that does not fit opens in its own tab (--tab). A resume replays its launch's placement and takes no
    --tab, so one that does not fit opens beside the seat. A resume whose record places it by itself (an older
    --new-session lead, --with, --group) or that has no record is left as it is: no seat is made for it."""
    owner, rec = owner or caller(), {}
    if command[1:2] == ["resume"]:
        rec = worker_record(owner, command[command.index("--name") + 1])
        if not rec or rec.get("new_session") or rec.get("group") or rec.get("beside"):
            return command
    session, block, fits = pane(ledger, owner)
    extra = []
    if not fits and command[1:2] == ["launch"]:
        extra = ["--tab"]
    elif not fits and not rec.get("tab"):
        found, block = seat(Path(ledger).name + SEAT_SUFFIX)
        if not (found or {}).get("session_id"):
            raise Error(f"the seat {block} is in no Rex session")
        session = found["session_id"]
    return [command[0], "--session", session, "--block", block, *command[1:], *extra]


if __name__ == "__main__":
    if len(sys.argv) < 3 or not os.environ.get("LEDGER_DIR"):
        print("usage: LEDGER_DIR=<ledger> leadpane.py rex-agents <launch|resume> ...", file=sys.stderr)
        sys.exit(2)
    ledger = os.environ["LEDGER_DIR"]
    try:
        held = lock(ledger)
        argv = placed(ledger, sys.argv[1:])
    except (Error, OSError) as exc:
        print(f"leadpane: {exc}", file=sys.stderr)
        sys.exit(1)
    os.set_inheritable(held.fileno(), True)
    os.execvp(argv[0], argv)
