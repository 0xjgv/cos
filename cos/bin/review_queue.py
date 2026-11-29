#!/usr/bin/env python3
"""cos queue and cos decide: one ranked queue of what needs the human, and each decision on it
recorded as a ledger event the learning loop (cos retro, cos distill) reads.

  cos queue [--json]                                  print the queue
  cos queue --serve [--port N]                        serve it as a local page for batch review
  cos decide <id> approve|reject|note [--reason <text>]

The queue reads every ledger cos board --all walks (beside $LEDGER_DIR, else under
${COS_STATE:-${XDG_STATE_HOME:-~/.local/state}/cos}): each one's board and inbox, the leads' terminals
from Herdr or Rex, and in one admin SQL query to Restate (COS_RESTATE_ADMIN), each task's PR as its PR object
last read it (PR.last), and the cos watch PRs' PR objects. When
Restate does not answer, the ready, stalled and cos watch items are left out and the exit is 1.
No gh call and no write. Ranked:
  1. prompt   a lead whose terminal reports it is blocked on input, oldest first
  2. ask      an inbox item open for the human, oldest first
  3. ready    a PR ready to merge (approved or no review required, checks green, mergeable,
              nothing open), oldest head first; one held by its after field is not listed; a cos watch
              PR is listed while its PR object reads it ready and a cos watch subscriber has not
              declined it, as watch:ready:<o/r#n>
  4. stalled  an open PR, not ready, nothing for its lead to fix, no GitHub activity for
              $COS_STALLED_MIN minutes (120), oldest activity first
An item's id is <ledger>:<kind>:<task or #n>; it stands while the item does.
An ask carries its options and its whole text; on the page each option is a button (or its number
key) that approves the ask with that option's id as the reason.
An item whose task has a PR carries its last read's diff summary (+/- lines, files, most-changed files)
and the PR's status: ok (ready to merge), pending (checks or review not done), issues (a flag set or
checks failed), merged or closed.

cos decide appends one decision event to the item's ledger (ledger decide, as human: kind, id,
verdict, reason, the PR head sha, time), then acts:
  ask              approve or reject answers its inbox item with the verdict and reason
  ready            approve merges the PR first, as the repo owner's gh account with the repo's
                   default merge method and only at the head the item shows (--match-head-commit),
                   and records nothing when the merge fails; a page decision whose head moved since
                   the page showed it records nothing
  stalled          approve prints the PR to merge on GitHub
  watch:ready      approve merges as above; every verdict goes to the PR object's decide handler
                   (PR.decide, once per head: approve or reject, and each distinct note), which sends a
                   reject's reason to its owner, else the next active subscriber (none reached: exit 1)
  ready, stalled   reject sends the
                   reason to the task's lead (its live session, else
                   reopened with it; a lead it cannot reach gets an inbox item and cos decide
                   exits 1, so you tell it). One approve or reject per item and head: either
                   leaves the queue until the PR's head moves
  prompt           records only and prints the pane; it never answers a prompt
  note             records only, on any kind
An id not in the queue now (unknown, or no longer waiting) is refused and nothing is written.
reject and note need --reason. Only the human decides: cos decide, and the page's writes, refuse
inside an agent (LEDGER_AS, CLAUDECODE or CODEX_THREAD_ID set) and write nothing;
cos queue reads for anyone.

--serve serves the same queue on 127.0.0.1 (port N, default any free one) with approve, reject
and note, through the same code as cos decide, and a board of every open task beside it: needs you
(the queue), lead working (a flag set, or no PR yet), waiting (CI, review, a dependency, a held
merge) and done (merged or closed in the last 24h). Every request needs the token printed in its
URL and a Host of 127.0.0.1:<port> or localhost:<port>; a decision also needs a matching Origin
and a JSON body. Anything else gets 403.

Runs under the system python3 (3.9); stdlib only.
"""

import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import shlex
import sys
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import board
import effects
import herdr
import ingress
import prstate
from effects import read_json, run
from identities import herdr_route, owner_hash, worker_conversation

RANK = {"prompt": 1, "ask": 2, "ready": 3, "stalled": 4}
VERDICTS = ("approve", "reject", "note")
WATCH = "watch"
AGENT_MARKERS = (("LEDGER_AS", "a lead"), ("CLAUDECODE", "a Claude Code session"),
                 ("CODEX_THREAD_ID", "a Codex session"))
REJECTED = ("cos decide: the human rejected your PR {pr} @ {sha}: {reason}\n"
            "Treat it as a review that requested changes: fix what it names, record the correction "
            '(ledger say "$LEDGER_AS" "lesson: ..."), push once, then end your turn.')


def lead_pane(t, live, reads, env=None):
    """(the panes t's owner runs for its lead, their status records when there is one pane, else None)."""
    _, mine = effects.lead_panes(t, live)
    if len(mine) != 1:
        return mine, None
    if mine[0]["block"] not in reads:
        reads[mine[0]["block"]] = effects.pane_records(mine[0], env)
    return mine, reads[mine[0]["block"]]


def herdr_state(ledger, task, reads):
    key = (ledger, task["id"], task["fields"].get("lead_launch"))
    if key not in reads:
        reads[key] = effects.herdr_lead(ledger, task)
    return reads[key]


