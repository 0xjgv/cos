"""ledger: tasks, leads, states, messages, and an inbox, kept per repo for a driver agent and its leads."""
import argparse
import importlib.util
import json
import os
import re
import statistics
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from .. import __version__
from . import model
from .store import Store, Corrupt


def _sibling(name):
    """cos/bin/<name>.py by its path: one earlier on sys.path (PYTHONPATH) must not stand in for it."""
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parents[1] / "bin" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


human, when = _sibling("human"), _sibling("when")

NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
VERDICTS = ("approve", "reject", "note")
ITEM_KINDS = ("prompt", "ask", "alert", "ready", "stalled")
KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@#+=-]{0,127}$")
REQUEST_ID = re.compile(r"^req-[0-9]+$")
# cos merge-verified's note that ends a standing approval (standing-lapsed:<seq>: why): a PR decided before it is the
# human's to decide again.
LAPSED = "standing-lapsed:"
BAD_PR = "is not a PR URL as GitHub writes one, https://github.com/<owner>/<repo>/pull/<n> and no more"
# A pasted log can be a request's text: its FIRED item carries this much of it, then points at `ledger show`.
TEXT_MAX = 2000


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
    out = []
    for pair in pairs:
        key, eq, value = pair.partition("=")
        need(eq and NAME.match(key), "bad_field", f"Expected key=value, got: {pair}")
        out.append((key, value))
    return out


def value_of(t, key):
    return t["fields"].get(key) if key not in ("lead", "state", "title") else t[key]


def checked_when(store, s, text):
    """text's terms written as the ledger keeps them, once each parses, each local task term (one naming store's own
    directory too) names a task here and each <ledger>/<task> term a task in a ledger beside store's (a sibling
    directory holding events.jsonl, as cos promises reads it)."""
    try:
        terms = when.parse(text)
    except ValueError as exc:
        raise Refuse("bad_when", str(exc)) from None
    for t in terms:
        ledger, tid = t.value if t.kind == "task" else (None, None)
        if ledger and not when.own(store.root, ledger):
            other = Path(when.beside(store.root, ledger))
            need((other / "events.jsonl").is_file(), "bad_when",
                 f"Unknown ledger: {ledger}. A <ledger>/<task> term names a ledger beside this one.")
            need(tid in load(Store(other))[0].tasks, "bad_when", f"Unknown task: {tid} in {ledger}.")
        elif tid:
            need(tid in s.tasks and not model.is_request(s.tasks[tid]), "bad_when",
                 f"Unknown task: {tid}. A term names a task here, or <ledger>/<task> for another ledger's.")
    return " ".join(t.text for t in terms)


def mark_seen(store, actor, items):
    ns = [i["n"] for i in items if i["status"] == "answered" and i["from"] == actor and not i["seen"]]
    if ns:
        write(store, actor, lambda s: {"kind": "seen", "items": ns})


def cmd_new(store, a):
    need(NAME.match(a.task), "bad_id", "Task IDs are lowercase letters, digits, - and _.")
    need(not REQUEST_ID.match(a.task), "bad_id", "req-<n> IDs are ledger request's.")
    if a.lead:
        need(NAME.match(a.lead), "bad_name", f"Bad lead name: {a.lead}")

    def build(s):
        need(a.task not in s.tasks, "task_exists", f"Task {a.task} exists.")
        return {"kind": "new", "task": a.task, "title": a.title, "lead": a.lead}
    e = write(store, a.actor, build)
    return e, f"new {a.task}: {a.title}" + (f" (lead {a.lead})" if a.lead else "")


def cmd_request(store, a):
    if a.text == "-":
        a.text = sys.stdin.read()
    need(a.text.strip(), "empty_text", "Request text is empty.")
    need(a.key is None or KEY.fullmatch(a.key), "bad_key",
         f"Bad key: {a.key!r}. Keys are 1-128 of A-Z a-z 0-9 . _ : / @ # + = -, starting with a letter or digit.")
    title, found = a.text.strip().splitlines()[0].strip()[:80], []

    def build(s):
        if had := [t for t in s.tasks.values() if a.key and model.is_request(t) and t["fields"].get("key") == a.key]:
            found.append(s.history[had[0]["id"]][0])
            return None
        tid = f"req-{s.head + 1}"
        need(tid not in s.tasks, "task_exists", f"Task {tid} exists.")
        return {"kind": "new", "task": tid, "title": title, "lead": None,
                "fields": {"kind": "request", "from": "chief" if a.promise else "human", "text": a.text,
                           **({"key": a.key} if a.key else {}),
                           **({"when": checked_when(store, s, a.when)} if a.when is not None else {})}}
    e = write(store, a.actor, build)
    if found:
        e = {**found[0], "existing": True}
        return e, f"{e['task']} exists (key {a.key}): {e['title']}"
    return ({**e, "existing": False} if a.key else e), f"{e['task']} filed: {e['title']}"


