"""Owner, one per session cos wakes, keyed by its conversation (claude-code:<id>, codex:<id>)."""
import os
import sys
from pathlib import Path

import restate

from ..bin import prstate
from ..bin.identities import conversation
from ..bin.ingress import subscribers
from ..bin.prstate import pr_key
from .objects import (RETENTION, RUN, WHERE, EndReport, ask_reviewers, deliver, iso, keep, lookup, my_person, popup,
                      pr_label, send, wake_text)
from .objects import get as pr_get
from .objects import report as pr_report

sys.path.append(str(Path(__file__).resolve().parents[1] / "bin"))
import effects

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


async def session_read(ctx, arg):
    s, cycle = read_arg(arg)
    duty, watched, address, legacy, end = (arg.get(k) for k in ("duty", "watched", "address", "legacy", "end"))
    if not isinstance(watched or False, bool) or not isinstance(address or "", str) \
            or not isinstance(legacy or {}, dict) or not isinstance(end or "", str) \
            or s["state"] in ("MERGED", "CLOSED") and not end:
        raise restate.TerminalError(f"Owner.observe: {arg!r} has a bad watched, address, legacy or end")
    me, url = ctx.key(), s["key"]
    if s["state"] in ("MERGED", "CLOSED"):
        looked = await ctx.run_typed("addr:end", lookup, RUN, me)
        to = looked["address"] or address or ""
        text = (f"cos: {pr_label(url)} {url} {s['state'].lower()}; nothing more comes for it. "
                "Carry on with what waited on it, if anything.")
        if to:
            ok = await ctx.run_typed("end", send, RUN, to, text)
        else:
            nobody_to_tell = looked["read"]
            ok = nobody_to_tell
        told: EndReport = {"owner": me, "end": end, "ok": ok}
        ctx.object_send(pr_report, key=url, arg=told,
                        idempotency_key=f"report:{url}:end:{me}:{cycle}:{end}")
        return
    if not duty:
        return
    prs = await ctx.get("prs", type_hint=dict) or {}
    e = dict(prs.get(url) or {})
    # shortcut: the marks PR kept before its duty Owner did, merged in once; goes with ingress.subscribers().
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
                f"{'no checks' if checks == 'NONE' else 'checks green'}); cos queue lists it")
        if await ctx.run_typed(f"ready:{s['sha']}", popup, RUN, text):
            e["ready"] = keep(popped, s["sha"], iso(await ctx.time()))
    if e != (prs.get(url) or {}):
        ctx.set("prs", {**prs, url: e})


@owner.handler()
async def offer(ctx: restate.ObjectContext, arg: dict) -> None:
    """PR's offer of a wake, {pr, key, gen, packet, next, s, delivered, person, pane, cwd}. The Owner asks the
    cos-actions session of the session's machine (person) to deliver the packet (with its CI round from 2, and the
    footer naming next) to the session in pane, resuming it in cwd when it is gone, and reports the reply: delivered
    or resumed as delivered, failed as failed (deliver failed), unknown or none as unread. Its last reply is kept as
    delivery. delivered: true is a wake the SessionStart hook printed: it is recorded and nothing is sent or
    reported."""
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
    # shortcut: an entry an earlier build wrote names no machine. This build's predecessor reached a session only on
    # this machine, so it is delivered here; drop this once no PR's subscribers lack "person" on the mini.
    person = arg.get("person") or await ctx.run_typed("me", my_person, RUN)
    request = {"id": ctx.request().id, "conv": me, "pane": arg.get("pane") or None, "cwd": arg.get("cwd") or "",
               "packet": wake_text(url, with_round(packet, ci), nxt), "resume": True}
    if person:
        reply = await ctx.run_typed("deliver", deliver, RUN, person, request)
    else:
        reply = {"id": request["id"], "result": "unknown", "why": "reason-network who named no person here"}
    result = {"delivered": "delivered", "resumed": "delivered", "failed": "failed"}.get(reply["result"], "unread")
    if result == "delivered":
        e = dict(e, wake={"key": key, "at": now}, **({"ci": ci} if ci else {}))
    ctx.set("prs", {**prs, url: dict(e, delivery=dict(reply, to=person, at=now))})
    ctx.object_send(pr_report, key=url, arg={"owner": me, "key": key, "gen": gen, "result": result,
                                             "why": "deliver failed" if result == "failed" else "", "address": ""},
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


def unanswered(state, me):
    """The key of the wake this session holds unanswered on the PR whose state this is, or None: it owns the PR and is
    active on it, the wake was delivered to it (a pending with no phase was), the PR's open read still flags that wake,
    and the session has not pushed since the offer (a push while it was offered cannot ack it)."""
    pending, last = state.get("pending") or {}, state.get("last") or {}
    entry = next((s for s in subscribers(state) if s["owner"] == me), {})
    if state.get("owner") != me or entry.get("status") != "active" or pending.get("to") != me \
            or pending.get("phase", "delivered") != "delivered" or pending.get("key") != last.get("wake_key") \
            or last.get("state") != "OPEN" or not last.get("flags"):
        return None
    push = entry.get("push")
    return None if push and push["at"] >= prstate.epoch(pending["at"]) else pending["key"]


@owner.handler()
async def stop(ctx: restate.ObjectContext) -> dict:
    """The session's Stop hook: each wake it holds unanswered (unanswered()), once per wake key, {owed: [{pr, key,
    flags}], reason}. reason, the text the hook refuses the stop with, only with COS_STOP_GATE=block; else None."""
    session_key(ctx.key(), "stop")
    prs = await ctx.get("prs", type_hint=dict) or {}
    owed = []
    for url, e in prs.items():
        if not e.get("wake"):
            continue
        state = await ctx.object_call(pr_get, key=url, arg=None)
        key = unanswered(state, ctx.key())
        if key and key != e.get("nudged"):
            owed.append({"pr": url, "key": key, "flags": state["last"]["flags"]})
    if not owed:
        return {"owed": [], "reason": None}
    ctx.set("prs", {**prs, **{o["pr"]: dict(prs[o["pr"]], nudged=o["key"]) for o in owed}})
    wakes = "; ".join(f"{o['pr']} ({'+'.join(o['flags'])})" for o in owed)
    reason = (f"cos: the WAKE packet above for {wakes} is not answered.\n"
              "If you already handled it, stop again; otherwise finish it, push once, then stop.")
    return {"owed": owed, "reason": reason if os.environ.get("COS_STOP_GATE") == "block" else None}


@owner.handler(name="get", kind="shared")
async def get(ctx: restate.ObjectSharedContext) -> dict:
    return {name: await ctx.get(name) for name in await ctx.state_keys()}
