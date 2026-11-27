import os
import re
import sys
import time
from datetime import timedelta
from pathlib import Path

import restate

from ..bin.identities import conversation
from ..bin.ingress import watched
from ..bin.prstate import no_checks, pr_key, wake_due

sys.path.append(str(Path(__file__).resolve().parents[1] / "bin"))
import effects

RETENTION = timedelta(days=8)
PRUNE = timedelta(days=7)
RUN = restate.RunOptions(max_attempts=3, max_duration=timedelta(minutes=2))
KEPT = 20
BRANCH_KEY = re.compile(r"([\w-][\w.-]*/[\w.-]+) (\S+)", re.ASCII)
TREE_KEY = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/tree/\S+", re.ASCII)
NAME = re.compile(r"[\w.-]+", re.ASCII)
LEAD_KEY = re.compile(r"([\w.-]+)/([\w.-]+)", re.ASCII)
PR_STATES = ("OPEN", "CLOSED", "MERGED")
# The offline reasons a walk still offers a wake to: the Owner's own lookup decides. A no-ack entry comes back only
# through its push, a take or a SessionStart resume.
REVIVABLE = ("gone", "send failed", "session ended", "resume failed")
RESULTS = ("delivered", "failed", "unread")
VERDICTS = ("approve", "reject", "note")
REJECTED = ("cos decide: the human rejected your PR {url} @ {sha}: {reason}\n"
            "Treat it as a review that requested changes: fix what it names, push once, then end your turn.")

pr = restate.VirtualObject("PR", idempotency_retention=RETENTION)
branch = restate.VirtualObject("Branch", idempotency_retention=RETENTION)
poller = restate.VirtualObject("Poller", idempotency_retention=RETENTION)


def iso(seconds):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds))


def subscriber(sub, since):
    push = sub.get("push") if isinstance(sub, dict) else None
    lead = sub.get("lead") if isinstance(sub, dict) else None
    if not isinstance(sub, dict) or not conversation(sub.get("conv")) or not (
            push is None or isinstance(push, dict) and isinstance(push.get("sha"), str) and push["sha"]
            and isinstance(push.get("at"), int)) or not all(
            isinstance(sub.get(name) or "", str) for name in ("address", "worktree", "via")) or not (
            lead is None or isinstance(lead, dict) and all(
                isinstance(lead.get(name), str) and NAME.fullmatch(lead[name]) for name in ("ledger", "task"))):
        raise restate.TerminalError(f"not a subscriber: {sub!r}")
    # Only a lead's push has a lead: its LEDGER_DIR name and LEDGER_AS, from the claim hook.
    return {"conv": sub["conv"], "address": sub.get("address") or "", "worktree": sub.get("worktree") or "",
            "via": sub.get("via") or "", "status": "active", "since": since,
            "push": push and {"sha": push["sha"], "at": push["at"]}, "offline": None,
            **({"lead": {"ledger": lead["ledger"], "task": lead["task"]}} if lead else {})}


def entries(subs):
    """A PR's subscriber entries, each with its Owner key.
    shortcut: an entry written before the owner field is read as a session entry keyed by its conv, and each
    handler writes the list back normalized. Delete once this returns 0 on the mini:
    SELECT COUNT(*) FROM state WHERE service_name = 'PR' AND key = 'subscribers' AND strpos(value_utf8, '"owner"') = 0"""
    return [s if "owner" in s else dict(s, owner=s["conv"]) for s in subs]


async def entries_of(ctx):
    return entries(await ctx.get("subscribers", type_hint=list) or [])


def merge(subs, new, take=False):
    i = next((i for i, s in enumerate(subs) if s["conv"] == new["conv"]), None)
    if i is None:
        return [new, *subs] if take else [*subs, new]
    old = subs[i]
    push = new["push"] if new["push"] and (old.get("push") or {}).get("at", -1) <= new["push"]["at"] else old.get("push")
    declined = old["status"] == "declined" and not take
    entry = dict(old, address=new["address"] or old["address"], worktree=new["worktree"] or old["worktree"],
                 push=push, status="declined" if declined else "active",
                 via="watch" if new["via"] == "watch" else old["via"],
                 offline=old.get("offline") if declined else None, **({"lead": new["lead"]} if "lead" in new else {}))
    rest = subs[:i] + subs[i + 1:]
    merged = [entry, *rest] if take else subs[:i] + [entry] + subs[i + 1:]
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


