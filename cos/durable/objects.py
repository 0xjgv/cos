import json
import os
import re
import sys
import time
from datetime import timedelta
from pathlib import Path
from typing import Literal, NotRequired, TypedDict

import restate
from restate.serde import BytesSerde

from ..bin.identities import conversation
from ..bin.ingress import Subscriber, deliver_s, subscribers, walk, watched
from ..bin.keys import change_key, change_ref, is_pr
from ..bin.prstate import check_facts, derive, prior, superseded, wake_due

sys.path.append(str(Path(__file__).resolve().parents[1] / "bin"))
import effects
import machine

RETENTION = timedelta(days=8)
PRUNE = timedelta(days=7)
BACKOFF_MAX = timedelta(hours=1)
RUN = restate.RunOptions(max_attempts=3, max_duration=timedelta(minutes=2))
KEPT = 20
BRANCH_KEY = re.compile(r"([\w-][\w.-]*/[\w.-]+) (\S+)", re.ASCII)
TREE_KEY = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/tree/\S+", re.ASCII)
RESULTS = ("delivered", "failed", "unread")
REPLIES = ("delivered", "resumed", "failed", "unknown")
# A close request's replies, by its key: a close_idle's host answers busy while the lead's pane may be mid-turn.
CLOSE_REPLIES = {"close": ("delivered", "failed", "unknown"), "close_idle": ("delivered", "failed", "unknown", "busy")}
# Where a subscriber's session runs, from its hooks: its machine's Reason person, its Rex pane and its cwd.
WHERE = ("person", "pane", "cwd")
VERDICTS = ("approve", "reject", "note")
NOTICES = ("delivered", "gone", "missed")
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
    # The wake reached its session as it started (deliver's resume, or PR.session's packet for its SessionStart
    # hook), so the conversation holds it: a later resume of that session does not print it again.
    started: NotRequired[bool]


class EndNotice(TypedDict):
    s: dict
    cycle: str
    pr: str
    end: str
    person: str
    pane: str
    cwd: str


class EndReport(TypedDict):
    owner: str
    end: str
    ok: bool
    notice: NotRequired[Literal["delivered", "gone", "missed"]]


pr = restate.VirtualObject("PR", idempotency_retention=RETENTION)
branch = restate.VirtualObject("Branch", idempotency_retention=RETENTION)
poller = restate.VirtualObject("Poller", idempotency_retention=RETENTION)


def iso(seconds):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds))


def subscriber(sub, since) -> Subscriber:
    push = sub.get("push") if isinstance(sub, dict) else None
    if not isinstance(sub, dict) or not conversation(sub.get("conv")) or not (
            push is None or isinstance(push, dict) and isinstance(push.get("sha"), str) and push["sha"]
            and isinstance(push.get("at"), int)) or not all(
            isinstance(sub.get(name) or "", str) for name in ("address", "worktree", "via", *WHERE)):
        raise restate.TerminalError(f"not a subscriber: {sub!r}")
    return {"owner": sub["conv"], "conv": sub["conv"],
            "address": sub.get("address") or "", "worktree": sub.get("worktree") or "", "via": sub.get("via") or "",
            **{name: sub.get(name) or "" for name in WHERE},
            "status": "active", "since": since, "push": push and {"sha": push["sha"], "at": push["at"]}, "offline": None}


def as_sub(s):
    return {k: s[k] for k in ("conv", "address", "worktree", "via", "push", *WHERE) if k in s}


def location(sub: Subscriber):
    """Where deliver finds the subscriber's session: its machine's Reason person, its pane and its cwd."""
    return {name: sub[name] for name in WHERE}


def where(new, old):
    """The session's machine, pane and cwd: new's when its hook read them (it names a person), else old's."""
    return {name: (new if new.get("person") else old).get(name) or "" for name in WHERE}


async def entries_of(ctx):
    return subscribers({"subscribers": await ctx.get("subscribers", type_hint=list) or []})


