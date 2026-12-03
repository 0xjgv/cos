#!/usr/bin/env python3
"""The suggestion box's weekly triage, which cos distill runs: the improvement ideas agents file with `cos flag --idea`
(open inbox items to `ideas`, which ring no one), folded by ledger and cause, ranked, and the top ones put to the human
in cos queue.

An idea's cause is the slug distill's session gave it (an `idea` row in outcomes.jsonl); one with none is a row of its
own, idea-<seq>. A row ranks by its distinct sources (the <ledger>/<task> that filed each idea) plus the distinct tasks
whose lessons carry its cause, then oldest first. Its status is never stored: it comes from the human's latest ask on
the row, keyed idea-ask:<ledger>:<cause> in the row's ledger, or keyed for a row one of its ideas was in before its
cause changed (idea-<seq>, or a cause it was given earlier). proposed: no ask; asked: the ask is open; building, later
or dropped: the human answered it build, later or drop with cos decide (a reject drops it); closed: no ask, and every
idea answered without one.

A run asks about at most 3 rows, the highest ranked first: proposed ones, and later or dropped ones with new evidence
(an idea filed after the answer from a new source or with a new evidence path); fewer as cos queue nears COS_QUEUE_MAX
items (5), and none when it cannot be read. A row answered build or drop is settled: each open idea answered, and each
source ledger's chief told by an inbox item that rings no one. A dropped idea filed again folds into its dropped row
and is settled there, unless it brings new evidence.

Runs under the system python3 (3.9); stdlib only."""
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
# The human's options on a row's ask, by id: what each says, and the row's status once picked.
CHOICES = {"build": ("start a lead for it", "building"), "later": ("keep it in the box", "later"),
           "drop": ("close it; to record why, reject with your reason instead", "dropped")}
# A settled row: what its ideas' answers say, and what that means for the agent that filed one.
SETTLED = {"building": ("approved to build", "{ledger}'s chief starts a lead for it."),
           "dropped": ("dropped", "Filed again, it folds into the dropped row and asks no one unless it brings a new "
                                  "source or evidence path.")}
SESSION_FIELDS = ("ledger", "seq", "at", "source", "text", "evidence", "status", "answer", "cause")
OPEN = ("proposed", "asked")  # a row's statuses that wait on the human; the rest are decided


def ask_key(ledger, cause):
    # The ledger takes keys of up to 128 characters; every reader cuts the key the same way, so a cut one still matches.
    return f"idea-ask:{ledger}:{cause}"[:128]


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


