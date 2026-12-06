import fcntl
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from . import memory
from .bin.identities import HARNESSES, REASON_ENV, SESSION_ENV, lstart, recorded_proc
from .bin.profiles import ledger_name, state_root
from .bin.terms import chief as chief_terms, digest

PKG = Path(__file__).parent
# `cos chief --harness <cli>`: the harness's kind, by its command.
KINDS = {h["cli"]: kind for kind, h in HARNESSES.items()}
# Each chief runs at its harness's highest effort with low verbosity, set per session: claude's --effort and the
# Concise output style, Codex's model_reasoning_effort and model_verbosity, agy's model and its verbosity setting.
CODEX_MODEL = "gpt-6.2-astra"
CODEX_CONFIG = {"model_reasoning_effort": "xhigh", "model_verbosity": "low"}
# The events cos's hook reads, passed to every chief per session (a Claude Code chief's PreCompact too). Where the
# user's own Claude Code settings run it too (README's hooks), it runs twice and takes it: a push subscribes once, a
# wake is owed once, a prompt is filed once.
CHIEF_HOOKS = ("SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "Stop", "SessionEnd")
# The variables a Codex chief's tool shells get beside the core ones, which the user's shell_environment_policy may
# keep to: the ledger, the role, the Rex pane and cos's own settings.
CODEX_SHELL_ENV = ("LEDGER_", "COS_", "REX_")
AGY_MODEL = "gemini-4-neon-xhigh"
AGY_AGENT = "cos-chief"
# What agx gets from the user's global agy settings.json beside its model, set per session so the chief does not
# depend on that file.
AGY_SETTINGS = {"verbosity": "low"}
# Reason registers an agy session only at a turn (its SessionStart hook does not fire on a resume), so a resumed
# chief would stay off Reason, and its mail unrung, until the human's next prompt: it opens with this one.
AGY_RESUMED = "cos: this chief resumed; read the mail Reason hands you and your ledger inbox."
PROMPTING = ("-i", "--prompt-interactive", "-p", "--print", "--prompt")
# agy runs a custom agent's body as its system prompt, from a .agents folder it is given with --add-dir; the
# frontmatter names the full toolset, since an agent without `tools` gets a read-only few.
AGY_FRONTMATTER = f"""---
name: {AGY_AGENT}
description: The chief of staff for one cos ledger.
mainAgent: true
subagent: false
tools: [read_file, edit_file, write_file, run_command, manage_task, search_web]
---

"""
# A first argument that makes claude print and exit: no chief runs, so nothing is checked or recorded.
NO_SESSION = {"-h", "--help", "-v", "--version"}
# Flags that make claude return while its session runs on: the pid cos chief records would not be the chief's.
BACKGROUND = {"--bg", "--background"}


def conversation(args, harness="claude"):
    """(the conversation claude resumes or starts as, None when claude picks it; args, with --session-id added
    when claude makes a new conversation). agy and Codex take no conversation id for a new one: its SessionStart
    hook records it (cos claim-hook)."""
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
    if harness == "agy":
        return value(["--conversation", "--resume", "-r"]) or None, args
    if harness == "codex":
        return value(["--resume"]) or None, args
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


def alive(rec):
    """The record's processes that may still run, or None when ps cannot be read: each ps reads with its recorded start,
    and each running that the record holds with no start (recorded_proc's unresolved), which no check prunes as ended;
    one ps reads gone, or under another start, is not."""
    now = [(p, recorded_proc(p["pid"], p["start"], timeout=10)) for p in rec["procs"]]
    if any(n is None for _, n in now):
        return None
    return [p for p, n in now if n != "gone"]


def current(rec, procs):
    """(the live chief's conversation, whether Claude Code's own record of its pid named it): that record follows
    /clear; without it, the recorded conversation, which may be a --resume search term."""
    for p in procs if rec.get("harness", "claude") == "claude" else ():
        config = Path(p.get("config") or rec.get("config") or Path.home() / ".claude")
        try:
            mine = json.loads((config / "sessions" / f"{p['pid']}.json").read_text())
            if isinstance(mine.get("sessionId"), str) and mine["sessionId"]:
                return mine["sessionId"], True
        except (OSError, ValueError, AttributeError):
            continue
    return rec.get("conv"), False


def reason_address(conv, harness):
    if not (conv and re.fullmatch(r"[^\s:]+", conv)):
        return None
    sys.path.insert(0, str(PKG / "bin"))
    import effects
    address = effects.conversation_address(f"{KINDS.get(harness or 'claude', 'claude-code')}:{conv}", timeout=5)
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


def home(name, harness):
    """The ledger a chief on harness takes in a repo whose ledger is <state>/<name>: that one, unless a chief on
    another harness recorded it first; then <name>.<harness>, its own. A ledger is one chief's: its inbox, record
    and board are that chief's alone. A repo's ledger name holds no '.', so <name>.<harness> is no repo's. A ledger
    with no record this build reads (none yet, a cos 0.9 chief.json or chief.lock) is a Claude chief's: only a
    Claude chief ran before cos recorded the harness."""
    ledger = (state_root() / name).resolve()
    rec = recorded(ledger)
    used = any((ledger / f).exists() for f in ("events.jsonl", "chief.json", "chief.lock"))
    first = (rec.get("harness") or "claude") if rec else "claude" if used else harness
    if first == harness:
        return ledger
    print(f"cos chief: {ledger.name} is the {first} chief's ledger; this {harness} chief keeps its own, "
          f"{ledger.name}.{harness}", file=sys.stderr)
    return (state_root() / f"{name}.{harness}").resolve()


def repo_ledger(harness):
    """(the git repo this directory is in, else the directory; its ledger name, cos-<its dir>; the ledger a chief on
    harness takes here: LEDGER_DIR's, else home()'s)."""
    root, name = repo()
    ledger = Path(os.environ["LEDGER_DIR"]).resolve() if os.environ.get("LEDGER_DIR") else home(name, harness)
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
    """(rec's harness; `cos chief --resume <conv>` in its chief's directory on ledger, a function of the conversation;
    the harness's own command that reopens a conversation there, and the one that lists them)."""
    harness = rec.get("harness") if rec.get("harness") in KINDS else "claude"
    config = own_config(rec.get("config")) if harness == "claude" else None
    home = f"CLAUDE_CONFIG_DIR={shlex.quote(config)} " if config else ""
    cd = f"cd {shlex.quote(rec['cwd']) if rec.get('cwd') else '~'}"
    reopen = lambda c: (f"{cd} && {home}LEDGER_DIR={shlex.quote(str(ledger))} cos chief "
                        f"{'' if harness == 'claude' else f'--harness {harness} '}--resume {shlex.quote(c)}")
    plain = {"claude": (f"{home}claude --resume", "claude --resume"), "codex": ("codex resume", "codex resume"),
             "agy": ("agy --conversation", "agy conversations list")}[harness]
    return harness, reopen, (f"{cd} && {plain[0]}", plain[1])


def reopens(ledger, rec, convs):
    """How to reopen rec's chief, in words: `cos chief --resume` of each of convs, else the harness's command that
    lists its conversations."""
    _, reopen, plain = reopening(ledger, rec)
    convs = [c for c in convs if c]
    return ("; ".join(f"`{reopen(c)}`" for c in convs) + " reopens it" if convs else
            f"its conversation was not recorded, `{plain[1]}` lists it")


def resumed(ledger, harness, args):
    """(args, with `--resume <conv>` first when they name no conversation and the ledger's last chief on this harness
    has exited, cleanly or not; the Claude config directory it resumes on when that is not the caller's, "" for the
    default, else None). An agy chief starts anew."""
    rec = recorded(ledger)
    opts = args[:args.index("--")] if "--" in args else args
    named = ("--resume", "-r", "--session-id", "--continue", "-c", "--fork-session") if harness == "claude" else \
        ("--resume",)
    if harness == "agy" or not rec or (rec.get("harness") or "claude") != harness or not rec.get("conv") \
            or any(a.split("=", 1)[0] in named or harness == "claude" and a.startswith("-r") for a in opts) \
            or alive(rec) != []:
        return args, None
    # A Claude Code chief that died before its first turn wrote no transcript: claude cannot resume it.
    config = Path(rec.get("config") or Path.home() / ".claude")
    if harness == "claude" and not any(config.glob(f"projects/*/{rec['conv']}.jsonl")):
        return args, None
    account = None
    if harness == "claude" and os.path.realpath(config) != os.path.realpath(
            os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"):
        # It resumes on the account that holds its transcript; the default runs with no CLAUDE_CONFIG_DIR, as a
        # chief started there did.
        account = "" if os.path.realpath(config) == os.path.realpath(Path.home() / ".claude") else str(config)
    print(f"cos chief: {ledger.name}'s last chief ({rec['conv']}) has exited; resuming it"
          f"{'' if account is None else f' on its Claude account {config}'}. "
          "`cos chief --fresh` starts a new conversation.", file=sys.stderr)
    return ["--resume", rec["conv"], *args], account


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
        # Resuming the recorded chief starts no new one.
        if not conv or conv != rec.get("conv"):
            print(f"cos chief: {ledger.name}'s last chief has exited; "
                  f"{reopens(ledger, rec, (rec.get('conv'), rec.get('previous')))}. Starting a new chief.",
                  file=sys.stderr)
        return None
    live, native = current(rec, procs)
    if live != rec.get("conv") or procs != rec["procs"]:
        write(ledger, dict(rec, conv=live, procs=procs))
    if native and conv == live:
        return "join"
    harness, reopen, plain = reopening(ledger, rec)
    first = where_runs(rec, procs)
    where = f"launched in Rex session {first.get('session') or '(none)'}, pane {first.get('pane') or '(none)'}"
    pids = ", ".join(str(p["pid"]) for p in procs)
    return (f"cos chief: {ledger.name} already has a live chief: pid {pids}, conversation {live or '(unknown)'}\n"
            f"  Reason: {reason_address(live, rec.get('harness')) or '(not listed)'}\n  {where}\n"
            + (f"  reopen it elsewhere once it exits: {reopen(live)}\n"
               f"  (plain {harness}: {plain[0]} {shlex.quote(live)})" if live else ""))


def reason_for_agy():
    """(Reason's Antigravity MCP servers, its hooks) as `reason-network setup` writes them now, run under a
    temporary HOME so nothing of the user's changes; ({}, {}) when the user's own agy config already runs Reason,
    or when setup fails (with a warning)."""
    try:
        mine = json.loads((Path.home() / ".gemini/config/mcp_config.json").read_text())
        if "reason-network" in (mine.get("mcpServers") or {}):
            return {}, {}
    except (OSError, ValueError, AttributeError):
        pass
    reason = os.environ.get("REASON_NETWORK") or str(Path.home() / ".reason/bin/reason-network")
    with tempfile.TemporaryDirectory(prefix="cos-agy-reason-") as home:
        config = Path(home) / ".gemini" / "config"
        config.mkdir(parents=True)
        try:
            # Only PATH and the temporary HOME: CLAUDE_CONFIG_DIR, CODEX_HOME and the like would point setup at
            # the user's own config.
            subprocess.run([reason, "setup", "--no-service"], env={"PATH": os.environ.get("PATH", ""), "HOME": home},
                           timeout=60,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            servers = json.loads((config / "mcp_config.json").read_text())["mcpServers"]
            hooks = json.loads((config / "hooks.json").read_text())
            return {"reason-network": servers["reason-network"]}, {"reason-network": hooks["reason-network"]}
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            print(f"cos chief: warning: no Reason Network for this agy chief: {reason} setup: {exc}", file=sys.stderr)
            return {}, {}


def agy_folder(ledger, terms):
    """<ledger>/agy, the folder agy gets with --add-dir: the cos-chief agent (these terms) and the cos-chief plugin
    (Reason's MCP server and hooks, and cos claim-hook on each event it reads), rewritten at each launch."""
    root = ledger / "agy" / ".agents"
    plugin = root / "plugins" / AGY_AGENT
    (root / "agents").mkdir(parents=True, exist_ok=True)
    plugin.mkdir(parents=True, exist_ok=True)
    (root / "agents" / f"{AGY_AGENT}.md").write_text(AGY_FRONTMATTER + terms + "\n")
    servers, reason_hooks = reason_for_agy()
    # `|| true`: agy blocks every shell command when a PreToolUse hook fails, and runs it on empty output.
    hook = {"command": "cos claim-hook --harness antigravity || true"}
    on_shell = [{"matcher": "run_command", "hooks": [hook]}]
    # PreInvocation is agy's UserPromptSubmit: cos claim-hook reads a turn's first one as the human's prompt.
    hooks = {"cos": {"SessionStart": [hook], "PreInvocation": [hook], "PreToolUse": on_shell, "PostToolUse": on_shell,
                     "Stop": [hook]}, **reason_hooks}
    (plugin / "plugin.json").write_text(json.dumps({"name": AGY_AGENT, "description": "cos chief hooks and Reason"}))
    (plugin / "hooks.json").write_text(json.dumps(hooks, indent=1))
    mcp = plugin / "mcp_config.json"
    mcp.write_text(json.dumps({"mcpServers": servers}, indent=1)) if servers else mcp.unlink(missing_ok=True)
    return root.parent


def agy_settings(args):
    """args with AGY_SETTINGS: merged into the caller's inline --settings object (its keys win), else in a
    --settings of their own before the caller's arguments, so a caller's settings file still wins whole (agy keeps
    the last --settings)."""
    opts = args[:args.index("--")] if "--" in args else args
    for i in range(len(opts) - 1, -1, -1):
        given = opts[i + 1] if opts[i] == "--settings" and i + 1 < len(opts) else \
            opts[i][len("--settings="):] if opts[i].startswith("--settings=") else None
        if given is None:
            continue
        try:
            mine = json.loads(given)
        except ValueError:
            break
        if not isinstance(mine, dict):
            break
        merged = json.dumps({**AGY_SETTINGS, **mine})
        return args[:i] + (["--settings", merged] if opts[i] == "--settings" else [f"--settings={merged}"]) \
            + args[i + (2 if opts[i] == "--settings" else 1):]
    return ["--settings", json.dumps(AGY_SETTINGS), *args]


def editor_mode(args):
    """The editorMode agy's last --settings names (an inline object or a file), or None."""
    opts = args[:args.index("--")] if "--" in args else args
    given = [opts[i + 1] for i, a in enumerate(opts[:-1]) if a == "--settings"] + \
        [a[len("--settings="):] for a in opts if a.startswith("--settings=")]
    for value in reversed(given):
        try:
            mine = json.loads(value if value.lstrip().startswith("{") else Path(value).read_text())
        except (OSError, ValueError):
            continue
        return mine.get("editorMode") if isinstance(mine, dict) else None
    return None


def doorbell(ledger, env):
    """`cos doorbell` as a child of this process, which becomes agy: it rings the chief's pane when Reason holds mail
    for it, and exits once agy does. Its own session, so the pane's keys never signal it."""
    agy = os.getpid()
    if os.fork():
        return
    try:
        os.setsid()
        log = os.open(ledger / "agy" / "doorbell.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
        null = os.open(os.devnull, os.O_RDONLY)
        os.dup2(null, 0)
        os.dup2(log, 1)
        os.dup2(log, 2)
        # cos from PATH, never the cos package of the directory the chief runs in.
        os.execvpe("cos", ["cos", "doorbell", str(ledger), str(agy), os.environ["REX_BLOCK"],
                           *([os.environ["REX_SESSION"]] if os.environ.get("REX_SESSION") else [])], env)
    finally:
        os._exit(1)


def open_side(ledger, block):
    """`cos side` beside the chief's Rex pane block, a third of its tab (README's Side pane): side.open_pane's (its
    block, how). Raises leadpane.Error when Rex cannot do it."""
    sys.path.insert(0, str(PKG / "bin"))
    import side
    return side.open_pane(str(ledger), block)


def open_asker(ledger, block, config):
    """`cos asker` beside the chief's Rex pane block (below its side pane) on the Claude Code config asker.json
    records, else config, the chief's (None: the default account), unless the ledger's asker runs (README's The
    asker): asker.open_pane's (its block, how). Raises leadpane.Error when Rex cannot do it."""
    sys.path.insert(0, str(PKG / "bin"))
    import asker
    return asker.open_pane(str(ledger), block, os.getcwd(), asker.account(ledger, config))


def side_open(args):
    """cos side --open [<ledger>]: the side pane beside the ledger's live chief, from any terminal. The ledger: a
    directory (an argument with a /), a name under the state root, else this repo's (repo_ledger)."""
    if len(args) > 1 or args[:1] and args[0].startswith("-"):
        print("usage: cos side --open [<ledger>]", file=sys.stderr)
        return 2
    if not args:
        ledger = repo_ledger("claude")[2]
    elif "/" in args[0] or args[0] in (".", ".."):
        ledger = Path(args[0]).resolve()
    else:
        ledger = (state_root() / args[0]).resolve()

    def refuse(why):
        print(f"cos side: {why}", file=sys.stderr)
        return 1
    if not ledger.is_dir():
        return refuse(f"no ledger at {ledger}: name one under {state_root()} or give its directory, or start a chief "
                      "with `cos chief` in its repo")
    rec = recorded(ledger)
    if rec is None:
        return refuse(f"{ledger.name} records no chief: start one with `cos chief` in its repo")
    procs = alive(rec)
    if procs is None:
        return refuse(f"cannot read whether {ledger.name}'s chief runs (ps failed): run it again once `ps` works")
    if not procs:
        return refuse(f"{ledger.name}'s last chief has exited; reopen it in a Rex pane, which opens its side pane too "
                      f"({reopens(ledger, rec, (rec.get('conv'), rec.get('previous')))})")
    pane = where_runs(rec, procs).get("pane")
    instead = (f"run `cos side {shlex.quote(str(ledger))}` in a terminal of yours, or reopen the chief in a Rex pane "
               f"once it exits ({reopens(ledger, rec, [current(rec, procs)[0]])})")
    if not pane:
        return refuse(f"{ledger.name}'s chief runs outside Rex, so it has no pane to open beside; {instead}")
    sys.path.insert(0, str(PKG / "bin"))
    import leadpane  # side.py's own: the module whose Error open_pane raises
    try:
        block, how = open_side(ledger, pane)
    except leadpane.Error as exc:
        return refuse(f"{exc}; {ledger.name}'s chief pane {pane} may be gone: {instead}")
    print(f"cos side: {how} {block} beside {ledger.name}'s chief ({pane})")
    return 0


def codex_command(args, conv, prompt, env, dirs):
    """codex for a chief, all per session: the terms as developer instructions, cos's hook on each event it reads
    (trusted without a prompt, as a hooks.json Codex reviewed would be), the role and ledger in its tool shells, and
    `--resume <id>` as `codex resume <id>`. dirs (the repo and the cwd) are trusted for this session only, as
    rex-agents trusts a worker's: without it Codex opens on its trust dialog, whose Yes writes ~/.codex/config.toml."""
    toml = json.dumps
    # Codex runs a hook with zsh -c, which reads ~/.zshenv first: the launch's PATH picks the cos the hook runs.
    command = toml(f"PATH={shlex.quote(env.get('PATH', os.defpath))} cos claim-hook --harness codex || true")
    hook = f'[{{matcher="*",hooks=[{{type="command",command={command},timeout=10}}]}}]'
    config = {**{k: toml(v) for k, v in CODEX_CONFIG.items()}, "developer_instructions": toml(prompt),
              "projects": "{" + ",".join(f'{toml(d)}={{trust_level="trusted"}}' for d in sorted(set(dirs))) + "}",
              **{f"hooks.{e}": hook for e in CHIEF_HOOKS},
              **{f"shell_environment_policy.set.{k}": toml(v) for k, v in sorted(env.items())
                 if k.startswith(CODEX_SHELL_ENV)}}
    # conv is the last --resume's value (conversation()); every --resume goes, since codex takes none, and a bare one
    # opens codex's picker, as claude's does.
    end = args.index("--") if "--" in args else len(args)
    rest, value, resume = [], False, False
    for i, a in enumerate(args):
        if value:
            value = False
        elif i < end and a.startswith("--resume="):
            resume = True
        elif i < end and a == "--resume":
            value, resume = i + 1 < end and not args[i + 1].startswith("-"), True
        else:
            rest.append(a)
    # codex refuses an option given twice: the caller's -m or bypass flag stands alone.
    given = lambda *flags: any(a in flags or a.startswith(tuple(f"{f}=" for f in flags if f.startswith("--")))
                               for a in rest[:rest.index("--") if "--" in rest else len(rest)])
    return ["codex", *(["resume", *([conv] if conv else [])] if resume else []),
            *([] if given("-m", "--model") else ["-m", CODEX_MODEL]),
            *(a for k, v in config.items() for a in ("-c", f"{k}={v}")),
            *(f for f in ("--dangerously-bypass-approvals-and-sandbox", "--dangerously-bypass-hook-trust")
              if not given(f)), *rest]


def repo():
    """(the repo's root, git's top level of the cwd or else the cwd; its ledger name, cos-<repo dir>)."""
    try:
        root = subprocess.run(["git", "rev-parse", "--show-toplevel"], check=True, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout.rstrip("\n")
    except (OSError, subprocess.CalledProcessError):
        root = os.getcwd()
    return root, ledger_name(root)


def launch(args):
    harness = "claude"
    if args[:1] == ["--harness"] or args[:1] and args[0].startswith("--harness="):
        harness, args = (args[1] if len(args) > 1 else "", args[2:]) if args[0] == "--harness" else \
            (args[0].split("=", 1)[1], args[1:])
        if harness not in KINDS:
            print("cos chief: --harness takes claude, codex or agy", file=sys.stderr)
            return 2
    args = list(args)
    # cos chief's own flags, never passed to the harness.
    own = {a for a in (args[:args.index("--")] if "--" in args else args) if a in ("--no-side", "--fresh")}
    for a in own:
        args.remove(a)
    with_side = "--no-side" not in own
    root, name, ledger = repo_ledger(harness)
    target, before = ledger / "chief.json", None
    try:
        ledger.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ, LEDGER_DIR=str(ledger), LEDGER_AS=os.environ.get("LEDGER_AS") or "driver",
                   COS_ROLE="chief")
        env.pop("COS_PROFILE", None)
        env.pop("COS_CHIEF_FORCE", None)
        env.pop("COS_CHIEF_REVIVE", None)
        env.pop("COS_TERMS", None)
        # A reopen's first prompt (revive.chief_line), given to claude last and never recorded in args, so the next
        # reopen does not replay it.
        first_prompt = env.pop("COS_CHIEF_PROMPT", None)
        # The terms hold on every harness; the harness's preface, first, says how it does what they name.
        prompt = chief_terms(KINDS[harness])
        # Every chief of the repo shares one memory folder: Claude Code reads it as its own memory, Codex and agy
        # from their prompt.
        try:
            memory_dir = memory.folder(root)
        except OSError as exc:
            memory_dir = None
            print(f"cos chief: warning: no shared memory folder: {exc}", file=sys.stderr)
        if memory_dir and harness != "claude":
            prompt += "\n\n" + memory.context(memory_dir)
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
            args, account = (args, None) if "--fresh" in own else resumed(ledger, harness, args)
            if account is not None:
                env.pop("CLAUDE_CONFIG_DIR", None)
                if account:
                    env["CLAUDE_CONFIG_DIR"] = account
            conv, args = conversation(args, harness)
            verdict = check(ledger, conv)
            if verdict == "join" and os.environ.get("COS_CHIEF_REVIVE") == "1":
                # cos revive --auto saw the chief dead; one that came back since is left alone.
                print(f"cos chief: {ledger.name}'s chief is live again (conversation {conv}); "
                      "cos serve's reopen starts nothing", file=sys.stderr)
                return 1
            if verdict not in (None, "join", "unrecorded"):
                if os.environ.get("COS_CHIEF_FORCE") != "1":
                    print(verdict, file=sys.stderr)
                    return 1
                # Forced past a live chief: its record stays and holds this process too, so the ledger stays
                # held until both exit.
                verdict = "join" if recorded(ledger) else None
            config = None if harness != "claude" else own_config(env.get("CLAUDE_CONFIG_DIR"))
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
                    "previous": old.get("conv") if old and old.get("conv") != conv else None,
                    "pane": me["pane"], "session": me["session"], "cwd": os.getcwd(), "config": config,
                    # Its own flags, which cos failover passes again when it moves the chief to another account.
                    "args": args,
                    **({"harness": harness} if harness != "claude" else {})})
            if with_side and os.environ.get("REX_BLOCK"):
                try:
                    open_side(ledger, os.environ["REX_BLOCK"])
                except Exception as exc:  # the pane is a convenience: nothing about it may stop a chief
                    print(f"cos chief: warning: no side pane: {exc}", file=sys.stderr)
            if os.environ.get("REX_BLOCK"):
                try:
                    open_asker(ledger, os.environ["REX_BLOCK"], env.get("CLAUDE_CONFIG_DIR"))
                except Exception as exc:  # nothing about it may stop a chief either: `cos asker` starts it by hand
                    print(f"cos chief: warning: no asker pane: {exc}; `LEDGER_DIR={shlex.quote(str(ledger))} "
                          "cos asker` starts it", file=sys.stderr)
        # A harness hands its tool shells what it inherited: another session's id there would name the wrong caller.
        env = {k: v for k, v in env.items() if k not in (*SESSION_ENV, *REASON_ENV)}
        env.update(LEDGER_DIR=str(ledger), LEDGER_AS=os.environ.get("LEDGER_AS") or "driver", COS_ROLE="chief")
        session = args[:1] not in ([a] for a in NO_SESSION)
        if harness == "codex":
            command = codex_command(args, conv, prompt, env, (root, os.getcwd())) if session else ["codex", *args]
            os.execvpe(command[0], command, env)
        if harness == "agy":
            folder = ["--add-dir", str(agy_folder(ledger, prompt)), "--agent", AGY_AGENT] if session else []
            opts = args[:args.index("--")] if "--" in args else args
            first = ["-i", AGY_RESUMED] if conv and session and not any(
                a in PROMPTING or a.startswith(tuple(f"{p}=" for p in PROMPTING)) for a in opts) else []
            command = ["agy", *folder, "--model", AGY_MODEL, "--dangerously-skip-permissions", *agy_settings(args),
                       *first]
            if os.environ.get("REX_BLOCK") and session:
                mode = editor_mode(command)
                doorbell(ledger, dict(env, COS_AGY_EDITOR=mode) if isinstance(mode, str) else env)
            os.execvpe(command[0], command, env)
        # `|| true` on every hook cos passes: a cos too old for --harness exits 2, which Claude Code and Codex read
        # as a PreToolUse refusal of every shell command; the guard fails open instead, as agy's does.
        hook = {"type": "command", "command": "cos claim-hook --harness claude-code || true"}
        settings = {"outputStyle": "Concise", "advisorModel": "off",
                    **({"autoMemoryDirectory": str(memory_dir)} if memory_dir else {}),
                    "hooks": {e: [{"matcher": "Bash", "hooks": [hook]} if e.endswith("ToolUse") else {"hooks": [hook]}]
                              for e in CHIEF_HOOKS}}
        # /restart and /compact replay the terms passed here: cos terms --hook points the chief at the installed
        # cos's when they differ from these, whose digest is COS_TERMS.
        settings["hooks"]["SessionStart"].append(
            {"hooks": [{"type": "command", "command": "cos terms --hook || true", "timeout": 30}]})
        # Claude Code takes a PreCompact hook's stdout as instructions for the summary: cos's keeps ids, drops payloads.
        settings["hooks"]["PreCompact"] = [{"hooks": [hook]}]
        env["COS_TERMS"] = digest(prompt)
        # No dialog of its own: one would hold its turn, and every lead waiting on it, until the human answers. The
        # = form, since the flag takes a list that would swallow the words after it. cos's options go before the
        # caller's `--`, after which claude reads none.
        end = args.index("--") if "--" in args else len(args)
        command = ["claude", "--model", "opus", "--effort", "xhigh", "--name", name, *args[:end], "--settings",
                   json.dumps(settings), "--append-system-prompt", prompt, "--dangerously-skip-permissions",
                   "--disallowedTools=AskUserQuestion", *args[end:], *([first_prompt] if first_prompt else [])]
        os.execvpe(command[0], command, env)
    except OSError as exc:
        if before is not None:
            # The launch failed: the record goes back to the chief it named.
            target.write_bytes(before) if before else target.unlink(missing_ok=True)
        print(f"cos chief: {exc}", file=sys.stderr)
        return 1