def merge(subs, new, take=False):
    i = next((i for i, s in enumerate(subs) if s["owner"] == new["owner"]), None)
    if i is None:
        entry, rest = new, subs
    else:
        old, rest = subs[i], subs[:i] + subs[i + 1:]
        push = new["push"] if new["push"] and (old.get("push") or {}).get("at", -1) <= new["push"]["at"] \
            else old.get("push")
        declined = old["status"] == "declined" and not take
        entry = dict(old, conv=new["conv"], address=new["address"] or old["address"],
                     worktree=new["worktree"] or old["worktree"], **where(new, old), push=push,
                     status="declined" if declined else "active",
                     via="watch" if new["via"] == "watch" else old["via"], offline=old.get("offline") if declined else None)
    if i is not None and not take:
        merged = subs[:i] + [entry] + subs[i + 1:]
    elif take:
        merged = [entry, *rest]
    else:
        merged = [*rest, entry]
    return None if merged == subs else merged


def pr_label(key):
    ref = change_ref(key)
    return "{}/{}#{}".format(*ref[1]) if ref and ref[0] == "pr" else key


def login_of(key):
    return key.split("/", 4)[3]


def watch_key(ctx, key):
    ctx.object_send(poller_add, key=login_of(key), arg={"key": key}, idempotency_key=f"add:{key}:{ctx.request().id}")


def unwatch_key(ctx):
    ctx.object_send(poller_remove, key=login_of(ctx.key()), arg={"key": ctx.key()},
                    idempotency_key=f"remove:{ctx.key()}:{ctx.request().id}")


async def back_off(ctx, key, who):
    """who's offer of the wake key went failed or unread: the PR offers it that wake again at a read no sooner than
    COS_POLL_HOT_S seconds later, doubling with each miss up to BACKOFF_MAX. A new wake key starts over."""
    from .poller import HOT
    b = await ctx.get("backoff", type_hint=dict) or {}
    to = b["to"] if b.get("key") == key else {}
    n = (to.get(who) or {}).get("n", 0) + 1
    until = await ctx.time() + min(HOT.total_seconds() * 2 ** min(n - 1, 20), BACKOFF_MAX.total_seconds())
    ctx.set("backoff", {"key": key, "to": {**to, who: {"n": n, "until": until}}})


async def forgive(ctx, who):
    """who answered, or showed up live: its next offer goes at once."""
    b = await ctx.get("backoff", type_hint=dict)
    if not b or who not in b["to"]:
        return
    to = {k: v for k, v in b["to"].items() if k != who}
    ctx.set("backoff", dict(b, to=to)) if to else ctx.clear("backoff")


async def backed_off(ctx, key, target):
    b = await ctx.get("backoff", type_hint=dict) or {}
    return b.get("key") == key and (b["to"].get(target) or {}).get("until", 0) > await ctx.time()


def ack_delay():
    try:
        seconds = os.environ.get("COS_ACK_S")
        return timedelta(seconds=float(seconds)) if seconds else timedelta(minutes=int(os.environ.get("COS_ACK_MIN") or 15))
    except ValueError:
        return timedelta(minutes=15)


def lookup(conv: str) -> dict:
    address = effects.conversation_address(conv, timeout=60)
    return {"read": address is not effects.READ_FAILED, "address": address if isinstance(address, str) else ""}


def ask(person: str, request: dict) -> str:
    to = f"{person}/cos-actions"
    for _ in range(5):
        ok, _, err = effects.run(effects.REASON, "send", to, json.dumps(request), timeout=60)
        if ok:
            return ""
        time.sleep(1)
    return f"reason-network send to {to} failed: {' '.join(err.split())[-200:]}"


