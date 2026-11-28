import os
import re
import sys
import time
from datetime import timedelta
from pathlib import Path
from typing import Literal, NotRequired, TypedDict

import restate

from ..bin.identities import conversation
from ..bin.ingress import subscribers, walk, watched
from ..bin.prstate import no_checks, pr_key, wake_due
from ..ledger.model import ENDED

sys.path.append(str(Path(__file__).resolve().parents[1] / "bin"))
import effects

RETENTION = timedelta(days=8)
PRUNE = timedelta(days=7)
RUN = restate.RunOptions(max_attempts=3, max_duration=timedelta(minutes=2))
KEPT = 20
BRANCH_KEY = re.compile(r"([\w-][\w.-]*/[\w.-]+) (\S+)", re.ASCII)
TREE_KEY = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/tree/\S+", re.ASCII)
NAME = re.compile(r"[\w.-]+", re.ASCII)
PR_STATES = ("OPEN", "CLOSED", "MERGED")
RESULTS = ("delivered", "failed", "deferred", "unread")
VERDICTS = ("approve", "reject", "note")
REJECTED = ("cos decide: the human rejected your PR {url} @ {sha}: {reason}\n"
            "Treat it as a review that requested changes: fix what it names, push once, then end your turn.")


class Pending(TypedDict):
    key: str
    to: str
    at: str
    gen: str
    phase: Literal["offered", "delivered", "retry"]
    tried: list
    failover: NotRequired[bool]


class EndNotice(TypedDict):
    s: dict
    cycle: str
    pr: str
    address: str
    end: str


class EndReport(TypedDict):
    owner: str
    end: str
    ok: bool


pr = restate.VirtualObject("PR", idempotency_retention=RETENTION)
branch = restate.VirtualObject("Branch", idempotency_retention=RETENTION)
poller = restate.VirtualObject("Poller", idempotency_retention=RETENTION)


def iso(seconds):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds))


def task_ref(task):
    """A {ledger, id} that names a ledger task, else None."""
    ok = isinstance(task, dict) and set(task) == {"ledger", "id"} and all(
        isinstance(task[k], str) and NAME.fullmatch(task[k]) for k in ("ledger", "id"))
    return {"ledger": task["ledger"], "id": task["id"]} if ok else None


def subscriber(sub, since):
    """A PR or Branch entry, keyed by its conversation. A push that names its ledger task carries it; a PR pins the
    entry when that task holds the PR."""
    push = sub.get("push") if isinstance(sub, dict) else None
    task = sub.get("task") if isinstance(sub, dict) else None
    if not isinstance(sub, dict) or not conversation(sub.get("conv")) or not (
            push is None or isinstance(push, dict) and isinstance(push.get("sha"), str) and push["sha"]
            and isinstance(push.get("at"), int)) or not all(
            isinstance(sub.get(name) or "", str) for name in ("address", "worktree", "via")) or not (
            task is None or task_ref(task)):
        raise restate.TerminalError(f"not a subscriber: {sub!r}")
    return {"owner": sub["conv"], "conv": sub["conv"], "address": sub.get("address") or "",
            "worktree": sub.get("worktree") or "", "via": sub.get("via") or "", "status": "active", "since": since,
            "push": push and {"sha": push["sha"], "at": push["at"]}, "offline": None,
            **({"task": task_ref(task)} if task else {})}


def as_sub(s):
    return {k: s[k] for k in ("conv", "address", "worktree", "via", "push", "task") if k in s}


def unpinned(s):
    return {k: v for k, v in s.items() if k not in ("pinned", "task")}


async def entries_of(ctx):
    return subscribers({"subscribers": await ctx.get("subscribers", type_hint=list) or []})


def pinned_first(subs, entry):
    """subs with entry placed after the pinned entries."""
    n = sum(1 for s in subs if s.get("pinned"))
    return [*subs[:n], entry, *subs[n:]]


def merge(subs, new, take=False):
    i = next((i for i, s in enumerate(subs) if s["owner"] == new["owner"]), None)
    pins = bool(new.get("pinned")) and not (i is not None and subs[i].get("pinned"))
    if i is None:
        entry, rest = new, subs
    else:
        old, rest = subs[i], subs[:i] + subs[i + 1:]
        push = new["push"] if new["push"] and (old.get("push") or {}).get("at", -1) <= new["push"]["at"] \
            else old.get("push")
        declined = old["status"] == "declined" and not take and not pins
        entry = dict(old, conv=new["conv"], address=new["address"] or old["address"],
                     worktree=new["worktree"] or old["worktree"], push=push, status="declined" if declined else "active",
                     via="watch" if new["via"] == "watch" else old["via"], offline=old.get("offline") if declined else None,
                     **{k: new[k] for k in ("pinned", "task") if k in new})
    if i is not None and not take and not pins:
        merged = subs[:i] + [entry] + subs[i + 1:]
    elif take or entry.get("pinned"):
        merged = pinned_first(rest, entry)
    else:
        merged = [*rest, entry]
    return None if merged == subs else merged


