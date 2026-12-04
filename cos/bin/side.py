#!/usr/bin/env python3
"""cos side <ledger>: the side pane `cos chief` opens beside the chief, a third of its tab, labelled cos-side:<ledger>.
It shows, top to bottom: the ledger's open requests (the to-do, always open, a third of the rows at most), the
ledger's open PRs in the order to merge them (read-only, each number a link on a terminal), the decisions waiting on
the human in every ledger, oldest first, each with its age and ledger, ! on one past COS_ASK_AFTER_MIN (read-only), a
row naming the selected item's recommended action and its key, a line counting other ledgers' items, cos queue's
items one row each (the selected one marked, j/k or the arrows move it), the selected one in full, and the keys it
takes in words (? shows them all). It decides the selected item with --next's keys, through the same code. It reads
the ledgers beside its own: each one's events.jsonl once a second, and their boards and inboxes again when one
changes; Rex (rex-agents status and each lead's pane) and Restate (one admin SQL query) at most once a minute. No gh
call, no model turn. Only the human decides: it refuses inside an agent.
On the ledger of a Claude Code chief, which asks the human its decisions itself (AskUserQuestion; cos claim-hook
records the answers), it shows the to-do, the merge order, the waiting decisions and one line on where they are
answered, and takes q alone.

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
import claim
import effects
import leadpane
import prstate
import review_queue
from identities import REASON_ENV, SESSION_ENV

PREFIX = "cos-side:"
RATIO = "33"
COMPACT = 60  # columns below which the pane shows the to-do's counts, the next row, counts and the selected item only
TICK_S = 1  # each ledger's events.jsonl is stat'ed this often: 0.03% CPU over 6 ledgers, measured
READ_S = 60  # Rex and Restate are read again this often
GRACE_S = 1.5  # a key this soon after a refresh brings a new item to the selection is not applied to it
ESC_S = 0.05  # an escape sequence's bytes after its ESC arrive within this
MERGE_ROWS = 5  # the merge order's PR rows at most, its "… N more" row among them
WAIT_ROWS = 6  # the waiting decisions' rows at most on a pane that decides, its header and "… N more" row among them
LATE = "\x1b[1;31m"  # an overdue decision's row on a terminal: bold red
# A PR flag's word in the merge order, the first one set winning.
FLAG_WORDS = (("conflict", "conflict"), ("ci-failed", "failing"), ("changes-requested", "changes requested"),
              ("review-threads", "threads open"), ("pr-comments", "comments open"))
# What `cos chief` strips from the pane's environment, Rex's login environment included: an agent's identity there
# would make cos decide refuse, or decide as someone else.
AGENT_ENV = (*SESSION_ENV, *REASON_ENV)
CLEAR = "\x1b[H\x1b[2J"
ICON = {"ask": "?", "ready": "⇡", "prompt": "!", "stalled": "…"}
MOVES = {"j": 1, "k": -1, "\x1b[B": 1, "\x1b[A": -1, "\x1bOB": 1, "\x1bOA": -1}
HIDDEN = "options hidden: enlarge the pane"  # in place of an ask's options too many for the pane; Enter, 1-9, a refused
# What ? shows in place of the selected item: every key, as review_queue.press reads it.
KEYS = (("Enter", "approve the recommended option (★)"), ("1-9", "approve that option"),
        ("a", "approve; on a ready PR, merge it (asks y first)"), ("r", "reject, or send a PR back, with a reason"),
        ("n", "note to its lead, with a reason"), ("/", "type the reason first, then the key"),
        ("s", "skip it until it changes"), ("j/k", "move the selection (or the arrow keys)"), ("q", "close the pane"))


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


def requests(found):
    """The open requests' lines from the ledger's board (effects.read_board), through cos board's renderer, uncut:
    render cuts each at a word."""
    if found is None:
        return ["ledger read failed: requests not shown"]
    return board.requests_lines(found, sys.maxsize) or ["no open requests"]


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


def cut(line, width):
    """line in width columns: up to its last whole word that fits, then …; only a word wider than the pane is cut
    inside."""
    if len(line) <= width:
        return line
    head = line[:max(0, line.rfind(" ", 0, width))].rstrip()
    return (head or line[:max(0, width - 1)]) + "…"


def wrap(text, width, first="", rest=""):
    """text's lines wrapped at words, each starting after first and its wrapped rows after rest."""
    return [w for line in text.splitlines()
            for w in (textwrap.wrap(line, width, initial_indent=first, subsequent_indent=rest,
                                    break_on_hyphens=False) or [""])]