async def deliver(ctx, person: str, request: dict) -> dict:
    reply_to, answer = ctx.awakeable(serde=BytesSerde())
    unknown = lambda why: {"id": request["id"], "result": "unknown", "why": why}
    failed = await ctx.run_typed("deliver", ask, RUN, person, dict(request, reply=reply_to))
    if failed:
        return unknown(failed)
    wait = deliver_s()
    got, body = await restate.select(reply=answer, timeout=ctx.sleep(timedelta(seconds=wait)))
    if got != "reply":
        return unknown(f"no reply from {person}/cos-actions within {wait} s")
    try:
        reply = json.loads(body)
    except ValueError:
        reply = None
    kind = next((k for k in CLOSE_REPLIES if k in request), None)
    if not isinstance(reply, dict) or reply.get("id") != request["id"] \
            or reply.get("result") not in CLOSE_REPLIES.get(kind, REPLIES) or not isinstance(reply.get("why"), str):
        return unknown(f"{person}/cos-actions sent no deliver reply")
    gone = {"gone": True} if reply.get("gone") is True else {}
    return {"id": reply["id"], "result": reply["result"], "why": reply["why"], **gone}


def send(address: str, text: str) -> bool:
    return effects.run(effects.REASON, "send", address, text, timeout=60)[0]


def my_person() -> str:
    who = effects.read_json(lambda d: isinstance(d, dict) and isinstance(d.get("sessions"), list),
                            effects.REASON, "who", "--json", timeout=60)
    me = who and who.get("person")
    return me if isinstance(me, str) else ""


def popup(text: str) -> bool:
    to = machine.notify_to() or my_person()
    return bool(to) and effects.run(effects.REASON, "send", "--notify", to, text, timeout=60)[0]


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


def held(state, me):
    """me's entry when it holds the PR's pending wake: it owns the PR, is active on it, and the wake was delivered to it
    (a pending with no phase was). Else None."""
    pending = state.get("pending") or {}
    entry = next((s for s in subscribers(state) if s["owner"] == me), None)
    return entry if entry and entry["status"] == "active" and state.get("owner") == me and pending.get("to") == me \
        and pending.get("phase", "delivered") == "delivered" else None


def offline(subs, owner, why, at):
    return [dict(s, status="offline", offline={"why": why, "at": at}) if s["owner"] == owner and s["status"] != "declined"
            else s for s in subs]


def footer_next(rest):
    return (rest[0]["address"] or rest[0]["owner"]) if rest else "none"


def wake_text(key, base, nxt):
    return (f"{base}\nYou own this wake. Next if you don't answer: {nxt}.\n"
            f'Nothing to push? Answer with cos ack {key} "<why>"; add --ask to put a question to your human.\n'
            f"cos unwatch {key} stops these.")


async def nobody(ctx, key, wake_key, base, subs):
    ctx.clear("owner")
    ctx.clear("pending")
    missed = {"key": wake_key, "packet": base}
    if await ctx.get("missed", type_hint=dict) != missed:
        ctx.set("missed", missed)
        ctx.set("wake", missed)
    sha, flags = wake_key.split("/")[:2]
    notified = await ctx.get("notified", type_hint=dict) or {}
    gone = sorted((s for s in subs if s["status"] == "offline"),
                  key=lambda s: -((s.get("push") or {}).get("at") or 0))
    if sha in notified or not gone:
        return False
    hints = [effects.resume_hint({"fields": {"owner": s["conv"], "cwd": s["worktree"]}}) for s in gone]
    text = f"cos {key} needs {flags.replace('+', ' ')} and no subscriber can take it. Reopen one: " + "; ".join(hints)
    if await ctx.run_typed(f"popup:{sha}", popup, RUN, text):
        ctx.set("notified", keep(notified, sha, True))
    return False


