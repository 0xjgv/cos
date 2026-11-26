"""Read task assignments, cached GitHub observations, PR subscribers, and current Reason addresses.

A PR's subscribers (.sessions/subscriptions.json) are listed under "subscriptions", one entry per subscribed
PR: each subscriber with its status, offline record, owner flag and via, and its session as Reason shows it.
It is read from the store, not a ledger, so a push-claim owner shows with no task. A store that cannot be
read is an error (exit 1); the ledger results still print.

The subscribers of Restate's PR and Branch objects are listed under "restate"; Restate not
answering is reported there, not as an error."""
import argparse
import json
import os
import subprocess
import time
from functools import cache
from pathlib import Path

from .bin import chiefaddr, identities, ingress, prstate, subs
from .bin.leases import lease_status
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


def json_file(path, default):
    try:
        value = json.loads(path.read_text())
    except FileNotFoundError:
        return default
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    return value


def chief(ledger):
    rec = json_file(ledger / chiefaddr.NAME, {})
    held, owner = lease_status(ledger / "chief.lock")
    session = rec.get("session_id")
    conv = f"claude-code:{session}" if isinstance(session, str) and session else None
    result = {"role": "chief", "name": ledger.name, "conversation": native(conv),
              "profile": rec.get("profile"), "recorded_at": rec.get("recorded_at")}
    if held and owner.get("token") and owner["token"] == rec.get("token"):
        return dict(result, **resolve(conv))
    if not held and result["conversation"]:
        return dict(result, status="offline", address=None, detail="chief lease ended")
    return dict(result, status="unknown", address=None, detail="chief conversation unrecorded for the current lease")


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
        current = {
            "role": "lead",
            "name": name,
            "conversation": native(fields.get("lead_conversation")),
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


def ledger_section(ledger, target, archive):
    errors = []
    section = {"ledger": str(ledger), "name": ledger.name, "chief": None, "entries": [], "errors": errors}
    try:
        section["chief"] = chief(ledger)
    except (OSError, ValueError) as exc:
        errors.append(f"chief: {exc}")
        section["chief"] = {"role": "chief", "name": ledger.name, "status": "unknown", "address": None,
                            "conversation": None, "detail": "chief read unavailable"}
    index = Assignments()
    try:
        events, torn = Store(ledger).read()
        tasks = model.fold(events, index.record).tasks
    except (Corrupt, OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
        errors.append(f"ledger: {exc}")
        return section
    if torn:
        errors.append("ledger: incomplete last event")
    unavailable = False
    try:
        observations = prstate.directory_cache(ledger)
    except (OSError, ValueError) as exc:
        errors.append(f"PR cache: {exc}")
        observations = {}
        unavailable = True
    try:
        legacy = prstate.snapshot_observations(json_file(ledger / "pr-state.json", {}))
        observations = {**legacy, **observations}
    except (OSError, ValueError, AttributeError, TypeError) as exc:
        errors.append(f"PR snapshot: {exc}")
        unavailable = True
    target_url = prstate.pr_key(target) or target
    for task_id, task in tasks.items():
        links = index.prs.get(task_id, {})
        if not task["fields"].get("pr") or not links:
            links = {**links, None: index.tasks[task_id]}
        for url, history in links.items():
            pr = None
            if url:
                pr = dict(url=url, **observed_state(observations.get(url, {}), unavailable))
            ended = pr is not None and pr["state"] in ("CLOSED", "MERGED")
            if ended != archive:
                continue
            if target and target != task_id and (not target_url or target_url != url) and not any(
                    target == a["name"] for a in history):
                continue
            current = history[-1]
            conv = current["conversation"]
            contact = resolve(f"{conv['harness']}:{conv['id']}" if conv else None)
            section["entries"].append({
                "task": task_id, "task_state": task["state"], "pr": pr,
                "owner": dict(current, **contact), "history": history,
            })
    return section


def cached_states(ledgers):
    """The last confirmed state of each PR in the ledgers' and the state root's cached observations."""
    states = {}
    for ledger in ledgers:
        ledger = Path(ledger)
        for read in (lambda: prstate.directory_cache(ledger),
                     lambda: prstate.snapshot_observations(json_file(ledger / "pr-state.json", {})),
                     lambda: prstate.snapshot_observations(json_file(ledger.parent / ".sessions/pr-state.json", {}))):
            try:
                found = read()
            except (OSError, ValueError, AttributeError, TypeError):
                continue
            for url, entry in found.items():
                state = observed_state(entry, False)["state"]
                if state:
                    states.setdefault(url, state)
    return states


def restate_section(sections, ledgers, target, archive):
    """Subscribers of the PR and Branch objects in Restate: the PRs of the matched tasks, or one PR, or all.
    A PR is ended when Restate says so or its last confirmed GitHub state is closed or merged."""
    out = {"error": None, "prs": []}
    try:
        objects = ingress.objects("PR", "Branch")
    except ingress.Error as exc:
        return dict(out, error=str(exc))
    matched = {e["pr"]["url"] for section in sections for e in section["entries"] if e["pr"]}
    wanted = prstate.pr_key(target)
    cached = cached_states(ledgers)
    for (kind, key), state in sorted(objects.items()):
        subs = [s for s in ingress.subscribers(state) if native(s["conv"])]
        if not subs or bool(state.get("ended") or cached.get(key) in ("CLOSED", "MERGED")) != archive:
            continue
        if target and (target == "chief" or key != wanted and key not in matched):
            continue
        people = []
        for s in subs:
            contact = resolve(s["conv"])
            people.append({"conversation": native(s["conv"]), "owner": s["conv"] == state.get("owner"),
                           "status": s.get("status"), "reason": contact["status"], "address": contact["address"],
                           "recorded_address": s.get("address") or None, "worktree": s.get("worktree") or None,
                           "via": s.get("via") or None, "since": s.get("since"), "push": s.get("push"),
                           "offline": s.get("offline"), "detail": contact.get("detail")})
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
    # `solo` is the retired `cos watch` ledger: nobody writes it, and the heartbeat imports its open tasks.
    roots = {d.resolve() for d in state.iterdir() if d.is_dir() and not d.name.startswith(".") and d.name != "solo"
             and any((d / f).exists() for f in ("events.jsonl", "chief.lock", chiefaddr.NAME))} if state.is_dir() else set()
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
    if person.get("status"):
        parts.append(person["status"])
    if person.get("address"):
        parts.append(person["address"])
    if person.get("detail"):
        parts.append(person["detail"])
    return " · ".join(parts)


def subscriber(sub, owner):
    return {"conversation": native(sub["conv"]), "status": sub["status"], "offline": sub.get("offline"),
            "owner": sub["conv"] == owner, "via": sub.get("via"), "stored_address": sub.get("address"),
            "worktree": sub.get("worktree"), "contact": resolve(sub["conv"])}


def subscriptions(target, archive):
    """The store's PRs that match the target (all, with none; a PR URL) and `archive` (ended or not)."""
    wanted = target and (prstate.pr_key(target) or target)
    if target and "github.com/" not in target:
        return []  # a task ID or lead name matches no PR: the store is not read
    state = subs.read()
    found = [(url, pr, pr.get("owner")) for url, pr in state["prs"].items()]
    found += [(f"https://github.com/{e['repo']}/tree/{e['branch']}", e, None) for e in state["branches"].values()]
    return [{"pr": url, "state": pr.get("state"), "owner": native(owner),
             "subscribers": [subscriber(sub, owner) for sub in pr["subscribers"]]}
            for url, pr, owner in found
            if (not target or wanted == url) and bool(pr.get("ended_at")) == archive]


def subscriber_line(sub):
    parts = [f"subscriber {sub['conversation']['harness']}:{sub['conversation']['id']}", f"via {sub['via'] or '-'}", sub["status"]]
    parts += ["owner"] if sub["owner"] else []
    if sub["offline"]:
        parts.append(f"offline {sub['offline']['at']}: {sub['offline']['why'] or '-'}")
    contact = sub["contact"]
    parts += [contact["status"], contact.get("address") or sub["stored_address"] or "", contact.get("detail") or ""]
    return " · ".join(p for p in parts if p)


def restate_line(person):
    conv = person["conversation"]
    parts = ["owner" if person["owner"] else "subscriber", f"{conv['harness']}:{conv['id']}", person["status"] or "-",
             person["reason"]]
    parts += [person["address"]] if person["address"] else []
    parts += [f"via {person['via']}"] if person["via"] else []
    parts += [person["worktree"]] if person["worktree"] else []
    parts += [person["detail"]] if person["detail"] else []
    return " · ".join(parts)


def human(sections, target, archive, found, restate):
    lines = []
    for section in sections:
        if target and target != "chief" and not section["entries"] and not section["errors"]:
            continue
        lines.append(f"{section['name']} ({section['ledger']})")
        lines.extend(f"  {error}" for error in section["errors"])
        if section["chief"]:
            lines.append(f"  {person_line(section['chief'])}")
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
    for entry in found:
        lines.append(f"{entry['pr']} ({entry['state'] or 'no PR read'}), subscribed")
        lines.extend(f"  {subscriber_line(sub)}" for sub in entry["subscribers"])
    if restate["error"]:
        lines.append(f"restate: unreachable: {restate['error']}")
    for pr in restate["prs"]:
        lines.append(f"restate {pr['object']} {pr['key']} (timeline {pr['timeline']})")
        lines.extend(f"  {restate_line(person)}" for person in pr["subscribers"])
    if not any(s["entries"] for s in sections) and not found and not restate["prs"] and target != "chief":
        lines.append("No archived PRs match." if archive else "No tasks or working PRs match.")
    if not lines:
        lines.append("No ledgers found.")
    return "\n".join(lines)


def main(argv):
    parser = argparse.ArgumentParser(prog="cos directory", description=__doc__)
    parser.add_argument("target", nargs="?", help="task ID, lead name, PR URL, or chief")
    parser.add_argument("--all", action="store_true", help="search all ledgers")
    parser.add_argument("--archive", action="store_true", help="show only PRs last confirmed closed or merged")
    parser.add_argument("--json", action="store_true", help="print JSON")
    args = parser.parse_args(argv)
    resolve.cache_clear()
    ledgers = []
    try:
        ledgers = list(directories(args.all))
        sections = [ledger_section(d, args.target, args.archive) for d in ledgers]
        errors = []
    except (OSError, Refuse, ValueError) as exc:
        sections, errors = [], [str(exc)]
    if args.target:
        sections = [s for s in sections if args.target == "chief" or s["entries"] or s["errors"]]
    found = []
    if args.target != "chief":
        try:
            found = subscriptions(args.target, args.archive)
        except (subs.Corrupt, subs.Busy, OSError, ValueError) as exc:
            errors.append(f"subscriptions: {exc}")
    restate = restate_section(sections, ledgers, args.target, args.archive)
    if args.json:
        print(json.dumps({"ledgers": sections, "subscriptions": found, "errors": errors, "restate": restate}, indent=2))
    else:
        print("\n".join(errors) if errors and not sections and not found else
              human(sections, args.target, args.archive, found, restate) + "".join(f"\n{e}" for e in errors))
    return int(bool(errors or any(s["errors"] for s in sections)))