def pr_label(key):
    return "/".join(key.split("/")[3:5]) + "#" + key.rsplit("/", 1)[1]


def login_of(key):
    return key.split("/", 4)[3]


def watch_key(ctx, key):
    ctx.object_send(poller_add, key=login_of(key), arg={"key": key}, idempotency_key=f"add:{key}:{ctx.request().id}")


def ack_delay():
    try:
        seconds = os.environ.get("COS_ACK_S")
        return timedelta(seconds=float(seconds)) if seconds else timedelta(minutes=int(os.environ.get("COS_ACK_MIN") or 15))
    except ValueError:
        return timedelta(minutes=15)


def lookup(conv: str, stored: str = "") -> dict:
    """conv's Reason address, or stored (its entry's, which its own machine resolved) while Reason lists it live."""
    address = effects.conversation_address(conv, timeout=60, stored=stored or None)
    return {"read": address is not effects.READ_FAILED, "address": address if isinstance(address, str) else ""}


def send(address: str, text: str) -> bool:
    return effects.run(effects.REASON, "send", address, text, timeout=60)[0]


def popup(text: str) -> bool:
    who = effects.read_json(lambda d: isinstance(d, dict) and isinstance(d.get("sessions"), list),
                            effects.REASON, "who", "--json", timeout=60)
    me = who and who.get("person")
    return bool(me) and effects.run(effects.REASON, "send", "--notify", me, text, timeout=60)[0]


def ask_reviewers(url: str, number: int, who: list) -> bool:
    if not effects.request_reviewers(url, number, who):
        raise RuntimeError(f"re-requesting {', '.join(who)} on {url} failed")
    return True


def build_packet(s: dict) -> str:
    return effects.packet(s)


def keep(marks, key, value):
    return dict(list({**{k: v for k, v in marks.items() if k != key}, key: value}.items())[-KEPT:])


def candidates(subs, owner):
    return sorted((s for s in subs if s["status"] == "active"), key=lambda s: s["owner"] != owner)


def mark(subs, owner, **fields):
    return [dict(s, **fields) if s["owner"] == owner else s for s in subs]


def offline(subs, owner, why, at):
    return [dict(s, status="offline", offline={"why": why, "at": at}) if s["owner"] == owner and s["status"] != "declined"
            else s for s in subs]


def footer_next(rest):
    return (rest[0]["address"] or rest[0]["owner"]) if rest else "none"


def human_reopens(s):
    return s["status"] == "offline" and not s.get("pinned")


def wake_text(key, base, nxt):
    return f"{base}\nYou own this wake. Next if you don't answer: {nxt}.\ncos unwatch {key} stops these."


async def nobody(ctx, key, wake_key, base, subs):
    ctx.clear("owner")
    ctx.clear("pending")
    missed = {"key": wake_key, "packet": base}
    if await ctx.get("missed", type_hint=dict) != missed:
        ctx.set("missed", missed)
        ctx.set("wake", missed)
    sha, flags = wake_key.split("/")[:2]
    notified = await ctx.get("notified", type_hint=dict) or {}
    gone = sorted((s for s in subs if human_reopens(s)),
                  key=lambda s: -((s.get("push") or {}).get("at") or 0))
    if sha in notified or not gone:
        return False
    hints = [effects.resume_hint({"fields": {"owner": s["conv"], "cwd": s["worktree"]}}) for s in gone]
    text = f"cos {key} needs {flags.replace('+', ' ')} and no subscriber can take it. Reopen one: " + "; ".join(hints)
    if await ctx.run_typed(f"popup:{sha}", popup, RUN, text):
        ctx.set("notified", keep(notified, sha, True))
    return False


async def offer(ctx, wake, tried=(), failover=False, first=None):
    from .owner import offer as owner_offer
    key, subs = ctx.key(), await entries_of(ctx)
    found = walk(subs, await ctx.get("owner", type_hint=str), tried, first)
    if not found:
        return await nobody(ctx, key, wake["key"], wake["packet"], subs)
    target, gen = found[0], ctx.request().id
    ctx.set("wake", wake)
    pending: Pending = {"key": wake["key"], "to": target["owner"], "at": iso(await ctx.time()), "gen": gen,
                        "phase": "offered", "tried": list(tried), **({"failover": True} if failover else {})}
    ctx.set("pending", pending)
    last = await ctx.get("last", type_hint=dict) or {}
    ctx.object_send(owner_offer, key=target["owner"], arg={
        "pr": key, "key": wake["key"], "gen": gen, "packet": wake["packet"], "next": footer_next(found[1:]),
        "s": last if last.get("wake_key") == wake["key"] else None, "address": target["address"],
        **({"pinned": True} if target.get("pinned") else {})},
        idempotency_key=f"offer:{key}:{wake['key']}:{target['owner']}:{gen}")
    return True


