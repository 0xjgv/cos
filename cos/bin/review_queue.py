#!/usr/bin/env python3
"""cos queue and cos decide: one ranked queue of what needs the human, and each decision on it
recorded as a ledger event the learning loop (cos retro, cos distill) reads.

  cos queue [--json]                                  print the queue
  cos queue --serve [--port N]                        serve it as a local page for batch review
  cos decide <id> approve|reject|note [--reason <text>]

The queue reads every ledger cos board --all walks (beside $LEDGER_DIR, else under
${COS_STATE:-${XDG_STATE_HOME:-~/.local/state}/cos}): each one's board, inbox and pr-state.json
snapshot, and the leads' panes from Rex. No gh call and no write. Ranked:
  1. prompt   a lead whose pane waits on a prompt (Rex program_status blocked), oldest first
  2. ask      an inbox item open for the human, and alert: a heartbeat alert that needs a
              decision (pr-ready, human-wait, waiting) and no other item covers; oldest first
  3. ready    a PR ready to merge (approved or no review required, checks green, mergeable,
              nothing open), oldest head first; one the heartbeat holds (by its after field, or
              until cos evidence passes at its head) is not listed
  4. stalled  an open PR, not ready, nothing for its lead to fix, no GitHub activity for
              $COS_STALLED_MIN minutes (120), oldest activity first
An item's id is <ledger>:<kind>:<task or #n>; it stands while the item does.
An ask carries its options and its whole text; on the page each option is a button (or its number
key) that approves the ask with that option's id as the reason.
An item whose task has a PR carries the snapshot's diff summary (+/- lines, files, most-changed files)
and the PR's status: ok (ready to merge), pending (checks or review not done), issues (a flag set or
checks failed), merged or closed. A ready item also carries what the lead's evidence names to review
first and what it left unproven (the review and unproven lines cos evidence prints), one line each.

cos decide appends one decision event to the item's ledger (ledger decide, as human: kind, id,
verdict, reason, the PR head sha, time), then acts:
  ask, alert       approve or reject answers its inbox item with the verdict and reason
  ready            approve merges the PR first, as the repo owner's gh account with the repo's
                   default merge method and only at the head the item shows (--match-head-commit),
                   and records nothing when the merge fails; a page decision whose head moved since
                   the page showed it records nothing
  stalled          approve prints the PR to merge on GitHub
  ready, stalled   reject sends the
                   reason to the task's lead as the heartbeat delivers (its live session, else
                   reopened with it; a lead it cannot reach gets an inbox item and cos decide
                   exits 1, so you tell it). One approve or reject per item and head: either
                   leaves the queue until the PR's head moves
  prompt           records only and prints the pane; it never answers a prompt
  note             records only, on any kind
A PR a `cos watch` subscription follows, with no ledger task, lists as subs:ready:<owner>/<repo>#<n> or
subs:stalled:..., from subscriptions.json and .sessions/pr-state.json (a watched PR has no evidence
requirement). Its decision goes to subscriptions.json through subs.decide: approve merges first and
records one decision per head, and a reject goes to the owner, else the next live subscriber; when
none is live it exits 1. Everything else about it is the same.
An id not in the queue now (unknown, or no longer waiting) is refused and nothing is written.
reject and note need --reason. Only the human decides: cos decide, and the page's writes, refuse
inside an agent (LEDGER_AS, COS_CHIEF_TOKEN, CLAUDECODE or CODEX_THREAD_ID set) and write nothing;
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
import hmac
import json
import os
import re
import secrets
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import heartbeat
import prstate
import subs
from claim import state_root
from heartbeat import read_json, run

RANK = {"prompt": 1, "ask": 2, "alert": 2, "ready": 3, "stalled": 4}
COVERS = {"pr-ready": "ready", "waiting": "prompt", "human-wait": "ask"}
VERDICTS = ("approve", "reject", "note")
AGENT_MARKERS = (("LEDGER_AS", "a lead"), ("COS_CHIEF_TOKEN", "a chief"), ("CLAUDECODE", "a Claude Code session"),
                 ("CODEX_THREAD_ID", "a Codex session"))
REJECTED = ("cos decide: the human rejected your PR {pr} @ {sha}: {reason}\n"
            "Treat it as a review that requested changes: fix what it names, record the correction "
            '(ledger say "$LEDGER_AS" "lesson: ..."), push once, then end your turn.')
REJECTED_SUBS = ("cos decide: the human rejected your PR {pr} @ {sha}: {reason}\n"
                 "Treat it as a review that requested changes: fix what it names, push once, then end your turn.")


def ledger_items(ledger, live, reads, tracked):
    env = dict(os.environ, LEDGER_DIR=ledger)
    board = heartbeat.read_board(env)
    inbox = read_json(lambda d: isinstance(d, list), "ledger", "inbox", "--all", "--json", env=env)
    if board is None or inbox is None:
        return None
    name, items = Path(ledger).name, []
    prs = prstate.load(Path(ledger) / "pr-state.json").get("prs") or {}
    tasks = {t.get("id"): t for t in board["tasks"]}
    sent = prstate.load(Path(ledger) / "heartbeat-sent.json")
    covered = set()
    tracked.update(pr_urls(board))

    def add(kind, ref, t, at, ask, **extra):
        t = t or {}
        url = (t.get("fields") or {}).get("pr") or ""
        s = matched(prs.get(t.get("id")), url)
        items.append({"id": f"{name}:{kind}:{ref}", "ledger": name, "dir": ledger, "kind": kind,
                      "task": t.get("id"), "lead": t.get("lead") or t.get("id"), "at": at or "",
                      "pr": url, "ask": prstate.one_line(ask), "sha": "", "diff": s.get("diff"),
                      "status": pr_status(s), "t": t, **extra})

    for t, after, _, _ in heartbeat.open_rows(board):
        try:
            f = t.get("fields") or {}
            if live is not None:
                mine, records = heartbeat.lead_pane(t, live, reads, env)
                if records is not None and heartbeat.classify(records) == "waiting_input":
                    r = heartbeat.root(records)
                    add("prompt", t["id"], t, r.get("updated_at"), f"prompt: {r.get('msg') or '-'}",
                        session=mine[0]["session"], block=mine[0]["block"])
            url, s = f.get("pr") or "", prs.get(t["id"]) or {}
            if not url or s.get("read_failed") or not s.get("sha") or s.get("task_url", url) != url \
                    or s.get("state") != "OPEN":
                continue
            line = f"#{s['number']} {s['title']} (review {s['review']}, checks {s['checks']['rollup']})"
            if decided(t["id"], s["sha"], env):
                covered.update((f"{name}:ready:{t['id']}", f"{name}:stalled:{t['id']}"))
                continue
            updated = prstate.epoch(s.get("updated_at") or "")
            if s.get("ready"):
                ev = prstate.evidence(sent, url)
                if after == "-" and ev and ev["ok"] and ev["sha"] == s["sha"]:
                    add("ready", t["id"], t, s.get("committed_at") or s.get("updated_at"), f"merge {line}",
                        sha=s["sha"], review=(ev or {}).get("review") or [], unproven=(ev or {}).get("unproven") or [])
            elif not s.get("flags") and updated is not None and time.time() - updated >= heartbeat.STALLED_S:
                add("stalled", t["id"], t, s.get("updated_at"), f"no GitHub activity: {line}", sha=s["sha"])
        except (KeyError, TypeError, AttributeError) as exc:
            print(f"cos queue: {name} {t.get('id')}: skipped, bad data: {exc!r}", file=sys.stderr)
    listed = covered | {i["id"] for i in items}
    for i in inbox:
        if not isinstance(i, dict) or i.get("status") != "open":
            continue
        if i.get("to") == "human":
            options = [prstate.one_line(o) for o in i.get("options") or [] if isinstance(o, str)]
            add("ask", f"#{i.get('n')}", tasks.get(i.get("task")), i.get("at"), i.get("text"), n=i.get("n"),
                options=[o for o in options if o], text=full(i.get("text")))
        elif i.get("from") == "heartbeat" and i.get("to") == "driver" and (i.get("key") or "").startswith("alert:"):
            alert = i["key"][6:].rpartition("#")[0]
            kind, _, ref = alert.partition(":")
            if kind in COVERS and f"{name}:{COVERS[kind]}:{ref}" not in listed:
                add("alert", f"#{i.get('n')}", tasks.get(ref), i.get("at"), i.get("text"), n=i.get("n"))
    return items


def pr_urls(board):
    return {prstate.pr_key((t.get("fields") or {}).get("pr")) for t, *_ in heartbeat.open_rows(board)}


def decided_subs(state, url, sha):
    return any(d.get("sha") == sha and d.get("verdict") in subs.FINAL for d in subs.decisions(state, url))


def subs_items(tracked):
    """Ready and stalled items for subscribed open PRs no ledger task tracks, from the heartbeat's
    .sessions/pr-state.json. None when the store is unreadable."""
    try:
        state = subs.read()
    except (subs.Busy, subs.Corrupt, OSError) as exc:
        print(f"cos queue: subscriptions: {exc}", file=sys.stderr)
        return None
    snap = prstate.load(Path(state_root()) / ".sessions" / "pr-state.json").get("prs") or {}
    snap = {prstate.pr_key(k): v for k, v in snap.items() if isinstance(v, dict)}
    items = []
    for url, pr in state["prs"].items():
        try:
            s = snap.get(url) or {}
            if pr.get("ended_at") or url in tracked or s.get("read_failed") or not s.get("sha") \
                    or s.get("state") != "OPEN" or decided_subs(state, url, s["sha"]):
                continue
            owner = next((x.get("address") or x["conv"] for x in pr["subscribers"] if x["conv"] == pr.get("owner")), "")
            line = f"#{s['number']} {s['title']} (review {s['review']}, checks {s['checks']['rollup']})"
            updated = prstate.epoch(s.get("updated_at") or "")
            if s.get("ready"):
                kind, at, ask = "ready", s.get("committed_at") or s.get("updated_at"), f"merge {line}"
            elif not s.get("flags") and updated is not None and time.time() - updated >= heartbeat.STALLED_S:
                kind, at, ask = "stalled", s.get("updated_at"), f"no GitHub activity: {line}"
            else:
                continue
            ref = url.split("github.com/")[1].replace("/pull/", "#", 1)
            items.append({"id": f"subs:{kind}:{ref}", "ledger": "subs", "dir": None, "kind": kind, "task": None,
                          "lead": owner or url, "at": at or "", "pr": url, "ask": prstate.one_line(ask),
                          "sha": s["sha"], "diff": s.get("diff"), "status": pr_status(s), "t": None})
        except (KeyError, TypeError, AttributeError) as exc:
            print(f"cos queue: subs {url}: skipped, bad data: {exc!r}", file=sys.stderr)
    return items


def full(text):
    """The whole text, terminal escapes and control characters dropped, lines kept, at most 4000 characters."""
    text = re.sub(f"{prstate.CSI}|{prstate.OSC}", "", str(text or ""))
    return "".join(c for c in text if c.isprintable() or c == "\n").strip()[:4000]


def matched(s, url):
    """The snapshot entry when it is a good read of the task's current PR, else {}."""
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


