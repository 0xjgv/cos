#!/usr/bin/env python3

import os
import shlex
import sys
from pathlib import Path

import effects
import leadpane
from identities import as_conversation, owner_hash

USAGE = "usage: cos revive [--all] [--dry-run]"
TEXT = ('Rex halted your pane and cos revive reopened this conversation. Check your worktree, your PR '
        '(cos pr "$LEDGER_AS") and ledger show "$LEDGER_AS", then carry on.')
HERDR_TEXT = ('cos revive reopened your Herdr terminal. Check your worktree, your PR '
              '(cos pr "$LEDGER_AS") and ledger show "$LEDGER_AS", then carry on.')
LOST = ("No record for worker", "has no conversation ID")  # rex-agents' wording for a lost conversation


def husk(w):
    where = ("-s", w["session"], "-b", w["block"])
    proc = effects.read_json(lambda d: isinstance(d, dict), "rex", "--autostart=false", "block", "call", *where,
                             "process", timeout=effects.PANE_READ_S)
    records = effects.pane_records(w)
    if proc is None or records is None:
        return None
    name = str((proc.get("foreground") or {}).get("name") or "").lstrip("-")
    return name in leadpane.SHELLS and not records


def revive_herdr(ledger, task, say, dry):
    state, _ = effects.herdr_lead(ledger, task)
    if state == "live":
        say("live")
        return 0
    if state != "gone":
        say(f"failed: its Herdr terminal is {state}")
        return 1
    say(f"resume Herdr terminal {task.get('lead') or task['id']}")
    if dry:
        return 0
    if effects.resume_lead(ledger, task, HERDR_TEXT):
        say("resumed")
        return 0
    say(f"failed: use LEDGER_DIR={shlex.quote(ledger)} cos start --recover {task['id']} on the lead's machine")
    return 1


def revive_ledger(ledger, dry):
    env = dict(os.environ, LEDGER_DIR=ledger)
    label = Path(ledger).name
    board = effects.read_board(env)
    if board is None:
        print(f"{label}: ledger read failed")
        return 1
    tasks = [t for t in board["tasks"] if t.get("state") in ("active", "review", "blocked")]
    live = effects.live_workers() if any((t.get("fields") or {}).get("runner") != "hc" for t in tasks) else []
    failed = int(live is None)
    if live is None:
        print("cos revive: rex-agents status --all failed", file=sys.stderr)
    for t in tasks:
        task, lead, f = t.get("id"), t.get("lead") or t.get("id"), t.get("fields") or {}
        say = lambda msg: print(f"{label}/{task}: {msg}")
        if f.get("runner") == "hc":
            failed += revive_herdr(ledger, t, say, dry)
            continue
        if live is None:
            continue
        owner = f.get("owner") or ""
        h = owner_hash(owner)
        if h is None:
            say("skipped: no owner recorded")
            continue
        named = [w for w in live if w["name"] == lead]
        mine = [w for w in named if w["owner"] == h]
        if len(mine) > 1 or (named and not mine):
            say(f"skipped: a pane named {lead} belongs to another conversation")
            continue
        if mine:
            state = husk(mine[0])
            if state is None:
                say("failed: its pane cannot be read")
                failed += 1
                continue
            if not state:
                say("live")
                continue
        resume = ["rex-agents", "resume", "--name", lead, "--task", TEXT]
        close = mine and ["rex", "--autostart=false", "block", "close", "-s", mine[0]["session"], mine[0]["block"]]
        if close:
            say(f"husk: {shlex.join(close)}")
        say(f"resume as {owner}: {shlex.join(resume[:4])}")
        if dry:
            continue
        def reopen(argv):
            # Run once placed, so a lead with nowhere to go keeps its husk.
            if close:
                ok, _, err = effects.run(*close, env=env)
                if not ok:
                    return None, f"closing its husk: {err.strip()}"
            return effects.run(*argv, env=as_conversation(owner, env))[::2]
        try:
            ok, err = leadpane.run(ledger, resume, reopen, owner, ignore=mine[0]["block"] if close else None,
                                   beside=f.get("parent_pane"))
        except (leadpane.Error, OSError) as exc:
            say(f"failed: no pane to open it beside: {exc}")
            failed += 1
            continue
        if ok is None:
            say(f"failed: {err}")
            failed += 1
            continue
        err = err.strip().splitlines()[-1] if err.strip() else "rex-agents resume failed"
        if ok:
            say("resumed")
        elif any(s in err for s in LOST):
            say(f"failed: conversation lost; recover it from its parent: LEDGER_DIR={shlex.quote(ledger)} cos start --recover {lead}")
            failed += 1
        else:
            say(f"failed: {err}")
            failed += 1
    return failed


def main(argv):
    if any(a not in ("--all", "--dry-run") for a in argv):
        print(USAGE, file=sys.stderr)
        return 2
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
    failed = sum(revive_ledger(ledger, "--dry-run" in argv) for ledger in found)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
