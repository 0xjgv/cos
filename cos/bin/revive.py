#!/usr/bin/env python3

import fcntl
import json
import os
import shlex
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import actions
import deliver
import effects
import leadpane
import machine
import prstate
import profiles
from claim import end_mark, state_root
from deliver import popup
from identities import OWNER, as_conversation, other_model, record_conversation, worker_record

USAGE = "usage: cos revive [--all] [--dry-run] | cos revive --auto"
TEXT = ('Rex halted your pane and cos revive reopened this conversation. Check your worktree, your PR '
        '(cos pr "$LEDGER_AS") and ledger show "$LEDGER_AS", then carry on.')
DIED = "Any command you had running (tests, servers, watchers) died with it."
BOOT_TEXT = ("This machine restarted since your session last ran, and cos revive reopened this conversation. " + DIED
             + ' Check your worktree, your PR (cos pr "$LEDGER_AS") and ledger show "$LEDGER_AS", then carry on.')
CHIEF_TEXT = ("cos: your last session ended uncleanly and leads wrote to you since: {n} open in ledger inbox. "
              "cos serve reopened it; run ledger inbox and act on them.")
BOOT_CHIEF_TEXT = ("cos: this machine restarted since your last session ran, and cos serve reopened it. " + DIED
                   + " Run ledger board and ledger inbox, then carry on.")
HELD_TEXT = "cos: the usage cap of the Claude account this conversation runs on reset. Continue where you stopped."
LOST = ("No record for worker", "has no conversation ID")  # rex-agents' wording for a lost conversation
LEADING = ("active", "review", "blocked")  # a task whose lead is at work on it
# --auto: a lead seen dead GRACE_S is resumed, at once when it last ran before this machine booted, or relaunched when
# it was killed before it wrote a transcript. After the 1st and 2nd try in an hour the next waits RETRY_S[0] and
# RETRY_S[1]; when a 4th would be due (RETRY_S[2] after the 3rd), one pop-up goes to the human instead, and the session
# stays down until it is seen live or cos revive runs by hand.
GRACE_S = 180
ASKER_GRACE_S = 30  # the second pass that sees an asker down: a pane `cos chief` just opened has recorded it by then
RETRY_S = (60, 300, 900)
CAP, HOUR = 3, 3600


def flags(args):
    """The chief's own launch flags from chief.json (--model, --settings, ...), less the ones that name its
    conversation, which a reopen gives as --resume, and `--` with what follows it, since claude reads no option after
    it; [] for a record from before cos kept them."""
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        return []
    out, skip = [], False
    for a in args[:args.index("--")] if "--" in args else args:
        if skip and not a.startswith("-"):
            skip = False
        elif a in ("--resume", "-r", "--session-id"):
            skip = True
        elif a not in ("--continue", "-c", "--fork-session") and not a.startswith(("--resume=", "--session-id=")):
            skip = False
            out.append(a)
    return out


def chief_line(ledger, rec, conv, text, config):
    """The shell line that reopens ledger's chief (rec, its chief.json) as conv in its directory, with its own flags and
    text as its first prompt, on the Claude config directory config ("" for the default account): cos restart-stale
    types it into the chief's pane, cos failover and the --auto chief pass run it in a new Rex session (open_chief). The
    text goes in COS_CHIEF_PROMPT, which cos chief gives claude but never records in args, so no later reopen replays
    it."""
    env = [f"CLAUDE_CONFIG_DIR={config}"] if config else ["-u", "CLAUDE_CONFIG_DIR"]
    return f"cd {shlex.quote(rec.get('cwd') or str(Path.home()))} && " + shlex.join(
        ["env", *env, f"COS_CHIEF_PROMPT={text}", f"LEDGER_DIR={ledger}", "cos", "chief", *flags(rec.get("args")),
         "--resume", conv])


def resume_argv(t, text, config=None):
    """The rex-agents resume reopen runs for t's lead, before leadpane places it; config as reopen's."""
    argv = ["rex-agents", "resume", "--name", t.get("lead") or t.get("id"), "--task", text]
    return argv + ["--env", f"CLAUDE_CONFIG_DIR={config}"] if config is not None else argv


