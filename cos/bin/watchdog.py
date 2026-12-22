#!/usr/bin/env python3
"""cos watchdog: a lead with a PR is kept on its PR's wakes, a PR wake no live session takes goes to the chief, and an
inbox item whose ring reached no chief is rung again.

  cos watchdog          what --auto would do for each PR task and pending ring; it writes and sends nothing
  cos watchdog --auto   act on it, as `cos serve` does each minute unless machine.json's auto_watchdog is off

For each open task with a PR, its PR doc in this machine's wakes.db (one read a ledger; one line for a ledger whose
read fails), unless it is read merged or closed: when it lists no entry for the lead's conversation (its push went
unseen, as a backgrounded `git push` does), it is subscribed with via `ledger`, after any session there, as its push
would have; wakes.subscribe changes no entry already there, so a declined one stays declined. A lead whose push the
hook did see, listed on the doc of the PR's branch, is left for the wakes pass to put on the PR, for up to WAIT_S.
When the PR, read open, holds a flagged wake no live session takes (missed and on offer to none, or a flagged head while
its lead has no live pane; a kind a `cos set` rule drops counts in neither, and a paused PR has none; a task with no
lead, the chief's own, has no pane to lose; a PR only ready to merge waits in cos queue instead), no other active
subscriber owns the PR, and its lead has no `cos teammate ask` in flight under waiting.WAIT_S, one inbox item per wake
key goes to the driver, keyed orphan:<hash of the PR and wake key>, and the chief is rung until Reason delivers it or
finds no live chief, unless the item is answered first; the task's record keeps the item rung, and goes once its task
ends or leaves the ledger.
Then each open inbox item whose ring is pending (filed with ledger ask --ring, as cos tell and cos flag file theirs,
when no live chief took their ring) rings the ledger's chief through review_queue.ring_item, which never waits here for
the ledger's deliver.lock, until a ring reaches it (ledger rung) or the item closes.
<state root>/.sessions/watchdog.json is its record; an entry may hold keys an older cos wrote there, which nothing
reads.
"""
import hashlib
import os
import sys
from pathlib import Path

import effects
import keys
import prstate
import review_queue
import revive
import rules
import waiting
import wakes
from revive import now

USAGE = "usage: cos watchdog [--auto]"
RECORD = "watchdog.json"
# How long a push on its branch's doc may wait for a read to find its PR: two reads. None finds a PR that merged before
# the first, or one whose branch is not the task's.
WAIT_S = 2 * wakes.POLL
SAID = {"delivered": "told its {}", "unreachable": "its {} not reached",
        "unknown": "its {} unknown, tried again next pass"}


def tell(rung, ledger, conv, text):
    """Sends text to ledger's chief (rung "chief"; conv is unused): delivered, unreachable only when each of its
    conversations is, else unknown."""
    got = set()
    for c in dict.fromkeys(review_queue.chief_conversations(ledger)):
        got.add(effects.send(c, text))
        if "delivered" in got:
            return "delivered"
    return "unknown" if "unknown" in got else "unreachable"


def subscribe(t, url, conv, live):
    """wakes.subscribe for t's lead, as its push would have, after any session already there."""
    f = t.get("fields") or {}
    address, worktree, mine = effects.conversation_address(conv), f.get("worktree") or "", effects.lead_panes(t, live)[1]
    sub = {"conv": conv, "address": address if isinstance(address, str) else "", "worktree": worktree, "via": "ledger",
           "pane": mine[0]["block"] if len(mine) == 1 else "", "cwd": os.path.realpath(worktree) if worktree else ""}
    wakes.subscribe(url, sub)


def awaited(docs, url, branch, conv, rec):
    """Whether conv's push is on the doc of branch in url's repo and the wakes pass may yet put it on url: WAIT_S from
    the first pass that found it so, whose time rec, the task's record, keeps."""
    doc = docs.get(("Branch", f"{prstate.repo_of(url).lower()} {branch}")) or {}
    return any(x["conv"] == conv for x in wakes.subscribers(doc)) and \
        now() - rec.setdefault("waits", {}).setdefault(url, now()) < WAIT_S


