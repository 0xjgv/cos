import json
import re
import sys
import time
from datetime import timedelta
from pathlib import Path
from typing import Literal, NotRequired, TypedDict

import restate
from restate.serde import BytesSerde

from ..bin.identities import conversation
from ..bin.ingress import (LEGACY, LIVE, OFFER, Subscriber, ack_s, answered_by, answers, current, deliver_s,
                           held, subscribers, wakes_of, walk, watched)
from ..bin.prstate import epoch, flags_since, no_checks, packet_source, pr_key, wake_due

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
# Where a subscriber's session runs, from its hooks: its machine's Reason person, its Rex pane and its cwd.
WHERE = ("person", "pane", "cwd")
VERDICTS = ("approve", "reject", "note")
NOTICES = ("delivered", "gone", "missed")
REJECTED = ("cos decide: the human rejected your PR {url} @ {sha}: {reason}\n"
            "Treat it as a review that requested changes: fix what it names, push once, then end your turn.")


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
    return "/".join(key.split("/")[3:5]) + "#" + key.rsplit("/", 1)[1]


def login_of(key):
    return key.split("/", 4)[3]


def watch_key(ctx, key):
    ctx.object_send(poller_add, key=login_of(key), arg={"key": key}, idempotency_key=f"add:{key}:{ctx.request().id}")


def unwatch_key(ctx):
    ctx.object_send(poller_remove, key=login_of(ctx.key()), arg={"key": ctx.key()},
                    idempotency_key=f"remove:{ctx.key()}:{ctx.request().id}")


async def load(ctx) -> dict:
    """The PR's wake records (ingress.wakes_of); the fields an earlier build kept them in go once `wakes` holds what
    they built, so a shared read (PR.get) finds the one or the other, the same records either way."""
    state = {name: await ctx.get(name) for name in ("wakes", *LEGACY)}
    wakes = wakes_of(state)
    if any(state[name] is not None for name in LEGACY):
        await save(ctx, wakes)
        for name in LEGACY:
            ctx.clear(name)
    return wakes


async def save(ctx, wakes):
    """Writes wakes in their order, oldest first: the last KEPT, and the current key's (the last read's) and the live
    one's however old."""
    current_key = (await ctx.get("last", type_hint=dict) or {}).get("wake_key")
    items = list(wakes.items())
    kept = [(k, r) for i, (k, r) in enumerate(items)
            if i >= len(items) - KEPT or k == current_key or r["phase"] in LIVE]
    if kept != list((await ctx.get("wakes", type_hint=dict) or {}).items()):
        ctx.set("wakes", dict(kept)) if kept else ctx.clear("wakes")


def phased(rec, phase, **fields):
    """rec in phase, without the live offer or the answer of its phase before, with fields."""
    return {**{k: v for k, v in rec.items() if k not in (*OFFER, "answered")}, "phase": phase, **fields}


def answer(wakes, key, by, how, at, sha):
    wakes[key] = answered_by(wakes[key], by, how, int(at), sha)


def back_off(rec, who, now):
    """rec with who backed off after its offer went failed or unread: the PR offers it that wake again at a read no
    sooner than COS_POLL_HOT_S seconds later, doubling with each miss up to BACKOFF_MAX."""
    from .poller import HOT
    n = (rec["backoff"].get(who) or {}).get("n", 0) + 1
    until = now + min(HOT.total_seconds() * 2 ** min(n - 1, 20), BACKOFF_MAX.total_seconds())
    return dict(rec, backoff={**rec["backoff"], who: {"n": n, "until": until}})


def forgive(wakes, who):
    """who answered, or showed up live: its next offer of each wake goes at once."""
    for key, rec in wakes.items():
        if who in rec["backoff"]:
            wakes[key] = dict(rec, backoff={k: v for k, v in rec["backoff"].items() if k != who})


def began(rec, who, now):
    """When who's ack delay for the wake rec began: now when who took it (taker), else at its read while that was
    still inside the ack delay when the live offer went (its at), so a wake that reaches it again keeps the deadline it
    had, else now."""
    read = rec["read"].get(who)
    return read if read is not None and who != rec.get("taker") and read + ack_s() > (epoch(rec.get("at")) or now) \
        else now


def left(subs, convs):
    """Those of convs whose session left the PR, by a clean end or no ack: no offer goes to them until their resume or
    cos watch brings them back. One whose delivery failed is offered again once its backoff is up."""
    return [s["owner"] for s in subs if s["owner"] in convs and s["status"] == "offline"
            and (s.get("offline") or {}).get("why") != "deliver failed"]


