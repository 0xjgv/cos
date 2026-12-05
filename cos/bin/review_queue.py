#!/usr/bin/env python3
"""cos queue and cos decide: one ranked queue of what needs the human, and each decision on it
recorded as a ledger event the learning loop (cos retro, cos distill) reads.

  cos queue [--json]                                  print the queue
  cos queue --serve [--port N]                        serve it as a local page for batch review
  cos queue --next                                    decide it one item at a time, one keystroke each
  cos decide <id> approve|reject|note [--reason <text>]
  cos decide --standing <id>@<sha>...                approve ready PRs to merge when verified, each at
                                                      the whole head the human saw, 40 hex digits (or
                                                      --sha <sha> with one id)

The queue reads every ledger cos board --all walks (beside $LEDGER_DIR, else under
${COS_STATE:-${XDG_STATE_HOME:-~/.local/state}/cos}): each one's board and inbox, and the leads' panes
from Rex; and, in one admin SQL query to Restate (COS_RESTATE_ADMIN), each task's PR as its PR object
last read it (PR.last), and the cos watch PRs' PR objects. When
Restate does not answer, the ready, stalled and cos watch items are left out, but for a task's PR whose
standing approval lapsed, listed stalled from its ledger alone, and the exit is 1.
No gh call and no write. Ranked:
  1. prompt   a lead whose pane waits on a prompt (Rex program_status blocked), oldest first
  2. ask      an inbox item open for the human, oldest first
  3. ready    a PR ready to merge (approved or no review required, checks green, mergeable,
              nothing open), oldest head first, and, on a task with a check field, cos verify's
              record at its head passing (verify.judge), its ask and its merge question's title ending
              (removed in diff: <units>; <n> tests skipped) when that one read of it lists any, and its
              ask alone with `verified on <default>@<base sha7>`, `, <n> behind` after it while the
              worktree's origin/<default> is n > 0 commits past that base (verify.verified_on); one held
              by its after field (an open task whose PR has not merged, or a name no task has) names it
              as after, and only a standing approval approves it; one whose
              task's held field is its head (the chief sent it back) is marked held; a cos
              watch PR is listed while its PR object reads it ready and a cos watch subscriber has
              not declined it, as watch:ready:<o/r#n>
  4. stalled  an open PR, not ready, nothing for its lead to fix, no GitHub activity for
              $COS_STALLED_MIN minutes (120), oldest activity first; and at once a ready PR whose
              task has a check field and no passing cos verify record at its head, as not
              verified at <sha7>: <why>: <line>
  5. merging  an open PR with a live standing approval, its repo on the merge list beside its
              ledger (covering), ready or not, that cos merge-verified merges: its ready item, merging set to
              what cos merge-verified's latest note at its head says it waits on (waits on <why>),
              else not judged at <sha7> yet; it takes no approve, a reject sends it back (which
              ends a standing approval), and the asker never asks it
An open PR whose standing approval lapsed (cos merge-verified's standing-lapsed:<seq>: why) is listed,
lapsed set to why, until the human approves or rejects that approval's PR after the lapse (a decision
before it, or of another PR, counts for nothing): a ready item when ready, else a stalled one (not
ready: ...), flagged or not; cos queue prints "approval lapsed: <why>" on its own line under it; with no
good read of its PR (Restate down included), a stalled item, its PR has no good read yet: <url>. An open
PR whose task's history cannot be read is a stalled item, its history could not be read: ..., ready or
not, and so is a PR with no good read (its history could not be read: <url>). A decision counts for the
PR it names alone, keyed by human.pr_id (owner and repo in lowercase).
An item's id is <ledger>:<kind>:<task or #n>; it stands while the item does.
An ask carries its options and its whole text; on the page each option is a button (or its number
key) that approves the ask with that option's id as the reason.
An item whose task has a PR carries its last read's diff summary (+/- lines, files, most-changed files)
and the PR's status: ok (ready to merge), pending (checks or review not done), issues (a flag set or
checks failed), merged or closed.

cos decide appends one decision event to the item's ledger (ledger decide, as human: kind, id,
verdict, reason, the PR head sha, time), then acts:
  ask              approve or reject answers its inbox item with the verdict and reason, and tells
                   the asker
  ready            --standing approves it to merge when verified (cos merge-verified merges it at
                   this head or a later one that only merges its base, with no further question) and
                   merges nothing now; the ledger refuses one whose repo is off the merge list;
                   approve merges the PR first, as the repo owner's gh account with the repo's
                   default merge method and only at the head the item shows (--match-head-commit),
                   and records nothing when the merge fails or GitHub, read right before it, has
                   another base or head than the item, or Restate read no base for it; a page
                   decision whose head moved since the page showed it records nothing
  stalled          approve prints the PR to merge on GitHub and tells the task's lead
  watch:ready      approve merges as above; every verdict goes to the PR object's decide handler
                   (PR.decide, once per head: approve or reject, and each distinct note), which sends a
                   reject's reason to its owner, else the next active subscriber (none reached: exit 1)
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

The ledger's asker (cos asker, a Claude Code session beside the chief) puts its asks and ready PRs (not held) to
the human with AskUserQuestion, one at a time, each question's text ending [cos <id>] (waiting, questions). cos
claim-hook reads the human's answers from Claude Code's own record of the dialog, never from the model, and decides
each through the same code as cos decide (dialog): an option approves with it; the human's own text approves an ask
with it as the reason, or sends a ready PR back with it; Merge merges at the head the question showed; Merge when
verified, offered only for a PR whose repo is on the merge list beside its ledger (machine.json's merge_repos,
human.merge_repos), approves it standing at that head (the only merge an after= PR offers, so the asker leaves out an
after= PR off the list until that PR merges); Hold records nothing.

--next shows the first item in full (task, PR, the whole ask, its options, the recommended one first)
and reads one keystroke: 1-9 approves with that option, Enter with the recommended one, a approves
(a ready PR after a y; a held one never), r rejects and n notes (each asks its reason), / types a
reason first, s skips it for this run, q quits. It decides through the same code as cos decide,
then shows the next. It keeps nothing but its skips: rerun, it starts at the first open item.

--serve serves the same queue on 127.0.0.1 (port N, default any free one) with approve, reject
and note, and Merge when verified on a ready PR on the merge list alone (when_verified), through
the same code as cos decide, and a board of every open task beside it: needs you
(the queue), lead working (a flag set, or no PR yet), waiting (CI, review, a dependency, a held
merge) and done (merged or closed in the last 24h). Every request needs the token printed in its
URL and a Host of 127.0.0.1:<port> or localhost:<port>; a decision also needs a matching Origin
and a JSON body. Anything else gets 403.

Runs under the system python3 (3.9); stdlib only.
"""

