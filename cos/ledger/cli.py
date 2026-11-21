"""ledger: tasks, leads, states, messages, and an inbox, kept per repo for a driver agent and its leads."""
import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from .. import __version__
from . import model
from .store import Store, Corrupt

NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
IN = re.compile(r"^([1-9][0-9]{0,4})([mh])$")
VERDICTS = ("approve", "reject", "note")
ITEM_KINDS = ("prompt", "ask", "alert", "ready", "stalled")
# Set in a lead's, a chief's or an agent's shell: only the human decides (cos/bin/review_queue.py names them too).
AGENT_MARKERS = ("LEDGER_AS", "COS_CHIEF_TOKEN", "CLAUDECODE", "CODEX_THREAD_ID")
KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@#+=-]{0,127}$")


class Refuse(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def need(cond, code, message):
    if not cond:
        raise Refuse(code, message)


def open_store(cwd=None):
    if d := os.environ.get("LEDGER_DIR"):
        need(os.path.isabs(d) and Path(d).parent.is_dir(), "bad_dir",
             f"LEDGER_DIR must be an absolute path whose parent exists: {d}")
        return Store(d)
    r = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                       cwd=cwd, capture_output=True, text=True)
    need(r.returncode == 0, "no_repo", "Not inside a git repository.")
    return Store(Path(r.stdout.strip()) / "ledger")


def load(store):
    try:
        events, torn = store.read()
    except Corrupt as exc:
        raise Refuse("corrupt_log", f"{store.log}: {exc}") from None
    return model.fold(events), events, torn


def write(store, actor, build):
    """Lock, fold, check via build(state) -> event fields, append. build returning None appends nothing."""
    with store.lock():
        s, events, torn = load(store)
        fields = build(s)
        return None if fields is None else store.append(events, torn, {"v": 3, "actor": actor, **fields})


def task_of(s, tid):
    need(tid in s.tasks, "unknown_task", f"Unknown task: {tid}")
    return s.tasks[tid]


def item_of(s, n):
    need(n in s.items, "unknown_item", f"Unknown inbox item: #{n}")
    return s.items[n]


def parse_pairs(pairs):
    """[(key, value)] in order; repeats kept."""
    out = []
    for pair in pairs:
        key, eq, value = pair.partition("=")
        need(eq and NAME.match(key), "bad_field", f"Expected key=value, got: {pair}")
        out.append((key, value))
    return out


def value_of(t, key):
    return t["fields"].get(key) if key not in ("lead", "state", "title") else t[key]


def mark_seen(store, actor, items):
    """Record that actor has read the answers to its own asks among items."""
    ns = [i["n"] for i in items if i["status"] == "answered" and i["from"] == actor and not i["seen"]]
    if ns:
        write(store, actor, lambda s: {"kind": "seen", "items": ns})


# --- commands: each returns (data, text)

def cmd_new(store, a):
    need(NAME.match(a.task), "bad_id", "Task IDs are lowercase letters, digits, - and _.")
    if a.lead:
        need(NAME.match(a.lead), "bad_name", f"Bad lead name: {a.lead}")

    def build(s):
        need(a.task not in s.tasks, "task_exists", f"Task {a.task} exists.")
        return {"kind": "new", "task": a.task, "title": a.title, "lead": a.lead}
    e = write(store, a.actor, build)
    return e, f"new {a.task}: {a.title}" + (f" (lead {a.lead})" if a.lead else "")


def cmd_set(store, a):
    fields, conds = dict(parse_pairs(a.pairs)), parse_pairs(a.cond)
    if fields.get("lead"):
        need(NAME.match(fields["lead"]), "bad_name", f"Bad lead name: {fields['lead']}")

    def build(s):
        t = task_of(s, a.task)
        for k, v in conds:  # empty value: unset
            need((value_of(t, k) or "") == v, "condition_failed",
                 f"{a.task}: {k} is {value_of(t, k) or ''!r}, not {v!r}; nothing set.")
        if "state" in fields:
            new, old = fields["state"], t["state"]
            need(new in model.STATES, "bad_state", f"States: {', '.join(model.STATES)}.")
            need(new == old or new in model.FLOW[old], "bad_transition",
                 f"{a.task} is {old}; it can move to: {', '.join(sorted(model.FLOW[old]))}.")
        dep = fields.get("wait_for")
        if dep:
            need(dep != a.task, "bad_wait_for", f"{a.task} cannot wait for itself.")
            need(dep in s.tasks, "bad_wait_for", f"Unknown task: {dep}. wait_for names an existing task.")
            need(s.tasks[dep]["state"] != "dropped", "bad_wait_for", f"{dep} is dropped; it will never finish.")
        return {"kind": "set", "task": a.task, "fields": fields}
    e = write(store, a.actor, build)
    return e, f"{a.task}: " + " ".join(f"{k}={v}" for k, v in fields.items())


