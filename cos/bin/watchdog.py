#!/usr/bin/env python3
"""cos watchdog: a lead with a PR is kept on its PR's wakes, a PR wake no live session takes goes to the chief, and an
inbox item whose ring reached no chief is rung again.

  cos watchdog          what --auto would do for each PR task and pending ring; it writes and sends nothing
  cos watchdog --auto   act on it, as `cos serve` does each minute unless machine.json's auto_watchdog is off

For each open task with a PR, its PR object read through the ingress (PR.get on COS_RESTATE_INGRESS, which every
machine reaches; one line for a task whose read fails), unless it is read merged or closed: when it lists no entry for
the lead's conversation (its push went unseen, as a backgrounded `git push` does), it is subscribed with via `ledger`,
after any session there, as its push would have; PR.subscribe changes no entry already there, so a declined one stays
declined.
When the PR, read open, holds a wake no live session takes (missed, or a flagged or ready head while its lead has no
live pane; a task with no lead, the chief's own, has no pane to lose), no other active subscriber owns the PR, and its
lead has no `cos teammate ask` in flight under waiting.WAIT_S, one inbox item per wake key goes to the driver, keyed
orphan:<hash of the PR and wake key>, and the chief is rung until Reason delivers it or finds no live chief, unless the
item is answered first; the task's record keeps the item rung, and goes once its task ends or leaves the ledger.
Then each open inbox item whose ring is pending (filed with ledger ask --ring, as cos tell and cos flag file theirs,
when no live chief took their ring) rings the ledger's chief with its text and (inbox #<n>), through
review_queue.ring_item, until a ring reaches it (ledger rung) or the item closes; a ledger with none makes no call for
it, and an answer cos decide left undelivered (a decision: item) is never rung here. A ledger whose deliver.lock
another run holds is not waited for, and one whose chief has no live address, or whose Reason who fails, is asked of
Reason once per conversation of its chief: its items left wait for the next pass. An item whose send Reason only
queued or failed, whose chief moved during its lookup, or whose ledger failed, is rung again next pass, and the
ledger's next item still rings.
A pass that cannot read rex-agents reads each ledger's inbox alone and rings its pending items, with no board read, no
PR task followed and the record left as it was, and exits 1.
<state root>/.sessions/watchdog.json is its record; an entry may hold keys an older cos wrote there, which nothing
reads.
"""
import hashlib
import os
import sys
from pathlib import Path

import effects
import ingress
import keys
import prstate
import review_queue
import revive
import waiting
from claim import person
from revive import now

USAGE = "usage: cos watchdog [--auto]"
RECORD = "watchdog.json"
SAID = {"delivered": "told its {}", "unreachable": "its {} not reached",
        "unknown": "its {} unknown, tried again next pass"}


def tell(rung, ledger, conv, text):
    """Sends text to ledger's chief (rung "chief"; conv is unused) with review_queue.chief_send: delivered; unreachable
    only when each of its conversations was absent or queued, none at all included; else unknown, told again next
    pass: Reason's who or send failed for one, or a chief process that ran one stopped running it during its lookup
    (moved)."""
    got = review_queue.chief_send(ledger, text)
    return "delivered" if "delivered" in got else "unreachable" if got <= {"absent", "queued"} else "unknown"


def subscribe(t, url, conv, live):
    """PR.subscribe for t's lead, as its push would have, after any session already there."""
    f = t.get("fields") or {}
    address, worktree, mine = effects.conversation_address(conv), f.get("worktree") or "", effects.lead_panes(t, live)[1]
    sub = {"conv": conv, "address": address if isinstance(address, str) else "", "worktree": worktree, "via": "ledger",
           "person": person(), "pane": mine[0]["block"] if len(mine) == 1 else "",
           "cwd": os.path.realpath(worktree) if worktree else ""}
    ingress.send("PR", url, "subscribe", {"sub": sub, "take": False})


