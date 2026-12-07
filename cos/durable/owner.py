"""Owner, one per session cos wakes, keyed by its conversation (claude-code:<id>, codex:<id>)."""
import math
import sys
from datetime import timedelta
from pathlib import Path

import restate

from ..bin import prstate
from ..bin.identities import conversation
from ..bin.ingress import subscribers
from ..bin.prstate import pr_key
from .objects import (NOTICES, RETENTION, RUN, WHERE, EndReport, ack_delay, ask_reviewers, deliver, held, iso, keep,
                      my_person, popup, pr_label, wake_text)
from .objects import get as pr_get
from .objects import report as pr_report

sys.path.append(str(Path(__file__).resolve().parents[1] / "bin"))
import effects
import machine

owner = restate.VirtualObject("Owner", idempotency_retention=RETENTION)


def session_key(key, handler):
    if not conversation(key):
        raise restate.TerminalError(f"Owner.{handler}: {key!r} is not a conversation")


def read_arg(arg):
    s = arg.get("s") if isinstance(arg, dict) else None
    url = arg.get("pr") if isinstance(arg, dict) else None
    cycle = arg.get("cycle") if isinstance(arg, dict) else None
    if not isinstance(s, dict) or s.get("state") not in ("OPEN", "MERGED", "CLOSED") or not isinstance(s.get("flags"), list) \
            or not isinstance(s.get("wake_key"), str) or not isinstance(s.get("sha"), str) \
            or not isinstance(url, str) or pr_key(url) != url or not isinstance(cycle, str) \
            or not isinstance(arg.get("duty", False), bool):
        raise restate.TerminalError(f"Owner.observe: {arg!r} is not {{s, cycle, pr, duty}} with a derived state")
    return dict(s, key=url), cycle


def with_round(packet, ci):
    if not ci or ci["round"] < 2:
        return packet
    head, _, rest = packet.partition("\n")
    return "\n".join([head, prstate.round_line(ci["round"]), *([rest] if rest else [])])


async def to_session(ctx, arg, packet, resume, fyi=None):
    """(person, reply): deliver's reply from the cos-actions session of the session's machine (arg's person) for
    packet, sent to the session in arg's pane and resumed in arg's cwd when it is gone and resume is true. With fyi,
    a PR, the host sends it as an FYI, which starts no turn, when the session leads an open task on that PR."""
    person = arg.get("person") or await ctx.run_typed("me", my_person, RUN)
    request = {"id": ctx.request().id, "conv": ctx.key(), "pane": arg.get("pane") or None, "cwd": arg.get("cwd") or "",
               "packet": packet, "resume": resume, **({"fyi": fyi} if fyi else {})}
    if not person:
        return person, {"id": request["id"], "result": "unknown", "why": "reason-network who named no person here"}
    return person, await deliver(ctx, person, request)