import argparse
import fcntl
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import board
import briefcheck
import effects
import human
import ingress
import prstate
import restart
import verify
from effects import read_json, run
from identities import HARNESSES, owner_hash, worker_conversation

RANK = {"prompt": 1, "ask": 2, "ready": 3, "stalled": 4, "merging": 5}  # merging: a ready item cos merges
TOLD = "decision:"  # the key prefix of an answer's inbox item for its asker
VERDICTS = ("approve", "reject", "note")
WATCH = "watch"
UNREAD = "ledger read failed"  # queue's problem for a ledger it could not read
REJECTED = ("; treat it as a review that requested changes: fix what it names, record the correction "
            '(ledger say {} "lesson: ..."), push once, then end your turn')
# The asker's questions (questions, dialog): the recommended option's label suffix, a Reject's reason, a merge's label.
RECOMMENDED = " (Recommended)"
REJECTED_HERE = "rejected in the dialog"
# A merge's label, now or when verified (a standing approval), and the head it names.
MERGE = re.compile(r"Merge (?:#\d+|when verified) @([0-9a-f]{7,40})")
VERIFIED = "Merge when verified"
# What a ready PR's question shows its answer acts on: its PR, base and whole head (questions).
# Its trailing space is looked at, not taken, so a rule sentence that ends in a look-alike leaves the real one whole.
SHOWN = re.compile(r" (https://\S+) into (\S+) at ([0-9a-f]{40})\.(?= )")
LAPSED = "standing-lapsed:"  # cos merge-verified's note that ends a standing approval: standing-lapsed:<seq>: why
MERGED = "standing-merged:"  # its note of a merge on approval <seq>, which ends a standing one: standing-merged:<seq>:
WAITS = "standing-waits:"  # its note of what it waits on: standing-waits:<seq>@<sha7>: why
WHEN_VERIFIED = (", to merge when verified: cos merges it at this head or one that only merges its base, once its "
                 "checks, cos evidence and the cos verify record of its check pass there; a commit of your own ends "
                 "the approval")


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
    gone offline, reaches no one."""
    for conv in dict.fromkeys(chief_conversations(ledger)):
        if effects.send(conv, text) == "delivered":
            return True, "sent to its session"
    return False, ""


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
    with open(Path(ledger) / "deliver.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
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


def redeliver():
    """Retry each answer an earlier run left undelivered (an open decision: item); a line for each."""
    lines, live = [], None
    for ledger in effects.ledgers()[1]:
        env = dict(os.environ, LEDGER_DIR=ledger)
        inbox = read_json(lambda d: isinstance(d, list), "ledger", "inbox", "--all", "--json", env=env) or []
        # An earlier build's heartbeat filed decision: items for a reject the human then told by hand: not ours.
        waiting = [i for i in inbox if isinstance(i, dict) and i.get("status") == "open" and i.get("from") == "human"
                   and str(i.get("key") or "").startswith(TOLD)]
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


def ledger_items(ledger, live, reads, objects, claimed=None):
    """The ledger's queue items; claimed, when given, gains the PR of each open task, so its cos watch item
    does not bypass the task's after hold and decisions."""
    env = dict(os.environ, LEDGER_DIR=ledger)
    found = effects.read_board(env)
    inbox = read_json(lambda d: isinstance(d, list), "ledger", "inbox", "--all", "--json", env=env)
    if found is None or inbox is None:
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

    for t, after, _, _ in effects.open_rows(found, prs):
        try:
            f = t.get("fields") or {}
            if claimed is not None and prstate.pr_key(f.get("pr")):
                claimed.add(prstate.pr_key(f.get("pr")))
            if live is not None:
                mine, records = lead_pane(t, live, reads, env)
                if records is not None and effects.classify(records, time.time()) == "waiting_input":
                    r = effects.root(records)
                    add("prompt", t["id"], t, r.get("updated_at"), f"prompt: {r.get('msg') or '-'}",
                        session=mine[0]["session"], block=mine[0]["block"])
            url, s = f.get("pr") or "", matched(prs.get(t["id"]), f.get("pr"))
            if not url or s and s.get("state") != "OPEN":
                continue
            line = url
            if s:
                # A review_waived reason leads the title, so the queue and merge question show it whoever set it: cos
                # evidence alone checks that the chief did.
                waived = f.get("review_waived")
                title = f"[review waived: {prstate.one_line(str(waived))}] {s['title']}" if waived else s["title"]
                line = f"#{s['number']} {title} (review {s['review']}, checks {s['checks']['rollup']})"
            events = history(t["id"], env)
            if events is None:
                # Listed rather than hidden, saying why, read of its PR or not, since a lapse it holds goes unread:
                # showing the human a PR is safe, and cos start's queue cap counts it.
                print(f"cos queue: {name} {t['id']}: its history could not be read; listed as stalled", file=sys.stderr)
                add("stalled", t["id"], t, s.get("updated_at"), f"its history could not be read: {line}",
                    sha=s.get("sha") or "")
                continue
            if not s:
                # No good read of its PR in Restate, or Restate unread: listed from the ledger alone once its standing
                # approval lapsed, saying why.
                gone = lapsed(events)
                if gone:
                    add("stalled", t["id"], t, "", f"its PR has no good read yet: {url}", lapsed=gone)
                continue
            # A PR the human approved to merge when verified, ready or not: cos merge-verified merges it (merging),
            # unless it has merged it already.
            d = covering(ledger, t, events)
            merging = d and waits(d, s["sha"], events)
            if d and not merging:
                continue
            # Why its approval lapsed, until the human decides it after the lapse (lapsed): listed, ready or not,
            # flagged or not, whatever the human decided at this head before. Else a decision at this head takes it out.
            gone = None if d else lapsed(events)
            if not gone and verdicts(t["id"], s["sha"], url, env, events) & {"approve", "reject"}:
                continue
            updated = prstate.epoch(s.get("updated_at") or "")
            # A ready PR reaches the human only once cos verify reproduced its check at that head; a merging one
            # cos merge-verified gates itself.
            checked = s.get("ready") and not merging and f.get("check")
            unverified, r = verify.judge(s["sha"], f["check"]) if checked else (None, None)
            if merging or s.get("ready") and unverified is None:
                # What its record passed with that weakens a test, of the read that passed it, ends its ask and its
                # title, which the merge question shows; the base it was verified on ends its ask alone, since how far
                # behind it is changes as the base moves, and a question that changes is asked again.
                notes = verify.notes(r) if r else []
                on = verify.verified_on(r, f.get("worktree") or "") if r else None
                noted = f" ({'; '.join(notes)})" if notes else ""
                shown = f" ({'; '.join(notes + [on])})" if on else noted
                add("ready", t["id"], t, s.get("committed_at") or s.get("updated_at"),
                    f"merging when verified: {merging}" if merging
                    else f"merge {line}" + (f" after {after}" if after else "") + shown, sha=s["sha"],
                    held=held(f, s["sha"]), title=title + noted, after=after,
                    base=s.get("base") or "", repo=repo_of(url), merging=merging, lapsed=gone)
            elif unverified is not None:
                add("stalled", t["id"], t, s.get("updated_at"), f"not verified at {s['sha'][:7]}: {unverified}: {line}",
                    sha=s["sha"], lapsed=gone)
            elif gone:
                add("stalled", t["id"], t, s.get("updated_at"), f"not ready: {line}", sha=s["sha"], lapsed=gone)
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
    """A ready item per cos watch PR whose PR object reads it ready, not yet decided at its head, with the base its
    last read shows when that read is at the ready head, else none (merge refuses it); a PR an open ledger task
    holds (claimed) is left to its ledger item."""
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
            last = st.get("last") if isinstance(st.get("last"), dict) else {}
            items.append({"id": f"{WATCH}:ready:{m[1]}/{m[2]}#{m[3]}", "ledger": WATCH, "dir": None, "kind": "ready",
                          "task": None, "lead": st.get("owner") or "", "at": r.get("at") or "", "pr": url,
                          "ask": prstate.one_line(f"merge #{r['number']} {r['title']} (review {r['review']}, "
                                                  f"checks {r['checks']})"),
                          "sha": r["sha"], "base": (last.get("base") or "") if last.get("sha") == r["sha"] else "",
                          "diff": r.get("diff"), "t": {},
                          "status": pr_status({"checks": {"rollup": r["checks"]}, "review": r["review"], "ready": True,
                                               "state": "OPEN"})})
        except (KeyError, TypeError, AttributeError) as exc:
            print(f"cos queue: {url}: skipped, bad data: {exc!r}", file=sys.stderr)
    return items


