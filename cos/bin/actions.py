"""What a lead did after each WAKE, as labels, for cos distill (v1: report only).

sync(state, write) joins every ledger's wakes.jsonl with the lead's Claude Code
transcript (~/.claude/projects/*/<uuid>.jsonl, the wake's `conv`) and appends one row per
wake whose window has closed to <ledger>/actions.jsonl. The window opens at the receipt,
the first transcript record, in file order, that holds the wake's `WAKE <flags> · PR #<n> @ <sha7>`
header (a prompt or a queued attachment; their timestamps can be older than the work
before them), and ends at the lead's next prompt that is not a task or heartbeat
notification ("prompt"), the next WAKE for the same PR ("next-wake"), or the task's close
("close"). Each tool call in it becomes labels from a fixed table (bash_labels, LABELS);
a row holds labels and counts, never command text, paths or output. summary(rows, wakes)
counts each label once per (ledger, task) per flag and lists those on at least
MIN_TASKS tasks. Runs under the system python3 (3.9); stdlib only.
"""

import glob
import json
import os
import re
import shlex
import tempfile
import time
from collections import Counter

import prstate

V = 1  # parser version: a row from an older one is synced again while its transcript exists
KEPT_S, MAX_LINES = 90 * 86400, 20000  # as wakes.jsonl (heartbeat.py WAKES_KEPT_S, WAKES_MAX_LINES)
MIN_TASKS = 3
UNCOUNTED = {"bookkeeping", "git:push", "git:commit", "other"}
ATTRIBUTED = ("labelled", "empty")
EXCLUDED = ("no-conv", "excluded-via", "two-prs")
WAKE = re.compile(r"WAKE ([a-z+-]+) · PR #(\d+) @ ([0-9a-f]{7})")
NOTICE = re.compile(r"(?:^|<reason-message[^>]*>\s*)(?:cos-heartbeat:|Your pane ended and cos-heartbeat reopened)")
MESSAGE_ID = re.compile(r'<reason-message [^>]*\bid="([^"]+)"')
CONV = re.compile(r"claude-code:([0-9A-Za-z-]+)")
HEREDOC = re.compile(r"(?<!<)<<(-?)\s*(\\?)(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\3")
REDIRECT = re.compile(r"^(?:\d*|&)(?:>>?|<|>&|<&|&>>?)(.*)$")
ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
KEYWORDS = {"if", "then", "else", "elif", "fi", "do", "done", "while", "until", "!", "{", "}", "time", "nohup",
            "exec", "command", "builtin", "env"}
READS = {"Read", "Grep", "Glob", "WebFetch", "WebSearch", "LS", "NotebookRead"}
EDITS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
LINTERS = {"ruff", "eslint", "flake8", "mypy", "shellcheck", "pyright", "golangci-lint", "pylint", "biome"}
RUNNERS = {"npm", "pnpm", "yarn", "bun"}


def unquoted(line, at):
    """Whether position at of line is outside quotes (a one-line scan)."""
    quote, i = None, 0
    while i < at:
        c = line[i]
        if c == "\\" and quote != "'":
            i += 1
        elif quote and c == quote:
            quote = None
        elif not quote and c in "'\"":
            quote = c
        i += 1
    return quote is None


