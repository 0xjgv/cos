"""Read task assignments, Restate subscribers and current agent addresses."""
import argparse
import json
import os
import subprocess
import time
from functools import cache
from pathlib import Path

from .bin import herdr, identities, ingress, prstate
from .ledger import model
from .ledger.cli import Refuse, open_store
from .ledger.store import Corrupt, Store


def native(value):
    match = identities.conversation(value)
    return {"harness": match[1], "id": match[2]} if match else None


@cache
def resolve(value):
    if not identities.conversation(value):
        return {"status": "unknown", "address": None, "detail": "conversation unrecorded"}
    reason = os.environ.get("REASON_NETWORK") or str(Path.home() / ".reason/bin/reason-network")
    env = {k: os.environ[k] for k in ("PATH", "HOME", "REASON_NETWORK_HOME") if k in os.environ}
    try:
        done = subprocess.run([reason, "who", "--json"], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=20, env=identities.as_conversation(value, env))
        sessions = json.loads(done.stdout)["sessions"] if done.returncode == 0 else None
        if not isinstance(sessions, list) or not all(isinstance(s, dict) for s in sessions):
            raise ValueError("invalid Reason sessions")
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        return {"status": "unknown", "address": None, "detail": "Reason read unavailable"}
    matches = [s for s in sessions if s.get("is_me") is True]
    live = [s for s in matches if isinstance(s.get("status"), str) and s["status"] not in ("", "offline")]
    addresses = {s["address"] for s in live if isinstance(s.get("address"), str) and s["address"]}
    if len(addresses) == 1 and all(isinstance(s.get("address"), str) and s["address"] in addresses for s in live):
        return {"status": "live", "address": addresses.pop()}
    if live or any(s.get("status") != "offline" for s in matches):
        return {"status": "unknown", "address": None, "detail": "Reason address unverified"}
    return {"status": "offline", "address": None}


@cache
def resolve_herdr(conv, machine, terminal, name, launch):
    route = {"conv": conv, "hc_machine": machine, "hc_terminal": terminal,
             "hc_name": name, "hc_launch": launch}
    try:
        row = herdr.read_terminal(route)
    except herdr.HerdrError as error:
        if error.kind in herdr.GONE:
            return {"status": "offline", "address": None, "detail": "Herdr terminal no longer matches"}
        return {"status": "unknown", "address": None, "detail": "Herdr read unavailable"}
    return {"status": "live", "address": row["address"]}


def herdr_contact(route):
    machine, terminal, name, launch, pane = (route.get(key) for key in
                                             ("hc_machine", "hc_terminal", "hc_name", "hc_launch", "pane"))
    conv = route.get("conv")
    if identities.conversation(conv) and herdr.valid_hc_location(route):
        contact = resolve_herdr(conv, machine, terminal, name, launch)
    else:
        contact = {"status": "unknown", "address": None, "detail": "Herdr route unrecorded"}
    return dict(contact, herdr={"machine": machine, "terminal": terminal, "name": name, "pane": pane or None})


def assignment_contact(task, conv, state):
    if task["fields"].get("runner") == "hc" and task["fields"].get("lead_conversation") == conv:
        return herdr_contact(identities.herdr_route(task))
    subscribed = next((s for s in ingress.subscribers(state) if s["conv"] == conv and s.get("hc_name")), None)
    return herdr_contact(subscribed) if subscribed else resolve(conv)


class Assignments:
    def __init__(self):
        self.tasks = {}
        self.prs = {}

    def record(self, task, event):
        if event["kind"] not in ("new", "set", "assign"):
            return
        fields = task["fields"]
        name = task.get("lead")
        owner = fields.get("owner")
        solo = fields.get("kind") == "solo"
        value = owner if solo else fields.get("lead_conversation")
        current = {
            "role": "solo" if solo else "lead",
            "name": name,
            "conversation": native(value),
            "assigning_conversation": native(owner),
            "profile": fields.get("lead_profile") or fields.get("profile"),
        }
        history = self.tasks.setdefault(task["id"], [])
        # A task may be created before any assignee is known.
        if not history or any(history[-1][key] != val for key, val in current.items()):
            history.append(dict(current, at=event["at"], event=event["seq"]))
        url = fields.get("pr")
        if isinstance(url, str) and url:
            key = prstate.pr_key(url) or url
            history_for_pr = self.prs.setdefault(task["id"], {}).setdefault(key, [])
            if not history_for_pr or history_for_pr[-1] != history[-1]:
                history_for_pr.append(history[-1])