def late(rec, subs, tried, first, now):
    """The sessions the wake rec reached, but first and those tried, whose ack delay ran out on a read since they last
    came back live (back), or that left: no offer of it goes to them."""
    gone, back = left(subs, rec["read"]), rec.get("back") or {}
    return [c for c, at in rec["read"].items() if c != first and c not in tried
            and (at + ack_s() <= now and at >= back.get(c, 0) or c in gone)]


def backed_off(rec, who, now):
    return (rec["backoff"].get(who) or {}).get("until", 0) > now


def ack_delay():
    return timedelta(seconds=ack_s())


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
    if not isinstance(reply, dict) or reply.get("id") != request["id"] or reply.get("result") not in REPLIES \
            or not isinstance(reply.get("why"), str):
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


async def built(ctx, rec, s):
    """rec with its packet built from the read s, kept from an earlier read with the same inputs (packet_source), so
    an offer or a handoff carries what the PR says now."""
    source = packet_source(s)
    if rec["packet"] and rec.get("source") == source:
        return rec
    return dict(rec, packet=await ctx.run_typed(f"packet:{s['wake_key']}", build_packet, RUN, s), source=source)


def keep(marks, key, value):
    return dict(list({**{k: v for k, v in marks.items() if k != key}, key: value}.items())[-KEPT:])


def candidates(subs, owner):
    return sorted((s for s in subs if s["status"] == "active"), key=lambda s: s["owner"] != owner)


def mark(subs, owner, **fields):
    return [dict(s, **fields) if s["owner"] == owner else s for s in subs]


def offline(subs, owner, why, at):
    return [dict(s, status="offline", offline={"why": why, "at": at}) if s["owner"] == owner and s["status"] != "declined"
            else s for s in subs]


def ranked(rec, subs, owner, tried, first, now):
    """(ready, every): the candidates for the wake rec in the order an offer takes them, walk's with first first, then
    each not backed off from it, fewest misses of it first; every adds the active ones backed off, which only a
    failover takes."""
    found = [s for s in walk(subs, owner, tried, first)
             if s["owner"] == first or s["status"] == "active" or not backed_off(rec, s["owner"], now)]
    ready = sorted((s for s in found if s["owner"] == first or not backed_off(rec, s["owner"], now)),
                   key=lambda s: (s["owner"] != first, (rec["backoff"].get(s["owner"]) or {}).get("n", 0)))
    return ready, ready + [s for s in found if s not in ready]


def footer_next(rest):
    return (rest[0]["address"] or rest[0]["owner"]) if rest else "none"


def wake_text(key, base, nxt):
    return (f"{base}\nYou own this wake. Next if you don't answer: {nxt}.\n"
            f'Nothing to push? Answer with cos ack {key} "<why>"; add --ask to put a question to your human.\n'
            f"cos unwatch {key} stops these.")


async def tell_human(ctx, key, subs, why):
    """Pops up the human, once per wake key (notified), that the PR needs key's flags and why, with each of subs'
    resume lines; with no subs, nothing."""
    notified = await ctx.get("notified", type_hint=dict) or {}
    if key in notified or not subs:
        return
    hints = [effects.resume_hint({"fields": {"owner": s["conv"], "cwd": s["worktree"]}}) for s in subs]
    text = f"cos {ctx.key()} needs {key.split('/')[1].replace('+', ' ')} and {why}: " + "; ".join(hints)
    if await ctx.run_typed(f"popup:{key}", popup, RUN, text):
        ctx.set("notified", keep(notified, key, True))


async def nobody(ctx, wakes, key, subs):
    ctx.clear("owner")
    wakes[key] = phased(wakes[key], "missed")
    await save(ctx, wakes)
    gone = sorted((s for s in subs if s["status"] == "offline"),
                  key=lambda s: -((s.get("push") or {}).get("at") or 0))
    await tell_human(ctx, key, gone, "no subscriber can take it. Reopen one")
    return False