def lookup(conv: str) -> dict:
    address = effects.conversation_address(conv, timeout=60)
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
    """The active entries, the PR's owner first: who PR.decide tells."""
    return sorted((s for s in subs if s["status"] == "active"), key=lambda s: s["owner"] != owner)


def walk(subs, owner, tried=(), first=None):
    """A due wake's candidates in offer order (one-owner.md 3.1): first (a subscriber back with a push or a take), the PR's
    owner while active, then the rest in list order; each active or offline for a revivable reason, and not yet
    tried for this wake."""
    found = [s for s in subs if s["owner"] not in tried and (s["status"] == "active" or s["status"] == "offline"
                                                            and (s.get("offline") or {}).get("why") in REVIVABLE)]
    return sorted(found, key=lambda s: (s["owner"] != first, not (s["owner"] == owner and s["status"] == "active")))


def mark(subs, owner, **fields):
    return [dict(s, **fields) if s["owner"] == owner else s for s in subs]


def offline(subs, owner, why, at):
    return [dict(s, status="offline", offline={"why": why, "at": at}) if s["owner"] == owner and s["status"] != "declined"
            else s for s in subs]


def after(rest):
    """The name the wake's footer gives the next candidate."""
    return (rest[0]["address"] or rest[0]["owner"]) if rest else "none"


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
    gone = sorted((s for s in subs if s["status"] == "offline"), key=lambda s: -((s.get("push") or {}).get("at") or 0))
    if sha in notified or not gone:
        return False
    hints = [effects.resume_hint({"fields": {"owner": s["conv"], "cwd": s["worktree"]}}) for s in gone]
    text = f"cos {key} needs {flags.replace('+', ' ')} and no subscriber can take it. Reopen one: " + "; ".join(hints)
    if await ctx.run_typed(f"popup:{sha}", popup, RUN, text):
        ctx.set("notified", keep(notified, sha, True))
    return False


async def offer(ctx, wake, tried=(), failover=False, first=None):
    """Offers wake ({key, packet}) to the next candidate's Owner (Owner.offer, answered by PR.report), or sets missed
    when none is left. pending records the offer: phase offered until the report, the candidates tried for this
    wake, and failover once its first holder failed (an unread Reason read then waits on a retry timer). An
    invocation makes one offer, so its id is the offer's gen; the report and the ack timer match on it."""
    from .owner import offer as owner_offer
    key, subs = ctx.key(), await entries_of(ctx)
    found = walk(subs, await ctx.get("owner", type_hint=str), tried, first)
    if not found:
        return await nobody(ctx, key, wake["key"], wake["packet"], subs)
    target, gen = found[0], ctx.request().id
    ctx.set("wake", wake)
    ctx.set("pending", {"key": wake["key"], "to": target["owner"], "at": iso(await ctx.time()), "gen": gen,
                        "phase": "offered", "tried": list(tried), **({"failover": True} if failover else {})})
    # The Owner counts its CI round from the read the wake came from, when it is still the PR's last.
    last = await ctx.get("last", type_hint=dict) or {}
    ctx.object_send(owner_offer, key=target["owner"], arg={
        "pr": key, "key": wake["key"], "gen": gen, "packet": wake["packet"], "next": after(found[1:]),
        "s": last if last.get("wake_key") == wake["key"] else None},
        idempotency_key=f"offer:{key}:{wake['key']}:{target['owner']}:{gen}")
    return True


async def assign(ctx, owner, pending):
    """owner holds pending's wake: the PR's owner, the wake delivered to it, and its ack timer armed."""
    key = ctx.key()
    ctx.set("owner", owner)
    ctx.set("delivered", keep(await ctx.get("delivered", type_hint=dict) or {}, pending["key"], owner))
    ctx.set("pending", pending)
    ctx.clear("missed")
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
    """Whether s's wake is due (prstate.wake_due). A key once due stays due, until the flags clear or the key
    changes, so the read after a failed delivery is due at once; a key held to settle gets its next read hot."""
    settle = await ctx.get("settle", type_hint=dict)
    if settle and settle.get("due"):
        if settle["key"] == s["wake_key"]:
            return True
        settle = None
    due, record = wake_due(s, settle, await ctx.time())
    ctx.set("settle", dict(record, due=True) if due else record)
    if not due:
        ctx.object_send(hurry, key=login_of(key), arg=None, idempotency_key=f"hurry:{key}:{ctx.request().id}")
    return due


