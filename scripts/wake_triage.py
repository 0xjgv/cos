#!/usr/bin/env python3
"""wake_triage: label each review WAKE by what its session did in the wake window, then score cheap skip rules.

  python3.13 scripts/wake_triage.py rebuild [--since YYYY-MM-DD] [--home DIR]... [--out FILE]
  python3.13 scripts/wake_triage.py score [--in FILE] [--split ISO] [--set train|held-out|all] [--github FILE] [--rules]

`rebuild` reads each Claude Code main-chain transcript changed since the date (default 2026-11-19) under each home
(default actions.homes()) and its subagent transcripts, and writes one JSON line per wake whose flags hold
review-threads, pr-comments or changes-requested (default out: .cos/wake-triage/wakes.jsonl in this checkout).
A wake is a prompt whose <reason-message id=...> body starts with the WAKE header, or a prompt that starts with it;
each message id counts once (a forked transcript copies its parent's records), its copy with the longest window kept.
Row:

  {id, conv, at, start_at, repo, pr, sha7, flags[], mixed, branch, cwd, more_threads,
   items: [{kind: thread|review|comment|changes-requested, author, author_class: codex|human|other-bot,
            priority, path, line, body, url, latest}],
   window: {end_at, end: next-wake|other-wake|prompt|peer|cap|eof, cos_end_at, units, calls},
   did: {pushed, pushed_at, pushed_later_at, edited, edited_paths[], committed, replied, resolved, acked, ack_text,
         fixed_ids[]},
   label: change|answer|nothing, item_labels: [changed|answered|nothing|shared, one per item]}

`at` is the earliest record holding the message id (its enqueue), `start_at` when the session read it. `units` and
`calls` count the API calls from then to the next WAKE, human or peer prompt (actions.classify, the window `cos cost`
uses), each message id once and a subagent's by time, in units (input 1, cache write 1.25, cache read 0.1, output 5).
The label window runs on to the next WAKE or human prompt, or a peer prompt once the wake is settled (answered, with
no unpushed edit or commit), at most a day. `label` is change for a push after an edit or a commit in it, or for an
edit or commit there whose push to the wake's branch came later the same day (a lead holds a push to ask its chief);
answer for a reply, a resolved thread or a `cos ack`; nothing for neither. A thread item is changed when its wake is
and the window edited its path or a reply to it says fixed in a sha; another item takes the wake's label when the
wake holds no thread, else shared. `mixed` marks a wake whose flags hold ci-failed or conflict too: no triage may
skip it.

`score` prints the counts, the base rates per item class and each rule in RULES on the chosen set (wakes before
--split are train, the rest held-out); --github adds, per rule, the skipped wakes whose PR got a commit dated in the
window (a validation file of per-wake `commits_in_window`). Read-only on everything but its out file; stdlib only.
"""
import argparse
import glob
import json
import math
import os
import re
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cos", "bin"))
import actions  # noqa: E402
import cost  # noqa: E402
import prstate  # noqa: E402

OUT = os.path.normpath(os.path.join(HERE, "..", ".cos", "wake-triage", "wakes.jsonl"))
SPLIT = "2026-12-02T00:00:00Z"
HORIZON = 86400
REVIEW_FLAGS = {"review-threads", "pr-comments", "changes-requested"}
MIXED_FLAGS = {"ci-failed", "conflict"}
CODEX = {"chatgpt-codex-connector", "chatgpt-codex-connector[bot]"}
# Bot logins GraphQL reports without a [bot] suffix (a GitHub App's, or a machine user's), as seen in the packets.
BOTS = {"corgea", "corgea-security", "cursor", "coderabbitai", "copilot-pull-request-reviewer", "github-actions",
        "dependabot", "sonarqubecloud", "sonarcloud", "gemini-code-assist", "greptile-apps", "sourcery-ai"}
