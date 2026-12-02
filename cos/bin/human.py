"""Whether the human runs this process: the check every cos decision passes (ledger decide, and through it cos decide,
cos queue --next and --serve, cos side).

Runs under the system python3 (3.9); stdlib only.
"""

import os
import subprocess

MARKERS = (("LEDGER_AS", "a lead"), ("CLAUDECODE", "a Claude Code session"),
           ("CODEX_THREAD_ID", "a Codex session"), ("ANTIGRAVITY_CONVERSATION_ID", "an Antigravity session"),
           ("COS_ROLE", "a cos agent"))
# An agent CLI's process name, exact: the Claude desktop app is "Claude".
AGENTS = {"claude", "codex", "agy"}
NO_TERMINAL = {"?", "??"}


def not_human():
    """None when the human runs this process, else why not: an agent marker set, an agent CLI among its ancestors, no
    controlling terminal (an agent's tool shell has none), or a process table that cannot be read."""
    marked = next((f"{key} is set ({who})" for key, who in MARKERS if os.environ.get(key)), None)
    if marked:
        return marked
    try:
        done = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,tty=,comm="], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"its process table cannot be read ({exc})"
    rows = {}
    for line in done.stdout.splitlines():
        # comm last, whole: it may hold spaces.
        cols = line.split(None, 3)
        if len(cols) == 4 and cols[0].isdigit() and cols[1].isdigit():
            rows[int(cols[0])] = (int(cols[1]), cols[2], os.path.basename(cols[3]))
    pid = os.getpid()
    if done.returncode != 0 or pid not in rows:
        return "its process table cannot be read"
    if rows[pid][1] in NO_TERMINAL:
        return "it has no terminal"
    seen = set()
    while pid > 1:
        if pid in seen or pid not in rows:
            return f"pid {pid}'s parents cannot be traced"
        seen.add(pid)
        ppid, _, name = rows[pid]
        if name in AGENTS:
            return f"{name} (pid {pid}) runs it"
        pid = ppid
    return None
