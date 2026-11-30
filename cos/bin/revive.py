#!/usr/bin/env python3

import fcntl
import json
import os
import shlex
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import unquote

import deliver
import effects
import leadpane
import machine
import prstate
from claim import end_mark, state_root
from identities import OWNER, as_conversation, owner_hash, worker_conversation

USAGE = "usage: cos revive [--all] [--dry-run] | cos revive --auto"
TEXT = ('Rex halted your pane and cos revive reopened this conversation. Check your worktree, your PR '
        '(cos pr "$LEDGER_AS") and ledger show "$LEDGER_AS", then carry on.')
LOST = ("No record for worker", "has no conversation ID")  # rex-agents' wording for a lost conversation
# --auto: a no-PR lead seen dead GRACE_S is resumed; a chief once a driver item waits ACK_S. After the 1st and 2nd
# resume in an hour the next waits RETRY_S[0] and RETRY_S[1]; when a 4th would be due (RETRY_S[2] after the 3rd),
# one pop-up goes to the human instead, and the session stays down until it is seen live or cos revive runs by hand.
GRACE_S = 180
RETRY_S = (60, 300, 900)
CAP, HOUR = 3, 3600
ACK_S = effects.minutes("COS_ACK_MIN", 15)


def husk(w):
    where = ("-s", w["session"], "-b", w["block"])
    proc = effects.read_json(lambda d: isinstance(d, dict), "rex", "--autostart=false", "block", "call", *where,
                             "process", timeout=effects.PANE_READ_S)
    records = effects.pane_records(w)
    if proc is None or records is None:
        return None
    name = str((proc.get("foreground") or {}).get("name") or "").lstrip("-")
    return name in leadpane.SHELLS and not records


def look(t, live):
    """(what, detail) of the task's lead: ("live", None), ("gone", its husk pane or None), or ("skipped" or
    "failed", why)."""
    lead, h = t.get("lead") or t.get("id"), owner_hash((t.get("fields") or {}).get("owner") or "")
    if h is None:
        return "skipped", "no owner recorded"
    named = [w for w in live if w["name"] == lead]
    mine = [w for w in named if w["owner"] == h]
    if len(mine) > 1 or (named and not mine):
        return "skipped", f"a pane named {lead} belongs to another conversation"
    if not mine:
        return "gone", None
    state = husk(mine[0])
    if state is None:
        return "failed", "its pane cannot be read"
    return ("gone", mine[0]) if state else ("live", None)


def reopen(ledger, t, pane, text, say):
    """Closes the lead's husk pane, if any, and resumes it as its task's owner, placed by leadpane; whether it
    resumed."""
    env, f, lead = dict(os.environ, LEDGER_DIR=ledger), t.get("fields") or {}, t.get("lead") or t.get("id")
    owner = f["owner"]
    resume = ["rex-agents", "resume", "--name", lead, "--task", text]
    close = pane and ["rex", "--autostart=false", "block", "close", "-s", pane["session"], pane["block"]]

    def run(argv):
        # Run once placed, so a lead with nowhere to go keeps its husk.
        if close:
            ok, _, err = effects.run(*close, env=env)
            if not ok:
                return None, f"closing its husk: {err.strip()}"
        return effects.run(*argv, env=as_conversation(owner, env), timeout=deliver.RESUME_S)[::2]
    try:
        ok, err = leadpane.run(ledger, resume, run, owner, ignore=pane["block"] if close else None,
                               beside=f.get("parent_pane"))
    except (leadpane.Error, OSError) as exc:
        say(f"failed: no pane to open it beside: {exc}")
        return False
    if ok is None:
        say(f"failed: {err}")
        return False
    err = err.strip().splitlines()[-1] if err.strip() else "rex-agents resume failed"
    if ok:
        say("resumed")
    elif any(s in err for s in LOST):
        say(f"failed: conversation lost; recover it from its parent: LEDGER_DIR={shlex.quote(ledger)} cos start --recover {lead}")
    else:
        say(f"failed: {err}")
    return bool(ok)