def held(fields, sha):
    """Whether the chief sent the task's PR back at head sha: the task's held field is that head (7+ characters)."""
    h = fields.get("held") or ""
    return len(h) >= 7 and sha.startswith(h)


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
    rows = effects.open_rows(found, prs)
    for t, after, wait_for, wait_status in rows:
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
                nxt += f" after {after}" if nxt == "human merges" and after else ""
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


def history(task, env):
    """The task's ledger events (show_task); None when they cannot be read."""
    shown = show_task(task, env)
    return None if shown is None else shown["history"]


def verdicts(task, sha, pr, env, events=None):
    """The human's verdicts on task's PR pr at head sha, from the task's ledger history (events, when read already, else
    read here, a failed read giving none, as cos side's merge order alone takes it): its decisions keyed by that PR
    (human.pr_id) or by none; a standing approval decides no head."""
    return {e.get("verdict") for e in (history(task, env) if events is None else events) or []
            if e.get("kind") == "decision" and e.get("sha") == sha and not e.get("standing")
            and (not e.get("pr") or human.pr_id(e["pr"]) == human.pr_id(pr))}


def latest_standing(events):
    """The latest decision with standing true among a task's ledger events, else None."""
    return next((e for e in reversed(events) if e.get("kind") == "decision" and e.get("standing") is True), None)


