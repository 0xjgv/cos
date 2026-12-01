#!/usr/bin/env python3
"""cos side <ledger>: the side pane `cos chief` opens beside the chief, a third of its tab, labelled
cos-side:<ledger>. It shows what needs the human on this ledger (cos queue's items, the top one in full, one line
counting other ledgers' items) and the ledger's open requests, and decides the top item with --next's keys, through
the same code. It reads the ledgers beside its own: each one's events.jsonl once a second, and their boards and
inboxes again when one changes; Rex (rex-agents status and each lead's pane) and Restate (one admin SQL query) at
most once a minute. No gh call, no model turn. Only the human decides: it refuses
inside an agent.

Runs under the system python3 (3.9); stdlib only.
"""
import os
import select
import sys
import textwrap
import time
from collections import Counter
from pathlib import Path

import board
import effects
import leadpane
import review_queue
from identities import REASON_ENV, SESSION_ENV

PREFIX = "cos-side:"
RATIO = "33"
COMPACT = 60  # columns below which the pane shows counts and the top item only
TICK_S = 1  # each ledger's events.jsonl is stat'ed this often: 0.03% CPU over 6 ledgers, measured
READ_S = 60  # Rex and Restate are read again this often
GRACE_S = 1.5  # a key this soon after a new item comes to the top is not applied to it
# What `cos chief` strips from the pane's environment, Rex's login environment included: an agent's identity there
# would make cos decide refuse, or decide as someone else.
AGENT_ENV = (*SESSION_ENV, *REASON_ENV)
CLEAR = "\x1b[H\x1b[2J"


def label(ledger):
    return PREFIX + Path(ledger).name


def open_pane(ledger, block):
    """(the side pane's block, opened | reused | replaced) beside block, the chief's pane, in its tab: a pane there
    labelled for the ledger that runs is reused; one that shows only a shell (a husk) is closed first. Raises
    leadpane.Error when Rex cannot do it."""
    found = leadpane.view(block)
    window = leadpane.window_of(found, block) if found else None
    if window is None:
        raise leadpane.Error(f"Rex has no pane {block}")
    session, how = found["session_id"], "opened"
    for b in [b["block_id"] for layer in window.get("layers", []) for b in layer.get("blocks", [])
              if b.get("label") == label(ledger)]:
        if leadpane.runs(session, b):
            return b, "reused"
        leadpane.rex("block", "close", "-s", session, b, parse=False)
        how = "replaced"
    got = leadpane.rex("split", "-s", session, "-b", block, "--split=right", "--ratio", RATIO, "--label", label(ledger),
                       "--focus=false", "--json", "--", "env", *(a for k in AGENT_ENV for a in ("-u", k)),
                       "cos", "side", ledger)
    return got["block_ids"][0], how


# shortcut: cos-request-tracking's board.requests_lines(board, width) is not on main yet; call it directly once it
# lands.
RENDERER = getattr(board, "requests_lines", None)


def requests(found, width):
    """The open requests' lines from the ledger's board (effects.read_board), through cos board's renderer."""
    if RENDERER is None:
        return ["(request tracking is not installed yet)"]
    if found is None:
        return ["ledger read failed: requests not shown"]
    return RENDERER(found, width) or ["no open requests"]


def stamps():
    """Each ledger's events.jsonl as (mtime, size): a change is a new event."""
    found = {}
    for d in effects.ledgers()[1]:
        try:
            s = os.stat(Path(d) / "events.jsonl")
        except OSError:
            continue
        found[d] = (s.st_mtime_ns, s.st_size)
    return found


def clip(line, width):
    return line if len(line) <= width else line[:max(0, width - 1)] + "…"


def wrap(text, width):
    return [w for line in text.splitlines() for w in (textwrap.wrap(line, width) or [""])]


def brief(i):
    return f"{i['kind']} {i['task'] or '-'} {i['age']} {i['ask']}"


