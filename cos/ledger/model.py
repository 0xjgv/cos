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
RECALL_TAGS = ("decision", "lesson", "assumption")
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
    elif k == "remind":
        s.tasks[e["task"]]["reminders"].append({"n": e["seq"], "due": e["due"], "text": e["text"]})
    elif k == "seen":
        for n in e["items"]:
            s.items[n]["seen"] = True


def _new(s, e, lead):
    s.tasks[e["task"]] = {"id": e["task"], "title": e["title"], "state": "todo", "lead": lead,
                          "fields": {}, "reminders": [], "created": e["at"], "updated": e["at"]}


def _set(s, e, fields):
    t = s.tasks[e["task"]]
    if (("lead" in fields and (fields["lead"] or None) != t["lead"])
            or ("owner" in fields and (fields["owner"] or None) != t["fields"].get("owner"))):
        for key in ("lead_conversation", "lead_profile", "lead_terminal", "lead_machine",
                    "lead_launch", "lead_pane", "lead_home", "lead_terms", "lead_resume",
                    "parent_hc_name", "parent_hc_terminal", "parent_hc_machine", "parent_hc_launch"):
            t["fields"].pop(key, None)
    for key, value in fields.items():
        if key in ("state", "lead", "title"):
            t[key] = value or None
        elif value:
            t["fields"][key] = value
        else:
            t["fields"].pop(key, None)
    if t["state"] in ENDED:
        t["reminders"] = []
        for i in s.items.values():
            if i["task"] == t["id"] and i["status"] == "open":
                i.update(status="closed", answer=f"task {t['state']}", by=e.get("actor"), answered=e["at"])


def _ask(s, e, to, text, options):
    s.items[e["seq"]] = {"n": e["seq"], "task": e.get("task"), "from": e.get("actor"), "to": to, "text": text,
                         "options": options, "at": e["at"], "status": "open", "answer": None, "by": None,
                         "seen": False, "key": e.get("key")}


def _answer(s, e, n, text):
    item = s.items.get(n)
    if item and item["status"] == "open":
        item.update(status="answered", answer=text, by=e.get("actor"), answered=e["at"],
                    seen=e.get("actor") == item["from"])