def cmd_say(store, a):
    e = write(store, a.actor, lambda s: task_of(s, a.task) and {"kind": "say", "task": a.task, "text": a.text})
    return e, f"#{e['seq']} on {a.task}"


def cmd_remind(store, a):
    m = IN.match(a.delay)
    need(m, "bad_in", f"Bad --in: {a.delay!r}. Use <N>m or <N>h, N from 1 to 99999.")
    secs = int(m[1]) * (60 if m[2] == "m" else 3600)
    need(secs <= 366 * 86400, "bad_in", f"Bad --in: {a.delay!r}. A reminder is due within a year.")
    need(a.text.strip(), "empty_text", "Reminder text is empty.")
    due = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + secs))

    def build(s):
        t = task_of(s, a.task)
        need(t["state"] not in model.ENDED, "task_ended", f"Task {a.task} is {t['state']}.")
        return {"kind": "remind", "task": a.task, "due": due, "text": a.text}
    e = write(store, a.actor, build)
    return e, f"#{e['seq']} remind {a.task} at {due}"


def cmd_ask(store, a):
    need(NAME.match(a.to), "bad_name", f"Bad recipient: {a.to}")
    need(a.key is None or KEY.fullmatch(a.key), "bad_key",
         f"Bad key: {a.key!r}. Keys are 1-128 of A-Z a-z 0-9 . _ : / @ # + = -, starting with a letter or digit.")
    task, found = None if a.task == "-" else a.task, []

    def build(s):
        if task:
            t = task_of(s, task)
            need(t["state"] not in model.ENDED, "task_ended", f"Task {task} is {t['state']}.")
        if open_ := [i for i in s.items.values() if a.key and i["key"] == a.key and i["status"] == "open"]:
            i = open_[0]
            need((i["task"], i["to"]) == (task, a.to), "key_conflict",
                 f"Key {a.key} is on open item #{i['n']} for task {i['task'] or '-'} to {i['to']}.")
            found.append(i["n"])
            return None  # already open: append nothing
        return {"kind": "ask", "task": task, "to": a.to, "text": a.text, "options": a.option,
                **({"key": a.key} if a.key else {})}
    e = write(store, a.actor, build)
    if found:  # the open item's ask event; Store.read guarantees events[seq - 1] has that seq
        e = {**load(store)[1][found[0] - 1], "existing": True}
    elif a.key:
        e = {**e, "existing": False}
    return e, f"#{e['seq']} asked {e['to']}" + (f" (already open, key {a.key})" if found else "")


def cmd_answer(store, a):
    def build(s):
        item = item_of(s, a.item)
        need(item["status"] == "open", "item_closed", f"#{a.item} is {item['status']}: {item['answer']}")
        return {"kind": "answer", "item": a.item, "task": item["task"], "text": a.text}
    write(store, a.actor, build)
    return {"item": a.item}, f"#{a.item} answered"


def cmd_decide(store, a):
    """One decision of the human's on a queue item (cos decide); --answer also answers its inbox item,
    under the same lock, so a stale item records nothing."""
    agent = next((k for k in AGENT_MARKERS if os.environ.get(k)), None)
    need(not agent, "not_human", f"Only the human decides, and {agent} is set: an agent runs this; nothing recorded.")
    need(a.reason or a.verdict == "approve", "no_reason", f"A {a.verdict} needs --reason.")
    task = None if a.task == "-" else a.task
    with store.lock():
        s, events, torn = load(store)
        if task:
            task_of(s, task)
        if a.answer is not None:
            item = item_of(s, a.answer)
            need(item["status"] == "open", "item_closed", f"#{a.answer} is {item['status']}: {item['answer']}")
        # One approve or reject per item and PR head: a second writer (the page and the CLI) is refused
        # here. An item with no head (a prompt; an ask, which --answer guards) may be decided again.
        if a.verdict != "note" and a.sha:
            need(not any(e.get("kind") == "decision" and e.get("v") == 3 and e.get("item") == a.id
                         and e.get("sha") == a.sha and e.get("verdict") != "note" for e in events),
                 "decided", f"{a.id} was decided at this head already; nothing recorded.")
        e = store.append(events, torn, {"v": 3, "actor": a.actor, "kind": "decision", "by": "human", "task": task, "item": a.id,
                                        "item_kind": a.kind, "verdict": a.verdict, "reason": a.reason or "",
                                        "sha": a.sha or "", **({"n": a.answer} if a.answer is not None else {})})
        if a.answer is not None:
            store.append(events + [e], 0, {"v": 3, "actor": a.actor, "kind": "answer", "item": a.answer,
                                           "task": item["task"], "text": a.verdict + (f": {a.reason}" if a.reason else "")})
    return e, f"#{e['seq']} {a.verdict} {a.id}" + (f", #{a.answer} answered" if a.answer is not None else "")


