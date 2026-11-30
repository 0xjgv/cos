"""Where a lead's Rex pane opens: the ledger's playground, the Rex session <ledger>-leads, never its parent's tab.

Leads share a playground tab as the equal grid rex-agents makes of a tab that holds only its caller's workers
(2 side by side, 4 as 2x2, 9 as 3x3). A tab takes one more lead while every pane of the grid it would then hold
stays at least LEAST cells at the tab's size; the lead opens there, --with one of its leads. Else it opens in a new
tab of the playground (--new-session), which rex-agents creates when there is none. A resume replays its record's
placement, so the record's placement is rewritten to the same rule first. Rex does not rebalance a tab when a pane
closes, so after each open the tab's borders are evened out again.

usage: LEDGER_DIR=<ledger> leadpane.py rex-agents <launch|resume> ...
Runs rex-agents placed so, holding the ledger's leadpane.lock through it, and exits with its status."""
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

try:
    from .identities import owner_hash, worker_record, write_worker_record
except ImportError:
    from identities import owner_hash, worker_record, write_worker_record

LEADS_SUFFIX = "-leads"
LEAST = (80, 24)  # columns and rows each lead keeps, so a Claude Code permission prompt reads whole
BORDER = 2  # cells each split costs, measured on a 281x71 tab: two panes side by side read 139 columns each
WORKER = "rex-agents:"
NOT_FOUND = re.compile(r'(block|session) target "[^"\n]+" not found')
SHELLS = {"zsh", "bash", "sh", "fish", "dash", "ksh", "tcsh", "csh", "nu", "login"}


class Error(Exception):
    pass


def rex(*args, parse=True, stdin=None):
    try:
        done = subprocess.run(["rex", "--autostart=false", "--timeout", "8s", *args], capture_output=True, text=True,
                              timeout=10, input=stdin, stdin=None if stdin is not None else subprocess.DEVNULL)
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


def window_of(found, block):
    """The window (tab) of found that holds block, or None."""
    for window in found.get("windows", []):
        if any(b.get("block_id") == block for layer in window.get("layers", []) for b in layer.get("blocks", [])):
            return window
    return None


def tips(node):
    """The leaf nodes of a Rex layout node, left to right and top to bottom."""
    split = node.get("split")
    return tips(split["before"]) + tips(split["after"]) if split else [node]


def columns(node):
    """The side-by-side parts of a Rex layout node, left to right, as rex-agents reads a grid."""
    split = node.get("split")
    if split and split["direction"] == "horizontal":
        return columns(split["before"]) + columns(split["after"])
    return [node]


def layout(window):
    """The tab's layout when it is one tiled layer (nothing floats), else None."""
    layers = window.get("layers") or []
    return layers[0].get("layout") if len(layers) == 1 else None


def measure(found):
    """(columns, rows) of found's tabs, which share their Rex client's window: from the first pane a client has
    sized, scaled up by the pane's share of its tab (rect); None when no client has sized one. A pane no client
    has shown reads 80x24 with no desired size, and one Rex cannot size, none: neither counts."""
    for root in filter(None, map(layout, found.get("windows") or [])):
        for leaf in tips(root):
            try:
                got = rex("block", "call", "-s", found["session_id"], "-b", leaf["block_id"], "size")
            except Error:
                continue
            cells = (got.get("columns"), got.get("rows")) if isinstance(got, dict) and got.get("desired") else (0, 0)
            rect = leaf.get("rect") or ()
            if len(rect) == 4 and rect[2] > 0 and rect[3] > 0 and all(isinstance(c, int) and c > 0 for c in cells):
                return round((cells[0] + BORDER) / rect[2]) - BORDER, round((cells[1] + BORDER) / rect[3]) - BORDER
    return None


def grown(counts):
    """Leads per column, left to right, once rex-agents adds one to a grid tab: below the leftmost shortest column
    while it holds fewer than there are columns, else in a new column that takes the last column's lowest lead."""
    counts = list(counts)
    i = counts.index(min(counts))
    if counts[i] < len(counts):
        counts[i] += 1
    elif counts[i] == 1:
        counts.append(1)
    else:
        counts[-1] -= 1
        counts.append(2)
    return counts


def usable(counts, size):
    """Whether a grid of counts leads per column, its columns even and each column's rows even, leaves every pane
    LEAST cells in a tab of size (columns, rows)."""
    def cells(total, parts):
        return (total - BORDER * (parts - 1)) // parts
    return cells(size[0], len(counts)) >= LEAST[0] and cells(size[1], max(counts)) >= LEAST[1]


def leads_label(ledger):
    """<ledger>-leads, within Rex's 64 characters: a long ledger name is cut and keeps a digest of itself."""
    name = Path(ledger).name
    if len(name) + len(LEADS_SUFFIX) > 64:
        name = name[:48] + "-" + hashlib.sha256(name.encode()).hexdigest()[:8]
    return name + LEADS_SUFFIX


