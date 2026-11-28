"""Owner, one per agent cos wakes, keyed by its conversation (claude-code:<id>, codex:<id>). A ledger task that names
the conversation (its conv field) makes the Owner that task's: Ledger.tick hands it the row each tick, and the PR
the task holds pins its entry and hands it every read (pinned: true). Each PR's marks are kept in prs, a pinned one's
marked pinned, so a session's PRs and its task's PR never mix."""
import hashlib
import os
import re
import sys
from datetime import timedelta
from pathlib import Path
from typing import NamedTuple

import restate

from ..bin import prstate
from ..bin.identities import conversation, owner_hash
from ..bin.prstate import pr_key
from ..ledger.cli import LEDGER as LEDGER_NAME
from .objects import (NAME, RETENTION, RUN, EndReport, ask_reviewers, iso, keep, lookup, popup, pr_label, send,
                      task_ref, wake_text)
from .objects import get as pr_get, report as pr_report, session as pr_session

sys.path.append(str(Path(__file__).resolve().parents[1] / "bin"))
import effects

# restate-server aborts and reruns an attempt that sends nothing for its inactivity timeout plus its abort timeout
# (1 min + 10 min by default in 1.8.1). An Owner's longest effect, a resume (wt-impl 120 s, the leadpane lock 60 s,
# rex-agents 120 s), stays inside it; this pins the bound whatever the server's own settings say.
ABORT = timedelta(minutes=30)
owner = restate.VirtualObject("Owner", idempotency_retention=RETENTION, abort_timeout=ABORT)

STALE = timedelta(seconds=float(os.environ.get("COS_WAKE_STALE_S") or effects.minutes("COS_WAKE_STALE_MIN", 120)))
SILENT_S = float(os.environ.get("COS_SILENT_S") or effects.SILENT_S)
WHO_HOLD = 3
RESUME_S = 120
SLOW = restate.RunOptions(max_attempts=3, max_duration=timedelta(minutes=10))
WAITS = ("none", "waiting", "ready", "invalid")
TASK_STATE = ("task", "dir", "machine", "wait", "seen", "alerts", "chase", "resumed", "reminded")
RECIPE = ("name", "launcher", "harness", "cwd", "config_dir", "recorded", "machine")
NUDGE_TEXT = ('cos: your PR is ready to merge and your task has no lesson: line, though it was woken. '
              'Record one per correction you took (a review thread, a red CI run, an overruled assumption, a '
              'blocked command) now: ledger say "$LEDGER_AS" "lesson: <what was wrong> -> <what was right>; '
              '<link or file:line>". The merge closes you.')


async def ledger_verb(ctx, folder, argv, actor="heartbeat", read=None):
    """One verb on the task's ledger, called on its Ledger object: append for a write, the shared handler read
    names for a read. No ledger subprocess, so no endpoint thread waits on this endpoint. Its {"data", "text"}, or
    {"error", "message"} (a refusal, or a step that failed every retry)."""
    from . import ledger
    handler = getattr(ledger, read) if read else ledger.append
    try:
        return await ctx.object_call(handler, key=Path(folder).name, arg={"argv": argv, "actor": actor})
    except restate.TerminalError as exc:
        print(f"cos: {Path(folder).name}: ledger {argv[0]} failed: {exc}", file=sys.stderr)
        return {"error": "failed", "message": str(exc)}


def notify(folder: str, text: str) -> bool:
    return popup(f"{Path(folder).name} {text}")


def who_read() -> bool:
    return effects.read_json(lambda d: isinstance(d, dict) and isinstance(d.get("sessions"), list),
                             effects.REASON, "who", "--json", timeout=60) is not None


def chief_of(folder: str):
    return effects.chief_address(folder, timeout=60)[1]


def stamp_of(worktree: str, ev: str):
    try:
        return Path(worktree, ev).stat().st_mtime_ns
    except (OSError, TypeError):
        return "-"


# Each action on the agent's machine (machine: None here, else its name) goes through effects.act, the one place a
# transport to another machine plugs in. cos evidence and cos close read the task's worktree, so they run there too,
# and make their own ledger calls over ingress, as any CLI does.
def evidence_run(folder: str, task: str, machine=None) -> dict:
    return effects.act(machine, "evidence", folder, task, timeout=60)


def close_run(folder: str, task: str, machine=None) -> dict:
    return effects.act(machine, "close", folder, task, timeout=120)


def root_ff(repo: str, machine=None) -> str:
    return effects.act(machine, "fast-forward", repo) or "-"


def includes(t: dict, machine=None) -> bool:
    effects.act(machine, "refresh-includes", t, True)
    return True


def pane(w: dict, machine=None):
    return effects.act(machine, "pane", w)


def status(t: dict, conv: str, machine=None) -> bool:
    return effects.act(machine, "status", t, conv, timeout=60)


def resume_run(folder: str, t: dict, text: str, machine=None) -> bool:
    return effects.act(machine, "resume", folder, t, text, timeout=RESUME_S)


def rerequest_run(url: str, number: int, who: list) -> bool:
    return effects.request_reviewers(url, number, who, timeout=60)


def packet(s: dict, ci) -> str:
    return effects.packet(s, ci)


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def task_pr(t):
    return pr_key(((t or {}).get("fields") or {}).get("pr"))


def conv_key(key, handler):
    if not conversation(key):
        raise restate.TerminalError(f"Owner.{handler}: {key!r} is not a conversation")


