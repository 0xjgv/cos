import contextlib
import glob
import json
import os
import re
import shlex
import tempfile
import time
from collections import Counter

import prstate

PARSER_VERSION = 1
TO_LEAD = ("lead", "resume")
KEPT_S, MAX_LINES = 90 * 86400, 20000
MIN_TASKS = 3
UNCOUNTED = {"bookkeeping", "git:push", "git:commit", "other"}
ATTRIBUTED = ("labelled", "empty")
EXCLUDED = ("no-conv", "excluded-via", "two-prs")
WAKE = re.compile(r"WAKE ([a-z+-]+) · PR #(\d+) @ ([0-9a-f]{7})")
NOTICE = re.compile(r"(?:^|<reason-message[^>]*>\s*)(?:cos(?:-heartbeat)?:|Your pane ended and cos(?:-heartbeat)? reopened)")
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


def tool_labels(block):
    name, inp = block.get("name"), block.get("input")
    if name == "Bash":
        cmd = inp.get("command") if isinstance(inp, dict) else None
        if not isinstance(cmd, str):
            return ["other"]
        return [x for x in (label(s) for s in segments(cmd)) if x]
    if name in EDITS:
        return ["edit:tool"]
    if name in READS:
        return []
    return ["other"]


def records(path):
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


def classify(text, kind, number):
    hdr = WAKE.search(text)
    if hdr:
        return "same" if int(hdr.group(2)) == number else "other"
    if kind in ("human", "peer") and not NOTICE.search(text) and not text.startswith("<task-notification>"):
        return "end"
    return "notice"


# shortcut: only human and peer prompts end a window; a Claude Code that records no
# origin ends none. Classify by content if one does.
def window(recs, w, nth, close):
    mine, seen, receipt = prstate.wake_header(w), set(), None
    labels, other_pr, end = [], False, None
    for r in recs:
        p = prompt(r)
        if receipt is None:
            what = classify(p[0], p[1], w["number"]) if p else None
            if what == "other":
                other_pr = True
            elif what == "end":
                other_pr = False
            if p and mine in p[0]:
                msg = MESSAGE_ID.search(p[0])
                receipt_id = msg.group(1) if msg else None
                if receipt_id is not None and receipt_id in seen:
                    continue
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
                continue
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


def accounts():
    """Each Claude Code account but the default: a ~/.claude-<name> directory holding .claude.json, whose name
    `cos start --account` takes, [a-z0-9][a-z0-9_-]* in any case (APFS folds it, so --account work runs
    ~/.claude-Work): a copy such as ~/.claude-work.bak, .old, ~ or .2026-12-02 is no account."""
    home = os.path.expanduser("~/.claude-")
    return sorted(d for d in glob.glob(glob.escape(home) + "*")
                  if re.fullmatch(r"[a-z0-9][a-z0-9_-]*", d[len(home):], re.I)
                  and os.path.isfile(os.path.join(d, ".claude.json")))


def homes():
    """The Claude Code config homes that hold transcripts: CLAUDE_CONFIG_DIR (else ~/.claude), COS_LEAD_CONFIG,
    ~/.claude, then each of accounts() (an account a lead runs on, such as ~/.claude-work, which this process's
    environment may not name)."""
    home = os.path.expanduser("~/.claude")
    found = [os.environ.get("CLAUDE_CONFIG_DIR") or home, os.environ.get("COS_LEAD_CONFIG"), home, *accounts()]
    # normpath: CLAUDE_CONFIG_DIR=~/.claude/ is ~/.claude, so deliver.transcript_home never resumes under the slash form.
    return list(dict.fromkeys(os.path.normpath(h) for h in found if h))


def transcript_homes():
    """homes(), then each Orca profile home, ~/.orca/claude-profiles/<id>/home, that holds projects/: for callers that
    only read transcripts. Never one that resumes, restarts, stops or revives a session from what it finds."""
    orca = glob.glob(os.path.join(glob.escape(os.path.expanduser("~/.orca/claude-profiles")), "*", "home"))
    found = [*homes(), *sorted(h for h in orca if os.path.isdir(os.path.join(h, "projects")))]
    return list(dict.fromkeys(os.path.normpath(h) for h in found))


