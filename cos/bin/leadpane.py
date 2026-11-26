"""Where a lead's Rex pane opens: beside the chief's pane, in the chief's tab.

The chief's pane is the block `cos chief` wrote to the ledger's chief.lock, kept after the chief quits so its
leads stay together. When that pane is gone, or no chief ever ran in Rex, leads open beside the ledger's seat:
a shell pane in a tab labeled cos-seat of the Rex session named after the ledger, made when missing, where a
new chief can start. A launch opens in its own tab of the anchor's session instead once the anchor's tab holds
a pane that is neither the anchor nor a worker, or LEAD_PANES workers.

usage: leadpane.py <seat session> rex-agents <command> ...
Runs rex-agents with --session and --block of that pane, and --tab for a launch that does not fit."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

try:
    from .leases import lease_status
except ImportError:
    from leases import lease_status

SEAT = "cos-seat"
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


def pane(ledger, label):
    """(session, block, fits): the pane leads open beside, and whether its tab takes another lead pane."""
    _, owner = lease_status(Path(ledger) / "chief.lock")
    block = owner.get("block")
    found = view(block) if isinstance(block, str) and block.startswith("block:") else None
    if not (found and tab(found, block)):
        found, block = seat(label)
    blocks = tab(found or {}, block)
    if not blocks:
        raise Error(f"pane {block} is in no Rex tab")
    others = [b for b in blocks if b.get("block_id") != block]
    workers = sum(str(b.get("label") or "").startswith(WORKER) for b in others)
    return found["session_id"], block, workers == len(others) and workers < LEAD_PANES


def placed(ledger, label, command):
    """command, a rex-agents argv, aimed at the lead pane: --session and --block, and --tab for a launch that does not fit."""
    session, block, fits = pane(ledger, label)
    argv = [command[0], "--session", session, "--block", block, *command[1:]]
    if command[1:2] == ["launch"] and not fits:
        argv.append("--tab")
    return argv


if __name__ == "__main__":
    if len(sys.argv) < 4 or not os.environ.get("LEDGER_DIR"):
        print("usage: LEDGER_DIR=<ledger> leadpane.py <seat session> rex-agents <command> ...", file=sys.stderr)
        sys.exit(2)
    try:
        argv = placed(os.environ["LEDGER_DIR"], sys.argv[1], sys.argv[2:])
    except Error as exc:
        print(f"leadpane: {exc}", file=sys.stderr)
        sys.exit(1)
    os.execvp(argv[0], argv)