def segments(command):
    """The simple commands of a Bash command line: heredoc bodies, $(…), `…`, <(…) and
    (…) subshells dropped; split on unquoted &&, ||, ;, |, & and newlines. Quoted text
    stays inside its segment, so a quoted command is never a segment of its own."""
    kept, ends = [], []
    for line in command.split("\n"):
        if ends:
            strip_tabs, word = ends[0]
            if (line.lstrip("\t") if strip_tabs else line) == word:
                ends.pop(0)
            continue
        kept.append(line)
        ends += [(m.group(1) == "-", m.group(4)) for m in HEREDOC.finditer(line) if unquoted(line, m.start())]
    text, out, cur, i, quote = "\n".join(kept), [], [], 0, None

    def skip_group(j, close):
        """The index after the group that opens before j and ends at close, quotes respected."""
        depth, q = 1, None
        while j < len(text):
            c = text[j]
            if q:
                if c == "\\" and q == '"':
                    j += 1
                elif c == q:
                    q = None
            elif c in "'\"" and close == ")":
                q = c
            elif c == "\\":
                j += 1
            elif close == ")" and c == "(":
                depth += 1
            elif c == close:
                depth -= 1
                if depth == 0:
                    return j + 1
            j += 1
        return j

    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\" and quote == '"':
                cur.append(text[i:i + 2])
                i += 2
                continue
            if quote == '"' and text.startswith("$(", i):
                i = skip_group(i + 2, ")")
                continue
            if quote == '"' and c == "`":
                i = skip_group(i + 1, "`")
                continue
            if c == quote:
                quote = None
            cur.append(c)
            i += 1
            continue
        if c == "\\":
            cur.append(text[i:i + 2])
            i += 2
        elif c in "'\"":
            quote = c
            cur.append(c)
            i += 1
        elif text.startswith(("$(", "<(", ">("), i):
            i = skip_group(i + 2, ")")
        elif c == "`":
            i = skip_group(i + 1, "`")
        elif c == "(":
            i = skip_group(i + 1, ")")
        elif c == "#" and (not cur or cur[-1] in " \t"):
            while i < len(text) and text[i] != "\n":
                i += 1
        elif text.startswith(("&&", "||"), i):
            out.append("".join(cur))
            cur, i = [], i + 2
        elif c in ";|\n" or (c == "&" and not (cur and cur[-1] in "<>") and not text.startswith("&>", i)):
            out.append("".join(cur))
            cur, i = [], i + 1
        else:
            cur.append(c)
            i += 1
    out.append("".join(cur))
    return [s for s in (s.strip() for s in out) if s]


def words(segment):
    """A segment's words with redirects and their targets dropped, and whether it feeds a
    heredoc. shlex, falling back to a whitespace split on bad quoting."""
    try:
        raw = shlex.split(segment)
    except ValueError:
        raw = segment.split()
    out, heredoc, skip = [], False, False
    for w in raw:
        if skip:
            skip = False
        elif w.startswith("<<") and not w.startswith("<<<"):
            heredoc, skip = True, w in ("<<", "<<-")
        elif w.startswith("<<<"):
            skip = w == "<<<"
        elif REDIRECT.match(w):
            skip = REDIRECT.match(w).group(1) == ""
        else:
            out.append(w)
    return out, heredoc


def label(segment):
    """One label for a simple command, or None for one that does nothing countable (cd)."""
    w, heredoc = words(segment)
    while w and (ASSIGN.match(w[0]) or w[0] in KEYWORDS):
        w = w[1:]
    if w and w[0] == "timeout":
        w = w[1:]
        while w and w[0].startswith("-"):
            w = w[2:] if w[0] in ("-s", "-k", "--signal", "--kill-after") else w[1:]
        w = w[1:]
    if not w:
        return None
    prog, args = os.path.basename(w[0]), w[1:]
    if prog in ("cd", "pushd", "popd"):
        return None
    if prog == "cos-gh" and args:
        prog, args = "gh", args[1:]
    if prog == "git":
        while args and args[0].startswith("-"):
            args = args[2:] if args[0] in ("-C", "-c") else args[1:]
        sub = args[0] if args else ""
        if sub in ("merge", "rebase", "commit", "push"):
            return f"git:{sub}"
        return "bookkeeping" if sub in ("status", "log", "diff") else "other"
    if prog == "gh":
        sub = " ".join(args[:2])
        if sub == "pr comment":
            return "gh:pr-comment"
        if sub == "pr view":
            return "bookkeeping"
        if sub == "run view":
            return "gh:run-view"
        if args[:1] == ["api"] and any("/replies" in a or "addPullRequestReviewThreadReply" in a
                                       or "resolveReviewThread" in a for a in args):
            return "gh:pr-review-reply"
        return "other"
    if prog in ("ledger", "cos"):
        return "bookkeeping"
    if prog == "make":
        targets = [a for i, a in enumerate(args) if not a.startswith("-") and "=" not in a
                   and (i == 0 or args[i - 1] not in ("-C", "-f", "-I", "-o", "-W", "--directory", "--file"))]
        first = targets[0] if targets else ""
        return "make:test" if first == "test" else "lint:run" if first == "lint" else "other"
    if prog in ("pytest", "py.test") or prog in ("cargo", "go") and args[:1] == ["test"]:
        return "test:run"
    if prog.startswith("python"):
        if args[:2] in (["-m", "pytest"], ["-m", "unittest"]):
            return "test:run"
        if heredoc and (not args or args[0] == "-"):
            return "edit:python-heredoc"
        return "other"
    if prog in RUNNERS:
        while args and args[0].startswith("-"):
            args = args[2:] if args[0] in ("--prefix", "-C", "--dir", "--cwd", "-w", "--workspace", "--filter") else args[1:]
        script = args[1] if args[:1] == ["run"] and len(args) > 1 else args[0] if args else ""
        script = script.split(":")[0]
        return "test:run" if script == "test" else "lint:run" if script == "lint" else "other"
    if prog in ("bash", "sh", "zsh") and args and re.match(r"(\./)?tests?/", args[0]):
        return "test:run"
    if prog in LINTERS or prog == "cargo" and args[:1] == ["clippy"]:
        return "lint:run"
    if prog == "sed" and any(a == "--in-place" or re.fullmatch(r"-[a-zA-Z]*i.*", a) and not a.startswith("--")
                             for a in args):
        return "edit:sed-inplace"
    return "other"