def marks_for(prs, url, pinned):
    """prs[url] as this mode keeps it: the task's pinned PR's marks, or a session's. A PR that changes mode starts
    its marks over, so neither reads the other's."""
    e = prs.get(url) or {}
    return dict(e) if bool(e.get("pinned")) == pinned else ({"pinned": True} if pinned else {})


class Located(NamedTuple):
    where: str
    address: str | None
    conv: str | None


class Turn:
    """One act on one read of the task's PR, with the alerts that read finds."""

    def __init__(self, ctx, t, folder, machine, wait, prs, s, cycle, now):
        self.ctx, self.t, self.folder, self.wait, self.s, self.cycle, self.now = ctx, t, folder, wait, s, cycle, now
        self.machine = machine
        self.prs = prs
        self.task, self.name = t["id"], t.get("lead") or t["id"]
        self.f = t.get("fields") or {}
        self.owner, self.url = self.f.get("owner") or "", s["key"] if s else task_pr(t)
        self.found, self.seen, self.records = {}, None, []

    async def get(self, name, hint=dict):
        return await self.ctx.get(name, type_hint=hint)

    def mark(self, name):
        return marks_for(self.prs, self.url, True).get(name)

    def put(self, name, value):
        self.prs[self.url] = dict(marks_for(self.prs, self.url, True), **{name: value})
        self.ctx.set("prs", self.prs)

    def drop(self, name):
        e = marks_for(self.prs, self.url, True)
        if name in e:
            del e[name]
            self.prs[self.url] = e
            self.ctx.set("prs", self.prs)

    async def run(self, name, fn, *args, options=RUN):
        return await self.ctx.run_typed(name, fn, options, *args)

    async def locate(self):
        if self.seen is None:
            seen = await self.get("seen") or {}
            where, conv, address = seen.get("where") or "gone", seen.get("conv"), None
            if where == "live" and conv:
                looked = await self.run(f"addr:{conv}", lookup, conv, await self.get("address", str) or "")
                where, address = ("live", looked["address"] or None) if looked["read"] else ("unread", None)
            self.seen = Located(where, address, conv)
        return self.seen

    async def to_lead(self, name, text):
        where, address, _ = await self.locate()
        return where == "live" and bool(address) and await self.run(name, send, address, text)

    def log(self, record):
        self.records.append(record)

    async def ledger(self, argv, actor="heartbeat", read=None):
        return await ledger_verb(self.ctx, self.folder, argv, actor, read)

    def flush(self):
        """One Ledger.log per act, so a wake and the outcome it closes land in wakes.jsonl in that order."""
        if not self.records:
            return
        from .ledger import log, record_id
        ledger, first = Path(self.folder).name, self.records[0]
        self.ctx.object_send(log, key=ledger, arg={"records": self.records},
                             idempotency_key=f"log:{ledger}:{record_id(first)}:{first['kind']}")

    async def outcome(self, replaced=False, next_id=None):
        w = self.mark("wake")
        if not w or not w.get("open"):
            return
        parts = w["key"].split("/")
        sha, flags, s = parts[0], parts[1].split("+"), self.s
        if not replaced and (s["sha"], s["flags"], s["state"]) == (sha, flags, "OPEN"):
            return
        self.log(effects.outcome_record(w["id"], iso(self.now), int(self.now) - w["at"], sha, flags, s, next_id))
        self.put("wake", dict(w, open=False))

    async def woke(self, key, conv, via, s=None):
        wake = digest(f"{self.url} {key} {self.now}")
        self.log(effects.wake_record(wake, iso(self.now), self.t, conv, via, self.f.get("pr") or self.url, s or self.s))
        await self.outcome(replaced=True, next_id=wake)
        self.put("wake", {"key": key, "id": wake, "open": True, "at": int(self.now)})
        self.ctx.object_send(stale, key=self.ctx.key(), arg={"id": wake}, send_delay=STALE,
                             idempotency_key=f"stale:{self.ctx.key()}:{wake}")

    def read_of(self, o):
        s = self.mark("s")
        return o.get("s") or (s if s and s["wake_key"] == o["key"] else None)

    async def still_held(self, o):
        pending = (await self.ctx.object_call(pr_get, key=self.url, arg=None)).get("pending") or {}
        if (pending.get("to"), pending.get("gen")) == (self.ctx.key(), o["gen"]):
            return True
        self.drop("offer")
        return False

    def answer(self, o, result, why="", address=""):
        if result != "deferred":
            self.drop("offer")
        report_offer(self.ctx, self.url, o, result, why, address)

    async def offered(self, found):
        o = self.mark("offer")
        s = self.read_of(o)
        w = self.mark("wake")
        if w and w["key"] == o["key"]:
            return self.answer(o, "delivered")
        if not s or self.t.get("state") in ("done", "dropped") or self.wait.get("status", "none") != "none":
            return self.answer(o, "deferred")
        where, address, conv = await self.locate()
        if where != "live":
            return self.answer(o, "deferred")
        if not await self.still_held(o):
            return
        key = o["key"]
        ci = effects.ci_round(self.mark("ci"), self.url, self.owner, s)
        if address:
            await self.run(f"includes:{key}", includes, self.t, self.machine, options=SLOW)
            text = await self.run(f"packet:{key}", packet, s, ci)
        if not address or not await self.run(f"send:wake:{key}", send, address, text):
            found[f"no-worker:{self.task}"] = ""
            return self.answer(o, "failed", "send failed")
        await self.woke(key, conv, "lead", s)
        if ci:
            self.put("ci", ci)
            self.rounds(found, s)
        self.answer(o, "delivered", address=address)

    def rounds(self, found, s):
        ci = self.mark("ci")
        if ci and ci.get("owner") == self.owner and ci["round"] >= prstate.CI_ROUNDS_ALERT:
            found[f"ci-rounds:{self.task}@{ci['sha'][:7]}"] = (
                f"round {ci['round']}: {', '.join(ci['failed'])} failed again on PR #{s['number']} @ {ci['sha'][:7]}")

    async def escalate(self, old):
        s, w = self.s, self.mark("wake")
        if w and w["key"] == s["wake_key"] and s["state"] == "OPEN" and s["flags"]:
            self.found.update({a: n for a, n in old.items() if a.startswith(f"unresolved:{self.task}@")})
        self.rounds(self.found, s)

    async def rerequest(self):
        s, sha = self.s, self.s["sha"][:7]
        done = self.mark("rerequested") or {}
        who = [r for r in s.get("rerequest") or [] if not str(done.get(r) or "").startswith(f"{sha} ")]
        if not who:
            return
        if await self.run(f"rerequest:{sha}:{','.join(who)}", rerequest_run, self.url, s["number"], who):
            self.put("rerequested", {**done, **{r: f"{sha} {int(self.now)}" for r in who}})
        else:
            self.found[f"rerequest:{self.task}"] = ""

    async def evidence(self, old):
        s, ev = self.s, self.f.get("evidence") or ""
        stamp = await self.run(f"stamp:{s['sha']}", stamp_of, self.f.get("worktree") or "", ev) if ev else "-"
        key, a = f"{s['sha']} {ev} {stamp}", f"evidence:{self.task}"
        m = self.mark("evidence")
        if not m or m["key"] != key:
            got = await self.run(f"evidence:{s['sha']}:{stamp}", evidence_run, self.folder, self.task, self.machine)
            lines = [x[len("cos-evidence: "):] for x in got["err"].splitlines() if x.startswith("cos-evidence: ")][:10]
            if not got["ok"] and (not lines or re.fullmatch(
                    rf"{re.escape(self.task)}: (no open task|gh pr view \S+ failed)", lines[0])):
                if a in old:
                    self.found[a] = old[a]
                return False
            m = {"key": key, "sha": s["sha"], "ok": got["ok"], "lines": [] if got["ok"] else lines,
                 **{k: [prstate.one_line(x[len(k) + 2:]) for x in got["out"].splitlines() if x.startswith(f"{k}: ")][:5]
                    for k in ("review", "unproven")}, "told": (m or {}).get("told")}
            self.put("evidence", m)
        if m["ok"]:
            return True
        sha = s["sha"][:7]
        self.found[a] = f"PR #{s['number']} is ready but cos evidence fails at {sha}: {'; '.join(m['lines'])}"
        if m.get("told") != s["sha"] and await self.to_lead(f"send:evidence:{s['sha']}", (
                f"cos: PR #{s['number']} @ {sha} is ready to merge, but cos evidence fails, so the "
                "human is not told:\n" + "\n".join(m["lines"]) + '\ndo: fix .cos/evidence.json at the PR head '
                'until cos evidence "$LEDGER_AS" passes; the ready notice goes out then.')):
            self.put("evidence", dict(m, told=s["sha"]))
        return False

    async def ready(self, old):
        s, sha, ledger = self.s, self.s["sha"][:7], Path(self.folder).name
        if self.wait.get("after", "-") == "-" and await self.evidence(old):
            r = self.mark("ready") or {}
            if r.get("sha") != sha:
                text = (f"{self.task}: #{s['number']} {s['title']} {self.f.get('pr')} is ready to merge (review "
                        f"{s['review']}, {'no checks' if s['checks']['rollup'] == 'NONE' else 'checks green'})"
                        + prstate.focus(self.mark("evidence")))
                if await self.run(f"popup:ready:{sha}", notify, self.folder, text):
                    r = dict(r, sha=sha, said=f"due {sha}", told=f"due {sha}")
                    self.put("ready", r)
                else:
                    self.found[f"pr-ready:{self.task}"] = ""
            if r.get("sha") == sha:
                if r.get("said") == f"due {sha}" and "data" in await self.ledger(
                        ["say", self.task, f"ready: #{s['number']} @ {sha}"], actor="driver"):
                    r = dict(r, said=sha)
                chief = await self.run(f"chief:{sha}", chief_of, self.folder) if r.get("told") == f"due {sha}" else None
                if chief and await self.run(f"chief:ready:{sha}", send, chief, (
                        f"cos {ledger}: ready to merge, told the human: {self.task} #{s['number']} "
                        f"{self.f.get('pr')} @ {sha}")):
                    r = dict(r, told=sha)
                if r != self.mark("ready"):
                    self.put("ready", r)
        r = self.mark("ready") or {}
        if r.get("sha") == sha and r.get("lessons_asked") != sha and self.mark("wake") \
                and (await self.locate()).where == "live":
            got = await self.ledger(["show", self.task], read="show")
            history = (got.get("data") or {}).get("history") if isinstance(got.get("data"), dict) else None
            n = sum(1 for e in history if isinstance(e, dict) and e.get("kind") == "say"
                    and str(e.get("text") or "").startswith("lesson:")) if isinstance(history, list) else None
            if n is not None and (n or await self.to_lead(f"send:lessons:{sha}", NUDGE_TEXT)):
                self.put("ready", dict(r, lessons_asked=sha))

    async def stalled(self):
        s, sha = self.s, self.s["sha"][:7]
        updated = prstate.epoch(s.get("updated_at") or "")
        if updated is None or self.now - updated < effects.STALLED_S or s["flags"] or self.mark("stalled") == sha:
            return
        if await self.run(f"popup:stalled:{sha}", notify, self.folder, (
                f"PR {self.f.get('pr')} has had no GitHub activity for {effects.STALLED_S // 60} minutes: "
                f"checks {s['checks']['rollup']}, review {s['review']}")):
            self.put("stalled", sha)
        else:
            self.found[f"stalled:{self.task}"] = ""

    async def end(self):
        s, task, pr = self.s, self.task, self.f.get("pr") or self.url
        state, ledger = s["state"].lower(), Path(self.folder).name
        self.drop("ci")
        e = self.mark("end") or {}
        if e.get("closed"):
            return
        if not await self.run("who", who_read) and e.get("who_held", 0) < WHO_HOLD:
            self.put("end", dict(e, who_held=e.get("who_held", 0) + 1))
            return
        where, lead_to, _ = await self.locate()
        lead_to = lead_to if where == "live" else None
        told = e.get("told") or {}
        if lead_to and lead_to not in told and await self.run(f"send:ended:{lead_to}", send, lead_to, (
                f"cos: {task} {pr} {state}; nothing more comes for it. "
                "Carry on with what waited on it, if anything.")):
            e = dict(e, told={**told, lead_to: 1})
            self.put("end", e)
        if s["state"] == "MERGED" and self.f.get("repo") and "root" not in e:
            e = dict(e, root=await self.run("root", root_ff, self.f["repo"], self.machine, options=SLOW))
            self.put("end", e)
        left = "" if e.get("root") in (None, "-") else e["root"]
        if "item" not in e:
            asked = await self.ledger([
                "ask", "-", f"ended:{task}: {pr} {state}; cos closes its lead. "
                + (f"{left}; fast-forward it yourself once that is settled. " if left else "")
                + "Record its lessons, start what waited on it, then answer this item.",
                "--to", "driver", "--key", effects.item_key(f"{pr}:ended")])
            n = asked["data"]["seq"] if "data" in asked else None
            if n is not None:
                e = dict(e, item=n)
                self.put("end", e)
        if not e.get("rang"):
            n = e.get("item")
            chief = await self.run("chief", chief_of, self.folder)
            if chief or n is None:
                line = f"ended:{task} {pr} {state}" + (
                    "; its ledger inbox item failed" + (f"; {left}" if left else "") if n is None
                    else f" (ledger inbox #{n})")
                if not (chief and await self.run("chief:ended", send, chief, f"cos {ledger}: {line}")
                        or await self.run("popup:rang", notify, self.folder, f"the chief was not rung: {line}")):
                    return
                e = dict(e, rang=True, **({"item": "-"} if n is None else {}))
                self.put("end", e)
        got = await self.run("close", close_run, self.folder, task, self.machine, options=SLOW)
        if got["ok"]:
            e = dict(e, closed=True)
            if not e.get("popped") and (effects.human_merged(s, self.now) or await self.run(
                    "popup:ended", notify, self.folder, f"{task} {state}: {pr}; {got['out'].strip()}")):
                e = dict(e, popped=True)
            self.put("end", e)
            return
        self.found[f"close-failed:{task}"] = ""
        if lead_to and not e.get("close_told") and await self.run("send:close-refused", send, lead_to, (
                f"cos: cos close {task} refused: {(got['err'] or got['out']).strip()[:300]}. "
                "Fix what it names; cos runs it again each tick.")):
            self.put("end", dict(e, close_told=True))


    async def read(self, old):
        s = self.s
        await self.outcome()
        if s["state"] in ("MERGED", "CLOSED"):
            await self.end()
            return
        ci = self.mark("ci")
        if ci and (ci.get("owner") != self.owner or s["checks"].get("rollup") == "SUCCESS"):
            self.drop("ci")
        if self.wait.get("status", "none") != "none" or self.mark("duty") is False:
            await self.escalate(old)
            return
        await self.rerequest()
        await self.escalate(old)
        if s.get("ready"):
            await self.ready(old)
        else:
            await self.stalled()

    async def missed(self):
        got = await self.ctx.object_call(pr_get, key=self.url, arg=None) if self.url else {}
        m = got.get("missed")
        if not isinstance(m, dict):
            return None
        s = next((x for x in (self.mark("s"), got.get("last")) if isinstance(x, dict) and x.get("wake_key") == m["key"]
                  and x.get("state") == "OPEN" and x.get("flags")), None)
        return (m["key"], s) if s else None

    async def reopen(self, name, text, reminders):
        """Resumes the gone lead as its owner with text and the reminders now due; marks those reminders sent."""
        if reminders:
            text += "\nReminders you set, now due:\n" + "\n".join(f"#{n}: {r}" for n, r in reminders)
        ok = await self.run(name, resume_run, self.folder, self.t, text, self.machine, options=SLOW)
        if ok and reminders:
            self.ctx.set("reminded", sorted({*(await self.get("reminded", list) or []), *(n for n, _ in reminders)}))
        return ok

    async def supervise(self, seen, observed, old):
        """One tick for the lead (before its PR's reads): the alerts it raises."""
        t, task, owner, found = self.t, self.task, self.owner, {}
        tstate, s = t.get("state"), self.s if self.s and self.s["key"] == self.url else None
        state = s["state"] if s else ""
        if state in ("MERGED", "CLOSED"):
            return found
        where = seen["where"]
        blind, gone = where in ("owner", "elsewhere", "vanished", "unread"), where == "gone"
        if where in ("owner", "elsewhere"):
            found[f"owner:{task}"] = ""
        elif where == "live" and seen.get("conv"):
            await self.run("status", status, t, seen["conv"], self.machine)
        if seen.get("activity") == "waiting_input" or (not (gone or observed) and f"waiting:{task}" in old):
            found[f"waiting:{task}"] = ""
        reminded = await self.get("reminded", list) or []
        reminders = effects.due_reminders(t, self.now, lambda n: n in reminded)
        resumed = await self.get("resumed", str) or ""
        was_resumed = bool(owner) and resumed == owner
        if reminders and not gone and not blind:
            for n, text in reminders:
                if await self.to_lead(f"send:remind:{n}", f"cos: reminder #{n}: {text}"):
                    reminded = sorted({*reminded, n})
                    self.ctx.set("reminded", reminded)
                else:
                    found[f"no-worker:{task}"] = ""
        waiting = self.wait.get("status", "none")
        if waiting == "waiting":
            if resumed:
                self.ctx.clear("resumed")
            return found
        if waiting == "invalid":
            found[f"dependency:{task}"] = ""
            return found
        flags = s["flags"] if s and state == "OPEN" else []
        key = s["wake_key"] if s else None
        w, o = self.mark("wake"), self.mark("offer")
        if waiting == "ready":
            if blind:
                return found
            if gone and was_resumed:
                found[f"no-worker:{task}"] = ""
                if o:
                    self.answer(o, "failed", "resume failed")
                return found
            wait_for = self.f.get("wait_for") or ""
            # A lead that changed its wait first is left alone, and nothing is sent.
            if "data" not in await self.ledger(["set", task, "--if", f"wait_for={wait_for}", "--if", "state=blocked",
                                                "state=active", "wait_for="]):
                return found
            text = effects.RELEASE_TEXT.format(w=wait_for)
            if not gone:
                await self.run("includes:release", includes, t, self.machine, options=SLOW)
            if not (await self.reopen("resume:release", text, reminders) if gone
                    else await self.to_lead("send:release", text)):
                await self.ledger(["set", task, "--if", "state=active", "--if", "wait_for=", "state=blocked",
                                   f"wait_for={wait_for}"])
                found[f"no-worker:{task}"] = ""
                return found
            if gone:
                self.ctx.set("resumed", owner)
            if flags and not (w and w["key"] == key):
                await self.woke(key, seen.get("conv"), "release")
            if o:
                self.answer(o, "delivered")
            return found
        if gone and tstate in ("active", "review", "blocked"):
            if was_resumed:
                found[f"no-worker:{task}"] = ""
                if o:
                    self.answer(o, "failed", "resume failed")
            else:
                if o and not await self.still_held(o):
                    o = None
                held = self.read_of(o) if o else None
                back = None if held else await self.missed()
                wkey, ws = (o["key"], held) if held else back or (None, None)
                ci = effects.ci_round(self.mark("ci"), self.url, owner, ws) if ws else None
                text = await self.run(f"packet:{wkey}", packet, ws, ci) if ws else effects.RESUME_TEXT
                if await self.reopen(f"resume:{wkey or 'tick'}", text, reminders):
                    self.ctx.set("resumed", owner)
                    if ws:
                        await self.woke(wkey, seen.get("conv"), "resume", ws)
                        if ci:
                            self.put("ci", ci)
                    if held:
                        self.answer(o, "delivered")
                    elif back:
                        me = self.ctx.key()
                        self.ctx.object_send(pr_session, key=self.url, arg={
                            "owner": me, "live": True, "delivered": True, "key": wkey},
                            idempotency_key=f"back:{self.url}:{me}:{self.ctx.request().id}")
                else:
                    found[f"no-worker:{task}"] = ""
                    if o:
                        self.answer(o, "failed", "resume failed")
        elif not gone and not blind:
            if resumed:
                self.ctx.clear("resumed")
            if o:
                await self.offered(found)
        chased = await self.get("chase", int) or 0
        updated = prstate.epoch(t.get("updated") or "")
        silent = tstate == "active" and updated is not None and self.now - updated >= SILENT_S
        if not silent:
            if chased:
                self.ctx.clear("chase")
        elif gone or blind or seen.get("activity") in ("working", "waiting_input"):
            pass
        elif not chased:
            if await self.to_lead("send:chase", effects.CHASE_TEXT):
                self.ctx.set("chase", 1)
            else:
                found[f"silent:{task}"] = ""
        else:
            self.ctx.set("chase", chased + 1)
            if chased >= 3:
                found[f"silent:{task}"] = ""
        return found


