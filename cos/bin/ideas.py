#!/usr/bin/env python3
"""The suggestion box's weekly triage, which cos distill runs: the improvement ideas agents file with `cos flag --idea`
(open inbox items to `ideas`, which ring no one), folded by ledger and cause, ranked, and the top ones put to the human
in cos queue.

An idea is an item flag filed to `ideas` with no task, its text an IDEA header (flag.parse), on a line the ledger
committed. Its identity is its ledger, its sender and its words (flag.normal), whatever its cause or evidence. Its
cause is the slug distill's session gave it last (an `idea` row in outcomes.jsonl). One with none joins the row of the
last earlier idea of its identity, else is a row of its own, #<seq>, which no slug can be. A row ranks by its distinct
sources (the <ledger>/<task> that filed each idea) plus the distinct tasks whose lessons carry its cause, then oldest
first.

The ledgers alone hold the box's asks and the human's answers. An ask's key, idea-ask:<its ledger's tag>:<the seqs of
the ideas it covers, joined by +>, says which ideas it covers; an open ask on that prefix whose key names no ideas is
ignored, and named in the report. The human's answer is the decision ledger decide records on the ask (its n), never an
answer's actor: approve with build, later or drop, or reject, which drops; any other decision reads as later with a
note. An ask decided but still open (the ledger stopped between the decision and its answer) is decided, and the run
answers it from the decision, so cos queue lists it no more. An ask answered with no decision reads as later with a
note, and only where no decision of the human's reaches the row.

A decision reaches an idea through its identity: an idea takes every ask that covered an idea of its identity, whatever
row either is in now. Status is never stored: a row is asked while an ask reaching one of its ideas waits on the human,
else takes the latest decision of the human's on the asks reaching its ideas, else the latest plain answer, else is
proposed, or closed when none of its ideas is open.

A run asks about at most 3 rows, the highest ranked first: proposed ones, and later or dropped ones with new evidence
(an open idea no ask covered, from a source or with an evidence path that none of the ideas the deciding ask covered
has); fewer as cos queue nears COS_QUEUE_MAX items (5), and none when it cannot be read. A row decided build, or drop
with no new evidence, is settled: for each open idea, its source ledger's chief told by an inbox item that rings no
one, then the idea answered with the decision.

Runs under the system python3 (3.9); stdlib only."""
import hashlib
import json
import os
import re
import shlex
import sys

import effects
import flag
import prstate

HERE = os.path.dirname(os.path.realpath(__file__))
IDEAS = "ideas"  # an idea item's recipient, and the name the triage writes as
MAX_ASKS = 3
ASK = "idea-ask:"  # the key prefix of the box's asks to the human
KEY_MAX = 128  # the ledger's longest key (cos/ledger/cli.py KEY)
# The human's options on a row's ask, by id: what each says, and the row's status once picked.
CHOICES = {"build": ("start a lead for it", "building"), "later": ("keep it in the box", "later"),
           "drop": ("close it; to record why, reject with your reason instead", "dropped")}
# A settled row: what its ideas' answers say, and what that means for the agent that filed one.
SETTLED = {"building": ("approved to build", "{ledger}'s chief starts a lead for it."),
           "dropped": ("dropped", "Filed again, it folds into the dropped row and asks no one unless it brings a new "
                                  "source or evidence path.")}
SESSION_FIELDS = ("ledger", "seq", "at", "source", "text", "evidence", "status", "answer", "cause")
OPEN = ("proposed", "asked")  # a row's statuses that wait on the human; the rest are decided


def tag(ledger):
    """A ledger's name as part of an item's key: the name when it is 1-64 of a-z 0-9 . _ - starting with a letter or
    digit, else = and its hash, which no such name starts with."""
    return ledger if re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", ledger) \
        else "=" + hashlib.sha256(ledger.encode()).hexdigest()[:16]


def covered(ledger, key):
    """The idea seqs the ask in ledger on key covers, as file_ask wrote them, or None for a key it never writes."""
    m = re.fullmatch(re.escape(f"{ASK}{tag(ledger)}:") + r"([0-9]+(?:\+[0-9]+)*)", key)
    return [int(s) for s in m[1].split("+")] if m else None


def identity(i):
    """What an idea is, whatever its cause or evidence: its ledger, its sender and its words."""
    return i["ledger"], i["source"], flag.normal(i["idea"])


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
    reason, note, seq, human, ask}, seq the decision's or, with none, the answer's, human whether a decision gave it;
    None while the ask waits on the human. cos decide records an approve's reason as "<option id>[: <the human's
    words>]"."""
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
    return {"status": status, "reason": reason, "note": note, "human": decision is not None,
            "seq": ask["closed"] if decision is None else decision["seq"], "ask": ask}


