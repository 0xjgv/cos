"""Ledger, one per ledger directory (key: its name): the durable tick that binds its leads' PRs, hands each open
task's Lead its row and panes, and delivers the alerts its Leads report and its own (bad-data:, vanished:,
human-wait:) to the chief, with the driver and human wait reminders; and the one writer of wakes.jsonl."""
import os
import re
import sys
from datetime import timedelta
from pathlib import Path

import restate

from ..bin.prstate import pr_key
from .lead import check as lead_check, ledger_env, notify, retire as lead_retire
from .objects import NAME, RETENTION, RUN, bind, owner_of, poller_add, send, unbind

sys.path.append(str(Path(__file__).resolve().parents[1] / "bin"))
import effects
import profiles

TICK = timedelta(seconds=max(1, int(os.environ.get("COS_LEDGER_S") or 330)))
WAIT_S = float(os.environ.get("COS_HUMAN_WAIT_S") or effects.WAIT_S)

ledger = restate.VirtualObject("Ledger", idempotency_retention=RETENTION)


def ledger_dirs():
    """Each ledger directory under the state root: a named folder holding events.jsonl."""
    root = profiles.state_root()
    return sorted(str(d) for d in root.iterdir()
                  if d.is_dir() and NAME.fullmatch(d.name) and not d.name.startswith(".")
                  and (d / "events.jsonl").exists()) if root.is_dir() else []


def read_board(folder: str):
    return effects.read_board(dict(os.environ, LEDGER_DIR=folder))


def prune(folder: str, now: float) -> bool:
    effects.prune_log(Path(folder) / "wakes.jsonl", now)
    return True


def append(folder: str, records: list) -> bool:
    return all([effects.append_log(Path(folder) / "wakes.jsonl", record) for record in records])


def workers():
    return effects.live_workers()


def inbox(folder: str, name: str):
    return effects.read_json(lambda d: isinstance(d, list), "ledger", "inbox", "--for", name, "--as", "heartbeat",
                             "--json", env=ledger_env(folder), timeout=20)


def answer(folder: str, n: int) -> bool:
    """Answers an alert's item cleared; an item already answered, closed or gone counts as done."""
    ok, out, err = effects.run("ledger", "answer", str(n), "cleared", "--as", "heartbeat", env=ledger_env(folder),
                               timeout=20)
    return ok or bool(re.search(r"is (answered|closed)|[Uu]nknown", out + err))


def ask_alert(folder: str, text: str, key: str):
    return effects.ask("-", text, "driver", key, env=ledger_env(folder), timeout=20)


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


