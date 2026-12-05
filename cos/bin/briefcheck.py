#!/usr/bin/env python3
"""The brief check's file, <worktree>/.cos/brief-check/<head>.md, read one way for cos evidence and the merge question.

  briefcheck.py <file> <head>

The file is a `# sha: <head>` line, then `## Rules`, `## Writers` and `## Deleting paths`, in that order. Rules holds
`(none)` alone, or lines `- R<n>: <rule> | asked by: "<line>"` and `- R<n>: <rule> | UNASKED`; the other two sections
go unread but for their headings. Each line loses its trailing ASCII blanks and CR; a Rules line holds no control
character but tab (no NUL, no terminal escape), and its rule text and citation each need a character one can see
(visible()).

It prints, in the file's order, one event a line, its fields split by \\x1f:
  head <that it names another head, worded to follow the file's path>; the only event then
  problem <what is wrong, worded alike>
  asked <id>
  unasked <id> <rule>
  end <how many events came before it>, always last, so a reader knows it read the whole report
Exit 0, or 2 when the file cannot be read. review_queue.py imports parse().

Runs under the system python3 (3.9); stdlib only.
"""
import re
import sys

HEADERS = ("## Rules", "## Writers", "## Deleting paths")
BLANKS = " \t\r\n\v\f"
CONTROL = "[\x00-\x08\x0a-\x1f\x7f-\x9f]"  # a control character but tab
ROW = re.compile(r"- (R[0-9]+): (.*) \| (?:UNASKED|asked by: \"(.*)\")")
SHAPE = '(none), - R<n>: <rule> | asked by: "<line>" nor - R<n>: <rule> | UNASKED'


def visible(s):
    """Whether s holds a character one can see: no blank, and no format or control character such as U+200B."""
    return any(c.isprintable() and not c.isspace() for c in s)


def parse(data, head):
    """[(kind, *fields)] for the file's bytes at head, as the module docstring says; [("problem", ...)] alone when it
    names another head."""
    try:
        text, utf8 = data.decode(), True
    except UnicodeDecodeError:
        text, utf8 = data.decode(errors="surrogateescape"), False
    lines = [line.rstrip(BLANKS) for line in text.split("\n")]
    if lines[0] != f"# sha: {head}":
        return [("head", f" is for another head, not {head[:7]}; rerun the brief check")]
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
        if bad or not m or not visible(m[2]) or m[3] is not None and not visible(m[3]):
            events.append(("problem", f" has a Rules line that is neither {SHAPE}: {line}"))
            continue
        rows += 1
        events.append(("asked", m[1]) if m[3] is not None else ("unasked", m[1], m[2]))
        if m[1] in seen:
            events.append(("problem", f" names {m[1]} on more than one Rules line"))
        seen.add(m[1])
    if not held and "## Rules" in lines:
        events.append(("problem", "'s Rules hold neither (none) nor a rule line"))
    elif none and rows:
        events.append(("problem", "'s Rules hold (none) beside rule lines"))
    return events


def main(argv):
    if len(argv) != 2:
        print("usage: briefcheck.py <file> <head>", file=sys.stderr)
        return 2
    try:
        with open(argv[0], "rb") as f:
            data = f.read()
    except OSError as e:
        print(f"briefcheck.py: {e}", file=sys.stderr)
        return 2
    events = parse(data, argv[1])
    events.append(("end", str(len(events))))
    for event in events:  # UTF-8 bytes whatever the locale; a control character or a byte that is no UTF-8 shows
        # escaped, so no NUL reaches bash and no terminal escape reaches the human through a reason it is shown
        line = "\x1f".join(re.sub(CONTROL, lambda m: f"\\x{ord(m[0]):02x}", f) for f in event)
        sys.stdout.buffer.write((line + "\n").encode("utf-8", "backslashreplace"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
