import fcntl
import json
import os
import re
import shlex
import subprocess
import sys
import time
import uuid
from pathlib import Path

PKG = Path(__file__).parent
# Flags that make claude print and exit: no chief runs, so nothing is checked or recorded.
NO_SESSION = {"-p", "--print", "-h", "--help", "-v", "--version"}
# A new chief's Reason session appears seconds after its record: a pane-less record this young counts as live.
STARTING_S = 60


def conversation(args):
    """(the conversation id claude will run as, or None when claude picks it; args, with --session-id added when
    claude would make a new id)."""
    def value(flags):
        for i, a in enumerate(args):
            for f in flags:
                if a.startswith(f + "="):
                    return a.split("=", 1)[1]
                if a == f:
                    nxt = args[i + 1] if i + 1 < len(args) else ""
                    return "" if not nxt or nxt.startswith("-") else nxt
        return None
    given = value(["--session-id"])
    if given:
        return given, args
    resumed = value(["--resume", "-r"])
    if resumed == "" or "--continue" in args or "-c" in args:
        return None, args
    if resumed and "--fork-session" not in args:
        return resumed, args
    new = str(uuid.uuid4())
    return new, [*args, "--session-id", new]


def recorded(ledger):
    """The ledger's chief record, or None when there is none or it is malformed."""
    try:
        rec = json.loads((ledger / "chief.json").read_text())
    except (OSError, ValueError):
        return None
    ok = isinstance(rec, dict) and re.fullmatch(r"claude-code:[^\s:]+", str(rec.get("conv"))) and all(
        isinstance(rec.get(k), (str, type(None))) for k in ("pane", "session", "cwd"))
    return rec if ok else None


def check(ledger, conv):
    """None when a chief may start as conv on ledger, else the refusal. A recorded chief blocks only while Rex runs
    its pane or Reason has its conversation live (cos/bin/deliver.py's where). conv None (--continue or claude's
    picker) is refused: its conversation cannot be recorded."""
    rec = recorded(ledger)
    old = rec["conv"].split(":", 1)[1] if rec else None
    if conv is None:
        return ("cos chief: --continue and a bare --resume are refused: name the conversation, "
                "`cos chief --resume <id>`, so it is recorded as the ledger's chief"
                + (f"; the ledger's chief is {old}" if old else ""))
    if rec is None or conv == old:
        return None
    sys.path.insert(0, str(PKG / "bin"))
    import deliver
    # This pane runs this command, so a chief recorded in it has exited unless Reason still has it live elsewhere.
    pane = None if rec.get("pane") == os.environ.get("REX_BLOCK") else rec.get("pane")
    at, address = deliver.where(rec["conv"], pane)
    cd = f"cd {shlex.quote(rec['cwd']) if rec.get('cwd') else '~'}"
    resume = f"{cd} && cos chief --resume {old}"
    if at == "gone" and not rec.get("pane") and time.time() - (rec.get("started") or 0) < STARTING_S:
        at = "starting"
    if at == "gone":
        print(f"cos chief: {ledger.name}'s last chief {rec['conv']} has exited; `{resume}` reopens it. "
              "Starting a new chief.", file=sys.stderr)
        return None
    where = f"Rex session {rec.get('session') or '(none)'}, pane {rec.get('pane') or '(none)'}"
    if at == "unknown":
        return (f"cos chief: cannot tell whether {ledger.name}'s chief {rec['conv']} is live: Rex or Reason could "
                f"not be read.\n  {where}\n  if it has exited: {resume}\n  `cos help chief` names the override")
    if at == "starting":
        return (f"cos chief: {ledger.name}'s chief {rec['conv']} started under {STARTING_S}s ago and Reason does not "
                f"list it yet: try again in a minute.\n  if it has exited: {resume}")
    return (f"cos chief: {ledger.name} already has a live chief: {rec['conv']}\n"
            f"  Reason: {address or '(no live session; its pane runs)'}\n  {where}\n"
            f"  open it there; reopen it elsewhere with: {cd} && claude --resume {old}\n"
            f"  if it has exited: {resume}")


def launch(args):
    try:
        root = subprocess.run(["git", "rev-parse", "--show-toplevel"], check=True, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout.rstrip("\n")
    except (OSError, subprocess.CalledProcessError):
        root = os.getcwd()
    name = ("cos-" + re.sub(r"[^A-Za-z0-9_-]", "", Path(root).name))[:64]
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    ledger = Path(os.environ.get("LEDGER_DIR") or state / "cos" / name).resolve()
    try:
        ledger.mkdir(parents=True, exist_ok=True)
        if not NO_SESSION & set(args):
            conv, args = conversation(list(args))
            # Held from the check to the exec, which closes it: a second `cos chief` reads this one's record.
            lock = open(ledger / "chief.lock", "w")
            fcntl.flock(lock, fcntl.LOCK_EX)
            refusal = check(ledger, conv)
            if refusal and os.environ.get("COS_CHIEF_FORCE") != "1":
                print(refusal, file=sys.stderr)
                return 1
            # Forced past a live chief, the new one goes unrecorded: the record keeps naming the one that was live.
            if not refusal:
                tmp = ledger / "chief.json.tmp"
                tmp.write_text(json.dumps({"conv": f"claude-code:{conv}", "pane": os.environ.get("REX_BLOCK"),
                                           "session": os.environ.get("REX_SESSION"), "cwd": os.getcwd(),
                                           "started": time.time()}))
                tmp.replace(ledger / "chief.json")
        env = dict(os.environ, LEDGER_DIR=str(ledger), LEDGER_AS=os.environ.get("LEDGER_AS") or "driver",
                   COS_ROLE="chief")
        env.pop("COS_PROFILE", None)
        env.pop("COS_CHIEF_FORCE", None)
        prompt = (PKG / "agents" / "cos.md").read_text().rstrip("\n")
        settings = {"outputStyle": "Concise", "advisorModel": "off"}
        command = ["claude", "--model", "opus", "--name", name, *args, "--settings", json.dumps(settings),
                   "--append-system-prompt", prompt, "--dangerously-skip-permissions"]
        os.execvpe(command[0], command, env)
    except OSError as exc:
        print(f"cos chief: {exc}", file=sys.stderr)
        return 1
