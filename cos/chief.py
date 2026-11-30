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
NO_SESSION = {"-h", "--help", "-v", "--version"}
# Flags that make claude return while its session runs on: the pid cos chief records would not be the chief's.
BACKGROUND = {"--bg", "--background"}


def conversation(args):
    """(the conversation claude resumes or starts as, None when claude picks it; args, with --session-id added
    when claude makes a new conversation)."""
    # claude reads no option after `--`.
    opts = args[:args.index("--")] if "--" in args else args

    def value(flags):
        # claude keeps the last of a repeated option.
        found = None
        for i, a in enumerate(opts):
            for f in flags:
                if a.startswith(f + "=") or (len(f) == 2 and a.startswith(f) and len(a) > 2):
                    found = a[len(f) + (a[len(f)] == "="):]
                elif a == f:
                    nxt = opts[i + 1] if i + 1 < len(opts) else ""
                    found = "" if not nxt or nxt.startswith("-") else nxt
        return found
    given = value(["--session-id"])
    if given:
        return given, args
    resumed = value(["--resume", "-r"])
    if resumed == "" or "--continue" in opts or "-c" in opts:
        return None, args
    if resumed and "--fork-session" not in opts:
        return resumed, args
    new = str(uuid.uuid4())
    return new, ["--session-id", new, *args]


def started(pid):
    """The start time ps prints for pid ('' when no such process), or None when ps cannot be read. exec keeps a
    process's pid and start time, so the pair names one chief and a reused pid does not match. TZ and the locale
    are fixed so every caller prints the same time."""
    try:
        done = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, timeout=10,
                              env=dict(os.environ, TZ="UTC", LC_ALL="C"))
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
    procs = rec.get("procs") if isinstance(rec, dict) else None
    ok = isinstance(procs, list) and procs and all(
        isinstance(p, dict) and isinstance(p.get("pid"), int) and isinstance(p.get("start"), str) for p in procs) \
        and all(isinstance(rec.get(k), (str, type(None)))
                for k in ("conv", "pane", "session", "cwd", "config", "previous"))
    return rec if ok else None


def alive(rec):
    """The record's processes that still run, or None when ps cannot be read."""
    now = [(p, started(p["pid"])) for p in rec["procs"]]
    if any(n is None for _, n in now):
        return None
    return [p for p, n in now if n and n == p["start"]]


def current(rec, procs):
    """(the live chief's conversation, whether Claude Code's own record of its pid named it): that record follows
    /clear; without it, the recorded conversation, which may be a --resume search term."""
    for p in procs:
        config = Path(p.get("config") or rec.get("config") or Path.home() / ".claude")
        try:
            mine = json.loads((config / "sessions" / f"{p['pid']}.json").read_text())
            if isinstance(mine.get("sessionId"), str) and mine["sessionId"]:
                return mine["sessionId"], True
        except (OSError, ValueError, AttributeError):
            continue
    return rec.get("conv"), False


def reason_address(conv):
    if not (conv and re.fullmatch(r"[^\s:]+", conv)):
        return None
    sys.path.insert(0, str(PKG / "bin"))
    import effects
    address = effects.conversation_address(f"claude-code:{conv}", timeout=5)
    return None if address is effects.READ_FAILED else address


def legacy(ledger):
    """The owner text of a chief from cos 0.9.0, which holds chief.lock for its life, or None."""
    if not (ledger / "chief.lock").exists():
        return None
    try:
        with (ledger / "chief.lock").open("a+") as lease:
            try:
                fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                lease.seek(0)
                try:
                    owner = json.loads(lease.read())
                except ValueError:
                    owner = {}
                owner = owner if isinstance(owner, dict) else {}
                # Its token stays out: it was the old chief's credential.
                return ", ".join(f"{k} {owner[k]}" for k in ("pid", "session", "block") if owner.get(k)) \
                    or "(no owner written)"
    except OSError:
        pass
    return None


def write(ledger, rec):
    tmp = ledger / "chief.json.tmp"
    tmp.write_text(json.dumps(rec))
    tmp.replace(ledger / "chief.json")


