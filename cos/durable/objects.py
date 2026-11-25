import re
import time
from datetime import timedelta

import restate

from ..bin.identities import conversation
from ..bin.prstate import pr_key

RETENTION = timedelta(days=8)
PRUNE = timedelta(days=7)
BRANCH_KEY = re.compile(r"([\w-][\w.-]*/[\w.-]+) (\S+)", re.ASCII)
TREE_KEY = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/tree/\S+", re.ASCII)

pr = restate.VirtualObject("PR", idempotency_retention=RETENTION)
branch = restate.VirtualObject("Branch", idempotency_retention=RETENTION)
poller = restate.VirtualObject("Poller", idempotency_retention=RETENTION)


def iso(seconds):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds))


def subscriber(sub, since):
    push = sub.get("push") if isinstance(sub, dict) else None
    if not isinstance(sub, dict) or not conversation(sub.get("conv")) or not (
            push is None or isinstance(push, dict) and isinstance(push.get("sha"), str) and push["sha"]
            and isinstance(push.get("at"), int)) or not all(
            isinstance(sub.get(name) or "", str) for name in ("address", "worktree", "via")):
        raise restate.TerminalError(f"not a subscriber: {sub!r}")
    return {"conv": sub["conv"], "address": sub.get("address") or "", "worktree": sub.get("worktree") or "",
            "via": sub.get("via") or "", "status": "active", "since": since,
            "push": push and {"sha": push["sha"], "at": push["at"]}, "offline": None}


def merge(subs, new, take=False):
    i = next((i for i, s in enumerate(subs) if s["conv"] == new["conv"]), None)
    if i is None:
        return [new, *subs] if take else [*subs, new]
    old = subs[i]
    push = new["push"] if new["push"] and (old.get("push") or {}).get("at", -1) <= new["push"]["at"] else old.get("push")
    declined = old["status"] == "declined" and not take
    entry = dict(old, address=new["address"] or old["address"], worktree=new["worktree"] or old["worktree"],
                 push=push, status="declined" if declined else "active",
                 offline=old.get("offline") if declined else None)
    rest = subs[:i] + subs[i + 1:]
    merged = [entry, *rest] if take else subs[:i] + [entry] + subs[i + 1:]
    return None if merged == subs else merged


def owner_of(key):
    return key.split("/", 4)[3]


def watch_key(ctx, key):
    ctx.object_send(poller_add, key=owner_of(key), arg={"key": key}, idempotency_key=f"add:{key}:{ctx.request().id}")


@pr.handler()
async def subscribe(ctx: restate.ObjectContext, arg: dict) -> dict:
    url = ctx.key()
    if pr_key(url) != url or not isinstance(arg, dict):
        raise restate.TerminalError(f"PR.subscribe: {url} is not a pr_key, or {arg!r} is not an object")
    new = subscriber(arg.get("sub"), iso(await ctx.time()))
    take = arg.get("take") is True
    subs = await ctx.get("subscribers", type_hint=list) or []
    merged = merge(subs, new, take)
    owns = take and await ctx.get("owner", type_hint=str) != new["conv"]
    if merged is None and not owns:
        return {"changed": False}
    if merged is not None:
        ctx.set("subscribers", merged)
    if owns:
        ctx.set("owner", new["conv"])
    watch_key(ctx, url)
    return {"changed": True}


@pr.handler()
async def decline(ctx: restate.ObjectContext, arg: dict) -> dict:
    conv = arg.get("conv") if isinstance(arg, dict) else None
    if not isinstance(arg, dict) or not (conv is None or conversation(conv)):
        raise restate.TerminalError(f"PR.decline: {arg!r} is not {{\"conv\": <conversation or null>}}")
    subs = await ctx.get("subscribers", type_hint=list) or []
    declined = [dict(s, status="declined") if conv in (None, s["conv"]) else s for s in subs]
    if conv and not any(s["conv"] == conv for s in subs):
        declined.append(dict(subscriber({"conv": conv, "via": "unwatch"}, iso(await ctx.time())), status="declined"))
    if declined == subs:
        return {"changed": False}
    ctx.set("subscribers", declined)
    owner = await ctx.get("owner", type_hint=str)
    if owner and any(s["conv"] == owner and s["status"] == "declined" for s in declined):
        ctx.clear("owner")
    return {"changed": True}


