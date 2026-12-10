#!/usr/bin/env python3
"""cos asker [--wait]: the ledger's asker, the Claude Code session that puts the human's decisions to them as
question dialogs (AskUserQuestion), one at a time, so the chief never waits on the human.

  cos asker           start it on the ledger LEDGER_DIR names (`cos chief` opens it in a Rex pane beside the chief)
  cos asker --wait    inside the asker: wait for a decision it has not asked, and print its question

`cos asker` records itself in <ledger>/asker.json (its pid and start time, its conversation, Rex pane, cwd and Claude
Code config, None for the default account), then becomes `claude --remote-control "<ledger> decisions"` on Haiku, so
each dialog also reaches the human's phone. It refuses while the asker it records runs. Its prompt (agents/asker.md)
loops: run `cos asker --wait` in the background, ask exactly the question it prints, then wait again. cos claim-hook,
its PreToolUse and PostToolUse hook on AskUserQuestion, lets a question through only as cos asker --wait gave it and
records the human's answers.

`cos asker --wait` blocks until the ledger holds a decision for the human (review_queue.waiting) whose question this
conversation has not asked (claim.asks), prints it as a JSON list of one question and exits 0. It stats the ledger's
events.jsonl every TICK_S and reads the queue again when it changed, and every READ_S for the ready PRs wakes.db
holds. No model turn while it waits.

Runs under the system python3 (3.9); stdlib only.
"""
import fcntl
import json
import os
import signal
import sys
import time
import uuid
from pathlib import Path

import claim
import leadpane
import profiles
import review_queue
from identities import REASON_ENV, SESSION_ENV, lstart, same

USAGE = "usage: cos asker [--wait]"
PREFIX = "cos-asker:"
RATIO = "33"  # of the chief's pane: the asker takes a third of it, on its right
TICK_S = 2
READ_S = 60  # a PR turned ready waits at most this long for its question
STOP_S = 10  # an asker moved to another account gets this long to exit on SIGTERM, then SIGKILL
PROMPT = Path(__file__).resolve().parent.parent / "agents" / "asker.md"
# cos claim-hook on AskUserQuestion clears and records the human's answers (a merge's gh calls take minutes, and a
# hook killed between a merge and its record loses the record), and on Bash refuses a merge, as in every cos session.
HOOK = {"type": "command", "command": "cos claim-hook --harness claude-code || true", "timeout": 900}
# With LEAN's settings files skipped, SETTINGS skips --dangerously-skip-permissions' start-up prompt itself, keeps the
# phone's push for a waiting dialog, and keeps out of its context the advisor tool, the memory of the directory it runs
# in, and the chart tool of the one built-in plugin that adds a tool (Claude Code 2.1.337), which no settings source
# turns off. disableAgentView keeps the asker from moving to the background on ← at its prompt or /background: the
# background copy is not the process asker.json records, so cos claim-hook would refuse its every dialog.
SETTINGS = {"hooks": {"PreToolUse": [{"matcher": "Bash|AskUserQuestion", "hooks": [HOOK]}],
                      "PostToolUse": [{"matcher": "AskUserQuestion", "hooks": [HOOK]}]},
            "skipDangerousModePermissionPrompt": True, "agentPushNotifEnabled": True, "advisorModel": "off",
            "autoMemoryEnabled": False, "enabledPlugins": {"cc-plugin-easel@builtin": False},
            "disableAgentView": True}
# Every model call carries only what the loop uses: its prompt in place of Claude Code's (launch), of the built-in
# tools Bash and AskUserQuestion (no Skill tool, so no skill list), no MCP server, and no user, project or local
# settings file (their plugins, hooks and output style).
# Not --bare, which skips the hooks in SETTINGS; not --disable-slash-commands, which saves no token and disables /clear.
LEAN = ["--tools", "Bash,AskUserQuestion", "--strict-mcp-config", "--setting-sources", ""]


def label(ledger):
    return PREFIX + Path(ledger).name


def recorded(ledger):
    """<ledger>/asker.json, or None when there is none or it is malformed."""
    try:
        rec = json.loads((Path(ledger) / "asker.json").read_text())
    except (OSError, ValueError):
        return None
    procs = rec.get("procs") if isinstance(rec, dict) else None
    ok = isinstance(procs, list) and all(
        isinstance(p, dict) and isinstance(p.get("pid"), int) and isinstance(p.get("start"), str) for p in procs)
    return rec if ok else None


