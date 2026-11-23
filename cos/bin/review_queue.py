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

cos decide appends one decision event to the item's ledger (ledger decide, as human: kind, id,
verdict, reason, the PR head sha, time), then acts:
  ask, alert       approve or reject answers its inbox item with the verdict and reason
  ready, stalled   approve prints the PR to merge on GitHub (it never merges); reject sends the
                   reason to the task's lead as the heartbeat delivers (its live session, else
                   reopened with it; a lead it cannot reach gets an inbox item and cos decide
                   exits 1, so you tell it). One approve or reject per item and head: either
                   leaves the queue until the PR's head moves
  prompt           records only and prints the pane; it never answers a prompt
  note             records only, on any kind
An id not in the queue now (unknown, or no longer waiting) is refused and nothing is written.
reject and note need --reason. Only the human decides: cos decide, and the page's writes, refuse
inside an agent (LEDGER_AS, COS_CHIEF_TOKEN, CLAUDECODE or CODEX_THREAD_ID set) and write nothing;
cos queue reads for anyone.

--serve serves the same queue on 127.0.0.1 (port N, default any free one) with approve, reject
and note, through the same code as cos decide. Every request needs the token printed in its
URL and a Host of 127.0.0.1:<port> or localhost:<port>; a decision also needs a matching Origin
and a JSON body. Anything else gets 403.