def cmd_set(store, a):
    fields, conds = dict(parse_pairs(a.pairs)), parse_pairs(a.cond)
    if fields.get("lead"):
        need(NAME.match(fields["lead"]), "bad_name", f"Bad lead name: {fields['lead']}")

    def build(s):
        t = task_of(s, a.task)
        for k, v in conds:
            need((value_of(t, k) or "") == v, "condition_failed",
                 f"{a.task}: {k} is {value_of(t, k) or ''!r}, not {v!r}; nothing set.")
        if "state" in fields:
            new, old = fields["state"], t["state"]
            flow = model.REQUEST_FLOW if model.is_request(t) else model.FLOW
            need(new in model.STATES, "bad_state", f"States: {', '.join(model.STATES)}.")
            need(new == old or new in flow[old], "bad_transition",
                 f"{a.task} is {old}; it can move to: {', '.join(sorted(flow[old]))}.")
        if "kind" in fields:
            need((fields["kind"] == "request") == model.is_request(t), "bad_kind",
                 "Only ledger request sets kind=request, and a request keeps it.")
        if "when" in fields:
            need(model.is_request(t), "bad_when", "when is a request's field; a task waits with wait_for.")
        if fields.get("when"):
            fields["when"] = checked_when(store, s, fields["when"])
        req = fields.get("request")
        if req:
            need(req in s.tasks, "bad_request", f"Unknown request: {req}.")
            need(model.is_request(s.tasks[req]), "bad_request", f"{req} is no request; ledger request files one.")
            need(req != a.task, "bad_request", f"{a.task} cannot be its own request.")
            need(not model.is_request(t), "bad_request", f"{a.task} is a request; a request links to no other.")
            closed = s.tasks[req]["state"]
            need(closed not in model.ENDED, "bad_request",
                 f"{req} is {closed}; reopen it with `ledger set {req} state=active` first.")
        # The one form cos merge-verified, cos queue and cos decide judge a PR by (human.pr_ref).
        need(not fields.get("pr") or human.pr_ref(fields["pr"]), "bad_pr", f"pr={fields.get('pr')} {BAD_PR}.")
        dep = fields.get("wait_for")
        if dep:
            need(dep != a.task, "bad_wait_for", f"{a.task} cannot wait for itself.")
            need(dep in s.tasks, "bad_wait_for", f"Unknown task: {dep}. wait_for names an existing task.")
            need(not model.is_request(s.tasks[dep]), "bad_wait_for",
                 f"{dep} is a request; wait_for names a task the board shows.")
            need(s.tasks[dep]["state"] != "dropped", "bad_wait_for", f"{dep} is dropped; it will never finish.")
        return {"kind": "set", "task": a.task, "fields": fields}
    e = write(store, a.actor, build)
    return e, f"{a.task}: " + " ".join(f"{k}={v}" for k, v in fields.items())


def cmd_say(store, a):
    e = write(store, a.actor, lambda s: task_of(s, a.task) and {"kind": "say", "task": a.task, "text": a.text})
    return e, f"#{e['seq']} on {a.task}"


def keyed(s, key, task, to):
    """The open item keyed key, on task to to, if one is; key_conflict when one is on another task or to another."""
    open_ = [i for i in s.items.values() if key and i["key"] == key and i["status"] == "open"]
    for i in open_:
        need((i["task"], i["to"]) == (task, to), "key_conflict",
             f"Key {key} is on open item #{i['n']} for task {i['task'] or '-'} to {i['to']}.")
    return open_[0] if open_ else None


