import fcntl
import json
import os
import re
import shlex
import subprocess
import sys
import uuid
from pathlib import Path

from . import memory
from .bin.identities import HARNESSES, REASON_ENV, SESSION_ENV, lstart
from .bin.profiles import ledger_name, state_root
from .bin.terms import chief as chief_terms, digest

PKG = Path(__file__).parent
# The chief runs on Fable at high effort with low verbosity, set per session: --model fable --effort high and the
# Concise output style.
# The events cos's hook reads, passed to the chief per session, PreCompact too. Where the user's own Claude Code
# settings run it too (README's hooks), it runs twice and takes it: a push subscribes once, a wake is owed once, a
# prompt is filed once.
CHIEF_HOOKS = ("SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "Stop", "SessionEnd")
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
                for k in ("conv", "pane", "session", "cwd", "config", "previous", "harness"))
    return rec if ok else None


def harness(rec):
    """The command of the harness rec's chief ran on: claude, or codex or agy in a record an earlier cos wrote."""
    return rec.get("harness") or "claude"


def alive(rec):
    """The record's processes that still run, or None when ps cannot be read."""
    now = [(p, lstart(p["pid"], timeout=10)) for p in rec["procs"]]
    if any(n is None for _, n in now):
        return None
    return [p for p, n in now if n and n == p["start"]]


def current(rec, procs):
    """(the live chief's conversation, each of procs whose Claude Code record of its pid names it): the first such
    record's, which follows /clear; without one, the recorded conversation, which may be a --resume search term, and
    none."""
    named = []
    for p in procs if harness(rec) == "claude" else ():
        config = Path(p.get("config") or rec.get("config") or Path.home() / ".claude")
        try:
            mine = json.loads((config / "sessions" / f"{p['pid']}.json").read_text())
            if isinstance(mine.get("sessionId"), str) and mine["sessionId"]:
                named.append((mine["sessionId"], p))
        except (OSError, ValueError, AttributeError):
            continue
    if not named:
        return rec.get("conv"), []
    return named[0][0], [p for conv, p in named if conv == named[0][0]]


def reason_address(conv, cli):
    """Reason's live address of conv, a conversation of the harness whose command is cli, or None."""
    if not (conv and re.fullmatch(r"[^\s:]+", conv)):
        return None
    sys.path.insert(0, str(PKG / "bin"))
    import effects
    kind = next((k for k, h in HARNESSES.items() if h["cli"] == cli), None)
    if not kind:
        return None
    address = effects.conversation_address(f"{kind}:{conv}", timeout=5)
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


def home(name):
    """The ledger a chief takes in a repo whose ledger is <state>/<name>: that one, unless a chief on another harness
    (Codex or agy, as chief.json's harness names it) recorded it first; then <name>.claude, its own. A ledger is one
    chief's: its inbox, record and board are that chief's alone. A repo's ledger name holds no '.', so <name>.claude
    is no repo's."""
    ledger = (state_root() / name).resolve()
    rec = recorded(ledger)
    first = harness(rec) if rec else "claude"
    if first == "claude":
        return ledger
    print(f"cos chief: {ledger.name} is the {first} chief's ledger; this claude chief keeps its own, "
          f"{ledger.name}.claude", file=sys.stderr)
    return (state_root() / f"{name}.claude").resolve()


def repo_ledger():
    """(the git repo this directory is in, else the directory; its ledger name, cos-<its dir>; the ledger the chief
    takes here: LEDGER_DIR's, else home()'s)."""
    root, name = repo()
    ledger = Path(os.environ["LEDGER_DIR"]).resolve() if os.environ.get("LEDGER_DIR") else home(name)
    return root, name, ledger


def write(ledger, rec):
    tmp = ledger / "chief.json.tmp"
    tmp.write_text(json.dumps(rec))
    tmp.replace(ledger / "chief.json")


def where_runs(rec, procs):
    """Where the live chief runs (its Rex pane and session): its first live process's, else, in a record from before
    cos kept them per process, rec's."""
    return procs[0] if "pane" in procs[0] else rec


def own_config(config):
    """config, or None for the default account's ~/.claude: claude run with CLAUDE_CONFIG_DIR=~/.claude keeps its
    state in ~/.claude/.claude.json, not the default's ~/.claude.json, and loses the user's MCP servers."""
    return config if config and os.path.realpath(config) != os.path.realpath(Path.home() / ".claude") else None