async def offer(ctx, wake, tried=(), failover=False, first=None):
    """Offers the wake to the next candidate (walk), first first. A candidate backed off from this wake (back_off), other
    than first, is skipped when its offer failed (offline), and, but in a failover, holds the wake when it went unread
    (active): nothing is offered and the next read due for it tries again. A failover never holds: the reads skip a
    delivered wake key, so nothing would try it again."""
    from .owner import offer as owner_offer
    key, subs = ctx.key(), await entries_of(ctx)
    found = [s for s in walk(subs, await ctx.get("owner", type_hint=str), tried, first)
             if s["owner"] == first or s["status"] == "active" or not await backed_off(ctx, wake["key"], s["owner"])]
    if not found:
        return await nobody(ctx, key, wake["key"], wake["packet"], subs)
    if not failover and found[0]["owner"] != first and await backed_off(ctx, wake["key"], found[0]["owner"]):
        ctx.clear("pending")
        return False
    target, gen = found[0], ctx.request().id
    ctx.set("wake", wake)
    pending: Pending = {"key": wake["key"], "to": target["owner"], "at": iso(await ctx.time()), "gen": gen,
                        "phase": "offered", "tried": list(tried), **({"failover": True} if failover else {})}
    ctx.set("pending", pending)
    last = await ctx.get("last", type_hint=dict) or {}
    ctx.object_send(owner_offer, key=target["owner"], arg={
        "pr": key, "key": wake["key"], "gen": gen, "packet": wake["packet"], "next": footer_next(found[1:]),
        "s": last if last.get("wake_key") == wake["key"] else None, **location(target)},
        idempotency_key=f"offer:{key}:{wake['key']}:{target['owner']}:{gen}")
    return True


async def assign(ctx, owner, pending: Pending):
    key = ctx.key()
    ctx.set("owner", owner)
    ctx.set("delivered", keep(await ctx.get("delivered", type_hint=dict) or {}, pending["key"], owner))
    ctx.set("pending", pending)
    ctx.clear("missed")
    ctx.object_send(timeout, key=key, arg=pending, send_delay=ack_delay(),
                    idempotency_key=f"timeout:{key}:{pending['key']}:{owner}:{pending['gen']}")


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
        looked = await ctx.run_typed(f"addr:decide:{sha}:{target['owner']}", lookup, RUN, target["conv"]) \
            if target["conv"] else {"address": ""}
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
    for sub in subs:
        if sub["status"] == "declined" or sub["owner"] in told or sub["owner"] in telling:
            continue
        notice: EndNotice = {"s": s, "cycle": cycle, "pr": key, "end": now, **location(sub)}
        ctx.object_send(owner_observe, key=sub["owner"], arg=notice,
                        idempotency_key=f"oobserve:{sub['owner']}:{cycle}:{key}")
        telling = {**telling, sub["owner"]: notice["end"]}
    if telling:
        ctx.set("telling", telling)
    ctx.clear("pending")
    ctx.clear("missed")
    ctx.clear("backoff")
    await close(ctx, subs, told, telling, now)


def reap_later(ctx, who, told, notice, by):
    """Once who was told of the PR's end (at told), Owner.reap closes the ledger task who leads on it, if any, on
    who's machine as soon as its turn is over: while its pane may be mid-turn that machine answers busy and the Owner
    asks again each minute, until by, the bound (epoch seconds, an ack delay after PR.report took the notice), when
    the close runs whatever the pane reads. notice is how the notice went (delivered, gone, or missed: a failed send,
    a session elsewhere, or a report from before notice was kept); the host leaves a missed one, or a gone lead back
    by then, to the task's driver."""
    from .owner import reap as owner_reap
    ctx.object_send(owner_reap, key=who, arg={"pr": ctx.key(), "told": told, "notice": notice, "by": by},
                    idempotency_key=f"reap:{ctx.key()}:{who}:{told}")


async def close(ctx, subs, told, telling, now):
    if telling or any(s["status"] != "declined" and s["owner"] not in told for s in subs):
        return
    ctx.set("ended", {"at": now})
    ctx.object_send(pr_prune, key=ctx.key(), arg={"at": now}, send_delay=PRUNE, idempotency_key=f"prune:{ctx.key()}:{now}")
    unwatch_key(ctx)


