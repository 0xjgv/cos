import os
import sys
from datetime import timedelta
from pathlib import Path

import restate

from ..bin import prstate
from ..bin.prstate import pr_key
from .objects import BRANCH_KEY, branch, decline, observe, owner_of, poller, poller_add, poller_remove, pr, subscribe

sys.path.append(str(Path(__file__).resolve().parents[1] / "bin"))
import effects
import heartbeat
from watches import find_pr

POLL = timedelta(seconds=max(1, int(os.environ.get("COS_POLL_S") or 330)))
HOT = min(POLL, timedelta(seconds=max(1, int(os.environ.get("COS_POLL_HOT_S") or 60))))
FRESH_S = 30 * 60
RETRY = restate.RunOptions(max_attempts=3, max_duration=timedelta(minutes=5), initial_retry_interval=timedelta(seconds=1))


def read(keys) -> dict:
    got = prstate.states(keys)
    if any(pr_key(k) == k for k in keys) and all(got[k] is None for k in keys):
        raise RuntimeError(f"no PR read of {len(keys)}")
    return got


def hot(s, now):
    return s["state"] == "OPEN" and (prstate.pending(s) or now - (prstate.epoch(s.get("committed_at")) or 0) < FRESH_S)


def tracked() -> list:
    urls = set()
    for ledger in heartbeat.ledgers()[1]:
        board = effects.read_board(dict(os.environ, LEDGER_DIR=ledger))
        if board is None:
            raise RuntimeError(f"{ledger}: ledger board failed")
        urls.update(pr_key((t.get("fields") or {}).get("pr")) for t in board["tasks"]
                    if t.get("state") not in ("done", "dropped") and (t.get("fields") or {}).get("kind") != "solo")
    return sorted(urls - {None})


def schedule(ctx, slot, now, delay):
    ctx.set("slot", slot)
    ctx.set("due", now + delay.total_seconds())
    ctx.object_send(tick, key=ctx.key(), arg={"slot": slot}, send_delay=delay or None,
                    idempotency_key=f"tick:{ctx.key()}:{slot}")


async def begin(ctx):
    due, now = await ctx.get("due", type_hint=float), await ctx.time()
    if due is None or now > due + POLL.total_seconds():
        schedule(ctx, (await ctx.get("slot", type_hint=int) or 0) + 1, now, timedelta())


@poller.handler()
async def start(ctx: restate.ObjectContext) -> None:
    await begin(ctx)


@poller.handler()
async def tick(ctx: restate.ObjectContext, arg: dict) -> None:
    slot = arg.get("slot") if isinstance(arg, dict) else None
    if await ctx.get("due", type_hint=float) is None or slot != await ctx.get("slot", type_hint=int):
        return
    keys = await ctx.get("keys", type_hint=list) or []
    if not keys:
        ctx.clear("due")
        return
    owner = ctx.key()
    try:
        got = await ctx.run_typed("read", read, RETRY, keys)
    except restate.TerminalError:
        got = {}
    try:
        mine = set(await ctx.run_typed("tracked", tracked, RETRY)) if got else set()
    except restate.TerminalError:
        mine = set(keys)
    prs = [got[k] for k in keys if pr_key(k) == k and got.get(k)]
    for key in keys:
        s = got.get(key)
        if pr_key(key) == key:
            if s:
                ctx.object_send(observe, key=key, arg={"s": s, "cycle": f"{owner}:{slot}", "tracked": key in mine},
                                idempotency_key=f"observe:{key}:{owner}:{slot}")
            continue
        m = prstate.TREE.search(key)
        if not m or not s and not any(p.get("branch") == m[3] for p in prs):
            continue
        repo = f"{m[1]}/{m[2]}".lower()
        name = f"{repo} {m[3]}"
        subs = (await ctx.object_call(branch_get, key=name, arg=None)).get("subscribers") or []
        pushes = [x["push"] for x in subs if x.get("push")]
        sha = max(pushes, key=lambda p: p["at"])["sha"] if pushes else None
        found = find_pr([*prs, s] if s else prs, repo, m[3], sha)
        if found and pr_key(found.get("url")):
            ctx.object_send(promote, key=name, arg={"url": found["url"]},
                            idempotency_key=f"promote:{key}:{owner}:{slot}")
    now = await ctx.time()
    warm = any(pr_key(k) != k or got.get(k) and k not in mine and hot(got[k], now) for k in keys)
    schedule(ctx, slot + 1, now, HOT if warm else POLL)


@branch.handler(name="get", kind="shared")
async def branch_get(ctx: restate.ObjectSharedContext) -> dict:
    return {"subscribers": await ctx.get("subscribers", type_hint=list) or []}


@branch.handler()
async def promote(ctx: restate.ObjectContext, arg: dict) -> dict:
    key = BRANCH_KEY.fullmatch(ctx.key())
    url = pr_key(arg.get("url")) if isinstance(arg, dict) else None
    if not key or not url or url.split("/")[3:5] != key[1].split("/"):
        raise restate.TerminalError(f"Branch.promote: {arg!r} is not a PR of {ctx.key()!r}")
    tree = f"https://github.com/{key[1]}/tree/{key[2]}"
    subs = await ctx.get("subscribers", type_hint=list) or []
    for s in subs:
        push = s.get("push") or {}
        idem = f"promote:{ctx.key()}:{url}:{s['conv']}:{push.get('sha')}:{push.get('at')}"
        sub = {name: s.get(name) for name in ("conv", "address", "worktree", "via", "push")}
        ctx.object_send(subscribe, key=url, arg={"sub": sub, "take": False}, idempotency_key=idem)
        if s.get("status") == "declined":
            ctx.object_send(decline, key=url, arg={"conv": s["conv"]}, idempotency_key=f"{idem}:declined")
    if subs:
        ctx.object_send(poller_add, key=owner_of(url), arg={"key": url}, idempotency_key=f"add:{url}:{ctx.request().id}")
        ctx.clear("subscribers")
        # Branch.subscribe sends later pushes straight to this PR until it ends; Branch.prune clears it.
        ctx.set("pr", {"url": url, "at": max(s["push"]["at"] for s in subs)})
    ctx.object_send(poller_remove, key=owner_of(tree), arg={"key": tree},
                    idempotency_key=f"remove:{tree}:{ctx.request().id}")
    return {"promoted": len(subs)}