def reach(ledger, t, text, key, live):
    owner = (t.get("fields") or {}).get("owner") or ""
    where = "unread"
    if (t.get("fields") or {}).get("runner") == "hc":
        where, _ = effects.herdr_lead(ledger, t)
        if where == "live":
            reply = herdr.deliver_hc(dict(herdr_route(t), id=key, packet=text))
            if reply["result"] == "delivered":
                return True, "sent to its Herdr terminal"
    elif live is not None and owner_hash(owner) is not None:
        named, mine = effects.lead_panes(t, live)
        if len(mine) <= 1 and not (named and not mine):
            where = "live" if mine else "gone"
            if where == "live":
                conv = worker_conversation(owner, t.get("lead") or t["id"])
                to = effects.conversation_address(conv) if conv else None
                if isinstance(to, str) and to and run(effects.REASON, "send", to, text)[0]:
                    return True, "sent to its session"
    if where == "gone" and effects.resume_lead(ledger, t, text):
        return True, "reopened with it"
    n = effects.ask(t["id"], text, t.get("lead") or t["id"], key)
    return False, "no inbox item either" if n is None else f"left as inbox item #{n}, which it reads only when told"


def ledger_items(ledger, found, live, reads, objects, claimed, problems):
    """The ledger's queue items; claimed, when given, gains the PR of each open task, so its cos watch item
    does not bypass the task's after hold and decisions."""
    env = dict(os.environ, LEDGER_DIR=ledger)
    inbox = read_json(lambda d: isinstance(d, list), "ledger", "inbox", "--all", "--json", env=env)
    if inbox is None:
        return None
    name, items = Path(ledger).name, []
    prs = board.reads(objects or {}, found["tasks"])
    tasks = {t.get("id"): t for t in found["tasks"]}

    def add(kind, ref, t, at, ask, **extra):
        t = t or {}
        url = (t.get("fields") or {}).get("pr") or ""
        s = matched(prs.get(t.get("id")), url)
        items.append({"id": f"{name}:{kind}:{ref}", "ledger": name, "dir": ledger, "kind": kind,
                      "task": t.get("id"), "lead": t.get("lead") or t.get("id"), "at": at or "",
                      "pr": url, "ask": prstate.one_line(ask), "sha": "", "diff": s.get("diff"),
                      "status": pr_status(s), "t": t, **extra})

    for t, after, _, _ in effects.open_rows(found):
        try:
            f = t.get("fields") or {}
            if url_key := prstate.pr_key(f.get("pr")):
                claimed.add(url_key)
            if f.get("runner") == "hc":
                where, terminal = herdr_state(ledger, t, reads)
                if where in ("conflict", "unknown"):
                    problems.append(f"{name}/{t['id']}: Herdr terminal is {where}")
                if where == "live":
                    state, message = effects.herdr_activity(terminal)
                    if state == "waiting_input":
                        ms = terminal.get("status_ms")
                        at = datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat() if isinstance(ms, int) else ""
                        add("prompt", t["id"], t, at, f"prompt: {message or '-'}",
                            terminal=terminal["routed_address"])
            elif live is not None:
                mine, records = lead_pane(t, live, reads, env)
                if records is not None and effects.classify(records, time.time()) == "waiting_input":
                    r = effects.root(records)
                    add("prompt", t["id"], t, r.get("updated_at"), f"prompt: {r.get('msg') or '-'}",
                        session=mine[0]["session"], block=mine[0]["block"])
            url, s = f.get("pr") or "", prs.get(t["id"]) or {}
            if not url or s.get("read_failed") or not s.get("sha") or s.get("task_url", url) != url \
                    or s.get("state") != "OPEN":
                continue
            line = f"#{s['number']} {s['title']} (review {s['review']}, checks {s['checks']['rollup']})"
            if decided(t["id"], s["sha"], env):
                continue
            updated = prstate.epoch(s.get("updated_at") or "")
            if s.get("ready"):
                if after == "-":
                    add("ready", t["id"], t, s.get("committed_at") or s.get("updated_at"), f"merge {line}",
                        sha=s["sha"])
            elif not s.get("flags") and updated is not None and time.time() - updated >= effects.STALLED_S:
                add("stalled", t["id"], t, s.get("updated_at"), f"no GitHub activity: {line}", sha=s["sha"])
        except (KeyError, TypeError, AttributeError) as exc:
            print(f"cos queue: {name} {t.get('id')}: skipped, bad data: {exc!r}", file=sys.stderr)
    for i in inbox:
        if not isinstance(i, dict) or i.get("status") != "open":
            continue
        if i.get("to") == "human":
            options = [prstate.one_line(o) for o in i.get("options") or [] if isinstance(o, str)]
            add("ask", f"#{i.get('n')}", tasks.get(i.get("task")), i.get("at"), i.get("text"), n=i.get("n"),
                options=[o for o in options if o], text=full(i.get("text")))
    return items


def watch_items(objects, claimed=()):
    """A ready item per cos watch PR whose PR object reads it ready, not yet decided at its head; a PR an open
    ledger task holds (claimed) is left to its ledger item."""
    items = []
    for (kind, url), st in sorted(objects.items()):
        if kind != "PR" or url in claimed:
            continue
        try:
            r, m = st.get("ready"), prstate.URL.search(url)
            if not m or not isinstance(r, dict) or not r.get("sha") or not ingress.watched(ingress.subscribers(st)) \
                    or any(d.get("sha") == r["sha"] and d.get("verdict") in ("approve", "reject")
                           for d in st.get("decisions") or []):
                continue
            items.append({"id": f"{WATCH}:ready:{m[1]}/{m[2]}#{m[3]}", "ledger": WATCH, "dir": None, "kind": "ready",
                          "task": None, "lead": st.get("owner") or "", "at": r.get("at") or "", "pr": url,
                          "ask": prstate.one_line(f"merge #{r['number']} {r['title']} (review {r['review']}, "
                                                  f"checks {r['checks']})"),
                          "sha": r["sha"], "diff": r.get("diff"), "t": {},
                          "status": pr_status({"checks": {"rollup": r["checks"]}, "review": r["review"], "ready": True,
                                               "state": "OPEN"})})
        except (KeyError, TypeError, AttributeError) as exc:
            print(f"cos queue: {url}: skipped, bad data: {exc!r}", file=sys.stderr)
    return items