def render(mine, others, asked, problems, note, size):
    """The pane's lines for a terminal of size (columns, rows): mine, this ledger's items in queue order, others,
    {ledger: items} elsewhere, asked, the open requests' lines."""
    width, rows = max(size[0], 20), max(size[1], 4)
    top = mine[0] if mine else None
    elsewhere = sum(others.values())
    if width < COMPACT:
        lines = [f"needs you {len(mine)} · other {elsewhere}", f"> {brief(top)}" if top else "nothing needs you",
                 "1-9 ⏎ a r n / s q" if top else ""] + asked[:1]
    else:
        lines = [f"NEEDS YOU ({len(mine)})"]
        lines += wrap(review_queue.shown(top, 1, len(mine)), width) if top else ["queue empty: nothing needs you"]
        lines += [f"{n}. {brief(i)}" for n, i in enumerate(mine[1:], 2)]
        lines.append(f"other ledgers: {elsewhere}" + (" (" + ", ".join(f"{k} {v}" for k, v in sorted(others.items()))
                                                      + ")" if elsewhere else ""))
        lines += ["", "OPEN REQUESTS"] + asked
    tail = list(problems) + wrap(note, width)
    # The problems and the last key's result win the rows; past them, their last lines.
    return [clip(line, width) for line in lines[:max(0, rows - 1 - len(tail))] + tail][-(rows - 1):]


def refresh(ledger, passed, read, reads):
    """(this ledger's items not passed, Counter of other ledgers' items, its board for the requests, problems, the Rex
    and Restate read used). A pass holds an item's instance (review_queue.instance), so a lead's next prompt or a
    PR's next head shows, and is forgotten once the queue no longer lists it. reads caches each lead pane's records
    until the next minute read."""
    items, problems, live, objects = review_queue.queue(reads=reads, read=read)
    passed.intersection_update(review_queue.instance(i) for i in items)
    found = effects.read_board(dict(os.environ, LEDGER_DIR=ledger)) if RENDERER else None
    name = Path(ledger).name
    others = Counter(i["ledger"] for i in items if i["ledger"] != name)
    mine = [i for i in items if i["ledger"] == name and review_queue.instance(i) not in passed]
    return mine, others, found, problems, (live, objects)


def run(ledger):
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    state, read, read_at, seen, drawn, reads = {"passed": set(), "typed": ""}, None, float("-inf"), None, None, {}
    top_id, since, note, owed = None, 0.0, "", True
    try:
        tty.setcbreak(fd)
        while True:
            now, stamp = time.monotonic(), stamps()
            stale = now - read_at >= READ_S
            if stale or stamp != seen:
                if seen is not None and stamp != seen:
                    note = ""  # another event since the last key: what that key did is old news
                if stale:
                    read, read_at, reads = None, now, {}
                mine, others, found, problems, read = refresh(ledger, state["passed"], read, reads)
                seen = stamp
            top = mine[0] if mine else None
            if (top and review_queue.instance(top)) != top_id:  # a new item, or the same one at a new head
                top_id, state["typed"] = top and review_queue.instance(top), ""
                since = time.monotonic()  # after the refresh, which can take a second: the grace starts at the draw
            size = tuple(os.get_terminal_size(fd))
            lines = render(mine, others, requests(found, size[0]), problems, note, size)
            if (size, lines) != drawn:
                sys.stdout.write(CLEAR + "\n".join(lines) + "\n")
                sys.stdout.flush()
                drawn = (size, lines)
            if owed:
                # Answers an earlier run left undelivered, retried once the pane shows: it can wait on Reason.
                owed, note, seen = False, "\n".join(review_queue.redeliver()), None
                continue
            if not select.select([fd], [], [], TICK_S)[0]:
                continue
            k = os.read(fd, 1).decode(errors="replace")
            if top is None:
                if k in ("", "q"):
                    return 0
                continue
            if time.monotonic() - since < GRACE_S and k != "q":
                # The item on top changed as the key came: it was meant for the one before.
                note = f"{top['id']} just came to the top: read it, then press again"
                continue
            print()
            termios.tcsetattr(fd, termios.TCSANOW, old)  # a reason is typed in line mode, with echo and erase
            try:
                what, note = review_queue.press(top, k, state)
            finally:
                tty.setcbreak(fd)
            if what == "quit":
                return 0
            drawn = None  # the key's prompts and echo give way to the pane again
            if what == "next":
                seen = None  # the next item shows now, not at the next event
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def main(argv):
    if len(argv) != 1 or argv[0].startswith("-"):
        print("usage: cos side <ledger>", file=sys.stderr)
        return 2
    why = review_queue.agent()
    if why:
        print(f"cos side: only the human decides, and {why}; nothing shown. `cos chief` opens it without them.",
              file=sys.stderr)
        return 3
    if not sys.stdin.isatty():
        print("cos side: it reads keys from a terminal", file=sys.stderr)
        return 2
    ledger = str(Path(argv[0]).resolve())
    # The ledgers beside this one are the others, as for the chief that runs on it (claim.state_root).
    os.environ["LEDGER_DIR"] = ledger
    try:
        return run(ledger)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