async def offer(ctx, wakes, key, tried=(), failover=False, first=None, now=None):
    """Offers the wake key to first, else to the first candidate not backed off from this wake (back_off), fewest
    misses of it first (ranked), at now (the caller's time, else the handler's). A session it reached whose ack delay
    ran out or that left counts as tried (late), and one still active goes offline (no ack), so the wake fails over
    from it though its key came and went. With every candidate backed off, an offline one is skipped and an active one
    (its offer went unread) gets the wake in a failover, which a timer or a session's end runs; else the wake holds
    (stale) and the next read due for it tries again."""
    from .owner import offer as owner_offer
    url, subs, rec = ctx.key(), await entries_of(ctx), wakes[key]
    now = await ctx.time() if now is None else now
    passed = late(rec, subs, tried, first, now)
    gone = [s["owner"] for s in subs if s["owner"] in passed and s["status"] == "active"]
    for c in gone:
        subs = offline(subs, c, "no ack", iso(now))
    if gone:
        ctx.set("subscribers", subs)
    tried, failover = [*tried, *passed], failover or bool(passed)
    ready, found = ranked(rec, subs, await ctx.get("owner", type_hint=str), tried, first, now)
    if not found:
        return await nobody(ctx, wakes, key, subs)
    if not ready and not failover:
        wakes[key] = phased(rec, "stale")
        await save(ctx, wakes)
        return False
    target, gen = found[0], ctx.request().id
    to, rest = target["owner"], found[1:]
    wakes[key] = phased(rec, "offered", to=to, gen=gen, at=iso(now), tried=list(tried),
                        **({"failover": True} if failover else {}), sent={to: now, **rec["sent"]})
    await save(ctx, wakes)
    last = await ctx.get("last", type_hint=dict) or {}
    ctx.object_send(owner_offer, key=to, arg={
        "pr": url, "key": key, "gen": gen, "packet": rec["packet"], "next": footer_next(rest),
        "s": last if last.get("wake_key") == key else None, **location(target)},
        idempotency_key=f"offer:{url}:{key}:{to}:{gen}")
    return True


async def offer_again(ctx, wakes, key):
    """Offers the unanswered wake key once more, first to the session that took it (taker) unless it declined since,
    else to the last session it reached still inside its ack delay, not backed off from it and not gone (left), as of
    the one time it reads."""
    rec, now, subs = wakes[key], await ctx.time(), await entries_of(ctx)
    gone = left(subs, rec["read"])
    inside = sorted((at, c) for c, at in rec["read"].items()
                    if c not in gone and at + ack_s() > now and not backed_off(rec, c, now))
    taker = next((s["owner"] for s in subs if s["owner"] == rec.get("taker") and s["status"] != "declined"), None)
    await offer(ctx, wakes, key, first=taker or (inside[-1][1] if inside else None), now=now)


async def hold(ctx, wakes, key, rec, delay):
    """rec, the wake key's offer delivered to its to: that session owns the PR, and its ack timer fires after delay."""
    url = ctx.key()
    ctx.set("owner", rec["to"])
    wakes[key] = rec
    await save(ctx, wakes)
    ctx.object_send(timeout, key=url, arg={"key": key, "to": rec["to"], "gen": rec["gen"]}, send_delay=delay or None,
                    idempotency_key=f"timeout:{url}:{key}:{rec['to']}:{rec['gen']}")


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
    if settle and settle.get("due"):
        return True  # observe cleared a due settle of another key
    due, record = wake_due(s, settle, await ctx.time())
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
    await close(ctx, subs, told, telling, now)


def reap_later(ctx, who, told, notice):
    """An ack delay after who was told of the PR's end (at told), Owner.reap closes the ledger task who leads on it,
    if any, on who's machine: the delay is the lead's chance to answer its end notice. notice is how the notice went
    (delivered, gone, or missed: a failed send, a session elsewhere, or a report from before notice was kept); the
    host leaves a missed one, or a gone lead back by then, to the task's driver."""
    from .owner import reap as owner_reap
    ctx.object_send(owner_reap, key=who, arg={"pr": ctx.key(), "told": told, "notice": notice},
                    send_delay=ack_delay(), idempotency_key=f"reap:{ctx.key()}:{who}:{told}")


async def close(ctx, subs, told, telling, now):
    if telling or any(s["status"] != "declined" and s["owner"] not in told for s in subs):
        return
    ctx.set("ended", {"at": now})
    ctx.object_send(pr_prune, key=ctx.key(), arg={"at": now}, send_delay=PRUNE, idempotency_key=f"prune:{ctx.key()}:{now}")
    unwatch_key(ctx)