async def assign(ctx, entry, pending: Pending):
    key, owner = ctx.key(), entry["owner"]
    ctx.set("owner", owner)
    ctx.set("delivered", keep(await ctx.get("delivered", type_hint=dict) or {}, pending["key"], owner))
    ctx.set("pending", pending)
    ctx.clear("missed")
    # A pinned Owner answers for its task's agent (resumes it, holds its wake), so only a session's wake is timed.
    needs_ack = not entry.get("pinned")
    if needs_ack:
        ctx.object_send(timeout, key=key, arg=pending, send_delay=ack_delay(),
                        idempotency_key=f"timeout:{key}:{pending['key']}:{owner}:{pending['gen']}")


async def grace(ctx, s):
    s = dict(s)
    no_checks(s, await ctx.get("no_checks", type_hint=dict) or {}, await ctx.time())
    if "no_checks_since" in s:
        ctx.set("no_checks", {"sha": s["sha"], "no_checks_since": s["no_checks_since"]})
    else:
        ctx.clear("no_checks")
    return s


async def settled(ctx, key, s):
    settle = await ctx.get("settle", type_hint=dict)
    sticky_due = bool(settle and settle.get("due"))
    if sticky_due and settle["key"] == s["wake_key"]:
        return True
    due, record = wake_due(s, None if sticky_due else settle, await ctx.time())
    ctx.set("settle", dict(record, due=True) if due else record)
    if not due:
        ctx.object_send(hurry, key=login_of(key), arg=None, idempotency_key=f"hurry:{key}:{ctx.request().id}")
    return due


async def ready(ctx, s):
    if s.get("ready") is not True:
        ctx.clear("ready")
        return
    checks = (s.get("checks") or {}).get("rollup") or ""
    item = {"sha": s["sha"], "number": s.get("number"), "title": s.get("title") or "", "review": s.get("review") or "",
            "checks": checks, "at": s.get("committed_at") or s.get("updated_at") or "", "diff": s.get("diff")}
    if await ctx.get("ready", type_hint=dict) != item:
        ctx.set("ready", item)


async def duty(ctx, s, cycle):
    from .owner import observe as owner_observe
    key, subs = ctx.key(), await entries_of(ctx)
    owner, live = await ctx.get("owner", type_hint=str), [x for x in subs if x["status"] == "active"]
    to = next((x for x in live if x["owner"] == owner), None) or next(iter(live), None) \
        or next((x for x in subs if x["status"] != "declined"), None)
    if not to:
        return
    legacy = {}
    for name in ("popped", "rerequested"):
        if (marks := await ctx.get(name, type_hint=dict)) is not None:
            legacy[name] = marks
            ctx.clear(name)
    ctx.object_send(owner_observe, key=to["owner"], arg={
        "s": s, "cycle": cycle, "pr": key, "duty": True, "watched": watched(subs), **({"legacy": legacy} if legacy else {})},
        idempotency_key=f"oobserve:{to['owner']}:{cycle}:{key}")


async def reach(ctx, sha, text):
    subs = await entries_of(ctx)
    for target in candidates(subs, await ctx.get("owner", type_hint=str)):
        looked = await ctx.run_typed(f"addr:decide:{sha}:{target['owner']}", lookup, RUN, target["conv"])
        address = looked["address"] or target["address"]
        if address and await ctx.run_typed(f"decide:{sha}:{target['owner']}", send, RUN, address, text):
            return address
    return None


async def end(ctx, s, cycle):
    from .owner import observe as owner_observe
    key, subs = ctx.key(), await entries_of(ctx)
    told = await ctx.get("told", type_hint=dict) or {}
    telling = await ctx.get("telling", type_hint=dict) or {}
    now = iso(await ctx.time())
    leads = {sub["owner"]: now for sub in subs if sub.get("pinned") and sub["owner"] not in told}
    if leads:
        told = {**told, **leads}
        ctx.set("told", told)
    for sub in subs:
        if sub["status"] == "declined" or sub["owner"] in told or sub["owner"] in telling:
            continue
        notice: EndNotice = {"s": s, "cycle": cycle, "pr": key, "address": sub["address"], "end": now}
        ctx.object_send(owner_observe, key=sub["owner"], arg=notice,
                        idempotency_key=f"oobserve:{sub['owner']}:{cycle}:{key}")
        telling = {**telling, sub["owner"]: notice["end"]}
    if telling:
        ctx.set("telling", telling)
    ctx.clear("pending")
    ctx.clear("missed")
    await close(ctx, subs, told, telling, now)