def spread(left, right, width):
    """left, then right at the pane's right edge, or two spaces after left when they do not fit."""
    return left + right.rjust(max(width - len(left), len(right) + 2))


def title(ask):
    """The ask's first clause: up to its first "? " (the ? kept), ". ", " (" or "; "."""
    end = len(ask)
    for sep in ("? ", ". ", " (", "; "):
        n = ask.find(sep)
        if n > 0:
            end = min(end, n + (sep == "? "))
    return ask[:end]


def next_line(i):
    """The next row: the selected item's recommended action and the key that does it."""
    if i is None:
        return "Nothing needs you"
    pr, options = review_queue.ref(i), i.get("options") or []
    if i["kind"] == "ask":
        return (f'Next: Enter → approve "{options[0]}" (#{i["n"]})' if options
                else f"Next: a → approve #{i['n']}, or r → reject with a reason")
    if i["kind"] == "ready":
        return (f"Next: nothing to press: {pr} is held until its lead pushes again" if i.get("held")
                else f"Next: nothing to press: cos merges {pr} when verified; r sends it back" if i.get("merging")
                else f"Next: a then y → merge {pr}")
    if i["kind"] == "prompt":
        return f"Next: {review_queue.focus(i)}"
    return f"Next: n → note to its lead, or s → later ({pr} has no GitHub activity)"


def status_word(s, fields, after, wait_for, wait_status, rejected=False):
    """A PR's status in the merge order, from its last read s and its task's board fields: held or sent back (the
    human rejected this head) first, then what its lead fixes, then what it waits on, then ready as cos queue counts
    it."""
    if not s:
        return "not read"
    if review_queue.held(fields, s["sha"]):
        return "held"
    if rejected:
        return "sent back"
    word = next((w for f, w in FLAG_WORDS if f in (s.get("flags") or [])), None)
    if word:
        return word
    if s["checks"]["rollup"] in ("PENDING", "EXPECTED"):
        return "checks running"
    if wait_status == "waiting":
        return f"waiting on {wait_for}"
    if after:
        return f"after {after}"
    return "ready" if s.get("ready") else "in review"


def merge_order(found, objects, verdicts=lambda task, sha, pr: set()):
    """The ledger's open PRs in the order to merge them, each {task, number, title, url, status}: those ready to merge
    now first (a held one is not), then the rest, each after the open tasks it waits on (after=, a blocked task's
    wait_for), through tasks with no PR too, ties by PR number. From the board (found), the Restate read (objects)
    the pane has already and verdicts(task, sha, pr), the human's verdicts on that PR at a head: no gh call. A task
    with bad data is left out, as cos queue leaves it out."""
    if not found:
        return []
    prs, waits, rows = board.reads(objects or {}, found["tasks"]), {}, []
    for t, after, wait_for, wait_status in effects.open_rows(found, prs):
        waits[t.get("id")] = {after, wait_for if wait_status == "waiting" else None} - {None}
        try:
            f = t.get("fields") or {}
            url = prstate.pr_key(f.get("pr"))  # the PR's URL alone: the link's target reaches the terminal
            if not url:
                continue
            s = review_queue.matched(prs.get(t["id"]), f["pr"])
            if s.get("state") in ("MERGED", "CLOSED"):
                continue
            rows.append({"task": t["id"], "number": int(url.rsplit("/", 1)[1]), "url": url,
                         "title": prstate.one_line(s.get("title") or t.get("title")),
                         "status": status_word(s, f, after, wait_for, wait_status,
                                               bool(s) and "reject" in verdicts(t["id"], s["sha"], f["pr"]))})
        except (KeyError, TypeError, AttributeError):
            continue

    def deps(task, seen):
        """Every open task task waits on, directly or through others."""
        for d in waits.get(task, ()):
            if d not in seen:
                seen.add(d)
                deps(d, seen)
        return seen
    for r in rows:
        r["deps"] = deps(r["task"], set())
    rows.sort(key=lambda r: (r["status"] != "ready", r["number"]))
    listed, ordered = {r["task"] for r in rows}, []
    while rows:
        done = {r["task"] for r in ordered}
        # The first whose listed dependencies are all placed; in a cycle, the first.
        r = next((r for r in rows if not (r["deps"] & listed) - done), rows[0])
        rows.remove(r)
        ordered.append(r)
    return ordered


