#!/usr/bin/env python3
"""Read-only probe: find cos lead/chief history on Codex, poteto-sol or Antigravity.

Reads ~/.local/state/cos/*/events.jsonl and chief.json, and ~/.codex/sessions/**.jsonl.
Writes nothing. Prints no account ids, tokens or auth data.
"""
import collections
import glob
import json
import os
import re
import sys

STATE = os.path.expanduser("~/.local/state/cos")
CODEX = os.path.expanduser("~/.codex/sessions")
MARK = re.compile(r"codex|gpt-|poteto-sol|antigravity|\bagy\b", re.I)
FAIL = re.compile(r"error|fail|refus|could not|cannot|can't|broken|stuck|hook|wake|revive|died|crash|timeout", re.I)


def section(title):
    print("\n==== " + title + " ====")


def fold(path):
    tasks = collections.OrderedDict()
    for line in open(path):
        e = json.loads(line)
        t = e.get("task")
        if not t:
            continue
        d = tasks.setdefault(t, {"fields": {}, "says": [], "first": e["at"], "last": e["at"], "title": None, "kind": None})
        d["last"] = e["at"]
        if e["kind"] == "new":
            d["title"] = e.get("title")
            d["lead"] = e.get("lead")
        if e["kind"] == "set":
            d["fields"].update(e.get("fields") or {})
            if "state" in (e.get("fields") or {}):
                d["state_at"] = e["at"]
        if e["kind"] in ("say", "ask"):
            d["says"].append((e["at"], e.get("actor"), e.get("text") or ""))
    return tasks


def classify(f):
    h = f.get("harness") or ""
    conv = f.get("lead_conversation") or ""
    prof = (f.get("profile") or "") + "|" + (f.get("lead_profile") or "")
    tags = []
    if h.startswith("codex:") or conv.startswith("codex:") or "gpt-" in h:
        tags.append("codex")
    if "poteto-sol" in prof:
        tags.append("poteto-sol")
    if h.startswith(("agy", "antigravity")) or conv.startswith(("antigravity:", "agy:")):
        tags.append("agy")
    return tags


def ledgers():
    section("ledgers")
    hist = collections.Counter()
    convs = collections.Counter()
    found = []
    mention = []
    for path in sorted(glob.glob(os.path.join(STATE, "*/events.jsonl"))):
        name = path.split("/")[-2]
        tasks = fold(path)
        leads = {t: d for t, d in tasks.items() if d["fields"].get("lead_conversation") or d["fields"].get("harness")}
        print(f"{name}: {sum(1 for _ in open(path))} events, {len(tasks)} tasks, {len(leads)} with a lead; "
              f"first {next(iter(tasks.values()))['first'] if tasks else '-'}")
        for t, d in leads.items():
            f = d["fields"]
            hist[f.get("harness") or "(no harness field)"] += 1
            convs[(f.get("lead_conversation") or "(none)").split(":")[0]] += 1
            tags = classify(f)
            if tags:
                found.append((name, t, tags, d))
            elif any(MARK.search(s[2]) for s in d["says"]) or MARK.search(d["title"] or ""):
                mention.append((name, t, f.get("harness"), f.get("state"), f.get("pr"), d["title"]))
    section("harness field over every lead task (all ledgers)")
    for k, v in hist.most_common():
        print(f"{v:4d}  {k}")
    section("lead_conversation prefix over every lead task")
    for k, v in convs.most_common():
        print(f"{v:4d}  {k}")
    section("lead tasks on codex / poteto-sol / agy (by harness, conversation or profile)")
    if not found:
        print("none")
    for name, t, tags, d in found:
        f = d["fields"]
        print(json.dumps({"ledger": name, "task": t, "tags": tags, "title": d["title"], "first": d["first"],
                          **{k: f.get(k) for k in ("harness", "profile", "lead_profile", "lead_conversation",
                                                   "state", "pr", "branch")}}))
        for at, actor, text in d["says"]:
            if FAIL.search(text):
                print(f"   {at} {actor}: {text[:240]}")
    section("Claude lead tasks whose title or say/ask text mentions codex/gpt-/poteto-sol/agy/antigravity")
    for row in mention:
        print(json.dumps(dict(zip(("ledger", "task", "harness", "state", "pr", "title"), row))))


def chiefs():
    section("chief.json per ledger (conv, config, cwd; procs config)")
    for path in sorted(glob.glob(os.path.join(STATE, "*/chief.json"))):
        d = json.load(open(path))
        procs = [{k: p.get(k) for k in ("start", "config", "session")} for p in d.get("procs") or []]
        print(path.split("/")[-2], json.dumps({k: d.get(k) for k in ("conv", "previous", "config", "cwd", "session")}),
              json.dumps(procs))
    section("chief-address.json: keys only (values not printed)")
    for path in sorted(glob.glob(os.path.join(STATE, "*/chief-address.json"))):
        try:
            print(path.split("/")[-2], sorted(json.load(open(path))))
        except Exception as e:  # noqa: BLE001
            print(path.split("/")[-2], "unreadable:", type(e).__name__)
    section("<ledger>/agy dirs (cos chief --harness agy writes one)")
    print([p for p in glob.glob(os.path.join(STATE, "*/agy"))] or "none")
    section("events.jsonl chief/driver lines naming a chief harness")
    for path in sorted(glob.glob(os.path.join(STATE, "*/events.jsonl"))):
        for line in open(path):
            if re.search(r"chief[^\"]{0,40}(codex|agy|antigravity)|(codex|agy|antigravity)[^\"]{0,40}chief", line, re.I):
                e = json.loads(line)
                print(path.split("/")[-2], e["at"], e.get("actor"), e["kind"], (e.get("text") or json.dumps(e.get("fields")))[:260])


