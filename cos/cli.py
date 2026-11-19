"""cos: one command for the chief of staff's tools.

The tools stay Bash scripts in cos/bin; this module only finds them inside the
installed package and runs them. The old command names (cos-heartbeat,
cos-close, cos-start, cos-evidence, retro, distill) are kept as aliases with
identical args and output, because running chiefs re-arm by them.
"""

import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__
from .bin import prstate
from .bin.leases import lease_status
from .chief import launch as launch_chief

PKG = Path(__file__).resolve().parent
SCRIPTS = {"heartbeat": "cos-heartbeat", "close": "cos-close", "start": "cos-start",
           "evidence": "cos-evidence", "retro": "retro", "distill": "distill"}
PROMPTS = ("cos", "lead", "lead-codemode", "distill")
LAUNCHD_LABEL = "com.0xjgv.distill"
HEARTBEAT_LABEL = "com.0xjgv.cos-heartbeat"
USAGE = """usage: cos <command> [args]
  chief [<claude args>]                 launch the only chief for this ledger
  heartbeat [--once] [<handled-line>]  watch the ledger board and wake the chief
  heartbeat --ensure [--all]           start this ledger's heartbeat detached unless a healthy one runs
  board [--live]                       print the board from the heartbeat's snapshot; --live reads GitHub first
  board --all [--live]                 print every chief's board: one section per ledger beside this one
  pr <lead|number|PR url>              print one PR's live state: checks, review, threads, flags, last wake
  watch <PR url>                       have the heartbeat watch this session's PR (no chief needed)
  start <lead> ...                     start a lead; --recover <lead> relaunches one
  close <task>                         close a lead whose PR merged or closed
  evidence <task>                      check a lead's evidence file against its PR head
  retro [--since <time>]               one JSON line per closed task
  distill [--dry-run]                  turn the week's retros into draft PRs
  prompt <cos|lead|lead-codemode|distill> [--chief ADDR]  print a packaged prompt
  doctor                               check this machine's cos setup (read-only)
  install-launchd [--heartbeat]        install the weekend distill launchd job; --heartbeat: the job
                                       that ensures every open ledger's heartbeat every 5 minutes
  version                              print the cos version"""


def run(script, args, invoked_as):
    """Replace this process with a packaged script; $0 stays inside the package."""
    path = PKG / "bin" / script
    # The heartbeat lease records it, so doctor can name heartbeats started by an old name.
    os.environ["COS_INVOKED_AS"] = invoked_as
    os.execv(path, [str(path), *args])


def _alias(script):
    return lambda: run(script, sys.argv[1:], script)


cos_heartbeat = _alias("cos-heartbeat")
cos_close = _alias("cos-close")
cos_start = _alias("cos-start")
cos_evidence = _alias("cos-evidence")
retro = _alias("retro")
distill = _alias("distill")


def prompt(args):
    usage = "usage: cos prompt <cos|lead|lead-codemode|distill> [--chief ADDR]"
    if len(args) not in (1, 3) or args[0] not in PROMPTS or (len(args) == 3 and args[1] != "--chief"):
        print(usage, file=sys.stderr)
        return 2
    text = (PKG / "agents" / f"{args[0]}.md").read_text()
    if len(args) == 3:
        text = text.replace("CHIEF", args[2])
    sys.stdout.write(text)
    return 0


def pr(args):
    if len(args) != 1:
        print("usage: cos pr <lead|number|PR url>", file=sys.stderr)
        return 2
    target, task, url = args[0], None, ""
    if prstate.URL.search(target):
        url = target
    ledger_dir = os.environ.get("LEDGER_DIR")
    if ledger_dir:
        try:
            done = subprocess.run(["ledger", "board", "--all", "--json"], capture_output=True, text=True, timeout=20)
            tasks = json.loads(done.stdout)["tasks"] if done.returncode == 0 else []
        except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
            tasks = []
        pr_of = lambda t: (t.get("fields") or {}).get("pr") or ""
        found = [t for t in tasks if (url and pr_of(t) == url) or (not url and (
            target in (t.get("id"), t.get("lead")) or (target.isdigit() and pr_of(t).endswith(f"/pull/{target}"))))]
        if len(found) > 1 and not url:
            print(f"cos pr: {target} matches {', '.join(t['id'] for t in found)}; pass the PR URL", file=sys.stderr)
            return 2
        if found:
            task, url = found[0], url or pr_of(found[0])
    if not url:
        where = f"no task {target} with a PR in {ledger_dir}" if ledger_dir else "LEDGER_DIR is not set"
        print(f"cos pr: {where}; pass the PR URL", file=sys.stderr)
        return 2
    s = prstate.state(url)
    if s is None:
        print(f"cos pr: gh read of {url} failed", file=sys.stderr)
        return 1
    sent = prstate.load(Path(ledger_dir) / "heartbeat-sent.json") if ledger_dir else {}
    print(prstate.show(s, task, sent, url))
    return 0


