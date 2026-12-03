#!/usr/bin/env python3
"""The suggestion box's weekly triage, which cos distill runs: the improvement ideas agents file with `cos flag --idea`
(open inbox items to `ideas`, which ring no one), folded by ledger and cause, ranked, and the top ones put to the human
in cos queue.

An idea is an item flag filed to `ideas` with no task, its text an IDEA header (flag.parse), on a line the ledger
committed. Its cause is the slug distill's session gave it last (an `idea` row in outcomes.jsonl). One with none joins
the row of the last earlier idea with its key (the same idea from the same sender with the same evidence, filed again),
else is a row of its own, #<seq>, which no slug can be. A row ranks by its distinct sources (the <ledger>/<task> that
filed each idea) plus the distinct tasks whose lessons carry its cause, then oldest first.

Which ideas an ask to the human covers is recorded, never derived from its key: right after the ledger takes an ask,
the triage appends an `idea-ask` row (ledger, ask seq, idea seqs) to outcomes.jsonl, and it ignores an open ask with no
such row, naming it in the report. The human's answer is the decision ledger decide records on the ask (its n), never
an answer's actor: approve with build, later or drop, or reject, which drops; any other decision, or an ask answered
with none, reads as later with a note. An ask with a decision is decided though it is still open. Status is never
stored: a row is asked while an ask covering one of its ideas is open and undecided, else takes the latest decision on
the asks covering its ideas, else is proposed, or closed when none of its ideas is open.

A run asks about at most 3 rows, the highest ranked first: proposed ones, and later or dropped ones with new evidence
(an idea no ask covered, from a source or with an evidence path none of the row's covered ideas has); fewer as cos queue
nears COS_QUEUE_MAX items (5), and none when it cannot be read. A row with an open ask gets no other, so two rows that
merge while each has an open ask wait on both. A row decided build, or drop with no new evidence, is settled: each open
idea answered with the decision, then each source ledger's chief told about each idea answered in this run, by an inbox
item that rings no one.

Runs under the system python3 (3.9); stdlib only."""
import hashlib
import json
import os
import re
import shlex
import sys
import time

import effects
import flag
import prstate

HERE = os.path.dirname(os.path.realpath(__file__))
IDEAS = "ideas"  # an idea item's recipient, and the name the triage writes as
MAX_ASKS = 3
# The human's options on a row's ask, by id: what each says, and the row's status once picked.
CHOICES = {"build": ("start a lead for it", "building"), "later": ("keep it in the box", "later"),
           "drop": ("close it; to record why, reject with your reason instead", "dropped")}
# A settled row: what its ideas' answers say, and what that means for the agent that filed one.
SETTLED = {"building": ("approved to build", "{ledger}'s chief starts a lead for it."),
           "dropped": ("dropped", "Filed again, it folds into the dropped row and asks no one unless it brings a new "
                                  "source or evidence path.")}
SESSION_FIELDS = ("ledger", "seq", "at", "source", "text", "evidence", "status", "answer", "cause")
OPEN = ("proposed", "asked")  # a row's statuses that wait on the human; the rest are decided


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def tag(ledger):
    """A ledger's name as part of an item's key, which takes 1-128 of A-Z a-z 0-9 . _ : / @ # + = -: the name when it
    has 64 of those at most, else its hash."""
    return ledger if re.fullmatch(r"[A-Za-z0-9._:/@#+=-]{1,64}", ledger) else digest(ledger)


def ledger_dir(state, name):
    """The ledger named name under state (a dir not starting with a dot, holding events.jsonl, as retro reads them), or
    None."""
    where = os.path.join(state, name)
    return where if name and not name.startswith(".") and "/" not in name \
        and os.path.isfile(os.path.join(where, "events.jsonl")) else None


def causes(rows):
    """Each (ledger, seq)'s outcomes.jsonl row of one kind, the last one winning, as retro reads them."""
    return {(r["ledger"], r["seq"]): r for r in rows if isinstance(r.get("ledger"), str)
            and isinstance(r.get("seq"), int) and (r.get("cause") is None or isinstance(r.get("cause"), str))}


def recorded(rows):
    """The idea seqs each ask covers, by (ledger, ask seq), from outcomes.jsonl's idea-ask rows."""
    got = {}
    for r in rows:
        if isinstance(r.get("ledger"), str) and isinstance(r.get("ask"), int) and isinstance(r.get("ideas"), list):
            got.setdefault((r["ledger"], r["ask"]), set()).update(s for s in r["ideas"] if isinstance(s, int))
    return got