@pr.handler()
async def subscribe(ctx: restate.ObjectContext, arg: dict) -> dict:
    url = ctx.key()
    if pr_key(url) != url or not isinstance(arg, dict):
        raise restate.TerminalError(f"PR.subscribe: {url} is not a pr_key, or {arg!r} is not an object")
    new = subscriber(arg.get("sub"), iso(await ctx.time()))
    take = arg.get("take") is True
    subs, ended, wakes = await entries_of(ctx), await ctx.get("ended", type_hint=dict), await load(ctx)
    if arg.get("branch") is True and (not subs or ended):
        return {"changed": False, "ended": True}
    me = new["owner"]
    # cos watchdog's subscribe only fills a gap: its read may be older than the entry's own push or watch.
    if new["via"] == "ledger" and any(s["owner"] == me for s in subs):
        return {"changed": False}
    forgive(wakes, me)
    merged = merge(subs, new, take)
    owns = take and await ctx.get("owner", type_hint=str) != me
    # A push of another head, made after a wake went to its session, answers that wake whether or not the session read
    # it (ingress.answers). Branch.promote carries a push too.
    push = new["push"]
    answered = [k for k, r in wakes.items() if answers(k, r, me, push)]
    for k in answered:
        answer(wakes, k, me, "push", push["at"], push["sha"])
    if merged is not None:
        ctx.set("subscribers", merged)
    key = current({"last": await ctx.get("last", type_hint=dict), "wakes": wakes})
    rec = wakes[key] if key else {"phase": "answered"}
    # The pusher owns the PR, unless it declined or the current wake is offered to another session.
    if owns or answered and not (rec["phase"] in LIVE and rec["to"] != me) \
            and any(s["owner"] == me and s["status"] != "declined" for s in merged or subs):
        ctx.set("owner", me)
    # The current wake comes to the subscriber first when it was missed, and on a take when it is not answered and not
    # already offered to it. The record keeps the taker: the wake goes to it now when its key settled, else at the read
    # that settles it (offer_again), with a packet built from that read. Asked for, the wake starts a new ack delay at
    # its delivery (began), and the taker's reads of it before still let it ack.
    asked = rec["phase"] == "missed" or take and rec["phase"] != "answered" \
        and not (rec["phase"] in LIVE and rec["to"] == me)
    if asked:
        wakes[key] = dict(rec, taker=me)
    settle = await ctx.get("settle", type_hint=dict) or {}
    if asked and rec["packet"] and settle.get("due") and settle["key"] == key:
        offered = await offer(ctx, wakes, key, first=me)
    else:
        offered = False
        await save(ctx, wakes)
    # An ended PR left the poller: a subscribe reads it again, in case it reopened.
    if merged is None and not owns and not answered and not offered and not ended:
        return {"changed": False}
    watch_key(ctx, url)
    return {"changed": True}


@pr.handler()
async def decline(ctx: restate.ObjectContext, arg: dict) -> dict:
    conv = arg.get("conv") if isinstance(arg, dict) else None
    if not isinstance(arg, dict) or not (conv is None or conversation(conv)):
        raise restate.TerminalError(f"PR.decline: {arg!r} is not {{\"conv\": <conversation or null>}}")
    subs, wakes = await entries_of(ctx), await load(ctx)
    declined = [dict(s, status="declined") if conv in (None, s["owner"]) else s for s in subs]
    if conv and not any(conv in (s["owner"], s["conv"]) for s in subs):
        declined.append(dict(subscriber({"conv": conv, "via": "unwatch"}, iso(await ctx.time())), status="declined"))
    if declined == subs:
        return {"changed": False}
    ctx.set("subscribers", declined)
    owner = await ctx.get("owner", type_hint=str)
    if owner and any(s["owner"] == owner and s["status"] == "declined" for s in declined):
        ctx.clear("owner")
    # The current wake's live offer to a session that declined goes to the next at once, as at its session's end.
    key = current({"last": await ctx.get("last", type_hint=dict), "wakes": wakes})
    rec = wakes[key] if key else {"phase": "answered"}
    if rec["phase"] in LIVE and any(s["owner"] == rec["to"] and s["status"] == "declined" for s in declined):
        await offer(ctx, wakes, key, [*rec["tried"], rec["to"]], failover=True)
    return {"changed": True}


@pr.handler()
async def ack(ctx: restate.ObjectContext, arg: dict) -> dict:
    """cos ack, {conv, reason, ask}: a session the current wake reached (read) answers it with no push, whether it holds
    the wake, the wake went missed, or the wake was offered to another since. The wake is answered, so no timer or
    report of its offer hands it on and the same state does not wake anyone again; the session is active and the
    owner. ask pops the human up once with reason as its question. Kept in acks, the last KEPT; one from a session that
    no longer held the wake is late."""
    conv, reason, ask = (arg.get(k) for k in ("conv", "reason", "ask")) if isinstance(arg, dict) else (None,) * 3
    if not conversation(conv) or not isinstance(reason, str) or not reason.strip() or not isinstance(ask, bool) \
            or set(arg) != {"conv", "reason", "ask"}:
        raise restate.TerminalError(f"PR.ack: {arg!r} is not {{conv, reason, ask}} with a non-blank reason")
    url, subs, wakes = ctx.key(), await entries_of(ctx), await load(ctx)
    key = current({"last": await ctx.get("last", type_hint=dict), "wakes": wakes})
    rec = wakes[key] if key else {"phase": "answered"}
    entry = next((s for s in subs if s["owner"] == conv and s["status"] != "declined"), None)
    if not entry or rec["phase"] == "answered" or conv not in rec["read"]:
        return {"acked": False}
    popped = None
    if ask:
        hint = effects.resume_hint({"fields": {"owner": conv, "cwd": entry.get("worktree")}})
        popped = await ctx.run_typed("popup", popup, RUN, f"cos {url}: {entry.get('address') or conv} asks you: "
                                                         f"{reason} (its session: {hint})")
    late = (rec["phase"], rec.get("to")) != ("held", conv)
    if entry["status"] != "active":
        ctx.set("subscribers", mark(subs, conv, status="active", offline=None))
    ctx.set("owner", conv)
    forgive(wakes, conv)
    now = await ctx.time()
    answer(wakes, key, conv, "ack", now, key.split("/", 1)[0])
    await save(ctx, wakes)
    row = {"key": key, "conv": conv, "reason": reason, "ask": ask, "popped": popped, "at": iso(now),
           **({"late": True} if late else {})}
    ctx.set("acks", [*(await ctx.get("acks", type_hint=list) or []), row][-KEPT:])
    return {"acked": True, "key": key, "popped": popped}


