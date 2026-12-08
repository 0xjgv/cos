import os
import sys
from datetime import timedelta
from pathlib import Path

import restate

from ..bin import prstate
from ..bin.ingress import subscribers
from ..bin.keys import change_key, change_ref, is_pr
from .objects import (BRANCH_KEY, branch, decline, entries_of, login_of, observe, poller, poller_add, poller_remove,
                      subscribe, as_sub)

sys.path.append(str(Path(__file__).resolve().parents[1] / "bin"))
from watches import find_pr

POLL = timedelta(seconds=prstate.POLL_S)
HOT = min(POLL, timedelta(seconds=max(1, int(os.environ.get("COS_POLL_HOT_S") or 60))))
FRESH_S = 30 * 60
RETRY = restate.RunOptions(max_attempts=3, max_duration=timedelta(minutes=5), initial_retry_interval=timedelta(seconds=1))


def read(keys) -> dict:
    """prstate.states of keys; RuntimeError, so the read is tried again, when they hold a change's key and none of those
    read: a batch of branches alone passes. tick reads its PRs and branches in one step and its compare keys in
    another, last, after it sends the PRs' observations and promotes its branches, so a land read never spends, fails
    nor delays a PR read or a branch's promotion."""
    got = prstate.states(keys)
    changes = [k for k in keys if change_ref(k)]
    if changes and all(got[k] is None for k in changes):
        raise RuntimeError(f"no change read of {len(changes)}")
    return got


def hot(s, now):
    return s["state"] == "OPEN" and (prstate.pending(s) or now - (prstate.epoch(s.get("committed_at")) or 0) < FRESH_S)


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
    lands = [k for k in keys if change_ref(k) and not is_pr(k)]

    async def step(name, batch):
        """batch read in ctx.run step name, each change's read sent to PR.observe; {} when its tries ran out."""
        got = {}
        if batch:
            try:
                got = await ctx.run_typed(name, read, RETRY, batch)
            except restate.TerminalError:
                pass
        for key in batch:
            if change_ref(key) and got.get(key):
                ctx.object_send(observe, key=key, arg={"facts": got[key], "cycle": f"{owner}:{slot}"},
                                idempotency_key=f"observe:{key}:{owner}:{slot}")
        return got
    got = await step("read", [k for k in keys if k not in lands])
    prs = [got[k] for k in keys if is_pr(k) and got.get(k)]
    pushed = 0
    for key in keys:
        s = got.get(key)
        if change_ref(key):
            continue
        m = prstate.TREE.fullmatch(key)
        if not m:
            continue
        repo = f"{m[1]}/{m[2]}".lower()
        name = f"{repo} {m[3]}"
        subs = subscribers(await ctx.object_call(branch_get, key=name, arg=None))
        last = max((x["push"] for x in subs if x.get("push")), key=lambda p: p["at"], default=None)
        pushed = max(pushed, last["at"] if last else 0)
        if not s and not any(p.get("branch") == m[3] for p in prs):
            continue
        found = find_pr([*prs, s] if s else prs, repo, m[3], last and last["sha"])
        if found and is_pr(found.get("url")):
            ctx.object_send(promote, key=name, arg={"url": found["url"]},
                            idempotency_key=f"promote:{key}:{owner}:{slot}")
    # Last, so a land read retried never holds back a PR's observation or a branch's promotion.
    await step("land", lands)
    now = await ctx.time()
    # A branch nobody opens a PR for stays in the poller until Branch.prune: only a fresh push keeps its owner hot.
    warm = now - pushed < FRESH_S or any(got.get(k) and hot(got[k], now) for k in keys if is_pr(k))
    schedule(ctx, slot + 1, now, HOT if warm else POLL)


@branch.handler(name="get", kind="shared")
async def branch_get(ctx: restate.ObjectSharedContext) -> dict:
    return {"subscribers": await ctx.get("subscribers", type_hint=list) or []}


@branch.handler()
async def promote(ctx: restate.ObjectContext, arg: dict) -> dict:
    key = BRANCH_KEY.fullmatch(ctx.key())
    url = change_key(arg.get("url")) if isinstance(arg, dict) else None
    if not key or not is_pr(url) or "{}/{}".format(*change_ref(url)[1][:2]) != key[1]:
        raise restate.TerminalError(f"Branch.promote: {arg!r} is not a PR of {ctx.key()!r}")
    tree = f"https://github.com/{key[1]}/tree/{key[2]}"
    subs = await entries_of(ctx)
    for s in subs:
        push = s.get("push") or {}
        idem = f"promote:{ctx.key()}:{url}:{s['conv']}:{push.get('sha')}:{push.get('at')}"
        ctx.object_send(subscribe, key=url, arg={"sub": as_sub(s), "take": False}, idempotency_key=idem)
        if s.get("status") == "declined":
            ctx.object_send(decline, key=url, arg={"conv": s["conv"]}, idempotency_key=f"{idem}:declined")
    if subs:
        ctx.object_send(poller_add, key=login_of(url), arg={"key": url}, idempotency_key=f"add:{url}:{ctx.request().id}")
        ctx.clear("subscribers")
        # Branch.subscribe sends later pushes straight to this PR until it ends; Branch.prune clears it.
        ctx.set("pr", {"url": url, "at": max(s["push"]["at"] for s in subs)})
    ctx.object_send(poller_remove, key=login_of(tree), arg={"key": tree},
                    idempotency_key=f"remove:{tree}:{ctx.request().id}")
    return {"promoted": len(subs)}
