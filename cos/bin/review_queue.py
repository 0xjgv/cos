#!/usr/bin/env python3
"""cos queue and cos decide: one ranked queue of what needs the human, and each decision on it
recorded as a ledger event; and cos merge, a chief's own merge of a ready PR in it.

  cos queue [--json]                                  print the queue
  cos queue --serve [--port N]                        serve it as a local page for batch review
  cos queue --next                                    decide it one item at a time, one keystroke each
  cos decide <id> approve|reject|note [--reason <text>]
  cos merge <PR url>                                  the chief merges a ready PR of its ledger

The queue reads every ledger cos board --all walks (beside $LEDGER_DIR, else under
${COS_STATE:-${XDG_STATE_HOME:-~/.local/state}/cos}): each one's board and inbox, and the leads' panes
from Rex; and, from this machine's wakes.db (wakes.read), each task's PR as cos serve's loop last read it (its PR
doc's last), and the cos watch PRs' docs. When
wakes.db cannot be read, the ready, stalled and cos watch items are left out, and the exit is 1.
No gh call and no write. Ranked:
  1. prompt   a lead whose pane waits on a prompt (Rex program_status blocked), oldest first
  2. ask      an inbox item open for the human, oldest first
  3. ready    a PR ready to merge (approved or no review required, checks green, mergeable,
              nothing open), oldest head first, and, on a task with one of gated's fields, its head
              verified (verify.judge, as cos evidence judges it), its ask ending, on a task with a check,
              `(verified on <default>@<base sha7>)`, `, <n> behind` after it while the worktree's
              origin/<default> is n > 0 commits past that base (verify.verified_on), then the labels cos
              evidence prints, added after the ask is cut to its length and shown in its merge question
              too; one whose task's held field is its head (the chief sent it back) is marked held; a cos
              watch PR is listed while its PR doc reads it ready and a cos watch subscriber has
              not declined it, as watch:ready:<o/r#n>
  4. stalled  an open PR, not ready, nothing for its lead to fix, no GitHub activity for
              $COS_STALLED_MIN minutes (120), oldest activity first; and at once a ready PR whose
              task has a check, brief, needs_review or done_items field (gated) and a head
              verify.judge does not verify, as not verified at <sha7>: <its first problem>: <line>,
              and a PR whose lead is woken for no more bot review (prstate.capped), as <n> bot review
              rounds, lead not woken: <line>
An open PR whose task's history cannot be read is a stalled item, its history could not be read: ..., ready or
not, and so is a PR with no good read (its history could not be read: <url>). A decision counts for the
PR it names alone, keyed by its change key (keys.change_key: owner and repo in lowercase).
An item's id is <ledger>:<kind>:<task or #n>; it stands while the item does.
An ask carries its options and its whole text; on the page each option is a button (or its number
key) that approves the ask with that option's id as the reason.
An item whose task has a PR carries its last read's diff summary (+/- lines, files, most-changed files)
and the PR's status: ok (ready to merge), pending (checks or review not done), issues (a flag set or
checks failed), merged or closed.
A ready item carries its media, [] for none (a cos watch PR's always): the captures its ledger task's lead's evidence
file (the task's evidence field, else .cos/evidence.json, under its worktree; a regular file, symlinks followed, of
at most 1 MB) lists as {path, kind: still or clip, sha} at its head (7 or more characters of it), each, symlinks
resolved, a regular file under <worktree>/.cos/captures/ of an image (still) or video (clip) type it knows, at most
32 MB, its path UTF-8; the first 4 stills and the first clip, as {kind, path}, the path resolved. A capture missing
or wrong is left out and holds nothing.

cos decide appends one decision event to the item's ledger (ledger decide, as human: kind, id,
verdict, reason, the PR head sha, time), then acts:
  ask              approve or reject answers its inbox item with the verdict and reason, and tells
                   the asker
  ready            approve merges the PR first, as the repo owner's gh account with the repo's
                   default merge method and only at the head the item shows (--match-head-commit),
                   and records nothing when the merge fails or GitHub, read right before it, has
                   it not open, another base or head than the item, or a base that moved over its files since
                   cos verify, or the loop read no base for it; a page decision whose head moved since it showed
                   records nothing
  stalled          approve prints the PR to merge on GitHub and tells the task's lead
  watch:ready      approve merges as above; every verdict is recorded in the PR's doc
                   (wakes.decide, once per head: approve or reject, and each distinct note), which sends a
                   reject's reason to its owner, else the next active subscriber (none reached, or
                   who was told not recorded, which the loop then sends again 10 minutes on, or
                   that record gone after the loop took it: exit 1)
  ready            approve tells the task's lead it merged
  ready, stalled   reject sends the reason to the task's lead. One approve or reject per item and
                   head: either leaves the queue until the PR's head moves
  prompt           records only and prints the pane; it never answers a prompt
  note             records only, on any kind
Telling the asker: an ask's asker is its task's lead, or for a task-less ask (-) or one on a request the ledger's chief.
The same ledger decide write files the message as an inbox item for the asker, keyed
decision:<id>#<seq>; cos decide then sends it to the asker's live session over Reason, else reopens
a gone lead with it, and closes the item once it arrives. An answer that can no longer help (the
lead's task ended, its PR merged or closed) closes its item undelivered and says so. An asker it
cannot reach keeps the item, cos board shows it, and cos decide exits 1, so you tell it. cos decide,
cos queue --next and --serve first retry each such item an earlier run left open (a crash between
the record and the send included). A send holds the ledger's deliver.lock and goes only while its
item is open, so two runs never both send it; a run that dies between a send and its close sends it
again on the next run.
An id not in the queue now (unknown, or no longer waiting) is refused and nothing is written.
reject and note need --reason. Only the human decides: cos decide, and the page's writes, refuse
unless the human runs them (human.py: no agent marker set, no agent CLI among its parents, a terminal)
and write nothing;
cos queue reads for anyone.

cos merge is the chief's: it merges as a ready item's approve does, only a ready PR, not held, that a task of the
chief's own ledger holds, and only in a repo that ~/.config/cos/merges.json does not keep for the human (Corgea/* with
no file; one it cannot read refuses every merge). It writes no decision: the task gets the note `chief merged: <url> @
<sha> (<method>)`. It refuses, with nothing merged or written, a caller that is not that ledger's live chief
(not_chief). Checks and threads are as cos serve's loop last read them; the repo, state, base and head, and
the task's hold and decisions, are read right before the merge. Either merge counts only once GitHub reads the PR
MERGED: one gh only queued there is said to be queued, and nothing is recorded.

The ledger's asker (cos asker, a Claude Code session beside the chief) puts its asks and ready PRs (not held) to
the human with AskUserQuestion, one at a time, each question's text ending [cos <id>] (waiting, questions). cos
claim-hook reads the human's answers from Claude Code's own record of the dialog, never from the model, and decides
each through the same code as cos decide (dialog): an option approves with it; the human's own text approves an ask
with it as the reason, or sends a ready PR back with it; Merge merges at the head the question showed; Hold records
nothing.

--next shows the first item in full (task, PR, the whole ask, its options, the recommended one first)
and reads one keystroke: 1-9 approves with that option, Enter with the recommended one, a approves
(a ready PR after a y; a held one never), r rejects and n notes (each asks its reason), / types a
reason first, s skips it for this run, q quits. It decides through the same code as cos decide,
then shows the next. It keeps nothing but its skips: rerun, it starts at the first open item.

--serve serves the same queue on 127.0.0.1 (port N, default any free one) with approve, reject
and note, through the same code as cos decide, and a board of every open task beside it: needs you
(the queue), lead working (a flag set, or no PR yet), waiting (CI, review, a dependency, a held
merge) and done (merged or closed in the last 24h). Every request needs the token printed in its
URL and a Host of 127.0.0.1:<port> or localhost:<port>; a decision also needs a matching Origin
and a JSON body. Anything else gets 403. A ready row shows its media at its left, each still a thumbnail and the
clip a play link, each opening in a new tab from /media?p=<path>, which sends only a path the last /items reply
listed, while it still resolves to itself; any other path gets 404.

Runs under the system python3 (3.9); stdlib only.
"""

import json
import os
import re
import subprocess
import sys
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path

import board
import effects
import human
import keys
import profiles
import prstate
import restart
import verify
import wakes
from effects import read_json, run
from identities import HARNESSES, owner_hash

RANK = {"prompt": 1, "ask": 2, "ready": 3, "stalled": 4}
TOLD = "decision:"  # the key prefix of an answer's inbox item for its asker
VERDICTS = ("approve", "reject", "note")
WATCH = "watch"
UNREAD = "ledger read failed"  # queue's problem for a ledger it could not read
REJECTED = ("; treat it as changes requested: fix what it names, record the correction "
            '(ledger say {} "lesson: [<class>] <what was wrong> -> <what was right>"), push once, end your turn')