def follow(ledger, tasks, live, recs, save, items, auto):
    """One pass over the ledger's open tasks with a PR not read merged or closed: a lead the PR object does not list is
    subscribed, and a PR read open whose wake no live session takes is filed for the chief and rung, unless its lead
    waits on a teammate's answer (waiting.live, read when that wake is found). items are the ledger's open inbox items:
    an orphan item on the task's history but not among them was answered."""
    env, label = dict(os.environ, LEDGER_DIR=ledger), Path(ledger).name
    for t in tasks:
        pr = (t.get("fields") or {}).get("pr")
        # A compare key has no PR object to subscribe to: nothing reads one yet.
        url = keys.change_key(pr) if keys.is_pr(pr) else None
        if t.get("state") in ("done", "dropped") or not url:
            continue
        key = f"{label}/{t.get('id')}"
        try:
            state = ingress.call("PR", url, "get", timeout=5) or {}
            s = state["last"] if isinstance(state.get("last"), dict) else {}
            if s.get("state") in ("MERGED", "CLOSED"):
                continue
            # A task with no lead (the chief's own) has no lead conversation, even one rex-agents records under its id.
            led = prstate.has_lead(t)
            conv, subs = (effects.lead_conversation(t) if led else None), ingress.subscribers(state)
            if conv and all(x["conv"] != conv for x in subs):
                if auto:
                    subscribe(t, url, conv, live)
                print(f"{key}: {url} lists no entry for its lead: " + ("subscribed it" if auto else "would subscribe it"))
                continue
            owner = state.get("owner")
            held = owner != conv and any(x["owner"] == owner and x["status"] == "active" for x in subs)
            missed = state["missed"].get("key") if isinstance(state.get("missed"), dict) else None
            waits = bool(s.get("flags")) or s.get("ready") is True
            gone = led and not missed and waits and not effects.lead_panes(t, live)[1]
            wake = missed or (s.get("wake_key") if gone else None)
            if held or s.get("state") != "OPEN" or not isinstance(wake, str) or not wake:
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
            flags = wake.split("/")[1].replace("+", " ")
            why = (f"needs {flags}" if flags else "is ready to merge") + " and " + (
                "its lead has no live pane" if gone else "no session can take its wake")
            if not auto:
                print(f"{key}: {url} {why}: would file it for its chief and ring it")
                continue
            hint = effects.resume_hint({"fields": {"owner": conv, "cwd": t["fields"].get("worktree")}}) if conv else ""
            steer = ("Steer or reopen its lead (cos revive" + (f"; by hand: {hint}" if hint else "") + "), or take") \
                if led else "Take"
            text = f"cos watchdog: {url} {why} (task {key}, wake {wake}). {steer} the PR: cos watch {url} --take."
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
    """Rings the ledger's chief again with each of items, its open inbox items, whose ring is pending (filed with
    ledger ask --ring, as cos tell and cos flag file theirs, and no live chief reached since), through
    review_queue.ring_item; with auto off it says it would. A line each. An answer cos decide left undelivered (its
    decision: item, review_queue.undelivered) is never rung here: cos decide and cos queue deliver it. It never waits
    for the ledger's deliver.lock, which a cos tell or cos flag holds while it files and rings: once that lock is held
    (busy), or none of the chief's conversations has a live address or Reason's who failed (absent), the rest wait for
    the next pass, which would meet it too; a send Reason only queued or failed, which may be one message's, or a
    chief that moved during the lookup (waiting), holds up no other."""
    label = Path(ledger).name
    pending = [i for i in items if i.get("ring") == "pending" and isinstance(i.get("n"), int)
               and not review_queue.undelivered(i)]
    for k, i in enumerate(pending):
        if not auto:
            print(f"{label}: inbox #{i['n']}: its ring is pending: would ring its chief")
            continue
        try:
            state, how = review_queue.ring_item(ledger, i["n"], wait=False)
        except Exception as exc:  # the ledger's other items run
            print(f"{label}: inbox #{i['n']}: ring failed, rung again next pass: {type(exc).__name__}: {exc}")
            continue
        print(f"{label}: inbox #{i['n']}: {how}"
              + (", rung again next pass" if state in ("waiting", "absent", "busy", "failed") else ""))
        if state in ("busy", "absent"):
            rest = [f"#{j['n']}" for j in pending[k + 1:]]
            if rest:
                print(f"{label}: inbox {', '.join(rest)}: rung next pass, as #{i['n']} is")
            return


def open_items(ledger):
    """The ledger's open inbox items, or None when ledger inbox cannot be read."""
    inbox = effects.read_json(lambda d: isinstance(d, list), "ledger", "inbox", "--all", "--json",
                              env=dict(os.environ, LEDGER_DIR=ledger))
    return None if inbox is None else [i for i in inbox if isinstance(i, dict) and i.get("status") == "open"]


def watch(ledger, live, recs, save, auto):
    """One pass over the ledger: the record of each task that ended or left it dropped, the follow-up of its PR tasks,
    then the ring of each inbox item whose ring is pending, with auto acted on and recs kept, else printed."""
    env, label = dict(os.environ, LEDGER_DIR=ledger), Path(ledger).name
    board = effects.read_board(env)
    items = open_items(ledger) if board else None
    if board is None or items is None:
        print(f"{label}: ledger read failed")
        return
    kept = {f"{label}/{t.get('id')}" for t in board["tasks"] if t.get("state") not in ("done", "dropped")}
    for key in [k for k in recs if k.partition("/")[0] == label and k not in kept]:
        del recs[key]
    follow(ledger, board["tasks"], live, recs, save, items, auto)
    ring(ledger, items, auto)


def ring_only(ledger, auto):
    """The ring of each of the ledger's pending inbox items, from its inbox alone: a pass that cannot read rex-agents
    reads no board, follows no PR task and leaves the record as it was."""
    items = open_items(ledger)
    if items is None:
        print(f"{Path(ledger).name}: ledger read failed")
        return
    ring(ledger, items, auto)


def main(argv):
    if argv not in ([], ["--auto"]):
        print(USAGE, file=sys.stderr)
        return 2
    live = effects.live_workers(timeout=effects.SUPERVISOR_S if argv else None)
    if live is None:
        print("cos watchdog: rex-agents status --all failed", file=sys.stderr)
        for ledger in effects.ledgers()[1]:
            try:
                ring_only(ledger, bool(argv))
            except Exception as exc:  # the next ledgers run
                print(f"{Path(ledger).name}: cos watchdog's rings failed: {type(exc).__name__}: {exc}")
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
