#!/usr/bin/env python3
"""cos watches: every PR cos watches, who owns it, whether that session is alive, and what
cos sent.

  cos watches [--json]                  print one line per watched PR
  cos watches --serve [--port N]        serve the rows and an event feed as a local page

One row per PR, from the ledgers and Restate; no gh call and no write. How it is watched:
  ledger task  an open task with a pr field in a ledger (its lead is woken)
  restate      a subscriber in Restate's PR object (or its Branch object before the PR exists), from cos watch
               or a push (cos claim-hook): restate:<how it subscribed>, the owner marked, each subscriber's
               subscription (active, declined, offline) and session liveness, the pending wake, and a link to
               the object's invocation timeline in the Restate UI; each subscriber's own Owner object (keyed by
               its conversation) adds its timeline link and the last wake it got for that PR
The owner is the session woken: the PR object's owner. A subscriber is woken when the walk reaches it: the first
candidate, or one behind offline ones only. A lead is a session like any other: its push subscribes its
conversation.
The Restate rows and each PR's state (its PR object's last read) come from one query to the admin SQL API
(COS_RESTATE_ADMIN, default http://127.0.0.1:19070); when it does not answer they are left out, the JSON `restate`
field says "unreachable: <reason>", and the exit is 1, as for any other failed read.
Live or gone comes from the subscribed Herdr terminal or from rex-agents status and Reason for older sessions.
A failed read shows unknown.
A row is flagged when a session woken for an open (or unread) PR is gone or unknown, or when a woken
lead's pane is live with no Reason session (cos cannot reach it).

Events, newest first: each ledger's wakes.jsonl line (wakes and their outcomes) and each
inbox item cos opened as `heartbeat` (alerts such as no-worker:, waiting:, and resume asks).

--serve binds 127.0.0.1 (port N, default any free one) with cos queue --serve's checks: every request
needs the token printed in its URL and a Host of 127.0.0.1:<port> or localhost:<port>, else 403.
The page only reads, so it runs inside an agent too.

Not shown: a PR with no task and no Restate subscriber.

Runs under the system python3 (3.9); stdlib only.
"""

import argparse
import json
import os
import secrets
import sys
from http.server import HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import board
import effects
import herdr
import ingress
import prstate
import review_queue
from effects import READ_FAILED, read_json
from identities import herdr_route, owner_hash, worker_conversation

INTERVAL_S = max(30.0, float(os.environ.get("COS_POLL_S") or 330))


def jsonl(path):
    """The complete JSON lines of a file; a torn or bad line is skipped."""
    try:
        raw = Path(path).read_bytes().splitlines(keepends=True)
    except OSError:
        return []
    out = []
    for line in raw:
        try:
            r = json.loads(line) if line.endswith(b"\n") else None
        except ValueError:
            continue
        if isinstance(r, dict):
            out.append(r)
    return out


def repo_of(url):
    m = prstate.URL.search(url or "")
    return f"{m[1]}/{m[2]}" if m else ""


class Contacts:
    """Liveness for a conversation, read once per page: live with its address, gone, or unknown."""

    def __init__(self, problems):
        self.live, self.reads, self.herdr_reads, self.problems = READ_FAILED, {}, {}, problems

    def session(self, conv):
        if not owner_hash(conv or ""):
            return {"status": "unknown", "address": None, "detail": "no conversation recorded"}
        if conv not in self.reads:
            self.reads[conv] = effects.conversation_address(conv)
            if self.reads[conv] is READ_FAILED:
                self.problems.append(f"reason-network who failed for {conv}: its watchers show unknown")
        to = self.reads[conv]
        if to is READ_FAILED:
            return {"status": "unknown", "address": None, "detail": "reason-network who failed"}
        return {"status": "live", "address": to} if to else {"status": "gone", "address": None}

    def herdr(self, route):
        identity = tuple(route.get(k) for k in ("hc_machine", "hc_terminal", "hc_name", "hc_launch", "conv"))
        if identity not in self.herdr_reads:
            try:
                terminal = herdr.read_terminal(route)
                got = {"status": "live", "address": terminal["routed_address"], "name": terminal["name"]}
            except herdr.HerdrError as exc:
                status = "gone" if exc.kind in ("not_found", "finished", "identity") else "unknown"
                if status == "unknown":
                    self.problems.append(f"Herdr read failed for {route.get('hc_name')}: {exc}")
                got = {"status": status, "address": None, "detail": str(exc)}
            self.herdr_reads[identity] = got
        return dict(self.herdr_reads[identity], pane=route.get("pane"))

    def lead(self, ledger, t, conv):
        if (t.get("fields") or {}).get("runner") == "hc":
            route = herdr_route(t)
            if conv:
                return self.herdr(route)
            where, terminal = effects.herdr_lead(ledger, t)
            if where == "live":
                return {"status": "live", "address": terminal["routed_address"], "pane": route.get("pane")}
            if where in ("unknown", "conflict"):
                self.problems.append(f"Herdr read failed for {route['hc_name']}: terminal is {where}")
            return {"status": "gone" if where == "gone" else "unknown", "address": None,
                    "detail": f"Herdr terminal is {where}", "pane": route.get("pane")}
        if self.live is READ_FAILED:
            self.live = effects.live_workers()
            if self.live is None:
                self.problems.append("rex-agents status --all failed: leads show unknown")
        if self.live is None:
            return {"status": "unknown", "address": None, "detail": "rex-agents status --all failed"}
        owner = owner_hash((t.get("fields") or {}).get("owner") or "")
        if not any((w["name"], w["owner"]) == (t.get("lead") or t["id"], owner) for w in self.live):
            return {"status": "gone", "address": None, "detail": "no rex-agents pane"}
        got = self.session(conv) if conv else {"status": "unknown", "detail": "no conversation recorded"}
        detail = {"gone": "pane live, no Reason session"}.get(got["status"], got.get("detail"))
        return dict({"status": "live", "address": got.get("address")}, **({"detail": detail} if detail else {}))