@pr.handler()
async def subscribe(ctx: restate.ObjectContext, arg: dict) -> dict:
    url = ctx.key()
    if not is_pr(url) or change_key(url) != url or not isinstance(arg, dict):
        raise restate.TerminalError(f"PR.subscribe: {url} is not a PR's change key, or {arg!r} is not an object")
    new = subscriber(arg.get("sub"), iso(await ctx.time()))
    take = arg.get("take") is True
    subs, ended = await entries_of(ctx), await ctx.get("ended", type_hint=dict)
    if arg.get("branch") is True and (not subs or ended):
        return {"changed": False, "ended": True}
    me = new["owner"]
    # cos watchdog's subscribe only fills a gap: its read may be older than the entry's own push or watch.
    if new["via"] == "ledger" and any(s["owner"] == me for s in subs):
        return {"changed": False}
    await forgive(ctx, me)
    merged = merge(subs, new, take)
    owner = await ctx.get("owner", type_hint=str)
    owns = take and owner != me
    before = next((s["push"]["at"] for s in subs if s["owner"] == me and s.get("push")), -1)
    pushed = bool(new["push"]) and new["push"]["at"] > before
    pending = await ctx.get("pending", type_hint=dict)
    acks = pushed and owner == me and pending is not None and pending.get("phase") != "offered"
    missed = await ctx.get("missed", type_hint=dict)
    # The session the missed wake went to answers it with a push of another head: it worked on it past its ack timer.
    # Only the push cos claim-hook sends as it happens (Branch.subscribe's forward: branch) counts; one Branch.promote
    # carries may predate the wake.
    answered = pushed and arg.get("branch") is True and bool(missed) \
        and missed["key"].split("/", 1)[0] != new["push"]["sha"] \
        and (await ctx.get("delivered", type_hint=dict) or {}).get(missed["key"]) == me
    # An ended PR left the poller: a subscribe reads it again, in case it reopened.
    if merged is None and not owns and not acks and not missed and not ended:
        return {"changed": False}
    if merged is not None:
        ctx.set("subscribers", merged)
    if answered:
        ctx.clear("missed")
        # An offer of the answered wake to another subscriber goes too, so its report hands it to nobody.
        if pending is not None and pending["key"] == missed["key"]:
            ctx.clear("pending")
            pending = None
        missed = None
    if owns:
        ctx.set("owner", me)
    if acks or owns and pending is not None and pending["to"] != me:
        ctx.clear("pending")
    wake = await ctx.get("wake", type_hint=dict)
    if owns and pending is not None and pending["to"] != me and wake and wake["key"] == pending["key"]:
        offered = await offer(ctx, wake, first=me)
    else:
        offered = bool(missed) and pending is None and await offer(ctx, missed, first=me)
    if merged is None and not owns and not acks and not offered and not ended:
        return {"changed": False}
    watch_key(ctx, url)
    return {"changed": True}