async def look(ctx, t, panes, vanished, now, machine):
    """The agent's seen from this tick's read of its machine (the panes rex-agents status --all names for its task
    there, None when that read failed or that machine cannot be reached), and whether its own pane was read.

    | Rex on its machine       | Reason for the conversation | where     |
    | its pane listed          | any                         | live      |
    | no pane                  | no live session             | gone      |
    | no pane                  | a live session              | elsewhere |
    | read failed, unreached   | any                         | unknown   |
    Only gone resumes. unknown holds the agent's wakes, and Reason is never asked alone."""
    owner = (t.get("fields") or {}).get("owner") or ""
    named, mine = effects.lead_panes(t, panes or [])
    if panes is None:
        where = "unknown"
    elif not owner_hash(owner) or len(mine) > 1 or (named and not mine):
        where = "owner"
    elif vanished:
        where = "vanished"
    elif mine:
        where = "live"
    else:
        looked = await ctx.run_typed("reason", lookup, RUN, ctx.key(), await ctx.get("address", type_hint=str) or "")
        where = "unknown" if not looked["read"] else "elsewhere" if looked["address"] else "gone"
    conv = ctx.key() if where in ("live", "gone") else None
    records = await ctx.run_typed("pane", pane, RUN, mine[0], machine) if where == "live" else None
    activity = effects.classify(records, now) if records is not None else "unknown"
    prompt = prstate.one_line(effects.root(records).get("msg")) if activity == "waiting_input" else ""
    return {"where": where, "activity": activity, "prompt": prompt, "conv": conv, "at": now}, records is not None