def live_standing(events):
    """The live standing approval among a task's ledger events: its latest decision with standing true, unless cos
    merge-verified's standing-lapsed:<its seq> or standing-merged:<its seq> note (its merge done) or a later reject
    of the PR's ready or stalled item (the human sent the PR back; one keyed by another PR, human.pr_id, aside) ended
    it; else None."""
    d = latest_standing(events)
    if d is None:
        return None
    ended = noted(events, (f"{LAPSED}{d.get('seq')}:", f"{MERGED}{d.get('seq')}:"))
    rejected = any(e.get("kind") == "decision" and e.get("verdict") == "reject" and on_pr(e, d)
                   for e in events[events.index(d) + 1:])
    return None if ended or rejected else d


def on_pr(e, d):
    """Whether event e is the human's decision on the ready or stalled item of approval d's PR: keyed by that PR
    (human.pr_id), or either names none (the task's)."""
    return e.get("item_kind") in ("ready", "stalled") \
        and (not e.get("pr") or not d.get("pr") or human.pr_id(e["pr"]) == human.pr_id(d["pr"]))


def lapsed(events):
    """Why the task's latest standing approval lapsed, as cos merge-verified's standing-lapsed:<its seq>: note among
    the task's events says, until the human approves or rejects that approval's PR (on_pr) after that note; else
    None."""
    d = latest_standing(events)
    if d is None:
        return None
    key = f"{LAPSED}{d.get('seq')}:"
    note = next((e for e in reversed(events) if e.get("kind") == "say" and str(e.get("text")).startswith(key)), None)
    if note is None:
        return None
    if any(e.get("kind") == "decision" and e.get("verdict") in ("approve", "reject") and on_pr(e, d)
           for e in events[events.index(note) + 1:]):
        return None
    return note["text"][len(key):].strip()


def repo_of(url):
    """<owner>/<repo>, lowercase, of a GitHub PR URL as GitHub writes one (human.pr_ref); "" for anything else."""
    ref = human.pr_ref(url)
    return f"{ref[0]}/{ref[1]}".lower() if ref else ""


def covering(ledger, t, events):
    """The human's approval cos merge-verified merges task t's PR on, t's ledger events read: its live standing
    approval, while its PR's repo is on the merge list beside the ledger directory ledger (human.merge_repos); else
    None. It makes the PR's queue item merging."""
    if repo_of((t.get("fields") or {}).get("pr")) not in human.merge_repos(ledger):
        return None
    return live_standing(events)


def when_verified(item):
    """Whether queue item is a ledger's ready PR whose repo is on the merge list beside its ledger (human.merge_repos):
    the only item the human may approve to merge when verified."""
    return item["kind"] == "ready" and bool(item.get("dir")) and item.get("repo") in human.merge_repos(item["dir"])


def after_hint(item):
    """What ready item, a PR after another's (after=), takes in place of a merge now."""
    return (f"merges only when verified: cos decide --standing {item['id']}@{item['sha']}" if when_verified(item)
            else f"merges once {item['after']}'s PR has: approve it then")


def noted(events, prefix):
    """The text of the latest note (ledger say) among a task's events that starts with prefix (a str or a tuple of
    them), else None."""
    return next((e["text"] for e in reversed(events) if e.get("kind") == "say"
                 and isinstance(e.get("text"), str) and e["text"].startswith(prefix)), None)


def waits(d, sha, events):
    """What approval d, which covers a task's PR (covering), waits on to merge it at head sha, as cos merge-verified's
    latest note of it among the task's events says (standing-waits:<d's seq>@<sha7>: why): "waits on <why>"; "not
    judged at <sha7> yet" when that note is of another head, or none is written; None once it merged the PR on d
    (standing-merged:<d's seq>:)."""
    if noted(events, f"{MERGED}{d['seq']}:"):
        return None
    at, _, why = (noted(events, f"{WAITS}{d['seq']}@") or "").partition(": ")
    return f"waits on {why}" if at == f"{WAITS}{d['seq']}@{sha[:7]}" else f"not judged at {sha[:7]} yet"