SCRATCH = ("/tmp/", "/private/tmp/", "/private/var/", "/var/folders/", os.path.expanduser("~/.claude"))
HEADER = r"WAKE [a-z+-]+ · PR #\d+ @ [0-9a-f]{7}"
WRAPPED = re.compile(r'<reason-message [^>]*\bid="([^"]+)"[^>]*>\s*(' + HEADER + r".*?)(?:</reason-message>|$)", re.S)
BARE = re.compile(r"\s*(" + HEADER + r".*)", re.S)
THREAD = re.compile(r"thread: (\S+?):(\S+) (\S+): (.*?) ?(https://github\.com/\S+)(?: · latest (.*))?$")
NOTE = re.compile(r"(review|comment): (\S+): (.*?) ?(https://github\.com/\S+)$")
MORE = re.compile(r"thread: (\d+) more \(cos pr\)")
PR_URL = re.compile(r"https://github\.com/([^/\s]+/[^/\s]+)/pull/(\d+)")
PRIORITY = (re.compile(r"!\[(P\d) Badge"), re.compile(r"\*\*(Critical|High|Medium|Low)\*\*"),
            re.compile(r"^(critical|high|medium|low|nitpick)\b:", re.I))
PUSHED = re.compile(r"^\s*[+*]?\s*(?:[0-9a-f]{7,}\.\.\.?[0-9a-f]{7,}|\[new branch\])\s+\S+ -> (\S+)", re.M)
CD = re.compile(r"(?:^|[;&|(]\s*)cd\s+['\"]?([^\s'\";&|)]+)")
COMMITTED = re.compile(r"^\[[^\]\s]+(?: \(root-commit\))? [0-9a-f]{7,}\] ", re.M)
REPLIES = ("gh pr comment", "/replies", "addPullRequestReviewThreadReply", "addPullRequestReviewComment",
           "gh pr review")
REPLY_ID = re.compile(r"comments/(\d+)/replies")
FIXED = re.compile(r"\b(?:fixed|addressed|done|applied|changed|updated)\b[^.\n]{0,20}?\b(?:in|at|by|as)\s+`?"
                   r"[0-9a-f]{7,40}\b", re.I)
# The file a heredoc command writes: `cat > f <<EOF` or `cat <<EOF > f`.
HEREDOC_TO = re.compile(r">>?\s*['\"]?([^\s'\";|&<>]+)['\"]?\s*<<"
                        r"|<<-?\s*['\"]?\w+['\"]?\s*>>?\s*['\"]?([^\s'\";|&<>]+)")
SHELLS = {"bash", "sh", "zsh", "source", ".", "python", "python3", "python3.9", "python3.11", "python3.12",
          "python3.13", "uv", "bun", "node"}
RANK = {"changed": 2, "answered": 1, "nothing": 0, "shared": -1}


def epoch(at):
    return prstate.epoch(at) if isinstance(at, str) else None


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and isinstance(b.get("text"), str))
    return ""


def author_class(login):
    if login in CODEX:
        return "codex"
    return "other-bot" if login.endswith("[bot]") or login in BOTS else "human"


def priority(body):
    for p in PRIORITY:
        m = p.search(body)
        if m:
            return m[1] if m[1].startswith("P") else m[1].lower()
    return None


def parse(body):
    """The flags, PR number, sha7, items, hidden-thread count and PR repo of one WAKE packet."""
    lines = body.split("\n")
    hdr = actions.WAKE.match(lines[0])
    items, more = [], 0
    for line in lines[1:]:
        t, n, m = THREAD.match(line), NOTE.match(line), MORE.match(line)
        if m:
            more = int(m.group(1))
        elif t:
            items.append({"kind": "thread", "author": t[3], "path": t[1], "line": t[2], "body": t[4], "url": t[5],
                          "latest": t[6] or ""})
        elif line.strip() == "review: CHANGES_REQUESTED":
            items.append({"kind": "changes-requested", "author": "", "path": "", "line": "", "body": "", "url": "",
                          "latest": ""})
        elif n:
            items.append({"kind": n[1], "author": n[2], "path": "", "line": "", "body": n[3], "url": n[4],
                          "latest": ""})
    for i in items:
        i["author_class"] = author_class(i["author"]) if i["author"] else "human"
        i["priority"] = priority(i["body"])
    repo = PR_URL.search(body)
    return hdr[1].split("+"), int(hdr[2]), hdr[3], items, more, repo[1] if repo else ""