def leading(board) -> dict:
    """{task: pr_key} for every open task with a PR: the leads this ledger binds."""
    return {t["id"]: url for t in board["tasks"] if isinstance(t, dict) and isinstance(t.get("id"), str)
            and NAME.fullmatch(t["id"]) and t.get("state") not in ("done", "dropped")
            and (url := pr_key((t.get("fields") or {}).get("pr")))}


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
    if await ctx.get("dir", type_hint=str) != folder:
        ctx.set("dir", folder)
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
        board = await ctx.run_typed("board", read_board, RUN, folder)
    except restate.TerminalError:
        board = None
    if board is None:
        return
    name, want = ctx.key(), leading(board)
    bound = await ctx.get("bound", type_hint=dict) or {}
    pushed = await ctx.get("pushed", type_hint=dict) or {}
    for task, url in sorted(bound.items()):
        if want.get(task) != url:
            ctx.object_send(unbind, key=url, arg={"lead": f"{name}/{task}"},
                            idempotency_key=f"unbind:{url}:{name}/{task}:{slot}")
    for task, urls in sorted(pushed.items()):
        for url in urls:
            if want.get(task) != url and bound.get(task) != url:
                ctx.object_send(unbind, key=url, arg={"lead": f"{name}/{task}"},
                                idempotency_key=f"unbind:{url}:{name}/{task}:{slot}")
    for task, url in sorted(want.items()):
        if bound.get(task) != url:
            ctx.object_send(bind, key=url, arg={"lead": f"{name}/{task}"},
                            idempotency_key=f"bind:{url}:{name}/{task}:{slot}")
    if want != bound:
        ctx.set("bound", want)
    if pushed:
        ctx.clear("pushed")
    # Directory history: each PR the ledger ever recorded is read for its state alone until it merges.
    history = await ctx.get("history", type_hint=list) or []
    urls = sorted({k for url in board.get("pr_urls") or () if (k := pr_key(url))} - set(history))
    for url in urls:
        ctx.object_send(poller_add, key=owner_of(url), arg={"key": url, "full": False},
                        idempotency_key=f"add:{url}:{ctx.request().id}")
    if urls:
        ctx.set("history", sorted([*history, *urls]))
    # Each open task's Lead gets its row and panes each tick (Lead.check); a task that left the open ones is retired.
    listed = rows(board)
    found = {r[0]["id"] for r in listed}
    panes = await ctx.run_typed("workers", workers, RUN) if listed else []
    human = await ctx.run_typed("inbox:human", inbox, RUN, folder, "human")
    reports = {k: v for k, v in (await ctx.get("reports", type_hint=dict) or {}).items() if k in found}
    now, own, bad = await ctx.time(), {}, {}
    for t, *_ in listed:
        problem = effects.row_problem(t)
        if problem:
            bad[t["id"]] = problem
            own[f"bad-data:{t['id']}"] = problem
            print(f"cos-heartbeat: {name}: {t['id']}: skipped, bad data: {problem}", file=sys.stderr)

    def held(t):
        r = reports.get(t["id"]) or {}
        return not r.get("resumable", True) or r.get("pr_ended", False)
    vanished = effects.gone_together([r for r in listed if r[0]["id"] not in bad], panes, held) \
        if panes is not None else set()
    own.update({f"vanished:{task}": "" for task in vanished})
    for t, after, _, status in listed:
        if t["id"] in bad:
            continue
        task, lead = t["id"], t.get("lead") or t["id"]
        mine = None if panes is None else [w for w in panes if w["name"] == lead]
        ctx.object_send(lead_check, key=f"{name}/{task}", arg={
            "slot": slot, "dir": folder, "task": t, "wait": {"status": status, "after": after}, "panes": mine,
            "vanished": task in vanished}, idempotency_key=f"check:{name}/{task}:{slot}")
    tasks = await ctx.get("tasks", type_hint=list) or []
    for task in sorted(set(tasks) - found):
        ctx.object_send(lead_retire, key=f"{name}/{task}", arg=None, idempotency_key=f"retire:{name}/{task}:{slot}")
    if tasks != sorted(found):
        ctx.set("tasks", sorted(found))
    if reports != (await ctx.get("reports", type_hint=dict) or {}):
        ctx.set("reports", reports)
    # Alerts go out only from a tick whose Rex and inbox reads worked, as the heartbeat's did.
    if panes is None or human is None:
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


async def deliver(ctx, folder, slot, found, human, now):
    """The heartbeat's deliver(): each alert asked once as a driver item (keyed by its count, so a retried ask
    reuses it) and rung once, to the chief or else as the human's pop-up; a human-wait: alert is the human's
    reminder instead; an alert gone from found has its item answered cleared. Then the driver's items that waited
    WAIT_S, each told once."""
    name = ctx.key()
    before = await ctx.get("alerts", type_hint=dict) or {}
    alerts = dict(before)
    for a in sorted(set(alerts) - set(found)):
        item = alerts[a].get("item")
        if item is None:
            continue
        if isinstance(item, int) and not await ctx.run_typed(f"answer:{item}", answer, RUN, folder, item):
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
        got = await ctx.run_typed(f"ask:alert:{a}#{e['count']}", ask_alert, RUN, folder,
                                  f"{a}: {note}{effects.HINTS.get(a.split(':')[0], '')}", f"alert:{a}#{e['count']}")
        alerts[a] = dict(e, item=got) if got is not None else e
    ring = [a for a in sorted(found) if alerts[a].get("item") is not None and not alerts[a].get("rang")]
    read = await ctx.run_typed("inbox:driver", inbox, RUN, folder, "driver")
    items = read or []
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
        line = f"cos-heartbeat {name}: {effects.alert_line(ring)}" + (f" (ledger inbox {nums})" if nums else "")
        to_human = f"{nobody}: {effects.alert_line(ring)}" + (f"; ledger inbox {nums}" if nums else "")
        if address and await ctx.run_typed(f"chief:ring:{slot}", send, RUN, address, line) or await ctx.run_typed(
                f"popup:ring:{slot}", notify, RUN, folder, to_human):
            alerts.update({a: dict(alerts[a], rang=True) for a in ring})
    if alerts != before:
        ctx.set("alerts", alerts)
    for i, waited in waits:
        n, text = i.get("n"), str(i.get("text"))[:300]
        line = f"cos-heartbeat {name}: #{n} from {i.get('from')} has waited {int(waited // 60)}m in your inbox: {text}"
        if address and await ctx.run_typed(f"chief:driver-wait:{n}", send, RUN, address, line) or await ctx.run_typed(
                f"popup:driver-wait:{n}", notify, RUN, folder, f"{nobody}: #{n} from {i.get('from')} waits: {text}"):
            told = [*told, n]
    # A failed inbox read keeps every mark, so an item already told is not told again once the read comes back.
    kept = told if read is None else [n for n in told if n in {i.get("n") for i in items if isinstance(i, dict)}]
    if kept != (await ctx.get("driver_waits", type_hint=list) or []):
        ctx.set("driver_waits", kept)