def queue(only=None, reads=None, read=None):
    """(the ranked items, the problems met reading them, the Rex workers, the Restate objects or None). read, the
    (workers, objects) an earlier call returned, is used instead of reading Rex and Restate again (cos side between
    its minute reads)."""
    found = [d for d in effects.ledgers()[1] if only in (None, Path(d).name)]
    problems, items, reads = [], [], {} if reads is None else reads
    live = read[0] if read else effects.live_workers() if found else []
    if live is None:
        problems.append("rex-agents status --all failed: leads waiting on a prompt are not listed")
    try:
        objects, why = (read[1], "at the last read") if read else (board.read(), "")
    except ingress.Error as exc:
        objects, why = None, exc
    if objects is None:
        problems.append(f"restate unreachable: ready, stalled and cos watch PRs are not listed, but for a PR whose "
                        f"approval lapsed: {why}")
    claimed = set()
    for ledger in found:
        got = ledger_items(ledger, live, reads, objects, claimed)
        if got is None:
            problems.append(f"{ledger}: {UNREAD}")
        items += got or []
    if only in (None, WATCH) and objects is not None:
        items += watch_items(objects, claimed)
    now = time.time()
    items.sort(key=lambda i: (RANK["merging" if i.get("merging") else i["kind"]], prstate.epoch(i["at"]) or now))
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
             + (f"  ({stat(i['diff'])})" if i["diff"] else "")
             + (f"\n    approval lapsed: {i['lapsed']}" if i.get("lapsed") else "") for i in items]
    return "\n".join(lines) or "queue empty: nothing needs you"


def agent():
    return human.not_human()


def decide(qid, verdict, reason, shown=None, standing=False, saw=None):
    """cos decide, --next, --serve and cos side: refused inside an agent, else as_human."""
    why = agent()
    if why:
        return 3, f"cos decide: only the human decides, and {why}; nothing recorded. Run it from your own shell."
    return as_human(qid, verdict, reason, shown, standing=standing, saw=saw)


def find(qid):
    """(qid's item in the queue now, the Rex workers, None), else (None, None, why nothing is recorded)."""
    items, problems, live, _ = queue(only=qid.split(":", 1)[0])
    item = next((i for i in items if i["id"] == qid), None)
    if item is None:
        return None, None, "\n".join([f"cos decide: {qid} is not in the queue (unknown, or no longer waiting); "
                                      "nothing recorded. cos queue lists the items."] + problems)
    return item, live, None


def as_human(qid, verdict, reason, shown=None, found=None, tid=None, standing=False, saw=None):
    """The human's decision on qid, recorded and acted on, for a caller that knows the human made it: decide, or the
    asker's hook with the human's answer (dialog). shown, the head the human saw (all of it, or 7 or more characters),
    else None. found, a find(qid) the caller made already. tid, the asker's AskUserQuestion call the human answered,
    when its hook decides (act). standing, an approve of a ledger's ready PR to merge when verified, the only approve
    an after= one takes, at the head shown, which it needs whole (40 hex digits) unless saw gives it. saw, the (PR URL,
    base, whole head) the page or the asker's question showed, else None: each must be the item's now."""
    reason = (reason or "").strip()
    if verdict not in VERDICTS:
        return 2, f"cos decide: verdict is one of {', '.join(VERDICTS)}, not {verdict!r}"
    if verdict != "approve" and not reason:
        return 2, f"cos decide: a {verdict} needs --reason"
    item, live, why = found or find(qid)
    if item is None:
        return 1, why
    if item.get("merging") and verdict == "approve":
        return 1, (f"cos decide: {qid} is merging when verified ({item['merging']}), so it takes no approve; a reject "
                   "sends it back; nothing recorded")
    if standing and (verdict, item["kind"], bool(item["dir"])) != ("approve", "ready", True):
        return 2, f"cos decide: --standing approves a ledger's ready PR, not {qid}; nothing recorded"
    if item.get("after") and verdict == "approve" and not standing:
        return 1, (f"cos decide: {qid} waits for {item['after']}'s PR to merge (after=), so it {after_hint(item)}; "
                   "nothing recorded")
    if standing and not shown:
        return 2, f"cos decide: --standing names the head you saw: {qid}@<sha>; nothing recorded"
    if standing and not saw and not re.fullmatch(r"[0-9a-f]{40}", shown):
        return 2, f"cos decide: --standing names the whole head you saw, 40 hex digits: {qid}@<sha>; nothing recorded"
    if shown is not None and not (shown == item["sha"] or len(shown) >= 7 and item["sha"].startswith(shown)):
        return 1, (f"cos decide: {qid}: the head is {item['sha'][:7] or 'none'} now, not {shown[:7] or 'none'} as shown; "
                   "nothing recorded. Reload and decide again.")
    for what, was, now in zip(("PR", "base", "head"), saw or (), (item["pr"], item.get("base"), item["sha"])):
        if was != now:
            return 1, (f"cos decide: {qid}: its {what} is {now or 'none'} now, not {was or 'none'} as shown; nothing "
                       "recorded")
    if item["dir"] is None:
        return act_watch(item, qid, verdict, reason)
    with in_ledger(item["dir"]):
        return act(item, qid, verdict, reason, live, tid, standing)