async def close(ctx, subs, told, telling, now):
    if telling or any(s["status"] != "declined" and s["owner"] not in told for s in subs):
        return
    ctx.set("ended", {"at": now})
    ctx.object_send(pr_prune, key=ctx.key(), arg={"at": now}, send_delay=PRUNE, idempotency_key=f"prune:{ctx.key()}:{now}")


def pin_arg(handler, key, arg):
    conv = arg.get("conv") if isinstance(arg, dict) else None
    task = task_ref(arg.get("task")) if isinstance(arg, dict) else None
    if pr_key(key) != key or not conversation(conv) or not task:
        raise restate.TerminalError(f"PR.{handler}: {key!r} is not a pr_key, or {arg!r} is not "
                                    '{"conv": <conversation>, "task": {"ledger", "id"}}')
    return conv, task


async def holds(ctx, url, new):
    """Whether the task a push names holds this PR and names the pusher, as its Ledger's view has it now."""
    from .ledger import task_row
    t = await ctx.object_call(task_row, key=new["task"]["ledger"], arg={"id": new["task"]["id"]})
    fields = (t or {}).get("fields") if isinstance(t, dict) else None
    return isinstance(fields, dict) and t.get("state") not in ENDED and pr_key(fields.get("pr")) == url \
        and fields.get("conv") == new["conv"]


@pr.handler()
async def subscribe(ctx: restate.ObjectContext, arg: dict) -> dict:
    url = ctx.key()
    if pr_key(url) != url or not isinstance(arg, dict):
        raise restate.TerminalError(f"PR.subscribe: {url} is not a pr_key, or {arg!r} is not an object")
    new = subscriber(arg.get("sub"), iso(await ctx.time()))
    take = arg.get("take") is True
    subs = await entries_of(ctx)
    if arg.get("branch") is True and (not subs or await ctx.get("ended", type_hint=dict)):
        return {"changed": False, "ended": True}
    if "task" in new:
        new = dict(new, pinned=True) if await holds(ctx, url, new) else unpinned(new)
    me = new["owner"]
    merged = merge(subs, new, take)
    owner = await ctx.get("owner", type_hint=str)
    owns = take and owner != me
    before = next((s["push"]["at"] for s in subs if s["owner"] == me and s.get("push")), -1)
    pending = await ctx.get("pending", type_hint=dict)
    acks = bool(new["push"]) and new["push"]["at"] > before and owner == me \
        and pending is not None and pending.get("phase") != "offered"
    missed = await ctx.get("missed", type_hint=dict)
    if merged is None and not owns and not acks and not missed:
        return {"changed": False}
    if merged is not None:
        ctx.set("subscribers", merged)
    if owns:
        ctx.set("owner", me)
    if acks or owns and pending is not None and pending["to"] != me:
        ctx.clear("pending")
    wake = await ctx.get("wake", type_hint=dict)
    if owns and pending is not None and pending["to"] != me and wake and wake["key"] == pending["key"]:
        offered = await offer(ctx, wake, first=me)
    else:
        offered = bool(missed) and pending is None and await offer(ctx, missed, first=me)
    if merged is None and not owns and not acks and not offered:
        return {"changed": False}
    watch_key(ctx, url)
    return {"changed": True}


@pr.handler()
async def decline(ctx: restate.ObjectContext, arg: dict) -> dict:
    conv = arg.get("conv") if isinstance(arg, dict) else None
    if not isinstance(arg, dict) or not (conv is None or conversation(conv)):
        raise restate.TerminalError(f"PR.decline: {arg!r} is not {{\"conv\": <conversation or null>}}")
    subs = await entries_of(ctx)
    declined = [dict(s, status="declined") if conv in (None, s["owner"]) and not s.get("pinned") else s for s in subs]
    if conv and not any(conv in (s["owner"], s["conv"]) for s in subs):
        declined.append(dict(subscriber({"conv": conv, "via": "unwatch"}, iso(await ctx.time())), status="declined"))
    if declined == subs:
        return {"changed": False}
    ctx.set("subscribers", declined)
    owner = await ctx.get("owner", type_hint=str)
    if owner and any(s["owner"] == owner and s["status"] == "declined" for s in declined):
        ctx.clear("owner")
    return {"changed": True}


@pr.handler()
async def bind(ctx: restate.ObjectContext, arg: dict) -> dict:
    """A ledger task names this PR and its conversation: that conversation's entry is pinned for the task, after the
    other pinned entries. A new entry, or one its push pinned, comes via ledger; a cos watch entry keeps its via."""
    conv, task = pin_arg("bind", ctx.key(), arg)
    subs = await entries_of(ctx)
    old = next((s for s in subs if s["owner"] == conv), None)
    if old and old.get("pinned") and old.get("task") == task and old["via"] != "push":
        return {"changed": False}
    if old and old.get("pinned"):
        ctx.set("subscribers", [dict(s, task=task, via="ledger" if s["via"] == "push" else s["via"])
                                if s is old else s for s in subs])
    else:
        entry = dict(old, via="watch" if old["via"] == "watch" else "ledger",
                     **({"status": "active", "offline": None} if old["status"] == "declined" else {})) if old \
            else subscriber({"conv": conv, "via": "ledger"}, iso(await ctx.time()))
        ctx.set("subscribers", pinned_first([s for s in subs if s is not old], dict(entry, pinned=True, task=task)))
    watch_key(ctx, ctx.key())
    return {"changed": True}


