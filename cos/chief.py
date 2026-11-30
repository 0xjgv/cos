import fcntl
import json
import os
import re
import shlex
import subprocess
import sys
import uuid
from pathlib import Path

PKG = Path(__file__).parent
# A first argument that makes claude print and exit: no chief runs, so nothing is checked or recorded.
NO_SESSION = {"-p", "--print", "-h", "--help", "-v", "--version"}


def conversation(args):
    """(the conversation claude resumes or starts as, None when claude picks it; args, with --session-id added
    when claude makes a new conversation)."""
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


def started(pid):
    """The start time ps prints for pid ('' when no such process), or None when ps cannot be read. exec keeps a
    process's pid and start time, so the pair names one chief and a reused pid does not match."""
    try:
        done = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    # ps exits 1 with no output for a pid it does not find.
    return done.stdout.strip() if done.returncode == 0 else "" if done.returncode == 1 and not done.stdout else None


def recorded(ledger):
    """The ledger's chief record, or None when there is none or it is malformed."""
    try:
        rec = json.loads((ledger / "chief.json").read_text())
    except (OSError, ValueError):
        return None
    ok = isinstance(rec, dict) and isinstance(rec.get("pid"), int) and isinstance(rec.get("start"), str) and all(
        isinstance(rec.get(k), (str, type(None))) for k in ("conv", "pane", "session", "cwd", "config", "previous"))
    return rec if ok else None


def current(rec):
    """The recorded chief's conversation now: Claude Code's own record of its pid, which /clear changes, else the
    conversation it started as."""
    config = Path(rec.get("config") or Path.home() / ".claude")
    try:
        mine = json.loads((config / "sessions" / f"{rec['pid']}.json").read_text())
        if isinstance(mine.get("sessionId"), str) and mine["sessionId"]:
            return mine["sessionId"]
    except (OSError, ValueError, AttributeError):
        pass
    return rec.get("conv")


def reason_address(conv):
    if not (conv and re.fullmatch(r"[^\s:]+", conv)):
        return None
    sys.path.insert(0, str(PKG / "bin"))
    import effects
    address = effects.conversation_address(f"claude-code:{conv}", timeout=10)
    return None if address is effects.READ_FAILED else address


def check(ledger, conv):
    """(None when a chief may start as conv and be recorded, "unrecorded" when it may start but the live chief's
    record stays, or the refusal). The recorded chief is live while its process runs: the pid cos chief exec'd
    into, with the start time it had."""
    rec = recorded(ledger)
    if rec is None:
        return None
    now = started(rec["pid"])
    cd = f"cd {shlex.quote(rec['cwd']) if rec.get('cwd') else '~'}"
    reopen = lambda c: f"{cd} && LEDGER_DIR={shlex.quote(str(ledger))} cos chief --resume {shlex.quote(c)}"
    if now is None:
        print(f"cos chief: warning: cannot read whether {ledger.name}'s chief (pid {rec['pid']}) runs; "
              "starting anyway", file=sys.stderr)
        return None
    if now != rec["start"]:
        old = [c for c in (rec.get("conv"), rec.get("previous")) if c]
        print(f"cos chief: {ledger.name}'s last chief has exited; "
              + ("; ".join(f"`{reopen(c)}`" for c in old) + " reopens it" if old else
                 "its conversation was not recorded, `claude --resume` lists it") + ". Starting a new chief.",
              file=sys.stderr)
        return None
    live = current(rec)
    if conv and conv in (live, rec.get("conv")):
        return "unrecorded"
    where = f"launched in Rex session {rec.get('session') or '(none)'}, pane {rec.get('pane') or '(none)'}"
    return (f"cos chief: {ledger.name} already has a live chief: pid {rec['pid']}, conversation {live or '(unknown)'}\n"
            f"  Reason: {reason_address(live) or '(not listed)'}\n  {where}\n"
            + (f"  reopen it elsewhere once it exits: {reopen(live)}\n"
               f"  (plain claude: {cd} && claude --resume {shlex.quote(live)})" if live else ""))


def launch(args):
    try:
        root = subprocess.run(["git", "rev-parse", "--show-toplevel"], check=True, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout.rstrip("\n")
    except (OSError, subprocess.CalledProcessError):
        root = os.getcwd()
    name = ("cos-" + re.sub(r"[^A-Za-z0-9_-]", "", Path(root).name))[:64]
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    ledger = Path(os.environ.get("LEDGER_DIR") or state / "cos" / name).resolve()
    target, before = ledger / "chief.json", None
    try:
        ledger.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ, LEDGER_DIR=str(ledger), LEDGER_AS=os.environ.get("LEDGER_AS") or "driver",
                   COS_ROLE="chief")
        env.pop("COS_PROFILE", None)
        env.pop("COS_CHIEF_FORCE", None)
        prompt = (PKG / "agents" / "cos.md").read_text().rstrip("\n")
        if args[:1] and args[0] in NO_SESSION:
            conv = None
        else:
            conv, args = conversation(list(args))
            # Held from the check to the exec, which closes it: a second `cos chief` reads this one's record.
            lock = open(ledger / "chief.lock", "w")
            fcntl.flock(lock, fcntl.LOCK_EX)
            verdict = check(ledger, conv)
            if verdict not in (None, "unrecorded") and os.environ.get("COS_CHIEF_FORCE") != "1":
                print(verdict, file=sys.stderr)
                return 1
            # A live chief keeps its record: one forced past it, or a second process on its conversation, does not.
            if verdict is None:
                before = target.read_bytes() if target.exists() else b""
                old = recorded(ledger)
                tmp = ledger / "chief.json.tmp"
                tmp.write_text(json.dumps({
                    "pid": os.getpid(), "start": started(os.getpid()) or "", "conv": conv,
                    "previous": old.get("conv") if old and old.get("conv") != conv else None, "pane": os.environ.get("REX_BLOCK"),
                    "session": os.environ.get("REX_SESSION"), "cwd": os.getcwd(),
                    "config": os.environ.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")}))
                tmp.replace(target)
        settings = {"outputStyle": "Concise", "advisorModel": "off"}
        command = ["claude", "--model", "opus", "--name", name, *args, "--settings", json.dumps(settings),
                   "--append-system-prompt", prompt, "--dangerously-skip-permissions"]
        os.execvpe(command[0], command, env)
    except OSError as exc:
        if before is not None:
            # The launch failed: the record goes back to the chief it named.
            target.write_bytes(before) if before else target.unlink(missing_ok=True)
        print(f"cos chief: {exc}", file=sys.stderr)
        return 1