def restate():
    """The Restate objects (board.read), or None while Restate is down."""
    try:
        return board.read()
    except ingress.Error:
        return None


def askable(i):
    """Whether the asker asks item i: a ledger's ask, or its ready PR neither held nor merging when verified, nor an
    after= one off the merge list, which offers no merge until that PR merges."""
    return bool(i["dir"]) and (i["kind"] == "ask" or i["kind"] == "ready" and not (i["held"] or i["merging"])
                               and (not i["after"] or when_verified(i)))


def waiting(ledger, objects):
    """The decisions ledger holds for the human that the asker asks (askable), as cos queue ranks them, read without
    Rex and by objects, the Restate objects restate() returned; with Restate down (None), its asks alone; None when
    the ledger could not be read."""
    items, problems, _, _ = queue(only=Path(ledger).name, read=(None, objects))
    return None if any(p.endswith(UNREAD) for p in problems) else [i for i in items if askable(i)]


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


def unasked(item):
    """What ready item's merge question says of the rules its head's brief check marks UNASKED, read from
    <worktree>/.cos/brief-check/<head>.md by briefcheck.py, as cos evidence reads it. It names each id once, the first 3
    each on one line and cut to 80 characters, an ellipsis ending a cut one, and how many more its PR body holds; ""
    with none. When the lead's terms ask for brief checks (cos evidence's gate) and no file at this head lists its rules
    in a shape cos evidence takes, it says so, after the rules that did parse; a lead whose terms predate them gets "".
    A lead writes them, so they go before the PR the question shows, as its title does: dialog takes the last PR, base
    and head in the text."""
    fields = (item.get("t") or {}).get("fields") or {}
    brief, worktree = fields.get("brief"), fields.get("worktree")
    missing = " No brief check names this head's rules."
    if brief is None:
        return ""
    if not isinstance(brief, str):  # a stored brief that is no string, 0 included, may be gated; say so, never stop
        return missing  # the others
    try:  # gated as cos evidence gates: the terms file cos start wrote beside the brief asks for brief checks
        gated = bool(brief) and b".cos/brief-check/" in Path(brief.removesuffix(".md") + ".terms.md").read_bytes()
    except (OSError, ValueError):
        gated = False
    if not gated:
        return ""
    # Path("") is the chief's own directory, which may hold another task's file for this head; a stored worktree that is
    # no string must not stop the other items' questions.
    if not isinstance(worktree, str) or not worktree:
        return missing
    try:
        events = briefcheck.parse((Path(worktree) / ".cos/brief-check" / f"{item['sha']}.md").read_bytes(), item["sha"])
    except (OSError, ValueError):
        return missing
    rules = {}
    for kind, *ev in events:
        if kind == "unasked":
            rule = prstate.one_line(ev[1])
            rules.setdefault(ev[0], rule if len(rule) <= 80 else rule[:79] + "…")
    incomplete = any(kind in ("head", "problem") for kind, *_ in events)
    if not rules:
        return missing if incomplete else ""
    shown = list(rules.values())[:3]
    more = f" (+{len(rules) - 3} more in the PR body)" if len(rules) > 3 else ""
    partial = " Its brief check is incomplete, so there may be more." if incomplete else ""
    return (f" Adds {len(rules)} rule{'s' if len(rules) > 1 else ''} the ticket did not ask for: "
            f"{'; '.join(shown)}{more}.{partial}")


def questions(items):
    """The AskUserQuestion questions that put the first 4 of items to the human, one each, with the item's id tagged
    at the end of its text ([cos <id>]): the asker's hook reads it there to record the answer (dialog)."""
    got = []
    for i in items[:4]:
        if i["kind"] == "ready":
            # An after= PR merges only once its after's has: it offers no merge now.
            now = [] if i.get("after") else [{"label": f"Merge {ref(i)} @{i['sha'][:7]}",
                                               "description": "merge it at this head, then tell its lead"}]
            after = f" It waits for {i['after']}'s PR to merge first." if i.get("after") else ""
            verified = [{"label": f"{VERIFIED} @{i['sha'][:7]}",
                         "description": "cos merges it at this head or one that only merges its base, once checks, "
                                        "evidence and check pass there"}] if when_verified(i) else []
            # What its answer acts on, whole: dialog records one only while each is the item's still.
            pr = f"{i['pr']} into {i['base']} at {i['sha']}."
            got.append({"question": f"Merge {ref(i)} {i['title']}?{after}{unasked(i)} {pr} Type something to send it back to "
                                    f"its lead with your words as the reason. [cos {i['id']}]", "header": "Merge",
                        "options": now + verified + [{"label": "Hold", "description": "not now: it stays in cos queue"}],
                        "multiSelect": False})
            continue
        more = (i.get("options") or [])[4:]
        text = (i.get("text") or i["ask"]) + ("\nOther options: " + "; ".join(more) if more else "")
        got.append({"question": f"{text} [cos {i['id']}]", "header": "Decision",
                    "options": [{"label": label, "description": d} for label, d, _, _ in choices(i)],
                    "multiSelect": False})
    return got


