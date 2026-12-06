"""Where a lead's Rex pane opens: the ledger's playground, the Rex session <ledger>-leads, never its parent's tab.

Leads share a playground tab as the equal grid rex-agents makes of a tab that holds only its caller's workers
(2 side by side, 4 as 2x2, 9 as 3x3). A tab takes one more lead while every pane of the grid it would then hold
stays at least LEAST cells at the tab's size; the lead opens there, --with one of its leads. Else it opens in a new
tab of the playground (--new-session), which rex-agents creates when there is none. A resume takes the same flags.
Rex does not rebalance a tab when a pane closes, so after each open the tab's borders are evened out again.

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
    from . import identities
    from .identities import owner_hash
except ImportError:
    import identities
    from identities import owner_hash

LEADS_SUFFIX = "-leads"
LEAST = (80, 24)  # columns and rows each lead keeps, so a Claude Code permission prompt reads whole
BORDER = 2  # cells each split costs, measured on a 281x71 tab: two panes side by side read 139 columns each
WORKER = "rex-agents:"
HUMAN = "-"  # rex-agents' owner for a worker launched from a shell with no agent conversation
VALID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}")  # rex-agents' NAME, for a session label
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
    """The session holding target (a block or session id), or None when Rex says it has no such target, naming that
    target, as Rex names the one it was given. Any other failure, a not-found naming another target included, or a
    reply that is no JSON object raises Error: nothing shows target gone."""
    try:
        found = rex("session", "inspect", target, "--json")
    except Error as exc:
        if re.search(rf'(block|session) target "{re.escape(target)}" not found', str(exc)):
            return None
        raise
    if not isinstance(found, dict):
        raise Error(f"rex session inspect {target}: the reply is no JSON object")
    return found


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


def measure(session, window, whole=False):
    """(columns, rows) of a tab, at least: from its panes a Rex client has sized (a desired size), each axis read
    from the pane with the largest share of it (rect) and rounded down, since Rex rounds each pane to whole cells;
    None when no pane is sized (a pane no client has shown reads 80x24 with no desired size), and False when Rex
    cannot size one of them, so a tab read in part is never taken for another tab's size. whole: None unless every
    pane is sized, since a client that shows one pane alone (zoomed) sizes it as the whole tab."""
    best = [(0, 0), (0, 0)]  # (share, cells) per axis
    for leaf in tips(layout(window)):
        rect = leaf.get("rect") or ()
        if len(rect) != 4:
            continue
        try:
            got = rex("block", "call", "-s", session, "-b", leaf["block_id"], "size")
        except Error:
            return False
        cells = (got.get("columns"), got.get("rows")) if isinstance(got, dict) and got.get("desired") else (0, 0)
        if not all(isinstance(c, int) and c > 0 for c in cells):
            if whole:
                return None
            continue
        best = [max(b, (share, c)) for b, share, c in zip(best, rect[2:], cells)]
    if not all(share > 0 for share, _ in best):
        return None
    return tuple(c if share > 1 - 1e-9 else int((c + 1.5) / share) - BORDER for share, c in best)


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
    """<ledger>-leads as a valid Rex label (a letter or digit, then letters, digits, _ and -, 64 at most): a name
    that is not one, or too long, is cut to its valid characters and keeps a digest of itself."""
    name = Path(ledger).name
    if not VALID.fullmatch(name + LEADS_SUFFIX):
        name = re.sub(r"[^a-zA-Z0-9_-]", "-", name).lstrip("_-")[:48]
        name = f"{name}-" if name else ""
        name += hashlib.sha256(Path(ledger).name.encode()).hexdigest()[:8]
    return name + LEADS_SUFFIX


def spot(ledger, owner, ignore=None):
    """(name, block) of owner's lead to open the next lead --with, in the first playground tab with room for one
    more; None for a new tab of the playground. A tab qualifies when it is one tiled layer of owner's leads in
    columns, each a plain stack, the shape rex-agents grids. Its size is its own panes', else another tab's of the
    playground, which share their client's window, else the caller's own tab's ($REX_BLOCK's), since rex-agents
    creates the playground with no client attached and the human shows it in the caller's window; with none, a new
    tab. ignore is a pane about to close, such as a husk cos revive replaces."""
    label = leads_label(ledger)
    mine = f"{WORKER}{owner_hash(owner) or HUMAN}:"
    sizes = {}  # a tab's blocks -> its measured size, None or False (see measure), read once per placement
    near = []  # the caller's tab's size, read once per placement

    def size_of(session, window):
        key = tuple(leaf.get("block_id") for leaf in tips(layout(window)))
        if key not in sizes:
            sizes[key] = measure(session, window)
        return sizes[key]

    def callers():
        """The caller's own tab's size when a client sized every pane of it, else None: a guess for another tab must
        never exceed that tab, and a caller Rex cannot read never fails a launch."""
        here = os.environ.get("REX_BLOCK")
        if not near:
            try:
                found = view(here) if here else None
                tab = window_of(found, here) if found else None
                near.append(measure(found["session_id"], tab, whole=True) if tab and layout(tab) else None)
            except (Error, LookupError, TypeError):
                near.append(None)
        return near[0]

    for s in rex("ls", "--json")["sessions"]:
        found = view(s["session_id"]) if s.get("label") == label else None
        windows = [w for w in (found or {}).get("windows") or [] if layout(w)]

        def fallback():
            return next(filter(None, (size_of(found["session_id"], w) for w in windows)), None) or callers()

        for window in windows:
            labels = {b.get("block_id"): str(b.get("label") or "") for b in window["layers"][0].get("blocks", [])}
            cols = columns(layout(window))
            if any(stacked(c) is None for c in cols):
                continue
            cols = [c for c in ([b for b in stacked(c) if b != ignore] for c in cols) if c]
            if not cols or not all(labels.get(b, "").startswith(mine) and ":" not in labels[b][len(mine):]
                                   for c in cols for b in c):
                continue
            size = size_of(found["session_id"], window)
            if size is False:
                continue
            size = size or fallback()
            if size and usable(grown([len(c) for c in cols]), size):
                return labels[cols[0][0]][len(mine):], cols[0][0]
    return None


def stacked(node):
    """The blocks of a column, top to bottom, when it is a plain stack (vertical splits only); else None."""
    split = node.get("split")
    if not split:
        return [node["block_id"]]
    if split["direction"] != "vertical":
        return None
    before, after = stacked(split["before"]), stacked(split["after"])
    return before + after if before is not None and after is not None else None


def placed(ledger, command, owner=None, ignore=None):
    """(argv, block of the lead it opens beside or None): command, a rex-agents launch or resume argv, placed in
    owner's playground with --with a lead there or --new-session."""
    owner = owner or caller()
    if command[1:2] == ["resume"] and not resumes_placed(command[0]):
        raise Error(f"{command[0]} resume takes no --with or --new-session: update rex-agents to place a resumed lead")
    try:
        beside, anchor = spot(ledger, owner, ignore) or (None, None)
    except (LookupError, TypeError) as exc:
        raise Error(f"cannot read the playground {leads_label(ledger)} in Rex: {exc!r}") from exc
    flags = ["--with", beside] if beside else ["--new-session", leads_label(ledger)]
    return [*command[:2], *flags, *command[2:]], anchor


