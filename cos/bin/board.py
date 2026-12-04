#!/usr/bin/env python3
"""cos board: each open task's line, grouped under needs the human, leads stuck, leads working and quiet, then what
changed in the last 24h, then the open requests.

  cos board [--live] [--all]

It reads the ledger (ledger board --all), the leads' panes from Rex (rex-agents status --all, then each lead's own
pane), the teammate asks in flight (waiting.live: a lead in one shows its wait, and a hung pane reads working) and one
admin SQL query to Restate (COS_RESTATE_ADMIN): each task's PR as its PR object last read it (PR.last); the requests,
grouped by owner, come from the ledger alone. No gh call and no write;
when Restate or Rex does not answer it prints only the requests, then one line, and exits 1. --live reads the
open tasks' PRs from GitHub instead, and Restate only for each head's no-checks wait (left out, with one line and
exit 1, when it does not answer); it writes nothing either. --all prints every ledger under the state root, one
section each.

The Restate readers cos queue and cos watches share live here too.

Runs under the system python3 (3.9); stdlib only.
"""
import os
import shutil
import sys
import time
from pathlib import Path

import effects
import ingress
import prstate
import waiting as teammate_waits  # board's waiting() is the human's

USAGE = "usage: cos board [--live] [--all]"


def read():
    return ingress.objects("PR", "Branch", "Owner")


def raw_last(objects, url):
    """url's PR object's last read as stored, an earlier build's lifecycle-only read (no sha) included, or None."""
    key = prstate.pr_key(url)
    s = (objects.get(("PR", key)) or {}).get("last") if key else None
    return s if isinstance(s, dict) else None


def last(objects, url):
    """url's PR as its PR object last read it in full, or None (no read yet, or a lifecycle-only read: no sha)."""
    s = raw_last(objects, url)
    return s if s and isinstance(s.get("sha"), str) else None


def task_read(s, t, url, at):
    return dict(s, task=t["id"], lead=t.get("lead") or t["id"], task_url=url, checked_at=at)


def reads(objects, tasks):
    """{task: its PR's last read, with the task's PR url and the read's time} for each task Restate has read."""
    return {t["id"]: task_read(s, t, t["fields"]["pr"], s.get("read_at")) for t in tasks
            if isinstance(t, dict) and isinstance(t.get("id"), str) and isinstance(t.get("fields"), dict)
            and (s := last(objects, t["fields"].get("pr")))}


def pane_line(state):
    return f"working (no Rex status update for {effects.HUNG_S // 60}+ min)" if state == "hung" else state


def from_rex(rows, workers, env):
    """The same from Rex now: rex-agents status --all, then each lead's own pane."""
    up, activity = [], {}
    for t, *_ in rows:
        _, mine = effects.lead_panes(t, workers)
        records = effects.pane_records(mine[0], env) if len(mine) == 1 else None
        if records is not None:
            state = effects.classify(records, time.time())
            activity[t["id"]] = (pane_line(state), effects.root(records).get("msg"), state)
        if mine:
            up.append(t["id"])
    return up, activity


def ago(at):
    return f"{prstate.ago(time.time() - at)} ago" if at is not None else "never"


def cut(text, width):
    if len(text) <= width:
        return text
    return text[:width - 1] + "…" if width > 0 else ""


def requests_lines(board, width):
    """The open requests on board (ledger board --json, --all or not), grouped by owner: an owner line, then a line
    per request, each at most width columns (a request's title, and a held one's when after it, is cut, never its
    id). [] when none is open."""
    groups, lines = {}, []
    for r in board.get("requests") or []:
        if r["status"] not in ("done", "dropped"):
            groups.setdefault(", ".join(r["owner"]) or "-", []).append(r)
    for owner, found in sorted(groups.items()):
        lines.append(cut(owner + ":", width))
        for r in found:
            head = f"  {r['id']} {r['status']} "
            text = prstate.one_line(r["title"]) + (f"  when {r['when']}" if r["status"] == "held" else "")
            lines.append((head + cut(text, width - len(head))).rstrip())
    return lines


def show(ledger, objects, live, one_line):
    """One ledger's board, then its open requests; objects is the Restate read (None when it failed: then only --live
    prints the tasks)."""
    env = dict(os.environ, LEDGER_DIR=ledger)
    board = effects.read_board(env)
    if board is None:
        print("cos board: ledger read failed", file=sys.stderr)
        return 1
    status = show_tasks(board, env, objects, live, one_line) if live or objects is not None else 1
    # Cut to the human's terminal only: a cut title loses the ask, and a chief may run on a terminal (agy does).
    human = sys.stdout.isatty() and os.environ.get("COS_ROLE") != "chief"
    asked = requests_lines(board, shutil.get_terminal_size().columns - 2 if human else sys.maxsize)
    if asked:
        print("\n".join(["requests:"] + ["  " + line for line in asked]))
    return status