def read_ledger(ledger, contacts, rows, events, problems, objects):
    env = dict(os.environ, LEDGER_DIR=ledger)
    name = Path(ledger).name
    found = effects.read_board(env)
    if found is None:
        problems.append(f"{ledger}: ledger read failed")
        return
    inbox = read_json(lambda d: isinstance(d, list), "ledger", "inbox", "--all", "--json", env=env)
    if inbox is None:
        problems.append(f"{ledger}: ledger inbox read failed: its alerts are not shown")
    tasks = {t.get("id"): t for t in found["tasks"]}
    for t, _, _, _ in effects.open_rows(found):
        f = t.get("fields") or {}
        url = f.get("pr") or ""
        key = prstate.pr_key(url)
        if not key:
            continue
        try:
            conv = f.get("lead_conversation")
            if not conv and f.get("runner") != "hc":
                conv = worker_conversation(f.get("owner") or "", t.get("lead") or t["id"])
            row = rows.setdefault(key, new_row(key, url))
            row["watch"].append(dict(contacts.lead(ledger, t, conv), how="ledger task", ledger=name, task=t["id"],
                                     state=t.get("state"), conv=conv or "", name=t.get("lead") or t["id"],
                                     worktree=f.get("worktree") or ""))
            row["snapshot"] = row["snapshot"] or board.last(objects or {}, url)
        except (KeyError, TypeError, AttributeError) as exc:
            problems.append(f"{name} {t.get('id')}: skipped, bad data: {exc!r}")
    for i in inbox or []:
        if not isinstance(i, dict) or i.get("from") != "heartbeat":
            continue
        key = i.get("key") or ""
        subject = key[6:].rpartition("#")[0].partition(":")[2] if key.startswith("alert:") else ""
        t = tasks.get(i.get("task") or subject.split("@")[0]) or {}
        events.append({"at": i.get("at") or "", "kind": "alert" if subject else "ask", "ledger": name,
                       "alert": key[6:].rpartition("#")[0] if subject else "",
                       "task": t.get("id") or i.get("task") or "", "pr": prstate.pr_key((t.get("fields") or {}).get("pr")),
                       "status": i.get("status") or "", "text": prstate.one_line(i.get("text"))})
    read_wakes(Path(ledger) / "wakes.jsonl", name, events)


def read_wakes(path, where, events):
    lines = jsonl(path)
    wakes = {r.get("id"): r for r in lines if r.get("kind") == "wake"}
    for r in lines:
        if r.get("kind") == "wake":
            events.append({"at": r.get("at") or "", "kind": "wake", "ledger": where, "task": r.get("task") or "",
                           "pr": prstate.pr_key(r.get("pr")), "id": r.get("id"), "sha": r.get("sha") or "",
                           "via": r.get("via") or "", "to": r.get("to") or r.get("lead") or "",
                           "text": f"WAKE {'+'.join(r.get('flags') or [])} @ {(r.get('sha') or '')[:7]} to "
                                   f"{r.get('to') or r.get('lead') or '-'} via {r.get('via') or '-'}"})
        elif r.get("kind") == "outcome":
            w = wakes.get(r.get("wake")) or {}
            events.append({"at": r.get("at") or "", "kind": "outcome", "ledger": where, "task": w.get("task") or "",
                           "pr": prstate.pr_key(w.get("pr")), "wake": r.get("wake"), "text": outcome_text(r)})