def reopen(ledger, t, pane, text, say, config=None, old=None):
    """Closes the lead's husk pane, if any, and resumes it as its task's owner, placed by leadpane; whether it
    resumed, here or by another reviver since effects.look() saw it gone. A lead whose recorded model is retired is
    not resumed, since its conversation reruns that model: the human is asked for another. Nor is one whose
    rex-agents record runs another model or effort than its task's (the human's pick): cos start --recover relaunches
    it on the task's. Either way its husk pane is closed, since that relaunch refuses a lead rex-agents still lists.
    config: the Claude Code config dir it resumes on from now, "" for the default account (none); None keeps the one
    rex-agents recorded. old: the block of a pane it left, never read as it running (effects.resume_placed)."""
    env, f, lead = dict(os.environ, LEDGER_DIR=ledger), t.get("fields") or {}, t.get("lead") or t.get("id")
    owner, model, effort, task = f["owner"], f.get("model") or "", f.get("effort") or "", t.get("id")
    if config is not None:
        # rex-agents puts its caller's own CLAUDE_CONFIG_DIR back over an empty one.
        env.pop("CLAUDE_CONFIG_DIR", None)
    if profiles.retired(model):
        stop = profiles.unavailable_text(task, model)
        ok, _, err = effects.run("ledger", "ask", task, stop, "--to", "human", "--key",
                                 f"model-unavailable:{task}:{model}", env=env)
        stop += "" if ok else f"; ledger ask failed: {err.strip()}"
    else:
        other = other_model(owner, lead, model, effort)
        stop = other and (f"its conversation runs {other}, not the task's {model} at effort {effort}; relaunch it "
                          f"on the task's: LEDGER_DIR={shlex.quote(ledger)} cos start --recover {lead}")
    if stop:
        husk_err = effects.close_husk(pane, env)
        say(f"failed: {stop}" + (f"; {husk_err}" if husk_err else ""))
        return False
    try:
        got, err = effects.resume_placed(ledger, t, resume_argv(t, text, config), pane, env, deliver.RESUME_S, old)
    except (leadpane.Error, OSError) as exc:
        say(f"failed: no place in the playground: {exc}")
        return False
    err = err.strip().splitlines()[-1] if err.strip() else "rex-agents resume failed"
    if got == "resumed":
        say("resumed")
    elif got == "live":
        say("live: reopened by another reviver")
    elif any(s in err for s in LOST):
        say(f"failed: conversation lost; recover it from its parent: LEDGER_DIR={shlex.quote(ledger)} cos start --recover {lead}")
    else:
        say(f"failed: {err}")
    return got != "failed"


START = Path(__file__).resolve().parent / "cos-start"


def recover(ledger, t, pane, say):
    """Relaunches t's lead, whose conversation has nothing to resume (launched()), with cos start --recover, run as its
    task's owner, the conversation rex-agents gives the new worker to, once its husk pane, if any, is closed: cos start
    --recover refuses a lead rex-agents still lists."""
    lead = t.get("lead") or t.get("id")
    env = dict({k: v for k, v in os.environ.items() if k != "LEDGER_AS"}, LEDGER_DIR=ledger,
               COS_INVOKED_AS="cos start")
    why = effects.close_husk(pane, env)
    if why:
        return say(f"failed: {why}")
    ok, _, err = effects.run(str(START), "--recover", lead, env=as_conversation(t["fields"]["owner"], env),
                             timeout=deliver.RESUME_S)
    if ok:
        return say(f"relaunched: cos start --recover {lead}")
    # Its failure, less the command and rerun lines cos-start prints after a failed step.
    why = [x for x in err.splitlines() if x.strip() and not x.startswith(("cos-start: command:", "cos-start: rerun:"))]
    say(f"failed: {why[-1] if why else 'cos start --recover failed'}")


def owner(t):
    return (t.get("fields") or {}).get("owner")