def full(text):
    """The whole text, terminal escapes and control characters dropped, lines kept, at most 4000 characters."""
    text = re.sub(f"{prstate.CSI}|{prstate.OSC}", "", str(text or ""))
    return "".join(c for c in text if c.isprintable() or c == "\n").strip()[:4000]


def matched(s, url):
    """The last read when it is a good read of the task's current PR, else {}."""
    s = s or {}
    return s if url and s.get("sha") and not s.get("read_failed") and s.get("task_url", url) == url else {}


def pr_status(s):
    if not s:
        return None
    ci, flags = s["checks"]["rollup"], s.get("flags") or []
    if s.get("state") in ("MERGED", "CLOSED"):
        status = s["state"].lower()
    elif flags or ci in ("FAILURE", "ERROR"):
        status = "issues"
    else:
        status = "ok" if s.get("ready") else "pending"
    detail = f"checks {ci} · review {s.get('review') or 'NONE'}" + (f" · {'+'.join(flags)}" if flags else "")
    return {"status": status, "detail": detail}


def ledger_cards(ledger, live, reads, needs, objects):
    """Every open task of one ledger not already in the queue, and its PRs that ended in the last 24h."""
    env = dict(os.environ, LEDGER_DIR=ledger)
    found = effects.read_board(env)
    if found is None:
        return None
    name, cards = Path(ledger).name, []
    prs = board.reads(objects or {}, found["tasks"])
    rows = effects.open_rows(found)
    for t, after, wait_for, wait_status in rows:
        if (name, t["id"]) in needs:
            continue
        try:
            f = t.get("fields") or {}
            url = f.get("pr") or ""
            s = matched(prs.get(t["id"]), url)
            worker = "unknown"
            if f.get("runner") == "hc":
                where, terminal = herdr_state(ledger, t, reads)
                worker = effects.herdr_activity(terminal)[0] if where == "live" else where
            elif live is not None:
                mine, records = lead_pane(t, live, reads, env)
                worker = "gone" if not mine else effects.classify(records, time.time()) if records is not None else "live"
            if s.get("state") in ("MERGED", "CLOSED"):
                column, nxt = "done", s["state"].lower()
            elif wait_status != "none":
                column, nxt = "waiting", f"waits on {wait_for}"
            elif not url or s.get("flags"):
                column, nxt = "lead working", "fixing " + "+".join(s["flags"]) if url else "no PR yet"
            else:
                column, nxt = "waiting", s.get("next") or "PR not read yet"
                nxt += f" after {after}" if nxt == "human merges" and after != "-" else ""
            cards.append(card(name, t["id"], t.get("lead") or t["id"], t.get("title") or s.get("title") or "",
                              url, s, column, nxt, worker))
        except (KeyError, TypeError, AttributeError) as exc:
            print(f"cos queue: {name} {t.get('id')}: skipped from the board, bad data: {exc!r}", file=sys.stderr)
    open_ids = {r[0]["id"] for r in rows}
    for tid, s in sorted(prs.items()):
        ended = prstate.epoch(s.get("checked_at") or "") or 0
        if tid not in open_ids and s.get("state") in ("MERGED", "CLOSED") and time.time() - ended < prstate.SINCE_S:
            cards.append(card(name, tid, s.get("lead") or tid, s.get("title") or "", s.get("url") or "", s, "done",
                              s["state"].lower(), ""))
    return cards


def card(ledger, task, lead, title, url, s, column, nxt, worker):
    return {"id": f"{ledger}:{task}", "ledger": ledger, "task": task, "lead": lead, "title": prstate.one_line(title),
            "pr": url, "number": s.get("number"), "column": column, "next": nxt, "worker": worker,
            "status": pr_status(s), "diff": s.get("diff")}


def kanban(items, live, reads, objects):
    needs = {(i["ledger"], i["task"]) for i in items if i["task"]}
    cards, problems = [], []
    found = effects.ledgers()[1]
    for ledger in found:
        got = ledger_cards(ledger, live, reads, needs, objects)
        if got is None:
            problems.append(f"{ledger}: ledger read failed")
        cards += got or []
    return cards, problems


def decided(task, sha, env):
    shown = read_json(lambda d: isinstance(d, dict), "ledger", "show", task, "--json", env=env) or {}
    return any(e.get("kind") == "decision" and e.get("sha") == sha
               and e.get("verdict") in ("approve", "reject") for e in shown.get("history") or [])