# The asker's questions (questions, dialog): the recommended option's label suffix, a Reject's reason, a merge's label.
RECOMMENDED = " (Recommended)"
REJECTED_HERE = "rejected in the dialog"
# A merge's label and the head it names.
MERGE = re.compile(r"Merge #\d+ @([0-9a-f]{7,40})")
# What a ready PR's question shows its answer acts on: its PR, base and whole head (questions).
# Its trailing space is looked at, not taken, so a label that ends in a look-alike leaves the real one whole.
SHOWN = re.compile(r" (https://\S+) into (\S+) at ([0-9a-f]{40})\.(?= )")
# A ready item's captures (media): each kind's most shown, and the content type of each extension it takes.
MEDIA = {"still": (4, {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
                       ".webp": "image/webp"}),
         "clip": (1, {".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime", ".gif": "image/gif"})}
MEDIA_MAX = 32 << 20  # bytes


def lead_pane(t, live, reads, env=None):
    """(the panes t's owner runs for its lead, their status records when there is one pane, else None)."""
    _, mine = effects.lead_panes(t, live)
    if len(mine) != 1:
        return mine, None
    if mine[0]["block"] not in reads:
        reads[mine[0]["block"]] = effects.pane_records(mine[0], env)
    return mine, reads[mine[0]["block"]]


def send(ledger, t, text, live):
    """(reached, how) of giving text to t's lead: its live session over Reason, else a gone lead reopened with it."""
    owner = (t.get("fields") or {}).get("owner") or ""
    where = "unread"
    if live is not None and owner_hash(owner) is not None:
        named, mine = effects.lead_panes(t, live)
        if len(mine) <= 1 and not (named and not mine):
            where = "live" if mine else "gone"
    # A malformed or disputed conversation is None: it gets an inbox item, never a Reason lookup or a resume.
    conv = effects.lead_conversation(t)
    if where in ("live", "gone") and conv:
        # A gone pane's session may run elsewhere: it gets the text there, never a second copy.
        to = effects.conversation_address(conv)
        if isinstance(to, str) and to and run(effects.REASON, "send", to, text)[0]:
            return True, "sent to its session"
        where = "unread" if to else where  # unread, or live elsewhere and the send failed: never a second copy
    if where == "gone" and conv and effects.resume_lead(ledger, t, text, conv)[0] == "resumed":
        return True, "reopened with it"
    return False, ""


def chief_conversations(ledger):
    """The ledger's live chief's conversations: a Claude Code chief's from its session registry (which follows /clear),
    another harness's from chief.json, which its SessionStart hook writes at the human's first prompt: none before."""
    found = [s["conv"] for s in restart.chief_sessions(ledger)]
    try:
        rec = json.loads((Path(ledger) / "chief.json").read_text())
    except (OSError, ValueError):
        return found
    if not isinstance(rec, dict):
        return found
    kind = next((k for k, h in HARNESSES.items() if h["cli"] == rec.get("harness") and not h["preset_id"]), None)
    live = any(isinstance(p, dict) and isinstance(p.get("pid"), int) and restart.alive(p["pid"], str(p.get("start")))
               for p in rec.get("procs") or [])
    if kind and live and isinstance(rec.get("conv"), str) and rec["conv"]:
        found.append(f"{kind}:{rec['conv']}")
    return found


def send_chief(ledger, text):
    """(reached, how) of giving text to the ledger's live chief over Reason; a send Reason only queued, for a chief
    gone offline, reaches no one. Not reached, how is "Reason failed" when Reason could not be read or its send failed
    for one of the chief's conversations, else ""."""
    failed = False
    for conv in dict.fromkeys(chief_conversations(ledger)):
        got = effects.send(conv, text)
        if got == "delivered":
            return True, "sent to its session"
        failed = failed or got == "unknown"
    return False, "Reason failed" if failed else ""


def ring_held(ledger, n, text=None):
    """(pending, how) of ringing the ledger's live chief with text for inbox item #n, filed with ledger ask --ring, by
    a caller that holds the ledger's deliver.lock (effects.deliver_lock); with no text, the item's own as its ledger
    show under that lock gives it, then (inbox #<n>). Only while that read shows the item open and its ring pending, so
    two rings never both send it; once the chief is reached, ledger rung marks it so no later ring sends it again.
    pending while its ring still waits: no chief reached, or a ledger call failed."""
    env = dict(os.environ, LEDGER_DIR=ledger)

    def cause(err):  # the ledger's last line on stderr: its one-line JSON refusal, under --json
        return (err.strip().splitlines() or ["no output"])[-1]
    ok, out, err = run("ledger", "show", f"#{n}", "--json", "--as", "cos", env=env)
    if not ok:
        return True, f"ledger show #{n} failed: {cause(err)}"
    item = json.loads(out)
    if item["status"] != "open" or item.get("ring") != "pending":
        return False, f"not rung: #{n} is {item['status']}" if item["status"] != "open" else \
            "its chief was rung with it already" if item.get("ring") == "rung" else "not rung: it has no ring"
    reached, how = send_chief(ledger, text or f"{item['text']} (inbox #{n})")
    if not reached:
        return True, how or "no live chief reached"
    ok, _, err = run("ledger", "rung", str(n), "--as", "cos", "--json", env=env)
    # Answered or marked since the read: no later ring sends it either.
    if ok or any(f'"error": "{code}"' in err for code in ("item_closed", "not_pending")):
        return False, "rang its chief"
    return True, f"rang its chief, but ledger rung {n} failed: {cause(err)}"


def ring_item(ledger, n, text=None, wait=True):
    """ring_held of item #n under the ledger's deliver.lock, taken here; with wait false, a lock another run holds is
    not waited for, and the item stays pending."""
    with ExitStack() as held:
        try:
            held.enter_context(effects.deliver_lock(ledger, wait))
        except BlockingIOError:
            return True, "its ledger's deliver.lock is held"
        return ring_held(ledger, n, text)


def moot(t):
    """Why an answer can no longer help t's lead (its task ended, its PR merged or closed), or None."""
    if t.get("state") in ("done", "dropped"):
        return f"its task is {t['state']}"
    url, state = effects.lead_pr(t)
    return f"its PR {url} is {state.lower()}" if state in ("MERGED", "CLOSED") else None


def deliver(ledger, n, t, text, live):
    """(sent | moot | waiting, how) of giving text, held by open inbox item #n, to its asker: t's lead, or the chief
    when t is empty (a task-less ask). Under the ledger's deliver.lock, and only while the item is open, so two runs
    never both send it. The item is closed once the text arrives, or when it can no longer help (moot); an asker
    not reached keeps it (waiting)."""
    env = dict(os.environ, LEDGER_DIR=ledger)
    with effects.deliver_lock(ledger):
        item = read_json(lambda d: isinstance(d, dict), "ledger", "show", f"#{n}", "--json", env=env)
        if item is None or item.get("status") != "open":
            return ("sent", f"item #{n} was closed already: {item.get('answer')}") if item else \
                ("waiting", f"inbox item #{n} cannot be read")
        reached, how = send(ledger, t, text, live) if t else send_chief(ledger, text)
        why = None if reached or not t else moot(t)
        if not reached and why is None:
            return "waiting", f"left as inbox item #{n}, " + ("which it reads only when told" if t else
                                                              "which it reads at its start")
        ok, _, err = run("ledger", "answer", str(n), f"delivered: {how}" if reached else f"not delivered: {why}",
                         "--as", "human", env=env)
    if not ok and "item_closed" not in err:
        how += f", but its item #{n} stays open, so a later run sends it again: {err.strip()}"
    return ("sent", how) if reached else ("moot", why)


def undelivered(i):
    """Whether inbox item i holds an answer for its asker that cos decide left undelivered: a decision: item the human
    filed, which redeliver retries. An earlier build's heartbeat filed decision: items for a reject the human then
    told by hand: not ours."""
    return i.get("from") == "human" and str(i.get("key") or "").startswith(TOLD)


