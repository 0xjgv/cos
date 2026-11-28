"""Native conversation identities shared by the worker lifecycle and directory."""
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

OWNER = re.compile(r"(claude-code|codex):([^\s:]+)")
REASON = os.environ.get("REASON_NETWORK") or str(Path.home() / ".reason/bin/reason-network")


def conversation(value):
    return OWNER.fullmatch(value) if isinstance(value, str) else None


def owner_hash(owner):
    return hashlib.sha256(owner.encode()).hexdigest()[:16] if conversation(owner) else None


def as_conversation(owner, base=None):
    # shortcut: pass the native id until rex-agents has --owner.
    kind, conv = OWNER.fullmatch(owner).groups()
    env = {k: v for k, v in (os.environ if base is None else base).items()
           if k not in ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "CLAUDECODE")}
    env["CODEX_THREAD_ID" if kind == "codex" else "CLAUDE_CODE_SESSION_ID"] = conv
    return env


def as_reason(conv):
    env = {k: os.environ[k] for k in ("PATH", "HOME", "REASON_NETWORK_HOME") if k in os.environ}
    return as_conversation(conv, env)


def address(conv, timeout, stored=None):
    """conv's Reason address: its newest live session's on this machine (is_me, which only the machine that runs it
    finds), else stored, the address its own machine resolved, while Reason lists it live; None when neither is,
    or False when the read failed."""
    try:
        done = subprocess.run([REASON, "who", "--json"], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                              env=as_reason(conv), timeout=timeout)
        who = json.loads(done.stdout) if done.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return False
    if not isinstance(who, dict) or not isinstance(who.get("sessions"), list):
        return False
    live = [x for x in who["sessions"] if isinstance(x, dict) and x.get("is_me") and x.get("status") != "offline"]
    found = max(reversed(live), key=lambda s: s.get("since") or 0).get("address") if live else None
    if not (isinstance(found, str) and found) and stored and any(
            isinstance(x, dict) and x.get("address") == stored and x.get("status") != "offline" for x in who["sessions"]):
        found = stored
    return found if isinstance(found, str) and found else None


def worker_record(owner, name):
    # shortcut: read the same record rex-agents resume uses until status exposes its identity.
    key = owner_hash(owner)
    if not key or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name):
        return {}
    path = (Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
            / "rex-agents" / "workers" / key / f"{name}.json")
    try:
        rec = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return rec if isinstance(rec, dict) else {}


def record_conversation(record):
    kind = record.get("kind")
    if kind not in ("claude", "claude-code", "codex"):
        return None
    kind = "claude-code" if kind == "claude" else kind
    native = record.get("id")
    value = f"{kind}:{native}" if kind and isinstance(native, str) and native else None
    return value if conversation(value) else None


def worker_conversation(owner, name):
    return record_conversation(worker_record(owner, name))


def task_worker(ledger, task):
    fields = task["fields"]
    name = task.get("lead") or task["id"]
    rec = worker_record(fields.get("owner"), name)
    env = rec.get("env")
    if not isinstance(env, list) or not all(isinstance(item, str) for item in env):
        return None, None
    values = dict(item.split("=", 1) for item in env if "=" in item)
    cwd = fields.get("worktree")
    if (not values.get("LEDGER_DIR") or os.path.realpath(values["LEDGER_DIR"]) != os.path.realpath(ledger)
            or values.get("LEDGER_AS") != task["id"] or not cwd
            or not isinstance(rec.get("cwd"), str) or os.path.realpath(rec["cwd"]) != os.path.realpath(cwd)):
        return None, None
    # rex-agents records no profile: cos start passes it as COS_PROFILE.
    return record_conversation(rec), values.get("COS_PROFILE") or None


def remember_worker(ledger, task):
    fields = task["fields"]
    lead, profile = task_worker(ledger, task)
    if not lead or (lead == fields.get("conv") and profile == fields.get("lead_profile")):
        return True
    before = fields.get("conv") or ""
    conditions = {"lead": task.get("lead") or "", "owner": fields["owner"], "conv": before,
                  "worktree": fields["worktree"]}
    args = [arg for key, value in conditions.items() for arg in ("--if", f"{key}={value}")]
    try:
        done = subprocess.run(["ledger", "set", task["id"], "--as", "directory", *args,
                               f"conv={lead}", f"lead_profile={profile or ''}"],
                              env=dict(os.environ, LEDGER_DIR=str(ledger)), capture_output=True,
                              stdin=subprocess.DEVNULL, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0




if __name__ == "__main__":
    # cos start and cos close have confirmed the launch/pane before invoking this.
    task = json.loads(sys.stdin.read())
    ledger = os.environ.get("LEDGER_DIR")
    if ledger and task.get("fields", {}).get("owner") == sys.argv[1] and not remember_worker(ledger, task):
        print(f"cos directory: could not record the identity of {task['id']}", file=sys.stderr)
        sys.exit(1)
