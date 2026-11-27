#!/usr/bin/env python3

import json
import os
import shlex
import sys
from collections import Counter
from pathlib import Path

import effects
import heartbeat as hb
import leadpane
from identities import as_conversation
from leases import lease_status

USAGE = "usage: cos revive [--all] [--dry-run]"
SHELLS = {"zsh", "bash", "sh", "fish", "dash", "ksh", "tcsh", "csh", "nu", "login"}
TEXT = ('Rex halted your pane and cos revive reopened this conversation. Check your worktree, your PR '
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
    return name in SHELLS and not records


def revive_ledger(ledger, live, dry):
    env = dict(os.environ, LEDGER_DIR=ledger)
    label = Path(ledger).name
    board = effects.read_board(env)
    if board is None:
        print(f"{label}: ledger read failed")
        return 1
    failed = 0
    repos = Counter()
    for t in board["tasks"]:
        task, lead, f = t.get("id"), t.get("lead") or t.get("id"), t.get("fields") or {}
        if f.get("repo"):
            repos[f["repo"]] += 1
        if t.get("state") not in ("active", "review", "blocked"):
            continue
        say = lambda msg: print(f"{label}/{task}: {msg}")
        owner = f.get("owner") or ""
        h = hb.owner_hash(owner)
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
            ok, err = leadpane.run(ledger, resume, reopen, owner, ignore=mine[0]["block"] if close else None)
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
            say(f"failed: conversation lost; from its chief run: LEDGER_DIR={shlex.quote(ledger)} cos start --recover {lead}")
            failed += 1
        else:
            say(f"failed: {err}")
            failed += 1
    held, _ = lease_status(Path(ledger) / "chief.lock")
    try:
        rec = json.loads((Path(ledger) / "chief-address.json").read_text())
    except (OSError, ValueError):
        rec = {}
    conv = rec.get("session_id") if isinstance(rec, dict) else None
    if not held and conv:
        # shortcut: the chief's cwd is not recorded, so the repo most tasks name stands in for it;
        # record the cwd in chief-address.json if chiefs run elsewhere.
        cd = f"cd {shlex.quote(repos.most_common(1)[0][0])} && " if repos else ""
        print(f"{label}: chief: {cd}LEDGER_DIR={shlex.quote(ledger)} cos chief --resume {conv}")
    return failed


def main(argv):
    if any(a not in ("--all", "--dry-run") for a in argv):
        print(USAGE, file=sys.stderr)
        return 2
    if "--all" in argv:
        root, found = hb.ledgers()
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