def redeliver():
    """Retry each answer an earlier run left undelivered (an open decision: item); a line for each."""
    lines, live = [], None
    for ledger in effects.ledgers()[1]:
        env = dict(os.environ, LEDGER_DIR=ledger)
        inbox = read_json(lambda d: isinstance(d, list), "ledger", "inbox", "--all", "--json", env=env) or []
        waiting = [i for i in inbox if isinstance(i, dict) and i.get("status") == "open" and undelivered(i)]
        found = effects.read_board(env) if waiting else None
        if found is None:
            lines += [f"{Path(ledger).name}: ledger read failed: its undelivered answers wait"] if waiting else []
            continue
        tasks = {t.get("id"): t for t in found["tasks"]}
        requests = {r.get("id") for r in found.get("requests") or []}
        live = effects.live_workers() if live is None else live
        for i in waiting:
            # The chief's: one recorded for it (to driver), even once its task has a lead; a task-less or request one;
            # and one whose task has no lead now.
            t = tasks.get(i["task"])
            chiefs = i.get("to") == "driver" or not i.get("task") or i["task"] in requests or \
                t is not None and not prstate.has_lead(t)
            t = {} if chiefs else t
            who = "the chief" if chiefs else i["to"]
            if t is None:
                lines.append(f"{Path(ledger).name}: #{i['n']} for {who}: its task {i['task']} is not on the board")
                continue
            with in_ledger(ledger):
                state, how = deliver(ledger, i["n"], t, i.get("text") or "", live)
            lines.append(f"delivered #{i['n']} to {who}: {how}" if state == "sent" else
                         f"closed #{i['n']} for {who} undelivered: {how}" if state == "moot" else
                         f"#{i['n']} for {who} is still undelivered ({how}); tell it yourself, then "
                         f"LEDGER_DIR={ledger} ledger answer {i['n']} told closes it")
    return lines


def report(lines):
    for line in lines:
        print(f"cos queue: {line}", file=sys.stderr)


def ledger_items(ledger, live, reads, objects, claimed=None, target=None, prs_only=False):
    """The ledger's queue items; claimed, when given, gains the PR of each open task, so its cos watch item
    does not bypass the task's decisions. target, when given as (kind, ref), skips unrelated panes, task histories
    and inbox reads while resolving one item. prs_only skips prompts and asks (cos start's queue cap)."""
    env = dict(os.environ, LEDGER_DIR=ledger)
    found = effects.read_board(env)
    need_inbox = not prs_only and (target is None or target[0] == "ask")
    inbox = read_json(lambda d: isinstance(d, list), "ledger", "inbox", "--all", "--json", env=env) if need_inbox else []
    if found is None or inbox is None:
        return None
    name, items = Path(ledger).name, []
    prs = board.reads(objects or {}, found["tasks"])
    tasks = {t.get("id"): t for t in found["tasks"]}
    want_prompt = not prs_only and (target is None or target[0] == "prompt")
    want_pr = target is None or target[0] in ("ready", "stalled")

    def add(kind, ref, t, at, ask, **extra):
        t = t or {}
        url = (t.get("fields") or {}).get("pr") or ""
        s = matched(prs.get(t.get("id")), url)
        items.append({"id": f"{name}:{kind}:{ref}", "ledger": name, "dir": ledger, "kind": kind,
                      "task": t.get("id"), "lead": t.get("lead") or t.get("id"), "at": at or "",
                      "pr": url, "ask": prstate.one_line(ask) + "".join(f"; {x}" for x in extra.get("labels") or []), "sha": "", "diff": s.get("diff"),
                      "status": pr_status(s), "t": t, **extra})

    for t, _, _ in effects.open_rows(found):
        try:
            f = t.get("fields") or {}
            if claimed is not None and keys.change_key(f.get("pr")):
                claimed.add(keys.change_key(f.get("pr")))
            if target is not None and (not (want_prompt or want_pr) or t.get("id") != target[1]):
                continue
            if live is not None and want_prompt:
                mine, records = lead_pane(t, live, reads, env)
                if records is not None and effects.classify(records, time.time()) == "waiting_input":
                    r = effects.root(records)
                    add("prompt", t["id"], t, r.get("updated_at"), f"prompt: {r.get('msg') or '-'}",
                        session=mine[0]["session"], block=mine[0]["block"])
            if not want_pr:
                continue
            url, s = f.get("pr") or "", matched(prs.get(t["id"]), f.get("pr"))
            if not url or s and s.get("state") != "OPEN":
                continue
            line = url
            if s:
                line = f"#{s['number']} {s['title']} (review {s['review']}, checks {s['checks']['rollup']})"
            shown = show_task(t["id"], env)
            if shown is None:
                # Listed rather than hidden, saying why, read of its PR or not: showing the human a PR is safe, and cos
                # start's queue cap counts it.
                print(f"cos queue: {name} {t['id']}: its history could not be read; listed as stalled", file=sys.stderr)
                add("stalled", t["id"], t, s.get("updated_at"), f"its history could not be read: {line}",
                    sha=s.get("sha") or "")
                continue
            if not s:
                continue
            # A decision at this head takes it out.
            if verdicts(s["sha"], url, shown["history"]) & {"approve", "reject"}:
                continue
            updated = prstate.epoch(s.get("updated_at") or "")
            # A ready PR of a task with one of gated's fields reaches the human only once its head is verified, as cos
            # evidence judges it.
            ready = s.get("ready")
            gated, moved = drift(t, shown)
            problems, _, r, labels, _ = (
                (["its task changed while it was read"], [], None, [], "") if ready and moved
                else verify.judge(shown, s) if ready and gated else ([], [], None, [], ""))
            if ready and not problems:
                # The base it was verified on goes in its ask, then the labels, not its title, which the merge
                # question shows: how far behind it is changes as the base moves, and a question that changes is asked
                # again.
                on = verify.verified_on(r, f.get("worktree") or "") if r else None
                ref = keys.change_ref(url, strict=True)
                add("ready", t["id"], t, s.get("committed_at") or s.get("updated_at"),
                    f"merge {line}" + (f" ({on})" if on else ""),
                    sha=s["sha"], held=held(f, s["sha"]), title=s["title"], base=s.get("base") or "",
                    repo="{}/{}".format(*ref[1][:2]) if ref else "", media=media(f, s["sha"]),
                    labels=labels)
            elif problems:
                if not any(p.startswith("base moved: ") for p in problems):  # the next pass flags it
                    add("stalled", t["id"], t, s.get("updated_at"),
                        f"not verified at {s['sha'][:7]}: {problems[0]}: {line}", sha=s["sha"])
            elif s.get("capped") and s["next"] == prstate.cap_line(s):
                add("stalled", t["id"], t, s.get("updated_at"), f"{prstate.cap_line(s)}: {line}", sha=s["sha"])
            elif not s.get("flags") and updated is not None and time.time() - updated >= effects.STALLED_S:
                add("stalled", t["id"], t, s.get("updated_at"), f"no GitHub activity: {line}", sha=s["sha"])
        except (KeyError, TypeError, AttributeError) as exc:
            print(f"cos queue: {name} {t.get('id')}: skipped, bad data: {exc!r}", file=sys.stderr)
    for i in inbox:
        if not isinstance(i, dict) or i.get("status") != "open":
            continue
        if i.get("to") == "human":
            options = [prstate.one_line(o) for o in i.get("options") or [] if isinstance(o, str)]
            # An ask on a request (no board task, so the chief's) still names it.
            add("ask", f"#{i.get('n')}", tasks.get(i.get("task")), i.get("at"), i.get("text"), n=i.get("n"),
                options=[o for o in options if o], text=full(i.get("text")), task=i.get("task"))
    return items


def watch_items(objects, claimed=()):
    """A ready item per cos watch PR whose PR doc reads it ready, not yet decided at its head, with the base its
    last read shows when that read is at the ready head, else none (merge refuses it); a PR an open task of any ledger
    holds (claimed, which queue fills from every ledger) is left to its ledger item."""
    items = []
    for (kind, url), st in sorted(objects.items()):
        if kind != "PR" or url in claimed:
            continue
        try:
            r, m = st.get("ready"), keys.change_ref(url)
            if not m or m[0] != "pr" or not isinstance(r, dict) or not r.get("sha") \
                    or not wakes.watched(wakes.subscribers(st)) \
                    or any(d.get("sha") == r["sha"] and d.get("verdict") in ("approve", "reject")
                           for d in st.get("decisions") or []):
                continue
            last = st.get("last") if isinstance(st.get("last"), dict) else {}
            items.append({"id": "{}:ready:{}/{}#{}".format(WATCH, *m[1]), "ledger": WATCH, "dir": None, "kind": "ready",
                          "task": None, "lead": st.get("owner") or "", "at": r.get("at") or "", "pr": url,
                          "ask": prstate.one_line(f"merge #{r['number']} {r['title']} (review {r['review']}, "
                                                  f"checks {r['checks']})"),
                          "sha": r["sha"], "base": (last.get("base") or "") if last.get("sha") == r["sha"] else "",
                          "diff": r.get("diff"), "t": {}, "media": [],
                          "status": pr_status({"checks": {"rollup": r["checks"]}, "review": r["review"], "ready": True,
                                               "state": "OPEN"})})
        except (KeyError, TypeError, AttributeError) as exc:
            print(f"cos queue: {url}: skipped, bad data: {exc!r}", file=sys.stderr)
    return items