def spot(ledger, owner, ignore=None):
    """(name, block) of owner's lead to open the next lead --with, in the first playground tab that holds only
    owner's leads and has room for one more; None for a new tab of the playground. A playground no client has sized
    yet takes the size of the caller's own Rex window ($REX_BLOCK's), where the client shows it too. ignore is a pane
    about to close, such as a husk cos revive replaces."""
    label, mine = leads_label(ledger), f"{WORKER}{owner_hash(owner)}:"
    for s in rex("ls", "--json")["sessions"]:
        found = view(s["session_id"]) if s.get("label") == label else None
        size = ()  # measured once a tab qualifies
        for window in (found or {}).get("windows") or []:
            root = layout(window)
            if not root:
                continue
            labels = {b.get("block_id"): str(b.get("label") or "") for b in window["layers"][0].get("blocks", [])}
            cols = [[leaf["block_id"] for leaf in tips(c) if leaf["block_id"] != ignore] for c in columns(root)]
            cols = [c for c in cols if c]
            if not cols or not all(labels.get(b, "").startswith(mine) for c in cols for b in c):
                continue
            if size == ():
                here = os.environ.get("REX_BLOCK")
                size = measure(found) or (measure(view(here) or {}) if here else None)
            if size and usable(grown([len(c) for c in cols]), size):
                return labels[cols[0][0]][len(mine):], cols[0][0]
    return None


def placed(ledger, command, owner=None, ignore=None):
    """(argv, block of the lead it opens beside or None): command, a rex-agents launch or resume argv, placed in
    owner's playground. A launch takes the placement as flags. A resume replays its record's, so the record is
    rewritten first; a missing one is left for rex-agents to report."""
    owner = owner or caller()
    try:
        beside, anchor = spot(ledger, owner, ignore) or (None, None)
    except (LookupError, TypeError) as exc:
        raise Error(f"cannot read the playground {leads_label(ledger)} in Rex: {exc!r}") from exc
    if command[1:2] == ["launch"]:
        flags = ["--with", beside] if beside else ["--new-session", leads_label(ledger)]
        return [command[0], "launch", *flags, *command[2:]], anchor
    name = command[command.index("--name") + 1]
    if rec := worker_record(owner, name):
        write_worker_record(owner, name, dict(rec, tab=False, group=None, beside=beside,
                                              new_session=False if beside else leads_label(ledger)))
    return command, anchor


def even(anchor):
    """Even out the borders of anchor's tab: equal columns, and equal rows within each column."""
    found = view(anchor)
    window = window_of(found, anchor) if found else None
    root = layout(window) if window else None

    def span(node, direction):
        split = node.get("split")
        if split and split["direction"] == direction:
            return span(split["before"], direction) + span(split["after"], direction)
        return 1

    def walk(node):
        split = node.get("split")
        if not split:
            return
        direction, before = split["direction"], span(split["before"], split["direction"])
        ratio = before / (before + span(split["after"], direction))
        if abs(split["ratio"] - ratio) > 1e-3:
            rex("api", "call", "session.resize_pane", "-", parse=False, stdin=json.dumps(dict(
                session_id=found["session_id"], direction=direction, ratio=ratio,
                before_block_id=tips(split["before"])[-1]["block_id"],
                after_block_id=tips(split["after"])[0]["block_id"])))
        walk(split["before"])
        walk(split["after"])

    if root:
        walk(root)


def runs(session, block):
    """Whether Rex runs a program other than a bare shell with no agent status records in block of session."""
    got = [rex("block", "call", "-s", session, "-b", block, method) for method in ("process", "program_status")]
    if not all(isinstance(g, dict) for g in got):
        raise Error(f"rex block call {block}: not an object")
    name = str((got[0].get("foreground") or {}).get("name") or "").lstrip("-")
    return not (name in SHELLS and not got[1].get("records"))


def lock(ledger, wait=60):
    held = open(Path(ledger) / "leadpane.lock", "a")
    for _ in range(wait * 2):
        try:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return held
        except BlockingIOError:
            time.sleep(0.5)
    held.close()
    raise Error(f"another placement has held {Path(ledger) / 'leadpane.lock'} for {wait}s")


def run(ledger, command, execute, owner=None, ignore=None):
    """execute(argv) for command placed in owner's playground, under the ledger's lock; then evens out the tab it
    joined. A failed evening costs a stderr line, never the result."""
    owner = owner or caller()
    with lock(ledger):
        argv, anchor = placed(ledger, command, owner, ignore)
        try:
            return execute(argv)
        finally:
            try:
                if anchor:
                    even(anchor)
            except (Error, LookupError, TypeError) as exc:
                print(f"leadpane: the tab stays uneven: {exc}", file=sys.stderr)


def caller():
    """The calling conversation as rex-agents names it: Codex's thread first, then Claude Code's session."""
    for key, kind in (("CODEX_THREAD_ID", "codex"), ("CLAUDE_CODE_SESSION_ID", "claude-code")):
        if os.environ.get(key):
            return f"{kind}:{os.environ[key]}"
    return ""


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) < 2 or not os.environ.get("LEDGER_DIR"):
        print("usage: LEDGER_DIR=<ledger> leadpane.py rex-agents <launch|resume> ...", file=sys.stderr)
        sys.exit(2)
    try:
        sys.exit(run(os.environ["LEDGER_DIR"], args, lambda argv: subprocess.run(argv).returncode))
    except (Error, OSError) as exc:
        print(f"leadpane: {exc}", file=sys.stderr)
        sys.exit(1)