def ledger_cards(ledger, live, reads, needs):
    """Every open task of one ledger not already in the queue, and its PRs that ended in the last 24h."""
    env = dict(os.environ, LEDGER_DIR=ledger)
    board = heartbeat.read_board(env)
    if board is None:
        return None
    name, cards = Path(ledger).name, []
    prs = prstate.load(Path(ledger) / "pr-state.json").get("prs") or {}
    rows = heartbeat.open_rows(board)
    for t, after, wait_for, wait_status in rows:
        if (name, t["id"]) in needs:
            continue
        try:
            f = t.get("fields") or {}
            url = f.get("pr") or ""
            s = matched(prs.get(t["id"]), url)
            worker = "unknown"
            if live is not None:
                mine, records = heartbeat.lead_pane(t, live, reads, env)
                worker = "gone" if not mine else heartbeat.classify(records) if records is not None else "live"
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


def kanban(items, live, reads):
    needs = {(i["ledger"], i["task"]) for i in items if i["task"]}
    root, found = heartbeat.ledgers()
    cards, problems = [], []
    for ledger in found:
        got = ledger_cards(ledger, live, reads, needs)
        if got is None:
            problems.append(f"{ledger}: ledger read failed")
        cards += got or []
    return cards, problems


def decided(task, sha, env):
    shown = read_json(lambda d: isinstance(d, dict), "ledger", "show", task, "--json", env=env) or {}
    return any(e.get("kind") == "decision" and e.get("v") == 3 and e.get("sha") == sha
               and e.get("verdict") in ("approve", "reject") for e in shown.get("history") or [])