@ledger.handler()
async def log(ctx: restate.ObjectContext, arg: dict) -> bool:
    """The one writer of the ledger's wakes.jsonl: a Lead's v1 wake and outcome records, one line each, in order."""
    records = arg.get("records") if isinstance(arg, dict) else None
    if not isinstance(records, list) or not records or not all(record_id(r) for r in records):
        raise restate.TerminalError(f"Ledger.log: {arg!r} is not {{\"records\": [<a v1 wake or outcome>, ...]}}")
    folder = await ctx.get("dir", type_hint=str)
    if not folder:
        raise restate.TerminalError(f"Ledger.log: {ctx.key()!r} was never started")
    return await ctx.run_typed("log", append, RUN, folder, records)


@ledger.handler()
async def report(ctx: restate.ObjectContext, arg: dict) -> None:
    """A Lead's alerts, kept by task with the slot they came in; the next Ledger.tick delivers them."""
    task, alerts, ended = (arg.get(k) for k in ("task", "alerts", "pr_ended")) if isinstance(arg, dict) else (None,) * 3
    resumable = arg.get("resumable", True) if isinstance(arg, dict) else None
    if not isinstance(task, str) or not NAME.fullmatch(task) or not isinstance(alerts, dict) \
            or not all(isinstance(k, str) and isinstance(v, str) for k, v in alerts.items()) or not isinstance(ended, bool) \
            or not isinstance(resumable, bool):
        raise restate.TerminalError(f"Ledger.report: {arg!r} is not {{task, alerts: {{name: note}}, pr_ended, resumable}}")
    if task not in (await ctx.get("tasks", type_hint=list) or []):
        return
    reports = await ctx.get("reports", type_hint=dict) or {}
    entry = {"slot": await ctx.get("slot", type_hint=int), "alerts": alerts, "pr_ended": ended, "resumable": resumable}
    if reports.get(task) != entry:
        ctx.set("reports", {**reports, task: entry})


@ledger.handler()
async def pushed(ctx: restate.ObjectContext, arg: dict) -> None:
    """A lead's push bound a PR (PR.subscribe); the next tick confirms the binding or unbinds it."""
    task = arg.get("task") if isinstance(arg, dict) else None
    url = arg.get("pr") if isinstance(arg, dict) else None
    if not NAME.fullmatch(ctx.key()) or not isinstance(task, str) or not NAME.fullmatch(task) \
            or not isinstance(url, str) or pr_key(url) != url:
        raise restate.TerminalError(f"Ledger.pushed: {arg!r} is not {{\"task\": <task>, \"pr\": <pr_key>}}")
    # Every PR a task's pushes bound is kept, so a second PR between ticks does not orphan the first.
    found = await ctx.get("pushed", type_hint=dict) or {}
    if url not in found.get(task, []):
        ctx.set("pushed", {**found, task: sorted([*found.get(task, []), url])})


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
