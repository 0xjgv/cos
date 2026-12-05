#!/usr/bin/env python3
"""cos watchdog: a lead with no PR that goes quiet gets nudged, then its chief is told, then the human gets a pop-up;
a lead with a PR is kept on its PR's wakes, and a PR wake no live session takes goes to the chief.

  cos watchdog          each watched lead's observation and what --auto would do; it writes and sends nothing
  cos watchdog --auto   act on it, as `cos serve` does each minute unless machine.json's auto_watchdog is off

It watches a lead whose task is active with no pr and no wait_for, with no open item in the ledger's inbox on its
task, from it or to it, and no `cos teammate ask` in flight under waiting.WAIT_S (it waits on someone), whose
conversation is known and has not exited cleanly, and that one live pane its owner runs. A Claude Code lead is read
from its session registry, transcript and subagent transcripts; another
from its Rex pane's status records. RULES says when each kind of quiet opens an incident and whom it tells first;
LADDER says who is told next when a rung cannot be reached, or when the lead makes no progress ANSWER_S after one was.
One incident per task and conversation; the condition gone clears it. <state root>/.sessions/watchdog.json is its
record.

Then each open task with a PR, its PR object read through the ingress (PR.get on COS_RESTATE_INGRESS, which every
machine reaches; one line for a task whose read fails), unless it is read merged or closed: when it lists no entry for
the lead's conversation (its push went unseen, as a backgrounded `git push` does), it is subscribed with via `ledger`,
after any session there, as its push would have; PR.subscribe changes no entry already there, so a declined one stays
declined.
When the PR, read open, holds a wake no live session takes (missed, or a flagged or ready head while its lead has no
live pane; a task with no lead, the chief's own, has no pane to lose), no other active subscriber owns the PR, and its
lead has no `cos teammate ask` in flight under waiting.WAIT_S, one inbox item per wake key goes to the driver, keyed
orphan:<hash of the PR and wake key>, and the chief is rung until Reason delivers it or finds no live chief, unless the
item is answered first; the task's record keeps the item rung.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

import effects
import ingress
import prstate
import restart
import review_queue
import revive
import waiting
from claim import end_mark, person, state_root
from identities import OWNER
from revive import now

USAGE = "usage: cos watchdog [--auto]"
IDLE_S, WAITING_S, QUIET_S = 240, 150, effects.HUNG_S
RULES = {"idle": (IDLE_S, "lead"), "waiting": (WAITING_S, "chief"), "quiet": (QUIET_S, "chief"),
         "error": (WAITING_S, "chief")}
LADDER = ("lead", "chief", "human")
ANSWER_S = 900  # no progress this long after a confirmed delivery: the next rung
RECORD = "watchdog.json"
TEXT = {
    "lead": ("cos watchdog: you have been idle {age} with your task active, no PR and no open ask. If you are waiting "
             "on a background build, shell or agent, check it: it may have died. Then carry on, or send your parent "
             "QUESTION: or FAILED: as your terms say."),
    "chief": ("cos watchdog: lead {key}, active with no PR, {evidence} for {age}. Look at its pane, then steer it or "
              "close it."),
    "human": ("cos: lead {key}, active with no PR, {evidence} for {age}, and neither it nor its chief has moved it. "
              "Look at it."),
}
SAID = {"delivered": "told its {}", "unreachable": "its {} not reached",
        "unknown": "its {} unknown, tried again next pass"}


def mtime(path):
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def claude(conv, pane):
    """(kind, since, evidence) of the Claude Code lead conv from Claude Code's registry, transcript and subagent
    transcripts, or None when its pane runs no Claude Code with a registry entry (not ours, as revive handles a dead
    pane) or runs another session than conv (a /clear, or a fresh claude there), whose state says nothing of conv."""
    pid = restart.foreground(pane)
    reg = restart.registry(pid) if pid else None
    if not reg or f"claude-code:{reg['sessionId']}" != conv:
        return None
    status, changed = reg.get("status"), (reg.get("statusUpdatedAt") or 0) / 1000 or None
    log = restart.transcript(pid)
    wrote = mtime(log) if log else None
    if status == "idle":
        return "idle", max(filter(None, (changed, wrote)), default=None), "has read idle"
    if status == "waiting":
        return "waiting", changed, f"has been waiting on {reg.get('waitingFor') or 'input'}"
    if status in ("busy", "shell"):
        # A background subagent reads busy and a background shell shell, with every file frozen for as long as it runs.
        agents = [mtime(p) for p in log.with_suffix("").glob("subagents/*.jsonl")] if log else []
        return ("quiet", max(filter(None, (changed, wrote, *agents)), default=None),
                f"has read {status} with no status change, transcript or subagent write")
    return None, None, f"reads {status}"


def rex_lead(pane, t0):
    """The same for another harness's lead, from its Rex pane's status records, or None when they cannot be read."""
    records = effects.pane_records(pane)
    if records is None:
        return None
    root, state = effects.root(records), effects.classify(records, t0)
    if state == "idle":
        return "idle", prstate.epoch(root["updated_at"]), "has read idle in its pane"
    if state == "waiting_input":
        return "waiting", prstate.epoch(root["updated_at"]), \
            f"has waited on a prompt in its pane ({prstate.one_line(root.get('msg')) or '-'})"
    if state in ("working", "hung"):
        return ("quiet", max(prstate.epoch(r["updated_at"]) for r in records),
                "has read working in its pane with no Rex status update")
    if state == "error":
        return "error", prstate.epoch(root["updated_at"]), \
            f"has read error in its pane ({prstate.one_line(root.get('msg')) or '-'})"
    return None, None, f"reads {state} in its pane"


def observe(conv, pane, t0):
    return claude(conv, pane) if OWNER.fullmatch(conv)[1] == "claude-code" else rex_lead(pane, t0)


def scope(t, live, items, asking):
    """(the lead's conversation, its one pane) while the watchdog covers it, else (None, None). An open inbox item on
    its task, from it or to it, or asking, its current teammate ask, means it waits on someone: an ask it filed, its
    question its chief passed on, an answer not yet delivered, or a teammate's answer."""
    f, names = t.get("fields") or {}, {t.get("id"), t.get("lead") or t.get("id")}
    if t.get("state") != "active" or f.get("pr") or f.get("wait_for") or asking \
            or any(i.get("task") == t.get("id") or {i.get("from"), i.get("to")} & names for i in items):
        return None, None
    conv = effects.lead_conversation(t)
    mine = effects.lead_panes(t, live)[1] if conv and not end_mark(conv).exists() else []
    return (conv, mine[0]) if len(mine) == 1 else (None, None)


def next_rung(r, kind, t0):
    """The rung to tell this pass about kind, from the task's record, or None while a delivered one has its time."""
    inc = (r or {}).get("incident")
    if inc and inc["kind"] == kind:
        if inc["delivered"] is None:
            return inc["rung"]
        if inc["rung"] == "human" or t0 - inc["delivered"] < ANSWER_S:
            return None
        return LADDER[LADDER.index(inc["rung"]) + 1]
    first = RULES[kind][1]
    return "chief" if first == "lead" and (r or {}).get("nudged") else first


def act(r, kind, evidence, t0, tell):
    """Opens or carries r's incident of kind and tells its rung through tell(rung), down the ladder while one is
    unreachable; each (rung, delivered | unreachable | unknown) tried. An unknown rung is tried again next pass."""
    rung = next_rung(r, kind, t0)
    if not r["incident"] or r["incident"]["kind"] != kind:
        r["incident"] = {"kind": kind, "rung": rung, "opened": t0, "delivered": None, "evidence": evidence}
    inc = r["incident"]
    inc["evidence"] = evidence
    tried = []
    for rung in LADDER[LADDER.index(rung):] if rung else ():
        inc["rung"] = rung
        got = tell(rung)
        inc["delivered"] = t0 if got == "delivered" else None
        tried.append((rung, got))
        if got == "delivered":
            r["nudged"] = r["nudged"] or rung == "lead"
        if got != "unreachable":
            break
    return tried


def tell(rung, ledger, conv, text):
    if rung == "lead":
        return effects.send(conv, text)
    if rung == "chief":  # unreachable only when each of its conversations is
        got = set()
        for c in dict.fromkeys(review_queue.chief_conversations(ledger)):
            got.add(effects.send(c, text))
            if "delivered" in got:
                return "delivered"
        return "unknown" if "unknown" in got else "unreachable"
    return "delivered" if revive.popup(text) else "unreachable"


def plan(r, kind, t0):
    """What --auto would do about a due kind this pass, for the read-only print."""
    rung = next_rung(r, kind, t0)
    if rung:
        return f"would tell its {rung}"
    inc = r["incident"]
    return f"told its {inc['rung']} {prstate.ago(t0 - inc['delivered'])} ago"


def subscribe(t, url, conv, live, take=False):
    """PR.subscribe for t's lead, as its push would have: after any session already there, else, with take, as the
    owner of its wakes, and then synchronously, so the caller can read the PR after it."""
    f = t.get("fields") or {}
    address, worktree, mine = effects.conversation_address(conv), f.get("worktree") or "", effects.lead_panes(t, live)[1]
    sub = {"conv": conv, "address": address if isinstance(address, str) else "", "worktree": worktree, "via": "ledger",
           "person": person(), "pane": mine[0]["block"] if len(mine) == 1 else "",
           "cwd": os.path.realpath(worktree) if worktree else ""}
    (ingress.call if take else ingress.send)("PR", url, "subscribe", {"sub": sub, "take": take})


def follow(ledger, tasks, live, recs, save, items, auto):
    """One pass over the ledger's open tasks with a PR not read merged or closed: a lead the PR object does not list is
    subscribed, and a PR read open whose wake no live session takes is filed for the chief and rung, unless its lead
    waits on a teammate's answer (waiting.live, read when that wake is found). items are the ledger's open inbox items:
    an orphan item on the task's history but not among them was answered."""
    env, label = dict(os.environ, LEDGER_DIR=ledger), Path(ledger).name
    for t in tasks:
        url = prstate.pr_key((t.get("fields") or {}).get("pr"))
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


def watch(ledger, live, recs, save, auto):
    """One pass over the ledger's leads: with auto, each due incident acted on and recs kept; else each lead printed.
    Then the follow-up of its PR tasks."""
    env, label = dict(os.environ, LEDGER_DIR=ledger), Path(ledger).name
    board = effects.read_board(env)
    inbox = effects.read_json(lambda d: isinstance(d, list), "ledger", "inbox", "--all", "--json", env=env) \
        if board else None
    if board is None or inbox is None:
        print(f"{label}: ledger read failed")
        return
    items = [i for i in inbox if isinstance(i, dict) and i.get("status") == "open"]
    t0, kept, in_flight = now(), set(), waiting.live(Path(ledger).parent)
    for t in board["tasks"]:
        if t.get("state") in ("done", "dropped"):
            continue
        key = f"{label}/{t.get('id')}"
        kept.add(key)
        try:
            asking = waiting.current(in_flight, ledger, t["lead"], t0) if prstate.has_lead(t) else None
            conv, pane = scope(t, live, items, asking)
            r = recs.get(key)
            if r and conv and r.get("gen") != conv:  # a new conversation starts fresh
                del recs[key]
                r = None
            seen = observe(conv, pane, t0) if conv else (None, None, "")
            if seen is None:  # unread: no decision, and its record stays
                if not auto:
                    print(f"{key}: skipped: its pane or session cannot be read")
                continue
            kind, since, evidence = seen
            due = kind if kind and since is not None and t0 - since >= RULES[kind][0] else None
            if not auto:
                if conv:
                    age = f" for {prstate.ago(t0 - since)}" if since is not None else ""
                    print(f"{key}: {kind or 'fine'}: {evidence}{age}; "
                          + (plan(r, due, t0) if due else "nothing to do"))
                elif asking:
                    print(f"{key}: {waiting.line(asking)}")
                continue
            if not due:
                if r:
                    r["incident"] = None
                continue
            r = recs.setdefault(key, {"gen": conv, "nudged": False, "incident": None})
            age = prstate.ago(t0 - since)
            tried = act(r, due, evidence, t0,
                        lambda rung: tell(rung, ledger, conv, TEXT[rung].format(key=key, evidence=evidence, age=age)))
            if tried:
                save()  # shortcut: a death between a send and this write repeats that send once
                print(f"{key}: {due} {age}: " + "; ".join(SAID[got].format(rung) for rung, got in tried))
        except Exception as exc:  # the rest of the ledger runs, and its record stays
            print(f"{key}: check failed: {type(exc).__name__}: {exc}")
    for key in [k for k in recs if k.partition("/")[0] == label and k not in kept]:
        del recs[key]
    follow(ledger, board["tasks"], live, recs, save, items, auto)


def peek():
    """The --auto record as it stands, for the read-only print: no lock and no write."""
    try:
        recs = json.loads((Path(state_root()) / ".sessions" / RECORD).read_text())
    except (OSError, ValueError):
        return {}
    return recs if isinstance(recs, dict) else {}


def main(argv):
    if argv not in ([], ["--auto"]):
        print(USAGE, file=sys.stderr)
        return 2
    live = effects.live_workers(timeout=effects.SUPERVISOR_S if argv else None)
    if live is None:
        print("cos watchdog: rex-agents status --all failed", file=sys.stderr)
        return 1
    if not argv:
        recs, ledgers = peek(), effects.ledgers()[1]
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