@pr.handler()
async def observe(ctx: restate.ObjectContext, arg: dict) -> None:
    s = arg.get("s") if isinstance(arg, dict) else None
    key = ctx.key()
    if not isinstance(s, dict) or not isinstance(s.get("state"), str) or not isinstance(s.get("flags"), list) \
            or not isinstance(s.get("wake_key"), str) or len(s["wake_key"].split("/")) < 3 \
            or not isinstance(s.get("sha"), str):
        raise restate.TerminalError(f"PR.observe: {arg!r} is not {{s, cycle}} with a derived state")
    if s["state"] == "OPEN":
        s = await grace(ctx, s)
    now, prev = await ctx.time(), await ctx.get("last", type_hint=dict) or {}
    # A read that finds the PR reopened clears what the PR kept from before it closed, however its end notices went,
    # an earlier build's fields and settle too: each key settles anew.
    if s["state"] == "OPEN" and prev.get("state") in ("MERGED", "CLOSED"):
        for name in ("ended", "told", "telling", "settle", "notified", "wakes", *LEGACY):
            ctx.clear(name)
    # A read of the live offer's key builds its packet before the read is kept (last): a shared read (PR.offering, as
    # Owner.offer makes) finds the PR as of one moment, so it never finds this read with an older read's packet.
    wakes = await load(ctx)
    live = wakes.get(s["wake_key"]) if s["state"] == "OPEN" and s["flags"] else None
    if live and live["phase"] in LIVE:
        wakes[s["wake_key"]] = await built(ctx, live, s)
        await save(ctx, wakes)
    since = flags_since(s, prev, now)
    ctx.set("last", dict(s, read_at=iso(now), **({"flags_since": since} if since else {})))
    # A key that went is due again only once a read of it settles anew, whatever key came between.
    settle = await ctx.get("settle", type_hint=dict) or {}
    if s["state"] == "OPEN" and (not s["flags"] or settle.get("due") and settle["key"] != s["wake_key"]):
        ctx.clear("settle")
    cycle = arg.get("cycle") if isinstance(arg.get("cycle"), str) else ctx.request().id
    if s["state"] in ("MERGED", "CLOSED"):
        # The PR's wakes, settle and pop-ups end with it, an earlier build's fields too: a reopen settles each key anew.
        for name in ("ready", "settle", "notified", "wakes", *LEGACY):
            ctx.clear(name)
        if await ctx.get("ended", type_hint=dict):
            unwatch_key(ctx)
        else:
            await end(ctx, s, cycle)
        return
    await ready(ctx, s)
    await duty(ctx, s, cycle)
    wake_key = s["wake_key"] if s["flags"] else None
    # A read past an unanswered wake ends its live offer (its report and timer no longer match) and drops its packet:
    # it is stale, offered again with a new packet should its key come back.
    for k, r in wakes.items():
        if k != wake_key and r["phase"] != "answered" and (r["phase"] != "stale" or r["packet"]):
            wakes[k] = phased(r, "stale", packet="")
    rec = wakes.pop(wake_key, None)
    if rec:
        wakes[wake_key] = rec  # the current key is the newest kept
    # A new key, or one back unanswered (stale, or missed: no session could take it), goes once its read settles,
    # with a packet built from the read that settled it and kept while the key and its inputs stay (built).
    if not wake_key or rec and rec["phase"] not in ("stale", "missed"):
        # A key that needs no offer still moves an unsettled key's settle to it, so that key settles anew if it comes
        # back; the time the hold began stays (wake_due).
        if rec and settle and not settle.get("due") and settle["key"] != wake_key:
            ctx.set("settle", dict(settle, key=wake_key))
        await save(ctx, wakes)
        return
    if not await settled(ctx, key, s):
        await save(ctx, wakes)
        return
    wakes[wake_key] = await built(ctx, rec or {"packet": "", "phase": "stale", "sent": {}, "read": {}, "backoff": {}}, s)
    await offer_again(ctx, wakes, wake_key)


