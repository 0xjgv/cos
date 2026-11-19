"""cos: one command for the chief of staff's tools.

The tools stay Bash scripts in cos/bin; this module only finds them inside the
installed package and runs them.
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
from .bin import chiefaddr, prstate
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
  heartbeat --once --all               one cycle over every ledger with open work (launchd runs it)
  board [--live]                       print the board from the heartbeat's snapshot; --live reads GitHub first
  board --all [--live]                 print every chief's board: one section per ledger beside this one
  pr <lead|number|PR url>              print one PR's live state: checks, review, threads, flags, last wake
  chief-address                        print the live chief's Reason address, recorded in $LEDGER_DIR
  start <lead> ...                     start a lead; --recover <lead> relaunches one
  close <task>                         close a lead whose PR merged or closed
  evidence <task>                      check a lead's evidence file against its PR head
  retro [--since <time>]               one JSON line per closed task
  distill [--dry-run]                  turn the week's retros into draft PRs
  prompt <cos|lead|lead-codemode|distill> [--chief ADDR]  print a packaged prompt
  doctor                               check this machine's cos setup (read-only)
  install-launchd                      install the launchd jobs: the heartbeat every 5 minutes, distill weekly
  version                              print the cos version"""


def run(script, args, invoked_as):
    """Replace this process with a packaged script; $0 stays inside the package."""
    path = PKG / "bin" / script
    # The heartbeat lease records it, so doctor can name heartbeats started by an old
    # install's command; cos start prints it in its rerun hint.
    os.environ["COS_INVOKED_AS"] = invoked_as
    os.execv(path, [str(path), *args])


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


def chief_address(args):
    if args:
        print("usage: cos chief-address", file=sys.stderr)
        return 2
    return chiefaddr.lookup(args)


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

    state = Path(os.environ.get("COS_STATE") or
                 Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "cos")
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
        if running and owner.get("invoked_as", "cos-heartbeat") not in ("cos heartbeat", "cos heartbeat --once --all"):
            print(f"warning: heartbeat {ledger_dir.name} was started as {owner.get('invoked_as', 'cos-heartbeat')}; "
                  "re-arm it as `cos heartbeat`")

    procs = _processes()
    beats = {pid: argv for pid, _, argv in procs
             if len(argv) > 1 and Path(argv[0]).name in ("bash", "sh") and Path(argv[1]).name == "cos-heartbeat"
             and "--board" not in argv and "--owner" not in argv
             # launchd's --once --all takes each ledger's lease itself.
             and not {"--once", "--all"} <= set(argv)}
    parents = {pid: ppid for pid, ppid, _ in procs}
    for pid, argv in beats.items():
        # A heartbeat's subshells show the same command; count only the top one.
        if parents.get(pid) not in beats and "--owned" not in argv:
            line(f"heartbeat pid {pid} holds no ledger lease, so it may duplicate another: {' '.join(argv)}",
                 problem=True)
    names = set(SCRIPTS.values()) | {"cos-heartbeat-owner.py"}
    for pid, ppid, argv in procs:
        # A script run by path (`vim distill` is not one), outside the package.
        script = next((a for a in argv[:2] if "/" in a and Path(a).name in names), None)
        if script and ppid not in beats and not os.path.realpath(script).startswith(str(PKG) + os.sep):
            print(f"warning: pid {pid} runs {Path(script).name} from outside cos: {' '.join(argv)}")

    gh = _output("gh", "auth", "status") or ""
    accounts = re.findall(r"account (\S+)", gh)
    line(f"gh accounts: {', '.join(accounts)}" if accounts else "gh accounts: none logged in", problem=not accounts)
    if platform.system() == "Darwin":
        # Every ledger's heartbeat is launchd's job: without it nothing watches the leads.
        loaded = _output("launchctl", "print", f"gui/{os.getuid()}/{HEARTBEAT_LABEL}") is not None
        line(f"launchd {HEARTBEAT_LABEL}: loaded" if loaded else
             f"launchd {HEARTBEAT_LABEL}: not loaded; run `cos install-launchd`", problem=not loaded)
    rex = shutil.which("rex")
    line(f"rex: {rex}" if rex else "rex: not on PATH", problem=not rex)
    reason = Path.home() / ".reason/bin/reason-network"
    ok = os.access(reason, os.X_OK)
    line(f"reason-network: {reason}" if ok else f"reason-network: missing {reason}", problem=not ok)

    # The cos this doctor runs from is the installed one.
    found, want = shutil.which("cos"), os.path.realpath(sys.argv[0])
    if found and os.path.realpath(found) == want:
        line(f"cos: {found}")
    else:
        line(f"cos: {found or 'not on PATH'}, not the installed cos {want}", problem=True)
    # An old install left its commands beside cos.
    for sub, name in SCRIPTS.items():
        if (old := Path(sys.argv[0]).parent / name).exists():
            print(f"warning: {old} is an old cos command; use `cos {sub}`")
    return 1 if problems else 0


def install_launchd(args):
    if args:
        print("usage: cos install-launchd", file=sys.stderr)
        return 2
    if platform.system() != "Darwin":
        print("cos install-launchd: launchd is macOS only", file=sys.stderr)
        return 1
    home = Path.home()
    cos = Path(sys.argv[0]).absolute()
    domain = f"gui/{os.getuid()}"
    # The heartbeat job gets this shell's PATH and REX_SERVER: launchd's own PATH finds
    # neither rex nor rex-agents, ledger, gh or reason-network where this shell does.
    values = {"__HOME__": str(home), "__COS__": str(cos), "__PATH__": os.environ.get("PATH", ""),
              "__REX_SERVER__": os.environ.get("REX_SERVER", "")}
    (home / ".local/state/cos/distill").mkdir(parents=True, exist_ok=True)
    for label, what in ((LAUNCHD_LABEL, "cos distill: Saturday and Sunday 10:00"),
                        (HEARTBEAT_LABEL, "cos heartbeat --once --all: at login and every 5 minutes")):
        agent = home / "Library/LaunchAgents" / f"{label}.plist"
        agent.parent.mkdir(parents=True, exist_ok=True)
        text = (PKG / "launchd" / f"{label}.plist").read_text()
        for key, value in values.items():
            text = text.replace(key, value)
        agent.write_text(text)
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
    handlers = {"chief": launch_chief, "chief-address": chief_address, "pr": pr, "prompt": prompt, "doctor": doctor, "install-launchd": install_launchd}
    if command in handlers:
        return handlers[command](rest)
    if command in ("help", "-h", "--help"):
        print(USAGE)
        return 0
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