def still_due(ledger, t, clean=True):
    """Whether t's lead may be resumed now, on a fresh read of its ledger (a pass reads each board once): its task is
    still active, in review or blocked, still names t's lead and owner (the chief may have taken it over, or handed it
    to another) and the hold and account t holds (failover may have held it again, on another), and effects.refusal()
    has no objection, an unread PR or Reason included; clean as refusal's."""
    board = effects.read_board(dict(os.environ, LEDGER_DIR=ledger))
    now_t = next((x for x in (board or {}).get("tasks", []) if x.get("id") == t.get("id")), None)
    held = lambda x: ((x.get("fields") or {}).get("held_until"), (x.get("fields") or {}).get("account"))
    return bool(now_t) and now_t.get("state") in LEADING and prstate.has_lead(now_t) \
        and now_t["lead"] == t.get("lead") and owner(now_t) == owner(t) \
        and (effects.held_until(t) is None or held(now_t) == held(t)) and effects.refusal(now_t, clean=clean) is None


def unhold(ledger, t):
    """Clears t's held_until while the task still has t's lead, owner, account and hold, not one failover set since,
    for another assignment or account; whether the ledger took it."""
    f = t.get("fields") or {}
    return effects.run("ledger", "set", t["id"], "--as", "revive", "--if", f"lead={t.get('lead') or ''}", "--if",
                       f"owner={f.get('owner') or ''}", "--if", f"account={f.get('account') or ''}", "--if",
                       f"held_until={f.get('held_until') or ''}", "held_until=",
                       env=dict(os.environ, LEDGER_DIR=ledger), timeout=20)[0]


def revive_ledger(ledger, live, dry):
    env = dict(os.environ, LEDGER_DIR=ledger)
    label = Path(ledger).name
    board = effects.read_board(env)
    if board is None:
        print(f"{label}: ledger read failed")
        return 1
    failed = 0
    for t in board["tasks"]:
        task, lead, f = t.get("id"), t.get("lead") or t.get("id"), t.get("fields") or {}
        if t.get("state") not in LEADING:
            continue
        say = lambda msg: print(f"{label}/{task}: {msg}")
        what, pane = effects.look(t, live)
        if what != "gone":
            say(what if what == "live" else f"{what}: {pane}")
            failed += what == "failed"
            continue
        no = effects.refusal(t)
        if no:
            say(("failed: " if no[0] == "unknown" else "skipped: ") + no[1])
            failed += no[0] == "unknown"
            continue
        conv = effects.lead_conversation(t)
        if pane:
            say(f"husk: {shlex.join(['rex', '--autostart=false', 'block', 'close', '-s', pane['session'], pane['block']])}")
        say(f"resume as {f['owner']}: {shlex.join(['rex-agents', 'resume', '--name', lead])}")
        if dry:
            continue
        if conv:
            forget(conv)
        text = BOOT_TEXT if conv and restarted(written(conv)[1], booted()) else TEXT
        if not reopen(ledger, t, pane, text, say):
            failed += 1
    return failed


def now():
    return time.time()


def peek(name):
    """The --auto record name as it stands, {} when there is none, read without its lock: a dry run's."""
    try:
        recs = json.loads((Path(state_root()) / ".sessions" / name).read_text())
    except (OSError, ValueError):
        recs = {}
    return recs if isinstance(recs, dict) else {}


@contextmanager
def records(name="revives.json"):
    """(an --auto record, revive's {conv: {ledger, dead, tries, stopped, popped, pane}} by default, and a function that
    writes it), under its lock; it is written on exit too."""
    path = Path(state_root()) / ".sessions" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_suffix(".lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        recs = peek(name)

        def save():
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(recs) + "\n")
            os.replace(tmp, path)
        yield recs, save
        save()


def forget(conv):
    """A hand-run cos revive of conv is the human or chief acting: --auto starts over for it."""
    with records() as (recs, _):
        recs.pop(conv, None)


def since():
    """The file whose time is when this --auto, which resumes the lead of any task in LEADING, with a PR or not, first
    ran here, made then. Its name is new with it: an upgrade from one that resumed only active no-PR leads starts the
    clock again, so a lead in review, blocked or with a PR that died before the upgrade stays down."""
    path = Path(state_root()) / ".sessions" / "revive-all-leads-since"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    return path