@pr.handler()
async def report(ctx: restate.ObjectContext, arg: dict) -> None:
    """An Owner's answer to an offer, {owner, key, gen, result, why, address, started, at}: delivered makes it the
    owner and arms its ack timer (started: its machine resumed it with the wake); failed marks it offline with why and
    offers the wake to the next; unread (its machine replied unknown, or not at all) leaves the wake to the next
    read, or, in a failover, to a retry timer. Or to an end notice, {owner, end: true, ok}. A delivered report of an
    offer no longer the live one (a read moved past it, another session took it) records only that it reached its
    session, which can then ack the wake, when the Owner took that offer up (at) no sooner than the wake's record first
    went to that session (sent), both to the fraction of a second: a close drops the records, so a report from before
    it reaches none the reopened PR builds, however soon it reopens.
    Any other report of such an offer changes nothing."""
    who = arg.get("owner") if isinstance(arg, dict) else None
    if not isinstance(who, str) or not conversation(who):
        raise restate.TerminalError(f"PR.report: {arg!r} names no Owner")
    if "end" in arg:
        if not isinstance(arg["end"], str) or not isinstance(arg.get("ok"), bool) \
                or arg.get("notice", "missed") not in NOTICES:
            raise restate.TerminalError(f"PR.report: {arg!r} is not {{owner, end: <its end's at>, ok}}")
        await load(ctx)
        telling = await ctx.get("telling", type_hint=dict) or {}
        if telling.get(who) != arg["end"]:
            return
        telling = {k: v for k, v in telling.items() if k != who}
        if telling:
            ctx.set("telling", telling)
        else:
            ctx.clear("telling")
        told, now, subs = await ctx.get("told", type_hint=dict) or {}, iso(await ctx.time()), await entries_of(ctx)
        if arg["ok"]:
            told = {**told, who: now}
            ctx.set("told", told)
            reap_later(ctx, who, now, arg.get("notice", "missed"))
        await close(ctx, subs, told, telling, now)
        return
    key, gen, result, why, address = (arg.get(k) for k in ("key", "gen", "result", "why", "address"))
    if not isinstance(key, str) or not isinstance(gen, str) or result not in RESULTS \
            or not isinstance(why, str) or result == "failed" and not why or not isinstance(address, str) \
            or not isinstance(arg.get("at", 0), (int, float)):
        raise restate.TerminalError(f"PR.report: {arg!r} is not {{owner, key, gen, result, why, address, at}}")
    wakes, now = await load(ctx), await ctx.time()
    rec = wakes.get(key)
    if not rec or (rec["phase"], rec.get("gen"), rec.get("to")) != ("offered", gen, who):
        if rec and rec["phase"] != "answered" and result == "delivered" and who in rec["sent"] \
                and arg.get("at", -1) >= rec["sent"][who]:
            wakes[key] = dict(rec, read={**rec["read"], who: began(rec, who, now)})
            await save(ctx, wakes)
        return
    subs = await entries_of(ctx)
    entry = next((s for s in subs if s["owner"] == who), None)
    tried, failover, read = [*rec["tried"], who], rec.get("failover", False), began(rec, who, now)
    if rec.get("taker") == who:
        wakes[key] = rec = {k: v for k, v in rec.items() if k != "taker"}  # its take is served
    if entry is None or entry["status"] == "declined":
        await offer(ctx, wakes, key, tried, failover)
    elif result == "delivered":
        ctx.set("subscribers", mark(subs, who, status="active", offline=None, address=address or entry["address"]))
        forgive(wakes, who)
        rec = wakes[key]
        started = {"started": True} if arg.get("started") is True else {}
        await hold(ctx, wakes, key, dict(rec, phase="held", read={**rec["read"], who: read}, **started),
                   timedelta(seconds=max(0, read + ack_s() - now)))
    elif result == "failed":
        ctx.set("subscribers", offline(subs, who, why, iso(now)))
        wakes[key] = back_off(rec, who, now)
        await offer(ctx, wakes, key, tried, failover)
    else:
        rec = back_off(rec, who, now)
        if failover:
            wakes[key] = rec = dict(rec, phase="retry")
            await save(ctx, wakes)
            # The retry goes once the first candidate it could take is out of its backoff and not late by then: at
            # once when one is, never at once to one backed off, such as who alone. With none such, it goes once each
            # is out of its backoff, late by then, and the wake goes missed.
            skip = left(subs, tried)
            free = {s["owner"]: max(now, (rec["backoff"].get(s["owner"]) or {}).get("until", 0))
                    for s in walk(subs, None, skip)}
            takes = [t for c, t in free.items() if c not in late(rec, subs, skip, None, t)]
            due = min(takes) if takes else max(free.values(), default=now)
            ctx.object_send(timeout, key=ctx.key(), arg={"key": key, "to": who, "gen": gen},
                            send_delay=timedelta(seconds=due - now) or None,
                            idempotency_key=f"timeout:{ctx.key()}:{key}:{who}:retry:{gen}")
        else:
            wakes[key] = phased(rec, "stale")
            await save(ctx, wakes)
        # A wake no session has read pops up the human once its unread offers back one off to the cap; they go on.
        if not rec["read"] and rec["backoff"][who]["until"] >= now + BACKOFF_MAX.total_seconds():
            await tell_human(ctx, key, [s for s in subs if s["status"] != "declined"],
                             f"no session has read it ({rec['backoff'][who]['n']} offers to {entry['address'] or who} "
                             "went unread). Check one")