def observed_state(entry, unavailable):
    state = entry.get("state")
    checked = entry.get("checked_at")
    at = prstate.epoch(checked)
    return {
        "state": state if state in prstate.PR_STATES and at is not None else None,
        "checked_at": checked if at is not None else None,
        "age_seconds": max(0, int(time.time() - at)) if at is not None else None,
        "attempted_at": entry.get("attempted_at"),
        "status": ("read_failed" if entry.get("read_failed") else "observed" if at is not None else
                   "unavailable" if unavailable else "unobserved"),
    }


def observations(objects):
    """{pr_key: {state, checked_at}} from each PR object's last read (a full or a lifecycle-only one)."""
    seen = {}
    for (kind, key), state in (objects or {}).items():
        last = state.get("last") if kind == "PR" else None
        if isinstance(last, dict) and last.get("state") in prstate.PR_STATES and prstate.epoch(last.get("read_at")):
            seen[key] = {"state": last["state"], "checked_at": last["read_at"]}
    return seen


def ledger_section(ledger, target, archive, objects):
    errors = []
    section = {"ledger": str(ledger), "name": ledger.name, "entries": [], "errors": errors}
    index = Assignments()
    try:
        events, torn = Store(ledger).read()
        tasks = model.fold(events, index.record).tasks
    except (Corrupt, OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
        errors.append(f"ledger: {exc}")
        return section
    if torn:
        errors.append("ledger: incomplete last event")
    unavailable, seen = objects is None, observations(objects)
    target_url = prstate.pr_key(target) or target
    for task_id, task in tasks.items():
        links = index.prs.get(task_id, {})
        if not task["fields"].get("pr") or not links:
            links = {**links, None: index.tasks[task_id]}
        for url, history in links.items():
            pr = None
            if url:
                pr = dict(url=url, **observed_state(seen.get(url, {}), unavailable))
            ended = pr is not None and pr["state"] in ("CLOSED", "MERGED")
            if ended != archive:
                continue
            if target and target != task_id and (not target_url or target_url != url) and not any(
                    target == a["name"] for a in history):
                continue
            current = history[-1]
            conv = current["conversation"]
            state = (objects or {}).get(("PR", url), {})
            contact = assignment_contact(task, f"{conv['harness']}:{conv['id']}" if conv else None, state)
            section["entries"].append({
                "task": task_id, "task_state": task["state"], "pr": pr,
                "owner": dict(current, **contact), "history": history,
            })
    return section


def restate_section(sections, objects, error, target, archive):
    """Subscribers of the PR and Branch objects in Restate: the PRs of the matched tasks, or one PR, or all.
    A PR is ended when Restate says so or its last read on GitHub is closed or merged."""
    out = {"error": error, "prs": []}
    if objects is None:
        return out
    matched = {e["pr"]["url"] for section in sections for e in section["entries"] if e["pr"]}
    wanted = prstate.pr_key(target)
    seen = observations(objects)
    for (kind, key), state in sorted(objects.items()):
        subs = [s for s in ingress.subscribers(state) if native(s["conv"])]
        if not subs or bool(state.get("ended") or (seen.get(key) or {}).get("state") in ("CLOSED", "MERGED")) != archive:
            continue
        if target and key != wanted and key not in matched:
            continue
        people = []
        for s in subs:
            contact = herdr_contact(s) if s.get("hc_name") else resolve(s["conv"])
            person = {"conversation": native(s["conv"]), "owner": s["owner"] == state.get("owner"),
                      "status": s.get("status"), "reason": contact["status"], "address": contact["address"],
                      "recorded_address": s.get("address") or None, "worktree": s.get("worktree") or None,
                      "via": s.get("via") or None, "since": s.get("since"), "push": s.get("push"),
                      "offline": s.get("offline"), "detail": contact.get("detail")}
            if "herdr" in contact:
                person.update(reason=None, herdr=dict(contact["herdr"], status=contact["status"]))
            people.append(person)
        out["prs"].append(dict({k: state[k] for k in ("pending", "ended", "missed") if k in state}, object=kind,
                               key=key, timeline=ingress.timeline(kind, key), subscribers=people))
    return out


def directories(all_ledgers):
    if not all_ledgers:
        yield open_store().root.resolve()
        return
    selected = os.environ.get("LEDGER_DIR")
    state = (Path(selected).resolve().parent if selected else
             Path(os.environ.get("COS_STATE") or
                  Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "cos"))
    roots = {d.resolve() for d in state.iterdir() if d.is_dir() and not d.name.startswith(".")
             and (d / "events.jsonl").exists()} if state.is_dir() else set()
    if selected:
        roots.add(open_store().root.resolve())
    else:
        try:
            current = open_store().root.resolve()
        except Refuse:
            pass
        else:
            if current.is_dir():
                roots.add(current)
    yield from sorted(roots)


def person_line(person):
    conv = person.get("conversation")
    parts = [f"{person['role']} {person['name'] or 'unassigned'}"]
    if conv:
        parts.append(f"{conv['harness']}:{conv['id']}")
    assigned = person.get("assigning_conversation")
    if assigned:
        parts.append(f"assigned by {assigned['harness']}:{assigned['id']}")
    if person.get("profile"):
        parts.append(f"profile {person['profile']}")
    if person.get("herdr"):
        parts += herdr_line(person["herdr"], person["status"])
    elif person.get("status"):
        parts.append(person["status"])
    if person.get("address"):
        parts.append(person["address"])
    if person.get("detail"):
        parts.append(person["detail"])
    return " · ".join(parts)


def herdr_line(route, status):
    parts = [f"Herdr {route['name'] or 'unrecorded'} ({status})"]
    if route["pane"]:
        parts.append(f"recorded pane {route['pane']}")
    return parts


def subscriber_line(person):
    conv = person["conversation"]
    parts = ["owner" if person["owner"] else "subscriber", f"{conv['harness']}:{conv['id']}", person["status"] or "-"]
    if person.get("herdr"):
        parts += herdr_line(person["herdr"], person["herdr"]["status"])
    else:
        parts.append(person["reason"])
    parts += [person["address"]] if person["address"] else []
    parts += [f"via {person['via']}"] if person["via"] else []
    parts += [person["worktree"]] if person["worktree"] else []
    parts += [person["detail"]] if person["detail"] else []
    return " · ".join(parts)


def human(sections, target, archive, restate):
    lines = []
    for section in sections:
        if target and not section["entries"] and not section["errors"]:
            continue
        lines.append(f"{section['name']} ({section['ledger']})")
        lines.extend(f"  {error}" for error in section["errors"])
        for entry in section["entries"]:
            pr, owner = entry["pr"], entry["owner"]
            lines.append(f"  {entry['task']} ({entry['task_state']})")
            if pr:
                age = f", checked {prstate.ago(pr['age_seconds'])} ago ({pr['checked_at']})" if pr["checked_at"] else ""
                lines.append(f"    {pr['url']} {pr['state'] or 'unknown'} ({pr['status']}{age})")
            else:
                lines.append("    no PR recorded")
            lines.append(f"    {person_line(owner)}")
            if len(entry["history"]) > 1:
                lines.extend(f"    {a['at']} #{a['event']} {person_line(a)}" for a in entry["history"][:-1])
    if restate["error"]:
        lines.append(f"restate: unreachable: {restate['error']}")
    for pr in restate["prs"]:
        lines.append(f"restate {pr['object']} {pr['key']} (timeline {pr['timeline']})")
        lines.extend(f"  {subscriber_line(person)}" for person in pr["subscribers"])
    if not any(s["entries"] for s in sections) and not restate["prs"]:
        lines.append("No archived PRs match." if archive else "No tasks or working PRs match.")
    if not lines:
        lines.append("No ledgers found.")
    return "\n".join(lines)


def main(argv):
    parser = argparse.ArgumentParser(prog="cos directory", description=__doc__)
    parser.add_argument("target", nargs="?", help="task ID, lead name or PR URL")
    parser.add_argument("--all", action="store_true", help="search all ledgers")
    parser.add_argument("--archive", action="store_true", help="show only PRs last confirmed closed or merged")
    parser.add_argument("--json", action="store_true", help="print JSON")
    args = parser.parse_args(argv)
    resolve.cache_clear()
    resolve_herdr.cache_clear()
    try:
        objects, error = ingress.objects("PR", "Branch"), None
    except ingress.Error as exc:
        objects, error = None, str(exc)
    try:
        sections = [ledger_section(d, args.target, args.archive, objects) for d in directories(args.all)]
        errors = []
    except (OSError, Refuse, ValueError) as exc:
        sections, errors = [], [str(exc)]
    if args.target:
        sections = [s for s in sections if s["entries"] or s["errors"]]
    restate = restate_section(sections, objects, error, args.target, args.archive)
    if args.json:
        print(json.dumps({"ledgers": sections, "errors": errors, "restate": restate}, indent=2))
    else:
        print("\n".join(errors) if errors else human(sections, args.target, args.archive, restate))
    return int(bool(errors or any(s["errors"] for s in sections)))
