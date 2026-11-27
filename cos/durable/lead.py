"""Lead, one per open ledger task (key <ledger>/<task>): what the heartbeat's cycle did for one lead.
PR.observe sends it each read of its bound PR; Ledger.tick sends it the task row and its panes each tick
(Lead.check), which reads its pane, supervises it (resume, chase, reminders, wait release, Reason status) and
acts on a read it has not acted on yet."""
import hashlib
import os
import re
import sys
from datetime import timedelta
from pathlib import Path

import restate

from ..bin import prstate
from ..bin.identities import owner_hash, remember_worker, worker_conversation
from ..bin.prstate import pr_key
from .objects import LEAD_KEY, NAME, RETENTION, RUN, iso, lookup, owner_of, popup, send

sys.path.append(str(Path(__file__).resolve().parents[1] / "bin"))
import effects

# restate-server aborts and reruns an attempt that sends nothing for its inactivity timeout plus its abort timeout
# (1 min + 10 min by default in 1.8.1). A Lead's longest effect, a resume (wt-impl 120 s, the leadpane lock 60 s,
# rex-agents 120 s), stays inside it; this pins the bound whatever the server's own settings say.
ABORT = timedelta(minutes=30)
lead = restate.VirtualObject("Lead", idempotency_retention=RETENTION, abort_timeout=ABORT)

STALE = timedelta(seconds=float(os.environ.get("COS_WAKE_STALE_S") or effects.minutes("COS_WAKE_STALE_MIN", 120)))
STALLED_S = effects.minutes("COS_STALLED_MIN", 120)
SILENT_S = float(os.environ.get("COS_SILENT_S") or effects.SILENT_S)
WHO_HOLD = 3
RESUME_S = 120
SLOW = restate.RunOptions(max_attempts=3, max_duration=timedelta(minutes=10))
WAITS = ("none", "waiting", "ready", "invalid")
# The PR a Lead's PR-scoped state belongs to; a task that moves to another PR starts them over.
PR_SCOPED = ("wake", "settle", "ci", "evidence", "ready", "stalled", "rerequested", "end")
NUDGE_TEXT = ('cos-heartbeat: your PR is ready to merge and your task has no lesson: line, though it was woken. '
              'Record one per correction you took (a review thread, a red CI run, an overruled assumption, a '
              'blocked command) now: ledger say "$LEDGER_AS" "lesson: <what was wrong> -> <what was right>; '
              '<link or file:line>". The merge closes you.')


def ledger_env(folder):
    env = {k: v for k, v in os.environ.items() if k != "LEDGER_AS"}
    env["LEDGER_DIR"] = folder
    return env


def conversation_of(owner: str, name: str):
    return worker_conversation(owner, name)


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


def command(folder: str, *argv, timeout=20) -> dict:
    ok, out, err = effects.run(*argv, env=ledger_env(folder), timeout=timeout)
    return {"ok": ok, "out": out, "err": err}


def evidence_run(folder: str, task: str) -> dict:
    return command(folder, "cos", "evidence", task, timeout=60)


def close_run(folder: str, task: str) -> dict:
    return command(folder, "cos", "close", task, timeout=120)


def say(folder: str, task: str, text: str) -> bool:
    return command(folder, "ledger", "say", task, text)["ok"]


def ask_driver(folder: str, text: str, key: str):
    return effects.ask("-", text, "driver", key, env=ledger_env(folder), timeout=20)


def lesson_count(folder: str, task: str):
    return effects.lessons(task, env=ledger_env(folder), timeout=20)


def root_ff(repo: str) -> str:
    return effects.fast_forward(repo) or "-"


def includes(t: dict) -> bool:
    effects.refresh_includes(t, live=True)
    return True


def pane(w: dict):
    return effects.pane_records(w)


def status(t: dict, conv: str) -> bool:
    return effects.set_status(t, conv, timeout=60)


def remember(folder: str, t: dict) -> bool:
    if not remember_worker(folder, t):
        print(f"cos-heartbeat: {t['id']}: could not record lead identity", file=sys.stderr)
    return True


def resume_run(folder: str, t: dict, text: str) -> bool:
    return effects.resume_lead(folder, t, text, timeout=RESUME_S)


def release_run(folder: str, task: str, wait_for: str) -> bool:
    return effects.release(task, wait_for, env=ledger_env(folder), timeout=20)