def queue(only=None, reads=None):
    """(the ranked items, the problems met reading them, the Rex workers, the Restate objects or None)."""
    found = [d for d in effects.ledgers()[1] if only in (None, Path(d).name)]
    problems, items, reads = [], [], {} if reads is None else reads
    boards = {ledger: effects.read_board(dict(os.environ, LEDGER_DIR=ledger)) for ledger in found}
    legacy = any((t.get("fields") or {}).get("runner") != "hc"
                 for b in boards.values() if b is not None for t, *_ in effects.open_rows(b))
    live = effects.live_workers() if legacy else []
    if live is None:
        problems.append("rex-agents status --all failed: leads waiting on a prompt are not listed")
    try:
        objects = board.read()
    except ingress.Error as exc:
        objects = None
        problems.append(f"restate unreachable: ready, stalled and cos watch PRs are not listed: {exc}")
    claimed = set()
    for ledger, found_board in boards.items():
        got = ledger_items(ledger, found_board, live, reads, objects, claimed, problems) if found_board is not None else None
        if got is None:
            problems.append(f"{ledger}: ledger read failed")
        items += got or []
    if only in (None, WATCH) and objects is not None:
        items += watch_items(objects, claimed)
    now = time.time()
    items.sort(key=lambda i: (RANK[i["kind"]], prstate.epoch(i["at"]) or now))
    for n, i in enumerate(items, 1):
        at = prstate.epoch(i["at"])
        i.update(rank=n, age_s=None if at is None else max(0, int(now - at)),
                 age="-" if at is None else prstate.ago(now - at))
    return items, problems, live, objects


def public(item):
    return {k: v for k, v in item.items() if k not in ("t", "dir")}


def stat(d):
    return f"+{d['additions']} -{d['deletions']} in {d['files']} file{'' if d['files'] == 1 else 's'}" if d else ""


def show(items):
    lines = [f"{i['rank']:>2}. {i['id']}  {i['age']}  {i['task'] or '-'}  {i['pr'] or '-'}  {i['ask']}"
             + (f"  ({stat(i['diff'])})" if i["diff"] else "") for i in items]
    return "\n".join(lines) or "queue empty: nothing needs you"


def agent():
    return next((f"{key} is set ({who})" for key, who in AGENT_MARKERS if os.environ.get(key)), None)


def decide(qid, verdict, reason, shown=None):
    why = agent()
    if why:
        return 3, f"cos decide: only the human decides, and {why}; nothing recorded. Run it from your own shell."
    reason = (reason or "").strip()
    if verdict not in VERDICTS:
        return 2, f"cos decide: verdict is one of {', '.join(VERDICTS)}, not {verdict!r}"
    if verdict != "approve" and not reason:
        return 2, f"cos decide: a {verdict} needs --reason"
    items, problems, live, _ = queue(only=qid.split(":", 1)[0])
    item = next((i for i in items if i["id"] == qid), None)
    if item is None:
        return 1, "\n".join([f"cos decide: {qid} is not in the queue (unknown, or no longer waiting); "
                             "nothing recorded. cos queue lists the items."] + problems)
    if shown is not None and shown != item["sha"]:
        return 1, (f"cos decide: {qid}: the head is {item['sha'][:7] or 'none'} now, not {shown[:7] or 'none'} as shown; "
                   "nothing recorded. Reload and decide again.")
    if item["dir"] is None:
        return act_watch(item, qid, verdict, reason)
    before = os.environ.get("LEDGER_DIR")
    os.environ["LEDGER_DIR"] = item["dir"]
    try:
        return act(item, qid, verdict, reason, live)
    finally:
        if before is None:
            os.environ.pop("LEDGER_DIR", None)
        else:
            os.environ["LEDGER_DIR"] = before


def merge(item):
    """Merge a ready PR at the head the human saw. Returns (merged, method or why not)."""
    m, gh = prstate.URL.search(item["pr"]), str(prstate.HERE / "cos-gh")
    if not m or not item["sha"]:
        return False, f"no PR URL and head to merge: {item['pr'] or '-'}"
    ok, out, err = run(gh, item["pr"], "api", "graphql", "-f", f"o={m[1]}", "-f", f"r={m[2]}", "-f",
                       "query=query($o:String!,$r:String!){repository(owner:$o,name:$r){viewerDefaultMergeMethod}}",
                       timeout=60)
    try:
        method = json.loads(out)["data"]["repository"]["viewerDefaultMergeMethod"].lower()
    except (ValueError, KeyError, TypeError, AttributeError):
        return False, f"cannot read the repo's merge method: {(err or out).strip() or 'no output'}"
    if method not in ("merge", "squash", "rebase"):
        return False, f"unknown merge method {method!r}"
    ok, out, err = run(gh, item["pr"], "pr", "merge", item["pr"], f"--{method}", "--match-head-commit", item["sha"],
                       timeout=120)
    return (True, method) if ok else (False, (err or out).strip() or "gh pr merge failed")


def act(item, qid, verdict, reason, live):
    kind, t = item["kind"], item["t"]
    merged = None
    if kind == "ready" and verdict == "approve":
        ok, merged = merge(item)
        if not ok:
            return 1, f"cos decide: {item['pr']} was not merged, nothing recorded: {merged}"
    answer = kind == "ask" and verdict != "note"
    args = ["ledger", "decide", item["task"] or "-", verdict, "--id", qid, "--kind", kind, "--as", "human", "--json"]
    args += [f"--reason={reason}"] if reason else []  # = keeps a reason that starts with - its value
    args += ["--sha", item["sha"]] if item["sha"] else []
    args += ["--answer", str(item["n"])] if answer else []
    ok, out, err = run(*args)
    try:
        seq = json.loads(out)["seq"] if ok else None
    except (ValueError, KeyError, TypeError):
        seq = None
    if seq is None:
        done = f"merged {item['pr']}, but " if merged else ""
        return 1, f"cos decide: {done}ledger decide failed, nothing recorded: {(err or out).strip()}"
    lines = [f"recorded #{seq} in {item['ledger']}: {verdict} {qid}"]
    if answer:
        lines.append(f"answered inbox item #{item['n']}: {verdict}: {reason}".rstrip(": "))
    elif merged:
        lines.append(f"merged {item['pr']} at {item['sha'][:7]} ({merged})")
    elif kind == "stalled" and verdict == "approve":
        lines.append(f"merge it on GitHub: {item['pr']}")
    elif kind in ("ready", "stalled") and verdict == "reject":
        text = REJECTED.format(pr=item["pr"], sha=item["sha"][:7], reason=reason)
        reached, how = reach(item["dir"], t, text, f"decision:{qid}#{seq}", live)
        if not reached:
            return 1, "\n".join(lines + [f"cos decide: {item['lead']} was not reached ({how}); tell it yourself: {reason}"])
        lines.append(f"told {item['lead']}: {how}")
    elif kind == "prompt":
        view = (f"terminal: hc attach {shlex.quote(item['terminal'])}" if item.get("terminal")
                else f"pane: rex block focus -s {item['session']} -b {item['block']}")
        lines.append(f"{item['lead']} waits on a prompt; answer it in its {view}")
    return 0, "\n".join(lines)