def committed(path):
    """Each event of a ledger's events.jsonl, skipping a line that is no JSON object with a seq, as
    distill.closed_tasks does, and a last line with no newline, which the ledger never committed (cos/ledger/store.py)."""
    with open(path, "rb") as f:
        lines = f.read().split(b"\n")[:-1]
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict) and isinstance(e.get("seq"), int):
            yield e


def verdict(ask, decision):
    """The human's answer to ask, given the decision ledger decide recorded on it last (None for none): {status,
    reason, note, seq, ask}, seq the decision's or, with none, the answer's; None while the ask waits on the human. cos
    decide records an approve's reason as "<option id>[: <the human's words>]"."""
    if decision is None and ask["status"] == "open":
        return None
    where, said = f"ask #{ask['seq']} in {ask['ledger']}", str((decision or {}).get("reason") or "")
    choice, _, words = said.partition(":")
    if decision is None:
        status, reason, note = "later", "", (f"{where} was answered {ask['answer']!r} with no decision of the "
                                             "human's: read as later")
    elif decision.get("verdict") == "approve" and choice.strip() in CHOICES:
        status, reason, note = CHOICES[choice.strip()][1], words.strip(), ""
    elif decision.get("verdict") == "reject":
        status, reason, note = "dropped", said, ""
    else:
        status, reason, note = "later", "", (f"{where}: the human decided {decision.get('verdict')} {said!r}, not "
                                             "build, later or drop: read as later")
    return {"status": status, "reason": reason, "note": note,
            "seq": ask["closed"] if decision is None else decision["seq"], "ask": ask}


def read(state, idea_rows):
    """(every idea on the machine, with the cause idea_rows give it last; every ask to the human on the box's key, by
    (ledger, seq), with its verdict), read straight from each ledger's events.jsonl, as distill.closed_tasks does."""
    given, ideas, asks = causes(idea_rows), [], {}
    for name in sorted(os.listdir(state)):
        if not ledger_dir(state, name):
            continue
        items, decisions = {}, {}
        for e in committed(os.path.join(state, name, "events.jsonl")):
            if e.get("kind") == "ask":
                items[e["seq"]] = {"ledger": name, "seq": e["seq"], "at": str(e.get("at") or ""), "to": e.get("to"),
                                   "task": e.get("task"), "actor": e.get("actor"), "key": str(e.get("key") or ""),
                                   "text": str(e.get("text") or ""), "status": "open", "answer": None, "closed": None}
            elif e.get("kind") == "answer" and isinstance(e.get("item"), int) \
                    and items.get(e["item"], {}).get("status") == "open":
                items[e["item"]].update(status="answered", answer=str(e.get("text") or ""), closed=e["seq"])
            elif e.get("kind") == "decision" and e.get("by") == "human" and isinstance(e.get("n"), int):
                decisions[e["n"]] = e
        for i in items.values():
            said = flag.parse(i["text"])
            if i["to"] == IDEAS and i["task"] is None and i["actor"] == "flag" and said and said["word"] == "IDEA":
                ideas.append(dict(i, source=said["who"], idea=said["issue"], problem=said["problem"],
                                  evidence=said["evidence"], cause=given.get((name, i["seq"]), {}).get("cause")))
            elif i["to"] == "human" and i["key"].startswith("idea-ask:"):
                asks[name, i["seq"]] = dict(i, verdict=verdict(i, decisions.get(i["seq"])))
    return ideas, asks


def items(state, idea_rows):
    """Every idea item on the machine, open or answered, as the session's ideas file holds it (SESSION_FIELDS; cause
    None for none)."""
    return [{k: i[k] for k in SESSION_FIELDS} for i in read(state, idea_rows)[0]]