@pr.handler()
async def observe(ctx: restate.ObjectContext, arg: dict) -> None:
    return None


@pr.handler()
async def ack(ctx: restate.ObjectContext, arg: dict) -> None:
    return None


@pr.handler()
async def timeout(ctx: restate.ObjectContext, arg: dict) -> None:
    return None


@pr.handler(name="prune")
async def pr_prune(ctx: restate.ObjectContext) -> None:
    return None


@pr.handler(kind="shared")
async def get(ctx: restate.ObjectSharedContext) -> dict:
    return {name: await ctx.get(name) for name in await ctx.state_keys()}


@branch.handler(name="subscribe")
async def branch_subscribe(ctx: restate.ObjectContext, arg: dict) -> dict:
    key = BRANCH_KEY.fullmatch(ctx.key())
    if not key or key[1] != key[1].lower() or not isinstance(arg, dict):
        raise restate.TerminalError(f"Branch.subscribe: {ctx.key()!r} is not 'o/r branch', or {arg!r} is not an object")
    new = subscriber(arg.get("sub"), iso(await ctx.time()))
    if not new["push"]:
        raise restate.TerminalError(f"Branch.subscribe: {arg!r} has no push")
    subs = await ctx.get("subscribers", type_hint=list) or []
    old = next((s["push"] for s in subs if s["conv"] == new["conv"] and s.get("push")), None)
    merged = None if old and (old == new["push"] or old["at"] > new["push"]["at"]) else merge(subs, new)
    if merged is None:
        return {"changed": False}
    ctx.set("subscribers", merged)
    push = new["push"]
    ctx.object_send(branch_prune, key=ctx.key(), arg=None, send_delay=PRUNE,
                    idempotency_key=f"prune:{ctx.key()}:{push['sha']}:{push['at']}")
    watch_key(ctx, f"https://github.com/{key[1]}/tree/{key[2]}")
    return {"changed": True}


@branch.handler(name="prune")
async def branch_prune(ctx: restate.ObjectContext) -> None:
    subs = await ctx.get("subscribers", type_hint=list) or []
    last = max((s["push"]["at"] for s in subs if s.get("push")), default=None)
    if last is None or await ctx.time() < last + PRUNE.total_seconds():
        return
    key = BRANCH_KEY.fullmatch(ctx.key())
    tree = f"https://github.com/{key[1]}/tree/{key[2]}"
    ctx.clear_all()
    ctx.object_send(poller_remove, key=owner_of(tree), arg={"key": tree}, idempotency_key=f"remove:{tree}:{last}")


@poller.handler(name="add")
async def poller_add(ctx: restate.ObjectContext, arg: dict) -> None:
    keys = await ctx.get("keys", type_hint=list) or []
    key = arg.get("key") if isinstance(arg, dict) else None
    if not isinstance(key, str) or pr_key(key) != key and not TREE_KEY.fullmatch(key):
        raise restate.TerminalError(f"Poller.add: {arg!r} is not {{\"key\": <pr_key or tree URL>}}")
    if key not in keys:
        ctx.set("keys", sorted([*keys, key]))
    from .poller import begin
    await begin(ctx)


@poller.handler(name="remove")
async def poller_remove(ctx: restate.ObjectContext, arg: dict) -> None:
    keys = await ctx.get("keys", type_hint=list) or []
    if isinstance(arg, dict) and arg.get("key") in keys:
        ctx.set("keys", [k for k in keys if k != arg["key"]])

