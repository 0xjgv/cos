#!/usr/bin/env python3
"""cos board: each open task's line, grouped under needs the human, leads working and quiet, then what changed in
the last 24h.

  cos board [--live] [--all]

It reads the ledger (ledger board --all) and one admin SQL query to Restate (COS_RESTATE_ADMIN): each task's PR as
its PR object last read it (PR.last), the lead's pane as its Lead object last read it (Lead.seen), and the Lead's
wake, CI round, evidence and re-requests with the Ledger's alerts. No gh call, no Rex call and no write; when
Restate does not answer it prints one line and exits 1. --live reads the open tasks' PRs from GitHub and the leads'
panes from Rex instead, and Restate only for the marks (left out, with one line and exit 1, when it does not
answer); it writes nothing either. --all prints every ledger under the state root, one section each.

The PR, Lead and Ledger readers cos queue and cos watches share live here too.

Runs under the system python3 (3.9); stdlib only.
"""
import json
import os
import sys
import time
from pathlib import Path

import effects
import ingress
import prstate

USAGE = "usage: cos board [--live] [--all]"


def read():
    """Every PR, Branch, Lead and Ledger object's state the read side shows, from one admin query."""
    return ingress.objects("PR", "Branch", "Lead", "Ledger")


def last(objects, url):
    """url's PR as its PR object last read it in full, or None (no read yet, or a lifecycle-only read: no sha)."""
    key = prstate.pr_key(url)
    s = (objects.get(("PR", key)) or {}).get("last") if key else None
    return s if isinstance(s, dict) and isinstance(s.get("sha"), str) else None


def task_read(s, t, url, at):
    return dict(s, task=t["id"], lead=t.get("lead") or t["id"], task_url=url, checked_at=at)


def reads(objects, tasks):
    """{task: its PR's last read, with the task's PR url and the read's time} for each task Restate has read."""
    return {t["id"]: task_read(s, t, t["fields"]["pr"], s.get("read_at")) for t in tasks
            if isinstance(t, dict) and isinstance(t.get("id"), str) and isinstance(t.get("fields"), dict)
            and (s := last(objects, t["fields"].get("pr")))}


def leads(objects, ledger):
    """{task: its Lead object's state} for one ledger."""
    prefix = f"{ledger}/"
    return {key[len(prefix):]: state for (kind, key), state in objects.items()
            if kind == "Lead" and key.startswith(prefix)}


def marks(lead, url, task, alerts):
    """The heartbeat's marks prstate.board reads, from a Lead's state for its task's PR url and its Ledger's alerts:
    the wake, the CI round, the evidence run, the re-requests and the alerts the chief was asked."""
    out = {f"alert:{a}": str(e["item"]) for a, e in alerts.items()
           if isinstance(e, dict) and isinstance(e.get("item"), int)}
    if not url or lead.get("of") != prstate.pr_key(url):
        return out
    w, ci, ev = lead.get("wake"), lead.get("ci"), lead.get("evidence")
    if isinstance(w, dict) and isinstance(w.get("key"), str) and isinstance(w.get("at"), int):
        out.update({f"{url}:wake": w["key"], f"{url}:woken-at": str(w["at"])})
    if isinstance(ci, dict):
        out[f"ci-rounds:{task}"] = json.dumps(dict(ci, pr=url))
    if isinstance(ev, dict):
        out[f"{url}:evidence"] = json.dumps(dict(ev, pr=url))
    for who, value in (lead.get("rerequested") or {}).items():
        out[f"{url}:rerequested:{who}"] = str(value)
    return out


def pane_line(state):
    return f"working (no Rex status update for {effects.HUNG_S // 60}+ min)" if state == "hung" else state


def from_restate(rows, mine):
    """(the tasks whose lead has a pane, {task: (pane state, prompt)}, the oldest pane read) from each Lead.seen."""
    up, activity, at = [], {}, []
    for t, *_ in rows:
        seen = (mine.get(t["id"]) or {}).get("seen")
        if not isinstance(seen, dict):
            continue
        if isinstance(seen.get("at"), (int, float)):
            at.append(seen["at"])
        if seen.get("where") == "live":
            up.append(t["id"])
            activity[t["id"]] = (pane_line(seen.get("activity") or "unknown"), seen.get("prompt") or "")
    return up, activity, min(at, default=None)