def _state_root():
    return Path(os.environ.get("COS_STATE") or
                Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "cos")


def watch(args):
    """Add this session's PR to the shared solo ledger and ensure its heartbeat.

    The task is <repo>-<number>, lead = this session's Reason name, owner = its
    conversation. Rerunning updates the fields, so the latest session to run it
    owns the PR.
    """
    match = prstate.URL.search(args[0]) if len(args) == 1 else None
    if not match:
        print("usage: cos watch <PR url>", file=sys.stderr)
        return 2
    url = "https://" + match.group(0)
    reason = Path(os.environ.get("REASON_NETWORK") or Path.home() / ".reason/bin/reason-network")
    try:
        name = next(s["name"] for s in json.loads(_output(str(reason), "who", "--json") or "{}")["sessions"]
                    if s.get("is_me"))
    except (ValueError, KeyError, TypeError, StopIteration):
        print("cos watch: no Reason session for this shell; run it from the agent session that owns the PR",
              file=sys.stderr)
        return 1
    owner = (f"codex:{os.environ['CODEX_THREAD_ID']}" if os.environ.get("CODEX_THREAD_ID") else
             f"claude-code:{os.environ['CLAUDE_CODE_SESSION_ID']}" if os.environ.get("CLAUDE_CODE_SESSION_ID") else "")
    ledger_dir = _state_root() / "solo"
    task = re.sub(r"[^a-z0-9-]", "-", f"{match.group(2)}-{match.group(3)}".lower())
    env = dict(os.environ, LEDGER_DIR=str(ledger_dir), LEDGER_AS=name)

    def ledger(*argv):
        print("ledger " + " ".join(argv), flush=True)
        done = subprocess.run(["ledger", *argv], env=env, capture_output=True, text=True)
        if done.returncode:
            print(f"cos watch: ledger {argv[0]} failed: {(done.stderr or done.stdout).strip()}", file=sys.stderr)
        return done

    ledger_dir.mkdir(parents=True, exist_ok=True)
    shown = subprocess.run(["ledger", "show", "--json", task], env=env, capture_output=True, text=True)
    state = json.loads(shown.stdout).get("state") if shown.returncode == 0 else None
    if state in ("done", "dropped"):
        print(f"cos watch: {task} is {state} in {ledger_dir}", file=sys.stderr)
        return 1
    if state is None and ledger("new", "--lead", name, "--", task, url).returncode:
        return 1
    fields = [f"lead={name}", f"pr={url}", "kind=solo", f"cwd={os.getcwd()}",
              *([f"owner={owner}"] if owner else [])]
    if ledger("set", task, *fields).returncode:
        return 1
    for step in {None: ("active", "review"), "todo": ("active", "review"), "active": ("review",),
                 "blocked": ("active", "review")}.get(state, ()):
        if ledger("set", task, f"state={step}").returncode:
            return 1
    heartbeat = PKG / "bin" / "cos-heartbeat"
    return subprocess.run([str(heartbeat), "--ensure"], env=dict(env, COS_INVOKED_AS="cos heartbeat"),
                          stdin=subprocess.DEVNULL).returncode


def _output(*command):
    """The command's stdout and stderr, or None when it is missing or fails."""
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return (done.stdout + done.stderr).strip() if done.returncode == 0 else None


def _processes():
    """[(pid, ppid, argv)] of every process, split on spaces (no cos path holds one)."""
    out = _output("ps", "-axww", "-o", "pid=,ppid=,command=") or ""
    procs = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0].isdigit() and parts[1].isdigit():
            procs.append((int(parts[0]), int(parts[1]), parts[2:]))
    return procs