def cmd_inbox(store, a):
    name = None if a.all else (a.name or a.actor)
    s = load(store)[0]
    items = s.inbox(name)
    if name == a.actor:
        mark_seen(store, a.actor, items)
    text = "\n".join(render_item(i) for i in items) or f"inbox empty{'' if name is None else ' for ' + name}"
    return items, f"{text}\nhead: {s.head}"


def cmd_board(store, a):
    s = load(store)[0]
    tasks = [t for t in s.tasks.values() if a.all or t["state"] not in model.ENDED]
    rows = [{**t, "asks": sum(1 for i in s.inbox() if i["task"] == t["id"])} for t in tasks]
    counts = {}
    for i in s.inbox():
        counts[i["to"]] = counts.get(i["to"], 0) + 1
    lines = [f"{'TASK':<24} {'STATE':<8} {'LEAD':<16} {'ASKS':<4} {'UPDATED':<20} TITLE"]
    lines += [f"{r['id']:<24} {r['state']:<8} {r['lead'] or '-':<16} {r['asks']:<4} {r['updated']:<20} {r['title']}"
              for r in rows]
    lines.append("inbox: " + (", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "empty"))
    return {"tasks": rows, "inbox": counts, "head": s.head}, "\n".join(lines)


def cmd_show(store, a):
    s = load(store)[0]
    if a.ref.lstrip("#").isdigit():
        item = item_of(s, int(a.ref.lstrip("#")))
        return item, render_item(item)
    t = task_of(s, a.ref)
    history = s.history.get(t["id"], [])
    head = [f"{t['id']}: {t['title']}", f"state {t['state']} · lead {t['lead'] or '-'} · created {t['created']}"]
    head += [f"{k}: {v}" for k, v in t["fields"].items()]
    return {**t, "history": history}, "\n".join(head + [""] + [render_event(e) for e in history])


def cmd_stats(store, a):
    s, now = load(store)[0], time.time()
    where = parse_pairs(a.where)

    def secs(at):
        return datetime.fromisoformat(at).timestamp()

    def value(t, key):
        return t[key] if key in ("lead", "state") else t["fields"].get(key)

    tasks = []
    for t in s.tasks.values():
        if any(value(t, k) != v for k, v in where):
            continue
        moves = s.moves[t["id"]]  # starts with the task's creation
        ended = moves[-1][0] if t["state"] in model.ENDED else None
        end = secs(ended) if ended else now
        in_state = dict.fromkeys(model.STATES, 0)
        for (at, state), (nxt, _) in zip(moves, moves[1:] + [(None, None)]):
            if nxt or not ended:
                in_state[state] += round((secs(nxt) if nxt else end) - secs(at))
        pairs = list(zip(moves, moves[1:]))
        tasks.append({"id": t["id"], "lead": t["lead"], "state": t["state"], "created": t["created"],
                      "ended": ended, "cycle_s": round(end - secs(t["created"])), "in_state": in_state,
                      "reworks": sum(1 for (_, x), (_, y) in pairs if (x, y) == ("review", "active")),
                      "blocks": sum(1 for _, y in moves if y == "blocked")})
    ids = {t["id"] for t in tasks}
    waits = {}
    for i in s.items.values():
        if i["status"] == "answered" and (not where or i["task"] in ids):
            waits.setdefault(i["to"], []).append({"n": i["n"], "task": i["task"], "from": i["from"],
                                                  "wait_s": round(secs(i["answered"]) - secs(i["at"]))})
    cycles = [t["cycle_s"] for t in tasks if t["ended"]]
    summary = {"count": len(tasks), "ended": len(cycles),
               "cycle_median_s": statistics.median(cycles) if cycles else None,
               "cycle_max_s": max(cycles, default=None), "reworks": sum(t["reworks"] for t in tasks),
               "wait_median_s": {to: statistics.median(w["wait_s"] for w in ws) for to, ws in waits.items()}}

    lines = [f"{'TASK':<24} {'STATE':<8} {'LEAD':<16} {'CYCLE':>7} {'TODO':>7} {'ACTIVE':>7} {'BLOCKED':>7} "
             f"{'REVIEW':>7} {'REWORKS':>7} {'BLOCKS':>6}"]
    lines += [f"{t['id']:<24} {t['state']:<8} {t['lead'] or '-':<16} {duration(t['cycle_s']):>7} "
              + " ".join(f"{duration(t['in_state'][k]):>7}" for k in ("todo", "active", "blocked", "review"))
              + f" {t['reworks']:>7} {t['blocks']:>6}" for t in tasks]
    lines.append(f"tasks {summary['count']}, ended {summary['ended']}, cycle median "
                 f"{duration(summary['cycle_median_s'])} max {duration(summary['cycle_max_s'])}, "
                 f"reworks {summary['reworks']}")
    lines.append("wait median: " + (", ".join(f"{to or '-'} {duration(m)} ({len(waits[to])})"
                                             for to, m in summary["wait_median_s"].items()) or "no answers"))
    return {"tasks": tasks, "waits": waits, "summary": summary, "head": s.head}, "\n".join(lines)


def cmd_recall(store, a):
    """Tagged notes (decisions, lessons, assumptions by default), grouped by task; untagged narration is left out."""
    s, events, _ = load(store)
    tags, words = set(a.tag or model.RECALL_TAGS), (a.text or "").lower()
    notes = []
    for e in events:
        if e.get("kind") != "say" or e.get("task") not in s.tasks:
            continue
        tag, text = model.tag_of(e.get("text"))
        t = s.tasks[e["task"]]
        if tag in tags and words in f"{e['task']} {t['title']} {text}".lower():
            notes.append({"seq": e["seq"], "at": e["at"], "actor": e.get("actor"), "task": e["task"], "tag": tag,
                          "text": text})
    tasks = {n["task"]: {"title": s.tasks[n["task"]]["title"], "state": s.tasks[n["task"]]["state"],
                         "pr": s.tasks[n["task"]]["fields"].get("pr")} for n in notes}
    lines = []
    for tid, t in tasks.items():
        lines.append(f"{tid} ({t['state']}) {t['title']}" + (f" {t['pr']}" if t["pr"] else ""))
        lines += [f"  #{n['seq']} {n['at'][:10]} {n['actor'] or '-'} {n['tag']}: {n['text']}" for n in notes
                  if n["task"] == tid]
    return {"notes": notes, "tasks": tasks, "head": s.head}, "\n".join(lines) or "nothing recalled"


def cmd_version(store, a):
    return {"version": __version__}, __version__


# --- rendering

def render_item(i):
    task = f" [{i['task']}]" if i["task"] else ""
    lines = [f"#{i['n']}{task} {i['from']} → {i['to']} ({i['at']}): {i['text']}"]
    lines += [f"    option {o}" for o in i["options"]]
    if i["key"]:
        lines.append(f"    key {i['key']}")
    if i["status"] != "open":
        lines.append(f"    {i['status']} by {i['by']}: {i['answer']}")
    return "\n".join(lines)


def duration(seconds):
    if seconds is None:
        return "-"
    seconds = round(seconds)
    for unit, size, sub, subsize in (("d", 86400, "h", 3600), ("h", 3600, "m", 60), ("m", 60, "s", 1)):
        if seconds >= size:
            return f"{seconds // size}{unit}" + (f"{seconds % size // subsize}{sub}" if seconds % size >= subsize else "")
    return f"{seconds}s"


def render_event(e):
    k = e["kind"]
    body = {"new": lambda: f"created: {e.get('title')}",
            "set": lambda: "set " + " ".join(f"{k2}={v}" for k2, v in e.get("fields", {}).items()),
            "say": lambda: e.get("text"),
            "ask": lambda: f"ask #{e['seq']} → {e.get('to')}: {e.get('text')}"
                           + (f" (key {e['key']})" if e.get("key") else ""),
            "answer": lambda: f"answer #{e.get('item')}: {e.get('text')}",
            "remind": lambda: f"remind {e.get('due')}: {e.get('text')}",
            "decision": lambda: f"decision {e.get('verdict')} {e.get('item')}" + (f" @ {e['sha'][:7]}" if e.get("sha") else "")
                                + (f": {e['reason']}" if e.get("reason") else "")}.get(k)
    text = body() if body and e.get("v") == 3 else f"{k} " + (e.get("text") or e.get("question") or e.get("why") or e.get("name") or "")
    return f"#{e['seq']} {e['at']} {e.get('actor') or '-'}: {text}".rstrip()


# --- hook

def hook_session_start():
    """SessionStart hook: remind an agent named by LEDGER_AS of its tasks and inbox. Never fails."""
    try:
        name = os.environ.get("LEDGER_AS")
        if not name:
            return 0
        payload = json.loads(sys.stdin.read() or "{}")
        store = open_store(payload.get("cwd"))
        if not store.log.exists():
            return 0
        s = load(store)[0]
        mine = [f"{t['id']} ({t['state']})" for t in s.tasks.values()
                if t["lead"] == name and t["state"] not in model.ENDED]
        text = (f"Ledger: you are {name}. Your tasks: {', '.join(mine) or 'none'}. "
                f"Open inbox items for you: {len(s.inbox(name))} (`ledger inbox`).")
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}))
    except Exception:  # a hook must never break a session
        pass
    return 0