def forget_other_prs(prs, url, e):
    """prs with url's marks e, and none of a PR the task held before: a session's PRs stay."""
    return {**{u: m for u, m in prs.items() if u != url and not m.get("pinned")}, url: e}


async def act(ctx, tick=None):
    t, prs = await ctx.get("task", type_hint=dict), await ctx.get("prs", type_hint=dict) or {}
    url = task_pr(t)
    e = marks_for(prs, url, True)
    s, cycle = e.get("s"), e.get("cycle")
    fresh = s is not None and cycle != e.get("acted")
    if fresh:
        prs = forget_other_prs(prs, url, dict(e, acted=cycle))
        ctx.set("prs", prs)
    if t.get("state") in ("done", "dropped"):
        return
    turn = Turn(ctx, t, await ctx.get("dir", type_hint=str), await ctx.get("machine"),
                await ctx.get("wait", type_hint=dict) or {}, prs, s, cycle, await ctx.time())
    alerts = await ctx.get("alerts", type_hint=dict) or {}
    found, ended = alerts.get("pr") or {}, alerts.get("pr_ended", False)
    if fresh:
        await turn.read(found)
        found, ended = turn.found, s["state"] in ("MERGED", "CLOSED")
    ticked = alerts.get("tick") or {}
    if tick is not None:
        ticked = await turn.supervise(*tick, ticked)
    turn.flush()
    resumed = await ctx.get("resumed", type_hint=str)
    await report(ctx, alerts, pr=found, pr_ended=ended, tick=ticked,
                 resumable=not (turn.owner and resumed == turn.owner))