def hooked(home):
    """Whether the Claude config home runs cos claim-hook on SessionEnd, which records a clean exit."""
    try:
        hooks = json.loads((Path(home) / "settings.json").read_text()).get("hooks", {}).get("SessionEnd") or []
        return any("cos claim-hook" in str(h.get("command")) for m in hooks for h in m.get("hooks") or [])
    except (OSError, ValueError, AttributeError, TypeError):
        return False


def written(conv):
    """(the Claude config home holding conv's newest transcript, when conv last wrote it); (None, None) for a session
    of another harness, and a None time for one with no transcript here."""
    kind, native = OWNER.fullmatch(conv).groups()
    home = deliver.transcript_home(native) if kind == "claude-code" else None
    path = home and next(Path(home).glob(f"projects/*/{native}.jsonl"), None)
    try:
        return home, path.stat().st_mtime if path else None
    except OSError:
        return home, None


def tracked(conv):
    """When conv last wrote its transcript, if cos tracks its exits, else None: tracked is a Claude Code session whose
    config runs the SessionEnd hook and whose transcript was written since this --auto first ran (since()). One that
    ended before then may have exited cleanly with no record of it. A Codex session records its clean exits (any
    SessionEnd) but is not tracked here: its transcript is not read, so --auto leaves it to cos revive."""
    home, last = written(conv)
    try:
        return last if last is not None and hooked(home) and last >= since().stat().st_mtime else None
    except OSError:
        return None


def launched(t, conv):
    """When conv, the conversation of t's lead, launched, if it is a Claude Code one that never wrote a transcript and
    launched since this --auto first ran (since()), else None: its lead was killed before its first turn, so --auto
    relaunches it as cos start --recover does. The launch is the rex-agents record's launched_at, which a resume keeps
    (it rewrites the record, so the file's mtime is the last resume)."""
    f = t.get("fields") or {}
    rec = worker_record(f.get("owner") or "", t.get("lead") or t.get("id") or "")
    at = prstate.epoch(rec.get("launched_at"))
    if at is None or record_conversation(rec) != conv:
        return None
    try:
        return at if at >= since().stat().st_mtime and actions.unwritten(conv, f.get("account") or "") else None
    except OSError:
        return None


def booted():
    """When this machine booted, in epoch seconds; None when that cannot be read. A session that last wrote its
    transcript before then died with the machine (or before it)."""
    try:
        if sys.platform == "darwin":
            import ctypes
            import ctypes.util

            class Timeval(ctypes.Structure):
                _fields_ = [("sec", ctypes.c_long), ("usec", ctypes.c_int32)]
            tv, size = Timeval(), ctypes.c_size_t(ctypes.sizeof(Timeval))
            libc = ctypes.CDLL(ctypes.util.find_library("c"))
            failed = libc.sysctlbyname(b"kern.boottime", ctypes.byref(tv), ctypes.byref(size), None, ctypes.c_size_t(0))
            return None if failed or not tv.sec else tv.sec + tv.usec / 1e6
        with open("/proc/stat") as f:
            return next(float(line.split()[1]) for line in f if line.startswith("btime "))
    except (OSError, AttributeError, StopIteration, ValueError, IndexError):
        return None


def restarted(last, boot):
    """Whether a session that last wrote its transcript at last died with this machine, which booted at boot: it gets
    BOOT_TEXT, not TEXT."""
    return bool(boot and last and last < boot)


def since_boot(recs, boot):
    """Drops each --auto record from before this machine booted: after a restart, a session's death is timed, its
    tries counted and any stop lifted from then on. A chief's sightings (live, down) stay: they tell whether it died
    with the machine."""
    for key, r in list(recs.items()):
        if boot and max(r.get("dead") or 0, r.get("stopped") or 0, r.get("live") or 0, r.get("down") or 0,
                        *(r.get("tries") or [])) < boot:
            seen = {k: r[k] for k in ("live", "down") if k in r}
            if seen:
                recs[key] = {"ledger": r.get("ledger"), "dead": None, "tries": [], **seen}
            else:
                del recs[key]


