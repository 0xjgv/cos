#!/usr/bin/env python3
"""cos board: each open task's line, grouped under needs the human, leads stuck, leads working and quiet, then the PRs
merged or closed in the last 24h, then the open requests.

  cos board [--live] [--all] [--delta]

It reads the ledger (ledger board --all), the leads' panes from Rex (rex-agents status --all, then each lead's own
pane), the teammate asks in flight (waiting.live: a lead in one shows its wait, and a hung pane reads working) and one
admin SQL query to Restate (COS_RESTATE_ADMIN): each task's PR as its PR object last read it (PR.last); the requests,
grouped by owner, come from the ledger alone. No gh call and no write; when Restate or Rex does not answer it prints
only the requests, then one line, and exits 1. --live reads the open tasks' PRs from GitHub instead, and Restate only
for what each PR object derives with, its last read and its head's no-checks wait, and keeps a merged last read over a
later one that is not merged, as the object does (left out, with one line and exit 1, when it does not answer); it
writes nothing either. --all prints every ledger under the state root, one section each; without LEDGER_DIR, plain
and --live read their repo's ledger (flag.repo_ledgers). --delta prints, past the header lines and needs the human
in full, only the rows that changed since this conversation's last --delta read, then the ids no longer open and a count
of the rows left out, and writes its cursor (cursor()), the one write.

The Restate readers cos queue and cos watches share live here too.

Runs under the system python3 (3.9); stdlib only.
"""
import contextlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

import change
import effects
import flag
import identities
import ingress
import keys
import prstate
import waiting as teammate_waits  # board's waiting() is the human's

USAGE = "usage: cos board [--live] [--all] [--delta]"
UNREAD = "\0unread"


def read():
    return ingress.objects("PR", "Branch", "Owner")


def pr_object(objects, url):
    """url's PR object's state as the admin query read it, {} for none."""
    key = keys.change_key(url)
    return (objects.get(("PR", key)) or {}) if key else {}


def raw_last(objects, url):
    """url's PR object's last read as stored, an earlier build's lifecycle-only read (no sha) included, or None."""
    s = pr_object(objects, url).get("last")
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


def cursor(ledger, conv):
    """The file where cos board --delta keeps what conversation conv last read of ledger, or None when conv is no
    conversation."""
    key = identities.owner_hash(conv)
    return Path(ledger) / "board-cursor" / f"{key}.json" if key else None


class Delta:
    """One --delta read of a ledger: a row its cursor holds as it reads now, in the same group, is left out and
    counted; every row the read reaches is kept for the next."""

    def __init__(self, path):
        self.path, self.lines, self.same, self.reached = path, {}, {"task": 0, "request": 0}, set()
        try:
            got = json.loads(path.read_text())
            self.at, self.seen = float(got["at"]), got["lines"]
            time.gmtime(self.at)  # an "at" the count line cannot print (1e308) is no cursor
            if not all(isinstance(v, str) for kv in self.seen.items() for v in kv):
                raise TypeError("lines")
        except (OSError, OverflowError, ValueError, KeyError, TypeError, AttributeError):  # a conversation's first read prints it all
            self.at, self.seen = None, {}

    def keep(self, kind, group, found, always=False):
        """found's (key, line) pairs that print: each new or changed one, every one when always, and a keyless one (an
        ask for the human). Each keyed one is kept for the next read."""
        out = []
        for key, line in found:
            if key is not None:
                name, now = f"{kind}:{key}", f"{group}: {line}"
                self.lines[name] = now
                if not always and self.seen.get(name) == now:
                    self.same[kind] += 1
                    continue
            out.append((key, line))
        return out

    def close(self):
        """After a read with a cursor, the ids it held that are no longer open, of each kind this read reached (not
        a PR that ended, whose line said so), then the count of the rows left out; then the cursor, written in one
        step once the output is out."""
        if self.at is not None:
            since = time.strftime("%H:%MZ", time.gmtime(self.at))
            gone = [name.split(":", 1)[1] for kind in ("task", "request") if kind in self.reached
                    for name, line in self.seen.items() if name.startswith(f"{kind}:") and name not in self.lines
                    and not (kind == "task" and line.startswith("ended: "))]
            if gone:
                print(f"no longer open: {', '.join(gone)}")
            tasks, asked = self.same["task"], self.same["request"]
            print(f"{tasks} task{'s' * (tasks != 1)} and {asked} request{'s' * (asked != 1)} unchanged since {since}")
        try:
            sys.stdout.flush()
        except OSError:  # no one read it (a closed pipe): the next read prints it again
            return
        # A kind this read could not reach keeps its ids, with a line no row prints, so each prints again and one that
        # closed meanwhile is still named.
        self.lines.update({name: line if name.startswith("task:") and line.startswith("ended: ") else UNREAD for name, line in self.seen.items()
                           if name.split(":", 1)[0] not in self.reached and name not in self.lines})
        # shortcut: a conversation's cursor outlives it; prune board-cursor/ by age if the folder grows.
        tmp = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        try:
            self.path.parent.mkdir(exist_ok=True)
            tmp.write_text(json.dumps({"at": time.time(), "lines": self.lines}))
            os.replace(tmp, self.path)
        except OSError as exc:
            with contextlib.suppress(OSError):
                tmp.unlink()
            print(f"cos board: --delta cursor not written: {exc}", file=sys.stderr)