async def report(ctx, alerts, **changes):
    new = dict(alerts, **changes)
    if new == alerts:
        return
    ctx.set("alerts", new)
    from .ledger import report as ledger_report
    t, folder = await ctx.get("task", type_hint=dict), await ctx.get("dir", type_hint=str)
    ctx.object_send(ledger_report, key=Path(folder).name, arg={
        "task": t["id"], "owner": ctx.key(), "alerts": {**(new.get("tick") or {}), **(new.get("pr") or {})},
        "pr_ended": new.get("pr_ended", False), "resumable": new.get("resumable", True)},
        idempotency_key=f"report:{ctx.key()}:{ctx.request().id}")


def read_arg(arg):
    s = arg.get("s") if isinstance(arg, dict) else None
    url = arg.get("pr") if isinstance(arg, dict) else None
    cycle = arg.get("cycle") if isinstance(arg, dict) else None
    if not isinstance(s, dict) or s.get("state") not in ("OPEN", "MERGED", "CLOSED") or not isinstance(s.get("flags"), list) \
            or not isinstance(s.get("wake_key"), str) or not isinstance(s.get("sha"), str) \
            or not isinstance(url, str) or pr_key(url) != url or not isinstance(cycle, str) \
            or not isinstance(arg.get("duty", False), bool) or not isinstance(arg.get("pinned", False), bool):
        raise restate.TerminalError(f"Owner.observe: {arg!r} is not {{s, cycle, pr, duty}} with a derived state")
    return dict(s, key=url), cycle


