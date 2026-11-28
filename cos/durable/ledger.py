"""Ledger, one per ledger directory (key: its name): the one writer of its events.jsonl and wakes.jsonl, and the
durable tick that pins each open task's PR to the conversation its conv field names, hands that conversation's Owner
the row and panes, and delivers the alerts its Owners report and its own (bad-data:, vanished:, human-wait:, a
launch's no-worker: and owner:) to the chief, with the driver and human wait reminders.

The ledger CLI sends each verb here: a write to append, which runs it and appends the events it staged, a read to the
shared handler named after it. view holds the head and the tasks of model.fold of the log, for task (a push's PR
reads it) and readers of Restate state."""
import os
import re
import sys
from datetime import timedelta
from pathlib import Path

import restate

from ..bin.identities import conversation, owner_hash
from ..bin.prstate import pr_key
from ..ledger import cli as verbs, model
from ..ledger.store import Corrupt, Store
from .objects import NAME, RETENTION, RUN, bind, login_of, poller_add, send, unbind
from .owner import check as owner_check, notify, retire as owner_retire

sys.path.append(str(Path(__file__).resolve().parents[1] / "bin"))
import effects
import profiles

TICK = timedelta(seconds=max(1, int(os.environ.get("COS_LEDGER_S") or 330)))
WAIT_S = float(os.environ.get("COS_HUMAN_WAIT_S") or effects.WAIT_S)
LAUNCH_S = float(os.environ.get("COS_LAUNCH_S") or effects.minutes("COS_LAUNCH_MIN", 10))

ledger = restate.VirtualObject("Ledger", idempotency_retention=RETENTION)


def ledger_dirs():
    """Each ledger directory under the state root: a named folder holding events.jsonl."""
    root = profiles.state_root()
    return sorted(str(d) for d in root.iterdir()
                  if d.is_dir() and NAME.fullmatch(d.name) and not d.name.startswith(".")
                  and (d / "events.jsonl").exists()) if root.is_dir() else []


def prune(folder: str, now: float) -> bool:
    effects.prune_log(Path(folder) / "wakes.jsonl", now)
    return True


def append_wakes(folder: str, records: list) -> bool:
    return all([effects.append_log(Path(folder) / "wakes.jsonl", record) for record in records])


def workers(machine=None):
    return effects.act(machine, "workers")


def machines_of(tasks: list) -> dict:
    """{task: the machine its agent runs on}: None here, else its name."""
    return {t["id"]: effects.machine_of(t.get("fields") or {}) for t in tasks}


async def home(ctx) -> str:
    """The ledger's directory: the one Ledger.start recorded, else <state root>/<key>."""
    if not verbs.LEDGER.fullmatch(ctx.key()):
        raise restate.TerminalError(f"Ledger: {ctx.key()!r} is not a ledger name")
    return await ctx.get("dir", type_hint=str) or str(profiles.state_root() / ctx.key())


def view_of(events) -> dict:
    """The part of model.fold Restate keeps: the head and the tasks. Readers that want more fold the log."""
    s = model.fold(events)
    return {"head": s.head, "tasks": s.tasks}


def commit(folder: str, staged: list) -> dict:
    return view_of(Store(folder).commit(staged))


def imported(folder: str) -> dict:
    try:
        events = Store(folder).read()[0]
    except Corrupt as exc:
        return {"error": "corrupt_log", "message": f"{folder}/events.jsonl: {exc}"}
    view = view_of(events)
    return {"view": view, "data": {"ledger": Path(folder).name, "head": view["head"]},
            "text": f"imported {Path(folder).name}: head {view['head']}"}


def read(folder: str, argv: list):
    """A read verb's data, run in place by the tick, or None when the ledger refuses it."""
    return verbs.run(folder, argv, "heartbeat").get("data")


def parse(arg, allowed):
    argv, actor = (arg.get("argv"), arg.get("actor")) if isinstance(arg, dict) else (None, None)
    if not isinstance(argv, list) or not argv or not all(isinstance(a, str) for a in argv) or argv[0] not in allowed \
            or not isinstance(actor, str):
        raise restate.TerminalError(f"Ledger: {arg!r} is not {{\"argv\": [<{' or '.join(allowed)}>, ...], "
                                    '"actor": <name>}')
    return argv, actor