def row(ledger, cause, ideas, tasks):
    """The row of ideas sharing ledger and cause, each idea with the asks covering it; tasks, how many distinct tasks
    have lessons with the cause."""
    asks = list({a["seq"]: a for i in ideas for a in i["asks"]}.values())
    waiting = [a for a in asks if a["verdict"] is None]
    last = max((a["verdict"] for a in asks if a["verdict"]), key=lambda v: v["seq"], default=None)
    pending = [i for i in ideas if i["status"] == "open"]
    if waiting or not last:
        status, reason, note, shown = ("asked" if waiting else "proposed" if pending else "closed"), "", "", waiting
    else:
        status, reason, note, shown = last["status"], last["reason"], last["note"], [last["ask"]]
    fresh = []
    if status in ("later", "dropped"):
        covered = [i for i in ideas if i["asks"]]
        seen, paths = {i["source"] for i in covered}, {p for i in covered for p in i["evidence"]}
        fresh = [i for i in ideas if not i["asks"] and (i["source"] not in seen or set(i["evidence"]) - paths)]
    sources = list(dict.fromkeys(i["source"] for i in ideas))
    return {"ledger": ledger, "cause": cause, "ideas": ideas, "asks": shown, "sources": sources, "tasks": tasks,
            "evidence": list(dict.fromkeys(p for i in ideas for p in i["evidence"])),
            "first": min(i["at"] for i in ideas), "last": max(i["at"] for i in ideas), "status": status,
            "reason": reason, "note": note, "fresh": fresh, "score": len(sources) + tasks,
            "eligible": status == "proposed" or bool(fresh),
            "settle": bool(pending) and (status == "building" or status == "dropped" and not fresh)}


def rows(ideas, asks, covers, lesson_rows):
    """The ideas folded by (ledger, cause) into rows, ranked: the most sources plus tasks with lessons on the cause
    first, then the oldest (filed first, within a ledger by seq). covers, the idea seqs each ask covers."""
    tasks, covering, groups, last = {}, {}, {}, {}
    for r in causes(lesson_rows).values():
        if r.get("cause") is not None:
            tasks.setdefault(r["cause"], set()).add((r["ledger"], str(r.get("task"))))
    for (ledger, n), covered in covers.items():
        if (ledger, n) in asks:
            for seq in covered:
                covering.setdefault((ledger, seq), []).append(asks[ledger, n])
    for i in ideas:
        same = (i["ledger"], i["key"] or i["seq"])  # a keyless idea folds with no other
        cause = last[same] = i["cause"] or last.get(same) or f"#{i['seq']}"
        groups.setdefault((i["ledger"], cause), []).append(dict(i, asks=covering.get((i["ledger"], i["seq"]), [])))
    return sorted((row(ledger, cause, mine, len(tasks.get(cause, ()))) for (ledger, cause), mine in groups.items()),
                  key=lambda r: (-r["score"], r["first"], r["ledger"], r["ideas"][0]["seq"]))


def slots(state):
    """(how many asks this run may file, why that is fewer than MAX_ASKS or ""): COS_QUEUE_MAX, read as cos start reads
    it, less every item in cos queue now under state, whose output counts whenever it is a JSON list, whatever its exit
    code, as cos start reads it; none when it is not."""
    cap = os.environ.get("COS_QUEUE_MAX") or "5"
    if not re.fullmatch(r"[1-9][0-9]*", cap):
        return 0, f"COS_QUEUE_MAX must be a whole number from 1, not {cap!r}"
    # cos queue reads the ledgers beside LEDGER_DIR's before COS_STATE's.
    env = {k: v for k, v in os.environ.items() if k != "LEDGER_DIR"}
    _, out, err = effects.run(sys.executable, os.path.join(HERE, "review_queue.py"), "queue", "--json",
                              env=dict(env, COS_STATE=state), timeout=120)
    try:
        queued = json.loads(out)
    except ValueError:
        queued = None
    if not isinstance(queued, list):
        return 0, f"cos queue could not be read: {((err.strip() or out.strip()).splitlines() or ['no output'])[-1]}"
    n = max(0, min(MAX_ASKS, int(cap) - len(queued)))
    return n, "" if n == MAX_ASKS else f"cos queue holds {len(queued)} items of COS_QUEUE_MAX {cap}"