def reopening(ledger, rec):
    """(`cos chief --resume <conv>` in its chief's directory on ledger, a function of the conversation; claude's own
    command that reopens a conversation there, and the one that lists them)."""
    config = own_config(rec.get("config"))
    # The default account unsets one the caller's shell sets: the conversation is only on the account it ran on.
    home = f"CLAUDE_CONFIG_DIR={shlex.quote(config)} " if config else "env -u CLAUDE_CONFIG_DIR "
    cd = f"cd {shlex.quote(rec['cwd']) if rec.get('cwd') else '~'}"
    reopen = lambda c: f"{cd} && {home}LEDGER_DIR={shlex.quote(str(ledger))} cos chief --resume {shlex.quote(c)}"
    return reopen, (f"{cd} && {home}claude --resume", "claude --resume")


def reopens(ledger, rec, convs):
    """How to reopen rec's chief, in words: `cos chief --resume` of each of convs, else claude's command that lists
    its conversations."""
    reopen, plain = reopening(ledger, rec)
    convs = [c for c in convs if c]
    return ("; ".join(f"`{reopen(c)}`" for c in convs) + " reopens it" if convs else
            f"its conversation was not recorded, `{plain[1]}` lists it")


def pinned(rec, args):
    """args, with the --model and --effort rec's args (chief.json, a record cos chief wrote) give first, each the one
    the caller does not give before `--`: a reopen keeps the model and effort its chief ran on, the caller's own win,
    and args reach claude as given. Each takes one value; other recorded flags are not replayed, since a reopen
    cannot tell an option's value from a prompt."""
    saved, opts = rec.get("args"), args[:args.index("--")] if "--" in args else args
    if not isinstance(saved, list) or not all(isinstance(a, str) for a in saved):
        return args
    saved, pins = saved[:saved.index("--")] if "--" in saved else saved, {}
    for i, a in enumerate(saved):
        key, eq, value = a.partition("=")
        value = value if eq else saved[i + 1] if i + 1 < len(saved) else ""
        if key in ("--model", "--effort") and value and not value.startswith("-"):
            pins[key] = value
    return [x for key, value in pins.items() if not any(a == key or a.startswith(key + "=") for a in opts)
            for x in (key, value)] + args


def resumed(ledger, args):
    """args, with `--resume <conv>` first when they name no conversation and the ledger's last chief, a Claude Code
    one, has exited, cleanly or not, on the caller's Claude account. A chief another harness recorded is never resumed:
    its conversation is not claude's. Nor is one on another account: the caller's account decides, so a new
    conversation starts there, and check names the line that resumes the old one on its own."""
    rec = recorded(ledger)
    opts = args[:args.index("--")] if "--" in args else args
    named = ("--resume", "-r", "--session-id", "--continue", "-c", "--fork-session")
    if not rec or harness(rec) != "claude" or not rec.get("conv") \
            or any(a.split("=", 1)[0] in named or a.startswith("-r") for a in opts) or alive(rec) != []:
        return args
    # A Claude Code chief that died before its first turn wrote no transcript: claude cannot resume it.
    config = Path(rec.get("config") or Path.home() / ".claude")
    caller = os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"
    if os.path.realpath(config) != os.path.realpath(caller) or not any(config.glob(f"projects/*/{rec['conv']}.jsonl")):
        return args
    print(f"cos chief: {ledger.name}'s last chief ({rec['conv']}) has exited; resuming it. "
          "`cos chief --fresh` starts a new conversation.", file=sys.stderr)
    return ["--resume", rec["conv"], *args]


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
    if procs is None:
        print(f"cos chief: warning: cannot read whether {ledger.name}'s chief runs; starting anyway, unrecorded",
              file=sys.stderr)
        return "unrecorded"
    if not procs:
        if harness(rec) != "claude":
            print(f"cos chief: {ledger.name}'s last chief, a {harness(rec)} one, has exited; claude cannot reopen it. "
                  "Starting a new chief.", file=sys.stderr)
        # Resuming the recorded chief starts no new one.
        elif not conv or conv != rec.get("conv"):
            print(f"cos chief: {ledger.name}'s last chief, on {own_config(rec.get('config')) or 'the default account'}, "
                  "has exited; "
                  f"{reopens(ledger, rec, (rec.get('conv'), rec.get('previous')))}. Starting a new chief.",
                  file=sys.stderr)
        return None
    live, owners = current(rec, procs)
    if live != rec.get("conv") or procs != rec["procs"]:
        cleared = rec.get("cleared")
        if live != rec.get("conv"):
            # A /clear or /resume its hook has not recorded leaves the conversation cleared, as claim.record_chief
            # records it, owned by the one process whose registry names the new one; none when no one process does,
            # or when a process exited since the record, as the recorded conversation may have been that one's.
            cleared = {"conv": rec["conv"], "pid": owners[0]["pid"], "start": owners[0]["start"]} \
                if len(owners) == 1 and procs == rec["procs"] and isinstance(rec.get("conv"), str) else None
        elif not (isinstance(cleared, dict) and any(
                (p["pid"], p["start"]) == (cleared.get("pid"), cleared.get("start")) for p in procs)):
            cleared = None  # its owner exited: the conversation it left may run elsewhere
        write(ledger, dict(rec, conv=live, procs=procs, cleared=cleared))
    if owners and conv == live:
        return "join"
    reopen, plain = reopening(ledger, rec)
    first = where_runs(rec, procs)
    where = f"launched in Rex session {first.get('session') or '(none)'}, pane {first.get('pane') or '(none)'}"
    pids = ", ".join(str(p["pid"]) for p in procs)
    return (f"cos chief: {ledger.name} already has a live chief: pid {pids}, conversation {live or '(unknown)'}\n"
            f"  Reason: {reason_address(live, harness(rec)) or '(not listed)'}\n  {where}\n"
            + (f"  reopen it elsewhere once it exits: {reopen(live)}\n"
               f"  (plain claude: {plain[0]} {shlex.quote(live)})" if live and harness(rec) == "claude" else ""))