def outcome_text(r):
    parts = [f"{r.get('state') or '?'}", "pushed" if r.get("pushed") else "no push"]
    parts += [f"cleared {'+'.join(r['cleared'])}"] if r.get("cleared") else []
    parts += [f"still {'+'.join(r['still'])}"] if r.get("still") else []
    after = r.get("after_s")
    return "outcome: " + ", ".join(parts) + (f" after {prstate.ago(after)}" if isinstance(after, int) else "")


def new_row(key, url):
    return {"key": key, "url": url, "watch": [], "snapshot": None, "durable": []}


def walked_to_first_active(subs, owner):
    order = ingress.walk(subs, owner)
    stop = next((i + 1 for i, s in enumerate(order) if s["status"] == "active"), len(order))
    return {s["owner"] for s in order[:stop]}


def read_restate(rows, snaps, contacts, objects):
    for (kind, key), state in sorted(objects.items()):
        if kind not in ("PR", "Branch"):
            continue
        subs = ingress.subscribers(state)
        if not subs:
            continue
        reached = walked_to_first_active(subs, state.get("owner"))
        repo, _, branch = key.partition(" ")
        if kind == "PR":
            url, snap = key, next((s for s in snaps if prstate.pr_key(s.get("url")) == key), None)
        else:
            pushes = [s["push"] for s in subs if isinstance(s.get("push"), dict) and isinstance(s["push"].get("at"), int)]
            snap = find_pr(snaps, repo, branch, max(pushes, key=lambda p: p["at"]).get("sha") if pushes else None)
            url = f"https://github.com/{repo}/tree/{branch}"
        row_key = key if kind == "PR" else (prstate.pr_key(snap["url"]) if snap else None) or url
        if row_key not in rows and ((snap or {}).get("state") in ("CLOSED", "MERGED") or state.get("ended")):
            continue
        row = rows.setdefault(row_key, new_row(row_key, snap["url"] if snap and kind == "Branch" else url))
        row["snapshot"] = row["snapshot"] or snap
        row["durable"].append(dict({k: state[k] for k in ("owner", "pending", "ended", "missed") if k in state},
                                   object=kind, key=key, timeline=ingress.timeline(kind, key)))
        for s in subs:
            via, subscription = s.get("via"), s.get("status") if isinstance(s.get("status"), str) else "unknown"
            mine = objects.get(("Owner", s["owner"]))
            wake = prstate.owner_marks(mine, key).get("wake") if kind == "PR" else None
            contact = contacts.herdr(s) if s.get("hc_name") else contacts.session(s["conv"])
            row["watch"].append(dict(contact, how=f"restate:{via}" if isinstance(via, str) and via
                                     else "restate", subscription=subscription, conv=s["conv"],
                                     worktree=s.get("worktree") if isinstance(s.get("worktree"), str) else "",
                                     owner=s["owner"] == state.get("owner"),
                                     woken=s["owner"] in reached if kind == "PR" else subscription == "active",
                                     since=s.get("since"), push=s.get("push"), offline=s.get("offline"),
                                     **({"timeline": ingress.timeline("Owner", s["owner"]),
                                         "owner_wake": wake if isinstance(wake, dict) else None} if mine else {})))


def find_pr(snaps, repo, branch, sha):
    """A branch's PR: the last read of it at the pushed sha, else the newest open one.
    An ended PR at another sha is an older PR on a reused branch."""
    hits = [s for s in snaps if s.get("branch") == branch and (s.get("head_repo") or repo_of(s.get("url"))).lower() == repo
            and (s.get("sha") == sha or s.get("state") == "OPEN")]
    hits.sort(key=lambda s: (s.get("sha") == sha, s.get("state") == "OPEN", s.get("read_at") or ""))
    return hits[-1] if hits else None


