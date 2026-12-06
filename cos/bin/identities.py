"""Native conversation identities shared by the worker lifecycle and directory."""
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

# The asker's agent session: a nested claude refuses CLAUDECODE, and a headless claude (a teammate,
# cos improve's miner) is no lead, chief or child session.
SESSION_ENV = ("CLAUDECODE", "CLAUDE_PID", "CLAUDE_EFFORT", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_EXECPATH",
               "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_BRIDGE_SESSION_ID", "CLAUDE_CODE_SESSION_ATTENDED",
               "CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_MESSAGING_TOKEN", "CLAUDE_CODE_CHILD_SESSION",
               "CLAUDE_CODE_CHILD_NOTES_DIR", "COS_ROLE", "COS_PROFILE", "LEDGER_AS", "LEDGER_DIR",
               "CODEX_THREAD_ID", "ANTIGRAVITY_CONVERSATION_ID")
# Each harness cos runs a chief or a lead on, keyed by its kind (the conversation's prefix, the agent name Reason and
# rex-agents use), in the order a caller is found (a Codex or Claude Code session started from an Antigravity shell
# inherits its id). env: the variable that carries its conversation id in the session's shell. cli: its command, the
# name `cos chief --harness` takes and chief.json records. preset_id: cos names a new chief's conversation at launch;
# without it the chief's SessionStart hook records it (on every harness the hook records a new one, as after a
# /clear). stop: the decision a Stop hook answers to refuse a stop.
# unclean_end: the SessionEnd reasons that are no clean exit (a closed Claude Code pane gives other; Codex fires
# SessionEnd, with other, only on /quit and Ctrl-C, never on SIGTERM, SIGHUP or a closed pane). README's Harnesses
# has the rest of the contract; tests/test_harness_contract.py runs over this.
HARNESSES = {
    "codex": {"env": "CODEX_THREAD_ID", "cli": "codex", "preset_id": False, "stop": "block", "unclean_end": ()},
    "claude-code": {"env": "CLAUDE_CODE_SESSION_ID", "cli": "claude", "preset_id": True, "stop": "block",
                    "unclean_end": ("other",)},
    "antigravity": {"env": "ANTIGRAVITY_CONVERSATION_ID", "cli": "agy", "preset_id": False, "stop": "continue",
                    "unclean_end": ()},
}
ID_ENV = tuple(h["env"] for h in HARNESSES.values())
OWNER = re.compile(rf"({'|'.join(HARNESSES)}):([^\s:]+)")
# Set to act as some conversation: Reason finds an Antigravity session's is_me only through them.
REASON_ENV = ("REASON_NETWORK_AGENT", "REASON_NETWORK_SESSION")


def current(env=None):
    """The calling conversation, <kind>:<id>, or ''."""
    env = os.environ if env is None else env
    return next((f"{kind}:{env[h['env']]}" for kind, h in HARNESSES.items() if env.get(h["env"])), "")


def conversation(value):
    return OWNER.fullmatch(value) if isinstance(value, str) else None


def owner_hash(owner):
    return hashlib.sha256(owner.encode()).hexdigest()[:16] if conversation(owner) else None


def as_conversation(owner, base=None):
    # shortcut: pass the native id until rex-agents has --owner.
    kind, conv = OWNER.fullmatch(owner).groups()
    env = {k: v for k, v in (os.environ if base is None else base).items()
           if k not in (*ID_ENV, *REASON_ENV, "CLAUDECODE")}
    env[HARNESSES[kind]["env"]] = conv
    if kind == "antigravity":
        env.update(zip(REASON_ENV, (kind, conv)))
    return env


def env_args(owner):
    """The arguments env(1) takes to run a command as owner, for the Bash scripts."""
    env = as_conversation(owner, {})
    return [a for k in (*ID_ENV, *REASON_ENV, "CLAUDECODE") if k not in env for a in ("-u", k)] + \
        [f"{k}={v}" for k, v in env.items()]


def rex_agents_dir():
    """rex-agents' state root: its worker records and its relayed permission requests."""
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "rex-agents"


def worker_record(owner, name):
    # shortcut: read the same record rex-agents resume uses until status exposes its identity.
    key = owner_hash(owner)
    if not key or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name):
        return {}
    path = rex_agents_dir() / "workers" / key / f"{name}.json"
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


def other_model(owner, name, model, effort):
    """The model and effort a resume of the worker reruns, from its record ("<model> at effort <effort>"), when they
    are not model and effort; None when they are, or when model, effort or the record's model is missing."""
    rec = worker_record(owner, name)
    ran = rec.get("model"), rec.get("effort")
    if not (model and effort and isinstance(ran[0], str) and ran[0]) or ran == (model, effort):
        return None
    return f"{ran[0]} at effort {ran[1]}"