def from_rex(rows, workers, env):
    """The same from Rex now: rex-agents status --all, then each lead's own pane."""
    up, activity = [], {}
    for t, *_ in rows:
        _, mine = effects.lead_panes(t, workers)
        records = effects.pane_records(mine[0], env) if len(mine) == 1 else None
        if records is not None:
            activity[t["id"]] = (pane_line(effects.classify(records, time.time())), effects.root(records).get("msg"))
        if mine:
            up.append(t["id"])
    return up, activity


def ago(at):
    return f"{prstate.ago(time.time() - at)} ago" if at is not None else "never"


def show(ledger, objects, live, one_line):
    """One ledger's board; objects is the Restate read (None when it failed, which only --live goes on without)."""
    env = dict(os.environ, LEDGER_DIR=ledger)
    board = effects.read_board(env)
    if board is None:
        print("cos board: ledger read failed", file=sys.stderr)
        return 1
    rows = effects.open_rows(board)
    pending = "\n" + prstate.inbox_line(board["inbox"]) if board.get("inbox") else ""
    if one_line and not rows:
        print("no open tasks" + pending)
        return 0
    name = Path(ledger).resolve().name
    mine = leads(objects, name) if objects is not None else {}
    alerts = ((objects or {}).get(("Ledger", name)) or {}).get("alerts") or {}
    # Every task's PR as Restate last read it: the open ones, and those of ended tasks for the last 24h.
    prs = reads(objects or {}, board["tasks"])
    if live:
        workers = effects.live_workers(env)
        if workers is None:
            print("cos board: Rex read failed", file=sys.stderr)
            return 1
        urls = [(t, (t.get("fields") or {}).get("pr")) for t, *_ in rows if (t.get("fields") or {}).get("pr")]
        read, now = prstate.states([u for _, u in urls]) if urls else {}, prstate.now_iso()
        for t, url in urls:
            s = read.get(url)
            if s is None:
                prs[t["id"]] = {"url": url, "task_url": url, "read_failed": True}
                continue
            prs[t["id"]] = s = task_read(s, t, url, now)
            # The no-checks wait counts from Restate's last read of this head, as the PR object's does.
            prstate.no_checks(s, last(objects or {}, url) or {}, time.time())
        up, activity = from_rex(rows, workers, env)
        print("live: PRs from GitHub and panes from Rex, read now")
    else:
        up, activity, panes_at = from_restate(rows, mine)
        read_at = [prstate.epoch(prs[t["id"]].get("read_at") or "") for t, *_ in rows if t["id"] in prs]
        print(f"restate: oldest PR read {ago(min((r for r in read_at if r), default=None))}, "
              f"oldest pane read {ago(panes_at)}")
    sent = {}
    for t, *_ in rows:
        sent.update(marks(mine.get(t["id"]) or {}, (t.get("fields") or {}).get("pr") or "", t["id"], alerts))
    print(prstate.board(prs, sent, " ".join(up), rows, board.get("inbox"), activity))
    return 0


def main(argv):
    if sorted(set(argv)) != sorted(argv) or any(a not in ("--live", "--all") for a in argv):
        print(USAGE, file=sys.stderr)
        return 2
    live, every = "--live" in argv, "--all" in argv
    if every:
        root, found = effects.ledgers()
    else:
        found = [os.environ["LEDGER_DIR"]] if os.environ.get("LEDGER_DIR") else []
        if not found:
            print("cos board: LEDGER_DIR is not set; run it from the chief's shell, or pass --all", file=sys.stderr)
            return 2
    try:
        objects = read() if found else {}
        problem = None
    except ingress.Error as exc:
        objects, problem = None, f"restate: unreachable: {exc}"
        if not live:
            print(f"cos board: {problem}", file=sys.stderr)
            return 1
    status, sep = 0, ""
    for ledger in found:
        if every:
            print(f"{sep}== {Path(ledger).name} ({ledger})")
            sep = "\n"
        status |= show(ledger, objects, live, every)
    if every and not found:
        print(f"no ledgers under {root}")
    if problem:
        print(f"cos board: {problem}: wake, CI round and evidence marks are left out", file=sys.stderr)
        status = 1
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