def drift(t, shown):
    """(gated, moved) of task t between the board's read of it and shown, its ledger show: gated, whether either has a
    field that needs its head verified; moved, whether its PR differs, it ended or, gated, its lead or any field does."""
    f, g = t.get("fields") or {}, shown.get("fields") or {}
    gated = any(x.get(k) for x in (f, g) for k in ("check", "brief", "needs_review", "done_items"))
    return gated, bool(g.get("pr") != f.get("pr") or shown.get("state") in ("done", "dropped")
                       or gated and (g != f or shown.get("lead") != t.get("lead")))


def at_head(h, sha):
    """Whether h names head sha: 7 or more of its characters."""
    return len(h) >= 7 and sha.startswith(h)


def held(fields, sha):
    """Whether the chief sent the task's PR back at head sha: the task's held field is that head (at_head)."""
    return at_head(fields.get("held") or "", sha)


def media(fields, sha):
    """A ready item's media: [{kind, path}] of each capture its lead's evidence file (the task's evidence field, under
    its worktree unless absolute, else .cos/evidence.json there; verify.read_regular following symlinks, at most
    verify.EVIDENCE_MAX bytes) lists at head sha (at_head), whose path, symlinks resolved, is UTF-8 and a regular
    file under <worktree>/.cos/captures/ of at most MEDIA_MAX bytes with an extension its kind takes (MEDIA): the first
    of each kind MEDIA allows, in listed order, each path resolved. No worktree, or an evidence file that cannot be
    read so, gives []; an entry that cannot be read so is left out."""
    wt, got = fields.get("worktree"), []
    if not isinstance(wt, str) or not wt:  # Path("") is the chief's own directory
        return got
    try:
        captures = Path(wt).resolve() / ".cos/captures"
        listed = json.loads(verify.read_regular(Path(wt, fields.get("evidence") or ".cos/evidence.json"),
                                                verify.EVIDENCE_MAX, follow=True)) \
            .get("captures") or []
    except (OSError, ValueError, TypeError, AttributeError, RuntimeError):
        return got
    for e in listed if isinstance(listed, list) else []:
        try:
            f, (most, types) = Path(wt, e["path"]).resolve(), MEDIA.get(e["kind"], (0, {}))
            str(f).encode()  # UnicodeEncodeError on a lone surrogate, which the page's encodeURIComponent throws on
            if at_head(e["sha"], sha) and f.suffix.lower() in types and captures in f.parents and f.is_file() \
                    and f.stat().st_size <= MEDIA_MAX and sum(m["kind"] == e["kind"] for m in got) < most:
                got.append({"kind": e["kind"], "path": str(f)})
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError):
            continue
    return got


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
    for t, wait_for, wait_status in rows:
        if (name, t["id"]) in needs:
            continue
        try:
            f = t.get("fields") or {}
            url = f.get("pr") or ""
            s = matched(prs.get(t["id"]), url)
            led = prstate.has_lead(t)
            worker = "unknown" if led else "chief"
            if live is not None and led:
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


def show_task(task, env):
    """The task as ledger show reads it, its fields and its history (its ledger events) from one read, so of one ledger
    revision; None when it cannot be read, which is not no events: its caller waits or skips the task."""
    return read_json(lambda d: isinstance(d, dict) and isinstance(d.get("history"), list), "ledger", "show", task,
                     "--json", env=env)


def verdicts(sha, pr, events):
    """The human's verdicts on a task's PR pr at head sha, from the task's ledger history (events): its decisions keyed
    by that PR (its change key) or by none; a decision event with standing true decides no head."""
    return {e.get("verdict") for e in events
            if e.get("kind") == "decision" and e.get("sha") == sha and not e.get("standing")
            and (not e.get("pr") or keys.change_key(e["pr"]) == keys.change_key(pr))}


def queue(only=None, reads=None, read=None, target=None, prs_only=False):
    """(the ranked items, the problems met reading them, the Rex workers, the wakes docs or None). only, a ledger's
    name or WATCH, keeps the items of that ledger or the cos watch items; None keeps all. While cos watch items are
    listed, every ledger is read, so a PR an open task of any ledger holds is left to its ledger item, and each one
    that cannot be read is a problem. read, the (workers, objects) an earlier call returned, is used
    instead of reading Rex and wakes.db again (cos promises, with the docs it read)."""
    every = effects.ledgers()[1]
    found = [d for d in every if only in (None, Path(d).name)]
    problems, items, reads = [], [], {} if reads is None else reads
    live = [] if prs_only else read[0] if read else effects.live_workers() if found else []
    if live is None:
        problems.append("rex-agents status --all failed: leads waiting on a prompt are not listed")
    try:
        objects, why = (read[1], "at the last read") if read else (wakes.read(), "")
    except wakes.Error as exc:
        objects, why = None, exc
    if objects is None:
        problems.append(f"wakes.db not read: ready, stalled and cos watch PRs are not listed: {why}")
    watching = only in (None, WATCH) and objects is not None and target is None
    claimed = set()
    for ledger in every if watching else found:
        kept = ledger in found
        got = ledger_items(ledger, live if kept else None, reads, objects, claimed, target if kept else None,
                           prs_only=prs_only)
        if got is None:
            problems.append(f"{ledger}: {UNREAD}")
        if kept:
            items += got or []
    if watching:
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
    return human.not_human()


def decide(qid, verdict, reason, shown=None):
    """cos decide, --next and --serve: refused inside an agent, else as_human."""
    why = agent()
    if why:
        return 3, f"cos decide: only the human decides, and {why}; nothing recorded. Run it from your own shell."
    return as_human(qid, verdict, reason, shown)


def find(qid):
    """(qid's item in the queue now, the Rex workers, None), else (None, None, why nothing is recorded). A cos watch
    item is refused while a ledger cannot be read: an open task there may hold its PR."""
    parts = qid.split(":", 2)
    only = parts[0]
    target = (parts[1], parts[2]) if len(parts) == 3 and parts[1] in RANK and not (only == WATCH and parts[1] == "ready") else None
    items, problems, live, _ = queue(only=only, target=target)
    item = next((i for i in items if i["id"] == qid), None)
    if item is None:
        return None, None, "\n".join([f"cos decide: {qid} is not in the queue (unknown, or no longer waiting); "
                                      "nothing recorded. cos queue lists the items."] + problems)
    unread = [p for p in problems if p.endswith(UNREAD)]
    if item["dir"] is None and unread:
        return None, None, "\n".join([f"cos decide: {qid}: a ledger that may hold its PR could not be read; "
                                      "nothing recorded."] + unread)
    return item, live, None


def as_human(qid, verdict, reason, shown=None, found=None, tid=None, saw=None):
    """The human's decision on qid, recorded and acted on, for a caller that knows the human made it: decide, or the
    asker's hook with the human's answer (dialog). shown, the head the human saw (all of it, or 7 or more characters),
    else None. found, a find(qid) the caller made already. tid, the asker's AskUserQuestion call the human answered,
    when its hook decides (act). saw, the (PR URL, base, whole head) the asker's question showed, else None: each must
    be the item's now."""
    reason = (reason or "").strip()
    if verdict not in VERDICTS:
        return 2, f"cos decide: verdict is one of {', '.join(VERDICTS)}, not {verdict!r}"
    if verdict != "approve" and not reason:
        return 2, f"cos decide: a {verdict} needs --reason"
    item, live, why = found or find(qid)
    if item is None:
        return 1, why
    if shown is not None and not (shown == item["sha"] or len(shown) >= 7 and item["sha"].startswith(shown)):
        return 1, (f"cos decide: {qid}: the head is {item['sha'][:7] or 'none'} now, not {shown[:7] or 'none'} as shown; "
                   "nothing recorded. Reload and decide again.")
    for what, was, now in zip(("PR", "base", "head"), saw or (), (item["pr"], item.get("base"), item["sha"])):
        if was != now:
            return 1, (f"cos decide: {qid}: its {what} is {now or 'none'} now, not {was or 'none'} as shown; nothing "
                       "recorded")
    try:
        if item["dir"] is None:
            return act_watch(item, qid, verdict, reason)
        with in_ledger(item["dir"]):
            return act(item, qid, verdict, reason, live, tid)
    finally:
        if item.get("sent"):
            read_now(item)


def wake_docs():
    """The wakes docs (wakes.read), or None when wakes.db cannot be read."""
    try:
        return wakes.read()
    except wakes.Error:
        return None


def askable(i):
    """Whether the asker asks item i: a ledger's ask, or its ready PR not held."""
    return bool(i["dir"]) and (i["kind"] == "ask" or i["kind"] == "ready" and not i["held"])