def bash_labels(command):
    return [x for x in (label(s) for s in segments(command)) if x]


def tool_labels(block):
    """The labels of one tool_use block; reads give none."""
    name, inp = block.get("name"), block.get("input")
    if name == "Bash":
        cmd = inp.get("command") if isinstance(inp, dict) else None
        return bash_labels(cmd) if isinstance(cmd, str) else ["other"]
    if name in EDITS:
        return ["edit:tool"]
    if name in READS:
        return []
    return ["other"]  # MCP, Agent and the rest


def records(path):
    """The transcript's main-thread records, in file order; a torn or bad line is skipped."""
    with open(path, "rb") as fh:
        data = fh.read()
    for line in data.split(b"\n")[:-1]:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get("isSidechain") is not True:
            yield r


def prompt(r):
    """(text, origin kind) of a record that is a prompt or a queued one, else None."""
    if r.get("type") == "attachment" and isinstance(r.get("attachment"), dict):
        a = r["attachment"]
        if a.get("type") == "queued_command" and isinstance(a.get("prompt"), str):
            return a["prompt"], (a.get("origin") or {}).get("kind")
        return None
    if r.get("type") != "user" or not isinstance(r.get("message"), dict):
        return None
    c = r["message"].get("content")
    if isinstance(c, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
            return None
        c = "\n".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    if not isinstance(c, str):
        return None
    origin = r.get("origin")
    return c, origin.get("kind") if isinstance(origin, dict) else None


def header(w):
    return f"WAKE {'+'.join(w['flags'])} · PR #{w['number']} @ {w['sha'][:7]}"


def classify(text, kind, number):
    """What a prompt is to a window for PR number: "same" (a WAKE for it), "other" (a WAKE
    for another PR), "end" (the lead's next prompt) or None (a task or heartbeat notice)."""
    hdr = WAKE.search(text)
    if hdr:
        return "same" if int(hdr.group(2)) == number else "other"
    if kind in ("human", "peer") and not NOTICE.search(text) and not text.startswith("<task-notification>"):
        return "end"
    return None


def window(recs, w, nth, close):
    """(status, end, labels, Claude Code version) of wake w, the nth (0-based) delivery of
    its header in this transcript's records recs; None while its window is open. close is the task's close
    time in seconds, or None while it is open.
    shortcut: only human and peer prompts end a window; a Claude Code that records no
    origin ends none. Classify by content if one does."""
    mine, seen, receipt = header(w), set(), None
    labels, other_pr, end = [], False, None
    for r in recs:
        p = prompt(r)
        if receipt is None:
            # Another PR's wake still open at the receipt shares this window: both are excluded.
            what = classify(p[0], p[1], w["number"]) if p else None
            if what == "other":
                other_pr = True
            elif what == "end":
                other_pr = False
            if p and mine in p[0]:
                msg = MESSAGE_ID.search(p[0])
                receipt_id = msg.group(1) if msg else None
                if receipt_id is not None and receipt_id in seen:
                    continue  # one delivery recorded twice (queued, then shown)
                if len(seen) == nth:
                    receipt = r
                seen.add(receipt_id if receipt_id is not None else len(seen))
            continue
        at = prstate.epoch(r.get("timestamp")) if isinstance(r.get("timestamp"), str) else None
        if close is not None and at is not None and at >= close:
            end = "close"
            break
        if p:
            text, kind = p
            msg = MESSAGE_ID.search(text)
            if receipt_id and msg and msg.group(1) == receipt_id:
                continue  # the receipt delivered again (queued, then shown)
            what = classify(text, kind, w["number"])
            if what == "same":
                end = "next-wake"
                break
            if what == "other":
                other_pr = True
            elif what == "end":
                end = "prompt"
                break
            continue
        if r.get("type") == "assistant" and isinstance(r.get("message"), dict):
            for b in r["message"].get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    labels += tool_labels(b)
    if receipt is None:
        return ("unreceived", None, [], None) if close is not None else None
    if end is None:
        if close is None:
            return None
        end = "close"
    version = receipt.get("version") if isinstance(receipt.get("version"), str) else None
    status = "two-prs" if other_pr else "labelled" if labels else "empty"
    return status, end, labels, version


def transcript(conv):
    """The transcript path of a claude-code conversation, the newest when several match, or None.
    Searched under distill's Claude config dir and COS_LEAD_CONFIG (cos start's lead account)."""
    m = CONV.fullmatch(conv)
    if not m:
        return None
    homes = {os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), os.environ.get("COS_LEAD_CONFIG")}
    found = [f for h in sorted(x for x in homes if x)
             for f in glob.glob(os.path.join(glob.escape(h), "projects", "*", m.group(1) + ".jsonl"))]
    return max(found, key=os.path.getmtime) if found else None


