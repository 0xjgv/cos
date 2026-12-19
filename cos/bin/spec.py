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
                     optionally, outside a fenced code block, a line of `repairs:` and the merged PR the work repairs, a
                     PR URL (keys.change_ref, strict), and one of `review:` and why it needs an independent review
"Text" is anything not all blanks.
A section runs to the next `# ` or `## ` heading outside a fenced code block; of two sections with one heading, the
first counts.

Exit 0 for a brief in that shape, printing `repairs=<PR URL>` when it has a `repairs:` line, else nothing. Else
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
FENCE = re.compile(r"\s*(`{3,}(?=[^`]*$)|~{3,})(.*)")
ITEM = re.compile(r"(?:- |[0-9]+\. )(.*)")
DECIDER = re.compile(r"\s*(?:lead|chief|human)(?:$|[\s.,;:!?])")
PATTERN = re.compile(r"[*?<>]")


def marked(lines):
    """(line, kind) for each line: "fence" for one that opens a fenced code block or closes it (as many of its character,
    or more, alone on the line), "code" for one inside, "" for any other."""
    opened = ""
    for line in lines:
        fence = FENCE.match(line)
        edge = fence and (not opened or fence.group(1).startswith(opened) and not fence.group(2).strip())
        yield line, "fence" if edge else "code" if opened else ""
        if edge:
            opened = "" if opened else fence.group(1)


def sections(text):
    """{heading: [line]} for each `# ` or `## ` heading outside a fence, the first of a repeated heading kept."""
    found, lines = {}, None
    for line, kind in marked(text.splitlines()):
        heading = None if kind else HEADING.match(line)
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
    out = []
    for line, kind in marked(lines):
        item = None if kind else ITEM.match(line)
        if item:
            out.append(item.group(1))
        elif out and kind != "fence" and line.strip() and (kind or line[:1] in (" ", "\t")):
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
    listed = []
    for line, kind in marked(sections(text).get("Scope") or []):
        if listed:
            if kind or line[:1] not in (" ", "\t") or not line.strip():
                break
            listed.append(line)
        elif not kind and line.startswith("files:"):
            listed.append(line[len("files:"):])
    found, bad = paths(" ".join(listed))
    return found, bad if found or bad else ['"## Scope" has no "files:" line']


def stated(text, heading, label):
    """What follows label, stripped, on each line of section heading outside a fenced code block that starts with it."""
    return [line[len(label):].strip() for line, kind in marked(sections(text).get(heading) or [])
            if not kind and line.startswith(label)]


def repairs(text):
    """(the PR URL of the `repairs:` line outside a fenced code block in `## Scope`, None without one; a problem line
    for each such line that names no PR URL, and for a second such line)."""
    urls, bad = [url.strip("`") for url in stated(text, "Scope", "repairs:")], []
    for url in urls:
        if (keys.change_ref(url, strict=True) or ("",))[0] != "pr":
            shown = url if url.isprintable() else json.dumps(url)
            bad.append(f'"repairs:" names {shown or "nothing"}, not a PR URL: https://github.com/<owner>/<repo>/pull/<n>')
    if len(urls) > 1:
        bad.append(f'"## Scope" holds {len(urls)} "repairs:" lines: keep the one PR the work repairs')
    return (urls[0] if urls and not bad else None), bad


def red_green(text):
    """The reason on the first `red-green: none,` line in `## Done criteria` (stated); None without one or a blank one."""
    return (stated(text, "Done criteria", "red-green: none,") or [None])[0] or None


def review(text):
    """The reason on each `review:` line in `## Scope` (stated): any, a blank one too, asks for an independent review."""
    return stated(text, "Scope", "review:")


def done(text):
    """The items of `## Done criteria`."""
    return items(sections(text).get("Done criteria") or [])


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
        out += files(text)[1] + repairs(text)[1]
        out += ['"review:" gives no reason: say why the change needs a review'] if "" in review(text) else []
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
    url = repairs(text)[0]
    if url:
        print(f"repairs={url}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