def transcripts(homes, since):
    found = {}
    for home in homes:
        for f in sorted(glob.glob(os.path.join(glob.escape(home), "projects", "*", "*.jsonl"))):
            try:
                if os.path.getmtime(f) >= since:
                    found.setdefault(os.path.realpath(f), f)
            except OSError:
                continue
    return list(found.values())


def calls_and_tools(recs):
    """The API calls ({message id: usage}, the larger output of a repeated id) and the tool uses, each with its
    result (is_error, text, the paths Claude Code saw a Bash command change), of the records."""
    calls, uses, results = {}, [], {}
    for r in recs:
        m = r.get("message") if isinstance(r.get("message"), dict) else {}
        if r.get("type") == "assistant":
            u = m.get("usage")
            if isinstance(u, dict) and isinstance(m.get("id"), str):
                u = {k: u[v] if isinstance(u.get(v), int) else 0 for k, v in cost.FIELDS.items()}
                old = calls.setdefault(m["id"], u)
                if u["output"] > old["output"]:
                    calls[m["id"]] = u
            for b in m.get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    uses.append((r.get("timestamp"), b, r.get("cwd") or ""))
        elif r.get("type") == "user" and isinstance(m.get("content"), list):
            tur = r.get("toolUseResult") if isinstance(r.get("toolUseResult"), dict) else {}
            edits = [f.get("filePath") for f in (tur.get("bashEditDiff") or {}).get("files") or []
                     if isinstance(f, dict) and isinstance(f.get("filePath"), str)]
            for b in m["content"]:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    results[b.get("tool_use_id")] = (bool(b.get("is_error")), text_of(b.get("content")), edits)
    return calls, [(at, b, results.get(b.get("id"), (False, "", [])), cwd) for at, b, cwd in uses]


def pushed(result):
    """The ref a push's own output names after its `To <remote>` line (a fetch's `From` lines are not one), else
    None."""
    m = PUSHED.search(("\n" + result).partition("\nTo ")[2])
    return m[1] if m else None


def runs(cmd):
    """The files a command runs as a script: `bash f`, `python3 f`, `source f` or `f` itself, per segment."""
    out = []
    for seg in actions.segments(cmd):
        w, _ = actions.words(seg)
        while w and (actions.ASSIGN.match(w[0]) or w[0] in actions.KEYWORDS):
            w = w[1:]
        if w and os.path.basename(w[0]) in SHELLS:
            w = [x for x in w[1:] if not x.startswith("-")]
        out += w[:1]
    return out


def did(tools, scripts, home=None):
    """What the tool uses did, a failed one counting nothing, and whether a push followed an edit or a commit. A
    script a command runs (a file a Write or a heredoc made) counts as its command text. With home, the (cwd,
    branch) of the wake's receipt, a push counts only if it names that branch, or names none and ran in that cwd."""
    out = {"pushed": False, "pushed_at": None, "pushed_later_at": None, "edited": False, "edited_paths": [],
           "committed": False, "replied": False, "resolved": False, "acked": False, "ack_text": "", "fixed_ids": []}
    changed = change = False
    for at, b, (err, result, bash_edits), cwd in tools:
        if err:
            continue
        inp = b.get("input") if isinstance(b.get("input"), dict) else {}
        cmd = inp.get("command") if b.get("name") == "Bash" and isinstance(inp.get("command"), str) else ""
        paths = [inp.get("file_path") or inp.get("notebook_path")] if b.get("name") in actions.EDITS else []
        paths = [p for p in paths + bash_edits
                 if isinstance(p, str) and not p.startswith(SCRATCH) and "/.cos/" not in p]
        ran = cmd + "".join("\n" + scripts[f] for f in runs(cmd) if f in scripts)
        labels = actions.tool_labels({"name": "Bash", "input": {"command": ran}}) if cmd else []
        committed = "git:commit" in labels or bool(COMMITTED.search(result))
        ref = pushed(result)
        push = bool(ref) or ("git:push" in labels and not any(
            x in result for x in ("Everything up-to-date", "rejected", "fatal:", "error:")))
        if push and home:
            push = ref == home[1] if ref else cwd == home[0] and all(c == home[0] for c in CD.findall(cmd))
        out["edited_paths"] += [p for p in dict.fromkeys(paths) if p not in out["edited_paths"]]
        out["edited"] |= bool(paths)
        out["committed"] |= committed
        changed |= out["edited"] or committed
        if push:
            out["pushed_at"] = out["pushed_at"] or at
            out["pushed"], change = True, change or changed
        out["replied"] |= "gh:pr-comment" in labels or any(x in ran for x in REPLIES)
        out["resolved"] |= "resolveReviewThread" in ran
        parts = REPLY_ID.split(ran)
        out["fixed_ids"] += [c for c, said in zip(parts[1::2], parts[2::2]) if FIXED.search(said[:600])
                             and c not in out["fixed_ids"]]
        for seg in actions.segments(cmd):
            w, _ = actions.words(seg)
            if w[:2] == ["cos", "ack"]:
                out["acked"] = True
                text = [x for x in w[2:] if not x.startswith(("--", "https://"))]
                out["ack_text"] = text[0] if text else out["ack_text"]
    return out, change


