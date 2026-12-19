#!/usr/bin/env python3
"""A lead's brief read as a spec, the one reader of its shape; cos start runs it before it changes anything.

  spec.py <brief>

A brief is markdown holding these four `## ` headings, spelled so, in any order, among any others:
  ## Goal            text
  ## Done criteria   list items (`- ` or `<n>. `, continued on indented lines and through fenced code blocks, whose
                     lines are no items), each holding the criterion, then `proof:` and text; and optionally a line
                     outside a fenced code block, `red-green: none, <why no proof goes red-green>` (red_green)
  ## Open choices    `(none)` alone, or list items each holding the choice, then `default:` and text, and
                     `decides:` and one of lead, chief or human, ending the item or followed by a blank or one of
                     .,;:!?
  ## Scope           text, and a line outside a fenced code block that starts `files:` listing each repo-relative
                     file or directory the lead changes, split by blanks or commas (so no path can hold one) and
                     continued on the indented lines after it up to a fence (files()); backticks, a leading ./ and a
                     trailing / are dropped; none may be absolute, `.`, hold `..` or hold one of *?<> (a glob or a
                     placeholder, which matches no file; [ and ] name a route such as app/[id]/page.tsx); and
                     optionally one line outside a fenced code block that starts `repairs:` and names the merged PR
                     the work repairs, a PR URL as GitHub writes one (keys.change_ref, strict), and one that starts
                     `review:` and says why the change needs an independent review (review())
"Text" is anything not all blanks.
A section runs to the next `# ` or `## ` heading outside a fenced code block; of two sections with one heading, the
first counts.

Exit 0 for a brief in that shape, printing the task fields cos start stores, one a line: `repairs=<PR URL>` and
`needs_review=<reason>` when it has those lines, and `done_items=<n>`, how many items `## Done criteria` lists. Else
exit 1, printing to stderr one `<brief>: <problem>` line per problem, then TEMPLATE. Runs under the system python3
(3.9); stdlib only; imports keys alone.
"""
import json
import posixpath
import re
import sys

import keys

TEMPLATE = """\
A brief holds these four sections, spelled so, in any order among any others:
## Goal
<the outcome, in a line or more>
## Done criteria
- <criterion> proof: <the command, test or capture that shows it met>
## Open choices
- <choice> default: <what the lead builds on> decides: <lead, chief or human>
(or `(none)` alone when there is no open choice)
## Scope
<the branch, base and worktree; what is the lead's and what is not>
files: <each repo-relative file or directory the lead changes, split by spaces or commas; indented lines go on>"""

HEADING = re.compile(r"##? (.*\S)\s*$")
FENCE = re.compile(r"\s*(```|~~~)")
ITEM = re.compile(r"(?:- |[0-9]+\. )(.*)")
DECIDER = re.compile(r"\s*(?:lead|chief|human)(?:$|[\s.,;:!?])")
PATTERN = re.compile(r"[*?<>]")


def sections(text):
    """{heading: [line]} for each `# ` or `## ` heading outside a fence, the first of a repeated heading kept."""
    found, lines, fenced = {}, None, False
    for line in text.splitlines():
        if FENCE.match(line):
            fenced = not fenced
        heading = None if fenced else HEADING.match(line)
        if heading:
            lines = None
            if line.startswith("## ") and heading.group(1) not in found:
                lines = found[heading.group(1)] = []
        elif lines is not None:
            lines.append(line)
    return found


def items(lines):
    """Each list item's text, joined with a space to its indented continuation lines and to the lines of a fenced code
    block after it, which start no item."""
    out, fenced = [], False
    for line in lines:
        fence = FENCE.match(line)
        fenced = fenced != bool(fence)
        item = None if fence or fenced else ITEM.match(line)
        if item:
            out.append(item.group(1))
        elif out and not fence and line.strip() and (fenced or line[:1] in (" ", "\t")):
            out[-1] += " " + line.strip()
    return out


def after(label, text, stop=None):
    """The text after label in text, up to stop when stop follows it; None without label."""
    m = re.search(rf"\b{label}:(.*)", text)
    if not m:
        return None
    rest = m.group(1)
    return re.split(rf"\b{stop}:", rest)[0] if stop else rest


def before(text, *labels):
    """The text before the first of labels in text, all of text without one."""
    m = re.search(rf"\b(?:{'|'.join(labels)}):", text)
    return text[:m.start()] if m else text


def said(text):
    return text is not None and text.strip() != ""


def paths(text):
    """(the words of text, split on blanks and commas, as repo-relative paths, in order, once each; a problem line for
    each word that is no such path)."""
    found, bad = [], []
    for word in filter(None, (w.strip("`") for w in re.split(r"[\s,]+", text))):
        path = None if word.startswith("/") or ".." in word.split("/") else posixpath.normpath(word)
        if PATTERN.search(word):
            bad.append(f'"files:" names {word}, a glob or placeholder that matches no file: list each path')
        elif path in (None, "."):
            bad.append(f'"files:" names {word}, not a path inside the repo')
        elif path not in found:
            found.append(path)
    return found, bad


