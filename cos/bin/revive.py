#!/usr/bin/env python3

import fcntl
import json
import os
import shlex
import sys
import time
from contextlib import contextmanager
from pathlib import Path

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


def revive_ledger(ledger, live, dry):
    env = dict(os.environ, LEDGER_DIR=ledger)
    label = Path(ledger).name
    board = effects.read_board(env)
    if board is None:
        print(f"{label}: ledger read failed")
        return 1
    if not dry:
        forget(ledger)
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
        if pane:
            say(f"husk: {shlex.join(['rex', '--autostart=false', 'block', 'close', '-s', pane['session'], pane['block']])}")
        say(f"resume as {f['owner']}: {shlex.join(['rex-agents', 'resume', '--name', lead])}")
        if not dry and not reopen(ledger, t, pane, TEXT, say):
            failed += 1
    return failed


def now():
    return time.time()


@contextmanager
def records():
    """The --auto record, {conv: {ledger, dead, tries, popped}}, under its lock, written back on exit."""
    path = Path(state_root()) / ".sessions" / "revives.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_suffix(".lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            recs = json.loads(path.read_text())
        except (OSError, ValueError):
            recs = {}
        recs = recs if isinstance(recs, dict) else {}
        yield recs
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(recs) + "\n")
        os.replace(tmp, path)


def forget(ledger):
    """A hand-run cos revive is the human or chief acting: --auto starts over for the ledger's sessions."""
    with records() as recs:
        for conv in [c for c, r in recs.items() if r.get("ledger") == ledger]:
            del recs[conv]


def popup(text):
    to = machine.notify_to() or (effects.read_json(lambda d: isinstance(d, dict), effects.REASON, "who", "--json",
                                                   timeout=60) or {}).get("person")
    return isinstance(to, str) and bool(to) and effects.run(effects.REASON, "send", "--notify", to, text, timeout=60)[0]


def gate(recs, conv, ledger, first_s, act, stuck, say):
    """Resumes the dead session conv through act when its backoff allows, or pops up stuck once at the cap."""
    t0 = now()
    r = recs.setdefault(conv, {"ledger": ledger, "dead": None, "tries": [], "popped": None})
    r["dead"] = r.get("dead") or t0
    tries = r["tries"] = [x for x in r.get("tries") or [] if t0 - x < HOUR]
    if r.get("popped") or t0 - r["dead"] < first_s or tries and t0 - tries[-1] < RETRY_S[len(tries) - 1]:
        return
    if len(tries) >= CAP:
        if popup(stuck):
            r["popped"] = t0
            say(f"popped up: still down after {CAP} resume attempts in an hour; cos stops resuming it")
        return
    tries.append(t0)
    act()


def alive(recs, conv):
    """A session seen live: its death ends, and a session cos stopped resuming was started by someone else."""
    r = recs.get(conv)
    if r and r.get("popped"):
        del recs[conv]
    elif r:
        r["dead"] = None


def inbox(env):
    return effects.read_json(lambda d: isinstance(d, list), "ledger", "inbox", "--all", "--json", env=env, timeout=20)


def chief_of(board, waiting):
    """(conversation, pane) of the ledger's chief: the owner of a waiting item's task, else of the newest task with
    one, never a lead's own conversation."""
    tasks = {t.get("id"): t for t in board["tasks"]}
    leads = {c for t in board["tasks"] for f in [t.get("fields") or {}]
             for c in (f.get("lead_conversation"), worker_conversation(f.get("owner") or "", t.get("lead") or t.get("id") or ""))}
    newest = sorted(board["tasks"], key=lambda t: t.get("updated") or "", reverse=True)
    for t in [tasks.get(i.get("task")) or {} for i in waiting] + newest:
        f = t.get("fields") or {}
        if OWNER.fullmatch(f.get("owner") or "") and f["owner"] not in leads:
            return f["owner"], f.get("parent_pane") or None
    return None, None


def transcript_cwd(home, native):
    """The cwd the transcript of native last recorded, from its tail."""
    path = next(Path(home).glob(f"projects/*/{native}.jsonl"), None)
    try:
        with open(path, "rb") as f:
            f.seek(max(0, f.seek(0, os.SEEK_END) - 65536))
            lines = f.read().decode(errors="replace").splitlines()
    except (OSError, TypeError):
        return None
    for line in reversed(lines):
        try:
            cwd = json.loads(line).get("cwd")
        except (ValueError, AttributeError):
            continue
        if isinstance(cwd, str) and cwd:
            return cwd
    return None