def settled(d, change):
    """The session has answered its wake (an ack, a reply, a resolve or a push) and holds no unpushed edit or commit,
    so a peer prompt now starts other work."""
    answered = d["acked"] or d["replied"] or d["resolved"] or d["pushed"]
    return answered and (change or not (d["edited"] or d["committed"]))


def item_labels(items, d, wake):
    """A thread is changed when its wake is and the window edited its path or a reply to it says fixed in a sha;
    another item takes its wake's label when the wake has no thread, else shared."""
    threads = [i for i in items if i["kind"] == "thread"]
    out = []
    for i in items:
        if i["kind"] == "thread":
            ref = i["url"].rpartition("#discussion_r")[2]
            hit = ref in d["fixed_ids"] or any(p == i["path"] or p.endswith("/" + i["path"])
                                               for p in d["edited_paths"])
            out.append("changed" if hit and wake == "change" else "answered" if wake != "nothing" else "nothing")
        else:
            out.append("shared" if threads else {"change": "changed", "answer": "answered"}.get(wake, "nothing"))
    return out


def ids_of(text, r):
    """The (message id, packet) of each WAKE a prompt holds: each wrapped one, else the prompt itself if it is one."""
    found = [(m[1], m[2].strip()) for m in WRAPPED.finditer(text)]
    bare = BARE.match(text) if not found else None
    return found or ([("prompt:" + str(r.get("uuid")), bare[1].strip())] if bare else [])