async def verb(ctx, label, argv, actor="heartbeat"):
    """Run one write verb as the ledger's one writer. The verb runs in one journaled step and its staged events are
    appended in a second, which writes only what the log lacks, so a replay after a crash writes nothing twice."""
    folder = await home(ctx)
    out = await ctx.run_typed(label, verbs.run, RUN, folder, argv, actor)
    staged = out.pop("events", None)
    if staged:
        ctx.set("view", await ctx.run_typed(f"append:{staged[0]['seq']}", commit, RUN, folder, staged))
    return out


async def attempt(ctx, label, argv):
    """verb, or {"error": "failed"} once its steps failed every retry (an unwritable log), so the tick goes on."""
    try:
        return await verb(ctx, label, argv)
    except restate.TerminalError as exc:
        print(f"cos: {ctx.key()}: ledger {argv[0]} failed: {exc}", file=sys.stderr)
        return {"error": "failed", "message": str(exc)}


async def shared(ctx, name, arg):
    argv, actor = parse(arg, (name,))
    out = await ctx.run_typed(name, verbs.run, RUN, await home(ctx), argv, actor)
    out.pop("events", None)
    return out


def chief(folder: str) -> list:
    return list(effects.chief_address(folder, timeout=60))


def record_id(r):
    """A v1 wakes.jsonl record's wake id (a wake's id, an outcome's wake), or None for anything else."""
    ident = r.get("id" if r.get("kind") == "wake" else "wake") if isinstance(r, dict) and r.get("v") == 1 \
        and r.get("kind") in ("wake", "outcome") else None
    return ident if isinstance(ident, str) and ident else None


def rows(board) -> list:
    """effects.open_rows of each open task with a name: [row, after, wait_for, wait status]."""
    tasks = [t for t in board["tasks"] if isinstance(t, dict) and isinstance(t.get("fields") or {}, dict)]
    return [r for r in effects.open_rows(dict(board, tasks=tasks))
            if isinstance(r[0].get("id"), str) and NAME.fullmatch(r[0]["id"])]


async def schedule(ctx, slot, now, delay):
    handle = ctx.object_send(tick, key=ctx.key(), arg={"slot": slot}, send_delay=delay or None,
                             idempotency_key=f"ltick:{ctx.key()}:{slot}")
    ctx.set("slot", slot)
    ctx.set("due", now + delay.total_seconds())
    ctx.set("next_id", await handle.invocation_id())


@ledger.handler()
async def start(ctx: restate.ObjectContext, arg: dict) -> None:
    folder = arg.get("dir") if isinstance(arg, dict) else None
    if not NAME.fullmatch(ctx.key()) or not isinstance(folder, str) or not os.path.isabs(folder) \
            or os.path.basename(folder) != ctx.key():
        raise restate.TerminalError(f"Ledger.start: {ctx.key()!r} is not a ledger name, or {arg!r} is not "
                                    '{"dir": <its absolute path>}')
    current = await home(ctx)
    if os.path.realpath(current) != os.path.realpath(folder):
        head = (await ctx.get("view", type_hint=dict) or {}).get("head")
        if head:
            raise restate.TerminalError(f"Ledger.start: {ctx.key()} holds {head} events in {current}; "
                                        f"refusing to move it to {folder}")
        ctx.set("dir", folder)
    elif await ctx.get("dir", type_hint=str) != folder:
        ctx.set("dir", folder)
    if "view" not in await ctx.state_keys():
        out = await ctx.run_typed("import", imported, RUN, folder)
        if "view" in out:
            ctx.set("view", out["view"])
    due, now = await ctx.get("due", type_hint=float), await ctx.time()
    if due is None or now > due + TICK.total_seconds():
        await schedule(ctx, (await ctx.get("slot", type_hint=int) or 0) + 1, now, timedelta())


