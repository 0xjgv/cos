#!/usr/bin/env python3
"""The brief check's file, <worktree>/.cos/brief-check/<head>.md, read one way for cos queue and cos evidence.

  briefcheck.py <brief> <worktree> <head>

<brief> and <worktree> are the task's fields as JSON values (null when unset), so the CLI decides on what cos queue
sees.
A task with a brief (its brief field set) is held to that file at its PR head; one with none is not (at_head()).
The file is a `# sha: <head>` line, then `## Rules`, `## Writers` and `## Deleting paths`, in that order. Rules holds
`(none)` alone, or lines `- R<n>: <rule> | asked by: "<line>"`, `- R<n>: <rule> | UNASKED` and
`- R<n>: <rule> | UNASKED, deletes data`, the last for a rule that deletes or overwrites stored data; the other two
sections go unread but for their headings. Each line loses its trailing ASCII blanks and CR; a Rules line holds no
control character but tab (no NUL, no terminal escape), and its rule text and citation each need a character one can
see (visible()).

It prints, in the file's order, one event a line, its fields split by \\x1f:
  unheld, the only event when the task has no brief
  problem <a sentence that starts with what it is about: the worktree, or the file's path>; the only event when the
    task names no worktree, the worktree is gone, the file cannot be read, or it names another head
  asked <id>
  unasked <id> <rule> <deletes data, or nothing>
  end <how many events came before it>, always last, so a reader knows it read the whole report
Exit 0, or 2 on a usage error (an argument that is no JSON included). review_queue.py imports at_head().

Runs under the system python3 (3.9); stdlib only.
"""
import contextlib
import json
import os
import re
import stat
import sys

HEADERS = ("## Rules", "## Writers", "## Deleting paths")
BLANKS = " \t\r\n\v\f"
CONTROL = "[\x00-\x08\x0a-\x1f\x7f-\x9f]"  # a control character but tab
ROW = re.compile(r"- (R[0-9]+): (.*) \| (?:UNASKED(, deletes data)?|asked by: \"(.*)\")")
SHAPE = '(none), - R<n>: <rule> | asked by: "<line>" nor - R<n>: <rule> | UNASKED[, deletes data]'


def visible(s):
    """Whether s holds a character one can see: no blank, and no format or control character such as U+200B."""
    return any(c.isprintable() and not c.isspace() for c in s)


def at_head(brief, worktree, head):
    """None when the task has no brief, so no brief check holds it; else the events of its brief check's file at head,
    as the module docstring says, each problem a whole sentence."""
    if not isinstance(brief, str) or not brief:
        return None
    # Path("") is the cwd, which may hold another task's file for this head.
    if not isinstance(worktree, str) or not worktree:
        return [("problem", "the task names no worktree")]
    try:
        is_dir = stat.S_ISDIR(os.stat(worktree).st_mode)
    except FileNotFoundError:
        return [("problem", f"worktree {worktree} is gone")]
    except (OSError, ValueError) as e:  # a worktree there but unreadable is not gone
        return [("problem", f"worktree {worktree}: {getattr(e, 'strerror', None) or e}")]
    if not is_dir:
        return [("problem", f"worktree {worktree} is not a directory")]
    name = f".cos/brief-check/{head}.md"  # what a problem names: the lead knows its worktree, and an ask stays short
    path = os.path.join(worktree, name)
    try:  # opened once, never blocking: a FIFO put there would stop cos queue, so only a regular file is read
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except FileNotFoundError:
        return [("problem", f"{name} is missing")]
    except OSError as e:
        return [("problem", f"{name}: {e.strerror or e}")]
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return [("problem", f"{name} is not a file")]
        data = b"".join(iter(lambda: os.read(fd, 1 << 16), b""))
    except OSError as e:
        return [("problem", f"{name}: {e.strerror or e}")]
    finally:
        with contextlib.suppress(OSError):  # a failed close of a file only read loses nothing
            os.close(fd)
    return [("problem", name + ev[1]) if ev[0] == "problem" else ev for ev in parse(data, head)]


def parse(data, head):
    """[(kind, *fields)] for the file's bytes at head, each problem worded to follow the file's path; that problem
    alone when it names another head."""
    try:
        text, utf8 = data.decode(), True
    except UnicodeDecodeError:
        text, utf8 = data.decode(errors="surrogateescape"), False
    lines = [line.rstrip(BLANKS) for line in text.split("\n")]
    if lines[0] != f"# sha: {head}":
        return [("problem", f" is for another head, not {head[:7]}; rerun the brief check")]
    events = []
    for header in HEADERS:
        if header not in lines:
            events.append(("problem", f" lacks its {header} line"))
    if lines.count("## Rules") > 1:
        events.append(("problem", " holds more than one ## Rules line"))
    if not utf8:
        events.append(("problem", " is not UTF-8"))
    section, held, none, rows, seen = "", 0, False, 0, set()
    for line in lines[1:]:
        if line.startswith("## "):  # Rules is the first heading, and Writers alone ends it
            if section == "rules" and line != "## Writers":
                events.append(("problem", f"'s heading after Rules is {line}, not ## Writers"))
            elif not section and line != "## Rules" and "## Rules" in lines:
                events.append(("problem", f"'s first heading is {line}, not ## Rules"))
            section = "rules" if not section and line == "## Rules" else "done"
            continue
        if section != "rules" or not line:
            continue
        held += 1
        m = ROW.fullmatch(line)
        if line == "(none)":
            none = True
            continue
        bad = re.search(CONTROL, line) or re.search("[\udc80-\udcff]", line)  # a control character but tab, or no UTF-8
        if bad or not m or not visible(m[2]) or m[4] is not None and not visible(m[4]):
            events.append(("problem", f" has a Rules line that is neither {SHAPE}: {line}"))
            continue
        rows += 1
        events.append(("asked", m[1]) if m[4] is not None else ("unasked", m[1], m[2], "deletes data" if m[3] else ""))
        if m[1] in seen:
            events.append(("problem", f" names {m[1]} on more than one Rules line"))
        seen.add(m[1])
    if not held and "## Rules" in lines:
        events.append(("problem", "'s Rules hold neither (none) nor a rule line"))
    elif none and rows:
        events.append(("problem", "'s Rules hold (none) beside rule lines"))
    return events


def no_constant(name):
    """json.loads' parse_constant: NaN and Infinity are no JSON, so no brief either."""
    raise ValueError(name)


def main(argv):
    if len(argv) != 3:
        print("usage: briefcheck.py <brief> <worktree> <head>", file=sys.stderr)
        return 2
    try:
        brief, worktree = (json.loads(a, parse_constant=no_constant) for a in argv[:2])
    except ValueError:
        print("briefcheck.py: <brief> and <worktree> are JSON values, as the task stores them", file=sys.stderr)
        return 2
    events = at_head(brief, worktree, argv[2])
    events = [("unheld",)] if events is None else events
    events.append(("end", str(len(events))))
    for event in events:  # UTF-8 bytes whatever the locale; a control character or a byte that is no UTF-8 shows
        # escaped, so no NUL reaches bash and no terminal escape reaches the human through a reason it is shown
        line = "\x1f".join(re.sub(CONTROL, lambda m: f"\\x{ord(m[0]):02x}", f) for f in event)
        sys.stdout.buffer.write((line + "\n").encode("utf-8", "backslashreplace"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