def live(rec):
    """The processes of rec (recorded's) that still run, or None when ps cannot be read: a pid counts only with the
    start time it had when recorded, so a reused pid does not."""
    now = [(p, lstart(p["pid"], timeout=10)) for p in (rec or {}).get("procs", [])]
    if any(n is None for _, n in now):
        return None
    return [p for p, n in now if n and n == p["start"]]


def command(ledger, config):
    """`cos asker` on ledger, this process's state root and config, its Claude Code config, none of which a Rex pane's
    login shell would set (config None: the default account, so one that shell sets is unset). The state root holds
    the cos verify records the asker's queue reads, so it reads the ones its opener's does."""
    env = [f"CLAUDE_CONFIG_DIR={config}"] if config else ["-u", "CLAUDE_CONFIG_DIR"]
    return ["env", *env, f"COS_STATE={profiles.state_root()}", f"LEDGER_DIR={ledger}", "cos", "asker"]


def account(config):
    """config as one account: None for the default (unset, or ~/.claude, as the chief records it), else its real
    path; a config that is no string, from a damaged record, is no account (False)."""
    if config is not None and not isinstance(config, str):
        return False
    real, default = os.path.realpath(config) if config else None, Path.home() / ".claude"
    return None if real is None or real == os.path.realpath(default) or same(real, default) else real


def one_account(a, b):
    """Whether a and b, each account()'s, are one account: the default twice, or one folder however each spells it."""
    return a == b or isinstance(a, str) and isinstance(b, str) and same(a, b)


def recording(ledger, rec):
    """Whether the recorded asker's hook may be recording an answer now (claim.asks' answering): a merge's record,
    which a stop would lose. A state that exists but cannot be read counts as recording."""
    try:
        state = json.loads(claim.asks_path(ledger, f"claude-code:{rec.get('conv')}").read_text())
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        return True
    return not isinstance(state, dict) or bool(state.get("answering"))