@ledger.handler()
async def tick(ctx: restate.ObjectContext, arg: dict) -> None:
    slot = arg.get("slot") if isinstance(arg, dict) else None
    if await ctx.get("due", type_hint=float) is None or slot != await ctx.get("slot", type_hint=int):
        return
    # The next tick is scheduled first, so a tick that fails below still has a successor.
    await schedule(ctx, slot + 1, await ctx.time(), TICK)
    folder = await ctx.get("dir", type_hint=str)
    # wakes.jsonl is pruned each tick, an idle ledger's included.
    await ctx.run_typed("prune", prune, RUN, folder, await ctx.time())
    try:
        board = await ctx.run_typed("board", read, RUN, folder, ["board", "--all"])
    except restate.TerminalError:
        board = None
    if board is None:
        return
    name = ctx.key()
    listed = rows(board)
    now, own, bad = await ctx.time(), {}, {}
    for t, *_ in listed:
        problem = effects.row_problem(t)
        if problem:
            bad[t["id"]] = problem
            own[f"bad-data:{t['id']}"] = problem
            print(f"cos: {name}: {t['id']}: skipped, bad data: {problem}", file=sys.stderr)
    # rex-agents status --all once per machine the tasks run on: a machine whose read failed, or that cannot be
    # reached, has its tasks' panes unknown (None), and it holds none of the others.
    machines = await ctx.run_typed("machines", machines_of, RUN, [t for t, *_ in listed]) if listed else {}
    reads = {}
    for m in sorted({m or "" for m in machines.values()}):
        reads[m] = await ctx.run_typed(f"workers:{m or 'here'}", workers, RUN, m or None)

    def panes_of(task):
        return reads[machines[task] or ""]
    owners = convs([r for r in listed if r[0]["id"] not in bad], panes_of, now, own)
    want = {t["id"]: {"pr": url, "conv": owners[t["id"]]} for t, *_ in listed
            if t["id"] in owners and (url := pr_key((t.get("fields") or {}).get("pr")))}
    bound = await ctx.get("bound", type_hint=dict) or {}
    for task, b in sorted(bound.items()):
        if want.get(task) != b:
            ctx.object_send(unbind, key=b["pr"], arg={"conv": b["conv"], "task": {"ledger": name, "id": task}},
                            idempotency_key=f"unbind:{b['pr']}:{name}/{task}:{slot}")
    for task, w in sorted(want.items()):
        if bound.get(task) != w:
            ctx.object_send(bind, key=w["pr"], arg={"conv": w["conv"], "task": {"ledger": name, "id": task}},
                            idempotency_key=f"bind:{w['pr']}:{name}/{task}:{slot}")
    if want != bound:
        ctx.set("bound", want)
    # Directory history: each PR the ledger ever recorded is read for its state alone until it merges.
    history = await ctx.get("history", type_hint=list) or []
    urls = sorted({k for url in board.get("pr_urls") or () if (k := pr_key(url))} - set(history))
    for url in urls:
        ctx.object_send(poller_add, key=login_of(url), arg={"key": url, "full": False},
                        idempotency_key=f"add:{url}:{ctx.request().id}")
    if urls:
        ctx.set("history", sorted([*history, *urls]))
    human = await ctx.run_typed("inbox:human", read, RUN, folder, ["inbox", "--for", "human"])
    # A report is kept while the conversation that sent it still holds its task.
    reports = {k: v for k, v in (await ctx.get("reports", type_hint=dict) or {}).items()
               if k in owners and v.get("owner") in (None, owners[k])}

    def held(t):
        r = reports.get(t["id"]) or {}
        return not r.get("resumable", True) or r.get("pr_ended", False)
    # The vanished guard is per machine: one machine's bad read holds only its own agents' resumes.
    vanished = set()
    for m, panes in reads.items():
        if panes is not None:
            vanished |= effects.gone_together([r for r in listed if r[0]["id"] in owners
                                               and (machines[r[0]["id"]] or "") == m], panes, held)
    own.update({f"vanished:{task}": "" for task in vanished})
    for t, after, _, status in listed:
        if t["id"] not in owners:
            continue
        task, lead, panes = t["id"], t.get("lead") or t["id"], panes_of(t["id"])
        mine = None if panes is None else [w for w in panes if w["name"] == lead]
        t = dict(t, fields=dict(t.get("fields") or {}, conv=owners[task]))
        ctx.object_send(owner_check, key=owners[task], arg={
            "slot": slot, "dir": folder, "task": t, "wait": {"status": status, "after": after}, "panes": mine,
            "machine": machines[task], "vanished": task in vanished}, idempotency_key=f"check:{name}/{task}:{slot}")
    tasks = await ctx.get("tasks", type_hint=dict) or {}
    for task, conv in sorted(tasks.items()):
        if owners.get(task) != conv:
            ctx.object_send(owner_retire, key=conv, arg={"task": {"ledger": name, "id": task}},
                            idempotency_key=f"retire:{name}/{task}:{conv}:{slot}")
    if tasks != owners:
        ctx.set("tasks", owners)
    if reports != (await ctx.get("reports", type_hint=dict) or {}):
        ctx.set("reports", reports)
    # Alerts go out only from a tick whose inbox read worked. A machine whose read failed holds nothing: its
    # Owners keep their tick alerts.
    if human is None:
        return
    for i in human:
        if not isinstance(i, dict) or i.get("status") != "open" or i.get("to") != "human":
            continue
        try:
            if effects.since(i.get("at"), now) >= WAIT_S:
                own[f"human-wait:#{i.get('n')}"] = ""
        except ValueError as exc:
            own[f"bad-data:#{i.get('n')}"] = str(exc)
    alerts = dict(own)
    for r in reports.values():
        alerts.update(r["alerts"])
    await deliver(ctx, folder, slot, alerts, human, now)