def waiting(ledger, objects):
    """The decisions ledger holds for the human that the asker asks (askable), as cos queue ranks them, read without
    Rex and by objects, the wakes docs wake_docs() returned; with wakes.db unread (None), its asks alone; None when
    the ledger could not be read. Another ledger that could not be read does not count, though a ledger named watch
    reads them all while wakes.db reads."""
    items, problems, _, _ = queue(only=Path(ledger).name, read=(None, objects))
    unread = {Path(p[:-len(UNREAD) - 2]).name for p in problems if p.endswith(f": {UNREAD}")}
    return None if Path(ledger).name in unread else [i for i in items if askable(i)]


def option_reason(options, i):
    """The reason that picks options[i]: its id, or the whole option when an earlier one has the same id, which
    picked() matches before any id."""
    ids = [o.split(":")[0].strip() or o for o in options[:i + 1]]
    return options[i] if ids[-1] in ids[:-1] else ids[-1]


def choices(item):
    """[(label, description, verdict, reason)] the asker's question offers on ask item, the recommended first: its
    first 4 options, each approving with its id as the page's buttons do, and Reject beside a lone one; Approve and
    Reject when it has none. A repeated id shows its whole option, and a repeated option is left out, so each label
    is the question's only one."""
    reject = ("Reject", "tell whoever asked: no", "reject", REJECTED_HERE)
    got, seen = [], set()
    options = (item.get("options") or [])[:4]
    for i, o in enumerate(options):
        label = option_reason(options, i)
        if label not in seen:
            seen.add(label)
            got.append((label, o.partition(":")[2].strip(), "approve", label))
    if not got:
        return [("Approve", "tell whoever asked: yes", "approve", ""), reject]
    got[0] = (got[0][0] + RECOMMENDED, *got[0][1:])
    return got + [reject] if len(got) == 1 else got


def questions(items):
    """The AskUserQuestion questions that put the first 4 of items to the human, one each, with the item's id tagged
    at the end of its text ([cos <id>]): the asker's hook reads it there to record the answer (dialog)."""
    got = []
    for i in items[:4]:
        if i["kind"] == "ready":
            # What its answer acts on, whole: dialog records one only while each is the item's still.
            pr = f"{i['pr']} into {i['base']} at {i['sha']}."
            labels = "".join(f" {x}." for x in i.get("labels") or [])
            got.append({"question": f"Merge {ref(i)} {i['title']}?{labels} {pr} Type something to send it "
                                    f"back to its lead with your words as the reason. [cos {i['id']}]",
                        "header": "Merge",
                        "options": [{"label": f"Merge {ref(i)} @{i['sha'][:7]}",
                                     "description": "merge it at this head, then tell its lead"},
                                    {"label": "Hold", "description": "not now: it stays in cos queue"}],
                        "multiSelect": False})
            continue
        more = (i.get("options") or [])[4:]
        text = (i.get("text") or i["ask"]) + ("\nOther options: " + "; ".join(more) if more else "")
        got.append({"question": f"{text} [cos {i['id']}]", "header": "Decision",
                    "options": [{"label": label, "description": d} for label, d, _, _ in choices(i)],
                    "multiSelect": False})
    return got


def dialog(qid, answer, tid=None, question="", offered=()):
    """The human's answer to the asker's question on qid (questions), as Claude Code recorded it, decided through
    as_human: (code, text) as decide's. An ask's option label approves with that option, Approve and Reject decide
    so, and anything else, the human's own text, approves with it as the reason, which reaches the asker. A ready
    PR's merge label merges at the head it names, and anything else sends it back with the text, each refused unless
    the PR, base and whole head its question's text shows are the item's still, and a merge unless its question is the
    one the item asks now (questions: its labels, say); Hold records nothing; a held PR is refused, as is a label the
    question offered that is neither (an option an earlier cos offered, in a dialog cleared then). No answer records
    nothing.
    offered, the option labels the question showed. tid, the AskUserQuestion call its PreToolUse hook cleared: inside
    the asker, ledger decide records the answer only while that call is cleared (--dialog)."""
    answer = answer.strip() if isinstance(answer, str) else ""
    if not answer:
        return 0, f"cos: {qid}: not answered; nothing recorded"
    found = find(qid)
    item = found[0]
    if item is None:
        return 1, found[2]
    if item["kind"] == "ready" and answer == "Hold":
        return 0, f"cos: {qid}: held; nothing recorded"
    if item.get("held"):
        return 1, f"cos: {qid}: its chief sent it back (held); nothing recorded"
    if item["kind"] == "ready":
        # The last: the PR's title, before it, may hold anything.
        saw = [m.groups() for m in SHOWN.finditer(question or "")]
        if not saw:
            return 1, f"cos: {qid}: its question shows no PR, base and head; nothing recorded"
        merge = MERGE.fullmatch(answer)
        if not merge and answer in (o.replace(RECOMMENDED, "") for o in offered):
            return 1, f"cos: {qid} is no question the asker asks now (it offered {answer}); nothing recorded"
        # A merge only on the question the item asks now: new evidence at the same head can change the labels it
        # names. A send-back keeps the human's words whatever changed, and a moved PR says so in as_human.
        now = questions([item])[0]["question"]
        if merge and saw[-1] == (item["pr"], item.get("base"), item["sha"]) and question != now:
            return 1, f"cos: {qid}: its question changed since it was asked; nothing recorded"
        verdict, reason, shown = ("approve", "", merge[1]) if merge else ("reject", answer, None)
        return as_human(qid, verdict, reason, shown, found, tid, saw[-1])
    offered = choices(item)
    pick = next((c for c in offered if c[0] == answer), None) or \
        next((c for c in offered if c[0].replace(RECOMMENDED, "") == answer), None)
    verdict, reason = (pick[2], pick[3]) if pick else ("approve", answer)
    return as_human(qid, verdict, reason, None, found, tid)


@contextmanager
def in_ledger(ledger):
    before = os.environ.get("LEDGER_DIR")
    os.environ["LEDGER_DIR"] = ledger
    try:
        yield
    finally:
        if before is None:
            os.environ.pop("LEDGER_DIR", None)
        else:
            os.environ["LEDGER_DIR"] = before


def merge(item, kept=None):
    """Merge a ready PR at the head its item shows, by the repo's default merge method, read here with the PR's base and
    head on GitHub: refused unless each is the item's, an item with no base included, since the loop's read may predate
    a retarget or a push, and when the base moved over its files since cos verify (verify.moved, at the tip read here).
    kept, for a chief's merge, the patterns of the repos the human alone merges (profiles.kept_repos): refused when the
    repo GitHub names is one, since GitHub redirects the URL of a repo that was renamed or moved to another owner.
    A chief's merge also reads its task again last (changed). Returns (merged, method or why not), merged only once
    GitHub reads the PR MERGED at that head; one gh took marks the item sent, merged or not (unmerged)."""
    ref, gh = keys.change_ref(item["pr"], strict=True), str(prstate.HERE / "cos-gh")
    if not ref or ref[0] != "pr" or not item["sha"]:
        return False, f"no PR URL as GitHub writes one and head to merge: {item['pr'] or '-'}"
    if not item.get("base"):
        return False, "cannot check its base: none was read"
    o, r, n = ref[1]

    def read(fields):
        return run(gh, item["pr"], "api", "graphql", "-f", f"o={o}", "-f", f"r={r}", "-F", f"n={n}", "-f",
                   "query=query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){" + fields + "}}", timeout=60)
    ok, out, err = read("nameWithOwner viewerDefaultMergeMethod "
                        "pullRequest(number:$n){state baseRefName headRefOid baseRef{target{oid}}}")
    try:
        repo = json.loads(out)["data"]["repository"]
        method, pr = repo["viewerDefaultMergeMethod"].lower(), repo["pullRequest"]
        now = {"base": pr["baseRefName"], "head": pr["headRefOid"]}
        tip = ((pr.get("baseRef") or {}).get("target") or {}).get("oid")
    except (ValueError, KeyError, TypeError, AttributeError):
        return False, (f"cannot read the repo's merge method and the PR's base and head: "
                       f"{(err or out).strip() or 'no output'}")
    if kept is not None:
        name = repo.get("nameWithOwner")
        if not isinstance(name, str) or not name:
            return False, "cannot read which repo GitHub merges it in"
        if profiles.kept_for_human(name, kept):
            return False, f"GitHub has it in {name}, whose PRs the human merges: cos queue"
    if pr.get("state") != "OPEN":
        return False, f"it is {str(pr.get('state')).lower()} on GitHub, not open"
    for what, was in (("base", item["base"]), ("head", item["sha"])):
        if now[what] != was:
            return False, f"its {what} is {now[what]} on GitHub, not {was} as shown"
    try:
        verify.fetched.cache_clear()  # this process may have decided another merge, as the page's does
        over = verify.moved(verify.read(item["sha"]) or {}, {"base": now["base"], "base_sha": tip}, fetch=True) or {}
        if over.get("paths"):
            return False, prstate.moved_line(over)
    except Exception as e:  # a bug in this check, or a record it cannot take, must not stop every merge
        print(f"cos: base check could not run: {e!r}", file=sys.stderr)
    if method not in ("merge", "squash", "rebase"):
        return False, f"unknown merge method {method!r}"
    why = changed(item) if kept is not None else None
    if why:
        return False, why
    ok, out, err = run(gh, item["pr"], "pr", "merge", item["pr"], f"--{method}", "--match-head-commit", item["sha"],
                       timeout=120)
    if not ok:
        return False, (err or out).strip() or "gh pr merge failed"
    item["sent"] = True
    # gh exits 0 too when it only queued the PR. Read again while it reads open: GitHub can answer with an older state.
    for wait in (0, 1, 1):
        time.sleep(wait)
        ok, out, err = read("pullRequest(number:$n){state headRefOid}")
        try:
            pr = json.loads(out)["data"]["repository"]["pullRequest"]
            state, head = pr["state"], pr["headRefOid"]
        except (ValueError, KeyError, TypeError):
            why = verify.escaped((err or out).strip()) or "no output"
            return False, f"gh took the merge, but the PR's state could not be read: {why}"
        if state != "OPEN":
            break
    if state == "MERGED" and head != item["sha"]:
        return False, f"GitHub merged it at {head}, which is not the head judged, {item['sha']}"
    if state == "MERGED":
        return True, method
    return False, "it is queued on GitHub and not merged yet" if state == "OPEN" else f"it is {str(state).lower()} on GitHub"