def repark_run(folder: str, task: str, wait_for: str) -> bool:
    return effects.repark(task, wait_for, env=ledger_env(folder), timeout=20)


def rerequest_run(url: str, number: int, who: list) -> bool:
    return effects.request_reviewers(url, number, who, timeout=60)


def packet(s: dict, ci) -> str:
    return effects.packet(s, ci)


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def lead_key(key, handler):
    m = LEAD_KEY.fullmatch(key)
    if not m:
        raise restate.TerminalError(f"Lead.{handler}: {key!r} is not <ledger>/<task>")
    return m[1], m[2]


class Turn:
    """One act on one read of the task's PR, with the alerts that read finds."""

    def __init__(self, ctx, t, folder, wait, s, cycle, now):
        self.ctx, self.t, self.folder, self.wait, self.s, self.cycle, self.now = ctx, t, folder, wait, s, cycle, now
        self.task, self.name = t["id"], t.get("lead") or t["id"]
        self.f = t.get("fields") or {}
        self.owner, self.url = self.f.get("owner") or "", s["key"] if s else pr_key(self.f.get("pr"))
        self.found, self.seen, self.records = {}, None, []

    async def get(self, name, hint=dict):
        return await self.ctx.get(name, type_hint=hint)

    async def run(self, name, fn, *args, options=RUN):
        return await self.ctx.run_typed(name, fn, options, *args)

    async def locate(self):
        """(where, address, conv) from the last pane read (Lead.check's seen): live, with the Reason address of
        its conversation, or unread when that read fails; gone, owner and vanished have none."""
        if self.seen is None:
            seen = await self.get("seen") or {}
            where, conv, address = seen.get("where") or "gone", seen.get("conv"), None
            if where == "live" and conv:
                looked = await self.run(f"addr:{conv}", lookup, conv)
                where, address = ("live", looked["address"] or None) if looked["read"] else ("unread", None)
            self.seen = (where, address, conv)
        return self.seen

    async def to_lead(self, name, text):
        where, address, _ = await self.locate()
        return where == "live" and bool(address) and await self.run(name, send, address, text)

    def log(self, record):
        self.records.append(record)

    def flush(self):
        """One Ledger.log per act, so a wake and the outcome it closes land in wakes.jsonl in that order."""
        if not self.records:
            return
        from .ledger import log, record_id
        ledger, first = self.ctx.key().split("/")[0], self.records[0]
        self.ctx.object_send(log, key=ledger, arg={"records": self.records},
                             idempotency_key=f"log:{ledger}:{record_id(first)}:{first['kind']}")

    async def outcome(self, replaced=False, next_id=None):
        w = await self.get("wake")
        if not w or not w.get("open"):
            return
        parts = w["key"].split("/")
        sha, flags, s = parts[0], parts[1].split("+"), self.s
        if not replaced and (s["sha"], s["flags"], s["state"]) == (sha, flags, "OPEN"):
            return
        self.log(effects.outcome_record(w["id"], iso(self.now), int(self.now) - w["at"], sha, flags, s, next_id))
        self.ctx.set("wake", dict(w, open=False))

    async def woke(self, key, conv, via):
        wake = digest(f"{self.url} {key} {self.now}")
        self.log(effects.wake_record(wake, iso(self.now), self.t, conv, via, self.f.get("pr") or self.url, self.s))
        await self.outcome(replaced=True, next_id=wake)
        self.ctx.set("wake", {"key": key, "id": wake, "open": True, "at": int(self.now)})
        self.ctx.object_send(stale, key=self.ctx.key(), arg={"id": wake}, send_delay=STALE,
                             idempotency_key=f"stale:{self.ctx.key()}:{wake}")

    async def wake(self):
        s = self.s
        key = f"{s['wake_key']}@{self.owner}"
        w = await self.get("wake")
        if not s["flags"]:
            self.ctx.clear("settle")
            return
        if w and w["key"] == key:
            return
        due, settle = prstate.wake_due(s, await self.get("settle"), self.now)
        # Kept until a wake goes out, so a read after a failed send is due at once; due marks a key settled, which
        # Lead.check's resume of a gone lead sends.
        self.ctx.set("settle", dict(settle, due=True) if due else settle)
        if not due:
            from .objects import hurry
            self.ctx.object_send(hurry, key=owner_of(self.url), arg=None,
                                 idempotency_key=f"hurry:{self.url}:{self.ctx.request().id}")
            return
        where, address, conv = await self.locate()
        if where != "live":
            return
        if not address:
            self.found[f"no-worker:{self.task}"] = ""
            return
        ci = effects.ci_round(await self.get("ci"), self.url, self.owner, s)
        await self.run(f"includes:{key}", includes, self.t, options=SLOW)
        text = await self.run(f"packet:{key}", packet, s, ci)
        if not await self.run(f"send:wake:{key}", send, address, text):
            self.found[f"no-worker:{self.task}"] = ""
            return
        await self.woke(key, conv, "lead")
        if ci:
            self.ctx.set("ci", ci)
        self.ctx.clear("settle")

    async def escalate(self, old):
        s, w, ci = self.s, await self.get("wake"), await self.get("ci")
        if w and w["key"] == f"{s['wake_key']}@{self.owner}" and s["state"] == "OPEN" and s["flags"]:
            self.found.update({a: n for a, n in old.items() if a.startswith(f"unresolved:{self.task}@")})
        if ci and ci.get("owner") == self.owner and ci["round"] >= prstate.CI_ROUNDS_ALERT:
            self.found[f"ci-rounds:{self.task}@{ci['sha'][:7]}"] = (
                f"round {ci['round']}: {', '.join(ci['failed'])} failed again on PR #{s['number']} @ {ci['sha'][:7]}")

    async def rerequest(self):
        s, sha = self.s, self.s["sha"][:7]
        done = await self.get("rerequested") or {}
        who = [r for r in s.get("rerequest") or [] if not str(done.get(r) or "").startswith(f"{sha} ")]
        if not who:
            return
        if await self.run(f"rerequest:{sha}:{','.join(who)}", rerequest_run, self.url, s["number"], who):
            self.ctx.set("rerequested", {**done, **{r: f"{sha} {int(self.now)}" for r in who}})
        else:
            self.found[f"rerequest:{self.task}"] = ""

    async def evidence(self, old):
        s, ev = self.s, self.f.get("evidence") or ""
        stamp = await self.run(f"stamp:{s['sha']}", stamp_of, self.f.get("worktree") or "", ev) if ev else "-"
        key, a = f"{s['sha']} {ev} {stamp}", f"evidence:{self.task}"
        m = await self.get("evidence")
        if not m or m["key"] != key:
            got = await self.run(f"evidence:{s['sha']}:{stamp}", evidence_run, self.folder, self.task)
            lines = [x[len("cos-evidence: "):] for x in got["err"].splitlines() if x.startswith("cos-evidence: ")][:10]
            if not got["ok"] and (not lines or re.fullmatch(
                    rf"{re.escape(self.task)}: (no open task|gh pr view \S+ failed)", lines[0])):
                if a in old:
                    self.found[a] = old[a]
                return False
            m = {"key": key, "sha": s["sha"], "ok": got["ok"], "lines": [] if got["ok"] else lines,
                 **{k: [prstate.one_line(x[len(k) + 2:]) for x in got["out"].splitlines() if x.startswith(f"{k}: ")][:5]
                    for k in ("review", "unproven")}, "told": (m or {}).get("told")}
            self.ctx.set("evidence", m)
        if m["ok"]:
            return True
        sha = s["sha"][:7]
        self.found[a] = f"PR #{s['number']} is ready but cos evidence fails at {sha}: {'; '.join(m['lines'])}"
        if m.get("told") != s["sha"] and await self.to_lead(f"send:evidence:{s['sha']}", (
                f"cos-heartbeat: PR #{s['number']} @ {sha} is ready to merge, but cos evidence fails, so the "
                "human is not told:\n" + "\n".join(m["lines"]) + '\ndo: fix .cos/evidence.json at the PR head '
                'until cos evidence "$LEDGER_AS" passes; the ready notice goes out then.')):
            self.ctx.set("evidence", dict(m, told=s["sha"]))
        return False

    async def ready(self, old):
        s, sha, ledger = self.s, self.s["sha"][:7], Path(self.folder).name
        if self.wait.get("after", "-") == "-" and await self.evidence(old):
            r = await self.get("ready") or {}
            if r.get("sha") != sha:
                text = (f"{self.task}: #{s['number']} {s['title']} {self.f.get('pr')} is ready to merge (review "
                        f"{s['review']}, {'no checks' if s['checks']['rollup'] == 'NONE' else 'checks green'})"
                        + prstate.focus(await self.get("evidence")))
                if await self.run(f"popup:ready:{sha}", notify, self.folder, text):
                    r = dict(r, sha=sha, said=f"due {sha}", told=f"due {sha}")
                    self.ctx.set("ready", r)
                else:
                    self.found[f"pr-ready:{self.task}"] = ""
            if r.get("sha") == sha:
                if r.get("said") == f"due {sha}" and await self.run(
                        f"say:ready:{sha}", say, self.folder, self.task, f"ready: #{s['number']} @ {sha}"):
                    r = dict(r, said=sha)
                chief = await self.run(f"chief:{sha}", chief_of, self.folder) if r.get("told") == f"due {sha}" else None
                if chief and await self.run(f"chief:ready:{sha}", send, chief, (
                        f"cos-heartbeat {ledger}: ready to merge, told the human: {self.task} #{s['number']} "
                        f"{self.f.get('pr')} @ {sha}")):
                    r = dict(r, told=sha)
                if r != await self.get("ready"):
                    self.ctx.set("ready", r)
        r = await self.get("ready") or {}
        if r.get("sha") == sha and r.get("lessons_asked") != sha and await self.get("wake") \
                and (await self.locate())[0] == "live":
            n = await self.run(f"lessons:{sha}", lesson_count, self.folder, self.task)
            if n is not None and (n or await self.to_lead(f"send:lessons:{sha}", NUDGE_TEXT)):
                self.ctx.set("ready", dict(r, lessons_asked=sha))

    async def stalled(self):
        s, sha = self.s, self.s["sha"][:7]
        updated = prstate.epoch(s.get("updated_at") or "")
        if updated is None or self.now - updated < STALLED_S or s["flags"] or await self.get("stalled", str) == sha:
            return
        if await self.run(f"popup:stalled:{sha}", notify, self.folder, (
                f"PR {self.f.get('pr')} has had no GitHub activity for {STALLED_S // 60} minutes: "
                f"checks {s['checks']['rollup']}, review {s['review']}")):
            self.ctx.set("stalled", sha)
        else:
            self.found[f"stalled:{self.task}"] = ""

    async def end(self):
        s, task, pr = self.s, self.task, self.f.get("pr") or self.url
        state, ledger = s["state"].lower(), Path(self.folder).name
        self.ctx.clear("ci")
        e = await self.get("end") or {}
        if e.get("closed"):
            return
        if not await self.run("who", who_read) and e.get("who_held", 0) < WHO_HOLD:
            self.ctx.set("end", dict(e, who_held=e.get("who_held", 0) + 1))
            return
        where, lead_to, _ = await self.locate()
        lead_to = lead_to if where == "live" else None
        told = e.get("told") or {}
        if lead_to and lead_to not in told and await self.run(f"send:ended:{lead_to}", send, lead_to, (
                f"cos-heartbeat: {task} {pr} {state}; nothing more comes for it. "
                "Carry on with what waited on it, if anything.")):
            e = dict(e, told={**told, lead_to: 1})
            self.ctx.set("end", e)
        if s["state"] == "MERGED" and self.f.get("repo") and "root" not in e:
            e = dict(e, root=await self.run("root", root_ff, self.f["repo"], options=SLOW))
            self.ctx.set("end", e)
        left = "" if e.get("root") in (None, "-") else e["root"]
        if "item" not in e:
            n = await self.run("ask:ended", ask_driver, self.folder, (
                f"ended:{task}: {pr} {state}; the heartbeat closes its lead. "
                + (f"{left}; fast-forward it yourself once that is settled. " if left else "")
                + "Record its lessons, start what waited on it, then answer this item."), f"{pr}:ended")
            if n is not None:
                e = dict(e, item=n)
                self.ctx.set("end", e)
        if not e.get("rang"):
            n = e.get("item")
            chief = await self.run("chief", chief_of, self.folder)
            if chief or n is None:
                line = f"ended:{task} {pr} {state}" + (
                    "; its ledger inbox item failed" + (f"; {left}" if left else "") if n is None
                    else f" (ledger inbox #{n})")
                if not (chief and await self.run("chief:ended", send, chief, f"cos-heartbeat {ledger}: {line}")
                        or await self.run("popup:rang", notify, self.folder, f"the chief was not rung: {line}")):
                    return
                e = dict(e, rang=True, **({"item": "-"} if n is None else {}))
                self.ctx.set("end", e)
        got = await self.run("close", close_run, self.folder, task, options=SLOW)
        if got["ok"]:
            e = dict(e, closed=True)
            if not e.get("popped") and (effects.human_merged(s, self.now) or await self.run(
                    "popup:ended", notify, self.folder, f"{task} {state}: {pr}; {got['out'].strip()}")):
                e = dict(e, popped=True)
            self.ctx.set("end", e)
            return
        self.found[f"close-failed:{task}"] = ""
        if lead_to and not e.get("close_told") and await self.run("send:close-refused", send, lead_to, (
                f"cos-heartbeat: cos close {task} refused: {(got['err'] or got['out']).strip()[:300]}. "
                "Fix what it names; the heartbeat runs it again each cycle.")):
            self.ctx.set("end", dict(e, close_told=True))


    async def read(self, old):
        """One read of the PR: the open wake's outcome, then the PR's end, or its re-requests, wake, alerts and
        ready or stalled notice; a dependency wait keeps its alerts and wakes nothing (Lead.check releases it)."""
        s = self.s
        await self.outcome()
        if s["state"] in ("MERGED", "CLOSED"):
            await self.end()
            return
        ci = await self.get("ci")
        if ci and (ci.get("owner") != self.owner or s["checks"].get("rollup") == "SUCCESS"):
            self.ctx.clear("ci")
        if self.wait.get("status", "none") != "none":
            await self.escalate(old)
            return
        await self.rerequest()
        await self.wake()
        await self.escalate(old)
        if s.get("ready"):
            await self.ready(old)
        else:
            await self.stalled()

    async def reopen(self, name, text, reminders):
        """Resumes the gone lead as its owner with text and the reminders now due; marks those reminders sent."""
        if reminders:
            text += "\nReminders you set, now due:\n" + "\n".join(f"#{n}: {r}" for n, r in reminders)
        ok = await self.run(name, resume_run, self.folder, self.t, text, options=SLOW)
        if ok and reminders:
            self.ctx.set("reminded", sorted({*(await self.get("reminded", list) or []), *(n for n, _ in reminders)}))
        return ok

    async def supervise(self, seen, observed, old):
        """One tick for the lead (the heartbeat's act() before its PR's reads): the alerts it raises."""
        t, task, owner, found = self.t, self.task, self.owner, {}
        tstate, s = t.get("state"), self.s if self.s and self.s["key"] == self.url else None
        state = s["state"] if s else ""
        if state in ("MERGED", "CLOSED"):
            return found
        where = seen["where"]
        blind, gone = where in ("owner", "vanished", "unread"), where == "gone"
        if where == "owner":
            found[f"owner:{task}"] = ""
        elif where == "live" and seen.get("conv"):
            await self.run("status", status, t, seen["conv"])
        if seen.get("activity") == "waiting_input" or (not (gone or observed) and f"waiting:{task}" in old):
            found[f"waiting:{task}"] = ""
        reminded = await self.get("reminded", list) or []
        reminders = effects.due_reminders(t, self.now, lambda n: n in reminded)
        resumed = await self.get("resumed", str) or ""
        was_resumed = bool(owner) and resumed == owner
        if reminders and not gone and not blind:
            for n, text in reminders:
                if await self.to_lead(f"send:remind:{n}", f"cos-heartbeat: reminder #{n}: {text}"):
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
        key = f"{s['wake_key']}@{owner}" if s else None
        w = await self.get("wake")
        if waiting == "ready":
            if blind:
                return found
            if gone and was_resumed:
                found[f"no-worker:{task}"] = ""
                return found
            wait_for = self.f.get("wait_for") or ""
            # A lead that changed its wait first is left alone, and nothing is sent.
            if not await self.run("release-set", release_run, self.folder, task, wait_for):
                return found
            text = effects.RELEASE_TEXT.format(w=wait_for)
            if not gone:
                await self.run("includes:release", includes, t, options=SLOW)
            if not (await self.reopen("resume:release", text, reminders) if gone
                    else await self.to_lead("send:release", text)):
                await self.run("repark", repark_run, self.folder, task, wait_for)
                found[f"no-worker:{task}"] = ""
                return found
            if gone:
                self.ctx.set("resumed", owner)
            if flags and not (w and w["key"] == key):
                await self.woke(key, seen.get("conv"), "release")
            return found
        settle = await self.get("settle") or {}
        due = not blind and bool(flags) and not (w and w["key"] == key) \
            and settle.get("key") == s["wake_key"] and settle.get("due") is True
        if gone and tstate in ("active", "review", "blocked"):
            if was_resumed:
                found[f"no-worker:{task}"] = ""
            else:
                ci = effects.ci_round(await self.get("ci"), self.url, owner, s) if due else None
                text = await self.run(f"packet:{key}", packet, s, ci) if due else effects.RESUME_TEXT
                if await self.reopen(f"resume:{key if due else 'tick'}", text, reminders):
                    self.ctx.set("resumed", owner)
                    if due:
                        await self.woke(key, seen.get("conv"), "resume")
                        if ci:
                            self.ctx.set("ci", ci)
                        self.ctx.clear("settle")
                else:
                    found[f"no-worker:{task}"] = ""
        elif not gone and not blind and resumed:
            self.ctx.clear("resumed")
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