def files(text):
    """paths() of the first `files:` line outside a fenced code block in `## Scope` and the lines after it that start
    with a blank, up to the first other line or fence; a problem line instead when there is no such line or it names no
    path."""
    lines = sections(text).get("Scope") or []
    fenced, start = False, None
    for i, line in enumerate(lines):
        if FENCE.match(line):
            fenced = not fenced
        elif not fenced and line.startswith("files:"):
            start = i
            break
    listed = []
    if start is not None:
        listed.append(lines[start][len("files:"):])
        for line in lines[start + 1:]:
            if line[:1] not in (" ", "\t") or not line.strip() or FENCE.match(line):
                break
            listed.append(line)
    found, bad = paths(" ".join(listed))
    return found, bad if found or bad else ['"## Scope" has no "files:" line']


def repairs(text):
    """(the PR URL of the `repairs:` line outside a fenced code block in `## Scope`, None without one; a problem line
    for each such line that names no PR URL, and for a second such line)."""
    fenced, urls, bad = False, [], []
    for line in sections(text).get("Scope") or []:
        if FENCE.match(line):
            fenced = not fenced
        elif not fenced and line.startswith("repairs:"):
            url = line[len("repairs:"):].strip().strip("`")
            urls.append(url)
            if (keys.change_ref(url, strict=True) or ("",))[0] != "pr":
                shown = url if url.isprintable() else json.dumps(url)
                bad.append(f'"repairs:" names {shown or "nothing"}, not a PR URL: https://github.com/<owner>/<repo>/pull/<n>')
    if len(urls) > 1:
        bad.append(f'"## Scope" holds {len(urls)} "repairs:" lines: keep the one PR the work repairs')
    return (urls[0] if urls and not bad else None), bad


def review(text):
    """(why the change needs an independent review, from the `review:` lines outside a fenced code block in `## Scope`,
    "" without one; a problem line when one gives no printable reason, or when any other line of text starts so)."""
    fenced, reasons = False, []
    for line in sections(text).get("Scope") or []:
        fenced = fenced != bool(FENCE.match(line))
        if not fenced and line.startswith("review:"):
            reasons.append(line[len("review:"):].strip())
    bad = not all(r and r.isprintable() for r in reasons) or len(reasons) != sum(line.startswith("review:") for line in text.splitlines())
    return "; ".join(reasons), ['"review:" needs a printable reason beside it, in "## Scope", unfenced: indent an example'] * bad


def red_green(text):
    """The reason after `red-green: none,` on the first line outside a fenced code block in `## Done criteria` that
    starts so, stripped; None without one or when it is blank."""
    fenced = False
    for line in sections(text).get("Done criteria") or []:
        fenced = fenced != bool(FENCE.match(line))
        if not fenced and line.startswith("red-green: none,"):
            return line[len("red-green: none,"):].strip() or None
    return None


def problems(text):
    """What keeps text from being a brief in the shape, one line each; [] for a brief in it."""
    found = sections(text)
    out = []
    for name in ("Goal", "Done criteria", "Open choices", "Scope"):
        if name not in found:
            near = [h for h in found if h.split()[0].lower().startswith(name.split()[0].lower())]
            out.append(f'no "## {name}" heading' + "".join(f' ("## {h}" is not it)' for h in near))
    for name in ("Goal", "Scope"):
        if name in found and not any(line.strip() for line in found[name]):
            out.append(f'"## {name}" is empty')
    if any(line.strip() for line in found.get("Scope", ())):
        out += files(text)[1] + repairs(text)[1] + review(text)[1]
    if "Done criteria" in found:
        done = items(found["Done criteria"])
        if not done:
            out.append('"## Done criteria" lists no item ("- " or "<n>. ")')
        for n, item in enumerate(done, 1):
            if not said(before(item, "proof")):
                out.append(f'done criterion {n} names no criterion before "proof:": {item[:60]}')
            if not said(after("proof", item)):
                out.append(f'done criterion {n} has no "proof:" text: {item[:60]}')
    if "Open choices" in found:
        body = [line.strip() for line in found["Open choices"] if line.strip()]
        choices = items(found["Open choices"])
        if body != ["(none)"]:
            if not choices:
                out.append('"## Open choices" lists no choice: write (none) alone, or items with "default:" and "decides:"')
            elif "(none)" in body:
                out.append('"## Open choices" holds (none) beside choices: write (none) alone, or the choices alone')
            for n, choice in enumerate(choices, 1):
                if not said(before(choice, "default", "decides")):
                    out.append(f'open choice {n} names no choice before "default:" and "decides:": {choice[:60]}')
                if not said(after("default", choice, "decides")):
                    out.append(f'open choice {n} has no "default:" text: {choice[:60]}')
                if not DECIDER.match(after("decides", choice) or ""):
                    out.append(f'open choice {n} has no "decides:" lead, chief or human: {choice[:60]}')
    return out


def main(argv):
    if len(argv) != 2:
        print("usage: spec.py <brief>", file=sys.stderr)
        return 2
    with open(argv[1], encoding="utf-8", errors="replace") as f:
        text = f.read()
    found = problems(text)
    for problem in found:
        print(f"{argv[1]}: {problem}", file=sys.stderr)
    if found:
        print(TEMPLATE, file=sys.stderr)
        return 1
    stored = (("repairs", repairs(text)[0]), ("needs_review", review(text)[0]),
              ("done_items", len(items(sections(text)["Done criteria"]))))
    print("\n".join(f"{field}={value}" for field, value in stored if value))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