def dialog(qid, answer, tid=None, question=""):
    """The human's answer to the asker's question on qid (questions), as Claude Code recorded it, decided through
    as_human: (code, text) as decide's. An ask's option label approves with that option, Approve and Reject decide
    so, and anything else, the human's own text, approves with it as the reason, which reaches the asker. A ready
    PR's merge label merges at the head it names, its Merge when verified label approves it standing at that head,
    and anything else sends it back with the text, each refused unless the PR, base and whole head its question's
    text shows are the item's still; Hold records nothing; a held PR is refused. An item the asker no longer asks
    (askable: merging when verified, say) is refused. No answer records nothing. tid, the AskUserQuestion call its
    PreToolUse hook cleared: inside the asker, ledger decide records the answer only while that call is cleared
    (--dialog)."""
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
    if not askable(item):
        return 1, f"cos: {qid} is no question the asker asks now ({item['ask']}); nothing recorded"
    if item["kind"] == "ready":
        # The last: the PR's title, before it, may hold anything.
        saw = [m.groups() for m in SHOWN.finditer(question or "")]
        if not saw:
            return 1, f"cos: {qid}: its question shows no PR, base and head; nothing recorded"
        merge = MERGE.fullmatch(answer)
        standing = bool(merge) and answer.startswith(VERIFIED)
        verdict, reason, shown = ("approve", "", merge[1]) if merge else ("reject", answer, None)
        return as_human(qid, verdict, reason, shown, found, tid, standing, saw[-1])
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


def merge(item, method=None):
    """Merge a ready PR at the head the human saw, by method, else the repo's default merge method, read here with the
    PR's base and head on GitHub: refused unless each is the item's, an item with no base included, since Restate's
    read may predate a retarget or a push; cos merge-verified, which names method, reads them itself right before.
    Returns (merged, method or why not)."""
    m, gh = human.pr_ref(item["pr"]), str(prstate.HERE / "cos-gh")
    if not m or not item["sha"]:
        return False, f"no PR URL as GitHub writes one and head to merge: {item['pr'] or '-'}"
    if method is None:
        if not item.get("base"):
            return False, "cannot check its base: none was read"
        ok, out, err = run(gh, item["pr"], "api", "graphql", "-f", f"o={m[0]}", "-f", f"r={m[1]}", "-F", f"n={m[2]}",
                           "-f", "query=query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){"
                           "viewerDefaultMergeMethod pullRequest(number:$n){baseRefName headRefOid}}}", timeout=60)
        try:
            repo = json.loads(out)["data"]["repository"]
            method, pr = repo["viewerDefaultMergeMethod"].lower(), repo["pullRequest"]
            now = {"base": pr["baseRefName"], "head": pr["headRefOid"]}
        except (ValueError, KeyError, TypeError, AttributeError):
            return False, (f"cannot read the repo's merge method and the PR's base and head: "
                           f"{(err or out).strip() or 'no output'}")
        for what, was in (("base", item["base"]), ("head", item["sha"])):
            if now[what] != was:
                return False, f"its {what} is {now[what]} on GitHub, not {was} as shown"
    if method not in ("merge", "squash", "rebase"):
        return False, f"unknown merge method {method!r}"
    ok, out, err = run(gh, item["pr"], "pr", "merge", item["pr"], f"--{method}", "--match-head-commit", item["sha"],
                       timeout=120)
    return (True, method) if ok else (False, (err or out).strip() or "gh pr merge failed")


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


def answer(item, verdict, reason, merged, standing=False):
    """(the line the asker gets, the answer in short), or (None, None) when the decision goes to no one."""
    kind = item["kind"]
    if verdict == "note" or kind not in ("ask", "ready", "stalled"):
        return None, None
    option, note = picked(item, verdict, reason)
    short = verdict + (f', option "{option}"' if option else "") + (f", reason: {note}" if note else "")
    subject = f'your question "{item["ask"]}"' if kind == "ask" else f"your PR {item['pr']} @ {item['sha'][:7]}"
    done = f", merged it ({merged})" if merged else WHEN_VERIFIED if standing else \
        ", the human merges it on GitHub" if kind == "stalled" and verdict == "approve" else ""
    return (f"cos decide: the human decided {item['id']} ({subject}): {verdict}"
            + (f', option "{option}"' if option else "") + done + (f", reason: {note}" if note else "")
            + (REJECTED.format(item["task"]) if kind != "ask" and verdict == "reject" else "")), short