@pr.handler()
async def decline(ctx: restate.ObjectContext, arg: dict) -> dict:
    conv = arg.get("conv") if isinstance(arg, dict) else None
    if not isinstance(arg, dict) or not (conv is None or conversation(conv)):
        raise restate.TerminalError(f"PR.decline: {arg!r} is not {{\"conv\": <conversation or null>}}")
    subs = await entries_of(ctx)
    declined = [dict(s, status="declined") if conv in (None, s["owner"]) else s for s in subs]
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
async def ack(ctx: restate.ObjectContext, arg: dict) -> dict:
    """cos ack, {conv, reason, ask}: the session answers the wake it holds (held()) with no push. The wake is no longer
    pending, so its ack timer fails nobody over, and its key stays delivered, so the same state does not wake it again;
    it stays the owner. ask pops the human up once with reason as its question. Kept in acks, the last KEPT, where
    derive reads it as answering the PR comments its key names at its head; the Poller is hurried to read them so.
    A late ack, after its ack timer set the wake missed (nothing pending, the missed key delivered to conv, its entry
    not declined), counts too: the entry is active again and the owner, missed is cleared, and its row is late."""
    conv, reason, ask = (arg.get(k) for k in ("conv", "reason", "ask")) if isinstance(arg, dict) else (None,) * 3
    if not conversation(conv) or not isinstance(reason, str) or not reason.strip() or not isinstance(ask, bool) \
            or set(arg) != {"conv", "reason", "ask"}:
        raise restate.TerminalError(f"PR.ack: {arg!r} is not {{conv, reason, ask}} with a non-blank reason")
    key, pending, subs = ctx.key(), await ctx.get("pending", type_hint=dict), await entries_of(ctx)
    entry = held({"owner": await ctx.get("owner", type_hint=str), "pending": pending, "subscribers": subs}, conv)
    missed = None if entry or pending else await ctx.get("missed", type_hint=dict)
    if missed and (await ctx.get("delivered", type_hint=dict) or {}).get(missed["key"]) == conv:
        entry = next((s for s in subs if s["owner"] == conv and s["status"] != "declined"), None)
    if not entry:
        return {"acked": False}
    popped = None
    if ask:
        hint = effects.resume_hint({"fields": {"owner": conv, "cwd": entry.get("worktree")}})
        popped = await ctx.run_typed("popup", popup, RUN, f"cos {key}: {entry.get('address') or conv} asks you: "
                                                         f"{reason} (its session: {hint})")
    if missed:
        ctx.set("subscribers", mark(subs, conv, status="active", offline=None))
        ctx.set("owner", conv)
        ctx.clear("missed")
    else:
        ctx.clear("pending")
    await forgive(ctx, conv)
    wake_key = (missed or pending)["key"]
    row = {"key": wake_key, "conv": conv, "reason": reason, "ask": ask, "popped": popped,
           "at": iso(await ctx.time()), **({"late": True} if missed else {})}
    ctx.set("acks", [*(await ctx.get("acks", type_hint=list) or []), row][-KEPT:])
    ctx.object_send(hurry, key=login_of(key), arg=None, idempotency_key=f"hurry:{key}:{ctx.request().id}")
    return {"acked": True, "key": wake_key, "popped": popped}


@pr.handler()
async def observe(ctx: restate.ObjectContext, arg: dict) -> None:
    facts = arg.get("facts") if isinstance(arg, dict) else None
    key = ctx.key()
    last, wait = await ctx.get("last", type_hint=dict), await ctx.get("no_checks", type_hint=dict)
    acks, now = await ctx.get("acks", type_hint=list), await ctx.time()
    try:
        s = derive(check_facts(facts), prior(last, wait, acks), now)
    except Exception as exc:
        # A retry derives the same facts again: it would hold the object's queue, subscribe and ack behind it.
        raise restate.TerminalError(f"PR.observe: {key}: {arg!r} is not {{facts, cycle}} with a change's facts "
                                    f"it derives a state from: {exc!r}") from None
    if superseded(last, s):
        return
    # Beside the state, derived from the facts alone: when it was read, and the login that read it (states' viewer).
    ctx.set("last", dict(s, read_at=iso(now), **({"viewer": facts["viewer"]} if "viewer" in facts else {})))
    # The head's no-checks wait: an open read with no checks keeps it (a new head's starts over), one with checks ends
    # it, and a merged or closed read leaves it, so a PR reopened at its head resumes it.
    if s["state"] == "OPEN" and "no_checks_since" in s:
        ctx.set("no_checks", {"sha": s["sha"], "no_checks_since": s["no_checks_since"]})
    elif s["state"] == "OPEN":
        ctx.clear("no_checks")
    if s["state"] == "OPEN" and not s["flags"]:
        ctx.clear("settle")
    cycle = arg.get("cycle") if isinstance(arg.get("cycle"), str) else ctx.request().id
    if s["state"] in ("MERGED", "CLOSED"):
        ctx.clear("ready")
        if await ctx.get("ended", type_hint=dict):
            unwatch_key(ctx)
        else:
            await end(ctx, s, cycle)
        return
    if any([await ctx.get(name, type_hint=dict) for name in ("ended", "told", "telling")]):
        for name in ("ended", "told", "telling", "delivered"):
            ctx.clear(name)
    await ready(ctx, s)
    await duty(ctx, s, cycle)
    if not s["flags"]:
        ctx.clear("missed")
        ctx.clear("pending")
        ctx.clear("backoff")
        return
    wake_key = s["wake_key"]
    if (await ctx.get("backoff", type_hint=dict) or {}).get("key", wake_key) != wake_key:
        ctx.clear("backoff")
    if wake_key in (await ctx.get("delivered", type_hint=dict) or {}):
        return
    pending = await ctx.get("pending", type_hint=dict)
    same = pending is not None and pending["key"] == wake_key
    # shortcut: an offer an earlier build's lead Owner (<ledger>/<task>) held is never answered, so it is made
    # again; delete it once `cos durable status` on the orchestrator counts no `pending to`.
    if same and pending.get("phase") == "offered" and conversation(pending["to"]):
        return
    tried = pending.get("tried", []) if same else []
    ctx.clear("pending")
    if not await settled(ctx, key, s):
        return
    wake = await ctx.get("wake", type_hint=dict)
    base = wake["packet"] if wake and wake["key"] == wake_key else await ctx.run_typed(
        f"packet:{wake_key}", build_packet, RUN, s)
    await offer(ctx, {"key": wake_key, "packet": base}, tried, same and pending.get("failover", False))