def report():
    found = effects.ledgers()[1]
    problems, events, rows = [], [], {}
    try:
        objects, restate = board.read(), "ok"
    except ingress.Error as exc:
        objects, restate = None, f"unreachable: {exc}"
        problems.append(f"restate {restate}: its subscribers and PR states are not shown")
    contacts = Contacts(problems)
    for ledger in found:
        read_ledger(ledger, contacts, rows, events, problems, objects)
    if objects is not None:
        snaps = [s for kind, key in objects if kind == "PR" and (s := board.last(objects, key))]
        read_restate(rows, snaps, contacts, objects)
    last = {}
    outcomes = {e["wake"]: e for e in events if e["kind"] == "outcome"}
    for e in events:
        if e["kind"] == "wake" and e["pr"] and e["at"] >= (last.get(e["pr"]) or {}).get("at", ""):
            last[e["pr"]] = dict(e, outcome=(outcomes.get(e["id"]) or {}).get("text") or "open: no outcome yet")
    alerts = {}
    for e in events:
        if e["kind"] == "alert" and e["status"] == "open" and e["pr"]:
            alerts.setdefault(e["pr"], []).append(e["alert"])
    out = []
    for key, row in rows.items():
        out.append(finish(row, last.get(key), alerts.get(key) or []))
    out.sort(key=lambda r: (not r["flags"], not r["state"], r["label"].lower()))
    events.sort(key=lambda e: e["at"], reverse=True)
    return out, events, problems, restate


def finish(row, wake, alerts):
    s = row["snapshot"] or {}
    m = prstate.URL.search(row["url"])
    label = f"{m[1]}/{m[2]}#{m[3]}" if m else row["url"].split("github.com/", 1)[-1].replace("/tree/", ":")
    hows = [w["how"] for w in row["watch"]]
    for w in row["watch"]:
        w.setdefault("woken", w["how"] == "ledger task")
    flags = [f"{w['how']} owner {w['status']}" for w in row["watch"]
             if w["woken"] and w.get("status") in ("gone", "unknown") and s.get("state", "OPEN") == "OPEN"]
    flags += [f"{w['how']} owner has no Reason session" for w in row["watch"]
              if w["woken"] and w.get("detail") == "pane live, no Reason session" and s.get("state", "OPEN") == "OPEN"]
    return {
        "key": row["key"], "url": row["url"] if m else "", "label": label, "number": int(m[3]) if m else None,
        "title": s.get("title") or "", "branch": s.get("branch") or next(
            (w.get("branch") for w in row["watch"] if w.get("branch")), ""),
        "sha": s.get("sha") or "", "state": s.get("state") or "", "checked_at": s.get("read_at") or "",
        "checks": (s.get("checks") or {}).get("rollup") or "", "review": s.get("review") or "",
        "mergeable": s.get("mergeable") or "", "flags_pr": s.get("flags") or [], "threads": len(s.get("threads") or []),
        "watch": row["watch"], "durable": row["durable"], "how": " + ".join(dict.fromkeys(hows)),
        "push": {"sha": s.get("sha") or "", "at": s.get("committed_at") or ""},
        "wake": wake, "alerts": alerts, "flags": flags,
    }


def watcher(w):
    return (w["how"] + (f" {w['ledger']}/{w['task']}" if w.get("task") else "") + (" (owner)" if w.get("owner") else "")
            + (f" {w['subscription']}" if w.get("subscription") else "") + ("" if w.get("woken") else " (not woken)"))