async def session_read(ctx, arg):
    """A read of the PR, from PR.observe. A merged or closed PR's end notice ({s, cycle, pr, end, person, pane, cwd})
    goes to the session through its machine's cos-actions, never resuming it, as an FYI when the session leads the PR's
    open task there. Its report is ok unless that machine replied unknown or not at all, which PR tells again at the
    next read; failed (gone or elsewhere) is given up. Else, for the PR's duty Owner, its reviewers re-requested and
    its ready pop-up."""
    s, cycle = read_arg(arg)
    duty, watched, legacy, end = (arg.get(k) for k in ("duty", "watched", "legacy", "end"))
    if not isinstance(watched or False, bool) or not isinstance(legacy or {}, dict) or not isinstance(end or "", str) \
            or not all(isinstance(arg.get(k) or "", str) for k in WHERE) \
            or s["state"] in ("MERGED", "CLOSED") and not end:
        raise restate.TerminalError(f"Owner.observe: {arg!r} has a bad watched, legacy, end, person, pane or cwd")
    me, url = ctx.key(), s["key"]
    if s["state"] in ("MERGED", "CLOSED"):
        text = (f"cos: {pr_label(url)} {url} {s['state'].lower()}; nothing more comes for it. "
                "Carry on with what waited on it, if anything.")
        _, reply = await to_session(ctx, arg, text, resume=False, fyi=url)
        told: EndReport = {"owner": me, "end": end, "ok": reply["result"] != "unknown",
                           "notice": "delivered" if reply["result"] == "delivered" else
                           "gone" if reply.get("gone") is True else "missed"}
        ctx.object_send(pr_report, key=url, arg=told,
                        idempotency_key=f"report:{url}:end:{me}:{cycle}:{end}")
        return
    if not duty:
        return
    prs = await ctx.get("prs", type_hint=dict) or {}
    e = dict(prs.get(url) or {})
    # shortcut: the marks PR kept before its duty Owner did, merged in once; delete it once `cos durable status`
    # on the orchestrator counts no `PR popped` or `PR rerequested`.
    for mark, old in (("ready", (legacy or {}).get("popped")), ("rerequested", (legacy or {}).get("rerequested"))):
        if isinstance(old, dict):
            e[mark] = {**old, **(e.get(mark) or {})}
    if e.get("ci") and (s.get("checks") or {}).get("rollup") == "SUCCESS":
        del e["ci"]
    done = e.get("rerequested") or {}
    who = [r for r in s.get("rerequest") or [] if done.get(r) != s["sha"]]
    if who:
        try:
            await ctx.run_typed(f"rerequest:{s['sha']}:{','.join(who)}", ask_reviewers, RUN, url, s["number"], who)
        except restate.TerminalError:
            await ctx.run_typed(f"rerequest-failed:{s['sha']}:{','.join(who)}", popup, RUN,
                                f"cos {pr_label(url)}: re-requesting review from {', '.join(who)} on {url} failed; "
                                "request it yourself")
        for r in who:
            done = keep(done, r, s["sha"])
        e["rerequested"] = done
    popped = e.get("ready") or {}
    if s.get("ready") is True and watched and s["sha"] not in popped:
        checks = (s.get("checks") or {}).get("rollup") or ""
        text = (f"cos {pr_label(url)}: {s.get('title') or ''} {url} is ready to merge (review {s.get('review') or ''}, "
                f"{'no checks' if checks == 'NONE' else prstate.blocked(s) or 'checks green'}); cos queue lists it")
        if await ctx.run_typed(f"ready:{s['sha']}", popup, RUN, text):
            e["ready"] = keep(popped, s["sha"], iso(await ctx.time()))
    if e != (prs.get(url) or {}):
        ctx.set("prs", {**prs, url: e})


@owner.handler()
async def offer(ctx: restate.ObjectContext, arg: dict) -> None:
    """PR's offer of a wake, {pr, key, gen, packet, next, s, delivered, person, pane, cwd}. The Owner asks the
    cos-actions session of the session's machine (person) to deliver the packet (with its CI round from 2, and the
    footer naming next) to the session in pane, resuming it in cwd when it is gone, and reports the reply: delivered
    or resumed as delivered (resumed as started too), failed as failed (deliver failed), unknown or none as unread.
    Its last reply is kept as delivery. delivered: true is a wake the SessionStart hook printed: it is recorded and
    nothing is sent or reported."""
    session_key(ctx.key(), "offer")
    url, key, gen, packet, nxt, s = (arg.get(k) for k in ("pr", "key", "gen", "packet", "next", "s")) \
        if isinstance(arg, dict) else (None,) * 6
    if not isinstance(url, str) or pr_key(url) != url or not isinstance(key, str) or len(key.split("/")) < 3 \
            or not all(isinstance(v, str) for v in (gen, packet, nxt)) or not (s is None or isinstance(s, dict)) \
            or not isinstance(arg.get("delivered", False), bool) \
            or not all(isinstance(arg.get(k) or "", str) for k in WHERE):
        raise restate.TerminalError(f"Owner.offer: {arg!r} is not {{pr, key, gen, packet, next, s, delivered, person, "
                                    "pane, cwd}")
    me, now = ctx.key(), int(await ctx.time())
    prs = await ctx.get("prs", type_hint=dict) or {}
    e = {k: v for k, v in (prs.get(url) or {}).items() if k != "offer"}
    if arg.get("delivered"):
        ctx.set("prs", {**prs, url: dict(e, wake={"key": key, "at": now})})
        return
    ctx.set("prs", {**prs, url: dict(e, offer={"key": key, "gen": gen, "packet": packet, "next": nxt, "at": now})})
    ci = effects.ci_round(e.get("ci"), url, me, s) if s else None
    person, reply = await to_session(ctx, arg, wake_text(url, with_round(packet, ci), nxt), resume=True)
    result = {"delivered": "delivered", "resumed": "delivered", "failed": "failed"}.get(reply["result"], "unread")
    if result == "delivered":
        e = dict(e, wake={"key": key, "at": now}, **({"ci": ci} if ci else {}))
    ctx.set("prs", {**prs, url: dict(e, delivery=dict(reply, to=person, at=now))})
    ctx.object_send(pr_report, key=url, arg={"owner": me, "key": key, "gen": gen, "result": result,
                                             "why": "deliver failed" if result == "failed" else "", "address": "",
                                             "started": reply["result"] == "resumed"},
                    idempotency_key=f"report:{url}:{key}:{me}:{gen}:{result}")