def unmerged(item, why):
    """The refusal of a merge that merge says did not happen: one gh took reads as sent, never as failed."""
    return f"{item['pr']} was {'sent to GitHub to merge' if item.get('sent') else 'not merged'}, nothing recorded: {why}"


def changed(item):
    """Why a chief's merge of item stops, from its task's ledger show right before the merge: the task moved since the
    queue read it (drift), the chief held it, or the human decided its head. Else None."""
    shown = show_task(item["task"], dict(os.environ, LEDGER_DIR=item["dir"]))
    if shown is None:
        return f"its task {item['task']} could not be read"
    if drift(item["t"], shown)[1]:
        return f"its task {item['task']} changed while it was read"
    if held(shown.get("fields") or {}, item["sha"]):
        return f"it is held at {item['sha'][:7]}: its task {item['task']} was sent back"
    if verdicts(item["sha"], item["pr"], shown["history"]) & {"approve", "reject"}:
        return f"the human decided it at {item['sha'][:7]}"
    return None


# What may stand between a chief's recorded process and the cos merge it runs, besides that command's own process.
SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish"}


def not_chief():
    """None when the live chief of the ledger LEDGER_DIR names runs this process, else why not: COS_ROLE is not chief,
    or another process than a shell stands between this one and a live process the ledger's chief.json records,
    whatever ps calls it. So a chief recorded as a wrapper of its harness (an npm install's node) merges nothing: no
    record tells that harness from a session it starts."""
    ledger = os.environ.get("LEDGER_DIR")
    if os.environ.get("COS_ROLE") != "chief" or not ledger:
        return "this is no chief's session (COS_ROLE=chief and LEDGER_DIR)"
    recorded = {p["pid"] for p in restart.running(restart.chief_record(ledger))}
    if not recorded:
        return f"no live process is recorded in {ledger}/chief.json"
    try:
        rows = human.table() or {}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"its process table cannot be read ({exc})"
    for pid in human.lineage(rows, os.getpid())[0][1:]:
        if pid in recorded:
            return None
        name = rows[pid][2]
        if name.lstrip("-") not in SHELLS:
            return f"{name} (pid {pid}) stands between it and the chief {ledger}/chief.json records"
    return f"it does not run under the chief {ledger}/chief.json records"


def to_merge(url, ledger):
    """(the ready item of ledger's own task that holds the PR url, None), else (None, why a chief may not merge it)."""
    try:
        objects = wakes.read()
    except wakes.Error as exc:
        return None, f"wakes.db not read: {exc}"
    key, read = keys.change_key(url), ([], objects)  # []: Rex's workers only add prompts

    def rows(only):
        items, problems, _, _ = queue(only=only, read=read)
        return [i for i in items if i["kind"] in ("ready", "stalled") and keys.change_key(i["pr"]) == key], problems
    found, problems = rows(Path(ledger).name)
    mine = [i for i in found if i["dir"]]  # a cos watch item has none; a ledger named watch lists them too
    for i in mine:
        if i["kind"] != "ready":
            return None, f"it is not ready: {i['ask']}"
        if i["held"]:
            return None, f"it is held at {i['sha'][:7]}: its task {i['task']} was sent back"
    if mine:
        return mine[0], None
    if problems:
        return None, "; ".join(problems)
    others = [i for i in rows(None)[0] if i["kind"] == "ready"]
    if others:
        whose = "a cos watch PR, on no task" if others[0]["dir"] is None else f"a task's in {others[0]['ledger']}"
        return None, f"it is {whose}, not a task's in this ledger: the human merges it in cos queue ({others[0]['id']})"
    last = (objects.get(("PR", key)) or {}).get("last") or {}
    return None, "cos queue does not list it as ready" + (f": {pr_status(last)['detail']}" if last.get("checks") else "")


def as_chief(url):
    """cos merge: (exit code, text) of the chief's merge of PR url at the head cos queue lists as ready, then a note on
    its task that the chief merged it. It is no decision of the human's, and a refusal writes nothing."""
    def refused(why, code=1):
        return code, f"cos merge: {url} was not merged, nothing recorded: {why}"
    why = not_chief()
    if why:
        return refused(f"only a ledger's chief runs cos merge, and {why}", 3)
    ref = keys.change_ref(url, strict=True)
    if not ref or ref[0] != "pr":
        return refused("it is no PR URL as GitHub writes one", 2)
    try:
        kept = profiles.kept_repos()
    except profiles.Error as exc:
        return refused(exc)
    name = "/".join(ref[1][:2])
    if profiles.kept_for_human(name, kept):
        return refused(f"the human merges {name}'s PRs: cos queue")
    ledger = os.environ["LEDGER_DIR"]
    item, why = to_merge(url, ledger)
    if item is None:
        return refused(why)
    try:
        ok, how = merge(item, kept)
        if not ok:
            return 1, f"cos merge: {unmerged(item, how)}"
        done, note = f"merged {item['pr']} at {item['sha']} ({how})", f"chief merged: {item['pr']} @ {item['sha']} ({how})"
        ok, _, err = run("ledger", "say", item["task"], note)
        if not ok:
            return 1, (f"cos merge: {done}. The merge stands; only its record on {item['task']} failed: "
                       f"{err.strip() or 'no output'}. Record it: ledger say {item['task']} \"{note}\"")
        return 0, f"{done}; recorded on {item['task']}"
    finally:
        if item.get("sent"):
            read_now(item)


def read_now(item):
    """Marks item's PR, which gh took a merge of, due a read at once (wakes.hurry), so cos serve's next pass, within a
    minute, reads it and sends its end notice, not its next poll. as_human and as_chief call it on every exit after a
    merge, once the record and any delivery of its reason were tried, since that notice may close the lead. A PR wakes.db does not hold, or a wakes.db that cannot be written, waits for the loop's next poll."""
    try:
        with wakes.editing("PR", keys.change_key(item["pr"])) as doc:
            wakes.hurry(doc, 0)
    except wakes.Error:
        pass


def picked(item, verdict, reason):
    """(the option an approve picks, the rest of its reason): the page and --next send "<option id>[: <reason>]"."""
    options = (item.get("options") or []) if verdict == "approve" and reason else []
    if reason in options:  # a whole option: sent for one whose id repeats
        return reason, ""
    whole = [o for i, o in enumerate(options) if option_reason(options, i) == o]
    for o in sorted(whole, key=len, reverse=True):  # the same with a typed reason after it, the longest first
        if reason.startswith(o + ":"):
            return o, reason[len(o) + 1:].strip()
    head, _, rest = reason.partition(":")
    for o in options:
        if (o.split(":")[0].strip() or o) == head.strip():
            return o, rest.strip()
    return None, reason