def with_round(packet, ci):
    if not ci or ci["round"] < 2:
        return packet
    head, _, rest = packet.partition("\n")
    return "\n".join([head, prstate.round_line(ci["round"], chief=False), *([rest] if rest else [])])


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
    e = marks_for(prs, url, False)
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


def report_offer(ctx, url, o, result, why="", address=""):
    me = ctx.key()
    ctx.object_send(pr_report, key=url, arg={"owner": me, "key": o["key"], "gen": o["gen"], "result": result, "why": why,
                                             "address": address},
                    idempotency_key=f"report:{url}:{o['key']}:{me}:{o['gen']}:{result}")


async def task_offer(ctx, url, o):
    prs = await ctx.get("prs", type_hint=dict) or {}
    prs[url] = dict(marks_for(prs, url, True), offer=o)
    ctx.set("prs", prs)
    t = await ctx.get("task", type_hint=dict)
    if not t or task_pr(t) != url:
        return report_offer(ctx, url, o, "deferred")
    turn = Turn(ctx, t, await ctx.get("dir", type_hint=str), await ctx.get("machine"),
                await ctx.get("wait", type_hint=dict) or {}, prs, prs[url].get("s"), prs[url].get("cycle"),
                await ctx.time())
    turn.url = url
    found = {}
    await turn.offered(found)
    turn.flush()
    alerts = await ctx.get("alerts", type_hint=dict) or {}
    pr = {k: v for k, v in (alerts.get("pr") or {}).items() if k != f"no-worker:{t['id']}"}
    await report(ctx, alerts, pr=dict(pr, **found))