def act_watch(item, qid, verdict, reason):
    merged = None
    if verdict == "approve":
        ok, merged = merge(item)
        if not ok:
            return 1, f"cos decide: {item['pr']} was not merged, nothing recorded: {merged}"
    idem = f"decide:{item['pr']}:{item['sha']}:{verdict}"
    idem += f":{hashlib.sha256(reason.encode()).hexdigest()[:16]}" if verdict == "note" else ""
    done = f"merged {item['pr']}, but " if merged else ""
    try:
        got = ingress.call("PR", item["pr"], "decide", {"sha": item["sha"], "verdict": verdict, "reason": reason},
                           idem=idem, timeout=300)
    except ingress.Error as exc:
        return 1, f"cos decide: {done}PR.decide failed, nothing recorded: {exc}"
    if not isinstance(got, dict) or not got.get("recorded"):
        return 1, f"cos decide: {done}{qid} was decided at {item['sha'][:7]} already; nothing recorded"
    lines = [f"recorded in {item['pr']}'s PR object: {verdict} {qid}"]
    if merged:
        lines.append(f"merged {item['pr']} at {item['sha'][:7]} ({merged})")
    elif verdict == "reject" and not got.get("told"):
        return 1, "\n".join(lines + [f"cos decide: no subscriber of {item['pr']} was reached; tell it yourself: {reason}"])
    elif verdict == "reject":
        lines.append(f"told {got['told']}")
    return 0, "\n".join(lines)


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="color-scheme" content="light dark">
<title>cos queue</title>
<style>
:root{--bg:#fff;--fg:#1a1a1a;--muted:#5f5f5f;--line:#d8d8d8;--sel:#eaf0ff;--accent:#2457c5;--ok:#1d7a3a;--bad:#b3261e;
--warn:#9a6700;--merged:#7a3fc4}
@media (prefers-color-scheme: dark){:root{--bg:#121212;--fg:#e8e8e8;--muted:#a0a0a0;--line:#363636;--sel:#1c2640;
--accent:#8ab4ff;--ok:#6fcf8f;--bad:#ff8a80;--warn:#e3b341;--merged:#c4a1ff}}
*{box-sizing:border-box}
body{margin:0;font:15px/1.45 -apple-system,system-ui,sans-serif;background:var(--bg);color:var(--fg)}
header{position:sticky;top:0;background:var(--bg);border-bottom:1px solid var(--line);padding:.6rem 1rem;z-index:1}
main{padding:0 1rem 13rem}
ol{list-style:none;margin:0;padding:0}
li{padding:.65rem .6rem;border-bottom:1px solid var(--line);cursor:pointer;overflow-wrap:anywhere}
li.sel{background:var(--sel);box-shadow:inset 3px 0 var(--accent)}
.meta{color:var(--muted);font-size:.85em}
.kind{font-weight:600}
a{color:var(--accent)}
footer{position:fixed;bottom:0;left:0;right:0;background:var(--bg);border-top:1px solid var(--line);
padding:.6rem 1rem;display:flex;gap:.5rem;flex-wrap:wrap}
textarea{flex:1 1 100%;min-height:3.2em;font:inherit;color:inherit;background:transparent;
border:1px solid var(--line);border-radius:6px;padding:.4rem}
button{font:inherit;min-height:44px;padding:.4rem 1rem;border-radius:6px;border:1px solid var(--line);
background:transparent;color:inherit;cursor:pointer}
button:focus-visible,textarea:focus-visible,li:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
#status{flex:1 1 100%;font-size:.9em;min-height:1.3em}
kbd{border:1px solid var(--line);border-radius:3px;padding:0 .3em;font:inherit;font-size:.85em}
.diff{font-size:.85em;margin:.2rem 0}
.diff summary{cursor:pointer;color:var(--muted)}
.diff ul{list-style:none;margin:.2rem 0 0;padding:0 0 0 1rem;font-family:ui-monospace,monospace}
.diff li{padding:0;border:0;cursor:auto}
.add{color:var(--ok)}.del{color:var(--bad)}
.tabs{display:inline-flex;gap:.25rem;margin-left:.5rem;vertical-align:middle}
.tabs button{min-height:32px;padding:.15rem .7rem}
.tabs button[aria-pressed=true]{border-color:var(--accent);color:var(--accent);font-weight:600}
.st{display:inline-block;width:1.05em;height:1.05em;vertical-align:-.17em;margin-right:.3em}
.st.ok{color:var(--ok)}.st.pending{color:var(--warn)}.st.issues{color:var(--bad)}.st.merged{color:var(--merged)}
.st.closed{color:var(--muted)}
.board{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:.75rem;padding-top:.75rem}
.col{border:1px solid var(--line);border-radius:8px;min-width:0}
.col h2{font-size:.9rem;margin:0;padding:.5rem .6rem;border-bottom:1px solid var(--line)}
.col h2 .meta{font-weight:400}
.card{padding:.55rem .6rem;border-bottom:1px solid var(--line);overflow-wrap:anywhere}
.card:last-child,.col li:last-child{border-bottom:0}
.col .none{padding:.55rem .6rem}
.opts{display:flex;gap:.4rem;flex-wrap:wrap;margin:.35rem 0}
.opts button{min-height:36px;padding:.2rem .7rem}
.full{font-size:.9em;margin:.2rem 0}.full summary{cursor:pointer;color:var(--muted)}
.full p{white-space:pre-wrap;margin:.3rem 0 0}
</style></head><body>
<header><strong>cos queue</strong> <span class="meta" id="count"></span>
<span class="tabs" role="group" aria-label="view"><button id="vq" aria-pressed="true">Queue</button>
<button id="vb" aria-pressed="false">Board</button></span>
<div class="meta"><kbd>j</kbd>/<kbd>k</kbd> move · <kbd>a</kbd> approve (merges a ready PR) · <kbd>r</kbd> reject ·
<kbd>n</kbd> note · <kbd>1</kbd>–<kbd>9</kbd> pick an option · <kbd>/</kbd> reason · <kbd>v</kbd> queue or board · <kbd>Esc</kbd> leave the reason box</div></header>
<main><ol id="items" aria-label="queue"></ol><p id="empty" class="meta" hidden>Nothing needs you.</p>
<div id="board" class="board" hidden></div></main>
<footer><label for="reason" class="meta" style="flex:1 1 100%">Reason (needed for reject and note)</label>
<textarea id="reason"></textarea>
<button data-v="approve">Approve</button><button data-v="reject">Reject</button><button data-v="note">Note</button>
<div id="status" role="status" aria-live="polite"></div></footer>
<script>
const token = new URLSearchParams(location.search).get("t") || "";
const $ = id => document.getElementById(id);
let items = [], cards = [], sel = 0, busy = false, view = location.hash === "#board" ? "board" : "queue";
const COLUMNS = ["needs you", "lead working", "waiting", "done"];
const SVG = "http://www.w3.org/2000/svg";
const MARKS = {ok: ["M4.8 8.3l2.2 2.2 4.3-4.6"], pending: ["M8 4.6V8l2.2 1.4"], issues: ["M5.6 5.6l4.8 4.8", "M10.4 5.6l-4.8 4.8"],
               merged: ["M6 4.5v7", "M6 6.5c0 2.2 4 2 4 4.5"], closed: ["M5.6 5.6l4.8 4.8", "M10.4 5.6l-4.8 4.8"]};
const NAMES = {ok: "ready to merge", pending: "pending checks or review", issues: "issues", merged: "merged", closed: "closed"};
function icon(st) {
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("viewBox", "0 0 16 16");
  svg.setAttribute("class", "st " + st.status);
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", NAMES[st.status] + ": " + st.detail);
  const title = document.createElementNS(SVG, "title");
  title.textContent = NAMES[st.status] + " · " + st.detail;
  const ring = document.createElementNS(SVG, "circle");
  ring.setAttribute("cx", "8"); ring.setAttribute("cy", "8"); ring.setAttribute("r", "6.6");
  ring.setAttribute("fill", "none"); ring.setAttribute("stroke", "currentColor"); ring.setAttribute("stroke-width", "1.5");
  svg.append(title, ring);
  MARKS[st.status].forEach(d => {
    const path = document.createElementNS(SVG, "path");
    path.setAttribute("d", d); path.setAttribute("fill", "none"); path.setAttribute("stroke", "currentColor");
    path.setAttribute("stroke-width", "1.6"); path.setAttribute("stroke-linecap", "round"); path.setAttribute("stroke-linejoin", "round");
    svg.append(path);
  });
  return svg;
}
function link(url, text) {
  const a = document.createElement("a");
  a.href = url; a.textContent = text; a.target = "_blank"; a.rel = "noopener noreferrer";
  return a;
}
function say(text, bad) { $("status").textContent = text; $("status").style.color = bad ? "var(--bad)" : "var(--ok)"; }
function diffView(d, pr) {
  const box = document.createElement("details"), sum = document.createElement("summary");
  box.className = "diff";
  const n = (sign, v, cls) => { const s = document.createElement("span"); s.className = cls; s.textContent = sign + v; return s; };
  sum.append(n("+", d.additions, "add"), " ", n("−", d.deletions, "del"),
             " in " + d.files + (d.files === 1 ? " file" : " files"));
  box.append(sum);
  const ul = document.createElement("ul");
  (d.top || []).forEach(f => {
    const li = document.createElement("li");
    li.append(n("+", f.additions, "add"), " ", n("−", f.deletions, "del"), " " + f.path);
    ul.append(li);
  });
  if (d.files > (d.top || []).length && /^https:\\/\\//.test(pr)) {
    const li = document.createElement("li"), a = document.createElement("a");
    a.href = pr + "/files"; a.textContent = "all " + d.files + " files"; a.target = "_blank"; a.rel = "noopener noreferrer";
    li.append(a);
    ul.append(li);
  }
  box.append(ul);
  box.onclick = e => e.stopPropagation();
  return box;
}
function itemEl(it, i) {
  const li = document.createElement("li");
  li.className = i === sel ? "sel" : "";
  li.setAttribute("aria-current", i === sel ? "true" : "false");
  const top = document.createElement("div"), kind = document.createElement("span");
  kind.className = "kind";
  kind.textContent = it.rank + ". " + it.kind;
  if (it.status) top.append(icon(it.status));
  top.append(kind, " " + (it.task || "-") + " · " + it.age);
  const ask = document.createElement("div");
  ask.textContent = it.ask;
  const meta = document.createElement("div");
  meta.className = "meta";
  meta.append(it.id);
  if (/^https:\\/\\//.test(it.pr)) meta.append(" · ", link(it.pr, it.pr));
  li.append(top, ask);
  if (it.text && it.text !== it.ask) {
    const box = document.createElement("details"), sum = document.createElement("summary"), p = document.createElement("p");
    box.className = "full"; sum.textContent = "whole question"; p.textContent = it.text;
    box.append(sum, p);
    box.onclick = e => e.stopPropagation();
    li.append(box);
  }
  if (it.options && it.options.length) {
    const opts = document.createElement("div");
    opts.className = "opts";
    opts.setAttribute("role", "group");
    opts.setAttribute("aria-label", "answer with an option");
    it.options.forEach((o, k) => {
      const b = document.createElement("button");
      b.textContent = (k < 9 ? (k + 1) + ". " : "") + o;
      b.onclick = e => { e.stopPropagation(); sel = i; render(); decide("approve", optionId(o)); };
      opts.append(b);
    });
    li.append(opts);
  }
  if (it.diff) li.append(diffView(it.diff, it.pr));
  li.append(meta);
  li.onclick = () => { sel = i; render(); };
  return li;
}
function cardEl(c) {
  const div = document.createElement("div");
  div.className = "card";
  const top = document.createElement("div");
  if (c.status) top.append(icon(c.status));
  const lead = document.createElement("span");
  lead.className = "kind";
  lead.textContent = c.lead;
  top.append(lead);
  if (c.number && /^https:\\/\\//.test(c.pr)) top.append(" ", link(c.pr, "#" + c.number));
  const title = document.createElement("div");
  title.textContent = c.title;
  const meta = document.createElement("div");
  meta.className = "meta";
  meta.textContent = c.ledger + " · " + c.next + (c.worker ? " · worker " + c.worker : "");
  div.append(top, title);
  if (c.diff) div.append(diffView(c.diff, c.pr));
  div.append(meta);
  return div;
}
function column(name, els) {
  const sec = document.createElement("section"), h = document.createElement("h2"), n = document.createElement("span");
  sec.className = "col";
  sec.setAttribute("aria-label", name);
  n.className = "meta";
  n.textContent = " " + els.length;
  h.append(name[0].toUpperCase() + name.slice(1), n);
  sec.append(h);
  if (!els.length) {
    const p = document.createElement("p");
    p.className = "meta none"; p.textContent = "nothing";
    sec.append(p);
  }
  const box = name === "needs you" ? document.createElement("ol") : sec;
  els.forEach(e => box.append(e));
  if (box !== sec) sec.append(box);
  return sec;
}
function render() {
  const ol = $("items"), board = $("board"), onBoard = view === "board";
  $("vq").setAttribute("aria-pressed", String(!onBoard));
  $("vb").setAttribute("aria-pressed", String(onBoard));
  ol.hidden = onBoard; board.hidden = !onBoard;
  ol.replaceChildren(); board.replaceChildren();
  if (onBoard) {
    COLUMNS.forEach(name => board.append(column(name, name === "needs you" ? items.map(itemEl)
      : cards.filter(c => c.column === name).map(cardEl))));
  } else {
    items.forEach((it, i) => ol.append(itemEl(it, i)));
  }
  document.querySelector("button[data-v=approve]").textContent = approveLabel();
  $("empty").hidden = onBoard || items.length > 0;
  $("count").textContent = items.length + (items.length === 1 ? " item" : " items") + " · " + cards.length + " on the board";
  const picked = (onBoard ? board.querySelector("li.sel") : ol.children[sel]);
  if (picked) picked.scrollIntoView({block: "nearest"});
}
function show(v) { view = v; history.replaceState(null, "", location.search + (v === "board" ? "#board" : "")); render(); }
$("vq").onclick = () => show("queue");
$("vb").onclick = () => show("board");
async function load() {
  const r = await fetch("/items", {headers: {"X-Cos-Token": token}});
  if (!r.ok) { say("cannot read the queue: HTTP " + r.status, true); return; }
  const d = await r.json();
  items = d.items || [];
  cards = d.board || [];
  sel = Math.min(sel, Math.max(items.length - 1, 0));
  render();
  if (d.problems && d.problems.length) say(d.problems.join("; "), true);
}
function approveLabel() { const it = items[sel]; return it && it.kind === "ready" ? "Approve & merge" : "Approve"; }
function optionId(o) { return o.split(":")[0].trim() || o; }
async function decide(verdict, option) {
  const it = items[sel];
  if (!it) return;
  const typed = $("reason").value.trim(), reason = option ? option + (typed ? ": " + typed : "") : typed;
  if (verdict !== "approve" && !reason) { say("A " + verdict + " needs a reason.", true); $("reason").focus(); return; }
  if (verdict === "approve" && it.kind === "ready" && !confirm("Merge " + it.pr + "?")) return;
  if (busy) return;
  busy = true;
  try { await send(it, verdict, reason); } finally { busy = false; }
}
async function send(it, verdict, reason) {
  const r = await fetch("/decide", {method: "POST", body: JSON.stringify({id: it.id, verdict, reason, sha: it.sha}),
    headers: {"Content-Type": "application/json", "X-Cos-Token": token}});
  const d = await r.json().catch(() => ({ok: false, message: "HTTP " + r.status}));
  say(d.message, !d.ok);
  if (d.ok) $("reason").value = "";
  await load();
}
document.querySelectorAll("button[data-v]").forEach(b => b.onclick = () => decide(b.dataset.v));
document.addEventListener("keydown", e => {
  if (e.target.id === "reason") { if (e.key === "Escape") e.target.blur(); return; }
  if (e.metaKey || e.ctrlKey || e.altKey || e.repeat) return;
  const acts = {j: () => { sel = Math.min(sel + 1, items.length - 1); render(); },
                k: () => { sel = Math.max(sel - 1, 0); render(); },
                a: () => decide("approve"), r: () => decide("reject"), n: () => decide("note"),
                "/": () => $("reason").focus(), v: () => show(view === "board" ? "queue" : "board")};
  const opts = (items[sel] && items[sel].options) || [];
  if (/^[1-9]$/.test(e.key) && opts[+e.key - 1]) { e.preventDefault(); decide("approve", optionId(opts[+e.key - 1])); return; }
  if (acts[e.key]) { e.preventDefault(); acts[e.key](); }
});
load();
</script></body></html>
"""


class Page(BaseHTTPRequestHandler):
    """The queue page. Every request needs the token and a local Host (DNS rebinding);
    a decision also needs a local Origin and a JSON body (any website can POST to localhost)."""
    token, hosts = "", set()

    def log_message(self, *args):  # the default log prints each URL, token and all
        pass

    def reply(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        for key, value in (("Content-Type", ctype), ("Content-Length", str(len(data))), ("Cache-Control", "no-store"),
                           ("Referrer-Policy", "no-referrer"), ("X-Content-Type-Options", "nosniff"),
                           ("X-Frame-Options", "DENY"),
                           ("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; "
                                                       "style-src 'unsafe-inline'; connect-src 'self'; "
                                                       "frame-ancestors 'none'")):
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def allowed(self, token):
        return self.headers.get("Host") in self.hosts and hmac.compare_digest(token.encode(), self.token.encode())

    def do_GET(self):
        url = urlsplit(self.path)
        token = (parse_qs(url.query).get("t") or [""])[0] or self.headers.get("X-Cos-Token") or ""
        if not self.allowed(token):
            return self.reply(403, {"ok": False, "message": "forbidden"})
        if url.path == "/":
            return self.reply(200, PAGE.encode(), "text/html; charset=utf-8")
        if url.path == "/items":
            reads = {}
            items, problems, live, objects = queue(reads=reads)
            cards, more = kanban(items, live, reads, objects)
            problems += [m for m in more if m not in problems]
            return self.reply(200, {"items": [public(i) for i in items], "board": cards, "problems": problems})
        self.reply(404, {"ok": False, "message": "not found"})

    def do_POST(self):
        if urlsplit(self.path).path != "/decide":
            return self.reply(404, {"ok": False, "message": "not found"})
        if not (self.allowed(self.headers.get("X-Cos-Token") or "")
                and self.headers.get("Origin") in {f"http://{h}" for h in self.hosts}
                and self.headers.get_content_type() == "application/json"):
            return self.reply(403, {"ok": False, "message": "forbidden"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length)) if 0 < length <= 65536 else None
            qid, verdict, reason, sha = body["id"], body["verdict"], body.get("reason") or "", body["sha"]
            if not all(isinstance(x, str) for x in (qid, verdict, reason, sha)):
                raise TypeError
        except (ValueError, KeyError, TypeError):
            return self.reply(400, {"ok": False, "message": "expected JSON {id, verdict, reason, sha}"})
        code, text = decide(qid, verdict, reason, shown=sha)
        self.reply({0: 200, 1: 409, 3: 403}.get(code, 400), {"ok": code == 0, "message": text})


def serve(port):
    server = HTTPServer(("127.0.0.1", port), Page)
    port = server.server_address[1]
    Page.token, Page.hosts = secrets.token_urlsafe(24), {f"127.0.0.1:{port}", f"localhost:{port}"}
    print(f"cos queue: serving http://127.0.0.1:{port}/?t={Page.token} (Ctrl-C stops it)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def main(argv):
    if argv[:1] == ["decide"]:
        p = argparse.ArgumentParser(prog="cos decide", description=__doc__,
                                    formatter_class=argparse.RawDescriptionHelpFormatter)
        p.add_argument("id")
        p.add_argument("verdict", choices=VERDICTS)
        p.add_argument("--reason", default="")
        a = p.parse_args(argv[1:])
        code, text = decide(a.id, a.verdict, a.reason)
        print(text, file=sys.stdout if code == 0 else sys.stderr)
        return code
    p = argparse.ArgumentParser(prog="cos queue", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--json", action="store_true", help="print the items as JSON")
    p.add_argument("--serve", action="store_true", help="serve the queue as a local page")
    p.add_argument("--port", type=int, default=0, help="the page's port (default: any free one)")
    a = p.parse_args(argv[1:])
    if a.serve:
        return serve(a.port)
    items, problems, _, _ = queue()
    print(json.dumps([public(i) for i in items], indent=2) if a.json else show(items))
    for problem in problems:
        print(f"cos queue: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