async def look(ctx, t, panes, vanished, now):
    """The lead's seen from this tick's panes (those named for it in rex-agents status --all), and whether its
    own pane was read; it also records the lead's identity when one pane is its owner's."""
    owner = (t.get("fields") or {}).get("owner") or ""
    named, mine = effects.lead_panes(t, panes)
    name = t.get("lead") or t["id"]
    if len(mine) == 1:
        await ctx.run_typed("remember", remember, RUN, await ctx.get("dir", type_hint=str), t)
    if not owner_hash(owner) or len(mine) > 1 or (named and not mine):
        where = "owner"
    elif vanished:
        where = "vanished"
    else:
        where = "live" if mine else "gone"
    conv = await ctx.run_typed("conv", conversation_of, RUN, owner, name) if where in ("live", "gone") else None
    records = await ctx.run_typed("pane", pane, RUN, mine[0]) if where == "live" else None
    activity = effects.classify(records, now) if records is not None else "unknown"
    prompt = prstate.one_line(effects.root(records).get("msg")) if activity == "waiting_input" else ""
    return {"where": where, "activity": activity, "prompt": prompt, "conv": conv, "at": now}, records is not None


async def act(ctx, tick=None):
    """Acts on the stored read if it has not yet, with the stored task row, then, from Lead.check, on the tick
    (tick: the seen and whether the pane was read): one Ledger.log and one report for both. A read of another
    PR than the task's is not acted on."""
    t, s, cycle = await ctx.get("task", type_hint=dict), await ctx.get("pr", type_hint=dict), \
        await ctx.get("pr_cycle", type_hint=str)
    fresh = s is not None and cycle != await ctx.get("acted", type_hint=str)
    if fresh:
        ctx.set("acted", cycle)
    if s is not None and pr_key((t.get("fields") or {}).get("pr")) != s["key"]:
        s = fresh = None
    if t.get("state") in ("done", "dropped"):
        return
    if fresh and await ctx.get("of", type_hint=str) != s["key"]:
        for name in PR_SCOPED:
            ctx.clear(name)
        ctx.set("of", s["key"])
    turn = Turn(ctx, t, await ctx.get("dir", type_hint=str), await ctx.get("wait", type_hint=dict) or {},
                s, cycle, await ctx.time())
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
    """Keeps the Lead's alerts and sends Ledger.report what changed: its tick and PR alerts as one map, whether
    its PR ended and whether a resume is still open to it (the vanished guard's inputs)."""
    new = dict(alerts, **changes)
    if new == alerts:
        return
    ctx.set("alerts", new)
    from .ledger import report as ledger_report
    ledger, task = ctx.key().split("/")
    ctx.object_send(ledger_report, key=ledger, arg={
        "task": task, "alerts": {**(new.get("tick") or {}), **(new.get("pr") or {})},
        "pr_ended": new.get("pr_ended", False), "resumable": new.get("resumable", True)},
        idempotency_key=f"report:{ctx.key()}:{ctx.request().id}")


