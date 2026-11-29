"""Rewrite Markdown prose so each sentence starts a line.

usage: python3.13 scripts/reflow.py [--check] FILE...

The lines of each paragraph and list item are joined, then split after every sentence (a bold label that opens a
paragraph stays with its first sentence), a sentence over 300 characters is split again after each semicolon,
else each comma, outermost first, and a list item's lines are indented to its text. Fenced and indented
code, tables, headings, HTML blocks, block quotes, link reference definitions and paragraphs with a hard line break
stay as they are, and no split falls inside inline code, a link or an HTML tag. --check writes nothing: it names
each file that would change and exits 1 if there is one.
"""
import os
import re
import sys

FENCE = re.compile(r" *(`{3,}|~{3,})")
ITEM = re.compile(r" *(?:[-+*]|\d{1,9}[.)])( +)(?=\S)")
BLOCK = re.compile(r" *(?:[-+*](?: |$)|\d{1,9}[.)](?: |$)|#{1,6}(?: |$)|>|<|\||\[[^\]]*\]:|`{3}|~{3}|([-*_=])(?: *\1)*$)")
SINGLE = re.compile(r" *(?:#|([-*_=])(?: *\1)*$|[-+*]$|\d{1,9}[.)]$)")
HTML_END = {"<!--": "-->", "<pre": "</pre>", "<script": "</script>", "<style": "</style>", "<textarea": "</textarea>"}
TAG = re.compile(r"<[A-Za-z/!?][^<>]*>")
ABBREVIATIONS = {"e.g.", "i.e.", "etc.", "vs.", "cf."}
LONG = 300


def delimiter(lines, j):
    return j < len(lines) and "|" in lines[j] and re.fullmatch(r" *\|? *:?-+:? *(?:\| *:?-+:? *)*\|? *", lines[j])


def skip_code(text, i):
    run = re.match(r"`+", text[i:]).group(0)
    close = re.compile(r"(?<!`)" + run + r"(?!`)").search(text, i + len(run))
    return close.end() if close else i + len(run)


def skip_bracket(text, i, opener, closer):
    depth = 0
    while i < len(text):
        if text[i] == "\\":
            i += 2
            continue
        if text[i] == "`":
            i = skip_code(text, i)
            continue
        depth += {opener: 1, closer: -1}.get(text[i], 0)
        i += 1
        if depth == 0:
            return i
    return None


def skip_link(text, i):
    end = skip_bracket(text, i, "[", "]")
    if end is None:
        return i + 1
    if text.startswith(("(", "["), end):
        return skip_bracket(text, end, text[end], ")" if text[end] == "(" else "]") or end
    return end


def prose(text):
    """Each index of text outside inline code, links, HTML tags and escapes, with its parenthesis depth."""
    i, depth = 0, 0
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
        elif c == "`":
            i = skip_code(text, i)
        elif c == "[" or text.startswith("![", i):
            i = skip_link(text, i + (c == "!"))
        elif c == "<" and TAG.match(text, i):
            i = TAG.match(text, i).end()
        else:
            depth = max(depth + {"(": 1, ")": -1}.get(c, 0), 0)
            yield i, depth
            i += 1


def clauses(text):
    if len(text) <= LONG:
        return [text]
    stops = [(depth, text[i], i + 2) for i, depth in prose(text) if text[i] in ";," and text.startswith(" ", i + 1)
             and i + 2 < len(text) and not BLOCK.match(text, i + 2)]
    for level, stop in sorted({(depth, ";,".index(c)) for depth, c, _ in stops}):
        cuts = [cut for depth, c, cut in stops if (depth, c) == (level, ";,"[stop])]
        return [c for a, b in zip([0] + cuts, cuts + [len(text) + 1]) for c in clauses(text[a:b - 1])]
    return [text]


def sentences(text):
    parts, start = [], 0
    for i, _ in prose(text):
        if text[i] not in ".!?":
            continue
        end = i + 1
        while end < len(text) and text[end] in ")\"'*_":
            end += 1
        after = len(text) - len(text[end:].lstrip(" "))
        word = text[:i + 1].rsplit(" ", 1)[-1].lstrip("(").lower()
        label = start == 0 and re.fullmatch(r"\*\*[^*]+\*\*", text[:end])
        if end < after < len(text) and word not in ABBREVIATIONS and not label and not BLOCK.match(text, after):
            parts.append(text[start:end])
            start = after
    return [c for s in parts + [text[start:]] for c in clauses(s)]


def reflow(text):
    lines, out, cols, i, paragraph = text.split("\n"), [], [], 0, False
    while i < len(lines):
        line, end = lines[i], i + 1
        if not line.strip():
            out.append(line)
            i, paragraph = end, False
            continue
        spaced = line.expandtabs(4)
        indent = len(spaced) - len(spaced.lstrip(" "))
        while not paragraph and cols and indent < cols[-1]:
            cols.pop()
        code_indent = " " * ((cols[-1] if cols else 0) + 4)
        code = not paragraph and spaced.startswith(code_indent)
        item = not code and ITEM.match(line)
        if item:
            while cols and indent < cols[-1]:
                cols.pop()
            cols.append(item.end())
        body = line[item.end():] if item else line
        fence = FENCE.match(body)
        if code:
            while end < len(lines) and (not lines[end].strip() or lines[end].expandtabs(4).startswith(code_indent)):
                end += 1
        elif fence:
            close = re.compile(" *" + fence.group(1)[0] + "{" + str(len(fence.group(1))) + ",} *")
            while end < len(lines) and not close.fullmatch(lines[end]):
                end += 1
            end += 1
        elif (item and len(item.group(1)) > 4) or BLOCK.match(body) or delimiter(lines, i + 1):
            html_end = next((e for s, e in HTML_END.items() if body.lstrip().lower().startswith(s)), None)
            if html_end:
                while end < len(lines) and html_end not in lines[end - 1].lower():
                    end += 1
            elif not SINGLE.match(body):
                while end < len(lines) and lines[end].strip():
                    end += 1
        else:
            while end < len(lines) and lines[end].strip() and not BLOCK.match(lines[end]) and not delimiter(lines, end + 1):
                end += 1
            setext = end < len(lines) and re.fullmatch(r" {0,3}(=+|-+) *", lines[end])
            if not setext and not any(l.endswith(("  ", "\\")) for l in lines[i:end - 1]):
                lead = line[:item.end() if item else len(line) - len(line.lstrip())]
                first, *rest = sentences(" ".join([body.strip()] + [l.strip() for l in lines[i + 1:end]]))
                out += [lead + first] + [(" " * len(lead) if item else lead) + s for s in rest]
                i, paragraph = end, True
                continue
            if setext:
                end += 1
        out += lines[i:end]
        i, paragraph = end, False
    return "\n".join(out)


def main(argv):
    check = argv[:1] == ["--check"]
    names = argv[1:] if check else argv
    if not names or any(n.startswith("-") for n in names):
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    changed = []
    for name in names:
        with open(name, encoding="utf-8") as f:
            text = f.read()
        new = reflow(text)
        if new == text:
            continue
        changed.append(name)
        if check:
            print(f"reflow: {name} is not one sentence per line; run python3.13 scripts/reflow.py {name}", file=sys.stderr)
        else:
            with open(name + ".tmp", "w", encoding="utf-8") as f:
                f.write(new)
            os.replace(name + ".tmp", name)
            print(name)
    return 1 if check and changed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