def answer(item, verdict, reason, merged):
    """(the line the asker gets, the answer in short), or (None, None) when the decision goes to no one: a note, a
    kind with no asker, and a ready PR merged with no reason, whose lead the PR's end notice tells."""
    kind = item["kind"]
    if verdict == "note" or kind not in ("ask", "ready", "stalled") or merged and not reason:
        return None, None
    option, note = picked(item, verdict, reason)
    short = verdict + (f', option "{option}"' if option else "") + (f", reason: {note}" if note else "")
    subject = f'your question "{item["ask"]}"' if kind == "ask" else f"your PR {item['pr']} @ {item['sha'][:7]}"
    done = f", merged it ({merged})" if merged else \
        ", the human merges it on GitHub" if kind == "stalled" and verdict == "approve" else ""
    return (f"cos decide: the human decided {item['id']} ({subject}): {verdict}"
            + (f', option "{option}"' if option else "") + done + (f", reason: {note}" if note else "")
            + (REJECTED.format(item["task"]) if kind != "ask" and verdict == "reject" else "")), short


def act(item, qid, verdict, reason, live, tid=None):
    kind = item["kind"]
    # A task with no lead is the chief's own: its answer goes to the chief, as a task-less ask's does.
    t = item["t"] if prstate.has_lead(item["t"]) else {}
    answered = kind == "ask" and verdict != "note"
    args = ["ledger", "decide", item["task"] or "-", verdict, "--id", qid, "--kind", kind, "--as", "human"]
    args += [f"--reason={reason}"] if reason else []  # = keeps a reason that starts with - its value
    args += ["--sha", item["sha"]] if item["sha"] else []
    args += ["--answer", str(item["n"])] if answered else []
    args += [f"--dialog={tid}"] if tid is not None else []
    # A PR's decisions are keyed by its task and URL, from its ready item or its stalled one.
    args += ["--pr", item["pr"]] if kind in ("ready", "stalled") and keys.change_ref(item["pr"], strict=True) else []
    merged = None
    if kind == "ready" and verdict == "approve":
        # The ledger's refusal (not the human's, decided already) comes before the merge, never after it.
        ok, out, err = run(*args, "--check")
        if not ok:
            return 1, f"cos decide: {item['pr']} was not merged, nothing recorded: {(err or out).strip()}"
        ok, merged = merge(item)
        if not ok:
            return 1, f"cos decide: {unmerged(item, merged)}"
    text, short = answer(item, verdict, reason, merged)
    args += ["--tell", item["lead"] if t else "driver", f"--text={text}"] if text else []
    ok, out, err = run(*args, "--json")
    try:
        got = json.loads(out) if ok else {}
        seq, told = got["seq"], got.get("tell")
    except (ValueError, KeyError, TypeError):
        seq = None
    if seq is None or text and not told:
        done = f"merged {item['pr']}, but " if merged else ""
        return 1, f"cos decide: {done}ledger decide failed, nothing recorded: {(err or out).strip()}"
    lines = [f"recorded #{seq} in {item['ledger']}: {verdict} {qid}"]
    if answered:
        lines.append(f"answered inbox item #{item['n']}: {verdict}: {reason}".rstrip(": "))
    elif merged:
        lines.append(f"merged {item['pr']} at {item['sha'][:7]} ({merged})")
    elif kind == "stalled" and verdict == "approve":
        lines.append(f"merge it on GitHub: {item['pr']}")
    elif kind == "prompt":
        lines.append(f"{item['lead']} waits on a prompt; {focus(item)}")
    if text:
        who = item["lead"] if t else "the chief"
        state, how = deliver(item["dir"], told, t, text, live)
        if state == "waiting":
            return 1, "\n".join(lines + [f"cos decide: {who} was not reached ({how}); tell it yourself: {short}"])
        lines.append(f"told {who}: {how}" if state == "sent" else f"did not tell {who}: {how}")
    return 0, "\n".join(lines)