def read_arg(arg):
    s = arg.get("s") if isinstance(arg, dict) else None
    url = arg.get("pr") if isinstance(arg, dict) else None
    cycle = arg.get("cycle") if isinstance(arg, dict) else None
    if not isinstance(s, dict) or s.get("state") not in ("OPEN", "MERGED", "CLOSED") or not isinstance(s.get("flags"), list) \
            or not isinstance(s.get("wake_key"), str) or not isinstance(s.get("sha"), str) \
            or not isinstance(url, str) or pr_key(url) != url or not isinstance(cycle, str):
        raise restate.TerminalError(f"Lead.observe: {arg!r} is not {{s, cycle, pr}} with a derived state")
    return dict(s, key=url), cycle


@lead.handler()
async def observe(ctx: restate.ObjectContext, arg: dict) -> None:
    lead_key(ctx.key(), "observe")
    s, cycle = read_arg(arg)
    t = await ctx.get("task", type_hint=dict)
    # A read of a PR its task no longer leads (a push binding not yet unbound) is not kept.
    if t and pr_key((t.get("fields") or {}).get("pr")) != s["key"]:
        return
    ctx.set("pr", s)
    ctx.set("pr_cycle", cycle)
    # Dark until Lead.check gives it the task row; that check acts on this read.
    if t:
        await act(ctx)


