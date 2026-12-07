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
import profiles
from claim import state_root
from identities import OWNER, other_model

USAGE = "usage: cos revive [--all] [--dry-run]"
TEXT = ('Rex halted your pane and cos revive reopened this conversation. Check your worktree, your PR '
        '(cos pr "$LEDGER_AS") and ledger show "$LEDGER_AS", then carry on.')
DIED = "Any command you had running (tests, servers, watchers) died with it."
BOOT_TEXT = ("This machine restarted since your session last ran, and cos revive reopened this conversation. " + DIED
             + ' Check your worktree, your PR (cos pr "$LEDGER_AS") and ledger show "$LEDGER_AS", then carry on.')
LOST = ("No record for worker", "has no conversation ID")  # rex-agents' wording for a lost conversation
LEADING = ("active", "review", "blocked")  # a task whose lead is at work on it


def flags(args):
    """The chief's own launch flags from chief.json (--model, --settings, ...), less the ones that name its
    conversation (-r<id> and -r=<id> too), which a reopen gives as --resume or --fresh, and `--` with what follows it,
    since claude reads no option after it; [] for a record from before cos kept them."""
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        return []
    out, skip = [], False
    for a in args[:args.index("--")] if "--" in args else args:
        if skip and not a.startswith("-"):
            skip = False
        elif a in ("--resume", "-r", "--session-id"):
            skip = True
        elif a not in ("--continue", "-c", "--fork-session") and not a.startswith(("--resume=", "--session-id=", "-r")):
            skip = False
            out.append(a)
    return out


def chief_line(ledger, rec, conv, text, config):
    """The shell line that reopens ledger's chief (rec, its chief.json) as conv, or on a new conversation (cos chief
    --fresh) when conv is None, in its directory, with its own flags and text as its first prompt, on the Claude config
    directory config ("" for the default account): cos restart-stale types it into the chief's pane. The text goes in
    COS_CHIEF_PROMPT, which cos chief gives claude but never records in args, so no later reopen replays it."""
    env = [f"CLAUDE_CONFIG_DIR={config}"] if config else ["-u", "CLAUDE_CONFIG_DIR"]
    return f"cd {shlex.quote(rec.get('cwd') or str(Path.home()))} && " + shlex.join(
        ["env", *env, f"COS_CHIEF_PROMPT={text}", f"LEDGER_DIR={ledger}", "cos", "chief", *flags(rec.get("args")),
         *(["--resume", conv] if conv else ["--fresh"])])


def resume_argv(t, text):
    """The rex-agents resume reopen runs for t's lead, before leadpane places it."""
    return ["rex-agents", "resume", "--name", t.get("lead") or t.get("id"), "--task", text]


def reopen(ledger, t, pane, text, say):
    """Closes the lead's husk pane, if any, and resumes it as its task's owner, placed by leadpane; whether it
    resumed, here or by another reviver since effects.look() saw it gone. A lead whose recorded model is retired is
    not resumed, since its conversation reruns that model: the human is asked for another. Nor is one whose
    rex-agents record runs another model or effort than its task's (the human's pick): cos start --recover relaunches
    it on the task's. Either way its husk pane is closed, since that relaunch refuses a lead rex-agents still lists."""
    env, f, lead = dict(os.environ, LEDGER_DIR=ledger), t.get("fields") or {}, t.get("lead") or t.get("id")
    owner, model, effort, task = f["owner"], f.get("model") or "", f.get("effort") or "", t.get("id")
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
        got, err = effects.resume_placed(ledger, t, resume_argv(t, text), pane, env, deliver.RESUME_S)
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
        text = BOOT_TEXT if conv and restarted(written(conv)[1], booted()) else TEXT
        if not reopen(ledger, t, pane, text, say):
            failed += 1
    return failed


def now():
    return time.time()


def peek(name):
    """The record name under <state root>/.sessions as it stands, {} when there is none, read without its lock: a dry
    run's."""
    try:
        recs = json.loads((Path(state_root()) / ".sessions" / name).read_text())
    except (OSError, ValueError):
        recs = {}
    return recs if isinstance(recs, dict) else {}


@contextmanager
def records(name):
    """(the record name under <state root>/.sessions, and a function that writes it), under its lock; it is written on
    exit too."""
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
    live = effects.live_workers()
    if live is None:
        print("cos revive: rex-agents status --all failed", file=sys.stderr)
        return 1
    failed = sum(revive_ledger(ledger, live, "--dry-run" in argv) for ledger in found)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