@pr.handler()
async def report(ctx: restate.ObjectContext, arg: dict) -> None:
    """An Owner's answer to an offer, {owner, key, gen, result, why, address, started}: delivered makes it the owner
    and arms its ack timer (started: its machine resumed it with the wake); failed marks it offline with why and
    offers the wake to the next; unread (its machine replied unknown, or not at all) leaves the wake to the next
    read, or, in a failover, to a retry timer. Or to an end notice, {owner, end: true, ok}. A report for any other
    offer than the pending one changes nothing."""
    who = arg.get("owner") if isinstance(arg, dict) else None
    if not isinstance(who, str) or not conversation(who):
        raise restate.TerminalError(f"PR.report: {arg!r} names no Owner")
    if "end" in arg:
        if not isinstance(arg["end"], str) or not isinstance(arg.get("ok"), bool) \
                or arg.get("notice", "missed") not in NOTICES:
            raise restate.TerminalError(f"PR.report: {arg!r} is not {{owner, end: <its end's at>, ok}}")
        telling = await ctx.get("telling", type_hint=dict) or {}
        if telling.get(who) != arg["end"]:
            return
        telling = {k: v for k, v in telling.items() if k != who}
        if telling:
            ctx.set("telling", telling)
        else:
            ctx.clear("telling")
        told, at, subs = await ctx.get("told", type_hint=dict) or {}, await ctx.time(), await entries_of(ctx)
        now = iso(at)
        if arg["ok"]:
            told = {**told, who: now}
            ctx.set("told", told)
            reap_later(ctx, who, now, arg.get("notice", "missed"), at + ack_delay().total_seconds())
        await close(ctx, subs, told, telling, now)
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
    if entry is None or entry["status"] == "declined":
        await offer(ctx, wake, tried, failover)
    elif result == "delivered":
        ctx.set("subscribers", mark(subs, who, status="active", offline=None, address=address or entry["address"]))
        await forgive(ctx, who)
        started = {"started": True} if arg.get("started") is True else {}
        await assign(ctx, who, dict(pending, phase="delivered", **started))
    elif result == "failed":
        ctx.set("subscribers", offline(subs, who, why, iso(await ctx.time())))
        await back_off(ctx, key, who)
        await offer(ctx, wake, tried, failover)
    elif failover:
        await back_off(ctx, key, who)
        pending = dict(pending, phase="retry")
        ctx.set("pending", pending)
        ctx.object_send(timeout, key=ctx.key(), arg=pending, send_delay=ack_delay(),
                        idempotency_key=f"timeout:{ctx.key()}:{key}:{who}:retry:{gen}")
    else:
        await back_off(ctx, key, who)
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
    await offer(ctx, wake, tried, failover=True, first=pending["to"] if phase == "retry" else None)