def pane_list(panes):
    """None (the tick's Rex read failed), or the panes rex-agents status --all names for this lead."""
    if panes is None or isinstance(panes, list) and all(
            isinstance(w, dict) and all(isinstance(w.get(k), str) for k in ("name", "owner", "session", "block"))
            for w in panes):
        return panes
    raise restate.TerminalError(f"Lead.check: panes {panes!r} is not null or [{{name, owner, session, block}}]")


@lead.handler()
async def check(ctx: restate.ObjectContext, arg: dict) -> None:
    """Ledger.tick's hand-off each tick: the task row, its ledger directory, its wait state, the panes named for
    its lead (null when Rex could not be read) and whether its leads vanished together. It reads the lead's pane,
    acts on a read not yet acted on, then supervises the lead; with no panes it keeps its tick alerts."""
    ledger, task = lead_key(ctx.key(), "check")
    t, folder, wait = (arg.get(k) for k in ("task", "dir", "wait")) if isinstance(arg, dict) else (None,) * 3
    if not isinstance(t, dict) or t.get("id") != task or not isinstance(t.get("fields") or {}, dict) \
            or not isinstance(folder, str) or not os.path.isabs(folder) or os.path.basename(folder) != ledger \
            or not isinstance(wait, dict) or wait.get("status") not in WAITS or not isinstance(wait.get("after"), str) \
            or not isinstance(arg.get("vanished", False), bool):
        raise restate.TerminalError(f"Lead.check: {arg!r} is not {{task, dir, wait}} for {ctx.key()!r}")
    panes = pane_list(arg.get("panes"))
    for name, value in (("task", t), ("dir", folder), ("wait", wait)):
        if await ctx.get(name) != value:
            ctx.set(name, value)
    tick = None
    if panes is not None and t.get("state") not in ("done", "dropped"):
        seen, observed = await look(ctx, t, panes, arg.get("vanished", False), await ctx.time())
        ctx.set("seen", seen)
        tick = (seen, observed)
    if tick is not None or await ctx.get("pr", type_hint=dict) and \
            await ctx.get("pr_cycle", type_hint=str) != await ctx.get("acted", type_hint=str):
        await act(ctx, tick)