def open_asker(ledger, block, config):
    """`cos asker` beside the chief's Rex pane block on config, the chief's Claude Code config (None: the default
    account), unless the ledger's asker runs there; one that runs on another account is moved to it (README's The
    asker): asker.open_pane's (its block, how). Raises RuntimeError naming the line that starts it by hand when Rex
    cannot do it."""
    sys.path.insert(0, str(PKG / "bin"))
    import asker
    old = (asker.recorded(ledger) or {}).get("config")
    name = lambda c: c or "the default account"
    try:
        got, how = asker.open_pane(str(ledger), block, os.getcwd(), config)
    except Exception as exc:  # the line that starts it by hand, on the chief's account
        raise RuntimeError(f"{exc}; `cd {shlex.quote(os.getcwd())} && {shlex.join(asker.command(str(ledger), config))}`"
                           " starts it") from exc
    if how == "moved":
        print(f"cos chief: moved {ledger.name}'s asker from {name(old)} to {name(config)}", file=sys.stderr)
    elif how == "recording":
        print(f"cos chief: {ledger.name}'s asker on {name(old)} may be recording an answer, so it stays there; once "
              f"it is done, exit that asker (`/exit` in its session) and run `cd {shlex.quote(os.getcwd())} && "
              f"{shlex.join(asker.command(str(ledger), config))}` in a Rex pane on the chief's right", file=sys.stderr)
    return got, how