@pr.handler()
async def timeout(ctx: restate.ObjectContext, arg: dict) -> None:
    """An ack delay after a delivery, {key, to, gen}: its holder did not answer, so it is offline (no ack) and the wake
    goes to the next. A retry timer (an unread report in a failover) offers it again, in offer's order, so the unread
    session comes after one that missed it fewer times. Either passes over the sessions tried before that left (left),
    while one whose delivery failed is offered again once its backoff is up or it is back. One whose offer is no longer
    the wake's live one does nothing. An earlier build sent its whole pending, which holds key, to and gen too: it
    matches nothing."""
    key = arg.get("key") if isinstance(arg, dict) else None
    wakes = await load(ctx)
    rec = wakes.get(key) if isinstance(key, str) else None
    if not rec or rec["phase"] not in ("held", "retry") or (rec["gen"], rec["to"]) != (arg.get("gen"), arg.get("to")):
        return
    now, subs = await ctx.time(), await entries_of(ctx)
    if rec["phase"] == "held":
        subs = offline(subs, rec["to"], "no ack", iso(now))
        ctx.set("subscribers", subs)
    await offer(ctx, wakes, key, left(subs, [*rec["tried"], rec["to"]]), failover=True, now=now)


@pr.handler()
async def session(ctx: restate.ObjectContext, arg: dict) -> dict:
    """A session's hook, {conv, live}. live: false (a clean SessionEnd) marks its entry offline and hands a wake it
    holds to the next candidate at once. live: true (SessionStart resume), with the session's person, pane and cwd,
    records them, marks an offline entry active and, with the current wake missed and no owner, gives it that wake, or
    gives it again the wake it holds (held()) unacked that reached its last process while it ran, which may have died
    before it read it: the hook prints the packet this returns, which is the delivery, and the ack timer starts over."""
    conv = arg.get("conv") if isinstance(arg, dict) else None
    live = arg.get("live") if isinstance(arg, dict) else None
    extra = set(arg) - {"conv", "live"} if isinstance(arg, dict) else set()
    if not isinstance(live, bool) or not conversation(conv) or extra - set(WHERE if live else ()) \
            or not all(isinstance(arg.get(k) or "", str) for k in WHERE):
        raise restate.TerminalError(f"PR.session: {arg!r} is not {{\"conv\": <conversation>, \"live\": <bool>}}, "
                                    "with its person, pane and cwd when live")
    url, now = ctx.key(), await ctx.time()
    subs, wakes = await entries_of(ctx), await load(ctx)
    owner, last = await ctx.get("owner", type_hint=str), await ctx.get("last", type_hint=dict)
    key = current({"last": last, "wakes": wakes})
    rec = wakes[key] if key else {"phase": "answered"}
    if not live:
        mine = {s["owner"] for s in subs if s["conv"] == conv and s["status"] != "declined"}
        hands_off = rec["phase"] in LIVE and rec["to"] in mine
        ended = [x for x in subs if x["owner"] in mine and x["status"] == "active"]
        for x in ended:
            subs = offline(subs, x["owner"], "session ended", iso(now))
        if ended:
            ctx.set("subscribers", subs)
        if owner in mine:
            ctx.clear("owner")
        if hands_off:
            await offer(ctx, wakes, key, [*rec["tried"], rec["to"]], failover=True)
        return {"changed": bool(ended) or owner in mine or hands_off, "packet": None}
    me = conv
    entry = next((s for s in subs if s["owner"] == me), None)
    status = entry["status"] if entry else None
    if status not in ("active", "offline"):
        return {"changed": False, "packet": None}
    forgive(wakes, me)
    # A session back live has not read the wakes left stale (a read moved past, or its key is back and settling): each
    # is offered to it afresh rather than counting it gone.
    for k, r in wakes.items():
        if r["phase"] == "stale" and me in r["read"]:
            wakes[k] = dict(r, read={c: at for c, at in r["read"].items() if c != me})
    rec = wakes[key] if key else rec
    # Its read of the current wake from before it came back no longer counts it late, though it still lets it ack.
    # back moves when it comes back from offline or in another place (a restart with no clean end finds it active), or
    # past a read newer than it, or one as new while it does not hold the wake (a restart where it was after its resume
    # printed it and another took it, though the wake's offer since may be back to it, in flight or awaiting a retry),
    # so a second hook of the same start, which finds it active where it was, changes nothing.
    at = where(arg, entry)
    moved = any(at[k] != (entry.get(k) or "") for k in WHERE)
    back = rec.get("back") or {}
    if key and rec["phase"] != "answered" and me in rec["read"] \
            and (status == "offline" or moved or rec["read"][me] > back.get(me, -1)
                 or rec["read"][me] == back.get(me) and (rec["phase"], rec.get("to")) != ("held", me)):
        wakes[key] = rec = dict(rec, back={**back, me: now})
    if status == "offline" or moved:
        subs = mark(subs, me, status="active", offline=None, **at)
        ctx.set("subscribers", subs)
    again = bool(held({"owner": owner, "last": last, "wakes": wakes, "subscribers": subs}, me)) \
        and not rec.get("started")
    if not again and (rec["phase"] != "missed" or owner):
        await save(ctx, wakes)
        return {"changed": status == "offline" or moved, "packet": None}
    gen = ctx.request().id
    # The footer names the next the ack timer's offer would take.
    nxt = footer_next(ranked(rec, subs, me, [*left(subs, rec.get("tried", ())), me, *late(rec, subs, [me], None, now)],
                             None, now)[1])
    resumed = dict(rec, at=iso(now), gen=gen, started=True) if again else \
        phased(rec, "held", to=me, gen=gen, at=iso(now), tried=[], started=True, sent={me: now, **rec["sent"]})
    # A new gen: the timer the earlier delivery armed no longer matches, so it does nothing; the ack delay starts over.
    await hold(ctx, wakes, key, dict(resumed, read={**rec["read"], me: now}), ack_delay())
    from .owner import offer as owner_offer
    ctx.object_send(owner_offer, key=me, arg={"pr": url, "key": key, "gen": gen, "packet": rec["packet"],
                                              "next": nxt, "s": None, "delivered": True},
                    idempotency_key=f"offer:{url}:{key}:{me}:{gen}:resumed")
    return {"changed": True, "packet": wake_text(url, rec["packet"], nxt)}


