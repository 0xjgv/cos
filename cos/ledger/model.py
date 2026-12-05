import re

STATES = ("todo", "active", "blocked", "review", "done", "dropped")
FLOW = {
    "todo": {"active", "dropped"},
    "active": {"blocked", "review", "done", "dropped"},
    "blocked": {"active", "review", "done", "dropped"},
    "review": {"active", "blocked", "done", "dropped"},
    "done": {"active"},
    "dropped": {"todo"},
}
ENDED = ("done", "dropped")
# A request's own states: filed (todo), reopened by the human (active), closed (done, dropped). The rest of its
# status comes from its children (request_view).
REQUEST_FLOW = {"todo": {"active", "done", "dropped"}, "active": {"done", "dropped"}, "done": {"active"},
                "dropped": {"todo", "active"}}
RECALL_TAGS = ("decision", "lesson", "assumption")
# The fields a task waits on, which cos promises fires (ledger fire): a request's when, a blocked task's wait_for.
WAITS = ("when", "wait_for")
TAG = re.compile(r"^\s*([A-Za-z][A-Za-z ]{0,18}):\s*")


def tag_of(text):
    m = TAG.match(text or "")
    return (m.group(1).lower(), text[m.end():]) if m else (None, text)


class State:
    def __init__(self):
        self.tasks = {}
        self.items = {}
        self.history = {}
        self.moves = {}
        # (task, its trigger): the seq of the event that set the field since the task's last FIRED item (fired).
        # Each set arms it anew, to the same value too, so ledger fire names the setting it judged.
        self.armed = {}
        self.head = 0

    def inbox(self, name=None):
        return [i for i in self.items.values() if (i["status"] == "open" and name in (None, i["to"]))
                or (name and i["status"] == "answered" and i["from"] == name and not i["seen"])]


def fold(events, on_task=None):
    s = State()
    for e in events:
        s.head = e["seq"]
        before = s.tasks.get(e.get("task"), {}).get("state")
        _apply(s, e)
        if e.get("task") in s.tasks:
            s.tasks[e["task"]]["updated"] = e["at"]
            s.history.setdefault(e["task"], []).append(e)
            if on_task is not None:
                on_task(s.tasks[e["task"]], e)
            if s.tasks[e["task"]]["state"] != before:
                s.moves.setdefault(e["task"], []).append((e["at"], s.tasks[e["task"]]["state"]))
    return s


def _apply(s, e):
    k = e["kind"]
    if k == "new":
        _new(s, e, e.get("lead"))
    elif k == "set":
        _set(s, e, e["fields"])
    elif k == "ask":
        _ask(s, e, e["to"], e["text"], e.get("options", []))
    elif k == "answer":
        _answer(s, e, e["item"], e["text"])
    elif k == "seen":
        for n in e["items"]:
            s.items[n]["seen"] = True


def _new(s, e, lead):
    t = s.tasks[e["task"]] = {"id": e["task"], "title": e["title"], "state": "todo", "lead": lead,
                              "fields": dict(e.get("fields") or {}), "created": e["at"], "updated": e["at"]}
    if t["fields"].get(trigger(t)):
        s.armed[t["id"], trigger(t)] = e["seq"]


def is_request(t):
    return t["fields"].get("kind") == "request"


def trigger(t):
    """The field of WAITS that fires for t: a request's when, any other task's wait_for."""
    return "when" if is_request(t) else "wait_for"


def fired(i):
    """Whether item i is its task's FIRED item, which ledger fire files: keyed fired:<task>, from cos to the driver. An
    ask anyone else files with that key is not."""
    return (i["key"], i["from"], i["to"]) == (f"fired:{i['task']}", "cos", "driver")


def leads(s):
    """How many open tasks have a lead, as leads<N counts them: a request is no lead's task."""
    return sum(1 for t in s.tasks.values() if t["lead"] and not is_request(t) and t["state"] not in ENDED)


def request_views(s):
    """Each request's status, owners and children, by id: one pass over the tasks and items, not one per request."""
    kids, items = {}, {}
    for c in s.tasks.values():
        kids.setdefault(c["fields"].get("request"), []).append(c)
    for i in s.items.values():
        items.setdefault(i["task"], []).append(i)
    return {t["id"]: request_view(t, kids.get(t["id"], []), items.get(t["id"], []), (t["id"], "when") in s.armed)
            for t in s.tasks.values() if is_request(t)}


def request_view(t, kids, items, held):
    """Request t's status and owners, derived from its children: kids, the tasks whose request field names it, and
    items, the inbox items asked on it. An explicit close stands; then an open ask waits on whom it asks; then live
    children work; then a reopened request, or one with no done child task, is the chief's (an answered ask hands it
    back to the chief: a decision alone is not the work done), but cos's while held (its when set and not fired
    since); else it is done. A closed request has no owner."""
    children = [c["id"] for c in kids] + [f"#{i['n']}" for i in items]
    asks = {i["to"] for i in items if i["status"] == "open"}
    live = {c["lead"] or c["id"] for c in kids if c["state"] not in ENDED}
    finished = any(c["state"] == "done" for c in kids)
    if t["state"] in ENDED:
        status, owner = t["state"], []
    elif asks:
        status, owner = "waiting", sorted(asks)
    elif live:
        status, owner = "working", sorted(live)
    elif t["state"] == "active" or not finished:
        status, owner = ("held", ["cos"]) if held else ("pending", ["chief"])
    else:
        status, owner = "done", []
    return {"status": status, "owner": owner, "children": children}


def _set(s, e, fields):
    t = s.tasks[e["task"]]
    if (("lead" in fields and (fields["lead"] or None) != t["lead"])
            or ("owner" in fields and (fields["owner"] or None) != t["fields"].get("owner"))):
        for key in ("lead_conversation", "lead_profile", "held_until"):  # each belongs to the assignment before
            t["fields"].pop(key, None)
    f = trigger(t)
    if fields.get(f):
        s.armed[t["id"], f] = e["seq"]
        # An open FIRED item speaks for the setting before, and following it ("clear wait_for") would undo this one.
        _close_fired(s, e, t["id"], f"superseded: {f} set again")
    elif f in fields:
        s.armed.pop((t["id"], f), None)
    for key, value in fields.items():
        if key in ("state", "lead", "title"):
            t[key] = value or None
        elif value:
            t["fields"][key] = value
        else:
            t["fields"].pop(key, None)
    if t["state"] in ENDED:
        for i in s.items.values():
            if i["task"] == t["id"] and i["status"] == "open":
                i.update(status="closed", answer=f"task {t['state']}", by=e.get("actor"), answered=e["at"])


def _ask(s, e, to, text, options):
    i = s.items[e["seq"]] = {"n": e["seq"], "task": e.get("task"), "from": e.get("actor"), "to": to, "text": text,
                             "options": options, "at": e["at"], "status": "open", "answer": None, "by": None,
                             "seen": False, "key": e.get("key")}
    if fired(i):  # the FIRED item consumes its task's arming
        for f in WAITS:
            s.armed.pop((i["task"], f), None)


def _close_fired(s, e, task, answer):
    """Close task's open FIRED item, and no other item: one another task, or anyone but cos, holds its key on stays."""
    for i in s.items.values():
        if fired(i) and (i["task"], i["status"]) == (task, "open"):
            i.update(status="closed", answer=answer, by=e.get("actor"), answered=e["at"])


def _answer(s, e, n, text):
    item = s.items.get(n)
    if item and item["status"] == "open":
        item.update(status="answered", answer=text, by=e.get("actor"), answered=e["at"],
                    seen=e.get("actor") == item["from"])
