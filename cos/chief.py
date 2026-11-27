import fcntl
import json
import os
import re
import shlex
import subprocess
import sys
import uuid
from pathlib import Path

from .bin import ingress
from .bin.leases import read_owner, write_owner


def launch(args):
    try:
        root = subprocess.run(["git", "rev-parse", "--show-toplevel"], check=True, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout.rstrip("\n")
    except (OSError, subprocess.CalledProcessError):
        root = os.getcwd()
    name = ("cos-" + re.sub(r"[^A-Za-z0-9_-]", "", Path(root).name))[:64]
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    ledger = Path(os.environ.get("LEDGER_DIR") or state / "cos" / name).resolve()
    token = uuid.uuid4().hex
    try:
        ledger.mkdir(parents=True, exist_ok=True)
        with (ledger / "chief.lock").open("a+") as lease:
            try:
                fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                owner = read_owner(lease)
                where = " ".join(p for p in (owner.get("session"), owner.get("block")) if p)
                where = where or f"pid {owner.get('pid', 'starting')}"
                print(f"cos chief: {ledger} already has a chief in {where}", file=sys.stderr)
                return 1
            write_owner(lease, {"pid": os.getpid(), "session": os.environ.get("REX_SESSION"),
                                "block": os.environ.get("REX_BLOCK"), "token": token})
            env = dict(os.environ, LEDGER_DIR=str(ledger), COS_CHIEF_TOKEN=token,
                       LEDGER_AS=os.environ.get("LEDGER_AS") or "driver", COS_ROLE="chief")
            env.pop("COS_PROFILE", None)
            prompt = (Path(__file__).parent / "agents" / "cos.md").read_text().rstrip("\n")
            hook = f"{shlex.quote(sys.executable)} {shlex.quote(str(Path(__file__).parent / 'bin' / 'chiefaddr.py'))} record"
            settings = {"outputStyle": "Concise", "advisorModel": "off",
                        "hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": hook}]}]}}
            command = ["claude", "--model", "opus", "--name", name, *args,
                       "--settings", json.dumps(settings),
                       "--append-system-prompt", prompt, "--dangerously-skip-permissions"]
            try:
                ingress.start_ledger(ledger, timeout=2)
            except ingress.Error as e:
                print(f"cos chief: Ledger.start: {e}", file=sys.stderr)
            os.set_inheritable(lease.fileno(), True)
            os.execvpe(command[0], command, env)
    except OSError as exc:
        print(f"cos chief: {exc}", file=sys.stderr)
        return 1