@owner.handler()
async def offer(ctx: restate.ObjectContext, arg: dict) -> None:
    """PR's offer of a wake, {pr, key, gen, packet, next, s, address, pinned, delivered}. A pinned one (the PR the
    Owner's task holds) is held and tried (task_offer). Else the Owner looks up the session's Reason address (or,
    when this machine finds none, the one its entry stored, which its hooks resolve on the session's own machine,
    while Reason lists it live) and sends the packet (with its CI round from 2, and the footer naming next), then
    reports delivered, failed (gone: no address; send failed) or unread (the Reason read failed). delivered: true is
    a wake the SessionStart hook printed: it is recorded and nothing is sent or reported."""
    conv_key(ctx.key(), "offer")
    url, key, gen, packet, nxt, s, stored = (arg.get(k) for k in ("pr", "key", "gen", "packet", "next", "s", "address")) \
        if isinstance(arg, dict) else (None,) * 7
    pinned = isinstance(arg, dict) and arg.get("pinned") is True
    if not isinstance(url, str) or pr_key(url) != url or not isinstance(key, str) or len(key.split("/")) < 3 \
            or not all(isinstance(v, str) for v in (gen, packet, nxt)) or not (s is None or isinstance(s, dict)) \
            or not isinstance(stored or "", str) or not isinstance(arg.get("pinned", False), bool) \
            or not isinstance(arg.get("delivered", False), bool) or pinned and arg.get("delivered"):
        raise restate.TerminalError(f"Owner.offer: {arg!r} is not {{pr, key, gen, packet, next, s, address, pinned, "
                                    "delivered}")
    me, now = ctx.key(), int(await ctx.time())
    if pinned:
        return await task_offer(ctx, url, {"key": key, "gen": gen, "packet": packet, "next": nxt, "at": now,
                                           **({"s": dict(s, key=url)} if s else {})})
    prs = await ctx.get("prs", type_hint=dict) or {}
    e = {k: v for k, v in marks_for(prs, url, False).items() if k != "offer"}
    if arg.get("delivered"):
        ctx.set("prs", {**prs, url: dict(e, wake={"key": key, "at": now})})
        return
    ctx.set("prs", {**prs, url: dict(e, offer={"key": key, "gen": gen, "packet": packet, "next": nxt, "at": now})})
    looked = await ctx.run_typed("addr", lookup, RUN, me, stored or "")
    result, why, address = "unread", "", looked["address"]
    if looked["read"] and not address:
        result, why = "failed", "gone"
    elif looked["read"]:
        ci = effects.ci_round(e.get("ci"), url, me, s) if s else None
        if await ctx.run_typed("send", send, RUN, address, wake_text(url, with_round(packet, ci), nxt)):
            result = "delivered"
            e = dict(e, wake={"key": key, "at": now}, **({"ci": ci} if ci else {}))
        else:
            result, why = "failed", "send failed"
    ctx.set("prs", {**prs, url: e})
    ctx.object_send(pr_report, key=url, arg={"owner": me, "key": key, "gen": gen, "result": result, "why": why,
                                             "address": address},
                    idempotency_key=f"report:{url}:{key}:{me}:{gen}:{result}")


@owner.handler()
async def observe(ctx: restate.ObjectContext, arg: dict) -> None:
    conv_key(ctx.key(), "observe")
    if not (isinstance(arg, dict) and arg.get("pinned") is True):
        return await session_read(ctx, arg)
    s, cycle = read_arg(arg)
    t = await ctx.get("task", type_hint=dict)
    # A read of a PR its task no longer holds (a binding not yet unbound) is not kept.
    if t and task_pr(t) != s["key"]:
        return
    prs = await ctx.get("prs", type_hint=dict) or {}
    e = {k: v for k, v in marks_for(prs, s["key"], True).items() if k != "duty"}
    o = e.get("offer")
    if o and (s["state"] != "OPEN" or not s["flags"] or o["key"] != s["wake_key"]):
        del e["offer"]
    prs[s["key"]] = dict(e, s=s, cycle=cycle, **({"duty": False} if arg.get("duty") is False else {}))
    ctx.set("prs", prs)
    if t:
        await act(ctx)


def pane_list(panes):
    """None (the tick's Rex read failed), or the panes rex-agents status --all names for this lead."""
    if panes is None or isinstance(panes, list) and all(
            isinstance(w, dict) and all(isinstance(w.get(k), str) for k in ("name", "owner", "session", "block"))
            for w in panes):
        return panes
    raise restate.TerminalError(f"Owner.check: panes {panes!r} is not null or [{{name, owner, session, block}}]")


