import json
import os
import re
import subprocess
import sys
from pathlib import Path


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
        settings = {"outputStyle": "Concise", "advisorModel": "off"}
        command = ["claude", "--model", "opus", "--name", name, *args, "--settings", json.dumps(settings),
                   "--append-system-prompt", prompt, "--dangerously-skip-permissions"]
        os.execvpe(command[0], command, env)
    except OSError as exc:
        print(f"cos chief: {exc}", file=sys.stderr)
        return 1