@pr.handler()
async def unbind(ctx: restate.ObjectContext, arg: dict) -> dict:
    """The task leaves the PR: its entry is unpinned, a ledger-made one goes, a push or cos watch one stays as its
    conversation's session entry; a wake it held goes to the next candidate."""
    conv, _ = pin_arg("unbind", ctx.key(), arg)
    subs = await entries_of(ctx)
    old = next((s for s in subs if s["owner"] == conv and s.get("pinned")), None)
    if not old:
        return {"changed": False}
    name = conv
    rest = [s for s in subs if s is not old]
    if old["via"] in ("push", "watch"):
        rest = pinned_first(rest, unpinned(old))
    if rest:
        ctx.set("subscribers", rest)
    else:
        ctx.clear("subscribers")
    if await ctx.get("owner", type_hint=str) == name:
        ctx.clear("owner")
    delivered = await ctx.get("delivered", type_hint=dict) or {}
    if name in delivered.values():
        ctx.set("delivered", {k: v for k, v in delivered.items() if v != name})
    pending = await ctx.get("pending", type_hint=dict)
    wake = await ctx.get("wake", type_hint=dict)
    if pending and pending["to"] == name and wake and wake["key"] == pending["key"]:
        await offer(ctx, wake, pending.get("tried", []), failover=True)
    ended = await ctx.get("ended", type_hint=dict)
    if ended and not any(s.get("pinned") for s in rest):
        ctx.object_send(pr_prune, key=ctx.key(), arg={"at": ended["at"]}, send_delay=PRUNE,
                        idempotency_key=f"prune:{ctx.key()}:{ended['at']}:{ctx.request().id}")
    return {"changed": True}


@pr.handler()
async def observe(ctx: restate.ObjectContext, arg: dict) -> None:
    s = arg.get("s") if isinstance(arg, dict) else None
    key = ctx.key()
    if isinstance(arg, dict) and arg.get("full") is False:
        if not isinstance(s, dict) or s.get("state") not in PR_STATES or pr_key(s.get("url")) != key:
            raise restate.TerminalError(f"PR.observe: {arg!r} is not {{s: {{url, state}}, cycle, full: false}}")
        ctx.set("last", {"url": s["url"], "state": s["state"], "read_at": iso(await ctx.time()), "full": False})
        return
    if not isinstance(s, dict) or not isinstance(s.get("state"), str) or not isinstance(s.get("flags"), list) \
            or not isinstance(s.get("wake_key"), str) or len(s["wake_key"].split("/")) < 3 \
            or not isinstance(s.get("sha"), str):
        raise restate.TerminalError(f"PR.observe: {arg!r} is not {{s, cycle}} with a derived state")
    if s["state"] == "OPEN":
        s = await grace(ctx, s)
    ctx.set("last", dict(s, read_at=iso(await ctx.time())))
    if s["state"] == "OPEN" and not s["flags"]:
        ctx.clear("settle")
    cycle = arg.get("cycle") if isinstance(arg.get("cycle"), str) else ctx.request().id
    leads = [x["owner"] for x in await entries_of(ctx) if x.get("pinned")]
    if leads:
        from .owner import observe as owner_observe
        for name in leads:
            ctx.object_send(owner_observe, key=name, arg={"s": s, "cycle": cycle, "pr": key, "duty": name == leads[0],
                                                          "pinned": True},
                            idempotency_key=f"oobserve:{name}:{cycle}:{key}")
    if s["state"] in ("MERGED", "CLOSED"):
        ctx.clear("ready")
        if not await ctx.get("ended", type_hint=dict):
            await end(ctx, s, cycle)
        return
    if any([await ctx.get(name, type_hint=dict) for name in ("ended", "told", "telling")]):
        for name in ("ended", "told", "telling", "delivered"):
            ctx.clear(name)
    if leads:
        ctx.clear("ready")
    else:
        await ready(ctx, s)
        await duty(ctx, s, cycle)
    if not s["flags"]:
        ctx.clear("missed")
        ctx.clear("pending")
        return
    wake_key = s["wake_key"]
    if wake_key in (await ctx.get("delivered", type_hint=dict) or {}):
        return
    pending = await ctx.get("pending", type_hint=dict)
    same = pending is not None and pending["key"] == wake_key
    if same and pending.get("phase") == "offered":
        return
    ctx.clear("pending")
    if not await settled(ctx, key, s):
        return
    wake = await ctx.get("wake", type_hint=dict)
    base = wake["packet"] if wake and wake["key"] == wake_key else await ctx.run_typed(
        f"packet:{wake_key}", build_packet, RUN, s)
    await offer(ctx, {"key": wake_key, "packet": base}, pending.get("tried", []) if same else (),
                same and pending.get("failover", False))