async def ready(ctx, s):
    """The PR's ready item, which cos queue lists; the duty Owner pops it up."""
    if s.get("ready") is not True:
        ctx.clear("ready")
        return
    checks = (s.get("checks") or {}).get("rollup") or ""
    item = {"sha": s["sha"], "number": s.get("number"), "title": s.get("title") or "", "review": s.get("review") or "",
            "checks": checks, "at": s.get("committed_at") or s.get("updated_at") or "", "diff": s.get("diff")}
    if await ctx.get("ready", type_hint=dict) != item:
        ctx.set("ready", item)


async def duty(ctx, s, cycle):
    """Sends the read to the duty Owner, which re-requests reviewers and, while a cos watch entry has not declined,
    pops up a ready head: the PR's owner while active, else the first active entry, else the first not declined.
    The marks an earlier build kept here (popped, rerequested) ride along once and are cleared."""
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
        looked = await ctx.run_typed(f"addr:decide:{sha}:{target['owner']}", lookup, RUN, target["owner"])
        address = looked["address"] or target["address"]
        if address and await ctx.run_typed(f"decide:{sha}:{target['owner']}", send, RUN, address, text):
            return address
    return None


async def end(ctx, s, cycle, led=False):
    """Sends each entry not declined and not yet told the read that ended the PR, which its Owner turns into one
    end notice and answers with PR.report (telling holds those not answered yet); once every one has heard it
    the PR is ended and its prune scheduled. A PR a lead is bound to tells none: its Owner ends it."""
    from .owner import observe as owner_observe
    key, subs = ctx.key(), [] if led else await entries_of(ctx)
    told = await ctx.get("told", type_hint=dict) or {}
    telling = await ctx.get("telling", type_hint=dict) or {}
    now = iso(await ctx.time())
    for sub in subs:
        if sub["status"] == "declined" or sub["owner"] in told or sub["owner"] in telling:
            continue
        ctx.object_send(owner_observe, key=sub["owner"], arg={"s": s, "cycle": cycle, "pr": key, "address": sub["address"]},
                        idempotency_key=f"oobserve:{sub['owner']}:{cycle}:{key}")
        telling = {**telling, sub["owner"]: now}
    if telling:
        ctx.set("telling", telling)
    ctx.clear("pending")
    ctx.clear("missed")
    await close(ctx, subs, told, telling, now)


async def close(ctx, subs, told, telling, now):
    """Ends the PR once every entry not declined heard its end, and schedules the prune."""
    if telling or any(s["status"] != "declined" and s["owner"] not in told for s in subs):
        return
    ctx.set("ended", {"at": now})
    ctx.object_send(pr_prune, key=ctx.key(), arg={"at": now}, send_delay=PRUNE, idempotency_key=f"prune:{ctx.key()}:{now}")


async def bind_lead(ctx, name, via, since):
    """Record a lead on this PR; a push never downgrades a ledger binding. Session wake state goes: the lead takes it."""
    leads = await ctx.get("leads", type_hint=dict) or {}
    old = leads.get(name)
    if old and (old["via"] == "ledger" or via == "push"):
        return False
    ctx.set("leads", {**leads, name: {"via": via, "since": old["since"] if old else since}})
    for field in ("pending", "missed", "ready"):
        ctx.clear(field)
    if via == "push":
        from .ledger import pushed
        ledger, task = name.split("/")
        ctx.object_send(pushed, key=ledger, arg={"task": task, "pr": ctx.key()},
                        idempotency_key=f"pushed:{ctx.key()}:{name}:{ctx.request().id}")
    return True


def lead_arg(handler, key, arg):
    name = arg.get("lead") if isinstance(arg, dict) else None
    if pr_key(key) != key or not isinstance(name, str) or not LEAD_KEY.fullmatch(name):
        raise restate.TerminalError(f"PR.{handler}: {key!r} is not a pr_key, or {arg!r} is not "
                                    '{"lead": "<ledger>/<task>"}')
    return name