def gate(recs, save, conv, ledger, first_s, act, stuck, say, ready=lambda: True):
    """Resumes the dead session conv through act when its backoff allows and ready() holds then; at the cap it stops
    resuming it and pops up stuck, again each pass until the pop-up goes."""
    t0 = now()
    r = recs.setdefault(conv, {"ledger": ledger, "dead": None, "tries": []})
    r["dead"] = r.get("dead") or t0
    tries = r["tries"] = [x for x in r.get("tries") or [] if t0 - x < HOUR]
    if not r.get("stopped"):
        if t0 - r["dead"] < first_s or tries and t0 - tries[-1] < RETRY_S[len(tries) - 1]:
            return
        if not ready():
            return
        if len(tries) < CAP:
            tries.append(t0)
            save()  # the try is kept even if this process dies during it
            act(r)
            return
        r["stopped"] = t0
        save()
    if not r.get("popped") and ready() and popup(stuck):
        r["popped"] = t0
        save()  # shortcut: a death between the send and this write repeats the pop-up once
        say(f"popped up: still down after {CAP} resume attempts in an hour; cos stops resuming it")


def alive(recs, conv):
    """A session seen live: its death ends, and a session cos stopped resuming was started by someone else."""
    r = recs.get(conv)
    if r and r.get("stopped"):
        del recs[conv]
    elif r:
        r["dead"] = None
        r.pop("since", None)  # a chief's: its next death counts from that death's last write
        r.pop("down", None)  # a chief's: the pass that first saw it dead since


def chief_live(recs, ledger):
    """The ledger's chief seen live (alive()), and when: the first pass after a restart reopens a chief without lead
    mail only when the last pass before it saw the chief live."""
    alive(recs, ledger)
    recs.setdefault(ledger, {"ledger": ledger, "dead": None, "tries": []})["live"] = now()


def runs(conv):
    """Whether the lead conversation conv runs, elsewhere on Reason or in this machine's ps; None while either cannot
    be read."""
    address = effects.conversation_address(conv)
    if address is effects.READ_FAILED:
        return None
    return effects.running(OWNER.fullmatch(conv)[2]) if not address else True


def auto_ledger(ledger, live, recs, save, boot):
    """One --auto pass over a ledger: its leads (active, review or blocked, with a PR or not) that died uncleanly.
    Only a tracked session (tracked()) is resumed, one that last ran before boot at once; one killed before it wrote a
    transcript (launched()) is relaunched, its tries kept by task, since each relaunch is a new conversation. A held
    lead (effects.held_until()) is left alone until then, then resumed at once on its task's account, clean exit or
    not, and its hold cleared, unless its conversation runs here or on Reason (runs()); seen live, it has its hold
    cleared."""
    env, label = dict(os.environ, LEDGER_DIR=ledger), Path(ledger).name
    board = effects.read_board(env)
    if board is None:
        print(f"{label}: ledger read failed")
        return
    seen = set()
    for t in board["tasks"]:
        if t.get("state") not in LEADING:
            continue
        conv, held = effects.lead_conversation(t), effects.held_until(t)
        if not conv or held is None and end_mark(conv).exists():
            continue
        by_task = f"{ledger}/{t.get('id')}"
        seen.update((conv, by_task))
        what, pane = effects.look(t, live)
        if what in ("skipped", "failed"):
            continue
        if what == "live":
            alive(recs, conv)
            alive(recs, by_task)
            if held is not None:
                unhold(ledger, t)
            continue
        if held and held > now():
            continue
        say = lambda msg, task=t.get("id"): print(f"{label}/{task}: {msg}")
        if held is not None:
            running = runs(conv)
            if running is None:  # Reason or ps unread: no decision
                continue
            if running:  # resumed by hand since, here outside its pane or elsewhere
                alive(recs, conv)
                unhold(ledger, t)
                continue
            account = (t.get("fields") or {}).get("account") or ""
            act = lambda r, t=t, pane=pane, say=say, config="" if account == "default" else account: \
                reopen(ledger, t, pane, HELD_TEXT, say, config) and unhold(ledger, t)
            gate(recs, save, conv, ledger, 0, act,
                 f"cos: {label}/{t.get('id')}, a lead held for its account's usage cap to reset, is still down after "
                 f"{CAP} resume attempts in an hour, so cos stopped resuming it; look at it", say,
                 ready=lambda t=t: still_due(ledger, t, clean=False))
            continue
        # Reason and ps are read only for a lead --auto may resume or relaunch, or one it stopped.
        last = tracked(conv)
        blank = None if last else launched(t, conv)
        key = by_task if blank else conv
        if not (recs.get(key) or {}).get("stopped") and not last and not blank:
            continue
        running = runs(conv)
        if running is None:  # Reason or ps unread: no decision, and the record stays
            continue
        if running:  # live elsewhere
            alive(recs, key)
            continue
        if blank:
            first, act = GRACE_S, lambda r, t=t, pane=pane, say=say: recover(ledger, t, pane, say)
            stuck = (f"cos: {label}/{t.get('id')}, a lead killed before it wrote a transcript, is still down after "
                     f"{CAP} relaunch attempts in an hour, so cos stopped relaunching it; look at it, then recover it "
                     f"from its parent: LEDGER_DIR={shlex.quote(ledger)} cos start --recover "
                     f"{t.get('lead') or t.get('id')}")
        else:
            rebooted = restarted(last, boot)  # it died with the machine: at once, and told so
            text = BOOT_TEXT if rebooted else TEXT
            first = 0 if rebooted else GRACE_S
            act = lambda r, t=t, pane=pane, say=say, text=text: reopen(ledger, t, pane, text, say)
            stuck = (f"cos: {label}/{t.get('id')}, a lead, is still down after {CAP} resume attempts in an hour, so "
                     f"cos stopped resuming it; look at it, then run LEDGER_DIR={shlex.quote(ledger)} cos revive")
        gate(recs, save, key, ledger, first, act, stuck, say, ready=lambda t=t: still_due(ledger, t))
    t0 = now()
    # A lead not looked at this pass (its pane unread, its task closed) keeps its stop and its tries in the hour: only
    # seen live or a hand-run cos revive lifts them.
    for c in [c for c, r in recs.items() if r.get("ledger") == ledger and c not in seen and not r.get("stopped")
              and not any(t0 - x < HOUR for x in r.get("tries") or [])]:
        del recs[c]