@pr.handler()
async def report(ctx: restate.ObjectContext, arg: dict) -> None:
    """An Owner's answer to an offer, {owner, key, gen, result, why, address}: delivered makes it the owner and arms
    a session's ack timer; failed marks it offline with why and offers the wake to the next; deferred (a lead
    its next Owner.check resumes, or one it cannot reach yet) keeps the offer pending, with no timer and no
    failover; unread (a session's Reason read failed) leaves the wake to the next read, or, in a failover, to a
    retry timer. Or to an end notice, {owner, end: true, ok}. A report for any other offer than the pending one
    changes nothing."""
    who = arg.get("owner") if isinstance(arg, dict) else None
    if not conversation(who):
        raise restate.TerminalError(f"PR.report: {arg!r} names no Owner")
    if "end" in arg:
        if not isinstance(arg["end"], str) or not isinstance(arg.get("ok"), bool):
            raise restate.TerminalError(f"PR.report: {arg!r} is not {{owner, end: <its end's at>, ok}}")
        telling = await ctx.get("telling", type_hint=dict) or {}
        if telling.get(who) != arg["end"]:
            return
        telling = {k: v for k, v in telling.items() if k != who}
        if telling:
            ctx.set("telling", telling)
        else:
            ctx.clear("telling")
        told, now = await ctx.get("told", type_hint=dict) or {}, iso(await ctx.time())
        if arg["ok"]:
            told = {**told, who: now}
            ctx.set("told", told)
        await close(ctx, await entries_of(ctx), told, telling, now)
        return
    key, gen, result, why, address = (arg.get(k) for k in ("key", "gen", "result", "why", "address"))
    if not isinstance(key, str) or not isinstance(gen, str) or result not in RESULTS \
            or not isinstance(why, str) or result == "failed" and not why or not isinstance(address, str):
        raise restate.TerminalError(f"PR.report: {arg!r} is not {{owner, key, gen, result, why, address}}")
    pending = await ctx.get("pending", type_hint=dict)
    wake = await ctx.get("wake", type_hint=dict)
    if not pending or (pending["key"], pending["gen"], pending["to"], pending.get("phase")) != (key, gen, who, "offered") \
            or not wake or wake["key"] != key:
        return
    subs = await entries_of(ctx)
    entry = next((s for s in subs if s["owner"] == who), None)
    tried, failover = [*pending.get("tried", []), who], pending.get("failover", False)
    if result == "deferred" and entry is not None:
        return
    if entry is None or entry["status"] == "declined":
        await offer(ctx, wake, tried, failover)
    elif result == "delivered":
        ctx.set("subscribers", mark(subs, who, status="active", offline=None, address=address or entry["address"]))
        await assign(ctx, entry, dict(pending, phase="delivered"))
    elif result == "failed":
        ctx.set("subscribers", offline(subs, who, why, iso(await ctx.time())))
        await offer(ctx, wake, tried, failover)
    elif failover:
        pending = dict(pending, phase="retry")
        ctx.set("pending", pending)
        ctx.object_send(timeout, key=ctx.key(), arg=pending, send_delay=ack_delay(),
                        idempotency_key=f"timeout:{ctx.key()}:{key}:{who}:retry:{gen}")
    else:
        ctx.clear("pending")


@pr.handler()
async def timeout(ctx: restate.ObjectContext, arg: dict) -> None:
    """COS_ACK_MIN after a delivery with no ack: its holder is offline (no ack) and the wake goes to the next. A
    retry timer (an unread report in a failover) offers it again. A pending written before phase reads as
    delivered."""
    pending = await ctx.get("pending", type_hint=dict)
    wake = await ctx.get("wake", type_hint=dict)
    if not pending or not isinstance(arg, dict) or pending["key"] != arg.get("key") \
            or not arg.items() <= pending.items() or not wake or wake["key"] != pending["key"]:
        return
    phase, tried = pending.get("phase", "delivered"), pending.get("tried", [])
    if phase == "offered":
        return
    if phase == "delivered":
        ctx.set("subscribers", offline(await entries_of(ctx), pending["to"], "no ack", iso(await ctx.time())))
        tried = [*tried, pending["to"]]
    await offer(ctx, wake, tried, failover=True)