def line(r):
    parts = [r["label"], ",".join(r["flags"]).upper() or ("ok" if r["state"] else "no PR read")]
    parts += [f"{watcher(w)} {w.get('status') or '-'} {w.get('conv') or '-'} {w.get('address') or ''}".rstrip()
              for w in r["watch"]]
    if r["state"]:
        parts.append(f"{r['state']} checks {r['checks']} review {r['review']} "
                     f"flags {'+'.join(r['flags_pr']) or '-'} threads {r['threads']}")
    if r["wake"]:
        parts.append(f"last {r['wake']['text']} at {r['wake']['at']} ({r['wake']['outcome']})")
    parts += [f"alert {a}" for a in r["alerts"]]
    for d in r["durable"]:
        p = d.get("pending")
        parts.append(f"{d['object']} timeline {d['timeline']}" + (
            f" pending {p.get('key') or '-'} to {p.get('to') or '-'}" if isinstance(p, dict) else ""))
    return "  ".join(parts)


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="color-scheme" content="light dark">
<title>cos watches</title>
<style>
:root{--bg:#fff;--fg:#1a1a1a;--muted:#5f5f5f;--line:#d8d8d8;--accent:#2457c5;--ok:#1d7a3a;--bad:#b3261e;--badbg:#fdecea;
--warn:#9a6700}
@media (prefers-color-scheme: dark){:root{--bg:#121212;--fg:#e8e8e8;--muted:#a0a0a0;--line:#363636;--accent:#8ab4ff;
--ok:#6fcf8f;--bad:#ff8a80;--badbg:#3a1d1b;--warn:#e3b341}}
*{box-sizing:border-box}
body{margin:0;font:14px/1.4 -apple-system,system-ui,sans-serif;background:var(--bg);color:var(--fg)}
header{position:sticky;top:0;background:var(--bg);border-bottom:1px solid var(--line);padding:.6rem 1rem;z-index:1;
display:flex;gap:1rem;align-items:center;flex-wrap:wrap}
main{padding:0 1rem 2rem}
h2{font-size:1rem;margin:1rem 0 .4rem}
table{border-collapse:collapse;width:100%}
th,td{text-align:left;vertical-align:top;padding:.4rem .5rem;border-bottom:1px solid var(--line);overflow-wrap:anywhere}
th{font-size:.8em;color:var(--muted);font-weight:600}
tr.bad td{background:var(--badbg)}
.flag{color:var(--bad);font-weight:700}
.live{color:var(--ok);font-weight:600}.gone{color:var(--bad);font-weight:700}.unknown{color:var(--warn);font-weight:600}
.meta{color:var(--muted);font-size:.85em}
code{font:12px ui-monospace,monospace}
a{color:var(--accent)}
button,select{font:inherit;min-height:32px;padding:.2rem .7rem;border-radius:6px;border:1px solid var(--line);
background:transparent;color:inherit}
button:focus-visible,select:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
#status{color:var(--bad)}
ol{list-style:none;margin:0;padding:0}
ol li{padding:.3rem 0;border-bottom:1px solid var(--line)}
</style></head><body>
<header><strong>cos watches</strong><span class="meta" id="count"></span>
<button id="refresh">Refresh</button><span class="meta" id="when"></span><span id="status" role="status"></span></header>
<main>
<h2>Watched PRs</h2>
<table><thead><tr><th>PR</th><th>Watched by · owner session</th><th>PR state</th><th>Last push</th><th>Last WAKE</th></tr></thead>
<tbody id="rows"></tbody></table>
<h2>Events <label class="meta">PR <select id="filter"><option value="">all</option></select></label></h2>
<ol id="events"></ol>
</main>
<script>
const token = new URLSearchParams(location.search).get("t") || "";
const $ = id => document.getElementById(id);
let data = {rows: [], events: []};
function el(tag, text, cls) { const e = document.createElement(tag); if (text) e.textContent = text; if (cls) e.className = cls; return e; }
function link(url, text) { const a = el("a", text); a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer"; return a; }
function cell(...parts) { const td = el("td"); parts.filter(p => p).forEach((p, i) => { if (i) td.append(el("br")); td.append(p); }); return td; }
function meta(text) { return text ? el("span", text, "meta") : null; }
function rowEl(r) {
  const tr = el("tr"); if (r.flags.length) tr.className = "bad";
  const pr = el("div");
  pr.append(/^https:\\/\\//.test(r.url) ? link(r.url, r.label) : el("strong", r.label));
  r.durable.forEach(d => { pr.append(" "); pr.append(link(d.timeline, d.object + " invocations")); });
  const w = r.wake;
  const flags = r.flags.length ? el("span", r.flags.join(" · "), "flag") : null;
  const owners = el("td");
  r.watch.forEach(x => {
    const div = el("div"), head = el("div");
    head.append(el("strong", x.how), " " + (x.task ? x.ledger + "/" + x.task + " (" + x.state + ") " : ""),
                x.owner ? el("span", " owner", "meta") : "", x.subscription ? el("span", " " + x.subscription, "meta") : "", el("span", " " + (x.status || "-"), x.status || ""), (x.address ? " " + x.address : "") + (x.detail ? " (" + x.detail + ")" : ""),
                x.woken ? "" : el("span", " not woken", "meta"));
    if (x.timeline) { head.append(" "); head.append(link(x.timeline, "Owner invocations")); }
    div.append(head);
    [x.conv ? el("code", x.conv) : null, meta(x.worktree)].filter(p => p).forEach(p => { const d = el("div"); d.append(p); div.append(d); });
    div.style.marginBottom = ".35rem";
    owners.append(div);
  });
  tr.append(
    cell(pr, flags, meta(r.title), meta(r.branch)),
    owners,
    cell(r.state ? el("span", r.state + " · checks " + r.checks + " · review " + r.review) : meta("not read yet"),
         r.state ? meta("mergeable " + (r.mergeable || "-") + " · flags " + (r.flags_pr.join("+") || "-") + " · threads " + r.threads) : null,
         r.sha ? el("code", r.sha.slice(0, 12)) : null, meta(r.checked_at ? "read " + r.checked_at : ""),
         ...r.alerts.map(a => el("span", "alert " + a, "flag"))),
    cell(r.push.sha ? el("code", r.push.sha.slice(0, 12)) : null, meta(r.push.at)),
    cell(w ? el("span", w.text) : meta("none"), w ? meta(w.at) : null, w ? meta(w.outcome) : null));
  return tr;
}
function render() {
  $("rows").replaceChildren(...data.rows.map(rowEl));
  const pick = $("filter").value, keep = new Set(data.rows.map(r => r.key));
  $("filter").replaceChildren(new Option("all", ""), ...data.rows.map(r => new Option(r.label, r.key)));
  $("filter").value = keep.has(pick) ? pick : "";
  const shown = data.events.filter(e => !$("filter").value || e.pr === $("filter").value);
  $("events").replaceChildren(...shown.map(e => {
    const li = el("li"), row = data.rows.find(r => r.key === e.pr);
    li.append(el("span", e.at + " ", "meta"), el("strong", e.kind), " " + (row ? row.label : e.task || "-") + " · " + e.text,
              el("span", " " + e.ledger + (e.status ? " · " + e.status : ""), "meta"));
    return li;
  }));
  const bad = data.rows.filter(r => r.flags.length).length;
  $("count").textContent = data.rows.length + " PRs · " + bad + " flagged · " + data.events.length + " events";
}
async function load() {
  try {
    const r = await fetch("/data", {headers: {"X-Cos-Token": token}});
    if (!r.ok) { $("status").textContent = "cannot read: HTTP " + r.status + " " + (await r.text()) + "; rows below are old"; return; }
    data = await r.json();
  } catch (e) { $("status").textContent = "cannot read: " + e + "; rows below are old"; return; }
  $("status").textContent = (data.problems || []).join("; ");
  $("when").textContent = "read " + new Date().toLocaleTimeString() + " · refreshes every " + Math.round(data.interval) + "s";
  render();
}
$("refresh").onclick = load;
$("filter").onchange = render;
load();
setInterval(load, (INTERVAL) * 1000);
</script></body></html>
"""


class Page(review_queue.Page):
    """Read-only: the queue page's token and Host checks, and no POST."""

    def do_GET(self):
        url = urlsplit(self.path)
        token = (parse_qs(url.query).get("t") or [""])[0] or self.headers.get("X-Cos-Token") or ""
        if not self.allowed(token):
            return self.reply(403, {"ok": False, "message": "forbidden"})
        if url.path == "/":
            return self.reply(200, PAGE.replace("(INTERVAL)", str(INTERVAL_S)).encode(), "text/html; charset=utf-8")
        if url.path == "/data":
            try:
                rows, events, problems, restate = report()
            except Exception as exc:  # bad state must show on the page, not drop the connection
                return self.reply(500, {"ok": False, "message": f"cos watches failed: {exc!r}"})
            return self.reply(200, {"rows": rows, "events": events, "problems": problems, "restate": restate,
                                    "interval": INTERVAL_S})
        self.reply(404, {"ok": False, "message": "not found"})

    def do_POST(self):
        self.reply(405, {"ok": False, "message": "read-only"})


def serve(port):
    server = HTTPServer(("127.0.0.1", port), Page)
    port = server.server_address[1]
    Page.token, Page.hosts = secrets.token_urlsafe(24), {f"127.0.0.1:{port}", f"localhost:{port}"}
    print(f"cos watches: serving http://127.0.0.1:{port}/?t={Page.token} (Ctrl-C stops it)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def main(argv):
    p = argparse.ArgumentParser(prog="cos watches", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--json", action="store_true", help="print the rows and events as JSON")
    p.add_argument("--serve", action="store_true", help="serve them as a local page")
    p.add_argument("--port", type=int, default=0, help="the page's port (default: any free one)")
    a = p.parse_args(argv)
    if a.serve:
        return serve(a.port)
    rows, events, problems, restate = report()
    if a.json:
        print(json.dumps({"rows": rows, "events": events, "problems": problems, "restate": restate}, indent=2))
    else:
        print("\n".join(line(r) for r in rows) or "no watched PRs")
    for problem in problems:
        print(f"cos watches: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