def auto_chief(ledger, recs, save, boot):
    """One --auto pass over a ledger's chief, keyed by the ledger in recs: a Claude Code chief that died uncleanly
    is reopened in a new Rex session, on the account chief.json records, once a lead wrote to it since it died, or
    when it died with the machine and its ledger has a task in LEADING: it last ran before boot, a pass before boot
    saw it live and none before boot saw it dead. Either waits GRACE_S, in which Rex may resume a chief it restored
    itself. A Codex or agy chief is left to `cos chief`, which resumes a Codex chief after any exit. A chief cos failover
    held (chief.json's held: {until, config}) is left alone until then, and then reopened at once on that config,
    clean exit or lead mail or not."""
    import restart  # here, not at the top: restart imports revive
    label = Path(ledger).name
    try:
        rec = json.loads((Path(ledger) / "chief.json").read_text())
    except (OSError, ValueError):
        return
    # A record with no args is from a cos before 0.15.0, whose chief's clean exits may be unmarked.
    if not isinstance(rec, dict) or (rec.get("harness") or "claude") != "claude" \
            or not isinstance(rec.get("conv"), str) or "args" not in rec:
        return
    native, conv = rec["conv"], f"claude-code:{rec['conv']}"
    if any(restart.alive(p.get("pid"), str(p.get("start"))) for p in rec.get("procs") or [] if isinstance(p, dict)):
        chief_live(recs, ledger)
        return
    held = rec["held"] if isinstance(rec.get("held"), dict) and isinstance(rec["held"].get("until"), (int, float)) \
        else None
    if held and held["until"] > now() or not held and end_mark(conv).exists():
        return
    # The account it ran on, where cos chief recorded it, else the one it was held on: its transcript is there, and it
    # resumes there.
    default = str(Path.home() / ".claude")
    home = (held.get("config") if held else rec.get("config")) or default
    try:
        last = next(Path(home).glob(f"projects/*/{native}.jsonl")).stat().st_mtime
    except (TypeError, StopIteration, OSError):  # no transcript here: nothing to resume
        return
    # It died at its transcript's last write when first seen dead, kept until it is seen live (alive()): a reopen
    # that writes to it and dies before it answers leaves that mail counting. Ledger times are whole seconds.
    r = recs.setdefault(ledger, {"ledger": ledger, "dead": None, "tries": []})
    died, down = r.setdefault("since", int(last)), r.setdefault("down", now())
    env = dict(os.environ, LEDGER_DIR=ledger)
    if held:
        text = HELD_TEXT
    # It died with the machine, not on purpose before it: the last pass before the boot saw it live, and the first
    # that saw it dead came after. Its leads come back, so it does too.
    elif boot and last < boot and r.get("live") and r["live"] < boot <= down:
        board = effects.read_board(env)
        if board is None:
            print(f"{label} chief: ledger read failed")
            return
        if not any(t.get("state") in LEADING for t in board["tasks"]):
            return
        text = BOOT_CHIEF_TEXT
    else:
        inbox = effects.read_json(lambda d: isinstance(d, list), "ledger", "inbox", "--all", "--json", env=env)
        if inbox is None:
            print(f"{label} chief: ledger inbox read failed")
            return
        # The chief's own held notes are from driver, and the suggestion box's (ideas.py) from ideas on no task; an
        # item from before it died it may have seen.
        mail = [i for i in inbox if isinstance(i, dict) and i.get("status") == "open" and i.get("to") == "driver"
                and i.get("from") != "driver" and not (i.get("from") == "ideas" and i.get("task") is None)
                and (prstate.epoch(i.get("at")) or 0) >= died]
        if not mail:
            return
        text = CHIEF_TEXT.format(n=len(mail))
    address = effects.conversation_address(conv)
    elsewhere = None if address is effects.READ_FAILED else bool(address) or effects.running(native)
    if elsewhere is None:  # Reason or ps unread: no decision, and the record stays
        return
    if elsewhere:
        chief_live(recs, ledger)
        return
    line = chief_line(ledger, rec, native, text, "" if home == default else home)
    say = lambda msg: print(f"{label} chief: {msg}")

    def act(r):
        try:
            made = open_chief(ledger, rec, line)
        except leadpane.Error as exc:
            return say(f"failed: Rex did not open a session for it: {exc}")
        say(f"reopened in Rex session {(made or {}).get('session_id')}")
    gate(recs, save, ledger, ledger, 0 if held else GRACE_S, act,
         f"cos: {label}'s chief is still down after {CAP} reopen attempts in an hour, so cos stopped reopening it; "
         f"reopen it by hand: {line}", say)