def queue(only=None, reads=None):
    root, found = heartbeat.ledgers()
    every, found = found, [d for d in found if only in (None, Path(d).name)]
    problems, items, reads, tracked, blind = [], [], {} if reads is None else reads, set(), False
    live = heartbeat.live_workers() if found else []
    if live is None:
        problems.append("rex-agents status --all failed: leads waiting on a prompt are not listed")
    for ledger in found:
        got = ledger_items(ledger, live, reads, tracked)
        if got is None:
            problems.append(f"{ledger}: ledger read failed")
            blind = True
        items += got or []
    if only in (None, "subs"):
        for ledger in (every if only == "subs" else []):  # a subs-only read still needs every ledger's PRs
            board = heartbeat.read_board(dict(os.environ, LEDGER_DIR=ledger))
            if board is None:
                problems.append(f"{ledger}: ledger read failed")
                blind = True
            else:
                tracked.update(pr_urls(board))
        # A ledger that cannot be read may track a subscribed PR and hold its merge for evidence: list none.
        got = [] if blind else subs_items(tracked)
        if got is None:
            problems.append("subscriptions read failed")
        items += got or []
    now = time.time()
    items.sort(key=lambda i: (RANK[i["kind"]], prstate.epoch(i["at"]) or now))
    for n, i in enumerate(items, 1):
        at = prstate.epoch(i["at"])
        i.update(rank=n, age_s=None if at is None else max(0, int(now - at)),
                 age="-" if at is None else prstate.ago(now - at))
    return items, problems, live


