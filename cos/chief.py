"""Launch one interactive chief per ledger."""

import fcntl
import json
import os
import re
import shlex
import subprocess
import sys
import uuid
from pathlib import Path

from .bin.leases import read_owner, write_owner


def _location(owner):
    parts = [owner.get("session"), owner.get("block")]
    return " ".join(part for part in parts if part) or f"pid {owner.get('pid', 'starting')}"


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
        with (ledger / "chief.lock").open("a+") as lease:
            try:
                fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                print(f"cos chief: {ledger} already has a chief in {_location(read_owner(lease))}",
                      file=sys.stderr)
                return 1
            # The token marks this chief's generation: cos chief-address trusts only its record.
            token = uuid.uuid4().hex
            write_owner(lease, {"pid": os.getpid(), "session": os.environ.get("REX_SESSION"),
                                "block": os.environ.get("REX_BLOCK"), "token": token})
            env = dict(os.environ, LEDGER_DIR=str(ledger), COS_CHIEF_TOKEN=token,
                       LEDGER_AS=os.environ.get("LEDGER_AS") or "driver")
            # The heartbeat outlives this chief; a failed ensure is printed, not fatal.
            heartbeat = Path(__file__).parent / "bin" / "cos-heartbeat"
            subprocess.run([str(heartbeat), "--ensure"], env=dict(env, COS_INVOKED_AS="cos heartbeat"),
                           stdin=subprocess.DEVNULL)
            prompt = (Path(__file__).parent / "agents" / "cos.md").read_text().rstrip("\n")
            # Records this session for chiefaddr.py lookup at every start, resume and /clear.
            hook = f"{shlex.quote(sys.executable)} {shlex.quote(str(Path(__file__).parent / 'bin' / 'chiefaddr.py'))} record"
            settings = {"outputStyle": "Concise", "advisorModel": "off",
                        "hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": hook}]}]}}
            command = ["claude", "--model", "opus", "--name", name, *args,
                       "--settings", json.dumps(settings),
                       "--append-system-prompt", prompt, "--dangerously-skip-permissions"]
            # Keep Claude as the foreground process and hold the lease until it exits.
            os.set_inheritable(lease.fileno(), True)
            os.execvpe(command[0], command, env)
    except OSError as exc:
        print(f"cos chief: {exc}", file=sys.stderr)
        return 1
