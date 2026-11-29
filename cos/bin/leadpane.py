"""Where a lead's Rex pane opens: beside its parent's pane, in the parent's tab.

The parent is the session that ran `cos start`; its pane is the block the task records (parent_pane), while that
pane runs a program other than a bare shell. A lead joins the parent's tab while that tab fits it, and the leads
there are rebalanced after each open; else a launch opens in its own tab of the parent's session (--tab). With no
running parent pane, each lead opens in its own tab of the Rex session <ledger>-leads (--new-session). A resume
replays its launch's placement and takes neither flag, so one that does not fit the parent's tab opens beside a
shell in a new tab of <ledger>-leads, which is closed once the resume returns: the lead keeps the tab.

usage: LEDGER_DIR=<ledger> leadpane.py [--beside <block>] rex-agents <launch|resume> ...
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
    from .identities import owner_hash, worker_record
except ImportError:
    from identities import owner_hash, worker_record

LEADS_SUFFIX = "-leads"
LEAD_PANES = 6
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


def leaves(node):
    split = node.get("split")
    return leaves(split["before"]) + leaves(split["after"]) if split else [node["block_id"]]


def area(window, anchor):
    """The layout node right of anchor, when the tab is anchor on the left of one horizontal split and nothing
    floats; {} when anchor is alone; None for any other shape, where rex-agents would split anchor again."""
    layers = window.get("layers", [])
    if len(layers) != 1:
        return None
    root = layers[0].get("layout") or {}
    if root.get("block_id") == anchor:
        return {}
    split = root.get("split") or {}
    if split.get("direction") == "horizontal" and split.get("before", {}).get("block_id") == anchor:
        return split.get("after")
    return None


def fits(window, anchor, owner, ignore=None):
    """Whether the tab takes another of owner's panes beside anchor without shrinking it below its share.

    rex-agents grids only its caller's own workers in the area right of its driver, and splits the driver
    again for any other shape, so the tab fits while it is anchor on the left and owner's workers on the
    right, fewer than LEAD_PANES of them leads (a worker launched --with a lead does not count). ignore is a
    pane about to close, such as a husk cos revive replaces."""
    right = area(window, anchor)
    if right is None:
        return False
    mine = f"{WORKER}{owner_hash(owner)}:"
    labels = {b.get("block_id"): str(b.get("label") or "") for layer in window["layers"] for b in layer["blocks"]}
    others = [labels.get(b, "") for b in (leaves(right) if right else []) if b != ignore]
    if not all(label.startswith(mine) for label in others):
        return False
    leads = [label for label in others if not worker_record(owner, label[len(mine):]).get("beside")]
    return len(leads) < LEAD_PANES


def runs(session, block):
    """Whether Rex runs a program other than a bare shell with no agent status records in block of session."""
    got = [rex("block", "call", "-s", session, "-b", block, method) for method in ("process", "program_status")]
    if not all(isinstance(g, dict) for g in got):
        raise Error(f"rex block call {block}: not an object")
    name = str((got[0].get("foreground") or {}).get("name") or "").lstrip("-")
    return not (name in SHELLS and not got[1].get("records"))


def leads_label(ledger):
    """<ledger>-leads, within Rex's 64 characters: a long ledger name is cut and keeps a digest of itself."""
    name = Path(ledger).name
    if len(name) + len(LEADS_SUFFIX) > 64:
        name = name[:48] + "-" + hashlib.sha256(name.encode()).hexdigest()[:8]
    return name + LEADS_SUFFIX


def scratch(ledger, owner):
    """(session, block): a shell in a new tab of a <ledger>-leads session holding only owner's workers (made
    when none does), for one resume to open beside. rex-agents keeps one --new-session session per
    conversation, so several share the label; they are listed, not named."""
    label, mine = leads_label(ledger), f"{WORKER}{owner_hash(owner)}:"
    try:
        for s in rex("ls", "--json")["sessions"]:
            found = view(s["session_id"]) if s.get("label") == label else None
            if found and all(str(b.get("label") or "").startswith(mine) for w in found.get("windows", [])
                             for layer in w.get("layers", []) for b in layer.get("blocks", [])):
                return s["session_id"], rex("window", "new", "-s", s["session_id"], "--focus=false",
                                            "--json")["block_ids"][0]
        made = rex("new", label, "--json")
        return made["session_id"], made["initial_windows"][0]["block_ids"][0]
    except (LookupError, TypeError) as exc:
        raise Error(f"cannot read the tab Rex made in {label}: {exc}") from exc