def convs(listed, panes_of, now, own):
    """{task: the conversation that works it} for each open task Owners act on. A task with no conv is launching
    until its agent's SessionStart hook (or cos own) sets one: owner: when no conversation can be its (no owner, a
    pane of another conversation), no-worker: once an active one has had none for COS_LAUNCH_MIN. A conv cleared by
    hand stays cleared. A conversation named by two tasks works the first; the second raises owner:."""
    found = {}
    for t, *_ in listed:
        task, f = t["id"], t.get("fields") or {}
        conv = f.get("conv") if conversation(f.get("conv")) else ""
        if conv and conv not in found.values():
            found[task] = conv
            continue
        panes = panes_of(task)
        named, mine = effects.lead_panes(t, panes or [])
        if conv or not owner_hash(f.get("owner") or "") or panes and (len(mine) > 1 or named and not mine):
            own[f"owner:{task}"] = ""
        elif t.get("state") in ("active", "review", "blocked"):
            try:
                if effects.since(t.get("updated"), now) >= LAUNCH_S:
                    own[f"no-worker:{task}"] = ""
            except ValueError:
                own[f"no-worker:{task}"] = ""
    return found


async def deliver(ctx, folder, slot, found, human, now):
    """Each alert asked once as a driver item (keyed by its count, so a retried ask reuses it) and rung once, to
    the chief or else as the human's pop-up; a human-wait: alert is the human's reminder instead; an alert gone
    from found has its item answered cleared. Then the driver's items that waited WAIT_S, each told once."""
    name = ctx.key()
    before = await ctx.get("alerts", type_hint=dict) or {}
    alerts = dict(before)
    for a in sorted(set(alerts) - set(found)):
        item = alerts[a].get("item")
        if item is None:
            continue
        # An item already answered, closed or gone counts as cleared.
        if isinstance(item, int) and (await attempt(ctx, f"answer:{item}", ["answer", str(item), "cleared"])).get(
                "error") not in (None, "item_closed", "unknown_item"):
            continue
        alerts[a] = {"count": alerts[a]["count"]}
    for a in sorted(found):
        e = alerts.get(a) or {"count": 0}
        if e.get("item") not in (None, "?"):
            continue
        n = int(a[len("human-wait:#"):]) if re.fullmatch(r"human-wait:#\d+", a) else None
        text = next((i.get("text") for i in human if isinstance(i, dict) and i.get("n") == n), None)
        if n is not None and text not in (None, False) and await ctx.run_typed(
                f"popup:human-wait:{n}", notify, RUN, folder, f"#{n} waits on you: {text}"):
            alerts[a] = {"count": e["count"], "item": "-", "rang": True}
            continue
        if e.get("item") is None:
            e = {"count": e["count"] + 1, "item": "?", "rang": False}
        note = f"{found[a]}; " if found[a] else ""
        asked = await attempt(ctx, f"ask:alert:{a}#{e['count']}", [
            "ask", "-", f"{a}: {note}{effects.HINTS.get(a.split(':')[0], '')}", "--to", "driver",
            "--key", effects.item_key(f"alert:{a}#{e['count']}")])
        alerts[a] = dict(e, item=asked["data"]["seq"]) if "data" in asked else e
    ring = [a for a in sorted(found) if alerts[a].get("item") is not None and not alerts[a].get("rang")]
    found_driver = await ctx.run_typed("inbox:driver", read, RUN, folder, ["inbox", "--for", "driver"])
    items = found_driver or []
    told = await ctx.get("driver_waits", type_hint=list) or []
    waits = []
    for i in items:
        try:
            waited = effects.since(i.get("at"), now)
        except (ValueError, AttributeError):
            continue
        if i.get("status") == "open" and i.get("to") == "driver" and i.get("from") != "heartbeat" \
                and waited >= WAIT_S and i.get("n") not in told:
            waits.append((i, waited))
    live, address = await ctx.run_typed("chief", chief, RUN, folder) if ring or waits else (False, None)
    nobody = "the chief has no Reason address" if live else "no chief is live"
    if ring:
        nums = " ".join(f"#{alerts[a]['item']}" for a in ring if isinstance(alerts[a]["item"], int))
        line = f"cos {name}: {effects.alert_line(ring)}" + (f" (ledger inbox {nums})" if nums else "")
        to_human = f"{nobody}: {effects.alert_line(ring)}" + (f"; ledger inbox {nums}" if nums else "")
        if address and await ctx.run_typed(f"chief:ring:{slot}", send, RUN, address, line) or await ctx.run_typed(
                f"popup:ring:{slot}", notify, RUN, folder, to_human):
            alerts.update({a: dict(alerts[a], rang=True) for a in ring})
    if alerts != before:
        ctx.set("alerts", alerts)
    for i, waited in waits:
        n, text = i.get("n"), str(i.get("text"))[:300]
        line = f"cos {name}: #{n} from {i.get('from')} has waited {int(waited // 60)}m in your inbox: {text}"
        if address and await ctx.run_typed(f"chief:driver-wait:{n}", send, RUN, address, line) or await ctx.run_typed(
                f"popup:driver-wait:{n}", notify, RUN, folder, f"{nobody}: #{n} from {i.get('from')} waits: {text}"):
            told = [*told, n]
    # A failed inbox read keeps every mark, so an item already told is not told again once the read comes back.
    kept = told if found_driver is None else [n for n in told if n in {i.get("n") for i in items if isinstance(i, dict)}]
    if kept != (await ctx.get("driver_waits", type_hint=list) or []):
        ctx.set("driver_waits", kept)