def read(state, idea_rows):
    """(every idea on the machine, with the cause idea_rows give it last; every ask to the human on the box's key, by
    (ledger, seq), with the idea seqs it covers, the decision on it and its verdict), read straight from each ledger's
    events.jsonl, as distill.closed_tasks does."""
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
            elif i["to"] == "human" and i["key"].startswith(ASK):
                a = asks[name, i["seq"]] = dict(i, covers=covered(name, i["key"]), decision=decisions.get(i["seq"]))
                a["verdict"] = verdict(a, a["decision"])
    return ideas, asks


def items(state, idea_rows):
    """Every idea item on the machine, open or answered, as the session's ideas file holds it (SESSION_FIELDS; cause
    None for none)."""
    return [{k: i[k] for k in SESSION_FIELDS} for i in read(state, idea_rows)[0]]


def row(ledger, cause, ideas, tasks, known):
    """The row of ideas sharing ledger and cause, each idea with the asks reaching it; tasks, how many distinct tasks
    have lessons with the cause; known, every idea by (ledger, seq)."""
    asks = list({a["seq"]: a for i in ideas for a in i["asks"]}.values())
    waiting = [a for a in asks if a["verdict"] is None]
    answered = [a["verdict"] for a in asks if a["verdict"]]
    last = max([v for v in answered if v["human"]] or answered, key=lambda v: v["seq"], default=None)
    pending = [i for i in ideas if i["status"] == "open"]
    if waiting or not last:
        status, reason, note, shown = ("asked" if waiting else "proposed" if pending else "closed"), "", "", waiting
    else:
        status, reason, note, shown = last["status"], last["reason"], last["note"], [last["ask"]]
    fresh = []
    if status in ("later", "dropped"):
        # What the human saw: the ideas the deciding ask covered, whatever row each is in now.
        saw = [known[ledger, s] for s in last["ask"]["covers"] if (ledger, s) in known]
        seen, paths = {i["source"] for i in saw}, {p for i in saw for p in i["evidence"]}
        fresh = [i for i in pending if not i["covered"] and (i["source"] not in seen or set(i["evidence"]) - paths)]
    sources = list(dict.fromkeys(i["source"] for i in ideas))
    return {"ledger": ledger, "cause": cause, "ideas": ideas, "asks": shown, "sources": sources, "tasks": tasks,
            "evidence": list(dict.fromkeys(p for i in ideas for p in i["evidence"])),
            "first": min(i["at"] for i in ideas), "last": max(i["at"] for i in ideas), "status": status,
            "reason": reason, "note": note, "fresh": fresh, "score": len(sources) + tasks,
            "eligible": status == "proposed" or bool(fresh),
            "settle": bool(pending) and (status == "building" or status == "dropped" and not fresh)}


