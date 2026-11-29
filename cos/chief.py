import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from .bin import herdr


def label_view(block, name):
    if not block:
        return
    rex = ["rex", "--autostart=false", "block"]
    try:
        result = subprocess.run([*rex, "inspect", block, "--json"], check=True, capture_output=True, text=True,
                                timeout=5)
        if json.loads(result.stdout).get("block", {}).get("label") == "shell":
            subprocess.run([*rex, "rename", block, name], check=True, capture_output=True, timeout=5)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"cos chief: could not label the Rex viewer: {exc}", file=sys.stderr)


def launch_herdr(name, command, env):
    hc = shutil.which("hc", path=env.get("PATH"))
    if not hc:
        raise herdr.HerdrError("config", "hc is required on PATH to attach the chief")
    launch = uuid.uuid4().hex
    terminal_name = f"{name[:23]}-{launch[:8]}".lower()
    core = herdr.core_id()
    terminal_env = dict(env, **{k: v for k, v in herdr.hc_env().items() if k.startswith("HC_")})
    inherited = ("CLAUDECODE", "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID",
                 "COS_PROFILE", "REX_AGENTS_RECORD")
    for key in (*inherited, "HC_TERMINAL_ID"):
        terminal_env.pop(key, None)
    terminal_env.update(COS_HC_NAME=terminal_name, COS_HC_MACHINE=core, COS_HC_LAUNCH=launch)
    # A long-running core may have inherited another agent's environment when it started.
    chosen = ("CLAUDE_CONFIG_DIR", "COS_RESTATE_INGRESS", "COS_RESTATE_ADMIN", "REX_BLOCK", "REX_SESSION", "REX_SERVER")
    absent = [key for key in chosen if key not in terminal_env]
    clear = [item for key in (*inherited, *absent) for item in ("-u", key)]
    row = herdr.rpc("terminal.run", name=terminal_name, cwd=os.getcwd(), no_parent=True,
                    env=terminal_env, labels={"cos.launch": launch}, argv=["/usr/bin/env", *clear, *command])
    address = row.get("address")
    if row.get("state") != "live" or not address:
        raise herdr.HerdrError("spawn_failed", f"Herdr chief {terminal_name} did not start")
    label_view(env.get("REX_BLOCK"), terminal_name)
    try:
        status = subprocess.call([hc, "attach", address], env=herdr.hc_env())
    except OSError as exc:
        raise herdr.HerdrError("attach", f"{exc}. Reopen with `hc attach {address}`") from exc
    if status:
        print(f"cos chief: viewer exited with status {status}. Reopen with `hc attach {address}`", file=sys.stderr)
    return status


def launch(args):
    managed = args[:1] == ["--hc"]
    if managed:
        args = args[1:]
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
        for key in ("COS_PROFILE", "COS_HC_NAME", "COS_HC_MACHINE", "COS_HC_LAUNCH"):
            env.pop(key, None)
        prompt = (Path(__file__).parent / "agents" / "cos.md").read_text().rstrip("\n")
        settings = {"outputStyle": "Concise", "advisorModel": "off"}
        if managed:
            settings["hooks"] = {"SessionStart": [{"hooks": [{"type": "command", "command": "cos claim-hook"}]}]}
        command = ["claude", "--model", "opus", "--name", name, *args, "--settings", json.dumps(settings),
                   "--append-system-prompt", prompt, "--dangerously-skip-permissions"]
        if managed:
            return launch_herdr(name, command, env)
        os.execvpe(command[0], command, env)
    except (OSError, herdr.HerdrError) as exc:
        print(f"cos chief: {exc}", file=sys.stderr)
        return 1