def stop(ledger, rec, procs, keep):
    """Ends the asker rec records: SIGTERM to procs (live's), SIGKILL to any that still runs STOP_S later, each signal
    only to a pid ps shows with its recorded start time, then closes its recorded Rex pane, unless it is keep, the
    chief's, unless asker.json names another asker by then. Raises leadpane.Error when one still runs, ps cannot say,
    or that other asker runs or cannot be read."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for p in procs:
            now = lstart(p["pid"], timeout=10)
            if now is None:
                raise leadpane.Error(f"cannot read whether pid {p['pid']} of the asker on another account runs (ps "
                                     f"failed): its stop halted at {signal.Signals(sig).name}")
            if now == p["start"]:
                try:
                    os.kill(p["pid"], sig)
                except ProcessLookupError:
                    pass
        deadline = time.monotonic() + STOP_S
        while procs and time.monotonic() < deadline:
            time.sleep(0.2)
            procs = [p for p in procs if lstart(p["pid"], timeout=10) in (None, p["start"])]
        if not procs:
            break
    else:
        raise leadpane.Error(f"the asker on another account still runs (pid {', '.join(str(p['pid']) for p in procs)})")
    now = recorded(ledger)
    if now is None or now["procs"] != rec["procs"]:
        # Another `cos asker` wrote the record meanwhile: its pane is its own, and its process, while it runs, holds
        # the ledger.
        if now is not None and live(now) == []:
            return
        raise leadpane.Error("another asker started while cos stopped the one on another account, or cos cannot read "
                             "whether it runs; it is left as it is")
    pane = rec.get("pane")
    if pane and pane != keep:
        try:
            leadpane.rex("block", "close", "-s", pane, pane, parse=False)
        except leadpane.Error:
            pass


def open_pane(ledger, block, cwd, config):
    """(the asker's block, opened | reused | replaced | moved) on the right of block, the chief's pane, a third of it,
    running command() on config, the chief's Claude Code config (None: the default account), in cwd, where Claude
    Code already trusts the folder (leadpane.beside). A recorded asker that runs on another account is stopped first
    (moved); (None, "running") while it runs on config's, or on an account asker.json does not record; (None,
    "recording") while one on another account records an answer. Raises leadpane.Error when Rex cannot do it, or the
    asker it stops still runs."""
    rec = recorded(ledger) or {}
    procs = live(rec)
    theirs = account(rec.get("config", False))
    moved = bool(procs) and theirs is not False and not one_account(theirs, account(config))
    if procs and not moved:
        return None, "running"
    if moved:
        if recording(ledger, rec):
            return None, "recording"
        stop(ledger, rec, procs, block)
    got, how = leadpane.beside(block, label(ledger), command(ledger, config), "--split=right", "--ratio", RATIO,
                               "--cwd", cwd)
    return got, "moved" if moved and how != "reused" else how


def launch(ledger):
    def refuse(why):
        print(f"cos asker: {why}", file=sys.stderr)
        return 1
    # Held from the check to the exec, which closes it: a second `cos asker` reads this one's record.
    lock = open(ledger / "asker.json.lock", "w")
    fcntl.flock(lock, fcntl.LOCK_EX)
    rec = recorded(ledger)
    procs = live(rec)
    if procs is None:
        return refuse(f"cannot read whether {ledger.name}'s asker runs (ps failed): run it again once `ps` works")
    if procs:
        return refuse(f"{ledger.name} already has a live asker: pid {', '.join(str(p['pid']) for p in procs)}, "
                      f"conversation {rec.get('conv') or '(unknown)'}, "
                      + (f"Rex pane {rec['pane']}" if rec.get("pane") else f"outside Rex, in {rec.get('cwd') or '?'}"))
    start = lstart(os.getpid(), timeout=10)
    if not start:  # a record with no start time names no process live() matches: a second asker would start
        return refuse("cannot read this process's start time (ps failed): run it again once `ps` works")
    conv, record = str(uuid.uuid4()), ledger / "asker.json"
    before = record.read_bytes() if record.exists() else b""
    tmp = record.with_name("asker.json.tmp")
    tmp.write_text(json.dumps({"procs": [{"pid": os.getpid(), "start": start}],
                               "conv": conv, "pane": os.environ.get("REX_BLOCK") or None, "cwd": os.getcwd(),
                               "config": os.environ.get("CLAUDE_CONFIG_DIR") or None}))
    tmp.replace(record)
    # A harness hands its tool shells what it inherited: another session's id there would name the wrong caller.
    env = {k: v for k, v in os.environ.items() if k not in (*SESSION_ENV, *REASON_ENV, "COS_PROFILE", "COS_TERMS")}
    env.update(LEDGER_DIR=str(ledger), LEDGER_AS="driver", COS_ROLE="asker")
    command = ["claude", "--session-id", conv, "--model", "haiku", "--remote-control", f"{ledger.name} decisions",
               *LEAN, "--settings", json.dumps(SETTINGS), "--system-prompt", PROMPT.read_text(),
               "--dangerously-skip-permissions", "Start the loop."]
    try:
        os.execvpe(command[0], command, env)
    except OSError as exc:
        # The launch failed: the record goes back to the asker it named.
        record.write_bytes(before) if before else record.unlink(missing_ok=True)
        return refuse(str(exc))


def unasked(ledger, conv, objects):
    """The questions of the ledger's waiting decisions that conv has not asked, in queue order, by the wakes
    docs given (review_queue.wake_docs); conv's asked keeps those that still wait (claim.still_asked). A ledger read
    that failed hands none and keeps every one asked."""
    waits = review_queue.waiting(ledger, objects)
    if waits is None:
        return []
    live = [q for i in waits for q in review_queue.questions([i])]
    with claim.asks(ledger, conv) as state:
        state["asked"] = claim.still_asked(state["asked"], live, objects)
    return [q for q in live if q not in state["asked"]]


def wait(ledger, conv):
    events, seen, objects, read_at = Path(ledger) / "events.jsonl", None, None, float("-inf")
    while True:
        try:
            stat = events.stat()
            stamp = (stat.st_mtime_ns, stat.st_size)
        except OSError:
            stamp = None
        stale = time.monotonic() - read_at >= READ_S
        if stamp != seen or stale:
            if stale:
                objects, read_at = review_queue.wake_docs(), time.monotonic()
            seen = stamp
            fresh = unasked(ledger, conv, objects)
            if fresh:
                print(json.dumps(fresh[:1]))
                return 0
        time.sleep(TICK_S)


def main(argv):
    if argv not in ([], ["--wait"]):
        print(USAGE, file=sys.stderr)
        return 2
    ledger = Path(os.environ.get("LEDGER_DIR") or "/nonexistent")
    if not ledger.is_dir():
        print("cos asker: LEDGER_DIR names no ledger; `cos chief` opens the asker beside its chief", file=sys.stderr)
        return 2
    if not argv:
        return launch(ledger.resolve())
    session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session:
        print("cos asker: --wait runs in the asker's own session (no CLAUDE_CODE_SESSION_ID)", file=sys.stderr)
        return 2
    return wait(str(ledger), f"claude-code:{session}")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