@pr.handler()
async def session(ctx: restate.ObjectContext, arg: dict) -> dict:
    """A session's hook, {conv, live}. live: false (a clean SessionEnd) marks its entry offline and hands a wake it
    holds to the next candidate at once. live: true (SessionStart resume), with the session's person, pane and cwd,
    records them, marks an offline entry active and, with missed and no owner, gives it the missed wake, or gives it
    again a wake it holds (held()) unacked that reached its last process while it ran, which may have died before it
    read it: the hook prints the packet this returns, which is the delivery, and the ack timer starts over."""
    conv = arg.get("conv") if isinstance(arg, dict) else None
    live = arg.get("live") if isinstance(arg, dict) else None
    extra = set(arg) - {"conv", "live"} if isinstance(arg, dict) else set()
    if not isinstance(live, bool) or not conversation(conv) or extra - set(WHERE if live else ()) \
            or not all(isinstance(arg.get(k) or "", str) for k in WHERE):
        raise restate.TerminalError(f"PR.session: {arg!r} is not {{\"conv\": <conversation>, \"live\": <bool>}}, "
                                    "with its person, pane and cwd when live")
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
    me = conv
    entry = next((s for s in subs if s["owner"] == me), None)
    status = entry["status"] if entry else None
    if status not in ("active", "offline"):
        return {"changed": False, "packet": None}
    await forgive(ctx, me)
    at = where(arg, entry)
    moved = any(at[k] != (entry.get(k) or "") for k in WHERE)
    if status == "offline" or moved:
        subs = mark(subs, me, status="active", offline=None, **at)
        ctx.set("subscribers", subs)
    missed = await ctx.get("missed", type_hint=dict)
    pending, wake = await ctx.get("pending", type_hint=dict), await ctx.get("wake", type_hint=dict)
    again = bool(held({"owner": owner, "pending": pending, "subscribers": subs}, me)) and not pending.get("started") \
        and bool(wake) and wake["key"] == pending["key"]
    if not again and (not missed or owner):
        return {"changed": status == "offline" or moved, "packet": None}
    gen, nxt = ctx.request().id, footer_next(walk(subs, me, tried=[me]))
    wake = wake if again else missed
    ctx.set("wake", wake)
    resumed: Pending = dict(pending, at=now, gen=gen, started=True) if again else {
        "key": missed["key"], "to": me, "at": now, "gen": gen, "phase": "delivered", "tried": [], "started": True}
    # A new gen: the timer the earlier delivery armed no longer matches the pending wake, so it does nothing.
    await assign(ctx, me, resumed)
    from .owner import offer as owner_offer
    ctx.object_send(owner_offer, key=me, arg={"pr": key, "key": wake["key"], "gen": gen, "packet": wake["packet"],
                                              "next": nxt, "s": None, "delivered": True},
                    idempotency_key=f"offer:{key}:{wake['key']}:{me}:{gen}:resumed")
    return {"changed": True, "packet": wake_text(key, wake["packet"], nxt)}


@pr.handler(name="prune")
async def pr_prune(ctx: restate.ObjectContext, arg: dict) -> None:
    ended = await ctx.get("ended", type_hint=dict)
    subs = await entries_of(ctx)
    if ended and isinstance(arg, dict) and arg.get("at") == ended["at"]:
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
        # This exclusive handler awaits PR.subscribe while it holds the branch's key, so no PR handler may await an
        # exclusive Branch handler, or the two keys deadlock.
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
    subs = await entries_of(ctx)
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
    if not isinstance(key, str) or not (is_pr(key) and change_key(key) == key or TREE_KEY.fullmatch(key)):
        raise restate.TerminalError(f"Poller.add: {arg!r} is not {{\"key\": <a PR's change key or tree URL>}}")
    keys = await ctx.get("keys", type_hint=list) or []
    if key not in keys:
        ctx.set("keys", sorted([*keys, key]))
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

