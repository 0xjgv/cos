"""Whether the human runs this process: the check every cos decision passes (ledger decide, and through it cos decide,
cos queue --next and --serve, cos side), and the pids above it, where ledger decide --dialog looks for the chief; the
repos the human lets cos merge a PR of when verified (merge_repos), which ledger decide checks too; and the one form of
PR URL those checks and the merge take (pr_ref), and the key a PR's decisions are kept by (pr_id).

Runs under the system python3 (3.9); stdlib only.
"""

import json
import os
import re
import subprocess
from pathlib import Path

MARKERS = (("LEDGER_AS", "a lead"), ("CLAUDECODE", "a Claude Code session"),
           ("CODEX_THREAD_ID", "a Codex session"), ("ANTIGRAVITY_CONVERSATION_ID", "an Antigravity session"),
           ("COS_ROLE", "a cos agent"))
# An agent CLI's process name, exact: the Claude desktop app is "Claude".
AGENTS = {"claude", "codex", "agy"}
NO_TERMINAL = {"?", "??"}


def table():
    """Every process, {pid: (ppid, tty, name)}, from one ps; None when ps fails. Raises OSError or TimeoutExpired."""
    done = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,tty=,comm="], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=10)
    rows = {}
    for line in done.stdout.splitlines():
        # comm last, whole: it may hold spaces.
        cols = line.split(None, 3)
        if len(cols) == 4 and cols[0].isdigit() and cols[1].isdigit():
            rows[int(cols[0])] = (int(cols[1]), cols[2], os.path.basename(cols[3]))
    return rows if done.returncode == 0 else None


def lineage(rows, pid):
    """(pids, broken): pid and each parent above it in rows, up to pid 1; broken, the first pid whose row is missing or
    comes round again, else None."""
    pids = []
    while pid > 1:
        if pid in pids or pid not in rows:
            return pids, pid
        pids.append(pid)
        pid = rows[pid][0]
    return pids, None


def ancestors():
    """The pids above this process, up to pid 1; none when its process table cannot be read or traced."""
    try:
        rows = table()
    except (OSError, subprocess.TimeoutExpired):
        return set()
    pids, broken = lineage(rows or {}, os.getpid())
    return set() if broken else set(pids[1:])


def not_human(terminal=True):
    """None when the human runs this process, else why not: an agent marker set, an agent CLI among its ancestors, no
    controlling terminal (an agent's tool shell has none; terminal False skips this, for cos serve's own runs), or a
    process table that cannot be read."""
    marked = next((f"{key} is set ({who})" for key, who in MARKERS if os.environ.get(key)), None)
    if marked:
        return marked
    try:
        rows = table()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"its process table cannot be read ({exc})"
    pid = os.getpid()
    if rows is None or pid not in rows:
        return "its process table cannot be read"
    if terminal and rows[pid][1] in NO_TERMINAL:
        return "it has no terminal"
    pids, broken = lineage(rows, pid)
    agent = next((p for p in pids if rows[p][2] in AGENTS), None)
    if agent:
        return f"{rows[agent][2]} (pid {agent}) runs it"
    if broken:
        return f"pid {broken}'s parents cannot be traced"
    return None


def pr_ref(url):
    """(owner, repo, number) of url when it is exactly https://github.com/<owner>/<repo>/pull/<n>, no more: no query,
    fragment, trailing slash or second PR reference, so the repo the merge list admits is the one every read and the
    merge name; else None."""
    m = re.fullmatch(r"https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9._-]+)/pull/([1-9][0-9]{0,9})", url or "") \
        if isinstance(url, str) else None
    return (m[1], m[2], int(m[3])) if m and m[2] not in (".", "..") else None


def pr_id(url):
    """pr_ref's (owner, repo, number) with owner and repo lowercase, as GitHub matches them: the one key a decision on
    a PR is kept by; None for any URL pr_ref refuses."""
    ref = pr_ref(url)
    return (ref[0].lower(), ref[1].lower(), ref[2]) if ref else None


def merge_repos(ledger):
    """The repos whose PRs cos may merge when verified, each <owner>/<repo> in lowercase: merge_repos, comma-separated,
    in the machine.json beside the ledger directory ledger as found (the state root, for each of cos's ledgers; a
    ledger linked there from elsewhere takes the root's, not the one beside its target), but never a Corgea repo,
    listed or not; none when it is unset or cannot be read."""
    try:
        listed = json.loads((Path(os.path.abspath(ledger)).parent / "machine.json").read_text()).get("merge_repos")
    except (OSError, ValueError, AttributeError):
        return set()
    return repos(listed)


def repos(listed):
    """The repos a merge_repos value lists, each <owner>/<repo> in lowercase, never a Corgea one: none for off, null
    or anything but a string."""
    repos = {r.strip().lower() for r in listed.split(",")} if isinstance(listed, str) else set()
    return {r for r in repos if re.fullmatch(r"[^/\s]+/[^/\s]+", r) and not corgea(r)}


def corgea(repo):
    """Whether repo, <owner>/<repo> in any case, is Corgea's (its owner or its name corgea), whose PRs cos never
    merges."""
    return "corgea" in repo.strip().lower().split("/")