def check(ledger, conv):
    """(None when a chief may start as conv and be recorded, "join" when it may start as another process of the
    live chief's conversation, "unrecorded" when it may start but the record stays, or the refusal). The recorded
    chief is live while one of its processes runs: the pid cos chief exec'd into, with the start time it had."""
    old = legacy(ledger)
    if old:
        return f"cos chief: {ledger.name} has a chief from cos 0.9.0, which holds chief.lock: {old}"
    rec = recorded(ledger)
    if rec is None:
        return None
    procs = alive(rec)
    home = f"CLAUDE_CONFIG_DIR={shlex.quote(rec['config'])} " if rec.get("config") else ""
    cd = f"cd {shlex.quote(rec['cwd']) if rec.get('cwd') else '~'}"
    reopen = lambda c: f"{cd} && {home}LEDGER_DIR={shlex.quote(str(ledger))} cos chief --resume {shlex.quote(c)}"
    if procs is None:
        print(f"cos chief: warning: cannot read whether {ledger.name}'s chief runs; starting anyway, unrecorded",
              file=sys.stderr)
        return "unrecorded"
    if not procs:
        old = [c for c in (rec.get("conv"), rec.get("previous")) if c]
        print(f"cos chief: {ledger.name}'s last chief has exited; "
              + ("; ".join(f"`{reopen(c)}`" for c in old) + " reopens it" if old else
                 "its conversation was not recorded, `claude --resume` lists it") + ". Starting a new chief.",
              file=sys.stderr)
        return None
    live, native = current(rec, procs)
    if live != rec.get("conv") or procs != rec["procs"]:
        write(ledger, dict(rec, conv=live, procs=procs))
    if native and conv == live:
        return "join"
    first = procs[0] if "pane" in procs[0] else rec
    where = f"launched in Rex session {first.get('session') or '(none)'}, pane {first.get('pane') or '(none)'}"
    pids = ", ".join(str(p["pid"]) for p in procs)
    return (f"cos chief: {ledger.name} already has a live chief: pid {pids}, conversation {live or '(unknown)'}\n"
            f"  Reason: {reason_address(live) or '(not listed)'}\n  {where}\n"
            + (f"  reopen it elsewhere once it exits: {reopen(live)}\n"
               f"  (plain claude: {cd} && {home}claude --resume {shlex.quote(live)})" if live else ""))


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
            if BACKGROUND & set(args):
                print("cos chief: a chief runs in the foreground: --bg and --background are refused", file=sys.stderr)
                return 1
            conv, args = conversation(list(args))
            # Held from the check to the exec, which closes it: a second `cos chief` reads this one's record.
            # Not chief.lock: a cos 0.9.0 chief holds that for its life.
            lock = open(ledger / "chief.json.lock", "w")
            fcntl.flock(lock, fcntl.LOCK_EX)
            verdict = check(ledger, conv)
            if verdict not in (None, "join", "unrecorded"):
                if os.environ.get("COS_CHIEF_FORCE") != "1":
                    print(verdict, file=sys.stderr)
                    return 1
                # Forced past a live chief: its record stays and holds this process too, so the ledger stays
                # held until both exit.
                verdict = "join" if recorded(ledger) else None
            config = os.environ.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
            me = {"pid": os.getpid(), "start": started(os.getpid()) or "", "pane": os.environ.get("REX_BLOCK"),
                  "session": os.environ.get("REX_SESSION"), "config": config}
            if verdict in (None, "join"):
                before = target.read_bytes() if target.exists() else b""
                old = recorded(ledger)
            if verdict == "join":
                # Another process on the live chief's ledger: the chief lives while either runs.
                write(ledger, dict(old, procs=[*old["procs"], me]))
            elif verdict is None:
                # With ps unreadable ("unrecorded") the record stays as it was.
                write(ledger, {
                    "procs": [me], "conv": conv,
                    "previous": old.get("conv") if old and old.get("conv") != conv else None,
                    "pane": me["pane"], "session": me["session"], "cwd": os.getcwd(), "config": config})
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