def requests_lines(board, width, delta=None):
    """The open requests on board (ledger board --json, --all or not), grouped by owner: an owner line, then a line
    per request, each at most width columns (a request's title, and a held one's when after it, is cut, never its
    id). [] when none is open. delta, a --delta read, leaves out each request it holds unchanged, and an owner with
    none left."""
    groups, lines = {}, []
    if delta and isinstance(board.get("requests"), list):
        delta.reached.add("request")
    for r in board.get("requests") or []:
        if r["status"] not in ("done", "dropped"):
            groups.setdefault(", ".join(r["owner"]) or "-", []).append(r)
    for owner, found in sorted(groups.items()):
        rows = []
        for r in found:
            head = f"  {r['id']} {r['status']} "
            text = prstate.one_line(r["title"]) + (f"  when {r['when']}" if r["status"] == "held" else "")
            rows.append((r["id"], (head + cut(text, width - len(head))).rstrip()))
        rows = delta.keep("request", owner, rows) if delta else rows
        if rows:
            lines += [cut(owner + ":", width)] + [line for _, line in rows]
    return lines


def show(ledger, objects, live, one_line, conv=None):
    """One ledger's board, then its open requests; objects is the Restate read (None when it failed: then only --live
    prints the tasks). conv, for --delta, is the conversation whose cursor it reads and writes."""
    env = dict(os.environ, LEDGER_DIR=ledger)
    board = effects.read_board(env)
    if board is None:
        print("cos board: ledger read failed", file=sys.stderr)
        return 1
    delta = Delta(cursor(ledger, conv)) if conv else None
    status = show_tasks(board, env, objects, live, one_line, delta) if live or objects is not None else 1
    # Cut to the human's terminal only: a cut title loses the ask, and a chief may run on a terminal (agy does).
    human = sys.stdout.isatty() and os.environ.get("COS_ROLE") != "chief"
    asked = requests_lines(board, shutil.get_terminal_size().columns - 2 if human else sys.maxsize, delta)
    if asked:
        print("\n".join(["requests:"] + ["  " + line for line in asked]))
    if delta:
        delta.close()
    return status


def show_tasks(board, env, objects, live, one_line, delta=None):
    """The board but its requests: the open tasks' groups and what changed; 1 when Rex does not answer."""
    # Every task's PR as Restate last read it: the open ones, and those of ended tasks for the last 24h.
    prs = reads(objects or {}, board["tasks"])
    rows = effects.open_rows(board, prs)
    pending = "\n" + prstate.inbox_line(board["inbox"]) if board.get("inbox") else ""
    human = waiting(env) if board.get("inbox") else []
    if one_line and not rows:
        if delta:
            delta.reached.add("task")
        print("no open tasks" + pending + "".join(["\nneeds the human:"] * bool(human) + ["\n  " + h for h in human]))
        return 0
    workers = effects.live_workers(env)
    if workers is None:
        print("cos board: Rex read failed", file=sys.stderr)
        return 1
    if live:
        urls = [(t, (t.get("fields") or {}).get("pr")) for t, *_ in rows if (t.get("fields") or {}).get("pr")]
        priors = {u: prstate.object_prior(pr_object(objects or {}, u)) for _, u in urls}
        read, now = change.read([u for _, u in urls], priors) if urls else {}, prstate.now_iso()
        for t, url in urls:
            s = read.get(url)
            if s is None:
                prs[t["id"]] = {"url": url, "task_url": url, "read_failed": True}
                continue
            kept = raw_last(objects or {}, url)
            # Its object's merged read stays, an earlier build's lifecycle-only one (no sha) included, with its read_at.
            prs[t["id"]] = task_read(kept, t, url, kept.get("read_at")) if prstate.superseded(kept, s) \
                else task_read(s, t, url, now)
        print("live: PRs from GitHub, read now")
    else:
        read_at = [prstate.epoch(prs[t["id"]].get("read_at") or "") for t, *_ in rows if t["id"] in prs]
        now = time.time()
        late = [f"; {t['id']} {why}" for t, *_ in rows if keys.change_key((t.get("fields") or {}).get("pr"))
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
    header, groups, recent = prstate.board_rows(prs, " ".join(up), rows, board.get("inbox"), activity, human)
    if delta:
        delta.reached.add("task")
        groups = {name: delta.keep("task", name, found, always=name == "needs the human")
                  for name, found in groups.items()}
        recent = delta.keep("task", "ended", recent)
    print(prstate.render(header, groups, recent))
    return 0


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
    if sorted(set(argv)) != sorted(argv) or any(a not in ("--live", "--all", "--delta") for a in argv):
        print(USAGE, file=sys.stderr)
        return 2
    live, every = "--live" in argv, "--all" in argv
    conv = identities.current() if "--delta" in argv else None
    mine = os.environ.get("LEDGER_DIR")
    root, dirs = effects.ledgers() if every or not mine else (None, [])
    found = dirs if every else [mine] if mine else [] if "--delta" in argv else flag.repo_ledgers(os.getcwd()) or []
    if not every and len(found) != 1:
        why = "--delta writes its cursor there" if "--delta" in argv else \
            "not exactly one ledger's chief works in this repo"
        print(f"cos board: LEDGER_DIR is not set and {why}; set it to one in {root} "
              f"({', '.join(Path(d).name for d in dirs) or 'none'}), or pass --all", file=sys.stderr)
        return 2
    # Two harnesses' ids (a session that inherited another's) name no one conversation: it could read another's cursor.
    ids = [k for k in identities.ID_ENV if os.environ.get(k)]
    if conv is not None and (len(ids) != 1 or not identities.conversation(conv)):
        print(f"cos board: --delta: no single conversation id in this shell ({', '.join(identities.ID_ENV)}): the "
              "full board, and no cursor written", file=sys.stderr)
        conv = None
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
        status |= show(ledger, objects, live, every, conv)
    if every and not found:
        print(f"no ledgers under {root}")
    if problem:
        print(f"cos board: {problem}", file=sys.stderr)
        status = 1
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