def task_worker(ledger, task):
    fields = task["fields"]
    name = task.get("lead") or task["id"]
    rec = worker_record(fields.get("owner"), name)
    env = rec.get("env")
    if not isinstance(env, list) or not all(isinstance(item, str) for item in env):
        return None, None, None
    values = dict(item.split("=", 1) for item in env if "=" in item)
    cwd = fields.get("worktree")
    if (not values.get("LEDGER_DIR") or os.path.realpath(values["LEDGER_DIR"]) != os.path.realpath(ledger)
            or values.get("LEDGER_AS") != task["id"] or not cwd
            or not isinstance(rec.get("cwd"), str) or os.path.realpath(rec["cwd"]) != os.path.realpath(cwd)):
        return None, None, None
    # rex-agents records no profile: cos start passes it as COS_PROFILE. A record without permission_mode
    # (an older rex-agents, a Codex worker) gives None.
    mode = rec.get("permission_mode")
    return record_conversation(rec), values.get("COS_PROFILE") or None, mode if isinstance(mode, str) else None


def remember_worker(ledger, task, expect=None):
    """Records the conversation task's rex-agents record holds as its lead_conversation, while the task still has the
    lead, owner, lead_conversation and worktree it had when read. False when the ledger refused it, or, with expect,
    when that record names another conversation or none."""
    fields = task["fields"]
    lead, profile, mode = task_worker(ledger, task)
    if expect is not None and lead != expect:
        return False
    # The task records the mode the worker launched with when it is not bypassPermissions, for cos retro.
    had = fields.get("permission") or ""
    want = had if mode is None else "" if mode == "bypassPermissions" else mode
    permission = [f"permission={want}"] if want != had else []
    if not lead or (lead == fields.get("lead_conversation") and profile == fields.get("lead_profile") and not permission):
        return True
    before = fields.get("lead_conversation") or ""
    conditions = {"lead": task.get("lead") or "", "owner": fields["owner"], "lead_conversation": before,
                  "worktree": fields["worktree"]}
    args = [arg for key, value in conditions.items() for arg in ("--if", f"{key}={value}")]
    try:
        done = subprocess.run(["ledger", "set", task["id"], "--as", "directory", *args,
                               f"lead_conversation={lead}", f"lead_profile={profile or ''}", *permission],
                              env=dict(os.environ, LEDGER_DIR=str(ledger)), capture_output=True,
                              stdin=subprocess.DEVNULL, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def lstart(pid, timeout=None):
    """The start time ps prints for pid ('' when no such process), or None when ps cannot be read or takes over
    timeout seconds. exec keeps a process's pid and start time, so the pair names one process and a reused pid does
    not match: chief.json records it. TZ and the locale are fixed so every caller prints the same time."""
    try:
        done = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, timeout=timeout,
                              env=dict(os.environ, TZ="UTC", LC_ALL="C"))
    except (OSError, subprocess.TimeoutExpired):
        return None
    # ps exits 1 with no output for a pid it does not find.
    return done.stdout.strip() if done.returncode == 0 else "" if done.returncode == 1 and not done.stdout else None


def recorded_proc(pid, start, timeout=None):
    """How ps reads a process a record names by pid and start (chief.json's, for cos failover's adoption of a reopened
    chief): "same" when ps reads pid with that start, the one proof it is that process; "unresolved" when a process runs
    as pid and the record holds no start (its writer's own ps failed), so nothing tells whether it is that one; "gone"
    when no process runs as pid, or one with another start (the pid reused); None when ps cannot be read."""
    ps = lstart(pid, timeout)
    if ps is None:
        return None
    if ps and not start:
        return "unresolved"
    return "same" if ps and ps == start else "gone"


def current_ledger():
    if ledger := os.environ.get("LEDGER_DIR"):
        return ledger
    try:
        done = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                              capture_output=True, text=True, timeout=10)
        if done.returncode == 0:
            return Path(done.stdout.strip()) / "ledger"
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


if __name__ == "__main__":
    if sys.argv[1:2] == ["current"]:
        print(current(), end="")
        sys.exit(0)
    if sys.argv[1:2] == ["env"]:
        if len(sys.argv) != 3 or not conversation(sys.argv[2]):
            print(f"identities.py env: not a conversation: {sys.argv[2:]}", file=sys.stderr)
            sys.exit(2)
        print("\n".join(env_args(sys.argv[2])))
        sys.exit(0)
    # cos start and cos close have confirmed the launch/pane before invoking this.
    task = json.loads(sys.stdin.read())
    ledger = current_ledger()
    if ledger and task.get("fields", {}).get("owner") == sys.argv[1] and not remember_worker(ledger, task):
        print(f"cos directory: could not record the identity of {task['id']}", file=sys.stderr)
        sys.exit(1)