@pr.handler(name="prune")
async def pr_prune(ctx: restate.ObjectContext, arg: dict) -> None:
    await load(ctx)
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
    await load(ctx)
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


@pr.handler(kind="shared")
async def offering(ctx: restate.ObjectSharedContext, arg: dict) -> dict:
    """Owner.offer's read of the PR before it sends, {key}: PR.get's shape cut to what that offer reads, so the reply
    never grows with the PR's other wakes, decisions or acks (Restate caps a message at 32 MiB): last's state, flags,
    wake key, head and checks, key's record's phase, live offer and packet, and the entry of the session it is offered
    to. It reads last before wakes, as PR.observe saves a packet it rebuilds before the read it built it from."""
    key = arg.get("key") if isinstance(arg, dict) else None
    if not isinstance(key, str):
        raise restate.TerminalError(f"PR.offering: {arg!r} is not {{key}}")
    last = await ctx.get("last", type_hint=dict) or {}
    rec = (await ctx.get("wakes", type_hint=dict) or {}).get(key)
    to = next((s for s in await entries_of(ctx) if rec and s["owner"] == rec.get("to")), None)
    return {"last": {k: last[k] for k in ("state", "flags", "wake_key", "sha", "checks") if k in last},
            "wakes": {key: {k: rec[k] for k in ("phase", "gen", "to", "packet") if k in rec}} if rec else {},
            "subscribers": [to] if to else []}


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
    if not isinstance(key, str) or pr_key(key) != key and not TREE_KEY.fullmatch(key):
        raise restate.TerminalError(f"Poller.add: {arg!r} is not {{\"key\": <pr_key or tree URL>}}")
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