def codex_sessions():
    section("codex sessions under ~/.codex/sessions that name a cos ledger brief or ledger env")
    brief = re.compile(r"\.local/state/cos/([^/\"\\]+)/briefs/([^\"\\\s]+?)\.md")
    rows = []
    for path in sorted(glob.glob(os.path.join(CODEX, "**/*.jsonl"), recursive=True)):
        text = open(path, errors="replace").read()
        hits = brief.findall(text)
        if not hits and "LEDGER_AS" not in text:
            continue
        meta, model, effort, tokens, first_user = {}, None, None, None, None
        for line in text.splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            p = e.get("payload") or {}
            if e.get("type") == "session_meta":
                meta = {k: p.get(k) for k in ("id", "timestamp", "cwd", "originator", "source", "thread_source", "cli_version")}
                meta["branch"] = (p.get("git") or {}).get("branch")
            elif e.get("type") == "turn_context":
                model = p.get("model") or model
                effort = p.get("effort") or p.get("reasoning_effort") or effort
            elif e.get("type") == "event_msg" and p.get("type") == "token_count" and p.get("info"):
                tokens = (p["info"].get("total_token_usage") or {}).get("total_tokens", tokens)
            elif first_user is None and e.get("type") == "response_item" and p.get("role") == "user":
                c = p.get("content") or []
                s = " ".join(x.get("text", "") for x in c if isinstance(x, dict))
                if not s.lstrip().startswith(("<environment_context", "<user_instructions", "# AGENTS.md", "<permissions")):
                    first_user = s.strip().replace("\n", " ")[:200]
        briefs = sorted({f"{a}/{b}" for a, b in hits})
        rows.append({**meta, "model": model, "effort": effort, "total_tokens": tokens,
                     "briefs": briefs[:6], "n_briefs": len(briefs), "first_user": first_user})
    for r in sorted(rows, key=lambda r: r.get("timestamp") or ""):
        print(json.dumps(r))
    print(f"total: {len(rows)}")
    section("codex sessions grouped by cwd (worktree) and kickoff opening; total_tokens summed")
    groups = collections.defaultdict(lambda: [0, 0, collections.Counter()])
    for r in rows:
        key = ((r.get("cwd") or "").split("/.worktrees/")[-1][:60], (r.get("first_user") or "")[:50])
        g = groups[key]
        g[0] += 1
        g[1] += r.get("total_tokens") or 0
        g[2][f"{r.get('model')}:{r.get('effort')}"] += 1
    for (cwd, fu), (n, tok, models) in sorted(groups.items()):
        print(f"{n:3d} sessions {tok:>11,} tokens  {cwd!r}  {fu!r}  {dict(models)}")
    kick = [r for r in rows if re.match(r"\s*#\s*\S+\s+New work in", r.get("first_user") or "")]
    print(f"\nsessions whose first user message is a cos lead kickoff ('# <task> New work in'): {len(kick)}")


def harness_notes():
    section("say/ask lines from the harness-support leads (scratch Codex/agy chiefs and probes)")
    keep = ("cos-agy-chief", "rex-agents-agy-driver", "cos-harness-parity", "rex-agents-codex-config", "cos-two-chiefs",
            "cos-harness-fixes", "cos-doorbell-flake", "cos-side-pane", "cos-request-tracking", "cos-human-queue")
    path = os.path.join(STATE, "cos-cos/events.jsonl")
    for line in open(path):
        e = json.loads(line)
        text = e.get("text") or ""
        who = e.get("task") or e.get("actor")
        if (who in keep or e.get("actor") in keep) and e["kind"] in ("say", "ask", "answer") and MARK.search(text):
            print(f"{e['at']} {e.get('actor')} {e['kind']}: {text[:700]}")


def agy_conversations():
    section("agy (Antigravity CLI) conversations: conversation_summaries.db, opened read-only/immutable")
    import sqlite3
    db = os.path.expanduser("~/.gemini/antigravity-cli/conversation_summaries.db")
    con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
    q = ("select conversation_id, last_modified_time, step_count, status, agent_name, killed, "
         "workspace_uris, substr(replace(title, char(10), ' '), 1, 90), substr(replace(preview, char(10), ' '), 1, 160) "
         "from conversation_summaries where nesting_depth = 0 order by last_modified_time")
    n = 0
    for row in con.execute(q):
        n += 1
        print(json.dumps(dict(zip(("id", "modified", "steps", "status", "agent", "killed", "workspaces", "title", "preview"), row))))
    print(f"total top-level: {n}")


if __name__ == "__main__":
    for step in (sys.argv[1:] or ["ledgers", "chiefs", "harness_notes", "codex_sessions", "agy_conversations"]):
        globals()[step]()
