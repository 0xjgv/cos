#!/usr/bin/env python3
"""cos side <ledger>: the side pane `cos chief` opens beside the chief, a third of its tab, labelled
cos-side:<ledger>. It shows what needs the human on this ledger (cos queue's items, the top one in full, one line
counting other ledgers' items) and the ledger's open requests, and decides the top item with --next's keys, through
the same code. It reads each ledger's events.jsonl once a second and the queue again when one changes; Rex and
Restate (one admin SQL query) at most once a minute. No gh call, no model turn. Only the human decides: it refuses
inside an agent.

Runs under the system python3 (3.9); stdlib only.
"""
import os
import select
import sys
import textwrap
import time
from pathlib import Path

import board
import effects
import leadpane
import review_queue

PREFIX = "cos-side:"
RATIO = "33"
COMPACT = 60  # columns below which the pane shows counts and the top item only
TICK_S = 1  # each ledger's events.jsonl is stat'ed this often: 0.03% CPU over 6 ledgers, measured
READ_S = 60  # Rex and Restate are read again this often
# What `cos chief` strips from the pane's environment, Rex's login environment included: an agent's identity there
# would make cos decide refuse, or decide as someone else.
AGENT_ENV = ("LEDGER_AS", "LEDGER_DIR", "CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID",
             "ANTIGRAVITY_CONVERSATION_ID", "COS_ROLE", "COS_PROFILE", "REASON_NETWORK_AGENT", "REASON_NETWORK_SESSION")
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


def requests(ledger, width):
    # shortcut: cos-request-tracking's board.requests_lines(ledger, width) is not on main yet; call it directly once
    # it lands.
    lines = getattr(board, "requests_lines", None)
    return lines(ledger, width) if lines else ["(request tracking is not installed yet)"]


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


def render(mine, others, asked, problems, note, size):
    """The pane's lines for a terminal of size (columns, rows): mine, this ledger's items in queue order, others,
    {ledger: items} elsewhere, asked, the open requests' lines."""
    width, rows = max(size[0], 20), max(size[1], 4)
    top = mine[0] if mine else None
    elsewhere = sum(others.values())
    if width < COMPACT:
        lines = [f"needs you {len(mine)} · other {elsewhere}",
                 f"> {top['kind']} {top['task'] or '-'} {top['age']} {top['ask']}" if top else "nothing needs you",
                 "1-9 ⏎ a r n / s q" if top else ""] + asked[:1]
    else:
        lines = [f"NEEDS YOU ({len(mine)})"]
        lines += wrap(review_queue.shown(top, 1, len(mine)), width) if top else ["queue empty: nothing needs you"]
        lines += [f"{n}. {i['kind']} {i['task'] or '-'} {i['age']} {i['ask']}" for n, i in enumerate(mine[1:], 2)]
        lines.append(f"other ledgers: {elsewhere}" + (" (" + ", ".join(f"{k} {v}" for k, v in sorted(others.items()))
                                                      + ")" if elsewhere else ""))
        lines += ["", "OPEN REQUESTS"] + asked
    tail = list(problems) + wrap(note, width)[-3:]
    lines = [clip(line, width) for line in lines[:rows - 1 - len(tail)]] + [clip(line, width) for line in tail]
    return lines[:rows - 1]


def refresh(ledger, passed, read):
    """(this ledger's items not passed this run, {other ledger: items}, problems, the Rex and Restate read used)."""
    items, problems, live, objects = review_queue.queue(read=read)
    name, others = Path(ledger).name, {}
    for i in items:
        if i["ledger"] != name:
            others[i["ledger"]] = others.get(i["ledger"], 0) + 1
    mine = [i for i in items if i["ledger"] == name and i["id"] not in passed]
    return mine, others, problems, (live, objects)


def run(ledger):
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    state, read, read_at, seen, drawn = {"passed": set(), "typed": ""}, None, 0.0, None, None
    try:
        tty.setcbreak(fd)
        note = "\n".join(review_queue.redeliver())
        while True:
            now, stamp = time.monotonic(), stamps()
            size = tuple(os.get_terminal_size(fd))
            if read is None or now - read_at >= READ_S or stamp != seen:
                if read is None or now - read_at >= READ_S:
                    read, read_at = None, now
                mine, others, problems, read = refresh(ledger, state["passed"], read)
                seen, drawn = stamp, None
            top = mine[0] if mine else None
            if top is None or top["id"] != state.get("top"):
                state.update(top=top and top["id"], typed="")
            frame = (size, [i["id"] for i in mine], others, problems, note)
            if frame != drawn:
                lines = render(mine, others, requests(ledger, size[0]), problems, note, size)
                sys.stdout.write(CLEAR + "\n".join(lines) + "\n")
                sys.stdout.flush()
                drawn = frame
            if not select.select([fd], [], [], TICK_S)[0]:
                continue
            k = os.read(fd, 1).decode(errors="replace")
            if top is None:
                if k in ("", "q"):
                    return 0
                continue
            print()
            what, note = review_queue.press(top, k, state)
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
    why = review_queue.agent() or ("COS_ROLE is set (a cos agent)" if os.environ.get("COS_ROLE") else None)
    if why:
        print(f"cos side: only the human decides, and {why}; nothing shown. `cos chief` opens it without them.",
              file=sys.stderr)
        return 3
    if not sys.stdin.isatty():
        print("cos side: it reads keys from a terminal", file=sys.stderr)
        return 2
    try:
        return run(str(Path(argv[0]).resolve()))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