def chief_resume(ledger, conv, packet):
    """(ok, why) of reopening the chief conv as `cos chief --resume` on its ledger, in a tab of cos-sessions."""
    kind, native = OWNER.fullmatch(conv).groups()
    if kind != "claude-code":
        return False, f"no resume here for a {kind} chief"
    home = deliver.transcript_home(native)
    cwd = home and transcript_cwd(home, native)
    if not cwd or not os.path.isdir(cwd):
        return False, f"no transcript of {conv} with a directory on this machine"
    config = [] if home == str(Path.home() / ".claude") else [f"CLAUDE_CONFIG_DIR={home}"]
    try:
        deliver.open_tab(conv, cwd, ["/usr/bin/env", *config, f"LEDGER_DIR={ledger}", "cos", "chief", "--resume",
                                     native, packet])
    except (leadpane.Error, LookupError, TypeError) as exc:
        return False, f"Rex did not open its tab: {exc}"
    return True, f"cos chief --resume in a new tab of the Rex session {deliver.SESSIONS}"


def auto_ledger(ledger, live, recs):
    """One --auto pass over a ledger: its active no-PR leads that died uncleanly, and its chief when it died
    uncleanly while a driver item waits over ACK_S."""
    env, label = dict(os.environ, LEDGER_DIR=ledger), Path(ledger).name
    board = effects.read_board(env)
    if board is None:
        print(f"{label}: ledger read failed")
        return
    seen = set()
    for t in board["tasks"]:
        f, lead = t.get("fields") or {}, t.get("lead") or t.get("id")
        if t.get("state") != "active" or f.get("pr"):
            continue
        conv = f.get("lead_conversation") or worker_conversation(f.get("owner") or "", lead or "")
        what, pane = look(t, live)
        if not conv or end_mark(conv).exists():
            continue
        seen.add(conv)
        if what in ("skipped", "failed"):
            continue
        address = None if what == "live" else effects.conversation_address(conv)
        if address is effects.READ_FAILED:
            continue
        if what == "live" or address:  # live here, or elsewhere
            alive(recs, conv)
            continue
        say = lambda msg, task=t.get("id"): print(f"{label}/{task}: {msg}")
        stuck = (f"cos: {label}/{t.get('id')}, a lead with no PR, is still down after {CAP} resume attempts in an "
                 f"hour, so cos stopped resuming it; look at it, then run LEDGER_DIR={shlex.quote(ledger)} cos revive")
        gate(recs, conv, ledger, GRACE_S, lambda t=t, pane=pane, say=say: reopen(ledger, t, pane, TEXT, say), stuck,
             say)
    t0, items = now(), inbox(env)
    if items is None:  # an unread inbox keeps every record: the chief's may hold its backoff or its stop
        seen.update(recs)
    waiting = [i for i in items or [] if isinstance(i, dict) and i.get("status") == "open" and i.get("to") == "driver"
               and t0 - (prstate.epoch(i.get("at")) or t0) > ACK_S]
    conv, pane = chief_of(board, waiting) if waiting else (None, None)
    if conv and not end_mark(conv).exists():
        seen.add(conv)
        at, _ = deliver.where(conv, pane)
        if at in ("live", "elsewhere"):
            alive(recs, conv)
        elif at == "gone":
            say = lambda msg: print(f"{label}/chief: {msg}")
            items = "; ".join(f"#{i.get('n')} on {i.get('task') or '-'}: {' '.join(str(i.get('text')).split())[:120]}"
                              for i in waiting)
            packet = (f"cos resumed you: {len(waiting)} ledger inbox item(s) for driver waited over "
                      f"{ACK_S // 60} minutes while this session was down: {items}. Read ledger inbox, act, and "
                      "answer what you handled.")
            stuck = (f"cos: the chief of {label} ({conv}) is still down after {CAP} resume attempts in an hour while "
                     f"{len(waiting)} inbox item(s) wait, so cos stopped resuming it; start it with cos chief "
                     f"--resume {OWNER.fullmatch(conv)[2]}")

            def act():
                ok, why = chief_resume(ledger, conv, packet)
                say(("resumed: " if ok else "failed: ") + why)
            gate(recs, conv, ledger, 0, act, stuck, say)
    # A session not looked at this pass keeps its stop and its tries in the hour: only seen live or a hand-run
    # cos revive lifts them, so a chief whose items were answered meanwhile stays stopped for the next one.
    for c in [c for c, r in recs.items() if r.get("ledger") == ledger and c not in seen and not r.get("popped")
              and not any(t0 - x < HOUR for x in r.get("tries") or [])]:
        del recs[c]


def main(argv):
    if any(a not in ("--all", "--dry-run") for a in argv) and argv != ["--auto"]:
        print(USAGE, file=sys.stderr)
        return 2
    if argv == ["--auto"]:
        live = effects.live_workers()
        if live is None:
            print("cos revive --auto: rex-agents status --all failed", file=sys.stderr)
            return 1
        with records() as recs:
            for ledger in effects.ledgers()[1]:
                try:
                    auto_ledger(ledger, live, recs)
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