@lead.handler()
async def stale(ctx: restate.ObjectContext, arg: dict) -> None:
    """COS_WAKE_STALE_MIN after a delivered wake: unresolved:<task>@<sha7> if the PR still holds the state it named."""
    lead_key(ctx.key(), "stale")
    w, s, t = [await ctx.get(k, type_hint=dict) for k in ("wake", "pr", "task")]
    if not w or not s or not t or not isinstance(arg, dict) or arg.get("id") != w["id"] \
            or s["state"] != "OPEN" or not s["flags"] \
            or f"{s['wake_key']}@{(t.get('fields') or {}).get('owner') or ''}" != w["key"]:
        return
    now = await ctx.time()
    alerts = await ctx.get("alerts", type_hint=dict) or {}
    found = dict(alerts.get("pr") or {}, **{
        f"unresolved:{t['id']}@{s['sha'][:7]}":
            f"WAKE {'+'.join(s['flags'])} · PR #{s['number']} delivered {prstate.ago(now - w['at'])} ago"})
    await report(ctx, alerts, pr=found)


@lead.handler()
async def retire(ctx: restate.ObjectContext) -> None:
    """The task left the board's open tasks: nothing is kept."""
    lead_key(ctx.key(), "retire")
    ctx.clear_all()


@lead.handler(name="get", kind="shared")
async def get(ctx: restate.ObjectSharedContext) -> dict:
    return {name: await ctx.get(name) for name in await ctx.state_keys()}