def repo():
    """(the repo's root, git's top level of the cwd or else the cwd; its ledger name, cos-<repo dir>)."""
    try:
        root = subprocess.run(["git", "rev-parse", "--show-toplevel"], check=True, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout.rstrip("\n")
    except (OSError, subprocess.CalledProcessError):
        root = os.getcwd()
    return root, ledger_name(root)


def launch(args):
    opts = args[:args.index("--")] if "--" in args else args
    if any(a == "--harness" or a.startswith("--harness=") for a in opts):
        print("cos chief: a chief runs on Claude Code only: --harness is refused", file=sys.stderr)
        return 2
    if "--no-side" in opts:
        print("cos chief: the chief opens no side pane: --no-side is refused", file=sys.stderr)
        return 2
    args = list(args)
    # cos chief's own flag, never passed to claude.
    own = {a for a in (args[:args.index("--")] if "--" in args else args) if a == "--fresh"}
    for a in own:
        args.remove(a)
    root, name, ledger = repo_ledger()
    target, before = ledger / "chief.json", None
    try:
        ledger.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ, LEDGER_DIR=str(ledger), LEDGER_AS=os.environ.get("LEDGER_AS") or "driver",
                   COS_ROLE="chief")
        env.pop("COS_PROFILE", None)
        env.pop("COS_CHIEF_FORCE", None)
        env.pop("COS_TERMS", None)
        # A reopen's first prompt (revive.chief_line), given to claude last and never recorded in args, so the next
        # reopen does not replay it.
        first_prompt = env.pop("COS_CHIEF_PROMPT", None)
        # The terms, after Claude Code's preface, which says how it does what they name.
        prompt = chief_terms("claude-code")
        # Every chief of the repo shares one memory folder, which Claude Code reads as its own memory.
        try:
            memory_dir = memory.folder(root)
        except OSError as exc:
            memory_dir = None
            print(f"cos chief: warning: no shared memory folder: {exc}", file=sys.stderr)
        if args[:1] and args[0] in NO_SESSION:
            conv = None
        else:
            if BACKGROUND & set(args[:args.index("--")] if "--" in args else args):
                print("cos chief: a chief runs in the foreground: --bg and --background are refused", file=sys.stderr)
                return 1
            # Held from the check to the exec, which closes it: a second `cos chief` reads this one's record.
            # Not chief.lock: a cos 0.9.0 chief holds that for its life.
            lock = open(ledger / "chief.json.lock", "w")
            fcntl.flock(lock, fcntl.LOCK_EX)
            args = args if "--fresh" in own else resumed(ledger, args)
            conv, args = conversation(args)
            rec = recorded(ledger)
            if rec and harness(rec) != "claude" and conv and conv == rec.get("conv"):
                print(f"cos chief: {conv} is the {harness(rec)} chief's conversation, which claude cannot resume: "
                      "--resume is refused", file=sys.stderr)
                return 2
            verdict = check(ledger, conv)
            # A resume of the recorded chief's conversation, which check may have just repaired, or another process
            # of the live one keeps its model and effort; a new conversation, --fresh or --session-id, keeps none.
            rec = recorded(ledger)
            opts = args[:args.index("--")] if "--" in args else args
            new = "--fresh" in own or any(a == "--session-id" or a.startswith("--session-id=") for a in opts)
            if not new and rec and harness(rec) == "claude" and conv and (conv == rec.get("conv") or verdict == "join"):
                args = pinned(rec, args)
            if verdict not in (None, "join", "unrecorded"):
                if os.environ.get("COS_CHIEF_FORCE") != "1":
                    print(verdict, file=sys.stderr)
                    return 1
                # Forced past a live chief: its record stays and holds this process too, so the ledger stays
                # held until both exit.
                verdict = "join" if recorded(ledger) else None
            config = own_config(env.get("CLAUDE_CONFIG_DIR"))
            me = {"pid": os.getpid(), "start": lstart(os.getpid(), timeout=10) or "", "pane": os.environ.get("REX_BLOCK"),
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
                    "previous": old.get("conv") if old and harness(old) == "claude" and old.get("conv") != conv
                    else None,
                    "pane": me["pane"], "session": me["session"], "cwd": os.getcwd(), "config": config,
                    # Its own flags, which a reopen (revive.chief_line) passes again; its model and effort, which
                    # any reopen of its conversation keeps (pinned).
                    "args": args})
            if os.environ.get("REX_BLOCK"):
                try:
                    open_asker(ledger, os.environ["REX_BLOCK"], config)
                except Exception as exc:  # nothing about the pane may stop a chief: `cos asker` starts it by hand
                    print(f"cos chief: warning: no asker pane: {exc}", file=sys.stderr)
        # A harness hands its tool shells what it inherited: another session's id there would name the wrong caller.
        env = {k: v for k, v in env.items() if k not in (*SESSION_ENV, *REASON_ENV)}
        env.update(LEDGER_DIR=str(ledger), LEDGER_AS=os.environ.get("LEDGER_AS") or "driver", COS_ROLE="chief")
        # `|| true` on every hook cos passes: a cos too old for --harness exits 2, which Claude Code reads as a
        # PreToolUse refusal of every shell command; the guard fails open instead.
        hook = {"type": "command", "command": "cos claim-hook --harness claude-code || true"}
        settings = {"outputStyle": "Concise", "advisorModel": "off",
                    **({"autoMemoryDirectory": str(memory_dir)} if memory_dir else {}),
                    "hooks": {e: [{"matcher": "Bash", "hooks": [hook]} if e.endswith("ToolUse") else {"hooks": [hook]}]
                              for e in CHIEF_HOOKS}}
        # /restart and /compact replay the terms passed here: cos terms --hook points the chief at the installed
        # cos's when they differ from these, whose digest is COS_TERMS.
        settings["hooks"]["SessionStart"].append(
            {"hooks": [{"type": "command", "command": "cos terms --hook || true", "timeout": 30}]})
        settings["hooks"]["SessionStart"].append(
            {"hooks": [{"type": "command", "command": "ledger _hook session-start --channel-only || true"}]})
        # Claude Code takes a PreCompact hook's stdout as instructions for the summary: cos's keeps ids, drops payloads.
        settings["hooks"]["PreCompact"] = [{"hooks": [hook]}]
        env["COS_TERMS"] = digest(prompt)
        # No dialog of its own: one would hold its turn, and every lead waiting on it, until the human answers. The
        # = form, since the flag takes a list that would swallow the words after it. cos's options go before the
        # caller's `--`, after which claude reads none.
        end = args.index("--") if "--" in args else len(args)
        command = ["claude", "--model", "fable", "--effort", "high", "--name", name, *args[:end], "--settings",
                   json.dumps(settings), "--append-system-prompt", prompt, "--dangerously-skip-permissions",
                   "--disallowedTools=AskUserQuestion", *args[end:], *([first_prompt] if first_prompt else [])]
        os.execvpe(command[0], command, env)
    except OSError as exc:
        if before is not None:
            # The launch failed: the record goes back to the chief it named.
            target.write_bytes(before) if before else target.unlink(missing_ok=True)
        print(f"cos chief: {exc}", file=sys.stderr)
        return 1