def placed(ledger, command, owner=None, ignore=None, beside=None):
    """(argv, scratch block or None, parent's pane to reflow or None): command, a rex-agents launch or resume
    argv, placed for owner beside the parent's pane, block id beside or None.

    The parent's tab fits only owner's own leads. A resume whose record places it by itself (an older
    --new-session lead, --with, --group) or that has no record is left as it is."""
    owner, rec = owner or caller(), {}
    launch = command[1:2] == ["launch"]
    if not launch:
        rec = worker_record(owner, command[command.index("--name") + 1])
        if not rec or rec.get("new_session") or rec.get("group") or rec.get("beside"):
            return command, None, None
    block = beside if isinstance(beside, str) and beside.startswith("block:") else None
    found = view(block) if block else None
    window = window_of(found, block) if found else None
    if window and not runs(found["session_id"], block):
        window = None
    at = [command[0], "--session", found["session_id"], "--block", block, *command[1:]] if window else None
    if window and fits(window, block, owner, ignore):
        return at, None, block
    if launch:
        if window:
            return at + ["--tab"], None, None
        return [command[0], "launch", "--new-session", leads_label(ledger), *command[2:]], None, None
    if window and rec.get("tab"):
        return at, None, None
    session, temp = scratch(ledger, owner)
    return [command[0], "--session", session, "--block", temp, *command[1:]], temp, None


def reflow(anchor, owner):
    """Rebalance the leads right of anchor into columns of up to three, as rex-agents opens them, so an open
    after a close leaves no uneven cell. anchor's own border stays where it is. Owner's workers only."""
    found = view(anchor)
    window = window_of(found, anchor) if found else None
    right = area(window, anchor) if window else None
    if not right:
        return
    mine = f"{WORKER}{owner_hash(owner)}:"
    labels = {b["block_id"]: str(b.get("label") or "") for layer in window["layers"] for b in layer["blocks"]}
    panes = sorted(leaves(right))  # Rex block IDs are UUIDv7: launch order
    if not all(labels.get(b, "").startswith(mine) for b in panes):
        return

    def chain(parts, direction):
        return parts[0] if len(parts) == 1 else dict(direction=direction, ratio=1 / len(parts), before=parts[0],
                                                    after=chain(parts[1:], direction))

    n = len(panes)
    ncols = -(-n // 3)
    cols, start = [], 0
    for c in range(ncols):
        size = n // ncols + (c < n % ncols)
        cols.append(chain(panes[start:start + size], "vertical"))
        start += size
    target = chain(cols, "horizontal")

    def same(node, want):
        if isinstance(want, str):
            return node.get("block_id") == want
        split = node.get("split") or {}
        return (split.get("direction") == want["direction"] and abs(split.get("ratio", 0) - want["ratio"]) < 1e-6
                and same(split["before"], want["before"]) and same(split["after"], want["after"]))

    if same(right, target):
        return

    def tips(node):
        return [node] if isinstance(node, str) else tips(node["before"]) + tips(node["after"])

    def arrange(node, seed):
        if isinstance(node, str):
            return
        first = seed in tips(node["before"])
        held, other = (node["before"], node["after"]) if first else (node["after"], node["before"])
        moved = tips(other)[0]
        rex("api", "call", "session.move_block", "-", parse=False, stdin=json.dumps(dict(
            session_id=found["session_id"], block_id=moved, anchor_block_id=seed, direction=node["direction"],
            side="after" if first else "before", ratio=node["ratio"])))
        arrange(held, seed)
        arrange(other, moved)

    arrange(target, panes[0])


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


def run(ledger, command, execute, owner=None, ignore=None, beside=None):
    """execute(argv) for command placed for owner beside its parent's pane, under the ledger's lock; then
    rebalances the parent's tab it joined, or closes the scratch tab's shell, so the resumed lead has the tab. A
    failed reflow or close costs a stderr line, never the result."""
    owner = owner or caller()
    with lock(ledger):
        argv, temp, anchor = placed(ledger, command, owner, ignore, beside)
        try:
            return execute(argv)
        finally:
            try:
                if temp:
                    rex("block", "close", "-s", temp, temp, parse=False)
                elif anchor:
                    reflow(anchor, owner)
            except (Error, LookupError, TypeError) as exc:
                print(f"leadpane: {'the shell ' + temp + ' stays open' if temp else 'no reflow'}: {exc}",
                      file=sys.stderr)


def caller():
    """The calling conversation as rex-agents names it: Codex's thread first, then Claude Code's session."""
    for key, kind in (("CODEX_THREAD_ID", "codex"), ("CLAUDE_CODE_SESSION_ID", "claude-code")):
        if os.environ.get(key):
            return f"{kind}:{os.environ[key]}"
    return ""


if __name__ == "__main__":
    args = sys.argv[1:]
    beside = args[1] if args[:1] == ["--beside"] and len(args) > 1 else None
    args = args[2:] if beside is not None else args
    if len(args) < 2 or not os.environ.get("LEDGER_DIR"):
        print("usage: LEDGER_DIR=<ledger> leadpane.py [--beside <block>] rex-agents <launch|resume> ...", file=sys.stderr)
        sys.exit(2)
    try:
        sys.exit(run(os.environ["LEDGER_DIR"], args, lambda argv: subprocess.run(argv).returncode, beside=beside))
    except (Error, OSError) as exc:
        print(f"leadpane: {exc}", file=sys.stderr)
        sys.exit(1)