def doctor(args):
    if args:
        print("usage: cos doctor", file=sys.stderr)
        return 2
    problems = []

    def line(text, problem=False):
        print(("PROBLEM " if problem else "") + text)
        if problem:
            problems.append(text)

    line(f"cos {__version__} ({PKG})")
    ledger = _output("ledger", "version")
    line(f"ledger {ledger}" if ledger else "ledger: not installed", problem=not ledger)
    s1r = _output("s1r", "version")
    line(f"s1r {s1r}" if s1r else "s1r: not installed")

    state = _state_root()
    ledgers = {p.resolve() for p in state.glob("*")
               if any((p / name).exists() for name in ("events.jsonl", "heartbeat.lock", "chief.lock"))}
    if selected := os.environ.get("LEDGER_DIR"):
        ledgers.add(Path(selected).resolve())
    for ledger_dir in sorted(ledgers):
        try:
            managed, chief = lease_status(ledger_dir / "chief.lock")
            running, owner = lease_status(ledger_dir / "heartbeat.lock")
        except OSError as exc:
            line(f"{ledger_dir}: {exc}", problem=True)
            continue
        if managed:
            line(f"chief {ledger_dir.name}: pid {chief.get('pid')} "
                 f"({chief.get('session')}, {chief.get('block')})")
        detail = f" (pid {owner.get('pid')}, started as {owner.get('invoked_as', 'cos-heartbeat')})" if running else ""
        line(f"heartbeat {ledger_dir.name}: {int(running)}{detail}")
        if running and owner.get("invoked_as", "cos-heartbeat") != "cos heartbeat":
            print(f"warning: heartbeat {ledger_dir.name} was started as {owner.get('invoked_as', 'cos-heartbeat')}; "
                  "re-arm it as `cos heartbeat`")

    procs = _processes()
    beats = {pid: argv for pid, _, argv in procs
             if len(argv) > 1 and Path(argv[0]).name in ("bash", "sh") and Path(argv[1]).name == "cos-heartbeat"
             and "--board" not in argv and "--owner" not in argv}
    parents = {pid: ppid for pid, ppid, _ in procs}
    for pid, argv in beats.items():
        # A heartbeat's subshells show the same command; count only the top one.
        if parents.get(pid) not in beats and "--owned" not in argv:
            line(f"heartbeat pid {pid} holds no ledger lease, so it may duplicate another: {' '.join(argv)}",
                 problem=True)
    names = set(SCRIPTS.values()) | {"cos-heartbeat-owner.py"}
    # The commands this cos installed sit beside the one running.
    here = Path(sys.argv[0]).resolve().parent
    for pid, ppid, argv in procs:
        # A script run by path (`vim distill` is not one), outside the package and this install's bin.
        script = next((a for a in argv[:2] if "/" in a and Path(a).name in names), None)
        if script and ppid not in beats and not os.path.realpath(script).startswith(str(PKG) + os.sep) \
                and Path(os.path.realpath(script)).parent != here:
            print(f"warning: pid {pid} runs {Path(script).name} from outside cos: {' '.join(argv)}")

    gh = _output("gh", "auth", "status") or ""
    accounts = re.findall(r"account (\S+)", gh)
    line(f"gh accounts: {', '.join(accounts)}" if accounts else "gh accounts: none logged in", problem=not accounts)
    rex = shutil.which("rex")
    line(f"rex: {rex}" if rex else "rex: not on PATH", problem=not rex)
    reason = Path.home() / ".reason/bin/reason-network"
    ok = os.access(reason, os.X_OK)
    line(f"reason-network: {reason}" if ok else f"reason-network: missing {reason}", problem=not ok)

    for name in ("cos", *SCRIPTS.values()):
        found = shutil.which(name)
        want = os.path.realpath(here / name)
        if found and os.path.realpath(found) == want:
            line(f"{name}: {found}")
        else:
            line(f"{name}: {found or 'not on PATH'}, not the installed cos {want}", problem=True)
    return 1 if problems else 0


def install_launchd(args):
    if args not in ([], ["--heartbeat"]):
        print("usage: cos install-launchd [--heartbeat]", file=sys.stderr)
        return 2
    if platform.system() != "Darwin":
        print("cos install-launchd: launchd is macOS only", file=sys.stderr)
        return 1
    home = Path.home()
    label, log_dir, what = ((HEARTBEAT_LABEL, home / ".local/state/cos",
                             "cos heartbeat --ensure --all: at login and every 5 minutes") if args else
                            (LAUNCHD_LABEL, home / ".local/state/cos/distill", "cos distill: Saturday and Sunday 10:00"))
    cos = Path(sys.argv[0]).absolute()
    agent = home / "Library/LaunchAgents" / f"{label}.plist"
    log_dir.mkdir(parents=True, exist_ok=True)
    agent.parent.mkdir(parents=True, exist_ok=True)
    template = (PKG / "launchd" / f"{label}.plist").read_text()
    agent.write_text(template.replace("__HOME__", str(home)).replace("__COS__", str(cos))
                     .replace("__PATH__", os.environ.get("PATH", "")))
    domain = f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootout", domain, str(agent)], capture_output=True)
    if subprocess.run(["launchctl", "bootstrap", domain, str(agent)]).returncode:
        print(f"cos install-launchd: launchctl bootstrap {domain} {agent} failed", file=sys.stderr)
        return 1
    print(f"Loaded {agent} ({what})")
    return 0


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    command, rest = (args[0], args[1:]) if args else ("", [])
    if command in SCRIPTS:
        run(SCRIPTS[command], rest, f"cos {command}")
    if command == "board":
        run("cos-heartbeat", ["--board", *rest], "cos board")
    if command in ("version", "--version"):
        print(__version__)
        return 0
    handlers = {"chief": launch_chief, "pr": pr, "watch": watch, "prompt": prompt, "doctor": doctor, "install-launchd": install_launchd}
    if command in handlers:
        return handlers[command](rest)
    if command in ("help", "-h", "--help"):
        print(USAGE)
        return 0
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