def act(item, qid, verdict, reason, live, tid=None, standing=False):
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
    args += ["--pr", item["pr"]] if kind in ("ready", "stalled") and human.pr_ref(item["pr"]) else []
    args += ["--standing", "--base", item["base"]] if standing else []
    merged = None
    if kind == "ready" and verdict == "approve" and not standing:
        # The ledger's refusal (not the human's, decided already) comes before the merge, never after it.
        ok, out, err = run(*args, "--check")
        if not ok:
            return 1, f"cos decide: {item['pr']} was not merged, nothing recorded: {(err or out).strip()}"
        ok, merged = merge(item)
        if not ok:
            return 1, f"cos decide: {item['pr']} was not merged, nothing recorded: {merged}"
    text, short = answer(item, verdict, reason, merged, standing)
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
    elif standing:
        lines.append(f"cos merge-verified merges {item['pr']} once verified, at {item['sha'][:7]} or a later head")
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
<button data-v="approve">Approve</button><button data-v="standing">Merge when verified</button>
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
  const it = items[sel];
  document.querySelector("button[data-v=standing]").hidden = !(it && it.when_verified && merges(it));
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
function merges(it) { return it.kind === "ready" && !it.merging; }  // a merging one takes no approve
function approveLabel() { const it = items[sel]; return it && merges(it) ? "Approve & merge" : "Approve"; }
function optionId(o) { return o.split(":")[0].trim() || o; }
async function decide(verdict, option) {
  const it = items[sel];
  if (!it) return;
  const standing = verdict === "standing";
  if (standing) verdict = "approve";
  const typed = $("reason").value.trim(), reason = option ? option + (typed ? ": " + typed : "") : typed;
  if (verdict !== "approve" && !reason) { say("A " + verdict + " needs a reason.", true); $("reason").focus(); return; }
  const what = standing ? "Merge when verified: " + it.pr + " into " + it.base + " at " + it.sha : "Merge " + it.pr;
  if (verdict === "approve" && merges(it) && !confirm(what + "?")) return;
  if (busy) return;
  busy = true;
  try { await send(it, verdict, reason, standing); } finally { busy = false; }
}
async function send(it, verdict, reason, standing) {
  const body = JSON.stringify({id: it.id, verdict, reason, sha: it.sha, standing, pr: it.pr, base: it.base});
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
            return self.reply(200, {"items": [dict(public(i), when_verified=when_verified(i)) for i in items],
                                    "board": cards, "problems": problems})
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
            standing = body.get("standing", False)
            # A Merge when verified approves the PR, base and whole head the page showed.
            saw = (body["pr"], body["base"], sha) if standing is True else None
            if not all(isinstance(x, str) for x in (qid, verdict, reason, sha, *(saw or ()))) \
                    or not isinstance(standing, bool):
                raise TypeError
        except (ValueError, KeyError, TypeError):
            return self.reply(400, {"ok": False, "message": "expected JSON {id, verdict, reason, sha, standing}, and "
                                                            "pr and base with standing"})
        code, text = decide(qid, verdict, reason, shown=sha, standing=standing, saw=saw)
        self.reply({0: 200, 1: 409, 3: 403}.get(code, 400), {"ok": code == 0, "message": text})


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
             i.get("text") or i["ask"]] + ([f"approval lapsed: {i['lapsed']}"] if i.get("lapsed") else [])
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
    m = prstate.URL.search(item.get("pr") or "")
    return f"#{m[3]}" if m else item.get("task") or item["id"]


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
        if item.get("merging"):
            return None, f"merging when verified: {ref(item)} takes no approve; r sends it back; nothing recorded"
        if item.get("held"):
            return None, f"held: {ref(item)} waits for its lead's next push; nothing recorded"
        if item.get("after"):
            return None, f"after {item['after']}: {ref(item)} {after_hint(item)}; nothing recorded"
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
    if not agent():
        report(redeliver())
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
        p.add_argument("id", nargs="*", help="the item's id, then its verdict (approve, reject or note); with "
                                             "--standing, one or more ids, each <id>@<the head you saw>")
        p.add_argument("--reason", default="")
        p.add_argument("--standing", action="store_true", help="approve each ready PR to merge when verified")
        p.add_argument("--sha", help="with --standing and one id, the whole head you saw (40 hex digits)")
        a = p.parse_args(argv[1:])
        if not (a.id if a.standing else len(a.id) == 2 and a.id[1] in VERDICTS):
            p.error(f"give an id and a verdict ({', '.join(VERDICTS)}), or --standing and ids")
        if a.sha is not None and not a.standing:
            p.error("--sha goes with --standing")
        # Each standing approval names the head the human saw: <id>@<sha>, or --sha with one id.
        heads = [(i.rpartition("@")[0], i.rpartition("@")[2]) if "@" in i else (i, a.sha) for i in a.id]
        if a.standing and (a.sha is not None and len(a.id) != 1 or not all(sha for _, sha in heads)):
            p.error("--standing names the head you saw: <id>@<sha> or --sha <sha> with one id")
        if not agent():
            report(redeliver())
        code = 0
        for qid, sha in heads if a.standing else [(a.id[0], None)]:
            got, text = decide(qid, "approve" if a.standing else a.id[1], a.reason, shown=sha, standing=a.standing)
            print(text, file=sys.stdout if got == 0 else sys.stderr)
            code = max(code, got)
        return code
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