# --- argv

def parser():
    p = argparse.ArgumentParser(prog="ledger", description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--as", dest="actor", help="your name (default: $LEDGER_AS, else driver)")
    common.add_argument("--json", action="store_true", help="print JSON")

    def add(name, fn, help, *args):
        sp = sub.add_parser(name, parents=[common], help=help)
        sp.set_defaults(fn=fn)
        for names, kw in args:
            sp.add_argument(*names, **kw)

    def A(*names, **kw):
        return names, kw
    add("new", cmd_new, "add a task", A("task"), A("title"), A("--lead"))
    add("set", cmd_set, "set state, lead, title, or any field (key= clears)", A("task"), A("pairs", nargs="+"),
        A("--if", dest="cond", action="append", default=[], metavar="KEY=VALUE",
          help="refuse with condition_failed unless it holds now (repeat to AND; empty value: unset); "
               "put it before the pairs"))
    add("say", cmd_say, "post a message on a task", A("task"), A("text"))
    add("ask", cmd_ask, "open an inbox item on a task (or - for none)", A("task"), A("text"),
        A("--to", default="driver"), A("--option", action="append", default=[], help='"id: description"'),
        A("--key", help="idempotency key: if an open item has it, return that item instead of a new one"))
    add("remind", cmd_remind, "tell the task's lead something later: the heartbeat sends it once it is due",
        A("task"), A("--in", dest="delay", required=True, metavar="<N>m|<N>h"), A("text"))
    add("answer", cmd_answer, "answer and close an inbox item", A("item", type=lambda v: int(v.lstrip("#"))), A("text"))
    add("decide", cmd_decide, "record the human's decision on a queue item (cos decide writes it)",
        A("task", help="the item's task, or - for none"), A("verdict", choices=VERDICTS),
        A("--id", required=True, help="the queue item's id, <ledger>:<kind>:<task or #n>"),
        A("--kind", required=True, choices=ITEM_KINDS), A("--reason"), A("--sha", help="the PR head it was made on"),
        A("--answer", type=lambda v: int(v.lstrip("#")), metavar="N", help="also answer inbox item N with it"))
    add("inbox", cmd_inbox, "open items for you, and new answers to your asks", A("--for", dest="name"),
        A("--all", action="store_true"))
    add("board", cmd_board, "tasks and inbox counts", A("--all", action="store_true", help="include done and dropped"))
    add("show", cmd_show, "a task's history, or one item (#n)", A("ref"))
    add("stats", cmd_stats, "cycle time, time in state, reworks, blocks, and answer waits from the log",
        A("--where", action="append", default=[], metavar="KEY=VALUE",
          help="only tasks whose field, lead, or state matches (repeat to AND)"))
    add("recall", cmd_recall, "decisions, lessons and assumptions from tagged notes, grouped by task",
        A("text", nargs="?", help="only notes whose text, task id or title contains this"),
        A("--tag", action="append", help=f"note tag to read, repeatable (default: {', '.join(model.RECALL_TAGS)})"))
    add("version", cmd_version, "print the version")
    sub.add_parser("update", help="retired: ledger ships with cos; reinstall cos").add_argument("version", nargs="?")
    return p


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:2] == ["_hook", "session-start"]:
        return hook_session_start()
    args = parser().parse_args(argv)
    if args.command == "update":
        print("ledger update: ledger ships with cos; reinstall cos", file=sys.stderr)
        return 2
    args.actor = args.actor or os.environ.get("LEDGER_AS") or "driver"
    try:
        need(NAME.match(args.actor), "bad_name", f"Bad name: {args.actor}")
        data, text = args.fn(None if args.command == "version" else open_store(), args)
    except Refuse as exc:
        print(json.dumps({"error": exc.code, "message": str(exc)}) if args.json else f"ledger: {exc}",
              file=sys.stderr)
        return 1
    print(json.dumps(data, indent=2) if args.json else text)
    return 0