def lines(path):
    """The JSON objects on path's newline-terminated lines; a missing file has none."""
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except FileNotFoundError:
        return []
    out = []
    for line in data.split(b"\n")[:-1]:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict):
            out.append(r)
    return out


def closes(events):
    """{task: close time in seconds} for each task whose last state is done or dropped."""
    last = {}
    for e in lines(events):
        if e.get("kind") == "set" and isinstance(e.get("fields"), dict) and e["fields"].get("state") is not None:
            last[e.get("task")] = e
    return {t: prstate.epoch(e.get("at")) for t, e in last.items()
            if e["fields"]["state"] in ("done", "dropped") and isinstance(e.get("at"), str)}


def wake_ok(w):
    return isinstance(w.get("id"), str) and isinstance(w.get("task"), str) and isinstance(w.get("number"), int) \
        and isinstance(w.get("sha"), str) and isinstance(w.get("flags"), list) \
        and all(isinstance(f, str) for f in w["flags"]) and isinstance(w.get("at"), str)


def row_for(ledger, w, nth, close, cache):
    """The row for wake w, or None while its window is open or (an older row standing)
    when its transcript is gone."""
    base = {"v": V, "wake": w["id"], "at": w["at"], "ledger": ledger, "task": w["task"], "flags": w["flags"],
            "failed": [f for f in w.get("failed") or [] if isinstance(f, str)], "via": w.get("via")}
    conv = w.get("conv")
    found = (("no-conv" if not isinstance(conv, str) or not conv else "unsupported" if conv.startswith("codex:")
              else "excluded-via" if w.get("via") not in ("lead", "resume") else None), None, [], None)
    if found[0] is None:
        path = transcript(conv)
        if path is None:
            if close is None:
                return None
            found = ("no-transcript", None, [], None)
        else:
            if path not in cache:
                cache.clear()  # one transcript in memory at a time; a conversation's wakes are adjacent
                cache[path] = list(records(path))
            found = window(cache[path], w, nth, close)
            if found is None:
                return None
    status, end, labels, version = found
    return {**base, "status": status, "end": end, "labels": labels, "counts": dict(Counter(labels)),
            "claude_code": version}


def append(path, rows):
    """Appends rows in one write and fsyncs, cutting a torn tail first."""
    data = b"".join(json.dumps(r, sort_keys=True).encode() + b"\n" for r in rows)
    with open(path, "a+b") as fh:
        size = fh.seek(0, os.SEEK_END)
        if size:
            fh.seek(size - 1)
            if fh.read(1) != b"\n":
                fh.seek(0)
                fh.truncate(fh.read().rfind(b"\n") + 1)
                fh.seek(0, os.SEEK_END)
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())


def kept(row, now):
    """Whether a row is inside the retention window (its wake's time within KEPT_S)."""
    at = prstate.epoch(row.get("at")) if isinstance(row.get("at"), str) else None
    return at is not None and at >= now - KEPT_S


