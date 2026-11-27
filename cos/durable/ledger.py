import os
import sys
from datetime import timedelta
from pathlib import Path

import restate

from ..bin.prstate import pr_key
from .lead import check as lead_check, retire as lead_retire
from .objects import NAME, RETENTION, RUN, bind, owner_of, poller_add, unbind

sys.path.append(str(Path(__file__).resolve().parents[1] / "bin"))
import effects
import profiles

TICK = timedelta(seconds=max(1, int(os.environ.get("COS_LEDGER_S") or 330)))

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


def record_id(r):
    """A v1 wakes.jsonl record's wake id (a wake's id, an outcome's wake), or None for anything else."""
    ident = r.get("id" if r.get("kind") == "wake" else "wake") if isinstance(r, dict) and r.get("v") == 1 \
        and r.get("kind") in ("wake", "outcome") else None
    return ident if isinstance(ident, str) and ident else None


def rows(board) -> dict:
    """{task: (row, its wait)} for each open task with a name, its wait state from effects.open_rows."""
    tasks = [t for t in board["tasks"] if isinstance(t, dict) and isinstance(t.get("fields") or {}, dict)]
    return {t["id"]: (t, {"status": status, "after": after})
            for t, after, _, status in effects.open_rows(dict(board, tasks=tasks))
            if isinstance(t.get("id"), str) and NAME.fullmatch(t["id"])}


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
    # Each open task's Lead gets its row each tick (Lead.check); a task that left the open ones is retired.
    found = rows(board)
    for task, (row, wait) in sorted(found.items()):
        ctx.object_send(lead_check, key=f"{name}/{task}", arg={"slot": slot, "dir": folder, "task": row, "wait": wait},
                        idempotency_key=f"check:{name}/{task}:{slot}")
    tasks = await ctx.get("tasks", type_hint=list) or []
    for task in sorted(set(tasks) - set(found)):
        ctx.object_send(lead_retire, key=f"{name}/{task}", arg=None, idempotency_key=f"retire:{name}/{task}:{slot}")
    if tasks != sorted(found):
        ctx.set("tasks", sorted(found))
    reports = await ctx.get("reports", type_hint=dict) or {}
    if set(reports) - set(found):
        ctx.set("reports", {k: v for k, v in reports.items() if k in found})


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
    """A Lead's PR alerts, kept by task with the slot they came in; Ledger.tick delivers them (P3)."""
    task, alerts, ended = (arg.get(k) for k in ("task", "alerts", "pr_ended")) if isinstance(arg, dict) else (None,) * 3
    if not isinstance(task, str) or not NAME.fullmatch(task) or not isinstance(alerts, dict) \
            or not all(isinstance(k, str) and isinstance(v, str) for k, v in alerts.items()) or not isinstance(ended, bool):
        raise restate.TerminalError(f"Ledger.report: {arg!r} is not {{task, alerts: {{name: note}}, pr_ended}}")
    if task not in (await ctx.get("tasks", type_hint=list) or []):
        return
    reports = await ctx.get("reports", type_hint=dict) or {}
    entry = {"slot": await ctx.get("slot", type_hint=int), "alerts": alerts, "pr_ended": ended}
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