def wakes_in(path):
    """Each WAKE receipt in one main-chain transcript, with its window and the earliest record of its message id."""
    recs = [r for _, r in actions.numbered(path) if r.get("isSidechain") is not True]
    subs = [r for f in actions.session_files(path)[1:] for _, r in actions.numbered(f)]
    enqueued, prompts, scripts, now = {}, [], {}, []
    for i, r in enumerate(recs):
        now.append(max(epoch(r.get("timestamp")) or 0, now[-1] if now else 0))
        if r.get("type") == "queue-operation" and isinstance(r.get("content"), str):
            for m in WRAPPED.finditer(r["content"]):
                enqueued[m[1]] = min(enqueued.get(m[1], r["timestamp"]), r["timestamp"], key=epoch)
        p = actions.prompt(r)
        if p:
            prompts.append((i, r, p))
        m = r.get("message") if r.get("type") == "assistant" and isinstance(r.get("message"), dict) else {}
        for b in m.get("content") or []:
            inp = b.get("input") if isinstance(b, dict) and isinstance(b.get("input"), dict) else {}
            if b.get("name") == "Write" and isinstance(inp.get("file_path"), str):
                scripts[inp["file_path"]] = str(inp.get("content") or "")
            elif b.get("name") == "Bash" and "<<" in str(inp.get("command")):
                scripts.update((f, inp["command"]) for pair in HEREDOC_TO.findall(inp["command"]) for f in pair if f)

    def tools_between(lo, hi, start, finish):
        calls, tools = calls_and_tools(recs[lo:hi])
        sub_calls, sub_tools = calls_and_tools([x for x in subs if start <= (epoch(x.get("timestamp")) or 0) and (
            finish is None or (epoch(x.get("timestamp")) or 0) < finish)])
        return {**calls, **sub_calls}, sorted(tools + sub_tools, key=lambda x: epoch(x[0]) or 0)

    def at(k):
        """The time at record k: the latest timestamp up to it (some records carry none), the last one past the end."""
        t = now[min(k, len(recs) - 1)]
        return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

    out = []
    for n, (i, r, (text, _)) in enumerate(prompts):
        for mid, body in ids_of(text, r):
            flags, number, sha7, items, more, repo = parse(body)
            start = now[i]  # a queued prompt's record carries its enqueue time; the session reads it now
            end, stop, cos_stop = "eof", len(recs), None
            for j, r2, (t2, k2) in prompts[n + 1:]:
                if mid in [x for x, _ in ids_of(t2, r2)]:
                    continue  # one delivery shown twice
                what = actions.classify(t2, k2, number)
                if what != "notice" and cos_stop is None:
                    cos_stop = j
                if what == "end" and k2 == "peer" and settled(*did(tools_between(i + 1, j, start, now[j])[1],
                                                                    scripts)):
                    end, stop = "peer", j
                    break
                if what in ("same", "other") or what == "end" and k2 != "peer":
                    end, stop = {"same": "next-wake", "other": "other-wake", "end": "prompt"}[what], j
                    break
            cap = next((k for k in range(i + 1, stop) if now[k] > start + HORIZON), None)
            if cap is not None:
                end, stop = "cap", cap
            cos_stop = min(stop, cos_stop if cos_stop is not None else stop)
            calls, _ = tools_between(i + 1, cos_stop, start, now[cos_stop] if cos_stop < len(recs) else None)
            _, tools = tools_between(i + 1, stop, start, now[stop] if stop < len(recs) else None)
            d, change = did(tools, scripts)
            if not change and (d["edited"] or d["committed"]):
                later = [k for k in range(stop, len(recs)) if now[k] <= start + HORIZON]
                if later:
                    late, _ = did(tools_between(stop, later[-1] + 1, now[stop], start + HORIZON)[1], scripts,
                                  (r.get("cwd") or "", r.get("gitBranch") or ""))
                    d["pushed_later_at"], change = late["pushed_at"], late["pushed"]
                    d["fixed_ids"] += [x for x in late["fixed_ids"] if x not in d["fixed_ids"]]
            wake = "change" if change else "answer" if d["replied"] or d["resolved"] or d["acked"] else "nothing"
            units = round(sum(w * u[k] for u in calls.values() for k, w in cost.WEIGHTS.items()), 2)
            out.append({"id": mid, "conv": "claude-code:" + os.path.basename(path)[:-6],
                        "at": min(enqueued.get(mid, r["timestamp"]), r["timestamp"], key=epoch),
                        "start_at": at(i), "repo": repo, "pr": number, "sha7": sha7, "flags": flags,
                        "mixed": bool(MIXED_FLAGS & set(flags)), "branch": r.get("gitBranch") or "",
                        "cwd": r.get("cwd") or "", "more_threads": more, "items": items,
                        "window": {"end_at": at(stop), "end": end, "cos_end_at": at(cos_stop), "units": units,
                                   "calls": len(calls)},
                        "did": d, "label": wake, "item_labels": item_labels(items, d, wake)})
    return out