def transcript(conv, *more):
    """The newest transcript of the Claude Code conversation conv in homes() and the config homes more, or None."""
    m = CONV.fullmatch(conv)
    if not m:
        return None
    found = [f for h in [*homes(), *more]
             for f in glob.glob(os.path.join(glob.escape(h), "projects", "*", m.group(1) + ".jsonl"))]
    return max(found, key=os.path.getmtime) if found else None


def unwritten(conv, account=""):
    """Whether conv is a Claude Code conversation with no transcript in homes() nor in account, its task's config
    home ("default" is ~/.claude): its lead was killed before its first turn, so a resume reopens nothing and claude
    exits at once."""
    more = [account] if account not in ("", "default") else []
    return bool(CONV.fullmatch(conv)) and transcript(conv, *more) is None


def session_files(path):
    return [path] + sorted(glob.glob(os.path.join(glob.escape(os.path.splitext(path)[0]), "subagents", "*.jsonl")))


def numbered(path):
    """A torn line, as the tail of a transcript still being written, is skipped."""
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except FileNotFoundError:
        return []
    out = []
    for n, line in enumerate(data.split(b"\n")[:-1], 1):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict):
            out.append((n, r))
    return out


def lines(path):
    return [r for _, r in numbered(path)]


def closes(events):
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
    base = {"v": PARSER_VERSION, "wake": w["id"], "at": w["at"], "ledger": ledger, "task": w["task"], "flags": w["flags"],
            "failed": [f for f in w.get("failed") or [] if isinstance(f, str)], "via": w.get("via")}
    conv = w.get("conv")
    found = (("no-conv" if not isinstance(conv, str) or not conv else "unsupported" if conv.startswith("codex:")
              else "excluded-via" if w.get("via") not in TO_LEAD else None), None, [], None)
    if found[0] is None:
        path = transcript(conv)
        if path is None:
            if close is None:
                return None
            found = ("no-transcript", None, [], None)
        else:
            if path not in cache:
                cache.clear()
                cache[path] = list(records(path))
            found = window(cache[path], w, nth, close)
            if found is None:
                return None
    status, end, labels, version = found
    return {**base, "status": status, "end": end, "labels": labels, "counts": dict(Counter(labels)),
            "claude_code": version}


def append(path, rows):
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
    at = prstate.epoch(row.get("at")) if isinstance(row.get("at"), str) else None
    return at is not None and at >= now - KEPT_S


def prune(path, now):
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
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise


def sync(state, write=True, now=None):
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
        for w in sorted(ws, key=lambda w: str(w.get("conv"))):
            k = (w.get("conv"), prstate.wake_header(w))
            n = nth[k]
            if w.get("via") in TO_LEAD:
                nth[k] += 1
            if not kept(w, now):
                continue
            wakes.append((ledger, w["id"]))
            old = have.get(w["id"])
            if old is not None and old.get("v") == PARSER_VERSION and old.get("status") != "no-transcript":
                continue
            try:
                r = row_for(ledger, w, n, closed.get(w["task"]), cache)
            except Exception as exc:
                notes.append(f"- {ledger}/{w['task']} wake {w['id']}: skipped, {type(exc).__name__}")
                continue
            if r is None or old is not None and r["status"] == "no-transcript":
                continue
            new.append(r)
        if write and new:
            try:
                append(path, new)
            except OSError as exc:
                notes.append(f"- {ledger}: {len(new)} rows not written, {type(exc).__name__}")
                new = []
        if write:
            try:
                prune(path, now)
            except OSError as exc:
                notes.append(f"- {ledger}: actions.jsonl not pruned, {type(exc).__name__}")
        for r in list(have.values()) + new:
            rows[(ledger, r["wake"])] = r
    return rows, wakes, notes


def summary(rows, wakes, notes=()):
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