def prune(path, now):
    """Keeps actions.jsonl within KEPT_S (by the wake's time) and MAX_LINES."""
    try:
        with open(path, "rb") as fh:
            old = fh.readlines()
    except FileNotFoundError:
        return

    def fresh(line):
        try:
            return kept(json.loads(line), now)
        except (ValueError, AttributeError):
            return False

    keep = [line for line in old if line.endswith(b"\n") and fresh(line)][-MAX_LINES:]
    if keep == old:
        return
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".actions.")
    try:
        with os.fdopen(fd, "wb") as f:
            f.writelines(keep)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def sync(state, write=True, now=None):
    """Writes a row for each wake whose window closed and that has no row of version V,
    in every ledger under state. Returns (rows: the last row per (ledger, wake), wakes:
    (ledger, wake) of every wake line, notes: a line per wake or ledger it skipped). Never
    raises for one wake or ledger; write=False computes the rows and writes nothing."""
    now = time.time() if now is None else now
    rows, wakes, notes = {}, [], []
    for events in sorted(glob.glob(os.path.join(glob.escape(state), "*", "events.jsonl"))):
        d = os.path.dirname(events)
        ledger, path = os.path.basename(d), os.path.join(d, "actions.jsonl")
        try:
            have = {r["wake"]: r for r in lines(path) if isinstance(r.get("wake"), str) and kept(r, now)}
            ws = [w for w in lines(os.path.join(d, "wakes.jsonl")) if w.get("kind") == "wake" and wake_ok(w)]
            closed = closes(events)
        except (OSError, ValueError) as exc:
            notes.append(f"- {ledger}: skipped, {type(exc).__name__}")
            continue
        new, nth, cache = [], Counter(), {}
        for w in sorted(ws, key=lambda w: str(w.get("conv"))):  # stable: each conversation's wakes in order
            # Only a wake whose header reached the lead's transcript takes a delivery index.
            k = (w.get("conv"), header(w))
            n = nth[k]
            if w.get("via") in ("lead", "resume"):
                nth[k] += 1
            if not kept(w, now):
                continue  # past retention: no row, not counted
            wakes.append((ledger, w["id"]))
            old = have.get(w["id"])
            # A missing transcript is looked for again: a lead's config dir may be found later.
            if old is not None and old.get("v") == V and old.get("status") != "no-transcript":
                continue
            try:
                r = row_for(ledger, w, n, closed.get(w["task"]), cache)
            except Exception as exc:  # one wake's failure skips that wake only
                notes.append(f"- {ledger}/{w['task']} wake {w['id']}: skipped, {type(exc).__name__}")
                continue
            if r is None or old is not None and r["status"] == "no-transcript":
                continue  # an older row stands while its transcript is gone
            new.append(r)
        if write and new:
            try:
                append(path, new)
            except OSError as exc:
                notes.append(f"- {ledger}: {len(new)} rows not written, {type(exc).__name__}")
                new = []
        if write:  # retention runs every sync, so an idle ledger's old rows go too
            try:
                prune(path, now)
            except OSError as exc:
                notes.append(f"- {ledger}: actions.jsonl not pruned, {type(exc).__name__}")
        for r in list(have.values()) + new:
            rows[(ledger, r["wake"])] = r
    return rows, wakes, notes


def summary(rows, wakes, notes=()):
    """The coverage line and each flag's labels on at least MIN_TASKS distinct tasks."""
    by = Counter(r.get("status") for r in rows.values())
    open_n = sum(1 for k in set(wakes) if k not in rows)
    att = [r for r in rows.values() if r.get("status") in ATTRIBUTED]
    out = ["actions: eligible {}, attributed {}, labelled {}, empty {}, unreceived {}, no-transcript {}, "
           "unsupported {}, open {}, excluded {}".format(
               sum(by[s] for s in ATTRIBUTED + ("unreceived", "no-transcript", "unsupported")),
               len(att), by["labelled"], by["empty"], by["unreceived"], by["no-transcript"], by["unsupported"],
               open_n, sum(by[s] for s in EXCLUDED)),
           "", f"Labels on at least {MIN_TASKS} distinct tasks per flag (each task counted once):"]
    found = []
    for flag in sorted({f for r in att for f in r.get("flags") or []}):
        with_f = [r for r in att if flag in (r.get("flags") or [])]
        without = [r for r in att if flag not in (r.get("flags") or [])]
        tasks = {}
        for r in with_f:
            for lab in set(r.get("labels") or []) - UNCOUNTED:
                tasks.setdefault(lab, set()).add((r.get("ledger"), r.get("task")))
        for lab in sorted(tasks, key=lambda x: (-len(tasks[x]), x)):
            if len(tasks[lab]) >= MIN_TASKS:
                hit = sum(1 for r in without if lab in (r.get("labels") or []))
                found.append(f"- {flag}: {lab} on {len(tasks[lab])} tasks; "
                             f"on {hit} of {len(without)} attributed wakes without {flag}")
    out += found or ["- none"]
    if notes:
        out += ["", "Skipped by the actions sync:", *notes]
    return "\n".join(out) + "\n"