def read(state, idea_rows):
    """(every idea item on the machine with the cause idea_rows give it last and every one they gave it (given), each
    ledger's latest ask on a row by (ledger, key)), read straight from each ledger's events.jsonl, as
    distill.closed_tasks does; a line that is no JSON object is skipped."""
    given, ideas, asks = {}, [], {}
    for r in idea_rows:
        if isinstance(r.get("ledger"), str) and isinstance(r.get("seq"), int) and isinstance(r.get("cause"), str):
            given.setdefault((r["ledger"], r["seq"]), []).append(r["cause"])
    for name in sorted(os.listdir(state)):
        if not ledger_dir(state, name):
            continue
        items = {}
        with open(os.path.join(state, name, "events.jsonl"), encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(e, dict) or not isinstance(e.get("seq"), int):
                    continue
                if e.get("kind") == "ask":
                    items[e["seq"]] = {"ledger": name, "seq": e["seq"], "at": str(e.get("at") or ""),
                                       "to": e.get("to"), "key": str(e.get("key") or ""),
                                       "text": str(e.get("text") or ""), "status": "open", "answer": None,
                                       "by": None, "answered": None}
                elif e.get("kind") == "answer" and isinstance(e.get("item"), int) \
                        and items.get(e["item"], {}).get("status") == "open":
                    items[e["item"]].update(status="answered", answer=str(e.get("text") or ""), by=e.get("actor"),
                                            answered=e["seq"])
        for i in items.values():
            if i["to"] == IDEAS:
                said, was = flag.parse(i["text"]) or {}, given.get((name, i["seq"]), [])
                ideas.append(dict(i, source=said.get("who", "-"), idea=said.get("issue", i["text"]),
                                  problem=said.get("problem", ""), evidence=said.get("evidence", []),
                                  cause=was[-1] if was else None, given=was))
            elif i["to"] == "human" and i["key"].startswith("idea-ask:"):
                asks[(name, i["key"])] = i
    return ideas, asks


def items(state, idea_rows):
    """Every idea item on the machine, open or answered, as the session's ideas file holds it (SESSION_FIELDS; cause
    None for none)."""
    return [{k: i[k] for k in SESSION_FIELDS} for i in read(state, idea_rows)[0]]


def decided(ask, waiting):
    """(a row's status, the human's reason, a note for the report) from its latest ask; waiting, whether an idea of the
    row is open."""
    if ask is None:
        return ("proposed" if waiting else "closed"), "", ""
    if ask["status"] == "open":
        return "asked", "", ""
    # cos decide answers an ask "<verdict>: <reason>", and an approve's reason is "<option id>[: <the human's words>]".
    verdict, _, reason = ask["answer"].partition(": ")
    choice, _, words = reason.partition(":")
    if ask["by"] == "human" and verdict == "approve" and choice.strip() in CHOICES:
        return CHOICES[choice.strip()][1], words.strip(), ""
    if ask["by"] == "human" and verdict == "reject":
        return "dropped", reason, ""
    return "later", "", (f"ask #{ask['seq']} in {ask['ledger']} was answered {ask['answer']!r} by {ask['by'] or '-'}, "
                         "not build, later or drop by the human: read as later")


def row(ledger, cause, ideas, ask, tasks):
    """The row of ideas sharing ledger and cause: ask, the human's latest on it or None; tasks, how many distinct tasks
    have lessons with the cause."""
    waiting = [i for i in ideas if i["status"] == "open"]
    status, reason, note = decided(ask, bool(waiting))
    fresh = []
    if status in ("later", "dropped"):
        before = [i for i in ideas if i["seq"] < ask["answered"]]
        seen, paths = {i["source"] for i in before}, {p for i in before for p in i["evidence"]}
        fresh = [i for i in waiting if i["seq"] > ask["answered"]
                 and (i["source"] not in seen or set(i["evidence"]) - paths)]
    sources = list(dict.fromkeys(i["source"] for i in ideas))
    return {"ledger": ledger, "cause": cause, "ideas": ideas, "ask": ask, "sources": sources, "tasks": tasks,
            "evidence": list(dict.fromkeys(p for i in ideas for p in i["evidence"])),
            "first": min(i["at"] for i in ideas), "last": max(i["at"] for i in ideas), "status": status,
            "reason": reason, "note": note, "fresh": fresh, "score": len(sources) + tasks,
            "eligible": status == "proposed" or bool(fresh),
            "settle": bool(waiting) and (status == "building" or status == "dropped" and not fresh)}


def rows(ideas, asks, lesson_rows):
    """The ideas folded by (ledger, cause) into rows, ranked: the most sources plus tasks with lessons on the cause
    first, then the oldest (filed first, within a ledger by seq)."""
    tasks, groups = {}, {}
    for r in causes(lesson_rows).values():
        if r.get("cause") is not None:
            tasks.setdefault(r["cause"], set()).add((r["ledger"], str(r.get("task"))))
    for i in ideas:
        groups.setdefault((i["ledger"], i["cause"] or f"idea-{i['seq']}"), []).append(i)
    return sorted((row(ledger, cause, mine, latest_ask(ledger, cause, mine, asks), len(tasks.get(cause, ())))
                   for (ledger, cause), mine in groups.items()),
                  key=lambda r: (-r["score"], r["first"], r["ledger"], r["ideas"][0]["seq"]))


def latest_ask(ledger, cause, ideas, asks):
    """The human's latest ask on the row, so that one survives a cause change: the latest keyed for its cause, for
    idea-<seq> of one of its ideas (its row before it had a cause), or for any cause it was given before."""
    named = (cause, *(f"idea-{i['seq']}" for i in ideas), *(c for i in ideas for c in i["given"]))
    keys = {ask_key(ledger, c) for c in named}
    return max((asks[ledger, k] for k in keys if (ledger, k) in asks), key=lambda a: a["seq"], default=None)


def slots():
    """(how many asks this run may file, why that is fewer than MAX_ASKS or ""): COS_QUEUE_MAX, read as cos start reads
    it, less every item in cos queue now, whose output counts whenever it is a JSON list, whatever its exit code, as cos
    start reads it; none when it is not."""
    cap = os.environ.get("COS_QUEUE_MAX") or "5"
    if not re.fullmatch(r"[1-9][0-9]*", cap):
        return 0, f"COS_QUEUE_MAX must be a whole number from 1, not {cap!r}"
    _, out, err = effects.run(sys.executable, os.path.join(HERE, "review_queue.py"), "queue", "--json", timeout=120)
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
    """A row's status as the report and its ask show it: the status, its ask and the human's reason."""
    return r["status"] + (f" (ask #{r['ask']['seq']})" if r["ask"] else "") + (f": {r['reason']}" if r["reason"] else "")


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


def file_ask(r, state, report):
    """File the human's ask on row r in its ledger: (its seq, None), else (None, why)."""
    ok, out, err = effects.run("ledger", "ask", "-", ask_text(r, report), "--to", "human", "--as", "driver", "--json",
                               "--key", ask_key(r["ledger"], r["cause"]),
                               *(a for c, (what, _) in CHOICES.items() for a in ("--option", f"{c}: {what}")),
                               env=dict(os.environ, LEDGER_DIR=os.path.join(state, r["ledger"])))
    try:
        return json.loads(out)["seq"], None
    except (ValueError, KeyError, TypeError):
        return None, (err or out).strip() or "no output"


def settle(r, state):
    """Answer row r's open ideas with the human's decision, once each source ledger's chief is told (an inbox item to
    driver keyed idea-outcome:<ledger>:<ask>:<the idea seqs it tells about, joined by +>, which rings no one, so a later
    settle on the ask tells its new ideas; an idea from a ledger not on this machine is answered untold): (what it did,
    notes)."""
    word, then = SETTLED[r["status"]]
    said = f"{word} by the human" + (f": {r['reason']}" if r["reason"] else "") + f" (ask #{r['ask']['seq']})"
    by_ledger, done, notes = {}, [], []
    for i in r["ideas"]:
        if i["status"] == "open":
            by_ledger.setdefault(i["source"].partition("/")[0], []).append(i)
    for name, mine in by_ledger.items():
        where = ledger_dir(state, name)
        if where is None:
            notes.append(f"{r['ledger']} {r['cause']}: {mine[0]['source']} is in no ledger on this machine, so no one "
                         f"is told about {seqs(mine)}")
        else:
            ok, _, err = effects.run("ledger", "ask", "-", f"Suggestion box: your idea {seqs(mine)} in {r['ledger']} "
                                     f"({r['cause']}) was {said}. {then.format(ledger=r['ledger'])}", "--to", "driver",
                                     "--as", IDEAS, "--key", f"idea-outcome:{r['ledger']}:{r['ask']['seq']}:"
                                     f"{'+'.join(str(i['seq']) for i in mine)}"[:128],
                                     env=dict(os.environ, LEDGER_DIR=where))
            if not ok:
                notes.append(f"{r['ledger']} {r['cause']}: telling {name} failed, so {seqs(mine)} stay open: "
                             f"{err.strip()}")
                continue
            done.append(f"told {name}")
        for i in mine:
            ok, _, err = effects.run("ledger", "answer", str(i["seq"]), said, "--as", IDEAS,
                                     env=dict(os.environ, LEDGER_DIR=os.path.join(state, r["ledger"])))
            done.append(f"answered #{i['seq']}" if ok else f"answering #{i['seq']} failed: {err.strip()}")
            if ok:
                i.update(status="answered", answer=said)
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


def triage(state, idea_rows, lesson_rows, report, dry):
    """The suggestion box's run over every ledger under state: (its report's lines, one line for the main report), or
    ([], "") for an empty box. idea_rows and lesson_rows are outcomes.jsonl's idea and lesson rows; report, where the
    report goes, which each ask names. A dry run files nothing and reads cos queue only to count its slots."""
    ideas, asks = read(state, idea_rows)
    ranked = rows(ideas, asks, lesson_rows)
    if not ranked:
        return [], ""
    eligible = [r for r in ranked if r["eligible"]]
    n, why = slots() if eligible else (0, "")
    asked, settled, notes = [], [], [r["note"] for r in ranked if r["note"]]
    for r in eligible[:n]:
        seq, failed = (None, None) if dry else file_ask(r, state, report)
        if failed:
            notes.append(f"{r['ledger']} {r['cause']}: the ask failed: {failed}")
        elif dry:
            asked.append(f"would ask: {r['ledger']} {r['cause']}")
        else:
            asked.append(f"asked #{seq}: {r['ledger']} {r['cause']}")
            r.update(status="asked", ask={"seq": seq}, reason="")
    for r in (r for r in ranked if r["settle"]):
        if dry:
            settled.append(f"would settle {r['ledger']} {r['cause']}: answer "
                           f"{seqs([i for i in r['ideas'] if i['status'] == 'open'])}")
        else:
            done, more = settle(r, state)
            settled.append(f"settled {r['ledger']} {r['cause']}: {', '.join(done) or 'nothing'}")
            notes += more
    uncaused = sum(1 for i in ideas if i["status"] == "open" and not i["cause"])
    if uncaused:
        notes.append(f"{many(uncaused, 'open idea')} with no cause yet, each a row of its own until the session names one")
    fewer = why or (f"{many(len(eligible), 'row')} eligible" if len(eligible) < MAX_ASKS else "")
    run = [f"- {line}" for line in asked + settled]
    run += [f"- {many(len(asked), 'ask')} of at most {MAX_ASKS}: {fewer}"] if fewer else []
    opened = sum(1 for r in ranked if r["status"] in OPEN)
    return render(ranked, run + [f"- note: {note}" for note in notes], dry), \
        f"{many(opened, 'open row')}, {many(len(asked), 'ask')} filed, {many(len(settled), 'row')} settled: {report}"