def capped(items, cap):
    """(the items a section shows under its header in cap rows at most, a row counting the rest when it cuts them),
    else None when not one fits."""
    if not items or cap < min(3, len(items) + 1):
        return None
    shown = items if len(items) <= cap - 1 else items[:max(0, cap - 2)]
    return shown, [f"  … {len(items) - len(shown)} more"] if len(shown) < len(items) else []


def merge_rows(prs, width, cap):
    """(the merge order's lines in cap rows at most, each PR row's (row, its PR number's text, url)): a header, a row
    per PR, and past cap a row counting the rest; below COMPACT columns, a PR's number and status only. Nothing when
    not one PR row fits."""
    got = capped(prs, cap)
    if not got:
        return [], []
    (shown, more), rows = got, []
    for n, r in enumerate(shown, 1):
        ref = f"#{r['number']}"
        if width < COMPACT:
            row = cut(f"{n} {ref} {r['status']}", width)
        else:
            head, tail = f"{n:>2} {ref} ", "  " + r["status"]
            row = head + cut(r["title"], max(1, width - len(head) - len(tail))).ljust(width - len(head) - len(tail))
            row = cut(row + tail, width)
        rows.append((row, ref, r["url"]))
    return [f"MERGE ORDER ({len(prs)})"] + [row for row, _, _ in rows] + more, rows


def decision(i):
    """Whether queue item i is a decision waiting on the human: an ask, or a ready PR neither held nor merging when
    verified."""
    return i["kind"] == "ask" or i["kind"] == "ready" and not (i.get("held") or i.get("merging"))


def decisions(items):
    """The decisions among queue items, every ledger's, oldest first; one of unknown age last."""
    return sorted(filter(decision, items), key=lambda i: (i["age_s"] is None, -(i["age_s"] or 0)))


def waiting_rows(items, width, cap):
    """(the waiting decisions' lines in cap rows at most, the overdue rows): a header counting them and the overdue,
    then a row each in items' order, ! on one overdue (claim.overdue), with its age, ledger, kind's icon and short
    title, and past cap a row counting the rest. Nothing when not one row fits."""
    got = capped(items, cap)
    if not got:
        return [], set()
    shown, more = got
    age_w = max(len(i["age"]) for i in shown)
    # The ledger gives way to keep 10 columns for the title: the row is "! ", age, 2 spaces, ledger, 2 spaces, "? ".
    ledger_w = max(1, min(max(len(i["ledger"]) for i in shown), width - age_w - 8 - 10))
    rows = [cut(f"{'!' if claim.overdue(i) else ' '} {i['age']:>{age_w}}  {cut(i['ledger'], ledger_w):<{ledger_w}}  "
                f"{ICON[i['kind']]} {title(i['ask'])}", width) for i in shown]
    n, head = sum(map(claim.overdue, items)), f"WAITING ON YOU ({len(items)})"
    after = claim.env_minutes("COS_ASK_AFTER_MIN", claim.ASK_AFTER_MIN)
    return ([spread(head, f"! past {after:g}m: {n}", width) if n else head] + rows + more,
            {r for r in rows if r.startswith("!")})


def styled(lines, rows, late):
    """lines for a terminal: each merge order row's PR number an OSC 8 hyperlink to its PR, and each overdue row
    (late) bold red."""
    links = {row: (ref, url) for row, ref, url in rows}
    return [f"{LATE}{line}\x1b[0m" if line in late
            else line.replace(links[line][0], f"\x1b]8;;{links[line][1]}\x1b\\{links[line][0]}\x1b]8;;\x1b\\", 1)
            if line in links else line for line in lines]