@ledger.handler()
async def log(ctx: restate.ObjectContext, arg: dict) -> bool:
    """The one writer of the ledger's wakes.jsonl: an Owner's v1 wake and outcome records, one line each, in order."""
    records = arg.get("records") if isinstance(arg, dict) else None
    if not isinstance(records, list) or not records or not all(record_id(r) for r in records):
        raise restate.TerminalError(f"Ledger.log: {arg!r} is not {{\"records\": [<a v1 wake or outcome>, ...]}}")
    folder = await ctx.get("dir", type_hint=str)
    if not folder:
        raise restate.TerminalError(f"Ledger.log: {ctx.key()!r} was never started")
    return await ctx.run_typed("log", append_wakes, RUN, folder, records)


@ledger.handler()
async def report(ctx: restate.ObjectContext, arg: dict) -> None:
    """An Owner's alerts, kept by task with the slot they came in; the next Ledger.tick delivers them."""
    task, alerts, ended, who = (arg.get(k) for k in ("task", "alerts", "pr_ended", "owner")) \
        if isinstance(arg, dict) else (None,) * 4
    resumable = arg.get("resumable", True) if isinstance(arg, dict) else None
    if not isinstance(task, str) or not NAME.fullmatch(task) or not isinstance(alerts, dict) \
            or not all(isinstance(k, str) and isinstance(v, str) for k, v in alerts.items()) or not isinstance(ended, bool) \
            or not isinstance(resumable, bool) or not conversation(who):
        raise restate.TerminalError(f"Ledger.report: {arg!r} is not {{task, owner, alerts: {{name: note}}, pr_ended, "
                                    "resumable}")
    # An Owner its task no longer names reports nothing.
    if (await ctx.get("tasks", type_hint=dict) or {}).get(task) != who:
        return
    reports = await ctx.get("reports", type_hint=dict) or {}
    entry = {"slot": await ctx.get("slot", type_hint=int), "owner": who, "alerts": alerts, "pr_ended": ended,
             "resumable": resumable}
    if reports.get(task) != entry:
        ctx.set("reports", {**reports, task: entry})