def lead_conv(t):
    f = t.get("fields") or {}
    return f.get("lead_conversation") or worker_conversation(f.get("owner") or "", t.get("lead") or t.get("id") or "")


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
        if t.get("state") not in ("active", "review", "blocked"):
            continue
        say = lambda msg: print(f"{label}/{task}: {msg}")
        what, pane = look(t, live)
        if what != "gone":
            say(what if what == "live" else f"{what}: {pane}")
            failed += what == "failed"
            continue
        if f.get("pr"):
            state = effects.pr_state(f["pr"])
            if state is None:
                say("failed: its PR's state cannot be read, so it stays down")
                failed += 1
                continue
            if state != "OPEN":
                say(f"closed PR: run cos close {task}")
                continue
        conv = lead_conv(t)
        if conv and end_mark(conv).exists():
            say(f"exited cleanly: not reopened; cos start --recover {task} reopens it")
            continue
        address = effects.conversation_address(conv) if conv else None
        if address is effects.READ_FAILED:
            say("failed: Reason cannot be read, so whether it runs elsewhere is unknown")
            failed += 1
            continue
        if address:
            say(f"live elsewhere: {address}")
            continue
        if pane:
            say(f"husk: {shlex.join(['rex', '--autostart=false', 'block', 'close', '-s', pane['session'], pane['block']])}")
        say(f"resume as {f['owner']}: {shlex.join(['rex-agents', 'resume', '--name', lead])}")
        if dry:
            continue
        if conv:
            forget(conv)
        if not reopen(ledger, t, pane, TEXT, say):
            failed += 1
    return failed


def now():
    return time.time()


@contextmanager
def records():
    """(the --auto record, {conv: {ledger, dead, tries, stopped, popped, pane}}, and a function that writes it), under
    its lock; it is written on exit too."""
    path = Path(state_root()) / ".sessions" / "revives.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_suffix(".lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            recs = json.loads(path.read_text())
        except (OSError, ValueError):
            recs = {}
        recs = recs if isinstance(recs, dict) else {}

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


def popup(text):
    to = machine.notify_to() or (effects.read_json(lambda d: isinstance(d, dict), effects.REASON, "who", "--json",
                                                   timeout=60) or {}).get("person")
    return isinstance(to, str) and bool(to) and effects.run(effects.REASON, "send", "--notify", to, text, timeout=60)[0]


def since():
    """The file whose time is when --auto first ran here, made then."""
    path = Path(state_root()) / ".sessions" / "revive-since"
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


def tracked(conv):
    """Whether cos tracks conv's exits: a Claude Code session whose config runs the SessionEnd hook and whose
    transcript was written since --auto first ran. One that ended before then may have exited cleanly with no record
    of it, and a Codex session records none."""
    kind, native = OWNER.fullmatch(conv).groups()
    home = deliver.transcript_home(native) if kind == "claude-code" else None
    path = home and hooked(home) and next(Path(home).glob(f"projects/*/{native}.jsonl"), None)
    try:
        return bool(path) and path.stat().st_mtime >= since().stat().st_mtime
    except OSError:
        return False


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
        if len(tries) < CAP:
            if not ready():
                return
            tries.append(t0)
            save()  # the try is kept even if this process dies during it
            act(r)
            return
        r["stopped"] = t0
        save()
    if not r.get("popped") and popup(stuck):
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


def inbox(env):
    return effects.read_json(lambda d: isinstance(d, list), "ledger", "inbox", "--all", "--json", env=env, timeout=20)


def registered(ledger):
    """The conversations `cos chief` started or resumed on ledger (chief.register)."""
    found = set()
    for mark in (Path(state_root()) / ".sessions" / "chiefs").glob("*"):
        try:
            if os.path.realpath(mark.read_text().strip()) == os.path.realpath(ledger):
                found.add(unquote(mark.name))
        except OSError:
            continue
    return found