@pr.handler()
async def subscribe(ctx: restate.ObjectContext, arg: dict) -> dict:
    url = ctx.key()
    if pr_key(url) != url or not isinstance(arg, dict):
        raise restate.TerminalError(f"PR.subscribe: {url} is not a pr_key, or {arg!r} is not an object")
    new = subscriber(arg.get("sub"), iso(await ctx.time()))
    new["owner"] = new["conv"]
    take = arg.get("take") is True
    subs = await entries_of(ctx)
    if arg.get("branch") is True and (not subs or await ctx.get("ended", type_hint=dict)):
        return {"changed": False, "ended": True}
    lead = new.get("lead")
    binds = bool(lead) and await bind_lead(ctx, f"{lead['ledger']}/{lead['task']}", "push", new["since"])
    merged = merge(subs, new, take)
    owner = await ctx.get("owner", type_hint=str)
    owns = take and owner != new["owner"]
    before = next((s["push"]["at"] for s in subs if s["owner"] == new["owner"] and s.get("push")), -1)
    pending = await ctx.get("pending", type_hint=dict)
    acks = bool(new["push"]) and new["push"]["at"] > before and owner == new["owner"] \
        and pending is not None and pending.get("phase") != "offered"
    missed = await ctx.get("missed", type_hint=dict)
    if merged is None and not owns and not acks and not missed and not binds:
        return {"changed": False}
    if merged is not None:
        ctx.set("subscribers", merged)
    if owns:
        ctx.set("owner", new["owner"])
    if acks:
        ctx.clear("pending")
    # The first back takes a missed wake: its push or take offers it again, to it first.
    offered = bool(missed) and pending is None and await offer(ctx, missed, first=new["owner"])
    if merged is None and not owns and not acks and not offered and not binds:
        return {"changed": False}
    watch_key(ctx, url)
    return {"changed": True}


@pr.handler()
async def decline(ctx: restate.ObjectContext, arg: dict) -> dict:
    conv = arg.get("conv") if isinstance(arg, dict) else None
    if not isinstance(arg, dict) or not (conv is None or conversation(conv)):
        raise restate.TerminalError(f"PR.decline: {arg!r} is not {{\"conv\": <conversation or null>}}")
    subs = await entries_of(ctx)
    declined = [dict(s, status="declined") if conv in (None, s["conv"]) else s for s in subs]
    if conv and not any(s["conv"] == conv for s in subs):
        declined.append(dict(subscriber({"conv": conv, "via": "unwatch"}, iso(await ctx.time())), owner=conv,
                             status="declined"))
    if declined == subs:
        return {"changed": False}
    ctx.set("subscribers", declined)
    owner = await ctx.get("owner", type_hint=str)
    if owner and any(s["owner"] == owner and s["status"] == "declined" for s in declined):
        ctx.clear("owner")
    return {"changed": True}


@pr.handler()
async def bind(ctx: restate.ObjectContext, arg: dict) -> dict:
    name = lead_arg("bind", ctx.key(), arg)
    if not await bind_lead(ctx, name, "ledger", iso(await ctx.time())):
        return {"changed": False}
    watch_key(ctx, ctx.key())
    return {"changed": True}