def listing(mine, sel, width, cap):
    """One row per item, the selected one marked, in cap rows at most: past that, a window around the selection and
    a row counting the rest, unless cap leaves room for the selected row alone."""
    shown = len(mine) if len(mine) <= cap else max(1, cap - 1)
    start = max(0, min(sel - shown // 2, len(mine) - shown))
    window, rows = mine[start:start + shown], []
    where = lambda i: "⏸ held" if i.get("held") else i["task"] or "-"
    age_w = max((len(i["age"]) for i in window), default=0)
    # The task gives way to keep 10 columns for the title: the row is "▶ ? ", title, 2 spaces, age, 2 spaces, task.
    where_w = min(max((len(where(i)) for i in window), default=0), width - 4 - 10 - 4 - age_w)
    for n, i in enumerate(window, start):
        head = f"{'▶' if n == sel else ' '} {ICON[i['kind']]} "
        tail = f"  {i['age']:>{age_w}}  {cut(where(i), where_w):<{where_w}}"
        room = max(10, width - len(head) - len(tail))
        rows.append(head + cut(title(i["ask"]), room).ljust(room) + tail)
    return rows + ([f"  +{len(mine) - shown} more"] if len(mine) > shown and shown < cap else [])


def hints(i, many, hidden=False):
    """The keys the selected item i takes, in words: only those that do something to its kind, and with its options
    hidden, not Enter and 1-9."""
    options = len((i.get("options") or [])[:9]) if i else 0
    if i is None:
        keys = ["q quit"]
    elif i["kind"] == "ask":
        keys = [] if hidden else ["Enter ★", f"1-{options} pick" if options > 1 else "1 pick"] if options \
            else ["a approve"]
        keys += ["r reject", "n note", "s skip"]
    elif i["kind"] == "ready":
        keys = ([] if i.get("held") or i.get("merging") else ["a merge"]) + ["r send back", "s skip"]
    elif i["kind"] == "prompt":
        keys = ["answer in its pane", "s skip"]
    else:
        keys = ["n note", "r reject", "s skip"]
    return keys + ["j/k move"] * many + ["? keys"]


def fit(parts, width):
    """parts joined by " · " in rows of width, broken between parts, never inside one; past two rows, the first and
    the last part (? keys), so the keys never take the selected item's rows."""
    rows = []
    for p in parts:
        if rows and len(rows[-1]) + 3 + len(p) <= width:
            rows[-1] += " · " + p
        else:
            rows.append(p)
    return rows if len(rows) <= 2 else [rows[0], parts[-1]]


def keys_table(width):
    """Every key and what it does, each meaning wrapped under its own text."""
    return ["KEYS  any key closes this"] + [w for k, what in KEYS for w in wrap(what, width, f"{k:<6}", " " * 6)]


def choices(i, width):
    """An ask's options, the recommended one starred, each wrapped under its own text."""
    lines = []
    for n, o in enumerate((i.get("options") or [])[:9], 1):
        first = " 1 ★ " if n == 1 else f" {n} "
        lines += wrap(o + " (recommended)" * (n == 1), width, first, " " * len(first))
    return lines


def detail(i, width):
    """The selected item in full but its options: its short title, where it comes from, its whole text, and for a
    prompt where to answer it."""
    st = i.get("status")
    meta = [i["id"], f"task {i['task'] or '-'}", f"PR {i['pr'] or '-'}"]
    meta += ([f"{st['status']}: {st['detail']}"] if st else []) + ([review_queue.stat(i["diff"])] if i["diff"] else [])
    head, text = title(i["ask"]), i.get("text") or i["ask"]
    # The text goes on from its title, so it does not show the title twice; a title cut to the width keeps the
    # whole text below it.
    rest = text[len(head):].lstrip() if text.startswith(head) and len(head) <= width else text
    lines = [cut(head, width)] + wrap(" · ".join(meta), width) + (wrap(rest, width) if rest else [])
    return lines + (wrap(review_queue.focus(i), width) if i["kind"] == "prompt" else [])


def summary(asked):
    """The open requests in one line: each owner (cos board's renderer's unindented "<owner>:" lines) and how many
    requests it holds (the indented lines under it); in any other shape (a placeholder, none open, a read failure),
    their first line."""
    counts, owner = {}, None
    for line in asked:
        if line.startswith("  ") and owner:
            counts[owner] += 1
        elif line.endswith(":") and not line.startswith(" "):
            owner = line[:-1]
            counts[owner] = 0
        else:
            return asked[0]
    return " · ".join(f"{k} {v}" for k, v in counts.items())


def to_do(asked, rows):
    """The open requests in rows at most: a line counting each owner's, then cos board's lines, cut with a row
    counting the requests left out; in two rows or fewer, the count line alone."""
    # A placeholder (none open, a read failure) is one line, and the count line shows it.
    block = [f"TO-DO  {summary(asked)}"] + (asked if len(asked) > 1 else [])
    if len(block) <= rows:
        return block
    if rows <= 2:
        return block[:1] if rows > 0 else []
    keep = rows - 1
    if not block[keep - 1].startswith("  "):  # an owner line with none of its requests under it
        keep -= 1
    left = sum(line.startswith("  ") for line in block[keep:])
    return block[:keep] + [f"  … {left} more"]


def waits(mine, waiting):
    """The line under the waiting decisions on a Claude Code chief's pane: how many are this ledger's, answered in
    the chief, and the rest of its items (a lead's prompt, a stalled PR) in cos queue."""
    asked = sum(map(decision, mine))
    rest = len(mine) - asked
    line = (f"{asked} here: answered in the chief, or `cos queue --next`" if asked
            else "None here: answered in their chiefs, or `cos queue --next`" if waiting else "No decision waits")
    return line + (f" · {rest} more in `cos queue`" if rest else "")


def todo_layout(mine, asked, problems, note, size, prs=(), links=False, waiting=()):
    """A Claude Code chief's pane: the to-do, the merge order (prs) and the waiting decisions (half the rows at least
    when they need them) in every row the line under them, the problems, the last note (a redelivery's lines) and the
    q key leave; the merge order takes half the rows the decisions leave at most."""
    width, rows = max(size[0], 20), max(size[1], 4)
    tail = wrap(waits(mine, waiting), width) + list(problems) + wrap(note, width) + ["q quit"]
    room = rows - 1 - len(tail)
    hold = min(len(waiting) + 1, max(3, room // 2)) if waiting else 0
    merge, linkable = merge_rows(prs, width, min(MERGE_ROWS + 1, (room - hold - 2) // 2))
    top = to_do(asked, room - hold - 1 - len(merge) - bool(merge))
    # The decisions take every row the to-do and the merge order leave.
    wait, late = waiting_rows(waiting, width, room - len(top) - bool(top) - len(merge) - bool(merge))
    lines = [cut(line, width) for line in top + ["─" * width] * bool(top) + merge + ["─" * width] * bool(merge)
             + wait + tail][-(rows - 1):]
    return styled(lines, linkable, late) if links else lines


def render(mine, sel, others, asked, keys, problems, note, size, prs=(), waiting=()):
    """The pane's lines: layout's, without whether it hid the options."""
    return layout(mine, sel, others, asked, keys, problems, note, size, prs, waiting=waiting)[0]


def layout(mine, sel, others, asked, keys, problems, note, size, prs=(), links=False, waiting=()):
    """(the pane's lines, whether the selected ask's options are hidden) for a terminal of size (columns, rows):
    mine, this ledger's items in queue order, sel, the selected one's index, others, {ledger: items} elsewhere, asked,
    the open requests' lines, keys, whether every key shows in place of the selected item, prs, the merge order,
    links, whether its PR numbers are links and overdue rows red (a terminal's), and waiting, every ledger's waiting
    decisions. An ask's options and the next row are never cut while a key can choose one: the question's body, then
    the list, then the to-do give way; options too many for the pane even so show as HIDDEN, and run refuses Enter,
    1-9 and a. The merge order, then the waiting decisions, take only the rows these leave."""
    width, rows = max(size[0], 20), max(size[1], 4)
    i = mine[sel] if mine else None
    elsewhere = sum(others.values())
    compact = width < COMPACT
    opts = [] if keys or not i or i["kind"] != "ask" or not i.get("options") else (
        ["> " + cut(title(i["ask"]), width - 2)]
        + [w for n, o in enumerate(i["options"][:9], 1) for w in wrap(o, width, f"{n} {'★ ' * (n == 1)}",
                                                                      " " * (4 if n == 1 else 2))] if compact
        else ["─" * width] + choices(i, width))
    if keys:  # the key table: the to-do and the list give way to it as to an ask's options
        opts = ["─" * width] * (not compact) + keys_table(width)
    # The problems, the last key's result and the keys win the rows; past them, their last lines.
    tail = list(problems) + wrap(note, width) + fit(hints(i, len(mine) > 1), width)
    room = rows - 1 - len(tail)
    # What a key acts on shows whole: the next row (two at most under 60 columns), the count line and the selected
    # row (one row under 60 columns) and the options with their rule, or their question under 60 columns.
    head = wrap(next_line(i), width)
    head = [head[0], cut(" ".join(head[1:]), width)] if compact and len(head) > 2 else head[:compact + 1]
    hidden = not keys and bool(opts) and len(head) + (0 if compact else 2) + len(opts) > room
    if hidden:
        # Never an option it cannot show: in their place and the next row's, among the rows the keys win, a line
        # saying so.
        opts, head = [], []
        tail = list(problems) + wrap(note, width) + wrap(HIDDEN, width) + fit(hints(i, len(mine) > 1, True), width)
        room = rows - 1 - len(tail)
    if compact:
        # Past them, the to-do, then the counts.
        spare = room - len(head) - len(opts)
        merge, linkable = merge_rows(prs, width, min(MERGE_ROWS + 1, spare - 3))
        wait, late = waiting_rows(waiting, width, min(WAIT_ROWS, spare - 3 - len(merge)))
        lines = ([f"TO-DO  {summary(asked)}"] if spare > 0 else []) + merge + wait + head
        lines += [f"needs you {len(mine)} · other {elsewhere}"] if spare > 1 else []
        if keys or opts:
            lines += opts
        elif i and spare > 2:
            lines.append("> " + cut(title(i["ask"]), width - 2))
    else:
        # A third of the rows at most, and none of those, nor the rule under it.
        top = to_do(asked, min(rows // 3, room - len(head) - 2 - len(opts) - 1))
        lines = top + ["─" * width] * bool(top)
        # What the needs-you part keeps: the next row, its count line, its list's rows, and the options, or the
        # selected item's rule and first rows.
        keep = len(head) + 1 + min(len(mine), max(3, rows // 4)) + (len(opts) if keys or opts else 4 * bool(i))
        merge, linkable = merge_rows(prs, width, min(MERGE_ROWS + 1, room - len(lines) - keep - 1))
        lines += merge + ["─" * width] * bool(merge)
        wait, late = waiting_rows(waiting, width, min(WAIT_ROWS, room - len(lines) - keep - 1))
        lines += wait + ["─" * width] * bool(wait)
        counts = ", ".join(f"{k} {v}" for k, v in sorted(others.items()))
        lines += head + [spread(f"NEEDS YOU ({len(mine)})",
                                f"other ledgers: {elsewhere}" + (f" ({counts})" if elsewhere else ""), width)]
        # A quarter of the rows, 3 at least, but never so many that the selected row or the options fall below what
        # shows.
        cap = max(1, min(max(3, rows // 4), room - len(lines) - len(opts)))
        lines += listing(mine, sel, width, cap)
        if keys:
            lines += opts
        elif i:
            body = ["─" * width] + detail(i, width)
            # The question's body gives way to its options, which come with their own rule.
            lines += body[:max(1, room - len(lines) - len(opts) + 1)] + opts[1:] if opts else body
    lines = [cut(line, width) for line in lines[:max(0, room)] + tail][-(rows - 1):]
    return (styled(lines, linkable, late) if links else lines), hidden


def refresh(ledger, passed, read, reads):
    """(this ledger's items not passed, Counter of other ledgers' items, its board for the requests, problems, the Rex
    and Restate read used, its merge order, every ledger's waiting decisions oldest first, passed or not). A pass
    holds an item's instance (review_queue.instance), so a lead's next prompt or a PR's next head shows, and is
    forgotten once the queue no longer lists it. reads caches each lead pane's records until the next minute read."""
    items, problems, live, objects = review_queue.queue(reads=reads, read=read)
    passed.intersection_update(review_queue.instance(i) for i in items)
    env = dict(os.environ, LEDGER_DIR=ledger)
    found = effects.read_board(env)
    name = Path(ledger).name
    others = Counter(i["ledger"] for i in items if i["ledger"] != name)
    mine = [i for i in items if i["ledger"] == name and review_queue.instance(i) not in passed]
    # The human's verdicts from each open PR's task history, read with the board: on a ledger event or the minute read.
    prs = merge_order(found, objects, lambda task, sha, pr: review_queue.verdicts(task, sha, pr, env))
    return mine, others, found, problems, (live, objects), prs, decisions(items)


def key(fd):
    """One key from the terminal: a byte, or an escape sequence whole, read while each byte comes within ESC_S, to
    its end: a CSI's (ESC [) final byte, an SS3's (ESC O) one byte, else the byte after ESC. Two arrows in one read
    stay two keys."""
    k = os.read(fd, 1)
    while k[:1] == b"\x1b" and select.select([fd], [], [], ESC_S)[0]:
        k += os.read(fd, 1)
        if k[1:2] not in (b"[", b"O") or k[1:2] == b"O" and len(k) == 3 \
                or k[1:2] == b"[" and len(k) > 2 and 0x40 <= k[-1] <= 0x7e:
            break
    return k.decode(errors="replace")


def place(mine, chosen, sel):
    """The selected item's index after a refresh: chosen (an instance) where it is now, else the item with its id (a
    PR at its next head, a lead's next prompt), else, once it is gone (decided, skipped), the one at its place."""
    listed = [review_queue.instance(i) for i in mine]
    ids = [n for n, _, _ in listed]
    if chosen in listed:
        return listed.index(chosen)
    if chosen and chosen[0] in ids:
        return ids.index(chosen[0])
    return min(sel, max(0, len(mine) - 1))


def run(ledger):
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    state, read, read_at, seen, drawn, reads = {"passed": set(), "typed": ""}, None, float("-inf"), None, None, {}
    chosen, sel, keys, since, note, owed = None, 0, False, 0.0, "", True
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
                mine, others, found, problems, read, prs, waiting = refresh(ledger, state["passed"], read, reads)
                seen, sel = stamp, place(mine, chosen, sel)
            item = mine[sel] if mine else None
            if (item and review_queue.instance(item)) != chosen:  # a new item, or the same one at a new head
                chosen, state["typed"] = item and review_queue.instance(item), ""
                since = time.monotonic()  # after the refresh, which can take a second: the grace starts at the draw
            size, todo = tuple(os.get_terminal_size(fd)), claim.asks_in_chief(ledger)
            links = sys.stdout.isatty()  # the merge order's links only to a terminal
            lines, hidden = ([todo_layout(mine, requests(found), problems, note, size, prs, links, waiting), False]
                             if todo else layout(mine, sel, others, requests(found), keys, problems, note, size, prs,
                                                 links, waiting))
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
            k = key(fd)
            if k == "":
                return 0
            if keys or k == "?":
                keys = not keys  # ? shows every key; the next key, whatever it is, only closes them
                continue
            if k == "q":
                return 0
            if todo:  # its chief asks the decisions: nothing here decides
                continue
            if k in MOVES:
                sel = max(0, min(sel + MOVES[k], len(mine) - 1))
                if mine and review_queue.instance(mine[sel]) != chosen:  # a move is no surprise: no grace
                    chosen, state["typed"] = review_queue.instance(mine[sel]), ""
                continue
            if k.startswith("\x1b"):  # a key with no use here (Shift+Up, F5, Alt+x): never its bytes as keys
                note = f"key ESC{''.join(c if c.isprintable() else '?' for c in k[1:])} does nothing here"
                continue
            if item is None:
                continue
            if hidden and k in ("\n", "a", *"123456789"):
                note = f"{HIDDEN} to choose one; nothing recorded"
                continue
            if time.monotonic() - since < GRACE_S:
                # A refresh changed the selected item as the key came: it was meant for the one before.
                note = f"{item['id']} just came to the selection: read it, then press again"
                continue
            print()
            termios.tcsetattr(fd, termios.TCSANOW, old)  # a reason is typed in line mode, with echo and erase
            try:
                what, note = review_queue.press(item, k, state)
            finally:
                tty.setcbreak(fd)
            if note == review_queue.HELP:  # --next's key list, not this pane's
                note = f"key {k!r} does nothing here: ? shows the keys"
            if what == "quit":
                return 0
            drawn = None  # the key's prompts and echo give way to the pane again
            if what == "next":
                seen = None  # the next item shows now, not at the next event
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def main(argv):
    if len(argv) != 1 or argv[0].startswith("-"):
        print("usage: cos side <ledger>\n       cos side --open [<ledger>]", file=sys.stderr)
        return 2
    why = review_queue.agent()
    if why:
        print(f"cos side: only the human decides, and {why}; nothing shown. "
              "`cos side --open` opens it beside the chief without them.", file=sys.stderr)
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