def public(item):
    return {k: v for k, v in item.items() if k not in ("t", "dir")}


def stat(d):
    return f"+{d['additions']} -{d['deletions']} in {d['files']} file{'' if d['files'] == 1 else 's'}" if d else ""


def show(items):
    lines = [f"{i['rank']:>2}. {i['id']}  {i['age']}  {i['task'] or '-'}  {i['pr'] or '-'}  {i['ask']}"
             + (f"  ({stat(i['diff'])})" if i["diff"] else "")
             + "".join(f"\n      {k} {x}" for k in ("review", "unproven") for x in i.get(k) or []) for i in items]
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
    items, problems, live = queue(only=qid.split(":", 1)[0])
    item = next((i for i in items if i["id"] == qid), None)
    if item is None:
        return 1, "\n".join([f"cos decide: {qid} is not in the queue (unknown, or no longer waiting); "
                             "nothing recorded. cos queue lists the items."] + problems)
    if shown is not None and shown != item["sha"]:
        return 1, (f"cos decide: {qid}: the head is {item['sha'][:7] or 'none'} now, not {shown[:7] or 'none'} as shown; "
                   "nothing recorded. Reload and decide again.")
    if item["dir"] is None:
        return act_subs(item, qid, verdict, reason)
    before = os.environ.get("LEDGER_DIR"), heartbeat.LEDGER
    heartbeat.use_ledger(item["dir"])
    try:
        return act(item, qid, verdict, reason, live)
    finally:
        heartbeat.LEDGER = before[1]
        if before[0] is None:
            os.environ.pop("LEDGER_DIR", None)
        else:
            os.environ["LEDGER_DIR"] = before[0]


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
    answer = kind in ("ask", "alert") and verdict != "note"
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
        cycle = heartbeat.Cycle()
        cycle.live = live
        text = REJECTED.format(pr=item["pr"], sha=item["sha"][:7], reason=reason)
        reached, how = cycle.reach(t, text, f"decision:{qid}#{seq}")
        if not reached:
            return 1, "\n".join(lines + [f"cos decide: {item['lead']} was not reached ({how}); tell it yourself: {reason}"])
        lines.append(f"told {item['lead']}: {how}")
    elif kind == "prompt":
        lines.append(f"{item['lead']} waits on a prompt; answer it in its pane: "
                     f"rex block focus -s {item['session']} -b {item['block']}")
    return 0, "\n".join(lines)