@owner.handler()
async def check(ctx: restate.ObjectContext, arg: dict) -> None:
    """Ledger.tick's hand-off each tick to the Owner its task names: the task row, its ledger directory, the machine
    its agent runs on (null here, else its name), its wait state, the panes named for its agent there (null when
    that machine could not be read) and whether that machine's agents vanished together. It reads the agent's pane,
    acts on a read not yet acted on, then supervises the agent; while its liveness is unknown it keeps its tick
    alerts."""
    conv_key(ctx.key(), "check")
    t, folder, wait = (arg.get(k) for k in ("task", "dir", "wait")) if isinstance(arg, dict) else (None,) * 3
    machine = arg.get("machine") if isinstance(arg, dict) else None
    if not isinstance(t, dict) or not isinstance(t.get("id"), str) or not NAME.fullmatch(t["id"]) \
            or (t.get("fields") or {}).get("conv") != ctx.key() or not isinstance(folder, str) \
            or not os.path.isabs(folder) or not LEDGER_NAME.fullmatch(os.path.basename(folder)) \
            or not isinstance(wait, dict) or wait.get("status") not in WAITS or not isinstance(wait.get("after"), str) \
            or not isinstance(arg.get("vanished", False), bool) or not (machine is None or isinstance(machine, str)
                                                                       and machine):
        raise restate.TerminalError(f"Owner.check: {arg!r} is not {{task, dir, machine, wait}} for {ctx.key()!r}")
    panes = pane_list(arg.get("panes"))
    for name, value in (("task", t), ("dir", folder), ("machine", machine), ("wait", wait)):
        if await ctx.get(name) != value:
            ctx.set(name, value)
    tick = None
    if t.get("state") not in ("done", "dropped"):
        before = (await ctx.get("seen", type_hint=dict) or {}).get("where")
        seen, observed = await look(ctx, t, panes, arg.get("vanished", False), await ctx.time(), machine)
        ctx.set("seen", seen)
        tick = None if seen["where"] == "unknown" else (seen, observed)
        url = task_pr(t)
        if url and seen["where"] == "live" and before != "live":
            ctx.object_send(pr_session, key=url, arg={"owner": ctx.key(), "live": True},
                            idempotency_key=f"back:{url}:{ctx.key()}:{ctx.request().id}")
    e = marks_for(await ctx.get("prs", type_hint=dict) or {}, task_pr(t), True)
    if tick is not None or e.get("s") and e.get("cycle") != e.get("acted"):
        await act(ctx, tick)


def recipe_problem(r):
    if not isinstance(r, dict) or set(r) - set(RECIPE) or not all(
            r.get(k) is None or isinstance(r[k], str) for k in RECIPE if k not in ("recorded", "machine")):
        return True
    return not (r.get("recorded") is None or isinstance(r["recorded"], dict)) \
        or not (r.get("machine") is None or effects.machine.valid(r["machine"]))


@owner.handler()
async def remember(ctx: restate.ObjectContext, arg: dict) -> None:
    """What a session's hooks know of it on its own machine, for the orchestrator to reach and resume it there:
    {address: its Reason address, which only its machine resolves; pane: {session, block} from REX_SESSION and
    REX_BLOCK; recipe: {name, launcher, harness, cwd, config_dir, recorded, machine}}, each optional. Kept until the
    Owner holds nothing; a task's resume reads its row, which cos start writes from the same values."""
    conv_key(ctx.key(), "remember")
    pane_ok = lambda p: isinstance(p, dict) and set(p) == {"session", "block"} and all(
        isinstance(v, str) and v for v in p.values())
    checks = {"address": lambda a: isinstance(a, str) and bool(a), "pane": pane_ok,
              "recipe": lambda r: not recipe_problem(r)}
    if not isinstance(arg, dict) or set(arg) - set(checks) or not all(checks[k](v) for k, v in arg.items()):
        raise restate.TerminalError(f"Owner.remember: {arg!r} is not {{address, pane, recipe}}")
    for name, value in sorted(arg.items()):
        if await ctx.get(name) != value:
            ctx.set(name, value)


@owner.handler()
async def stale(ctx: restate.ObjectContext, arg: dict) -> None:
    """COS_WAKE_STALE_MIN after a delivered wake: unresolved:<task>@<sha7> if the PR still holds the state it named."""
    conv_key(ctx.key(), "stale")
    t = await ctx.get("task", type_hint=dict)
    e = marks_for(await ctx.get("prs", type_hint=dict) or {}, task_pr(t), True) if t else {}
    w, s = e.get("wake"), e.get("s")
    if not w or not s or not t or not isinstance(arg, dict) or arg.get("id") != w["id"] \
            or s["state"] != "OPEN" or not s["flags"] or s["wake_key"] != w["key"]:
        return
    now = await ctx.time()
    alerts = await ctx.get("alerts", type_hint=dict) or {}
    found = dict(alerts.get("pr") or {}, **{
        f"unresolved:{t['id']}@{s['sha'][:7]}":
            f"WAKE {'+'.join(s['flags'])} · PR #{s['number']} delivered {prstate.ago(now - w['at'])} ago"})
    await report(ctx, alerts, pr=found)


@owner.handler()
async def retire(ctx: restate.ObjectContext, arg: dict) -> None:
    """With {task: {ledger, id}}, that task left the board's open tasks or names another conversation now: its
    state and its PR's marks go. With {pr}, PR.prune cleared that PR: its marks go. An Owner left with no task and
    no PR holds nothing."""
    conv_key(ctx.key(), "retire")
    gone = task_ref(arg.get("task")) if isinstance(arg, dict) else None
    url = arg.get("pr") if isinstance(arg, dict) else None
    if not gone and not (isinstance(url, str) and pr_key(url) == url):
        raise restate.TerminalError(f"Owner.retire: {arg!r} is not {{task: {{ledger, id}}}} or {{pr}}")
    t, folder = await ctx.get("task", type_hint=dict), await ctx.get("dir", type_hint=str)
    prs = await ctx.get("prs", type_hint=dict) or {}
    if gone:
        if not t or (Path(folder).name, t["id"]) != (gone["ledger"], gone["id"]):
            return
        for name in TASK_STATE:
            ctx.clear(name)
        t, rest = None, {k: v for k, v in prs.items() if not v.get("pinned")}
    else:
        rest = {k: v for k, v in prs.items() if k != url}
    if not t and not rest:
        ctx.clear_all()
    elif not rest:
        ctx.clear("prs")
    elif rest != prs:
        ctx.set("prs", rest)


@owner.handler(name="get", kind="shared")
async def get(ctx: restate.ObjectSharedContext) -> dict:
    return {name: await ctx.get(name) for name in await ctx.state_keys()}