@pr.handler()
async def session(ctx: restate.ObjectContext, arg: dict) -> dict:
    """A session's hook ({conv, live, address}) or a task's Owner.check ({owner, live: true, delivered, key}).
    live: false (SessionEnd, matched by the conversation an entry holds, a pinned one's included) marks it offline
    and hands a wake it holds to the next candidate at once. live: true marks an offline entry
    active (a hook's the session's own, never a pinned one, with the address its machine resolved) and, with
    missed and no owner, gives it the missed wake: a session's hook prints the packet this returns, which is the
    delivery; a pinned Owner resumed with the packet of key (delivered: true) takes it as delivered, and one found
    live with no resume is offered it (Owner.offer)."""
    conv, who = (arg.get("conv"), arg.get("owner")) if isinstance(arg, dict) else (None, None)
    live, delivered, given = (arg.get(k) for k in ("live", "delivered", "key")) if isinstance(arg, dict) else (None,) * 3
    address = arg.get("address") if isinstance(arg, dict) else None
    if not isinstance(live, bool) or not (conversation(conv) and who is None and delivered is None and given is None
                                          and (address is None or isinstance(address, str) and live)
                                          or conv is None and conversation(who) and live and address is None
                                          and (delivered is None and given is None
                                               or delivered is True and isinstance(given, str))):
        raise restate.TerminalError(f"PR.session: {arg!r} is not {{\"conv\": <conversation>, \"live\": <bool>, "
                                    '"address": <its Reason address, live only>} or {"owner": <conversation>, '
                                    '"live": true, "delivered": true, "key": <wake key>}')
    key, now = ctx.key(), iso(await ctx.time())
    subs = await entries_of(ctx)
    owner = await ctx.get("owner", type_hint=str)
    if not live:
        mine = {s["owner"] for s in subs if s["conv"] == conv and s["status"] != "declined"}
        pending = await ctx.get("pending", type_hint=dict)
        wake = await ctx.get("wake", type_hint=dict)
        hands_off = bool(pending) and pending["to"] in mine and bool(wake) and wake["key"] == pending["key"]
        ended = [x for x in subs if x["owner"] in mine and x["status"] == "active"]
        for x in ended:
            subs = offline(subs, x["owner"], "session ended", now)
        if ended:
            ctx.set("subscribers", subs)
        if owner in mine:
            ctx.clear("owner")
        if hands_off:
            await offer(ctx, wake, [*pending.get("tried", []), pending["to"]], failover=True)
        return {"changed": bool(ended) or owner in mine or hands_off, "packet": None}
    me = who or conv
    entry = next((s for s in subs if s["owner"] == me and bool(s.get("pinned")) == bool(who)), None)
    status = entry["status"] if entry else None
    if status not in ("active", "offline"):
        return {"changed": False, "packet": None}
    if status == "offline" or address and address != entry["address"]:
        subs = mark(subs, me, status="active", offline=None, address=address or entry["address"])
        entry = next(s for s in subs if s["owner"] == me)
        ctx.set("subscribers", subs)
    missed = await ctx.get("missed", type_hint=dict)
    if not missed or owner or delivered and missed["key"] != given:
        return {"changed": status == "offline", "packet": None}
    if who and not delivered:
        await offer(ctx, missed, first=me)
        return {"changed": True, "packet": None}
    gen, nxt = ctx.request().id, footer_next(walk(subs, me, tried=[me]))
    ctx.set("wake", missed)
    resumed: Pending = {"key": missed["key"], "to": me, "at": now, "gen": gen, "phase": "delivered", "tried": []}
    await assign(ctx, entry, resumed)
    if who:
        return {"changed": True, "packet": None}
    from .owner import offer as owner_offer
    ctx.object_send(owner_offer, key=me, arg={"pr": key, "key": missed["key"], "gen": gen, "packet": missed["packet"],
                                              "next": nxt, "s": None, "delivered": True},
                    idempotency_key=f"offer:{key}:{missed['key']}:{me}:{gen}:resumed")
    return {"changed": True, "packet": wake_text(key, missed["packet"], nxt)}


@pr.handler(name="prune")
async def pr_prune(ctx: restate.ObjectContext, arg: dict) -> None:
    ended = await ctx.get("ended", type_hint=dict)
    subs = await entries_of(ctx)
    if ended and isinstance(arg, dict) and arg.get("at") == ended["at"] and not any(s.get("pinned") for s in subs):
        from .owner import retire as owner_retire
        for s in subs:
            ctx.object_send(owner_retire, key=s["owner"], arg={"pr": ctx.key()},
                            idempotency_key=f"retire:{s['owner']}:{ctx.key()}:{ended['at']}")
        ctx.clear_all()
        ctx.object_send(poller_remove, key=login_of(ctx.key()), arg={"key": ctx.key()},
                        idempotency_key=f"remove:{ctx.key()}:{ended['at']}")