Runs under the system python3 (3.9); stdlib only.
"""

import argparse
import hmac
import json
import os
import secrets
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import heartbeat
import prstate
from heartbeat import read_json, run

RANK = {"prompt": 1, "ask": 2, "alert": 2, "ready": 3, "stalled": 4}
# The item a decision alert stands for: when the queue lists that, the alert adds nothing.
COVERS = {"pr-ready": "ready", "waiting": "prompt", "human-wait": "ask"}
VERDICTS = ("approve", "reject", "note")
# Only the human decides: a decision refuses to run where one of these says an agent runs it.
AGENT_MARKERS = (("LEDGER_AS", "a lead"), ("COS_CHIEF_TOKEN", "a chief"), ("CLAUDECODE", "a Claude Code session"),
                 ("CODEX_THREAD_ID", "a Codex session"))
REJECTED = ("cos decide: the human rejected your PR {pr} @ {sha}: {reason}\n"
            "Treat it as a review that requested changes: fix what it names, record the correction "
            '(ledger say "$LEDGER_AS" "lesson: ..."), push once, then end your turn.')


def ledger_items(ledger, live, reads):
    """The queue items of one ledger, unranked; None when its ledger read fails. live is
    None when the Rex read failed: no prompt item then."""
    env = dict(os.environ, LEDGER_DIR=ledger)
    board = heartbeat.read_board(env)
    inbox = read_json(lambda d: isinstance(d, list), "ledger", "inbox", "--all", "--json", env=env)
    if board is None or inbox is None:
        return None
    name, items = Path(ledger).name, []
    prs = prstate.load(Path(ledger) / "pr-state.json").get("prs") or {}
    tasks = {t.get("id"): t for t in board["tasks"]}
    sent = prstate.load(Path(ledger) / "heartbeat-sent.json")
    covered = set()  # decided items: off the queue, and their alerts with them

    def add(kind, ref, t, at, ask, **extra):
        t = t or {}
        items.append({"id": f"{name}:{kind}:{ref}", "ledger": name, "dir": ledger, "kind": kind,
                      "task": t.get("id"), "lead": t.get("lead") or t.get("id"), "at": at or "",
                      "pr": (t.get("fields") or {}).get("pr") or "", "ask": prstate.one_line(ask),
                      "sha": "", "t": t, **extra})

    for t, after, _, _ in heartbeat.open_rows(board):
        try:
            f = t.get("fields") or {}
            if live is not None and f.get("kind") != "solo":
                mine, records = heartbeat.lead_pane(t, live, reads, env)
                if records is not None and heartbeat.classify(records) == "waiting_input":
                    r = heartbeat.root(records)
                    add("prompt", t["id"], t, r.get("updated_at"), f"prompt: {r.get('msg') or '-'}",
                        session=mine[0]["session"], block=mine[0]["block"])
            url, s = f.get("pr") or "", prs.get(t["id"]) or {}
            # As cos board reads the snapshot: an entry for this task's PR that read.
            if not url or s.get("read_failed") or not s.get("sha") or s.get("task_url", url) != url \
                    or s.get("state") != "OPEN":
                continue
            line = f"#{s['number']} {s['title']} (review {s['review']}, checks {s['checks']['rollup']})"
            if decided(t["id"], s["sha"], env):
                covered.update((f"{name}:ready:{t['id']}", f"{name}:stalled:{t['id']}"))
                continue
            updated = prstate.epoch(s.get("updated_at") or "")
            if s.get("ready"):
                # As the heartbeat holds its ready notice: until its predecessor (after) is done, and
                # for a lead's PR until the heartbeat's last cos evidence verdict passed at this head.
                ev = prstate.evidence(sent, url)
                if after == "-" and (f.get("kind") == "solo" or (ev and ev["ok"] and ev["sha"] == s["sha"])):
                    add("ready", t["id"], t, s.get("committed_at") or s.get("updated_at"), f"merge {line}",
                        sha=s["sha"])
            elif not s.get("flags") and updated is not None and time.time() - updated >= heartbeat.STALLED_S:
                add("stalled", t["id"], t, s.get("updated_at"), f"no GitHub activity: {line}", sha=s["sha"])
        except (KeyError, TypeError, AttributeError) as exc:  # one task's bad data skips only it
            print(f"cos queue: {name} {t.get('id')}: skipped, bad data: {exc!r}", file=sys.stderr)
    listed = covered | {i["id"] for i in items}
    for i in inbox:
        if not isinstance(i, dict) or i.get("status") != "open":
            continue
        if i.get("to") == "human":
            add("ask", f"#{i.get('n')}", tasks.get(i.get("task")), i.get("at"), i.get("text"), n=i.get("n"))
        elif i.get("from") == "heartbeat" and i.get("to") == "driver" and (i.get("key") or "").startswith("alert:"):
            alert = i["key"][6:].rpartition("#")[0]  # the key is alert:<alert>#<occurrence>
            kind, _, ref = alert.partition(":")
            if kind in COVERS and f"{name}:{COVERS[kind]}:{ref}" not in listed:
                add("alert", f"#{i.get('n')}", tasks.get(ref), i.get("at"), i.get("text"), n=i.get("n"))
    return items


def decided(task, sha, env):
    """Whether the human approved or rejected the task's PR at head sha: until a push, it waits on
    them no longer (the merge, or the lead). A failed read decides nothing."""
    shown = read_json(lambda d: isinstance(d, dict), "ledger", "show", task, "--json", env=env) or {}
    return any(e.get("kind") == "decision" and e.get("v") == 3 and e.get("sha") == sha
               and e.get("verdict") in ("approve", "reject") for e in shown.get("history") or [])


def queue(only=None):
    """(ranked items, problems, live workers) across every ledger, or only the ledger named."""
    root, found = heartbeat.ledgers()
    found = [d for d in found if only in (None, Path(d).name)]
    problems, items, reads = [], [], {}
    live = heartbeat.live_workers() if found else []
    if live is None:
        problems.append("rex-agents status --all failed: leads waiting on a prompt are not listed")
    for ledger in found:
        got = ledger_items(ledger, live, reads)
        if got is None:
            problems.append(f"{ledger}: ledger read failed")
        items += got or []
    now = time.time()
    items.sort(key=lambda i: (RANK[i["kind"]], prstate.epoch(i["at"]) or now))
    for n, i in enumerate(items, 1):
        at = prstate.epoch(i["at"])
        i.update(rank=n, age_s=None if at is None else max(0, int(now - at)),
                 age="-" if at is None else prstate.ago(now - at))
    return items, problems, live


def public(item):
    """The item as --json and the page show it."""
    return {k: v for k, v in item.items() if k not in ("t", "dir")}


def show(items):
    lines = [f"{i['rank']:>2}. {i['id']}  {i['age']}  {i['task'] or '-'}  {i['pr'] or '-'}  {i['ask']}"
             for i in items]
    return "\n".join(lines) or "queue empty: nothing needs you"


def agent():
    """Why this process runs inside an agent, else None."""
    return next((f"{key} is set ({who})" for key, who in AGENT_MARKERS if os.environ.get(key)), None)


def decide(qid, verdict, reason):
    """Record the human's decision on queue item qid, then act on it: (exit status, text).
    3 when an agent runs it: only the human decides."""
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
    # Every later ledger and heartbeat call is on this ledger; a --serve process then reads
    # the ledgers it read before.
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


def act(item, qid, verdict, reason, live):
    """decide's writes and delivery, on the item's ledger."""
    kind, t = item["kind"], item["t"]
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
        return 1, f"cos decide: ledger decide failed, nothing recorded: {(err or out).strip()}"
    lines = [f"recorded #{seq} in {item['ledger']}: {verdict} {qid}"]
    if answer:
        lines.append(f"answered inbox item #{item['n']}: {verdict}: {reason}".rstrip(": "))
    elif kind in ("ready", "stalled") and verdict == "approve":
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


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="color-scheme" content="light dark">
<title>cos queue</title>
<style>
:root{--bg:#fff;--fg:#1a1a1a;--muted:#5f5f5f;--line:#d8d8d8;--sel:#eaf0ff;--accent:#2457c5;--ok:#1d7a3a;--bad:#b3261e}
@media (prefers-color-scheme: dark){:root{--bg:#121212;--fg:#e8e8e8;--muted:#a0a0a0;--line:#363636;--sel:#1c2640;
--accent:#8ab4ff;--ok:#6fcf8f;--bad:#ff8a80}}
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
</style></head><body>
<header><strong>cos queue</strong> <span class="meta" id="count"></span>
<div class="meta"><kbd>j</kbd>/<kbd>k</kbd> move · <kbd>a</kbd> approve · <kbd>r</kbd> reject ·
<kbd>n</kbd> note · <kbd>/</kbd> reason · <kbd>Esc</kbd> leave the reason box</div></header>
<main><ol id="items" aria-label="queue"></ol><p id="empty" class="meta" hidden>Nothing needs you.</p></main>
<footer><label for="reason" class="meta" style="flex:1 1 100%">Reason (needed for reject and note)</label>
<textarea id="reason"></textarea>
<button data-v="approve">Approve</button><button data-v="reject">Reject</button><button data-v="note">Note</button>
<div id="status" role="status" aria-live="polite"></div></footer>
<script>
const token = new URLSearchParams(location.search).get("t") || "";
const $ = id => document.getElementById(id);
let items = [], sel = 0, busy = false;
function say(text, bad) { $("status").textContent = text; $("status").style.color = bad ? "var(--bad)" : "var(--ok)"; }
function render() {
  const ol = $("items");
  ol.replaceChildren();
  items.forEach((it, i) => {
    const li = document.createElement("li");
    li.className = i === sel ? "sel" : "";
    li.setAttribute("aria-current", i === sel ? "true" : "false");
    const top = document.createElement("div"), kind = document.createElement("span");
    kind.className = "kind";
    kind.textContent = it.rank + ". " + it.kind;
    top.append(kind, " " + (it.task || "-") + " · " + it.age);
    const ask = document.createElement("div");
    ask.textContent = it.ask;
    const meta = document.createElement("div");
    meta.className = "meta";
    meta.append(it.id);
    if (/^https:\\/\\//.test(it.pr)) {
      const a = document.createElement("a");
      a.href = it.pr; a.textContent = it.pr; a.target = "_blank"; a.rel = "noopener noreferrer";
      meta.append(" · ", a);
    }
    li.append(top, ask, meta);
    li.onclick = () => { sel = i; render(); };
    ol.append(li);
  });
  $("empty").hidden = items.length > 0;
  $("count").textContent = items.length + (items.length === 1 ? " item" : " items");
  if (ol.children[sel]) ol.children[sel].scrollIntoView({block: "nearest"});
}
async function load() {
  const r = await fetch("/items", {headers: {"X-Cos-Token": token}});
  if (!r.ok) { say("cannot read the queue: HTTP " + r.status, true); return; }
  const d = await r.json();
  items = d.items || [];
  sel = Math.min(sel, Math.max(items.length - 1, 0));
  render();
  if (d.problems && d.problems.length) say(d.problems.join("; "), true);
}
async function decide(verdict) {
  const it = items[sel];
  if (!it) return;
  const reason = $("reason").value.trim();
  if (verdict !== "approve" && !reason) { say("A " + verdict + " needs a reason.", true); $("reason").focus(); return; }
  if (busy) return;
  busy = true;
  try { await send(it, verdict, reason); } finally { busy = false; }
}
async function send(it, verdict, reason) {
  const r = await fetch("/decide", {method: "POST", body: JSON.stringify({id: it.id, verdict, reason}),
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
                "/": () => $("reason").focus()};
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
            items, problems, _ = queue()
            return self.reply(200, {"items": [public(i) for i in items], "problems": problems})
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
            qid, verdict, reason = body["id"], body["verdict"], body.get("reason") or ""
            if not all(isinstance(x, str) for x in (qid, verdict, reason)):
                raise TypeError
        except (ValueError, KeyError, TypeError):
            return self.reply(400, {"ok": False, "message": "expected JSON {id, verdict, reason}"})
        code, text = decide(qid, verdict, reason)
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