def reach_subs(url, text):
    """Send text to the PR's owner if live, else the next active subscriber that is. Returns its address or None.
    shortcut: a failed send marks nobody offline (the heartbeat owns that); a subscriber with no live
    address is looked up by conversation, and a failed Reason read counts as nobody live."""
    pr = subs.read()["prs"].get(url) or {}
    who = read_json(lambda d: isinstance(d, dict) and isinstance(d.get("sessions"), list), heartbeat.REASON, "who", "--json")
    if who is None:
        return None
    live = {x["address"] for x in who["sessions"] if x.get("address") and x.get("status") != "offline" and x.get("agent") != "cli"}
    for sub in sorted(pr.get("subscribers", []), key=lambda x: x["conv"] != pr.get("owner")):
        if sub["status"] != "active":
            continue
        to = sub.get("address") if sub.get("address") in live else heartbeat.conversation_address(sub["conv"])
        if isinstance(to, str) and to and run(heartbeat.REASON, "send", to, text)[0]:
            return to
    return None


def act_subs(item, qid, verdict, reason):
    """cos decide on a subscribed PR: the decision goes to subscriptions.json, then the action."""
    kind, url = item["kind"], item["pr"]
    merged = None
    if kind == "ready" and verdict == "approve":
        ok, merged = merge(item)
        if not ok:
            return 1, f"cos decide: {url} was not merged, nothing recorded: {merged}"
    done = f"merged {url}, but " if merged else ""
    record = {"id": qid, "verdict": verdict, "reason": reason, "sha": item["sha"], "kind": kind,
              "at": prstate.now_iso(), "by": "human"}
    try:
        recorded = subs.update(lambda st: subs.decide(st, url, record), wait=30)
    except (subs.Busy, subs.Corrupt, OSError, KeyError) as exc:
        return 1, f"cos decide: {done}decision not recorded: {exc}"
    if not recorded:
        return 1, f"cos decide: {done}{qid} was decided at this head already; nothing recorded"
    lines = [f"recorded {verdict} {qid} in subscriptions.json"]
    if merged:
        lines.append(f"merged {url} at {item['sha'][:7]} ({merged})")
    elif kind == "stalled" and verdict == "approve":
        lines.append(f"merge it on GitHub: {url}")
    elif verdict == "reject":
        try:
            to = reach_subs(url, REJECTED_SUBS.format(pr=url, sha=item["sha"][:7], reason=reason))
        except (subs.Busy, subs.Corrupt, OSError) as exc:
            to = None
            lines.append(f"cos decide: {exc}")
        if not to:
            return 1, "\n".join(lines + [f"cos decide: no live subscriber of {url} received it; tell it yourself: {reason}"])
        lines.append(f"told {to}")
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
.focus{font-size:.85em;font-family:ui-monospace,monospace;overflow-wrap:anywhere}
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
  [["review", it.review], ["unproven", it.unproven]].forEach(([label, xs]) => (xs || []).forEach(x => {
    const p = document.createElement("div");
    p.className = "focus"; p.textContent = label + " " + x;
    li.append(p);
  }));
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
            items, problems, live = queue(reads=reads)
            cards, more = kanban(items, live, reads)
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
    items, problems, _ = queue()
    print(json.dumps([public(i) for i in items], indent=2) if a.json else show(items))
    for problem in problems:
        print(f"cos queue: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