def resumes_placed(program):
    """Whether program's resume takes --with and --new-session; rex-agents' did not before its resume placement."""
    try:
        done = subprocess.run([program, "resume", "--help"], capture_output=True, text=True, timeout=10,
                              stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Error(f"{program} resume --help failed: {exc}") from exc
    return "--with" in done.stdout and "--new-session" in done.stdout


def panes(anchor):
    """The blocks of anchor's tab, or [] when Rex has none."""
    found = view(anchor)
    window = window_of(found, anchor) if found else None
    root = layout(window) if window else None
    return [leaf["block_id"] for leaf in tips(root)] if root else []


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


def labelled(window, label):
    """The blocks of a tab (window) labelled label."""
    return [b["block_id"] for layer in window.get("layers", []) for b in layer.get("blocks", [])
            if b.get("label") == label]


def beside(block, label, command, *placement):
    """(the block labelled label in block's tab that runs command, opened | reused | replaced): a pane there with that
    label that runs a program is reused; one that shows only a shell (a husk) is closed first; else command opens in a
    new block split from block by placement (rex split's flags), unfocused. Raises Error when Rex cannot do it."""
    found = view(block)
    window = window_of(found, block) if found else None
    if window is None:
        raise Error(f"Rex has no pane {block}")
    session, how = found["session_id"], "opened"
    for b in labelled(window, label):
        if runs(session, b):
            return b, "reused"
        rex("block", "close", "-s", session, b, parse=False)
        how = "replaced"
    got = rex("split", "-s", session, "-b", block, *placement, "--label", label, "--focus=false", "--json", "--",
              *command)
    return got["block_ids"][0], how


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
    """execute(argv) for command placed in owner's playground, under the ledger's lock; then, when a new pane opened
    in the tab it joined, evens that tab out. A failed evening costs a stderr line, never the result."""
    owner = owner or caller()
    with lock(ledger):
        argv, anchor = placed(ledger, command, owner, ignore)
        try:
            before = set(panes(anchor)) if anchor else set()
        except (Error, LookupError, TypeError):
            anchor = None  # cannot tell a new pane, so leave the tab as rex-agents makes it
        try:
            return execute(argv)
        finally:
            try:
                if anchor and set(panes(anchor)) - before:
                    even(anchor)
            except (Error, LookupError, TypeError) as exc:
                print(f"leadpane: the tab stays uneven: {exc}", file=sys.stderr)


def caller():
    """The calling conversation as rex-agents names it."""
    return identities.current()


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