def chiefs(board, waiting, known):
    """{chief conversation: (its pane, its items)}: each item goes to the owner of its task (a taskless one, of its
    sender's), up through each task a lead owns to the session that owns no lead's task, when known holds it as a
    chief; any other item waits for its chief by hand."""
    tasks = {t.get("id"): t for t in board["tasks"]}
    led = {c: t for t in board["tasks"] for c in [lead_conv(t)] if c}
    out = {}
    for i in waiting:
        t, seen = tasks.get(i.get("task")) or tasks.get(i.get("from")), set()
        while t and t.get("id") not in seen:
            seen.add(t.get("id"))
            f = t.get("fields") or {}
            owner = f.get("owner") or ""
            if not OWNER.fullmatch(owner):
                break
            if owner in led:
                t = led[owner]
                continue
            if owner in known:
                out.setdefault(owner, (f.get("parent_pane") or None, []))[1].append(i)
            break
    return out


def transcript_cwd(home, native):
    """The cwd the transcript of native last recorded, read back from its end in growing windows."""
    path = next(Path(home).glob(f"projects/*/{native}.jsonl"), None)
    try:
        with open(path, "rb") as f:
            size = f.seek(0, os.SEEK_END)
            span = 65536
            while True:
                f.seek(max(0, size - span))
                lines = f.read().decode(errors="replace").splitlines()
                for line in reversed(lines[1:] if span < size else lines):
                    try:
                        cwd = json.loads(line).get("cwd")
                    except (ValueError, AttributeError):
                        continue
                    if isinstance(cwd, str) and cwd:
                        return cwd
                if span >= size:
                    return None
                span *= 8
    except (OSError, TypeError):
        return None


def chief_resume(ledger, conv, packet):
    """(ok, why, pane) of reopening the chief conv as `cos chief --resume` on its ledger, in a tab of cos-sessions."""
    native = OWNER.fullmatch(conv)[2]
    home = deliver.transcript_home(native)
    cwd = home and transcript_cwd(home, native)
    if not cwd or not os.path.isdir(cwd):
        return False, f"no transcript of {conv} with a directory on this machine", None
    config = [] if home == str(Path.home() / ".claude") else [f"CLAUDE_CONFIG_DIR={home}"]
    try:
        pane = deliver.open_tab(conv, cwd, ["/usr/bin/env", *config, f"LEDGER_DIR={ledger}", "cos", "chief",
                                            "--resume", native, packet])
    except (leadpane.Error, LookupError, TypeError) as exc:
        return False, f"Rex did not open its tab: {exc}", None
    return True, f"cos chief --resume in a new tab of the Rex session {deliver.SESSIONS}", pane


