"""Where a lead's Rex pane opens: beside the chief's pane, in the chief's tab.

The chief's pane is the block `cos chief` wrote to the ledger's chief.lock, kept after the chief quits while
Rex still has it. A lead joins the chief's tab while that tab fits it; else a launch opens in its own tab of
the chief's session (--tab). With no chief pane in Rex, each lead opens in its own tab of the Rex session
<ledger>-leads (--new-session; not the ledger's name, which older --new-session leads' sessions carry). A
resume replays its launch's placement and takes neither flag, so one that does not fit the chief's tab opens
beside a shell in a new tab of <ledger>-leads, which is closed once the resume returns: the lead keeps the tab.

usage: LEDGER_DIR=<ledger> leadpane.py rex-agents <launch|resume> ...
Runs rex-agents placed so, holding the ledger's leadpane.lock through it, and exits with its status."""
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

LEADS_SUFFIX = "-leads"
LEAD_PANES = 6
WORKER = "rex-agents:"
NOT_FOUND = re.compile(r'(block|session) target "[^"\n]+" not found')


class Error(Exception):
    pass


def rex(*args, parse=True):
    try:
        done = subprocess.run(["rex", "--autostart=false", "--timeout", "8s", *args], capture_output=True, text=True,
                              timeout=10, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Error(f"rex {args[0]} failed: {exc}") from exc
    if done.returncode:
        lines = done.stderr.strip().splitlines()
        raise Error(lines[0] if lines else f"rex {args[0]} exited {done.returncode}")
    if not parse:
        return None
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


def scratch(ledger):
    """(session, block): a shell in a new tab of <ledger>-leads, made for one resume to open beside.

    Old --new-session launches left several sessions with one label, so they are listed, not named."""
    label = Path(ledger).name + LEADS_SUFFIX
    try:
        ids = [s["session_id"] for s in rex("ls", "--json")["sessions"] if s.get("label") == label]
        if ids:
            return ids[0], rex("window", "new", "-s", ids[0], "--focus=false", "--json")["block_ids"][0]
        made = rex("new", label, "--json")
        return made["session_id"], made["initial_windows"][0]["block_ids"][0]
    except (LookupError, TypeError) as exc:
        raise Error(f"cannot read the tab Rex made in {label}: {exc}") from exc


def placed(ledger, command, owner=None):
    """(argv, scratch block or None): command, a rex-agents launch or resume argv, placed for owner.

    The chief's tab fits only its own conversation's leads, so an earlier chief's lead, resumed after a restart,
    never takes the new chief's tab. A resume whose record places it by itself (an older --new-session lead,
    --with, --group) or that has no record is left as it is."""
    owner, rec = owner or caller(), {}
    launch = command[1:2] == ["launch"]
    if not launch:
        rec = worker_record(owner, command[command.index("--name") + 1])
        if not rec or rec.get("new_session") or rec.get("group") or rec.get("beside"):
            return command, None
    block, chief_owner = chief(ledger)
    found = view(block) if isinstance(block, str) and block.startswith("block:") else None
    blocks = tab(found, block) if found else None
    at = [command[0], "--session", found["session_id"], "--block", block, *command[1:]] if blocks else None
    if blocks and fits(blocks, block, owner) and chief_owner in (None, owner):
        return at, None
    if launch:
        if blocks:
            return at + ["--tab"], None
        return [command[0], "launch", "--new-session", Path(ledger).name + LEADS_SUFFIX, *command[2:]], None
    if blocks and rec.get("tab"):
        return at, None
    session, block = scratch(ledger)
    return [command[0], "--session", session, "--block", block, *command[1:]], block


def lock(ledger):
    """Held from the placement through the rex-agents call, so two never pick the same slot."""
    held = open(Path(ledger) / "leadpane.lock", "a")
    fcntl.flock(held, fcntl.LOCK_EX)
    return held


def run(ledger, command, execute, owner=None):
    """execute(argv) for command placed for owner, under the ledger's lock; then closes the scratch tab's shell,
    so the resumed lead has the tab. A failed close costs a stderr line."""
    with lock(ledger):
        argv, temp = placed(ledger, command, owner)
        try:
            return execute(argv)
        finally:
            if temp:
                try:
                    rex("block", "close", "-s", temp, temp, parse=False)
                except Error as exc:
                    print(f"leadpane: the shell {temp} stays open: {exc}", file=sys.stderr)


def caller():
    """The calling conversation as rex-agents names it: Codex's thread first, then Claude Code's session."""
    for key, kind in (("CODEX_THREAD_ID", "codex"), ("CLAUDE_CODE_SESSION_ID", "claude-code")):
        if os.environ.get(key):
            return f"{kind}:{os.environ[key]}"
    return ""


if __name__ == "__main__":
    if len(sys.argv) < 3 or not os.environ.get("LEDGER_DIR"):
        print("usage: LEDGER_DIR=<ledger> leadpane.py rex-agents <launch|resume> ...", file=sys.stderr)
        sys.exit(2)
    try:
        sys.exit(run(os.environ["LEDGER_DIR"], sys.argv[1:], lambda argv: subprocess.run(argv).returncode))
    except (Error, OSError) as exc:
        print(f"leadpane: {exc}", file=sys.stderr)
        sys.exit(1)
