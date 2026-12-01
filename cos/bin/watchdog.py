#!/usr/bin/env python3
"""cos watchdog: a lead with no PR that goes quiet gets nudged, then its chief is told, then the human gets a pop-up.

  cos watchdog          each watched lead's observation and what --auto would do; it writes and sends nothing
  cos watchdog --auto   act on it, as `cos serve` does each minute unless machine.json's auto_watchdog is off

It watches a lead whose task is active with no pr and no wait_for, with no open item in the ledger's inbox on its
task, from it or to it (it waits on someone), whose conversation is known and has not exited cleanly, and that one live
pane its owner runs. A Claude Code lead is read from its session registry, transcript and subagent transcripts; another
from its Rex pane's status records. RULES says when each kind of quiet opens an incident and whom it tells first;
LADDER says who is told next when a rung cannot be reached, or when the lead makes no progress ANSWER_S after one was.
One incident per task and conversation; the condition gone clears it. <state root>/.sessions/watchdog.json is its
record.
"""
import json
import os
import sys
import time
from pathlib import Path

import effects
import prstate
import restart
import review_queue
import revive
from claim import end_mark, state_root
from identities import OWNER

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


def now():
    return time.time()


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


def scope(t, live, items):
    """(the lead's conversation, its one pane) while the watchdog covers it, else (None, None). An open inbox item on
    its task, from it or to it means it waits on someone: an ask it filed, its question its chief passed on, or an
    answer not yet delivered."""
    f, names = t.get("fields") or {}, {t.get("id"), t.get("lead") or t.get("id")}
    if t.get("state") != "active" or f.get("pr") or f.get("wait_for") \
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


def send(conv, text):
    """delivered when Reason took text for conv's live address; unreachable with no live address, or queued for one
    offline; unknown when Reason cannot be read or its send fails."""
    address = effects.conversation_address(conv)
    if address is effects.READ_FAILED:
        return "unknown"
    if not isinstance(address, str) or not address:
        return "unreachable"
    ok, out, _ = effects.run(effects.REASON, "send", address, text, timeout=60)
    return "unknown" if not ok else "unreachable" if "queued:" in out else "delivered"


def tell(rung, ledger, conv, text):
    if rung == "lead":
        return send(conv, text)
    if rung == "chief":  # unreachable only when each of its conversations is
        got = set()
        for c in dict.fromkeys(review_queue.chief_conversations(ledger)):
            got.add(send(c, text))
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


def watch(ledger, live, recs, save, auto):
    """One pass over the ledger's leads: with auto, each due incident acted on and recs kept; else each lead printed."""
    env, label = dict(os.environ, LEDGER_DIR=ledger), Path(ledger).name
    board = effects.read_board(env)
    inbox = effects.read_json(lambda d: isinstance(d, list), "ledger", "inbox", "--all", "--json", env=env) \
        if board else None
    if board is None or inbox is None:
        print(f"{label}: ledger read failed")
        return
    items = [i for i in inbox if isinstance(i, dict) and i.get("status") == "open"]
    t0, kept = now(), set()
    for t in board["tasks"]:
        if t.get("state") in ("done", "dropped"):
            continue
        key = f"{label}/{t.get('id')}"
        kept.add(key)
        try:
            conv, pane = scope(t, live, items)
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
    live = effects.live_workers()
    if live is None:
        print("cos watchdog: rex-agents status --all failed", file=sys.stderr)
        return 1
    if not argv:
        recs = peek()
        for ledger in effects.ledgers()[1]:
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