def rebuild(homes, since, out):
    rows = {}
    for path in transcripts(homes, since):
        for w in wakes_in(path):
            old = rows.get(w["id"])
            w["at"] = min(w["at"], old["at"] if old else w["at"], key=epoch)
            if old is None or w["window"]["calls"] > old["window"]["calls"]:
                rows[w["id"]] = w
            else:
                old["at"] = w["at"]
    kept = sorted((w for w in rows.values() if REVIEW_FLAGS & set(w["flags"]) and (epoch(w["at"]) or 0) >= since),
                  key=lambda w: (epoch(w["at"]), w["id"]))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w") as fh:
        for w in kept:
            fh.write(json.dumps(w, sort_keys=True, ensure_ascii=False) + "\n")
    print(f"wrote {len(kept)} review wakes of {len(rows)} wakes to {out}")


def key(w):
    return (w["repo"], w["pr"], w["sha7"], "+".join(w["flags"]),
            tuple(sorted((i["kind"], i["url"], i["latest"]) for i in w["items"])))


def history(rows):
    """Per wake id: its delivery count for its key so far, and whether an earlier delivery of the key, or of each
    of its items on the same PR, was answered or changed."""
    keys, items, out = defaultdict(list), defaultdict(list), {}
    for w in rows:
        k = key(w)
        prior = keys[k]
        seen = [items[(w["repo"], w["pr"], i["kind"], i["url"], i["latest"])] for i in w["items"]]
        out[w["id"]] = {"nth": len(prior) + 1, "key_answered": any(p != "nothing" for p in prior),
                        "items_answered": bool(seen) and all(any(x != "nothing" for x in s) for s in seen)}
        prior.append(w["label"])
        for i in w["items"]:
            items[(w["repo"], w["pr"], i["kind"], i["url"], i["latest"])].append(w["label"])
    return out


def only(w, test):
    return bool(w["items"]) and not w["mixed"] and not w["more_threads"] and all(test(i) for i in w["items"])


def bot_body(i):
    return i["kind"] == "review" and i["author_class"] != "human"


def low_risk(i):
    """A bot review body that is a Codex receipt or no-issues note, or a corgea-security risk 1 or 2 of 5."""
    return bot_body(i) and bool(re.match(r"<!-- codex-review-receipt|Didn't find any major issues"
                                         r"|Automated review risk: [12]/5\b", i["body"]))


def p3_or_summary(i):
    return i["author_class"] == "codex" and (i["kind"] == "review" or i["kind"] == "thread" and i["priority"] == "P3")


# Every rule leaves a mixed wake (ci-failed or conflict too) and one with hidden threads ("N more") unskipped.
RULES = [
    ("review-bodies-only", "every item is a review body (no thread, comment or CHANGES_REQUESTED)",
     lambda w, h: only(w, lambda i: i["kind"] == "review")),
    ("bot-review-bodies-only", "every item is a review body by a codex or other-bot author",
     lambda w, h: only(w, bot_body)),
    ("low-risk-bot-summary", "every item is a bot review body whose first line is a Codex receipt "
     "(<!-- codex-review-receipt), Codex's \"Didn't find any major issues\", or \"Automated review risk: 1/5\" or 2/5",
     lambda w, h: only(w, low_risk)),
    ("codex-p3-or-summary", "every item is a codex P3 thread or a codex review body",
     lambda w, h: only(w, p3_or_summary)),
    ("other-bot-only", "every item is by an other-bot author (corgea, corgea-security, cursor, a [bot] login)",
     lambda w, h: only(w, lambda i: i["author_class"] == "other-bot")),
    ("corgea-medium-only", "every item is a corgea thread of priority medium",
     lambda w, h: only(w, lambda i: i["author"] == "corgea" and i["kind"] == "thread" and i["priority"] == "medium")),
    ("nitpick-only", "every thread is a nitpick and every other item a bot review body",
     lambda w, h: only(w, lambda i: i["priority"] == "nitpick" or bot_body(i))),
    ("redelivered-key-answered", "an earlier delivery of the same key (repo, PR, sha7, flags, each item's kind, url "
     "and latest reply) was labelled change or answer",
     lambda w, h: only(w, lambda i: True) and h["key_answered"]),
    ("items-seen-answered", "every item (kind, url, latest reply) was in an earlier wake on the same PR labelled change "
     "or answer", lambda w, h: only(w, lambda i: True) and h["items_answered"]),
    ("low-risk-or-redelivered", "low-risk-bot-summary or redelivered-key-answered",
     lambda w, h: only(w, low_risk) or only(w, lambda i: True) and h["key_answered"]),
]