def open_chief(ledger, rec, line):
    """Runs line (chief_line's) as the command of a new Rex session, labelled with the ledger's name, in rec's directory
    (rec: its chief.json), so no line is typed into any pane: --keep-open, so a cos chief that refuses leaves its reason
    on screen; COS_CHIEF_REVIVE=1, so cos chief refuses to join a chief that came back since its caller saw it dead.
    Rex's JSON for the session; raises leadpane.Error when Rex cannot do it."""
    return leadpane.rex("new", Path(ledger).name, "--interactive", "--keep-open", "-c",
                        rec.get("cwd") or str(Path.home()), "--json", "--", "env", "COS_CHIEF_REVIVE=1", "zsh", "-c",
                        line)


def chief_panes(ledger):
    """The ledger's chief.json and the Rex pane of each of its chief's live processes, on any harness (in a record
    from before cos kept one per process, the record's); (None, []) with no record, and no panes while ps cannot be
    read."""
    import restart  # here, not at the top: restart imports revive
    try:
        rec = json.loads((Path(ledger) / "chief.json").read_text())
    except (OSError, ValueError):
        return None, []
    if not isinstance(rec, dict):
        return None, []
    procs = [p for p in (rec.get("procs") or []) if isinstance(p, dict)
             and restart.alive(p.get("pid"), str(p.get("start")))]
    return rec, [b for b in ((p if "pane" in p else rec).get("pane") for p in procs) if b]