@pr.handler()
async def unbind(ctx: restate.ObjectContext, arg: dict) -> dict:
    name = lead_arg("unbind", ctx.key(), arg)
    leads = await ctx.get("leads", type_hint=dict) or {}
    if name not in leads:
        return {"changed": False}
    rest = {k: v for k, v in leads.items() if k != name}
    if rest:
        ctx.set("leads", rest)
    else:
        ctx.clear("leads")
        ended = await ctx.get("ended", type_hint=dict)
        if ended:
            # A prune that came while a lead was bound kept the PR; the last lead's unbind schedules it again.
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
    leads = await ctx.get("leads", type_hint=dict) or {}
    cycle = arg.get("cycle") if isinstance(arg.get("cycle"), str) else ctx.request().id
    if leads:
        from .owner import observe as owner_observe
        due = s["state"] == "OPEN" and bool(s["flags"]) and await settled(ctx, key, s)
        for name in sorted(leads):
            ctx.object_send(owner_observe, key=name, arg={"s": s, "cycle": cycle, "pr": key, "due": due},
                            idempotency_key=f"oobserve:{name}:{cycle}:{key}")
    if s["state"] in ("MERGED", "CLOSED"):
        ctx.clear("ready")
        if not await ctx.get("ended", type_hint=dict):
            await end(ctx, s, cycle, led=bool(leads))
        return
    if await ctx.get("ended", type_hint=dict):
        for name in ("ended", "told", "telling", "delivered"):
            ctx.clear(name)
    if leads:
        ctx.clear("ready")
        return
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
    its ack timer; failed marks it offline with why and offers the wake to the next; unread (its Reason read
    failed) leaves the wake to the next read, or, in a failover, to a retry timer. Or to an end notice,
    {owner, end: true, ok}. A report for any other offer than the pending one changes nothing."""
    who = arg.get("owner") if isinstance(arg, dict) else None
    if not isinstance(who, str) or not conversation(who):
        raise restate.TerminalError(f"PR.report: {arg!r} names no Owner")
    if arg.get("end") is True:
        if not isinstance(arg.get("ok"), bool):
            raise restate.TerminalError(f"PR.report: {arg!r} is not {{owner, end: true, ok}}")
        telling = await ctx.get("telling", type_hint=dict) or {}
        if who not in telling:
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
    if entry is None or entry["status"] == "declined":
        await offer(ctx, wake, tried, failover)
    elif result == "delivered":
        ctx.set("subscribers", mark(subs, who, status="active", offline=None, address=address or entry["address"]))
        await assign(ctx, who, dict(pending, phase="delivered"))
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
    conv = arg.get("conv") if isinstance(arg, dict) else None
    if not conversation(conv) or not isinstance(arg.get("live"), bool):
        raise restate.TerminalError(f"PR.session: {arg!r} is not {{\"conv\": <conversation>, \"live\": <bool>}}")
    key, now = ctx.key(), iso(await ctx.time())
    subs = await entries_of(ctx)
    owner = await ctx.get("owner", type_hint=str)
    entry = next((s for s in subs if s["conv"] == conv), None)
    status, me = (entry["status"], entry["owner"]) if entry else (None, conv)
    if arg["live"]:
        if status not in ("active", "offline"):
            return {"changed": False, "packet": None}
        if status == "offline":
            subs = mark(subs, me, status="active", offline=None)
            ctx.set("subscribers", subs)
        missed = await ctx.get("missed", type_hint=dict)
        if not missed or owner:
            return {"changed": status == "offline", "packet": None}
        # The hook prints the packet, which is the delivery: the Owner only records it.
        from .owner import offer as owner_offer
        gen, nxt = ctx.request().id, after(walk(subs, me, tried=[me]))
        ctx.set("wake", missed)
        await assign(ctx, me, {"key": missed["key"], "to": me, "at": now, "gen": gen, "phase": "delivered", "tried": []})
        ctx.object_send(owner_offer, key=me, arg={"pr": key, "key": missed["key"], "gen": gen, "packet": missed["packet"],
                                                  "next": nxt, "s": None, "delivered": True},
                        idempotency_key=f"offer:{key}:{missed['key']}:{me}:{gen}:resumed")
        return {"changed": True, "packet": wake_text(key, missed["packet"], nxt)}
    pending = await ctx.get("pending", type_hint=dict)
    wake = await ctx.get("wake", type_hint=dict)
    hands_off = bool(pending) and pending["to"] == me and bool(wake) and wake["key"] == pending["key"]
    if status == "active":
        ctx.set("subscribers", offline(subs, me, "session ended", now))
    if owner == me:
        ctx.clear("owner")
    if hands_off:
        await offer(ctx, wake, [*pending.get("tried", []), me], failover=True)
    return {"changed": status == "active" or owner == me or hands_off, "packet": None}


@pr.handler(name="prune")
async def pr_prune(ctx: restate.ObjectContext, arg: dict) -> None:
    ended = await ctx.get("ended", type_hint=dict)
    # A bound lead keeps the PR read until its task closes; its unbind schedules the prune again.
    if ended and isinstance(arg, dict) and arg.get("at") == ended["at"] and not await ctx.get("leads", type_hint=dict):
        from .owner import retire as owner_retire
        for s in await entries_of(ctx):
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
        sub = {name: new[name] for name in ("conv", "address", "worktree", "via", "push", "lead") if name in new}
        got = await ctx.object_call(subscribe, key=promoted["url"], arg={"sub": sub, "take": False, "branch": True})
        forwarded = got["changed"]
        if got.get("ended"):
            ctx.clear("pr")
        elif push["at"] > promoted["at"]:
            ctx.set("pr", dict(promoted, at=push["at"]))
    subs = await ctx.get("subscribers", type_hint=list) or []
    old = next((s["push"] for s in subs if s["conv"] == new["conv"] and s.get("push")), None)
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