def show_tasks(board, env, objects, live, one_line):
    """The board but its requests: the open tasks' groups and what changed; 1 when Rex does not answer."""
    # Every task's PR as Restate last read it: the open ones, and those of ended tasks for the last 24h.
    prs = reads(objects or {}, board["tasks"])
    rows = effects.open_rows(board, prs)
    pending = "\n" + prstate.inbox_line(board["inbox"]) if board.get("inbox") else ""
    human = waiting(env) if board.get("inbox") else []
    if one_line and not rows:
        print("no open tasks" + pending + "".join(["\nneeds the human:"] * bool(human) + ["\n  " + h for h in human]))
        return 0
    workers = effects.live_workers(env)
    if workers is None:
        print("cos board: Rex read failed", file=sys.stderr)
        return 1
    if live:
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
        print("live: PRs from GitHub, read now")
    else:
        read_at = [prstate.epoch(prs[t["id"]].get("read_at") or "") for t, *_ in rows if t["id"] in prs]
        now = time.time()
        late = [f"; {t['id']} {why}" for t, *_ in rows if prstate.pr_key((t.get("fields") or {}).get("pr"))
                and (why := prstate.stale(raw_last(objects, t["fields"]["pr"]), now))]
        print(f"restate: oldest PR read {ago(min((r for r in read_at if r), default=None))}" + "".join(late))
    up, activity = from_rex(rows, workers, env)
    in_flight = teammate_waits.live(Path(env["LEDGER_DIR"]).parent)
    for t, *_ in rows:
        w = prstate.has_lead(t) and teammate_waits.current(in_flight, env["LEDGER_DIR"], t["lead"], time.time())
        if w:
            # A lead in a teammate ask sits in one tool call, which Rex reads as hung: it waits, and is not stuck.
            shown, prompt, state = activity.get(t["id"], (None, "", "unknown"))
            state = "working" if state in ("hung", "unknown") else state
            line = teammate_waits.line(w)
            activity[t["id"]] = (f"{pane_line(state)}, {line}" if shown else line, prompt, state)
    print(prstate.board(prs, " ".join(up), rows, board.get("inbox"), activity, human, merging(rows, prs, env)))
    return 0


def merging(rows, prs, env):
    """{task: what cos merge-verified waits on to merge its open PR, as cos queue says it (review_queue.waits)} for
    each open task whose PR a live approval covers: a ledger show of each task with an open PR read, one unread
    left out."""
    import review_queue  # here, since it imports this module
    got = {}
    for t, *_ in rows:
        s = review_queue.matched(prs.get(t["id"]), (t.get("fields") or {}).get("pr"))
        events = review_queue.history(t["id"], env) if s.get("state") == "OPEN" else None
        d = events and review_queue.covering(env["LEDGER_DIR"], t, events)
        if d and (why := review_queue.waits(d, s["sha"], events)):
            got[t["id"]] = why
    return got


def waiting(env):
    """The board's lines for the open asks for the human and the answers not yet delivered to their askers."""
    inbox = effects.read_json(lambda d: isinstance(d, list), "ledger", "inbox", "--all", "--json", env=env)
    if inbox is None:
        return ["ledger inbox read failed: asks for the human not shown"]
    items = sorted((i for i in inbox if isinstance(i, dict) and i.get("status") == "open"), key=lambda i: i.get("n") or 0)
    asks = [i for i in items if i.get("to") == "human"]
    told = [i for i in items if i.get("from") == "human" and str(i.get("key") or "").startswith("decision:")]
    lines = []
    for found, what, tail in ((asks, "ask{} for the human", ""), (told, "answer{} not delivered", " to retry")):
        if found:
            first = found[0]
            age = prstate.ago(time.time() - (prstate.epoch(first.get("at") or "") or time.time()))
            to = f", to {first.get('to')}" if found is told else ""
            lines.append(f"{len(found)} {what.format('' if len(found) == 1 else 's')}, oldest {age}{to}: "
                         f"{prstate.one_line(first.get('text'))}; run: cos queue --next{tail}")
    return lines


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
    status, sep = 0, ""
    for ledger in found:
        if every:
            print(f"{sep}== {Path(ledger).name} ({ledger})")
            sep = "\n"
        status |= show(ledger, objects, live, every)
    if every and not found:
        print(f"no ledgers under {root}")
    if problem:
        print(f"cos board: {problem}", file=sys.stderr)
        status = 1
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