def auto_asker(ledger, recs, save):
    """One --auto pass over a ledger's asker, keyed by the ledger in recs: while its chief, on any harness, runs in a
    Rex pane Rex has, an asker that does not run is opened beside it as `cos chief` opens it (asker.open_pane), in
    the chief's directory on the Claude config asker.json records, else, for an asker from before it kept one, the
    one chief.json does; when cos failover's failover.json holds that account capped, on the next account it does
    not (failover.target), and with every account capped on that one still."""
    # Here, not at the top: restart imports revive, asker imports restart through review_queue, and failover imports
    # revive.
    import asker
    import failover
    rec, panes = chief_panes(ledger)
    if not panes:  # no live chief (or ps unread), or one outside Rex: nothing to open beside
        return
    running = asker.live(ledger)
    if running is None:  # ps unread: no decision, and the record stays
        return
    if running:
        alive(recs, ledger)
        return
    # The first that Rex still has, else the first, which gate's ready() holds back until Rex has it.
    pane = next((b for b in panes if leadpane.view(b) is not None), panes[0])
    label, cwd = Path(ledger).name, rec.get("cwd") or str(Path.home())
    config = asker.account(ledger, rec.get("config"))
    caps = {a: r for a, r in (peek("failover.json").get("caps") or {}).items() if r > now()}
    account = failover.account_of(config)
    to = account in caps and failover.target(account, caps)
    if to:
        config = None if to == "default" else to
    say = lambda msg: print(f"{label} asker: {msg}")

    def act(r):
        try:
            block, how = asker.open_pane(ledger, pane, cwd, config)
        except leadpane.Error as exc:
            return say(f"failed: {exc}")
        say(f"{how} {block} beside its chief ({pane})" if block else "it runs already")
    gate(recs, save, ledger, ledger, ASKER_GRACE_S, act,
         f"cos: {label}'s asker keeps closing: cos reopened it {CAP} times in an hour and stopped; start it by hand: "
         f"cd {shlex.quote(cwd)} && {shlex.join(asker.command(ledger, config))}", say,
         ready=lambda: leadpane.view(pane) is not None)


def main(argv):
    if any(a not in ("--all", "--dry-run") for a in argv) and argv != ["--auto"]:
        print(USAGE, file=sys.stderr)
        return 2
    if argv == ["--auto"]:
        since()
        # Rex unread (as just after a boot) decides nothing, for a chief too, whose reopen opens a Rex session.
        live = effects.live_workers(timeout=effects.SUPERVISOR_S)
        if live is None:
            print("cos revive --auto: rex-agents status --all failed", file=sys.stderr)
            return 1
        boot = booted()
        if (machine.read() or {}).get("auto_chief_revive") != "off":
            with records("chief-revives.json") as (recs, save):
                since_boot(recs, boot)
                for ledger in effects.ledgers()[1]:
                    try:
                        auto_chief(ledger, recs, save, boot)
                    except Exception as exc:  # the next ledgers run, and the record keeps the tries made so far
                        print(f"{Path(ledger).name} chief: cos revive --auto failed: {type(exc).__name__}: {exc}")
        with records("asker-revives.json") as (recs, save):
            since_boot(recs, boot)
            for ledger in effects.ledgers()[1]:
                try:
                    auto_asker(ledger, recs, save)
                except Exception as exc:  # the next ledgers run, and the record keeps the tries made so far
                    print(f"{Path(ledger).name} asker: cos revive --auto failed: {type(exc).__name__}: {exc}")
        with records() as (recs, save):
            since_boot(recs, boot)
            for ledger in effects.ledgers()[1]:
                try:
                    auto_ledger(ledger, live, recs, save, boot)
                except Exception as exc:  # the next ledgers run, and the record keeps the tries made so far
                    print(f"{Path(ledger).name}: cos revive --auto failed: {type(exc).__name__}: {exc}")
        return 0
    if "--all" in argv:
        root, found = effects.ledgers()
        if not found:
            print(f"no ledgers under {root}")
            return 0
    elif os.environ.get("LEDGER_DIR"):
        found = [os.environ["LEDGER_DIR"]]
    else:
        print("cos revive: LEDGER_DIR is not set; pass --all for every ledger", file=sys.stderr)
        return 2
    live = effects.live_workers()
    if live is None:
        print("cos revive: rex-agents status --all failed", file=sys.stderr)
        return 1
    failed = sum(revive_ledger(ledger, live, "--dry-run" in argv) for ledger in found)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