def act_watch(item, qid, verdict, reason):
    merged = None
    if verdict == "approve":
        ok, merged = merge(item)
        if not ok:
            return 1, f"cos decide: {unmerged(item, merged)}"
    done = f"merged {item['pr']}, but " if merged else ""
    try:
        got = wakes.decide(item["pr"], item["sha"], verdict, reason)
    except wakes.Error as exc:
        return 1, f"cos decide: {done}nothing recorded: {exc}"
    if not isinstance(got, dict) or not got.get("recorded"):
        return 1, f"cos decide: {done}{qid} was decided at {item['sha'][:7]} already; nothing recorded"
    lines, code = [f"recorded in {item['pr']}'s PR doc: {verdict} {qid}"], 0
    if merged:
        lines.append(f"merged {item['pr']} at {item['sha'][:7]} ({merged})")
    elif got.get("unsent"):
        lines.append(f"cos decide: the rejection is not sent ({got['unsent']}), so cos serve's loop sends it "
                     f"{wakes.CLAIM_S // 60} minutes on")
        code = 1
    elif got.get("gone"):
        lines.append(f"cos decide: who was told is unknown: cos serve's loop took the rejection while this waited, "
                     f"sending it or finding no active subscriber, and {item['pr']}'s PR doc keeps its record no more, "
                     "so it is not sent again")
        code = 1
    elif verdict == "reject" and got.get("unmarked") and not got.get("told"):
        lines.append(f"cos decide: no subscriber of {item['pr']} was reached, and that is not recorded "
                     f"({got['unmarked']}), so cos serve's loop tries the rejection again {wakes.CLAIM_S // 60} "
                     "minutes on")
        code = 1
    elif verdict == "reject" and not got.get("told"):
        lines.append(f"cos decide: no subscriber of {item['pr']} was reached; tell it yourself: {reason}")
        code = 1
    elif verdict == "reject":
        lines.append(f"told {got['told']}")
    if got.get("unmarked") and got.get("told"):
        lines.append(f"cos decide: who was told is not recorded ({got['unmarked']}), so cos serve's loop sends the "
                     f"rejection again {wakes.CLAIM_S // 60} minutes on")
        code = 1
    return code, "\n".join(lines)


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
li.has-media{display:flex;flex-wrap:wrap;gap:.4rem .75rem;align-items:flex-start}
.media{display:flex;flex-wrap:wrap;gap:.4rem;align-items:center}
.media img{display:block;width:120px;height:72px;object-fit:cover;border-radius:6px;border:1px solid var(--line)}
.play{display:flex;align-items:center;justify-content:center;width:36px;height:36px;border-radius:8px;
border:1px solid var(--line);background:var(--sel);text-decoration:none}
.txt{flex:1 1 16rem;min-width:0}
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
<button data-v="approve">Approve</button>
<button data-v="reject">Reject</button><button data-v="note">Note</button>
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
function mediaEl(media, i) {
  const box = document.createElement("div");
  box.className = "media";
  media.forEach(m => {
    const src = "/media?t=" + encodeURIComponent(token) + "&p=" + encodeURIComponent(m.path), a = link(src, "");
    if (m.kind === "clip") {
      a.className = "play"; a.textContent = "▶\\ufe0e"; a.title = "play clip"; a.setAttribute("aria-label", "play clip");
    } else {
      const img = document.createElement("img");
      img.src = src; img.alt = "screenshot";
      a.append(img);
    }
    box.append(a);
  });
  // Selects the row, as a click on it does, but renders once the link has opened its tab: render replaces the link.
  box.onclick = e => { e.stopPropagation(); sel = i; setTimeout(render); };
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
  if (it.media && it.media.length) {
    const txt = document.createElement("div");
    txt.className = "txt";
    txt.append(...li.childNodes);
    li.classList.add("has-media");
    li.append(mediaEl(it.media, i), txt);
  }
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
function merges(it) { return it.kind === "ready"; }
function approveLabel() { const it = items[sel]; return it && merges(it) ? "Approve & merge" : "Approve"; }
function optionId(o) { return o.split(":")[0].trim() || o; }
async function decide(verdict, option) {
  const it = items[sel];
  if (!it) return;
  const typed = $("reason").value.trim(), reason = option ? option + (typed ? ": " + typed : "") : typed;
  if (verdict !== "approve" && !reason) { say("A " + verdict + " needs a reason.", true); $("reason").focus(); return; }
  if (verdict === "approve" && merges(it) && !confirm("Merge " + it.pr + "?")) return;
  if (busy) return;
  busy = true;
  try { await send(it, verdict, reason); } finally { busy = false; }
}
async function send(it, verdict, reason) {
  const body = JSON.stringify({id: it.id, verdict, reason, sha: it.sha});
  const r = await fetch("/decide", {method: "POST", body,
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


def _page_class():
    import hmac
    from http.server import BaseHTTPRequestHandler
    from urllib.parse import parse_qs, urlsplit

    class Page(BaseHTTPRequestHandler):
        """The queue page. Every request needs the token and a local Host (DNS rebinding);
        a decision also needs a local Origin and a JSON body (any website can POST to localhost).
        media, each capture path the last /items reply listed, and its kind: the only files /media sends."""
        token, hosts, media = "", set(), {}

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
                                                           "img-src 'self'; media-src 'self'; frame-ancestors 'none'")):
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
                Page.media = {m["path"]: m["kind"] for i in items for m in i.get("media") or []}
                return self.reply(200, {"items": [public(i) for i in items],
                                        "board": cards, "problems": problems})
            if url.path == "/media":
                # Only while a listed path resolves to itself: a symlink swapped in since may lead out of its captures folder.
                p = (parse_qs(url.query).get("p") or [""])[0]
                f, kind = Path(p), self.media.get(p)
                try:
                    data = verify.read_regular(f, MEDIA_MAX) if kind and f.resolve() == f else None
                except (OSError, ValueError, RuntimeError):
                    data = None
                if data is not None:
                    return self.reply(200, data, MEDIA[kind][1][f.suffix.lower()])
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
            # A page loaded before merge when verified was removed sends standing true for a merge later: none merges now.
            if body.get("standing", False) is not False:
                return self.reply(400, {"ok": False, "message": "cos merges no PR later when verified; reload the page "
                                                                "and decide again; nothing recorded"})
            code, text = decide(qid, verdict, reason, shown=sha)
            self.reply({0: 200, 1: 409, 3: 403}.get(code, 400), {"ok": code == 0, "message": text})

    return Page


def __getattr__(name):
    if name == "Page":
        cls = _page_class()
        globals()["Page"] = cls
        return cls
    raise AttributeError(name)


HELP = "1-9 an option · Enter the recommended · a approve · r reject · n note · / reason first · s skip · q quit"


def keystroke():
    """One key: unbuffered from a terminal, else the next character of stdin; '' at its end."""
    if not sys.stdin.isatty():
        return sys.stdin.read(1)
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        # From the descriptor, not sys.stdin: its buffer would keep the rest of a paste from input()'s reason prompt.
        return os.read(fd, 1).decode(errors="replace")
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def ask_line(prompt):
    try:
        return input(prompt).strip()
    except EOFError:
        return ""


def shown(i, pos, total):
    """An item in full, for --next."""
    st = i.get("status")
    lines = [f"{pos} of {total}  {i['id']}  {i['kind']}  {i['age']}  task {i['task'] or '-'}  PR {i['pr'] or '-'}"
             + (f"  {st['status']}: {st['detail']}" if st else "") + (f"  ({stat(i['diff'])})" if i["diff"] else "")
             + ("  held" if i.get("held") else ""),
             i.get("text") or i["ask"]]
    lines += [f"  {n}. {o}" + ("  (recommended: Enter)" if n == 1 else "")
              for n, o in enumerate((i.get("options") or [])[:9], 1)]
    if i["kind"] == "prompt":
        lines.append(focus(i))
    return "\n".join(lines + [HELP])


def next_loop():
    """cos queue --next: the queue one item at a time, one keystroke per decision, through decide()."""
    why = agent()
    if why:
        print(f"cos queue --next: only the human decides, and {why}; nothing recorded. Run it from your own shell.",
              file=sys.stderr)
        return 3
    report(redeliver())
    passed = set()
    while True:
        items, problems, _, _ = queue()
        report(problems)
        left = [i for i in items if instance(i) not in passed]
        if not left:
            print("queue empty: nothing needs you" if not items else "nothing left but what you passed this run")
            return 0
        item, state = left[0], {"passed": passed, "typed": ""}
        print("\n" + shown(item, items.index(item) + 1, len(items)))
        while True:
            print("> ", end="", flush=True)
            k = keystroke()
            print(k.strip())
            what, text = press(item, k, state)
            if text:
                print(text)
            if what == "quit":
                return 0
            if what == "next":
                break


def focus(item):
    """Where to answer a prompt item."""
    return f"answer it in its pane: rex block focus -s {item['session']} -b {item['block']}"


def ref(item):
    """#<PR number> from the item's PR URL, else its task."""
    ref = keys.change_ref(item.get("pr"))
    return f"#{ref[1][2]}" if ref and ref[0] == "pr" else item.get("task") or item["id"]


def instance(item):
    """What a pass holds an item by: its id, and its head and time, since a lead's next prompt or a PR's next head
    keeps the id."""
    return item["id"], item.get("sha") or "", item.get("at") or ""


def press(item, k, state):
    """One keystroke on item, as --next reads it, deciding through decide(): (what, text to show). what is "quit",
    "next" once the item is decided or skipped, or None to stay on it. state holds the run's passed items (by
    instance), which a skip or a decision joins, and the reason typed first ("/"), which stays with this item. A
    reason is read with ask_line and a merge's y/N with keystroke, both on this terminal."""
    options = (item.get("options") or [])[:9]
    if k in ("", "q"):
        return "quit", ""
    if k == "s":
        state["passed"].add(instance(item))
        return "next", ""
    if k == "/":
        state["typed"] = ask_line("reason: ")
        return None, ""
    if k == "\n" and not options:
        return None, "Enter takes the recommended option; this item has none"
    k, typed = "1" if k == "\n" else k, state["typed"]
    if k in "123456789" and int(k) <= len(options):
        verdict, reason = "approve", option_reason(options, int(k) - 1)
        reason += f": {typed}" if typed else ""
    elif k in ("a", "r", "n"):
        verdict, reason = {"a": "approve", "r": "reject", "n": "note"}[k], typed
    else:
        return None, HELP
    if verdict != "approve" and not reason:
        reason = ask_line("reason: ")
        if not reason:
            return None, f"a {verdict} needs a reason; nothing recorded"
    if verdict == "approve" and item["kind"] == "ready":
        if item.get("held"):
            return None, f"held: {ref(item)} waits for its lead's next push; nothing recorded"
        print(f"merge {item['pr']}? [y/N] ", end="", flush=True)
        yes = keystroke()
        print(yes.strip())
        if yes.lower() != "y":
            return None, "not merged; nothing recorded"
    code, text = decide(item["id"], verdict, reason, shown=item["sha"])
    state["typed"] = ""
    if code == 0 and verdict != "note":
        state["passed"].add(instance(item))  # a prompt stays in the queue after its decision: pass it this run
    return "next", text


def serve(port):
    import secrets
    from http.server import HTTPServer
    page = __getattr__("Page")
    if not agent():
        report(redeliver())
    server = HTTPServer(("127.0.0.1", port), page)
    port = server.server_address[1]
    page.token, page.hosts = secrets.token_urlsafe(24), {f"127.0.0.1:{port}", f"localhost:{port}"}
    print(f"cos queue: serving http://127.0.0.1:{port}/?t={page.token} (Ctrl-C stops it)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def main(argv):
    import argparse
    sys.stdout.reconfigure(errors="backslashreplace")  # a field the locale cannot encode prints escaped
    if argv[:1] == ["decide"]:
        p = argparse.ArgumentParser(prog="cos decide", description=__doc__,
                                    formatter_class=argparse.RawDescriptionHelpFormatter)
        p.add_argument("id", nargs="*", help="the item's id, then its verdict (approve, reject or note)")
        p.add_argument("--reason", default="")
        a = p.parse_args(argv[1:])
        if not (len(a.id) == 2 and a.id[1] in VERDICTS):
            p.error(f"give an id and a verdict ({', '.join(VERDICTS)})")
        if not agent():
            report(redeliver())
        got, text = decide(a.id[0], a.id[1], a.reason)
        print(text, file=sys.stdout if got == 0 else sys.stderr)
        return got
    if argv[:1] == ["merge"]:
        p = argparse.ArgumentParser(prog="cos merge", description=__doc__,
                                    formatter_class=argparse.RawDescriptionHelpFormatter)
        p.add_argument("url", help="the PR's URL")
        got, text = as_chief(p.parse_args(argv[1:]).url)
        print(verify.escaped(text), file=sys.stdout if got == 0 else sys.stderr)
        return got
    p = argparse.ArgumentParser(prog="cos queue", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--json", action="store_true", help="print the items as JSON")
    p.add_argument("--serve", action="store_true", help="serve the queue as a local page")
    p.add_argument("--next", action="store_true", help="decide the queue one item at a time")
    p.add_argument("--port", type=int, default=0, help="the page's port (default: any free one)")
    a = p.parse_args(argv[1:])
    if a.serve:
        return serve(a.port)
    if a.next:
        return next_loop()
    items, problems, _, _ = queue()
    print(json.dumps([public(i) for i in items], indent=2) if a.json else show(items))
    for problem in problems:
        print(f"cos queue: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