def rows(ideas, asks, lesson_rows):
    """The ideas folded by (ledger, cause) into rows, ranked: the most sources plus tasks with lessons on the cause
    first, then the oldest (filed first, within a ledger by seq). Each idea gets the asks that covered an idea of its
    identity, and covered, whether one covered the idea itself."""
    tasks, known, reach, mine, groups, last = {}, {(i["ledger"], i["seq"]): i for i in ideas}, {}, set(), {}, {}
    for r in causes(lesson_rows).values():
        if r.get("cause") is not None:
            tasks.setdefault(r["cause"], set()).add((r["ledger"], str(r.get("task"))))
    for (ledger, n), a in asks.items():
        for seq in a["covers"] or ():
            if (ledger, seq) in known:
                mine.add((ledger, seq))
                reach.setdefault(identity(known[ledger, seq]), {})[n] = a
    for i in ideas:
        cause = last[identity(i)] = i["cause"] or last.get(identity(i)) or f"#{i['seq']}"
        groups.setdefault((i["ledger"], cause), []).append(
            dict(i, asks=list(reach.get(identity(i), {}).values()), covered=(i["ledger"], i["seq"]) in mine))
    return sorted((row(ledger, cause, group, len(tasks.get(cause, ())), known)
                   for (ledger, cause), group in groups.items()),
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


def evidence(paths):
    return " ".join(shlex.quote(p) for p in paths)


def cover(r):
    """The ideas an ask on row r covers, which its text shows and its key names: every one, else, when their seqs
    overflow the key, the open ones newest first, then the answered ones, as many as fit."""
    # shortcut: a row of more ideas than its ask's key holds (about 20 of 4-digit seqs, 10 under a 64-character ledger
    # name) is asked about those that fit, and the rest wait for a later ask unless the decision's ideas already have
    # their source and evidence; record coverage outside the key if rows grow that big.
    room, picked = KEY_MAX - len(f"{ASK}{tag(r['ledger'])}:") + 1, []
    for i in sorted(r["ideas"], key=lambda i: (i["status"] != "open", -i["seq"])):
        room -= len(str(i["seq"])) + 1
        if room < 0:
            break
        picked.append(i)
    return sorted(picked, key=lambda i: i["seq"])


def ask_text(r, shown, report):
    """The human's ask on row r about the ideas shown, whole for a human reading it later in cos queue: the counts
    first, as cos queue's line shows it, then each idea on a line, their evidence and where the ranking is."""
    again = f" Asked again: {outcome(r)}, then new evidence in {seqs(r['fresh'])}." if r["fresh"] else ""
    paths = list(dict.fromkeys(p for i in shown for p in i["evidence"]))
    return "\n".join([f"Suggestion box, {r['ledger']} ({r['cause']}): build it? {counts(r)}.{again}",
                      *(f"- {idea_line(i)}" for i in shown),
                      *([f"evidence: {evidence(paths)}"] if paths else []), f"Ranked with the rest in {report}"])


def file_ask(r, shown, state, report):
    """File the human's ask on row r in its ledger, keyed by the seqs of the ideas shown, which it covers, so the same
    ideas asked again find it while it is open: (its seq, None), else (None, why)."""
    ok, out, err = effects.run("ledger", "ask", "-", ask_text(r, shown, report), "--to", "human", "--as", "driver",
                               "--json", "--key", f"{ASK}{tag(r['ledger'])}:{'+'.join(str(i['seq']) for i in shown)}",
                               *(a for c, (what, _) in CHOICES.items() for a in ("--option", f"{c}: {what}")),
                               env=dict(os.environ, LEDGER_DIR=os.path.join(state, r["ledger"])))
    try:
        return json.loads(out)["seq"], None
    except (ValueError, KeyError, TypeError):
        return None, (err or out).strip() or "no output"


def settle(r, state):
    """For each of row r's open ideas, tell its source ledger's chief the human's decision, by an inbox item to driver
    keyed idea-outcome:<the row ledger's tag>:<the idea's seq>, which rings no one, then answer the idea with it. An
    idea whose tell or answer fails stays open for a later run, whose tell finds the first while it is open; one from a
    ledger not on this machine is answered untold: (whether every tell and answer was written, what it did, notes)."""
    word, then = SETTLED[r["status"]]
    [ask] = r["asks"]
    said = f"{word} by the human" + (f": {r['reason']}" if r["reason"] else "") + f" (ask #{ask['seq']})"
    label, pending = f"{r['ledger']} {r['cause']}", [i for i in r["ideas"] if i["status"] == "open"]
    done, notes = [], []
    for i in pending:
        name = i["source"].partition("/")[0]
        where = ledger_dir(state, name)
        if where is None:
            notes.append(f"{label}: {i['source']} is in no ledger on this machine, so no one is told about #{i['seq']}")
        else:
            ok, _, err = effects.run("ledger", "ask", "-", f"Suggestion box: your idea #{i['seq']} in {r['ledger']} "
                                     f"({r['cause']}) was {said}. {then.format(ledger=r['ledger'])}", "--to", "driver",
                                     "--as", IDEAS, "--key", f"idea-outcome:{tag(r['ledger'])}:{i['seq']}",
                                     env=dict(os.environ, LEDGER_DIR=where))
            if not ok:
                notes.append(f"{label}: telling {name} about #{i['seq']} failed, so it stays open for the next run: "
                             f"{err.strip()}")
                continue
            done.append(f"told {name} about #{i['seq']}")
        ok, _, err = effects.run("ledger", "answer", str(i["seq"]), said, "--as", IDEAS,
                                 env=dict(os.environ, LEDGER_DIR=os.path.join(state, r["ledger"])))
        if ok:
            i.update(status="answered", answer=said)
            done.append(f"answered #{i['seq']}")
        else:
            notes.append(f"{label}: answering #{i['seq']} failed, so it stays open for the next run: {err.strip()}")
    return all(i["status"] != "open" for i in pending), done, notes


def complete(asks, state, dry):
    """Answer each of the box's asks that the human decided but the ledger left open, as ledger decide would have:
    (what it did, notes)."""
    done, notes = [], []
    for (ledger, n), a in sorted(asks.items()):
        if a["status"] != "open" or a["decision"] is None or a["covers"] is None:
            continue
        reason = str(a["decision"].get("reason") or "")
        said = str(a["decision"].get("verdict")) + (f": {reason}" if reason else "")
        if dry:
            done.append(f"would answer ask #{n} in {ledger} from its decision: {said}")
            continue
        ok, _, err = effects.run("ledger", "answer", str(n), said, "--as", IDEAS,
                                 env=dict(os.environ, LEDGER_DIR=os.path.join(state, ledger)))
        if ok:
            done.append(f"answered ask #{n} in {ledger} from its decision: {said}")
        else:
            notes.append(f"answering ask #{n} in {ledger} from its decision failed: {err.strip()}")
    return done, notes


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
        lines += [f"   - evidence: {evidence(r['evidence'])}"] if r["evidence"] else []
    lines += [] if opened else ["- none"]
    lines += ["", "## Decided", ""]
    for r in ranked:
        if r["status"] not in OPEN:
            lines.append(f"- {r['ledger']} {r['cause']}: {outcome(r)}"
                         + (f"; new evidence since in {seqs(r['fresh'])}" if r["fresh"] else ""))
            lines += [f"   - {idea_line(i)}" for i in r["ideas"]]
    lines += [] if len(opened) < len(ranked) else ["- none"]
    return lines + ["", "## This run", "", *run]


def triage(state, outcomes, report, dry):
    """The suggestion box's run over every ledger under state: (its report's lines, one line for the main report).
    outcomes(kind) reads outcomes.jsonl's rows of a kind; report, where the report goes, which each ask names. A dry
    run files and answers nothing, and reads cos queue only to count its slots."""
    ideas, asks = read(state, outcomes("idea"))
    ranked = rows(ideas, asks, outcomes("lesson"))
    answered, notes = complete(asks, state, dry)
    notes = [r["note"] for r in ranked if r["note"]] + notes
    eligible = [r for r in ranked if r["eligible"]]
    n, why = slots(state) if eligible else (0, "")
    asked, settled, whole = [], [], 0
    # shortcut: the queue is counted once, before the asks, so an ask another writer files meanwhile can take cos queue
    # past COS_QUEUE_MAX, as cos start's read-then-write can; serialize the queue's writers if that ever matters.
    for r in eligible[:n]:
        shown = cover(r)
        seq, failed = (None, None) if dry else file_ask(r, shown, state, report)
        if failed:
            notes.append(f"{r['ledger']} {r['cause']}: the ask failed: {failed}")
        elif dry:
            asked.append(f"would ask: {r['ledger']} {r['cause']}")
        else:
            asked.append(f"asked #{seq}: {r['ledger']} {r['cause']}")
            r.update(status="asked", asks=[{"seq": seq}], reason="")
    for r in (r for r in ranked if r["settle"]):
        if dry:
            settled.append(f"would settle {r['ledger']} {r['cause']}: answer "
                           f"{seqs([i for i in r['ideas'] if i['status'] == 'open'])}")
        else:
            every, did, more = settle(r, state)
            whole += 1 if every else 0
            settled.append(f"{'settled' if every else 'settled in part'} {r['ledger']} {r['cause']}: "
                           f"{', '.join(did) or 'nothing'}")
            notes += more
    notes += [f"ask #{k} in {ledger} is keyed {a['key']}, which names no ideas: ignored"
              for (ledger, k), a in asks.items() if a["status"] == "open" and a["covers"] is None]
    uncaused = sum(1 for r in ranked for i in r["ideas"] if i["status"] == "open" and not i["cause"])
    if uncaused:
        notes.append(f"{many(uncaused, 'open idea')} with no cause yet, each in its own row or its identity's until "
                     "the session names one")
    fewer = why or ("the box is empty" if not ranked
                    else f"{many(len(eligible), 'row')} eligible" if len(eligible) < MAX_ASKS else "")
    run = [f"- {line}" for line in answered + asked + settled]
    run += [f"- {many(len(asked), 'ask')} of at most {MAX_ASKS}: {fewer}"] if fewer else []
    opened = sum(1 for r in ranked if r["status"] in OPEN)
    return render(ranked, run + [f"- note: {note}" for note in notes], dry), \
        f"{many(opened, 'open row')}, {many(len(asked), 'ask')} filed, {many(whole, 'row')} settled: {report}"
