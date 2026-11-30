import json
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path
from urllib.parse import quote


def session_of(args):
    """(the native session id this launch runs, the args to run it with): the one --resume or --session-id names, else
    a new one passed as --session-id; None for --continue, whose session is not known here."""
    for flag in ("--resume", "-r", "--session-id"):
        if flag in args[:-1] and not args[args.index(flag) + 1].startswith("-"):
            return args[args.index(flag) + 1], args
    if "--continue" in args or "-c" in args:
        return None, args
    native = str(uuid.uuid4())
    return native, [*args, "--session-id", native]


def register(ledger, native):
    """Records the chief's conversation for cos revive --auto, which resumes only a registered chief, on its ledger."""
    mark = ledger.parent / ".sessions" / "chiefs" / quote(f"claude-code:{native}", safe=":")
    mark.parent.mkdir(parents=True, exist_ok=True)
    mark.write_text(str(ledger))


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
        env = dict(os.environ, LEDGER_DIR=str(ledger), LEDGER_AS=os.environ.get("LEDGER_AS") or "driver",
                   COS_ROLE="chief")
        env.pop("COS_PROFILE", None)
        prompt = (Path(__file__).parent / "agents" / "cos.md").read_text().rstrip("\n")
        native, args = session_of(args)
        if native:
            register(ledger, native)
        settings = {"outputStyle": "Concise", "advisorModel": "off"}
        command = ["claude", "--model", "opus", "--name", name, *args, "--settings", json.dumps(settings),
                   "--append-system-prompt", prompt, "--dangerously-skip-permissions"]
        os.execvpe(command[0], command, env)
    except OSError as exc:
        print(f"cos chief: {exc}", file=sys.stderr)
        return 1