def many(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def seqs(ideas):
    return ", ".join(f"#{i['seq']}" for i in ideas)


def idea_line(i):
    return (f"#{i['seq']} {i['at'][:10]} from {i['source']}: {prstate.one_line(i['idea'])}"
            + (f" (problem: {prstate.one_line(i['problem'])})" if i["problem"] else "")
            + ("" if i["status"] == "open" else f" [answered: {prstate.one_line(i['answer'])}]"))


def outcome(r):
    """A row's status as the report and its ask show it: the status, its asks and the human's reason."""
    return r["status"] + (f" (ask {seqs(r['asks'])})" if r["asks"] else "") + (f": {r['reason']}" if r["reason"] else "")


def counts(r):
    return f"{many(len(r['sources']), 'source')}, {many(r['tasks'], 'task')} with lessons on its cause"


def evidence(r):
    return " ".join(shlex.quote(p) for p in r["evidence"])


def ask_text(r, report):
    """The human's ask on row r, whole for a human reading it later in cos queue: the counts first, as cos queue's line
    shows it, then each idea on a line, the evidence and where the ranking is."""
    again = f" Asked again: {outcome(r)}, then new evidence in {seqs(r['fresh'])}." if r["fresh"] else ""
    return "\n".join([f"Suggestion box, {r['ledger']} ({r['cause']}): build it? {counts(r)}.{again}",
                      *(f"- {idea_line(i)}" for i in r["ideas"]),
                      *([f"evidence: {evidence(r)}"] if r["evidence"] else []), f"Ranked with the rest in {report}"])


def file_ask(r, covered, state, report):
    """File the human's ask on row r in its ledger, keyed by the idea seqs it covers, so the same ideas asked again
    find it while it is open: (its seq, None), else (None, why)."""
    ok, out, err = effects.run("ledger", "ask", "-", ask_text(r, report), "--to", "human", "--as", "driver", "--json",
                               "--key", f"idea-ask:{tag(r['ledger'])}:{digest(','.join(map(str, covered)))}",
                               *(a for c, (what, _) in CHOICES.items() for a in ("--option", f"{c}: {what}")),
                               env=dict(os.environ, LEDGER_DIR=os.path.join(state, r["ledger"])))
    try:
        return json.loads(out)["seq"], None
    except (ValueError, KeyError, TypeError):
        return None, (err or out).strip() or "no output"


def settle(r, state):
    """Answer row r's open ideas with the human's decision, then tell each source ledger's chief about each idea
    answered here, by an inbox item to driver keyed idea-outcome:<the row's ledger>:<the idea's seq>, which rings no
    one; an idea whose answer fails stays open, to be answered and told about by a later run, and one from a ledger not
    on this machine is answered untold: (whether every answer was written, what it did, notes)."""
    word, then = SETTLED[r["status"]]
    [ask] = r["asks"]
    said = f"{word} by the human" + (f": {r['reason']}" if r["reason"] else "") + f" (ask #{ask['seq']})"
    label, pending = f"{r['ledger']} {r['cause']}", [i for i in r["ideas"] if i["status"] == "open"]
    answered, done, notes = [], [], []
    for i in pending:
        ok, _, err = effects.run("ledger", "answer", str(i["seq"]), said, "--as", IDEAS,
                                 env=dict(os.environ, LEDGER_DIR=os.path.join(state, r["ledger"])))
        if ok:
            i.update(status="answered", answer=said)
            answered.append(i)
            done.append(f"answered #{i['seq']}")
        else:
            notes.append(f"{label}: answering #{i['seq']} failed, so it stays open for the next run: {err.strip()}")
    for i in answered:
        name = i["source"].partition("/")[0]
        where = ledger_dir(state, name)
        if where is None:
            notes.append(f"{label}: {i['source']} is in no ledger on this machine, so no one is told about #{i['seq']}")
            continue
        ok, _, err = effects.run("ledger", "ask", "-", f"Suggestion box: your idea #{i['seq']} in {r['ledger']} "
                                 f"({r['cause']}) was {said}. {then.format(ledger=r['ledger'])}", "--to", "driver",
                                 "--as", IDEAS, "--key", f"idea-outcome:{tag(r['ledger'])}:{i['seq']}",
                                 env=dict(os.environ, LEDGER_DIR=where))
        if ok:
            done.append(f"told {name} about #{i['seq']}")
        else:
            notes.append(f"{label}: telling {name} about #{i['seq']} failed: {err.strip()}")
    return len(answered) == len(pending), done, notes


def render(ranked, run, dry):
    """The report's lines: the open rows ranked, the decided ones, then run, this run's own lines."""
    lines = ["# Suggestion box" + (" (dry run: nothing filed or written)" if dry else ""), "",
             "Every idea filed with `cos flag --idea`, folded by ledger and cause, ranked by its sources plus the tasks "
             "with lessons on its cause.", "", "## Open, ranked", ""]
    opened = [r for r in ranked if r["status"] in OPEN]
    for k, r in enumerate(opened, 1):
        lines.append(f"{k}. {r['ledger']} {r['cause']}: {outcome(r)}; {counts(r)}; filed {r['first'][:10]} to "
                     f"{r['last'][:10]}")
        lines += [f"   - {idea_line(i)}" for i in r["ideas"]]
        lines += [f"   - evidence: {evidence(r)}"] if r["evidence"] else []
    lines += [] if opened else ["- none"]
    lines += ["", "## Decided", ""]
    for r in ranked:
        if r["status"] not in OPEN:
            lines.append(f"- {r['ledger']} {r['cause']}: {outcome(r)}"
                         + (f"; new evidence since in {seqs(r['fresh'])}" if r["fresh"] else ""))
            lines += [f"   - {idea_line(i)}" for i in r["ideas"]]
    lines += [] if len(opened) < len(ranked) else ["- none"]
    return lines + ["", "## This run", "", *run]


def triage(state, outcomes, record, report, dry):
    """The suggestion box's run over every ledger under state: (its report's lines, one line for the main report).
    outcomes(kind) reads outcomes.jsonl's rows of a kind, and record(rows) appends rows to it; report, where the report
    goes, which each ask names. A dry run files and records nothing, and reads cos queue only to count its slots."""
    ideas, asks = read(state, outcomes("idea"))
    covers = recorded(outcomes("idea-ask"))
    ranked = rows(ideas, asks, covers, outcomes("lesson"))
    eligible = [r for r in ranked if r["eligible"]]
    n, why = slots(state) if eligible else (0, "")
    asked, settled, whole, notes = [], [], 0, [r["note"] for r in ranked if r["note"]]
    # shortcut: the queue is counted once, before the asks, so an ask another writer files meanwhile can take cos queue
    # past COS_QUEUE_MAX, as cos start's read-then-write can; serialize the queue's writers if that ever matters.
    for r in eligible[:n]:
        covered = sorted(i["seq"] for i in r["ideas"])
        seq, failed = (None, None) if dry else file_ask(r, covered, state, report)
        if failed:
            notes.append(f"{r['ledger']} {r['cause']}: the ask failed: {failed}")
        elif dry:
            asked.append(f"would ask: {r['ledger']} {r['cause']}")
        else:
            # Right after the ask: a run that stops between the two finds the ask again on its key.
            record([{"v": 1, "kind": "idea-ask", "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                     "ledger": r["ledger"], "ask": seq, "ideas": covered}])
            covers[r["ledger"], seq] = set(covered)
            asked.append(f"asked #{seq}: {r['ledger']} {r['cause']}")
            r.update(status="asked", asks=[{"seq": seq}], reason="")
    for r in (r for r in ranked if r["settle"]):
        if dry:
            settled.append(f"would settle {r['ledger']} {r['cause']}: answer "
                           f"{seqs([i for i in r['ideas'] if i['status'] == 'open'])}")
        else:
            complete, did, more = settle(r, state)
            whole += 1 if complete else 0
            settled.append(f"{'settled' if complete else 'settled in part'} {r['ledger']} {r['cause']}: "
                           f"{', '.join(did) or 'nothing'}")
            notes += more
    notes += [f"ask #{k} in {ledger} has no record in outcomes.jsonl of the ideas it covers: ignored"
              for (ledger, k), a in asks.items() if a["status"] == "open" and (ledger, k) not in covers]
    uncaused = sum(1 for i in ideas if i["status"] == "open" and not i["cause"])
    if uncaused:
        notes.append(f"{many(uncaused, 'open idea')} with no cause yet, each in its own row or its key's until the "
                     "session names one")
    fewer = why or ("the box is empty" if not ranked
                    else f"{many(len(eligible), 'row')} eligible" if len(eligible) < MAX_ASKS else "")
    run = [f"- {line}" for line in asked + settled]
    run += [f"- {many(len(asked), 'ask')} of at most {MAX_ASKS}: {fewer}"] if fewer else []
    opened = sum(1 for r in ranked if r["status"] in OPEN)
    return render(ranked, run + [f"- note: {note}" for note in notes], dry), \
        f"{many(opened, 'open row')}, {many(len(asked), 'ask')} filed, {many(whole, 'row')} settled: {report}"