@pr.handler(name="decide")
async def pr_decide(ctx: restate.ObjectContext, arg: dict) -> dict:
    sha, verdict, reason = (arg.get(k) for k in ("sha", "verdict", "reason")) if isinstance(arg, dict) else (None,) * 3
    if not isinstance(sha, str) or not sha or verdict not in VERDICTS or not isinstance(reason, str) \
            or verdict != "approve" and not reason.strip():
        raise restate.TerminalError(f"PR.decide: {arg!r} is not {{sha, verdict, reason}} (reject and note need a reason)")
    decisions = await ctx.get("decisions", type_hint=list) or []
    same = next((d for d in decisions if d["sha"] == sha and (
        d["verdict"] != "note" and verdict != "note" or (d["verdict"], d["reason"]) == (verdict, reason))), None)
    if same:
        return {"recorded": False, "decided": same}
    told = await reach(ctx, sha, REJECTED.format(url=ctx.key(), sha=sha[:7], reason=reason)) \
        if verdict == "reject" else None
    ctx.set("decisions", [*decisions, {"sha": sha, "verdict": verdict, "reason": reason, "at": iso(await ctx.time()),
                                       "told": told}][-KEPT:])
    return {"recorded": True, "told": told}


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
    push = new["push"]
    promoted = await ctx.get("pr", type_hint=dict)
    forwarded = False
    if promoted:
        # The forward only acks a pending wake at once. The push still waits on the branch for the poller, which
        # moves it to the PR at its sha: the PR may have merged unseen, and the branch been reused for a new one.
        got = await ctx.object_call(subscribe, key=promoted["url"], arg={"sub": as_sub(new), "take": False, "branch": True})
        forwarded = got["changed"]
        if got.get("ended"):
            ctx.clear("pr")
        elif push["at"] > promoted["at"]:
            ctx.set("pr", dict(promoted, at=push["at"]))
    subs = await entries_of(ctx)
    old = next((s["push"] for s in subs if s["owner"] == new["owner"] and s.get("push")), None)
    merged = None if old and (old == new["push"] or old["at"] > new["push"]["at"]) else merge(subs, new)
    if merged is None:
        return {"changed": forwarded}
    ctx.set("subscribers", merged)
    prune_later(ctx, push)
    watch_key(ctx, f"https://github.com/{key[1]}/tree/{key[2]}")
    return {"changed": True}


def prune_later(ctx, push):
    ctx.object_send(branch_prune, key=ctx.key(), arg=None, send_delay=PRUNE,
                    idempotency_key=f"prune:{ctx.key()}:{push['sha']}:{push['at']}")


@branch.handler(name="prune")
async def branch_prune(ctx: restate.ObjectContext) -> None:
    subs = await ctx.get("subscribers", type_hint=list) or []
    promoted = await ctx.get("pr", type_hint=dict)
    last = max([s["push"]["at"] for s in subs if s.get("push")] + ([promoted["at"]] if promoted else []), default=None)
    if last is None or await ctx.time() < last + PRUNE.total_seconds():
        return
    key = BRANCH_KEY.fullmatch(ctx.key())
    tree = f"https://github.com/{key[1]}/tree/{key[2]}"
    ctx.clear_all()
    ctx.object_send(poller_remove, key=login_of(tree), arg={"key": tree}, idempotency_key=f"remove:{tree}:{last}")


@poller.handler(name="add")
async def poller_add(ctx: restate.ObjectContext, arg: dict) -> None:
    key = arg.get("key") if isinstance(arg, dict) else None
    full = not isinstance(arg, dict) or arg.get("full") is not False
    if not isinstance(key, str) or pr_key(key) != key and (not full or not TREE_KEY.fullmatch(key)):
        raise restate.TerminalError(f"Poller.add: {arg!r} is not {{\"key\": <pr_key or tree URL>}} "
                                    'or {"key": <pr_key>, "full": false}')
    if full:
        keys = await ctx.get("keys", type_hint=list) or []
        if key not in keys:
            ctx.set("keys", sorted([*keys, key]))
    else:
        # lifecycle: {pr_key: its last state, or null before a read}; MERGED is final, so it is never read again
        lifecycle = await ctx.get("lifecycle", type_hint=dict) or {}
        if key not in lifecycle:
            ctx.set("lifecycle", {**lifecycle, key: None})
    from .poller import begin
    await begin(ctx)


@poller.handler()
async def hurry(ctx: restate.ObjectContext) -> None:
    from .poller import HOT, schedule
    due, now = await ctx.get("due", type_hint=float), await ctx.time()
    if due is not None and due > now + HOT.total_seconds():
        schedule(ctx, await ctx.get("slot", type_hint=int) + 1, now, HOT)


@poller.handler(name="remove")
async def poller_remove(ctx: restate.ObjectContext, arg: dict) -> None:
    keys = await ctx.get("keys", type_hint=list) or []
    if isinstance(arg, dict) and arg.get("key") in keys:
        ctx.set("keys", [k for k in keys if k != arg["key"]])

