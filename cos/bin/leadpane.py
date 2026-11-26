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


def fits(blocks, anchor, owner):
    """Whether the tab of blocks takes another of owner's panes beside anchor.

    rex-agents grids only its caller's own workers, so it fits while every other pane is one of owner's workers
    and they number under LEAD_PANES; any other pane makes rex-agents split the anchor again."""
    mine = f"{WORKER}{owner_hash(owner)}:"
    others = [b for b in blocks if b.get("block_id") != anchor]
    return all(str(b.get("label") or "").startswith(mine) for b in others) and len(others) < LEAD_PANES


def seat(ledger, owner, avoid=None):
    """(session, block): a seat whose tab fits owner, made when none does.

    A seat is the pane in a tab labeled cos-seat of a Rex session labeled <ledger>-seat that is no worker's and
    not avoid (the chief's pane, when a chief started in a seat). Old --new-session launches left several
    sessions with one label, so they are listed, not named."""
    label = Path(ledger).name + SEAT_SUFFIX
    try:
        ids = [s["session_id"] for s in rex("ls", "--json")["sessions"] if s.get("label") == label]
    except (LookupError, TypeError) as exc:
        raise Error(f"cannot read Rex's sessions: {exc}") from exc
    views = [v for v in map(view, ids) if v]
    for found in views:
        for window in found.get("windows", []):
            if window.get("label") != SEAT:
                continue
            blocks = [b for layer in window.get("layers", []) for b in layer.get("blocks", [])]
            seats = [b["block_id"] for b in blocks
                     if not str(b.get("label") or "").startswith(WORKER) and b.get("block_id") != avoid]
            if seats and fits(blocks, seats[0], owner):
                return found["session_id"], seats[0]
    try:
        if views:
            block = rex("window", "new", "-s", views[0]["session_id"], SEAT, "--focus=false", "--json")["block_ids"][0]
        else:
            block = rex("new", label, "--window", SEAT, "--json")["initial_windows"][0]["block_ids"][0]
    except (LookupError, TypeError) as exc:
        raise Error(f"cannot read the seat Rex made in {label}: {exc}") from exc
    found = view(block)
    if not (found and found.get("session_id")):
        raise Error(f"the seat {block} Rex made is in no session")
    return found["session_id"], block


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


def chief(ledger):
    """(block, owner): the chief's pane from chief.lock, and the conversation chief-address.json records under
    the same lease token (None when it records another chief's)."""
    _, held = lease_status(Path(ledger) / "chief.lock")
    try:
        rec = json.loads((Path(ledger) / "chief-address.json").read_text())
    except (OSError, ValueError):
        rec = {}
    rec = rec if isinstance(rec, dict) else {}
    same = rec.get("session_id") and rec.get("token") == held.get("token")
    return held.get("block"), (f"claude-code:{rec['session_id']}" if same else None)


def pane(ledger, owner):
    """(session, block, fits): the chief's pane while Rex has it in a tab, else a seat that fits owner.

    The chief's tab fits only its own conversation's leads, so an earlier chief's lead, resumed after a restart,
    never takes the new chief's tab."""
    block, chief_owner = chief(ledger)
    found = view(block) if isinstance(block, str) and block.startswith("block:") else None
    blocks = tab(found, block) if found else None
    if blocks:
        return found["session_id"], block, fits(blocks, block, owner) and chief_owner in (None, owner)
    return (*seat(ledger, owner), True)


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
    session, block, ok = pane(ledger, owner)
    extra = []
    if not ok and command[1:2] == ["launch"]:
        extra = ["--tab"]
    elif not ok and not rec.get("tab"):
        session, block = seat(ledger, owner, avoid=block)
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