def cmd_ask(store, a):
    need(NAME.match(a.to), "bad_name", f"Bad recipient: {a.to}")
    need(a.key is None or KEY.fullmatch(a.key), "bad_key",
         f"Bad key: {a.key!r}. Keys are 1-128 of A-Z a-z 0-9 . _ : / @ # + = -, starting with a letter or digit.")
    task, found = None if a.task == "-" else a.task, []

    def build(s):
        if task:
            t = task_of(s, task)
            need(t["state"] not in model.ENDED, "task_ended", f"Task {task} is {t['state']}.")
        if i := keyed(s, a.key, task, a.to):
            found.append(i["n"])
            return None
        return {"kind": "ask", "task": task, "to": a.to, "text": a.text, "options": a.option,
                **({"key": a.key} if a.key else {})}
    e = write(store, a.actor, build)
    if found:
        e = {**load(store)[1][found[0] - 1], "existing": True}
    elif a.key:
        e = {**e, "existing": False}
    return e, f"#{e['seq']} asked {e['to']}" + (f" (already open, key {a.key})" if found else "")


def unmet(store, s, field, value):
    """Why one of value's terms, as field (when or wait_for) reads it, does not hold now in s, store's; None when each
    the ledger judges holds: a task here ended (<task>, or <ledger>/<task> naming store's own directory), leads<N. cos
    promises judges the rest (a PR, a time, the queue, the load, another ledger's task) before it runs ledger fire."""
    for t in when.parse(value) if field == "when" else [when.Term("task", value, (None, value))]:
        if t.kind == "task" and (t.value[0] is None or when.own(store.root, t.value[0])):
            state = s.tasks.get(t.value[1], {}).get("state")
            if state not in model.ENDED:
                return f"{t.text} is {state}"
        elif t.kind == "leads" and (n := model.leads(s)) >= t.value:
            return f"{n} open tasks have a lead"
    return None


def fired_text(s, t, field):
    """The FIRED item's text for t's field, from s as the write folds it: a request's own text and when, or what the
    chief does about the wait_for task, which ended, as it is now."""
    tid, value = t["id"], t["fields"][field]
    if field == "wait_for":
        if s.tasks[value]["state"] == "dropped":
            return f"FIRED {tid}: {value} was dropped; decide whether {tid} still applies, and tell its lead."
        return f"FIRED {tid}: {value} is done; set {tid} active, clear wait_for and tell its lead."
    text = (t["fields"].get("text") or "").strip()
    text = text if len(text) <= TEXT_MAX else f"{text[:TEXT_MAX]}… (all of it: ledger show {tid})"
    return f"FIRED {tid}: {text} (when {value})"


def cmd_fire(store, a):
    """Open the FIRED item on the task for the driver from cos, keyed fired:<task>, in one write while the event a.armed
    still arms field (a request's when, a blocked task's wait_for: no later set of it, nor FIRED item since), the task
    still waits on it (a request held, a task blocked) and each term the ledger judges holds; else refuse with not_due,
    or key_conflict while another open item holds the key. cos promises --auto runs it, as cos alone (else not_cos)."""
    need(a.actor == "cos", "not_cos", "ledger fire files as cos: cos promises --auto runs it.")

    def build(s):
        t = task_of(s, a.task)
        need(s.armed.get((a.task, a.field)) == a.armed, "not_due",
             f"{a.task}: #{a.armed} arms its {a.field} no more: set again, cleared or fired since.")
        waits = model.request_views(s)[a.task]["status"] == "held" if a.field == "when" else t["state"] == "blocked"
        need(waits, "not_due", f"{a.task} waits on its {a.field} no more.")
        why = unmet(store, s, a.field, t["fields"][a.field])
        need(not why, "not_due", f"{a.task}: {why}.")
        if i := keyed(s, f"fired:{a.task}", a.task, "driver"):  # another's ask: an open FIRED item disarms
            raise Refuse("key_conflict", f"Key fired:{a.task} is on open item #{i['n']} from {i['from'] or '-'}.")
        return {"kind": "ask", "task": a.task, "to": "driver", "text": fired_text(s, t, a.field), "options": [],
                "key": f"fired:{a.task}"}
    e = write(store, a.actor, build)
    return e, f"#{e['seq']} fired {a.task} for driver"


def cmd_answer(store, a):
    def build(s):
        item = item_of(s, a.item)
        need(item["status"] == "open", "item_closed", f"#{a.item} is {item['status']}: {item['answer']}")
        return {"kind": "answer", "item": a.item, "task": item["task"], "text": a.text}
    write(store, a.actor, build)
    return {"item": a.item}, f"#{a.item} answered"