@owner.handler()
async def observe(ctx: restate.ObjectContext, arg: dict) -> None:
    session_key(ctx.key(), "observe")
    await session_read(ctx, arg)


@owner.handler()
async def retire(ctx: restate.ObjectContext, arg: dict) -> None:
    """PR.prune cleared the PR, {pr}: its entry goes, and an Owner with no PR left holds nothing."""
    session_key(ctx.key(), "retire")
    url = arg.get("pr") if isinstance(arg, dict) else None
    if not isinstance(url, str) or pr_key(url) != url:
        raise restate.TerminalError(f"Owner.retire: {arg!r} is not {{pr}}")
    prs = await ctx.get("prs", type_hint=dict) or {}
    if url not in prs:
        return
    rest = {k: v for k, v in prs.items() if k != url}
    if rest:
        ctx.set("prs", rest)
    else:
        ctx.clear_all()


# A reap whose close got no answer goes again at the bound, or from the bound on an ack delay later, this many times in
# all, then pops up the human.
REAPS = 3
# A close the lead's machine answered busy (its pane may be mid-turn) is asked again this much later, until the bound.
BUSY = timedelta(seconds=60)


@owner.handler()
async def reap(ctx: restate.ObjectContext, arg: dict) -> None:
    """PR.report's send once this session was told its PR ended, {pr, told, notice, try, busy, by}: while the PR still
    reads merged or closed and still counts this session told at told, the cos-actions session of the machine its
    subscriber entry names closes the ledger task it leads on the PR (cos close), if any. by, the bound (epoch
    seconds), is set by PR.report, an ack delay after it took the notice, and carried by every retry; a reap with no
    by, which an earlier build scheduled an ack delay after told, is at the bound. Before the bound the request is
    close_idle, which that machine answers busy while the lead's pane may be mid-turn: a busy answer reaps again BUSY
    later, the last time at the bound, and a host too old to know close_idle (bad request) or an entry that names no
    machine reaps again at the bound; none of these is kept or uses up a try. From the bound on the request is close,
    which closes whatever the pane reads. Any other reply is kept as close. An unknown reply reaps again at the bound,
    or from the bound on an ack delay later, up to REAPS in all; the last one, an entry that names no machine, or a
    host too old to know a close request pops up the human. A refusal is the host's to report: it asks the task's
    driver. A close already answered delivered or failed for that told, or tried as often, is not asked again."""
    session_key(ctx.key(), "reap")
    url, told, tried, busy, by = (arg.get(k) for k in ("pr", "told", "try", "busy", "by")) \
        if isinstance(arg, dict) else (None,) * 5
    # by: no bool, and finite and small enough for a delay (nan, inf and an int too big for a float fail too).
    if not isinstance(url, str) or pr_key(url) != url or not isinstance(told, str) \
            or arg.get("notice", "missed") not in NOTICES or not isinstance(tried or 1, int) \
            or not isinstance(busy or 0, int) or by is not None and not (type(by) in (int, float) and abs(by) < 1e11):
        raise restate.TerminalError(f"Owner.reap: {arg!r} is not {{pr, told, notice, try, busy, by}}")
    me, tried, busy, state = ctx.key(), tried or 1, busy or 0, await ctx.object_call(pr_get, key=url, arg=None)
    prs = await ctx.get("prs", type_hint=dict) or {}
    done = (prs.get(url) or {}).get("close") or {}
    answered = done.get("told") == told \
        and (done.get("result") in ("delivered", "failed") or done.get("try", 0) >= tried)
    if (state.get("last") or {}).get("state") not in ("MERGED", "CLOSED") or (state.get("told") or {}).get(me) != told \
            or answered:
        return
    entry = next((s for s in subscribers(state) if s["owner"] == me), {})
    person = entry.get("person") or ""
    now = await ctx.time()
    by = now if by is None else by
    idle = now < by
    request = {"id": ctx.request().id, "conv": me, "close_idle" if idle else "close": url,
               "notice": arg.get("notice", "missed"), "pane": entry.get("pane") or None, "end": told}
    reply = await deliver(ctx, person, request) if person else \
        {"id": request["id"], "result": "failed", "why": "its subscriber entry names no machine"}
    now = await ctx.time()
    old = reply["result"] == "failed" and reply["why"].startswith("bad request")
    # Whole seconds, rounded up: a delay cut to Restate's milliseconds could wake it just short of the bound.
    left = timedelta(seconds=max(math.ceil(by - now), 0))
    if idle and (reply["result"] == "busy" or old or not person):
        ctx.object_send(reap, key=me, arg={**arg, "busy": busy + 1, "by": by},
                        send_delay=min(BUSY, left) if reply["result"] == "busy" else left,
                        idempotency_key=f"reap:{url}:{me}:{told}:{tried}:busy{busy + 1}")
        return
    close = {**reply, "to": person, "told": told, "try": tried, "at": int(now)}
    ctx.set("prs", {**prs, url: dict(prs.get(url) or {}, close=close)})
    if reply["result"] == "unknown" and tried < REAPS:
        ctx.object_send(reap, key=me, arg={**arg, "try": tried + 1, "by": by}, send_delay=left if idle else ack_delay(),
                        idempotency_key=f"reap:{url}:{me}:{told}:{tried + 1}")
    elif reply["result"] == "unknown" or not person or old:
        await ctx.run_typed("reap-popup", popup, RUN,
                            f"cos {pr_label(url)}: {url} ended, and the task {me} leads on it was not closed on "
                            f"{person or 'its machine'}: {reply['why']}; run cos close <task> there by hand")