def auto_ledger(ledger, live, recs, save):
    """One --auto pass over a ledger: its active no-PR leads that died uncleanly, and each chief that died uncleanly
    while a driver item for it waits over ACK_S. Only a tracked session (tracked()) is resumed."""
    env, label = dict(os.environ, LEDGER_DIR=ledger), Path(ledger).name
    board = effects.read_board(env)
    if board is None:
        print(f"{label}: ledger read failed")
        return
    seen = set()
    for t in board["tasks"]:
        f = t.get("fields") or {}
        if t.get("state") != "active" or f.get("pr"):
            continue
        conv = lead_conv(t)
        if not conv or end_mark(conv).exists():
            continue
        seen.add(conv)
        what, pane = look(t, live)
        if what in ("skipped", "failed"):
            continue
        address = None if what == "live" else effects.conversation_address(conv)
        if address is effects.READ_FAILED:
            continue
        if what == "live" or address or effects.running(OWNER.fullmatch(conv)[2]) is not False:  # here or elsewhere
            alive(recs, conv)
            continue
        if not (recs.get(conv) or {}).get("stopped") and not tracked(conv):
            continue
        say = lambda msg, task=t.get("id"): print(f"{label}/{task}: {msg}")
        stuck = (f"cos: {label}/{t.get('id')}, a lead with no PR, is still down after {CAP} resume attempts in an "
                 f"hour, so cos stopped resuming it; look at it, then run LEDGER_DIR={shlex.quote(ledger)} cos revive")
        # A PR its task does not record yet wakes it, and an unread one waits.
        gate(recs, save, conv, ledger, GRACE_S, lambda r, t=t, pane=pane, say=say: reopen(ledger, t, pane, TEXT, say),
             stuck, say, ready=lambda t=t: effects.branch_has_pr(t) is False)
    t0, items = now(), inbox(env)
    if items is None:  # an unread inbox keeps every record: a chief's may hold its backoff or its stop
        seen.update(recs)
    waiting = [i for i in items or [] if isinstance(i, dict) and i.get("status") == "open" and i.get("to") == "driver"
               and t0 - (prstate.epoch(i.get("at")) or t0) > ACK_S]
    known = registered(ledger)
    groups = chiefs(board, waiting, known)
    owners = {(t.get("fields") or {}).get("owner") for t in board["tasks"] if t.get("state") not in ("done", "dropped")}
    # Every registered chief that owns an open task or has a record is looked at, so one started by hand is seen.
    for conv in sorted(c for c in known if c in groups or c in owners or c in recs):
        pane, mine = groups.get(conv, (None, []))
        if end_mark(conv).exists():
            continue
        seen.add(conv)
        if effects.running(OWNER.fullmatch(conv)[2]) is not False:
            alive(recs, conv)
            continue
        at, _ = deliver.where(conv, (recs.get(conv) or {}).get("pane") or pane)
        if at in ("live", "elsewhere"):
            alive(recs, conv)
            continue
        if not mine or at != "gone" or not (recs.get(conv) or {}).get("stopped") and not tracked(conv):
            continue
        say = lambda msg, c=conv: print(f"{label}/chief {c}: {msg}")
        listed = "; ".join(f"#{i.get('n')} on {i.get('task') or '-'}: {' '.join(str(i.get('text')).split())[:120]}"
                           for i in mine)
        packet = (f"cos resumed you: {len(mine)} ledger inbox item(s) for driver waited over {ACK_S // 60} minutes "
                  f"while this session was down: {listed}. Read ledger inbox, act, and answer what you handled.")
        stuck = (f"cos: the chief {conv} of {label} is still down after {CAP} resume attempts in an hour while "
                 f"{len(mine)} inbox item(s) wait, so cos stopped resuming it; start it with cos chief --resume "
                 f"{OWNER.fullmatch(conv)[2]}")

        def act(r, conv=conv, packet=packet, say=say):
            ok, why, opened = chief_resume(ledger, conv, packet)
            if opened:
                r["pane"] = opened
            say(("resumed: " if ok else "failed: ") + why)
        gate(recs, save, conv, ledger, 0, act, stuck, say)
    # A session not looked at this pass keeps its stop and its tries in the hour: only seen live or a hand-run
    # cos revive lifts them, so a chief whose items were answered meanwhile stays stopped for the next one.
    for c in [c for c, r in recs.items() if r.get("ledger") == ledger and c not in seen and not r.get("stopped")
              and not any(t0 - x < HOUR for x in r.get("tries") or [])]:
        del recs[c]


def main(argv):
    if any(a not in ("--all", "--dry-run") for a in argv) and argv != ["--auto"]:
        print(USAGE, file=sys.stderr)
        return 2
    if argv == ["--auto"]:
        since()
        live = effects.live_workers()
        if live is None:
            print("cos revive --auto: rex-agents status --all failed", file=sys.stderr)
            return 1
        with records() as (recs, save):
            for ledger in effects.ledgers()[1]:
                try:
                    auto_ledger(ledger, live, recs, save)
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