def cleared(store, tid, item):
    """Whether item is one the asker's question tid asks, which its PreToolUse hook let through to the human and its
    PostToolUse hook is recording now, in the state of the conversation <ledger>/asker.json records (claim.asks_path:
    <ledger>/asks/<session id>.json): the model runs no tool while that hook runs, so a call left cleared (a dismissed
    dialog), or cleared and answering by a hook killed in an earlier asker, is not its to record."""
    try:
        conv = json.loads((store.root / "asker.json").read_text())["conv"]
        state = json.loads((store.root / "asks" / f"{quote(conv, safe='')}.json").read_text())
    except (OSError, ValueError, KeyError, TypeError):
        return False
    if not isinstance(state, dict) or not isinstance(state.get("ids"), dict):
        return False
    asked = state["ids"].get(tid)
    return all(isinstance(state.get(k), list) and tid in state[k] for k in ("cleared", "answering")) \
        and isinstance(asked, list) and item in asked


def repo_of(url):
    """<owner>/<repo>, lowercase, of a GitHub PR URL (human.pr_ref); "" for anything else."""
    ref = human.pr_ref(url)
    return f"{ref[0]}/{ref[1]}".lower() if ref else ""


def under_asker(store):
    """Whether a process <ledger>/asker.json records runs this one: the asker's own hooks run under it, and the chief,
    a lead, another session or a pane does not."""
    try:
        pids = {p.get("pid") for p in json.loads((store.root / "asker.json").read_text())["procs"]}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False
    return bool(pids & human.ancestors())


def cmd_decide(store, a):
    if a.dialog is None:
        why = human.not_human()
        need(not why, "not_human", f"Only the human decides, and {why}; nothing recorded.")
    else:
        need(a.dialog and cleared(store, a.dialog, a.id) and under_asker(store), "not_human",
             "Only the human decides, and no question put to the human waits on this answer; nothing recorded.")
    need(a.reason or a.verdict == "approve", "no_reason", f"A {a.verdict} needs --reason.")
    # The PR, its base and its whole head as the human saw them: a ref such as HEAD moves with the branch.
    need(not a.standing or (a.verdict, a.kind) == ("approve", "ready") and re.fullmatch(r"[0-9a-f]{40}", a.sha or "")
         and a.pr and a.base, "bad_standing", "--standing approves a ready PR at the head shown: approve --kind ready "
                                              "--sha <its 40-hex head> --pr <its URL> --base <its base branch>.")
    need((a.pr is None or a.kind in ("ready", "stalled")) and (a.base is None or a.standing), "bad_standing",
         "--pr names a ready or stalled item's PR, and --base the base a --standing approval approves.")
    need(a.pr is None or human.pr_ref(a.pr), "bad_pr", f"--pr {a.pr} {BAD_PR}; nothing recorded.")
    need((a.tell is None) == (a.text is None) and (a.tell is None or NAME.match(a.tell)), "bad_tell",
         "--tell <name> and --text <message> go together, and the name is a recipient's.")
    task = None if a.task == "-" else a.task
    with store.lock():
        s, events, torn = load(store)
        if task:
            task_of(s, task)
        prior = None
        record = {"v": 3, "actor": a.actor, "kind": "decision", "by": "human",
                  "via": "terminal" if a.dialog is None else "dialog", "task": task, "item": a.id, "item_kind": a.kind,
                  "verdict": a.verdict, "reason": a.reason or "", "sha": a.sha or "",
                  **({"n": a.answer} if a.answer is not None else {}), **({"pr": a.pr} if a.pr else {}),
                  **({"standing": True, "base": a.base} if a.standing else {})}
        if a.answer is not None:
            item = item_of(s, a.answer)
            need(item["status"] == "open", "item_closed", f"#{a.answer} is {item['status']}: {item['answer']}")
            # A decision whose answer the ledger lost, stopping between the two writes, still holds: the same decision
            # again (every field it records but who, how, when and the ledger's own) writes what it lost under it, and
            # any other is refused.
            prior = next((e for e in events if e.get("kind") == "decision" and e.get("n") == a.answer), None)

            def what(e):
                return {k: v for k, v in e.items() if k not in ("actor", "via", "seq", "at", "repaired_torn_bytes")}
            need(prior is None or what(prior) == what(record), "decided",
                 f"#{a.answer} was decided already; nothing recorded.")
        # cos merges on its own only a PR of a repo the human listed beside this ledger, never a Corgea one; a decision
        # already recorded keeps whatever approval it gave.
        need(not a.standing or prior is not None or repo_of(a.pr) in human.merge_repos(store.root), "not_listed",
             f"{repo_of(a.pr) or a.pr} is not on this machine's merge list (machine.json's merge_repos, which never "
             "admits a Corgea repo), so cos merges none of its PRs when verified; nothing recorded.")
        if a.verdict != "note" and a.sha and prior is None:
            # A PR's decisions are the task's on that PR, keyed by human.pr_id, from its ready item or its stalled
            # one (a decision that names no PR is of the task's). A standing approval decides no head, and its lapse
            # (standing-lapsed:<its seq>:) reopens each head of its PR decided before that lapse: the human's to
            # decide again (cos queue lists it).
            pr = a.kind in ("ready", "stalled")

            def same(e):
                if not pr:
                    return e.get("item") == a.id
                return e.get("task") == task and e.get("item_kind") in ("ready", "stalled") \
                    and (not e.get("pr") or not a.pr or human.pr_id(e["pr"]) == human.pr_id(a.pr))
            approvals = {str(e.get("seq")): e for e in events if e.get("kind") == "decision" and e.get("standing")}
            since = max((e.get("seq", 0) for e in events if pr and e.get("kind") == "say" and e.get("task") == task
                         and str(e.get("text")).startswith(LAPSED)
                         and same(approvals.get(e["text"][len(LAPSED):].split(":", 1)[0]) or {})), default=0)
            need(not any(e.get("kind") == "decision" and e.get("seq", 0) > since and same(e) and not e.get("standing")
                         and e.get("sha") == a.sha and e.get("verdict") != "note" for e in events),
                 "decided", f"{a.id} was decided at this head already; nothing recorded.")
        if a.check:
            return {"id": a.id, "check": True}, f"{a.id}: would record {a.verdict}"
        e = prior or store.append(events, torn, record)
        written = [] if prior else [e]
        if a.answer is not None:
            written.append(store.append(events + written, torn if prior else 0, {
                "v": 3, "actor": a.actor, "kind": "answer", "item": a.answer, "task": item["task"],
                "text": a.verdict + (f": {a.reason}" if a.reason else "")}))
        if a.tell is not None:
            # The asker's copy, open until cos delivers it: a crash after this write retries, never loses it.
            key = f"decision:{a.id}#{e['seq']}"[:128]
            told = store.append(events + written, 0, {"v": 3, "actor": a.actor, "kind": "ask", "task": task,
                                                      "to": a.tell, "text": a.text, "options": [], "key": key})
            e = dict(e, tell=told["seq"])
    return e, f"#{e['seq']} {a.verdict} {a.id}" + (f", #{a.answer} answered" if a.answer is not None else "") \
        + (f", #{e['tell']} for {a.tell}" if a.tell is not None else "")


