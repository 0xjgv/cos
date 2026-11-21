#!/usr/bin/env python3
"""cos revive: reopen every lead a Rex kill or restart halted, and name each dead chief.

  revive.py [--all] [--dry-run]

Walks $LEDGER_DIR, or with --all every ledger beside it (as `cos board --all`). For each
task that is active, review or blocked and records a conversation as owner:

- a live lead (its owner's rex-agents pane runs a program) is left alone;
- a husk (a pane Rex restored after a restart: it keeps the worker's label but runs a
  fresh login shell, with no status records) is closed, then the lead resumed;
- a lead with no pane is resumed: `rex-agents resume --name <lead>`, as its owner.

A human runs this, so it resumes leads the heartbeat holds as vanished: the human has
checked that Rex is the right server. A lost conversation is reported with the
`cos start --recover` line, not recovered. Solo tasks (cos watch) are skipped. Then each
ledger whose chief lease is free prints the line that reopens its recorded chief.
--dry-run prints the actions and runs none. Exit 1 when any action failed.
Runs under the system python3 (3.9); stdlib only.
"""

import json
import os
import shlex
import sys
from collections import Counter
from pathlib import Path

import heartbeat as hb
from leases import lease_status

USAGE = "usage: cos revive [--all] [--dry-run]"
SHELLS = {"zsh", "bash", "sh", "fish", "dash", "ksh", "tcsh", "csh", "nu", "login"}
TEXT = ('Rex halted your pane and cos revive reopened this conversation. Check your worktree, your PR '
        '(cos pr "$LEDGER_AS") and ledger show "$LEDGER_AS", then carry on.')
LOST = ("No record for worker", "has no conversation ID")  # rex-agents' wording for a lost conversation


def husk(w):
    """True when worker row w's pane runs a bare shell and has no status records (Rex restored
    it, its program gone); False when a program runs; None when the pane cannot be read."""
    where = ("-s", w["session"], "-b", w["block"])
    proc = hb.read_json(lambda d: isinstance(d, dict), "rex", "--autostart=false", "block", "call", *where,
                        "process", timeout=hb.PANE_READ_S)
    records = hb.pane_records(w)
    if proc is None or records is None:
        return None
    name = str((proc.get("foreground") or {}).get("name") or "").lstrip("-")
    return name in SHELLS and not records


def revive_ledger(ledger, live, dry):
    """Act on one ledger's open tasks; the number of failures."""
    env = dict(os.environ, LEDGER_DIR=ledger)
    label = Path(ledger).name
    board = hb.read_board(env)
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
        if f.get("kind") == "solo":
            say("skipped: a cos watch session; rex-agents cannot reopen it")
            continue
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
            close = ["rex", "--autostart=false", "block", "close", "-s", mine[0]["session"], mine[0]["block"]]
            print(f"{label}/{task}: husk: {shlex.join(close)}")
            if not dry:
                ok, _, err = hb.run(*close, env=env)
                if not ok:
                    say(f"failed: closing its husk: {err.strip()}")
                    failed += 1
                    continue
        resume = ["rex-agents", "resume", "--name", lead, "--task", TEXT]
        print(f"{label}/{task}: resume as {owner}: {shlex.join(resume[:4])}")
        if dry:
            continue
        ok, _, err = hb.run(*resume, env=hb.as_conversation(owner, env))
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
    live = hb.live_workers()
    if live is None:
        print("cos revive: rex-agents status --all failed", file=sys.stderr)
        return 1
    failed = sum(revive_ledger(ledger, live, "--dry-run" in argv) for ledger in found)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