def batched(w, rows, skipped):
    """The first later wake on w's PR within a day, unskipped, that brings a thread or review w did not hold (so
    w's own replies did not cause it), on w's head too when w changed code (a later head may be w's own push)."""
    urls = {i["url"] for i in w["items"]}
    for x in rows:
        if x["repo"] == w["repo"] and x["pr"] == w["pr"] and x["id"] not in skipped \
                and 0 < epoch(x["at"]) - epoch(w["at"]) <= 86400 and (w["label"] != "change" or x["sha7"] == w["sha7"]) \
                and any(i["kind"] in ("thread", "review") and i["url"] not in urls for i in x["items"]):
            return x
    return None


def spread(xs):
    xs = sorted(xs)
    return (statistics.median(xs), xs[math.ceil(0.9 * len(xs)) - 1]) if xs else (None, None)


def fmt(x):
    return "-" if x is None else f"{x:,.0f}"


def item_class(i):
    a = i["author_class"]
    if i["kind"] == "changes-requested":
        return "changes-requested"
    if a == "codex":
        return f"codex {i['kind']}" + (f" {i['priority']}" if i["kind"] == "thread" else "")
    if a == "human":
        return f"human {i['kind']}"
    return f"{i['author']} {i['kind']}" + (f" {i['priority']}" if i["priority"] and i["kind"] == "thread" else "")


def span_days(rows, lo=None, hi=None):
    ts = [epoch(w["at"]) for w in rows]
    if not ts:
        return 0
    return ((hi or max(ts)) - (lo or min(ts))) / 86400