def cmd_inbox(store, a):
    name = None if a.all else (a.name or a.actor)
    s = load(store)[0]
    items = s.inbox(name)
    if name == a.actor:
        mark_seen(store, a.actor, items)
    text = "\n".join(render_item(i) for i in items) or f"inbox empty{'' if name is None else ' for ' + name}"
    return items, f"{text}\nhead: {s.head}"


def cmd_board(store, a):
    s, events, _ = load(store)
    # Requests stay out of tasks, which every reader of the board takes for leads' work.
    tasks = [t for t in s.tasks.values() if not model.is_request(t) and (a.all or t["state"] not in model.ENDED)]
    asks = Counter(i["task"] for i in s.inbox())
    # armed: the seq of the set that armed its wait_for (a request's when), which cos promises hands ledger fire;
    # None once it fired since.
    rows = [{**t, "asks": asks[t["id"]], "armed": s.armed.get((t["id"], "wait_for"))} for t in tasks]
    counts = Counter(i["to"] for i in s.inbox())
    views = model.request_views(s)
    requests = [{"id": t["id"], "title": t["title"], "from": t["fields"].get("from"), **views[t["id"]],
                 "created": t["created"], "updated": t["updated"],
                 **({"when": t["fields"]["when"], "armed": s.armed.get((t["id"], "when"))}
                    if t["fields"].get("when") else {})}
                for t in s.tasks.values() if model.is_request(t)]
    requests = [r for r in requests if a.all or r["status"] not in model.ENDED]
    lines = [f"{'TASK':<24} {'STATE':<8} {'LEAD':<16} {'ASKS':<4} {'UPDATED':<20} TITLE"]
    lines += [f"{r['id']:<24} {r['state']:<8} {r['lead'] or '-':<16} {r['asks']:<4} {r['updated']:<20} {r['title']}"
              for r in rows]
    lines.append("inbox: " + (", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "empty"))
    lines.append("requests:" + ("" if requests else " none"))
    for owner in sorted({", ".join(r["owner"]) or "-" for r in requests}):
        lines.append(f"  {owner}:")
        lines += [f"    {r['id']:<10} {r['status']:<8} {r['title']}"
                  + (f"  when {r['when']}" if r["status"] == "held" else "")
                  for r in requests if (", ".join(r["owner"]) or "-") == owner]
    data = {"tasks": rows, "requests": requests, "inbox": counts, "leads": model.leads(s), "head": s.head}
    if a.all:
        data["pr_urls"] = list(dict.fromkeys(e["fields"]["pr"] for e in events
                                           if e.get("kind") == "set" and e.get("fields", {}).get("pr")))
    return data, "\n".join(lines)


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
        if model.is_request(t) or any(value(t, k) != v for k, v in where):
            continue
        moves = s.moves[t["id"]]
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
            "decision": lambda: f"decision {e.get('verdict')}{' standing' * bool(e.get('standing'))} {e.get('item')}"
                                + (f" @ {e['sha'][:7]}" if e.get("sha") else "")
                                + (f": {e['reason']}" if e.get("reason") else "")}.get(k)
    text = body() if body else f"{k} " + (e.get("text") or "")
    return f"#{e['seq']} {e['at']} {e.get('actor') or '-'}: {text}".rstrip()


def hook_session_start():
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
    except Exception:  # noqa: S110 - a missing ledger context never fails a session's start, and this file has no log
        pass
    return 0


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
    add("request", cmd_request, "file a human's request (or with --promise the chief's own) as task req-<seq>",
        A("text", help="its text, after --; - reads it from stdin"),
        A("--promise", action="store_true", help="a promise the chief made"),
        A("--when", metavar="TERMS", help="held until every term holds, then fired to the chief once (cos promises): "
                                          "<task>, <ledger>/<task>, <PR url>, <UTC time>, queue<N, leads<N, load<N; "
                                          "ledger set <req> when= arms it again"),
        A("--key", help="idempotency key: if a request has it, return that request instead of a new one"))
    add("set", cmd_set, "set state, lead, title, or any field (key= clears)", A("task"), A("pairs", nargs="+"),
        A("--if", dest="cond", action="append", default=[], metavar="KEY=VALUE",
          help="refuse with condition_failed unless it holds now (repeat to AND; empty value: unset); "
               "put it before the pairs"))
    add("say", cmd_say, "post a message on a task", A("task"), A("text"))
    add("ask", cmd_ask, "open an inbox item on a task (or - for none)", A("task"), A("text"),
        A("--to", default="driver"), A("--option", action="append", default=[], help='"id: description"'),
        A("--key", help="idempotency key: if an open item has it, return that item instead of a new one"))
    add("answer", cmd_answer, "answer and close an inbox item", A("item", type=lambda v: int(v.lstrip("#"))), A("text"))
    add("fire", cmd_fire, "open a trigger's FIRED item for the driver while it is due, else refuse with not_due "
                          "(what cos promises --auto writes)",
        A("task"),
        A("--field", required=True, choices=model.WAITS, help="a request's when or a blocked task's wait_for"),
        A("--armed", required=True, type=int, metavar="SEQ",
          help="the seq of the set that armed the field the caller judged, as ledger board --json reads it"))
    add("decide", cmd_decide, "record the human's decision on a queue item (cos decide writes it)",
        A("task", help="the item's task, or - for none"), A("verdict", choices=VERDICTS),
        A("--id", required=True, help="the queue item's id, <ledger>:<kind>:<task or #n>"),
        A("--kind", required=True, choices=ITEM_KINDS), A("--reason"), A("--sha", help="the PR head it was made on"),
        A("--answer", type=lambda v: int(v.lstrip("#")), metavar="N", help="also answer inbox item N with it"),
        A("--tell", metavar="NAME", help="also open an item for NAME, keyed decision:<id>#<seq>, holding --text"),
        A("--text", help="the message --tell's item holds"),
        A("--dialog", metavar="TOOL_USE_ID", help="the asker's dialog hook only"),
        A("--check", action="store_true", help="refuse or pass as the record would, and write nothing"),
        A("--standing", action="store_true",
          help="approve a ready PR to merge when verified, at a later head that only merges its base too (cos "
               "merge-verified): with its full --sha, --pr and --base, its repo on the merge list (machine.json's "
               "merge_repos)"),
        A("--pr", help="the PR URL of a ready or stalled item, which a --standing approval approves"),
        A("--base", help="the base branch a --standing approval approves"))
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