@ledger.handler(name="task", kind="shared")
async def task_row(ctx: restate.ObjectSharedContext, arg: dict):
    """A task's row as view holds it, or None: what PR.subscribe reads to pin a push that names its task."""
    tid = arg.get("id") if isinstance(arg, dict) else None
    if not verbs.LEDGER.fullmatch(ctx.key()) or not isinstance(tid, str) or not NAME.fullmatch(tid):
        raise restate.TerminalError(f"Ledger.task: {ctx.key()!r} is not a ledger name, or {arg!r} is not "
                                    '{"id": <task>}')
    return ((await ctx.get("view", type_hint=dict) or {}).get("tasks") or {}).get(tid)


@ledger.handler()
async def append(ctx: restate.ObjectContext, arg: dict) -> dict:
    """A write verb from the ledger CLI: {"argv": [...], "actor"}; its {"data", "text"} or {"error", "message"}."""
    argv, actor = parse(arg, verbs.WRITES)
    return await verb(ctx, argv[0], argv, actor)


@ledger.handler(kind="shared")
async def board(ctx: restate.ObjectSharedContext, arg: dict) -> dict:
    return await shared(ctx, "board", arg)


@ledger.handler(kind="shared")
async def show(ctx: restate.ObjectSharedContext, arg: dict) -> dict:
    return await shared(ctx, "show", arg)


@ledger.handler(kind="shared")
async def stats(ctx: restate.ObjectSharedContext, arg: dict) -> dict:
    return await shared(ctx, "stats", arg)


@ledger.handler(kind="shared")
async def recall(ctx: restate.ObjectSharedContext, arg: dict) -> dict:
    return await shared(ctx, "recall", arg)


@ledger.handler(kind="shared")
async def inbox(ctx: restate.ObjectSharedContext, arg: dict) -> dict:
    """An inbox read that marks nothing seen: for another name, --all, or the SessionStart hook."""
    return await shared(ctx, "inbox", arg)


@ledger.handler(name="import")
async def import_(ctx: restate.ObjectContext) -> dict:
    """Fold the log, as copied onto this host, into view."""
    out = await ctx.run_typed("import", imported, RUN, await home(ctx))
    if "view" in out:
        ctx.set("view", out.pop("view"))
    return out


@ledger.handler()
async def stop(ctx: restate.ObjectContext) -> None:
    next_id = await ctx.get("next_id", type_hint=str)
    if next_id:
        ctx.cancel_invocation(next_id)
    ctx.clear("due")
    ctx.clear("next_id")


@ledger.handler(name="get", kind="shared")
async def get(ctx: restate.ObjectSharedContext) -> dict:
    return {name: await ctx.get(name) for name in await ctx.state_keys()}