def score(rows, set_name, split, github=None):
    cut = epoch(split)
    hist = history(rows)
    chosen = [w for w in rows if set_name == "all" or (epoch(w["at"]) < cut) == (set_name == "train")]
    days = span_days(chosen, lo=cut if set_name == "held-out" else None, hi=cut if set_name == "train" else None)
    p = print
    p(f"set {set_name}: {len(chosen)} review wakes, {days:.2f} days "
      f"({min(w['at'] for w in chosen) if chosen else '-'} .. {max(w['at'] for w in chosen) if chosen else '-'})")
    p("by flags: " + ", ".join(f"{k} {v}" for k, v in Counter("+".join(w["flags"]) for w in chosen).most_common()))
    p("by repo: " + ", ".join(f"{k} {v}" for k, v in Counter(w["repo"] for w in chosen).most_common()))
    for mixed in (False, True):
        part = [w for w in chosen if w["mixed"] == mixed]
        u = spread([w["window"]["units"] for w in part])
        p(f"{'mixed' if mixed else 'review-only'}: {len(part)} wakes, labels "
          + ", ".join(f"{k} {v}" for k, v in Counter(w["label"] for w in part).most_common())
          + f"; units median {fmt(u[0])} p90 {fmt(u[1])} sum {fmt(sum(w['window']['units'] for w in part))}")
    heads = Counter((w["repo"], w["pr"], w["sha7"]) for w in chosen)
    keys = Counter(key(w) for w in chosen)
    again = [w for w in chosen if hist[w["id"]]["nth"] > 1]
    p(f"heads: {len(heads)}, wakes per head median {spread(list(heads.values()))[0]} "
      f"max {max(heads.values(), default=0)}; keys delivered more than once: {sum(1 for v in keys.values() if v > 1)}, "
      f"extra deliveries {len(again)} ({fmt(sum(w['window']['units'] for w in again))} units)")
    p("redeliveries by label: " + ", ".join(f"{k} {v}" for k, v in Counter(w["label"] for w in again).most_common()))
    p("")
    p("Base rates per item class (unique items by url, best label across deliveries; units of the wakes holding it):")
    p("| class | items | occurrences | changed | answered | nothing | shared | wakes | units median | units p90 |")
    p("|---|---|---|---|---|---|---|---|---|---|")
    best, occ, wakes = {}, Counter(), defaultdict(dict)
    for w in chosen:
        for i, lab in zip(w["items"], w["item_labels"]):
            c, u = item_class(i), (i["url"] or w["id"]) + i["kind"]
            occ[c] += 1
            wakes[c][w["id"]] = w["window"]["units"]
            old = best.get((c, u))
            best[(c, u)] = lab if old is None or RANK[lab] > RANK[old] else old
    for c in sorted(occ, key=lambda c: -occ[c]):
        labs = Counter(v for (cc, _), v in best.items() if cc == c)
        n = sum(labs.values())
        u = spread(list(wakes[c].values()))
        p(f"| {c} | {n} | {occ[c]} | " + " | ".join(f"{labs[x]} ({labs[x] / n:.0%})" for x in
                                                   ("changed", "answered", "nothing", "shared"))
          + f" | {len(wakes[c])} | {fmt(u[0])} | {fmt(u[1])} |")
    p("")
    p(f"Rules on {set_name} (per week = x 7 / {days:.2f} days; batch = skipped wakes whose items a later unskipped "
      "wake on the PR would carry, see batched()" + ("; GitHub = skipped wakes not labelled change whose PR got a "
                                                      "commit dated in the window" if github else "") + "):")
    p("| rule | skipped | wrong skips (change) | changed items skipped |" + (" GitHub |" if github else "")
      + " answer | nothing | units saved | per week | batch: wakes | batch: change | batch: units | batch: delay median |")
    p("|---|---|---|---|" + ("---|" if github else "") + "---|---|---|---|---|---|---|---|")
    for name, _, rule in RULES:
        skip = [w for w in chosen if rule(w, hist[w["id"]])]
        ids = {w["id"] for w in skip}
        labs = Counter(w["label"] for w in skip)
        changed = sum(lab == "changed" for w in skip for lab in w["item_labels"])
        saved = sum(w["window"]["units"] for w in skip)
        later = [(w, x) for w in skip for x in [batched(w, rows, ids)] if x]
        delay = spread([(epoch(x["at"]) - epoch(w["at"])) / 60 for w, x in later])[0]
        gh = f" {sum(1 for w in skip if w['label'] != 'change' and github.get(w['id']))} |" if github else ""
        p(f"| {name} | {len(skip)} | {labs['change']} | {changed} |{gh} {labs['answer']} | {labs['nothing']} "
          f"| {fmt(saved)} | {fmt(saved * 7 / days) if days else '-'} | {len(later)} "
          f"| {sum(w['label'] == 'change' for w, _ in later)} | {fmt(sum(w['window']['units'] for w, _ in later))} "
          f"| {'-' if delay is None else f'{delay:.0f} min'} |")


def main(argv):
    ap = argparse.ArgumentParser(prog="wake_triage.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    rb = sub.add_parser("rebuild")
    rb.add_argument("--since", default="2026-11-19")
    rb.add_argument("--home", action="append")
    rb.add_argument("--out", default=OUT)
    sc = sub.add_parser("score")
    sc.add_argument("--in", dest="inp", default=OUT)
    sc.add_argument("--split", default=SPLIT)
    sc.add_argument("--set", default="train", choices=("train", "held-out", "all"))
    sc.add_argument("--github", help="validation-all.json: per wake id, the PR commits dated in its window")
    sc.add_argument("--rules", action="store_true", help="print each rule's definition and exit")
    a = ap.parse_args(argv)
    if a.cmd == "rebuild":
        since = datetime.strptime(a.since, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
        rebuild(a.home or actions.homes(), since, a.out)
    else:
        if a.rules:
            for name, text, _ in RULES:
                print(f"- `{name}`: not mixed, no hidden threads; {text}.")
            return 0
        with open(a.inp) as fh:
            rows = [json.loads(line) for line in fh if line.strip()]
        github = None
        if a.github:
            with open(a.github) as fh:
                github = {o["id"]: o["commits_in_window"] for o in json.load(fh)}
        score(rows, a.set, a.split, github)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