def follow(ledger, tasks, live, recs, save, items, auto):
    """One pass over the ledger's open tasks with a PR not read merged or closed: a lead the PR doc does not list is
    subscribed, unless its push is awaited there, and a PR read open whose wake no live session takes is filed for the chief and rung, unless its lead
    waits on a teammate's answer (waiting.live, read when that wake is found). items are the ledger's open inbox items:
    an orphan item on the task's history but not among them was answered."""
    env, label = dict(os.environ, LEDGER_DIR=ledger), Path(ledger).name
    try:
        docs = wakes.read()
    except wakes.Error as exc:
        print(f"{label}: PR checks failed: {exc}")
        return
    for t in tasks:
        pr = (t.get("fields") or {}).get("pr")
        # A compare key has no PR doc to subscribe to: nothing reads one yet.
        url = keys.change_key(pr) if keys.is_pr(pr) else None
        if t.get("state") in ("done", "dropped") or not url:
            continue
        key = f"{label}/{t.get('id')}"
        try:
            state = docs.get(("PR", url)) or {}
            s = state["last"] if isinstance(state.get("last"), dict) else {}
            if s.get("state") in ("MERGED", "CLOSED"):
                continue
            # A task with no lead (the chief's own) has no lead conversation, even one rex-agents records under its id.
            led = prstate.has_lead(t)
            conv, subs = (effects.lead_conversation(t) if led else None), wakes.subscribers(state)
            if conv and all(x["conv"] != conv for x in subs):
                if awaited(docs, url, s.get("branch") or t["fields"].get("branch"), conv, recs.setdefault(key, {})):
                    continue
                if auto:
                    subscribe(t, url, conv, live)
                print(f"{key}: {url} lists no entry for its lead: " + ("subscribed it" if auto else "would subscribe it"))
                continue
            dropped = rules.dropped(wakes.read_rules(), url, now())
            s, owner = prstate.only(s, dropped), state.get("owner")
            held = owner != conv and any(x["conv"] == owner and x["status"] == "active" for x in subs)
            missed = state["missed"].get("key") if isinstance(state.get("missed"), dict) else None
            if missed and (wakes.silenced(state["missed"], dropped) or not
                           set(prstate.key_flags(missed)) <= set(s.get("flags") or prstate.key_flags(missed))):
                missed = None  # it names a kind a rule drops, or one the last read, which shows another, no longer does
            gone = led and not missed and s.get("flags") and not effects.lead_panes(t, live)[1]
            wake = missed or (s.get("wake_key") if gone else None)
            flags = " ".join(prstate.key_flags(wake or ""))
            # A head read only ready to merge waits in cos queue, a missed wake of an older head too.
            held = held or missed and wakes.reoffered(state)
            if held or s.get("state") != "OPEN" or not flags or (s.get("ready") is True and not s.get("flags")):
                continue
            if led and waiting.current(waiting.live(Path(ledger).parent), ledger, t["lead"], now()):
                continue
            item = "orphan:" + hashlib.sha256(f"{url}\n{wake}".encode()).hexdigest()[:16]
            if (recs.get(key) or {}).get("told") == item:
                continue
            shown = effects.read_json(lambda d: isinstance(d, dict) and isinstance(d.get("history"), list),
                                      "ledger", "show", t["id"], "--json", env=env)
            if shown is None:
                print(f"{key}: {url}: ledger show failed, tried again next pass")
                continue
            if any(isinstance(e, dict) and e.get("key") == item for e in shown["history"]) \
                    and all(i.get("key") != item for i in items):
                continue
            if rules.paused(wakes.read_rules(), url, now()):
                continue
            why = f"needs {flags} and " + ("its lead has no live pane" if gone else "no session can take its wake")
            if not auto:
                print(f"{key}: {url} {why}: would file it for its chief and ring it")
                continue
            hint = effects.resume_hint({"fields": {"owner": conv, "cwd": t["fields"].get("worktree")}}) if conv else ""
            steer = ("Steer or reopen its lead (cos revive" + (f"; by hand: {hint}" if hint else "") + "), or take") \
                if led else "Take"
            text = f"cos watchdog: {url} {why} (task {key}, wake {wake}). {steer} it: cos watch <url> --take."
            n = effects.ask(t["id"], text, "driver", item, env=env)
            if n is None:
                print(f"{key}: {url} {why}: ledger ask failed, tried again next pass")
                continue
            got = tell("chief", ledger, None, text)
            if got != "unknown":
                recs.setdefault(key, {})["told"] = item
                save()
            print(f"{key}: {url} {why}: filed #{n}, " + SAID[got].format("chief"))
        except Exception as exc:  # the ledger's other tasks run
            print(f"{key}: PR check failed: {type(exc).__name__}: {exc}")


def ring(ledger, items, auto):
    """Rings the ledger's chief again with each of items, its open inbox items, whose ring is pending; with auto off it
    says it would. A line each."""
    label = Path(ledger).name
    for i in [i for i in items if i.get("ring") == "pending"]:
        if not auto:
            print(f"{label}: inbox #{i['n']}: its ring is pending: would ring its chief")
            continue
        pending, how = review_queue.ring_item(ledger, i["n"], wait=False)
        print(f"{label}: inbox #{i['n']}: {how}" + (", rung again next pass" if pending else ""))


def watch(ledger, live, recs, save, auto):
    """One pass over the ledger: the record of each task that ended or left it dropped, the follow-up of its PR tasks,
    then the ring of each inbox item whose ring is pending, with auto acted on and recs kept, else printed."""
    env, label = dict(os.environ, LEDGER_DIR=ledger), Path(ledger).name
    board = effects.read_board(env)
    inbox = effects.read_json(lambda d: isinstance(d, list), "ledger", "inbox", "--all", "--json", env=env) \
        if board else None
    if board is None or inbox is None:
        print(f"{label}: ledger read failed")
        return
    items = [i for i in inbox if isinstance(i, dict) and i.get("status") == "open"]
    kept = {f"{label}/{t.get('id')}" for t in board["tasks"] if t.get("state") not in ("done", "dropped")}
    for key in [k for k in recs if k.partition("/")[0] == label and k not in kept]:
        del recs[key]
    follow(ledger, board["tasks"], live, recs, save, items, auto)
    ring(ledger, items, auto)


def main(argv):
    if argv not in ([], ["--auto"]):
        print(USAGE, file=sys.stderr)
        return 2
    live = effects.live_workers(timeout=effects.SUPERVISOR_S if argv else None)
    if live is None:
        print("cos watchdog: rex-agents status --all failed", file=sys.stderr)
        return 1
    if not argv:
        recs, ledgers = revive.peek(RECORD), effects.ledgers()[1]
        for ledger in ledgers:
            watch(ledger, live, recs, lambda: None, False)
        return 0
    with revive.records(RECORD) as (recs, save):
        ledgers = effects.ledgers()[1]
        labels = {Path(ledger).name for ledger in ledgers}
        for key in [k for k in recs if k.partition("/")[0] not in labels]:  # its ledger is gone
            del recs[key]
        for ledger in ledgers:
            try:
                watch(ledger, live, recs, save, True)
            except Exception as exc:  # the next ledgers run, and the record keeps what this pass told
                print(f"{Path(ledger).name}: cos watchdog --auto failed: {type(exc).__name__}: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