def unanswered(state, me):
    """The key of the wake this session holds unanswered on the PR whose state this is, or None: it holds the wake
    (held()), the PR's open read still flags that wake, and the session has not pushed since the offer (a push while it
    was offered cannot ack it)."""
    pending, last, entry = state.get("pending") or {}, state.get("last") or {}, held(state, me)
    if not entry or pending.get("key") != last.get("wake_key") or last.get("state") != "OPEN" or not last.get("flags"):
        return None
    push = entry.get("push")
    return None if push and push["at"] >= prstate.epoch(pending["at"]) else pending["key"]


def blocks() -> bool:
    return (machine.read() or {}).get("stop_gate") == "block"


@owner.handler()
async def stop(ctx: restate.ObjectContext, arg=None) -> dict:
    """The session's Stop hook: each wake it holds unanswered (unanswered()), once per wake key, {owed: [{pr, key,
    flags}], reason}. reason, the text the hook refuses the stop with, only while machine.json's stop_gate is block
    (cos machine --write --stop-gate block), read at each stop that owes one; else None.
    arg {seen: [{pr, key}]}: the wakes the hook already named to its session, which are not owed again; the hook keeps
    that record, so a wake named to a hook that gave up waiting is owed at the next stop. With no arg, as an earlier
    build's hook sends, each wake owed is marked named here."""
    session_key(ctx.key(), "stop")
    seen = arg.get("seen") if isinstance(arg, dict) else None
    if arg is not None and not (isinstance(seen, list) and all(
            isinstance(w, dict) and isinstance(w.get("pr"), str) and isinstance(w.get("key"), str) for w in seen)):
        raise restate.TerminalError(f"Owner.stop: {arg!r} is not {{seen: [{{pr, key}}]}}")
    seen = None if seen is None else {(w["pr"], w["key"]) for w in seen}
    prs = await ctx.get("prs", type_hint=dict) or {}
    owed = []
    for url, e in prs.items():
        if not e.get("wake"):
            continue
        state = await ctx.object_call(pr_get, key=url, arg=None)
        key = unanswered(state, ctx.key())
        if key and key != e.get("nudged") and (url, key) not in (seen or ()):
            owed.append({"pr": url, "key": key, "flags": state["last"]["flags"]})
    if not owed:
        return {"owed": [], "reason": None}
    if seen is None:
        ctx.set("prs", {**prs, **{o["pr"]: dict(prs[o["pr"]], nudged=o["key"]) for o in owed}})
    wakes = "; ".join(f"{o['pr']} ({'+'.join(o['flags'])})" for o in owed)
    reason = (f"cos: the WAKE packet above for {wakes} is not answered.\n"
              "If you already handled it on GitHub, stop again; otherwise push once, or answer with "
              'cos ack <PR url> "<why>" (--ask to put a question to your human), then stop.')
    return {"owed": owed, "reason": reason if await ctx.run_typed("gate", blocks, RUN) else None}


@owner.handler(name="get", kind="shared")
async def get(ctx: restate.ObjectSharedContext) -> dict:
    return {name: await ctx.get(name) for name in await ctx.state_keys()}
