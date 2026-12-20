#!/usr/bin/env python3
"""cos restart-stale: move each agent session that runs a stale Claude Code onto the installed one, at a safe point.

A session is a rex-agents worker pane on this machine (leads, role workers, poteto runners) or a ledger's chief in a Rex
pane. Claude Code's own registry, <config>/sessions/<pid>.json, gives its version and its state. A session is stale only
when the installed version is newer than its own; an older one, a flip back, leaves it as it is. A stale worker that has
been idle IDLE_S gets Claude Code's /restart typed into its prompt: the same process, pane and conversation, on the
installed binary, with no SessionEnd. cos starts leads without Remote Control, which /restart refuses, so a worker a
human attached it to gets no key, nor does one whose folder is gone. A stale chief idle IDLE_S exits and comes back by
`cos chief --resume` typed into its pane's shell (reopen_chief), so its Remote Control, the human's, comes back by
itself on the same link; each failure that leaves it down pops up the human with the line to run by hand, and a pass
killed after the /exit leaves that line in the ledger (OWED), which the next pass types (finish). A worker
cos cannot restart (Remote Control, its folder gone, a shell held SHELL_S, CAP failed tries, no /restart) is reported
once per session, installed version and kind: to the chief of the task it leads, else to the human by pop-up. A
session's record keeps its tries and what was reported per installed version, so a flip back and forth repeats
neither, and its tries RETRY_S apart on any version; it outlives a pass that misses its session (a failed pane read)
until the session is unseen FORGET_S.

cos restart-me, run by a Claude Code session in a Rex pane, asks for its own restart: it writes REQUEST to
<state root>/.sessions/restart-me/<sessionId>.json, unless one is pending, this machine's pass is off, or (without
--force) its last restart's RECEIPTS entry shows nothing a restart reloads has changed. Each pass first restarts each
requester on any version once idle REQUEST_IDLE_S. A worker's /restart counts once the registry's startedAt grows
(/restart rewrites it on the same pid, on the same version too), and the pass after sends `cos: restarted onto
<version>; continue: <note>` over Reason, never into the prompt. A chief (by its COS_ROLE or a ledger's chief.json) is
reopened as the stale pass reopens it, with that line as its first prompt, and its request is then done; one no
chief.json names, or names with no pane, waits. A prompt that reaches the session after it asked drops the request. A
worker with Remote Control or no folder has its request given up at once; any request gets CAP tries within
REQUEST_TTL_S, and none after a FINAL refusal; then the chief of the task it leads or the human is told. The stale pass
leaves a session with a request alone. `cos restart-me --fresh "<handoff>"`, a chief's alone and asked whatever
RECEIPTS shows, has the pass reopen it with `cos chief --fresh` instead, its first prompt naming the conversation it
left, that one's transcript and the handoff; it is done once the pane's Claude Code runs the new conversation its
chief.json records, and a /restart in place does not do it; while another process its chief.json records runs, it
is given up with no key, since cos chief --fresh would refuse to start. A restart reloads the Claude Code binary,
plugins, skills, settings files and hook code; /restart keeps the appended system prompt (a lead's terms) as launched,
and a session cos launched with `cos terms --hook` is pointed at its current terms on restart and compaction when they
changed; a chief's reopen renders its terms anew."""
import fcntl
import json
import os
import re
import signal
import sys
import tempfile
import time
from contextlib import contextmanager, suppress
from datetime import datetime, timezone
from pathlib import Path

import actions
import deliver
import effects
import identities
import machine
import revive
from claim import ancestors, state_root
from deliver import popup
from revive import now, records

USAGE = "usage: cos restart-stale [--dry-run] [--name <worker>] | cos restart-stale --auto"
ME_USAGE = 'usage: cos restart-me [--force] ["<note>"] | cos restart-me --fresh "<handoff>"'
CLAUDE = Path.home() / ".local/bin/claude"
# The safe point: Claude Code's registry status idle, unchanged this long. Every other status waits, with its why.
IDLE_S = 120
BUSY = {"busy": "mid-turn", "shell": "a background shell or Monitor runs", "waiting": "waits on a human"}
CAP, RETRY_S = 3, 600  # tries per session and installed version, this far apart; then it waits for a human
SHELL_S = 3600  # a worker whose status stays shell this long is reported: it never reaches idle by itself
FORGET_S = 86400  # a session's record outlives passes that miss it this long: one failed read must not re-alert
STEP_S, ANSWER_S, RESTART_S = 0.5, 10, 30
EXIT_S = 30  # how long a session has to exit after /exit, and its pane to close or show its shell
START_S = 30  # how long a chief's resume line has to bring it back
PROMPT = "\N{HEAVY RIGHT-POINTING ANGLE QUOTATION MARK ORNAMENT}"  # ❯, Claude Code's prompt
UNKNOWN = "Unknown command: /restart"  # Claude Code without /restart: a binary outside its native install root, say
# Launched with a flag /restart cannot carry over (--append-system-prompt-file, a tool allowlist, restricted settings).
PINNED = "Can't switch to the new version from inside this session"
CANNOT = f"its Claude Code has no /restart ({UNKNOWN}); restart it by hand"
FLAGS = (f"its launch flags rule out /restart ({PINNED}); exit it and start it again, with --continue to keep the "
         "conversation")
FINAL = {UNKNOWN: CANNOT, PINNED: FLAGS}  # the replies no retry changes, and the why each gives
REMOTE = ("Remote Control is connected, which /restart refuses; disconnect it with /remote-control in its pane, or "
          "restart it by hand")
# A restart-me request, one file per conversation: its Claude Code pid, the registry's startedAt (ms) when it asked,
# its pane {session, block}, the note to send after, when it asked (epoch s), its transcript's size then, its tries and
# the last failed one's why. Read with a default, since a request from before them has none: config, its Claude Code
# config dir; chief, whether its COS_ROLE is chief; final, a FINAL refusal's why, once one came; and fresh, true in a
# chief's --fresh request, whose note is its handoff.
REQUEST = ("conv", "pid", "started", "pane", "note", "at", "offset", "tries", "why")
REQUEST_IDLE_S = 5  # a requester ended its turn after asking: this short an idle is its safe point
REQUEST_TTL_S = 1800  # a request not done in this long is dropped, and its chief or the human told
NOTE_MAX = 500
# A transcript line of type user that starts no turn of its own: a local command (/restart, /remote-control) and its
# output, and a background task's notice.
NO_TURN = ("<command-name>", "<local-command-", "<task-notification>")
# The last restart of each conversation: {conv: {started, version, at, reloads}}, beside the requests.
RECEIPTS = "receipts.json"
# In the ledger from a chief's /exit until it is back or the human was told: the line that brings it back, its pane,
# process, conversation and config dir, what a pop-up opens with, when it was written, and why no pass may type line
# ("" while one may; none does OWED_S after it was written, when the pane may be in the human's hands).
OWED, OWED_KEYS = "chief.reopen.json", ("line", "pane", "pid", "start", "sid", "config", "fresh", "stuck", "at", "why")
OWED_S = 300


def sleep(s):
    time.sleep(s)


def installed():
    """The version ~/.local/bin/claude points at, or None when it is no versions/<v> link."""
    target = Path(os.path.realpath(CLAUDE))
    return target.name if target.parent.name == "versions" and target.is_file() else None


def registry(pid, config=None):
    """Claude Code's registry entry for its process pid, under config or the first of actions.homes() with one,
    or None."""
    for home in [config] if config else actions.homes():
        try:
            reg = json.loads((Path(home) / "sessions" / f"{pid}.json").read_text())
        except (OSError, ValueError):
            continue
        if isinstance(reg, dict) and reg.get("pid") == pid and isinstance(reg.get("sessionId"), str):
            return reg
    return None


def processes():
    """{pid: (ppid, start, command)} of each process ps lists, zombies left out, start as identities.lstart prints it;
    None when ps cannot be read."""
    ok, out, _ = effects.run("ps", "-A", "-o", "pid=,ppid=,stat=,lstart=,command=", timeout=60,
                             env=dict(os.environ, TZ="UTC", LC_ALL="C"))
    if not ok:
        return None
    found = {}
    for line in out.splitlines():
        m = re.fullmatch(r"\s*(\d+)\s+(\d+)\s+(\S+)\s+(\w+ \w+ +\d+ [\d:]+ \d+)\s*(.*)", line)
        if m and not m[3].startswith("Z"):
            found[int(m[1])] = int(m[2]), m[4], m[5]
    return found


def leftovers(conv, worktree, kept=None):
    """What cos close stops of a task whose lead is the conversation conv and whose worktree is worktree (either may be
    ''), as {pid: start}: each Claude Code process whose registry entry, under each of actions.homes(), names conv or a
    cwd in worktree, with all its descendants; each process whose cwd is in worktree, or whose cwd or command line names
    conv's scratchpad, <tmp>/claude-<uid>/<project>/<sessionId> (a server or a `tail -F` loop its lead left behind);
    and each of kept, {pid: start}, that still runs with that start (the lead's tree, read before its pane closed).
    Never this process or its ancestors. A worktree that is a repository's main checkout (its .git a directory) matches
    nothing: the chief and the human work there. A registry entry outlives a killed process and its pid can be reused:
    a process that started after the entry's startedAt is another one. None when ps or lsof cannot be read."""
    procs = processes()
    read, cwds, _ = effects.run("lsof", "-a", "-d", "cwd", "-Fpn", timeout=60)
    if procs is None or not read:
        return None
    cwd, pid = {}, None
    for line in cwds.splitlines():
        if line[:1] == "p":
            pid = int(line[1:])
        elif line[:1] == "n" and pid:
            cwd[pid] = line[1:]
    wt = os.path.realpath(worktree) + "/" if worktree and not os.path.isdir(os.path.join(worktree, ".git")) else None
    sid = actions.CONV.fullmatch(conv)
    pad = re.compile(rf"/claude-{os.getuid()}/[^/]+/{re.escape(sid[1])}(?![\w-])") if sid else None

    def inside(path):  # path is real, as lsof prints it
        return bool(wt) and (path + "/").startswith(wt)
    found = {p for p, start in (kept or {}).items() if p in procs and procs[p][1] == start}
    found |= {p for p, c in cwd.items() if p in procs and (inside(c) or pad and pad.search(c))}
    found |= {p for p, (_, _, command) in procs.items() if pad and pad.search(command)}
    leads = []
    for home in actions.homes():
        for f in Path(home).glob("sessions/*.json"):
            reg = registry(int(f.stem), home) if f.stem.isdigit() else None
            if not reg or reg["pid"] not in procs or not (
                    f"claude-code:{reg['sessionId']}" == conv
                    or isinstance(reg.get("cwd"), str) and inside(os.path.realpath(reg["cwd"]))):
                continue
            try:
                began = datetime.strptime(procs[reg["pid"]][1], "%a %b %d %H:%M:%S %Y")
            except ValueError:
                continue
            if began.replace(tzinfo=timezone.utc).timestamp() <= started(reg) / 1000:
                leads.append(reg["pid"])
    mine, children = ancestors() | {os.getpid()}, {}
    for p, (parent, _, _) in procs.items():
        children.setdefault(parent, []).append(p)
    tree = set()
    while leads:  # each lead's tree; an ancestor's holds this process
        p = leads.pop()
        if p not in tree and p not in mine:
            tree.add(p)
            leads += children.get(p, [])
    return {p: procs[p][1] for p in sorted((found | tree) - mine)}


def close(verb, conv, worktree, kept):
    """cos close's stop of what is left of a lead (leftovers), run by cos/bin/close.py; kept: JSON, {pid: start}.
    leftovers prints them as that JSON, a later call's kept. stop sends each TERM, and what still runs 3 s later KILL,
    each only to a pid that ps, read just before, shows with the start it was found with, so a pid the system gave to
    another process since gets none; it prints how many it stopped, or the pids still running after the KILL and
    returns 3. 2 when ps or lsof cannot be read."""
    kept = {int(p): start for p, start in json.loads(kept).items()}
    found = leftovers(conv, worktree, kept)
    if found is None:
        return 2
    if verb == "leftovers":
        print(json.dumps(found))
        return 0
    kept.update(found)  # a child its lead's end leaves to PID 1 is out of the tree walk's reach

    def kill(procs, sig):
        live = processes() or {}
        for p, start in procs.items():
            if p in live and live[p][1] == start:
                try:
                    os.kill(p, sig)
                except OSError:
                    pass
    left = found
    kill(left, signal.SIGTERM)
    for _ in range(16):  # 3 s
        if not left:
            break
        sleep(0.2)
        left = leftovers(conv, worktree, kept)
        if left is None:
            return 2
    if left:
        kill(left, signal.SIGKILL)
        sleep(0.2)
        left = leftovers(conv, worktree, kept)
        if left is None:
            return 2
    print(" ".join(map(str, left)) if left else len(found))
    return 3 if left else 0


def home_of(pid, config=None):
    """The session's config dir: config, else the one of actions.homes() that holds its registry entry, or None."""
    if config:
        return Path(config)
    return next((Path(h) for h in actions.homes() if (Path(h) / "sessions" / f"{pid}.json").is_file()), None)


def vim(pid, config=None):
    """Whether the session's prompt has vim keys: editorMode in the user settings of its config dir. shortcut:
    project, local and --settings files are not read; read them when a session sets editorMode there."""
    home = home_of(pid, config)
    try:
        return bool(home) and json.loads((home / "settings.json").read_text()).get("editorMode") == "vim"
    except (OSError, ValueError, AttributeError):
        return False


def reloads(pid, config=None):
    """What a restart would load anew, as mtimes (ns, None for a missing file): the user settings and installed plugins
    of the session's config dir, and cos itself. The session's dir, not each of actions.homes(): cos serve and the
    session have different homes, and Claude Code reads its own dir alone. shortcut: project settings and skills
    outside plugins are not read; `cos restart-me --force` asks anyway after a change to one of them."""
    home = home_of(pid, config)
    files = [home / "settings.json", home / "plugins" / "installed_plugins.json"] if home else []
    stamps = []
    for f in [*files, Path(__file__)]:
        try:
            stamps.append(f.stat().st_mtime_ns)
        except OSError:
            stamps.append(None)
    return stamps


def transcript(pid, config=None):
    """The session's transcript, <config>/projects/<dir>/<sessionId>.jsonl in its config dir (home_of), or None: a
    session moved between accounts left an older copy in the account it left."""
    home = home_of(pid, config)
    sid = (registry(pid, home) or {}).get("sessionId") if home else None
    return next(home.glob(f"projects/*/{sid}.jsonl"), None) if sid else None


def binary(pid):
    """The versions/<v> the process runs, from lsof, or None."""
    ok, out, _ = effects.run("lsof", "-p", str(pid), "-Fn", timeout=effects.PANE_READ_S)
    found = {line.rsplit("/", 1)[1] for line in out.splitlines() if ok and "/claude/versions/" in line}
    return found.pop() if len(found) == 1 else None


def hung(pid):
    """(command, seconds) of the oldest shell the Claude Code process pid runs for its Bash tool or Monitor, by ps, the
    command cut to 120 characters; None when ps shows none. Claude Code 2.1.335 runs each as `<shell> -c source
    <snapshot> ... && eval '<command>' < /dev/null && pwd -P >| ...`, and its MCP servers are children too, so only
    that form counts."""
    ok, out, _ = effects.run("ps", "-A", "-o", "ppid=,etime=,command=", timeout=effects.PANE_READ_S)
    found = []
    for line in out.splitlines() if ok else []:
        m = re.fullmatch(r"\s*(\d+)\s+(?:(\d+)-)?(?:(\d+):)?(\d+):(\d+)\s+.*? && eval '(.*)' < /dev/null.*", line)
        if m and m[1] == str(pid):
            days, hours, mins, secs = (int(n or 0) for n in m.group(2, 3, 4, 5))
            found.append((((days * 24 + hours) * 60 + mins) * 60 + secs, m[6].replace("'\"'\"'", "'")))
    if not found:
        return None
    age, command = max(found)
    return command[:120], age


def rex(pane, *args):
    return effects.run("rex", "--autostart=false", *args[:1], "-s", pane["session"], "-b", pane["block"], *args[1:],
                       timeout=effects.PANE_READ_S)


def foreground(pane):
    """The pid of the Claude Code process in the pane's foreground, or None."""
    ok, out, _ = effects.run("rex", "--autostart=false", "block", "call", "-s", pane["session"], "-b", pane["block"],
                             "process", timeout=effects.PANE_READ_S)
    try:
        fg = json.loads(out).get("foreground") or {} if ok else {}
    except (ValueError, AttributeError):
        return None
    return fg.get("pid") if "/claude/versions/" in str(fg.get("path")) and isinstance(fg.get("pid"), int) else None


def screen(pane):
    ok, out, _ = rex(pane, "capture", "--trim")
    return out if ok else ""


def vt(pane):
    ok, out, _ = rex(pane, "capture", "--trim", "--format=vt")
    return out if ok else ""


def undim(text):
    """VT capture to plain text without its dim runs (SGR 2): Claude Code draws its placeholder and its suggested
    next prompt dim on the prompt line, where a plain capture cannot tell them from typed text."""
    out, dim, at = [], False, 0
    for m in re.finditer(r"\x1b\]([^\x07\x1b]*)(?:\x07|\x1b\\)|\x1b\[([0-?]*)[ -/]*([@-~])", text):
        if not dim:
            out.append(text[at:m.start()])
        at = m.end()
        params, final = m.group(2) or "", m.group(3)
        if final == "m":
            codes = (params or "0").split(";")
            i = 0
            while i < len(codes):
                if codes[i] in ("38", "48", "58"):  # a color: 5;n or 2;r;g;b follows, no attribute
                    i += 3 if codes[i + 1:i + 2] == ["5"] else 5
                    continue
                dim = True if codes[i] == "2" else False if codes[i] in ("", "0", "22") else dim
                i += 1
        elif final == "C" and not dim and params.isdigit():
            out.append(" " * int(params))
        elif final == "C" and not dim and not params:
            out.append(" ")
    if not dim:
        out.append(text[at:])
    return "".join(out)


def prompt(pane):
    """What is typed on the session's prompt, or None when no prompt shows."""
    rows = vt(pane).rstrip("\n").split("\n")
    at = prompt_row([undim(r) for r in rows])
    return None if at is None else undim(rows[at])[len(PROMPT):].replace("\xa0", " ").strip()


def rex_send(pane, text):
    return rex(pane, "send", text)[0]


def rex_key(pane, key):
    rex(pane, "send-key", key)


def tell(conv, text):
    address = effects.conversation_address(conv)
    return isinstance(address, str) and bool(address) and effects.run(effects.REASON, "send", address, text,
                                                                       timeout=60)[0]


def session(reg, pane, kind, config=None):
    """config: the session's Claude Code config dir, when actions.homes() may not hold it."""
    return {"pid": reg["pid"], "conv": f"claude-code:{reg['sessionId']}", "name": reg.get("name") or "?",
            "version": reg.get("version"), "status": reg.get("status"), "waiting": reg.get("waitingFor"),
            "since": (reg.get("statusUpdatedAt") or 0) / 1000 or None, "pane": pane, "kind": kind, "config": config,
            "remote": bool(reg.get("bridgeSessionId")), "cwd": reg.get("cwd")}


def newer(to, version):
    """Whether the installed version to is newer than a session's version, by dotted numbers; one that is not numbers
    is newer when it differs. An older one never is."""
    if not to or not version:
        return False
    try:
        return tuple(map(int, to.split("."))) > tuple(map(int, version.split(".")))
    except ValueError:
        return to != version


def verdict(s, to, t):
    """current, restart, or "wait: <why>": the one place that says when a session is safe."""
    if not newer(to, s["version"]):
        return "current"
    return settled(s, t, IDLE_S) or "restart"


def blocked(s):
    """(kind, why) of what keeps any key from restarting the worker s, else None: its folder gone, where /restart
    answers "Can't restart this session here. Its folder, <cwd>, can't be found", which no disconnect changes, or
    Remote Control a human attached."""
    if isinstance(s["cwd"], str) and s["cwd"] and not os.path.isdir(s["cwd"]):
        return "orphan", f"its folder, {s['cwd']}, is gone, so it is orphaned; close it with cos close"
    if s["remote"]:
        return "remote", REMOTE
    return None


def settled(s, t, need):
    """None when the session's registry has said idle for need seconds, else "wait: <why>"."""
    if s["status"] in BUSY:
        return f"wait: {BUSY[s['status']]}" + (f" ({s['waiting']})" if s["waiting"] else "")
    if s["status"] != "idle":
        return f"wait: status {s['status']!r} is not idle"
    if not s["since"]:
        return "wait: its registry says idle but not since when"
    if t - s["since"] < need:
        return f"wait: idle {int(t - s['since'])} s of {need}"
    return None


def rule(line):
    line = line.strip()
    return len(line) > 10 and line[0] == "─" and line[-1] == "─"


def prompt_row(lines):
    """The index of the prompt (Claude Code's ❯), the one line between the screen's last two rules, or None when no
    prompt shows there (a dialog is open, or the text wraps)."""
    rules = [i for i, line in enumerate(lines) if rule(line)]
    if len(rules) < 2 or rules[-1] - rules[-2] != 2 or not lines[rules[-2] + 1].startswith(PROMPT):
        return None
    return rules[-2] + 1


def prompt_line(text):
    """The text on the prompt, or None when no prompt shows."""
    lines = text.rstrip("\n").splitlines()
    at = prompt_row(lines)
    return None if at is None else lines[at][len(PROMPT):].replace("\xa0", " ").strip()


def ready(pane, pid, config=None):
    """None when the session is idle with a prompt showing, else why not."""
    reg = registry(pid, config)
    if not reg:
        return "its registry entry is gone"
    if reg.get("status") != "idle" or reg.get("waitingFor"):
        return f"it is {reg.get('status')}" + (f" ({reg['waitingFor']})" if reg.get("waitingFor") else "")
    text = screen(pane)
    if prompt_line(text) is None:
        return "no prompt shows"
    # The mode label, below the prompt. Claude Code 2.1.332 labels vim's insert mode only: in normal mode each typed
    # letter is a command (o opens a line).
    lines = text.splitlines()
    footer = "\n".join(lines[max(i for i, line in enumerate(lines) if rule(line)) + 1:])
    if "-- NORMAL --" in footer or vim(pid, config) and "-- INSERT --" not in footer:
        return "its prompt is in vim normal mode"
    return None


def type_command(pane, pid, text, check=None, record=lambda: None):
    """(entered, why, keyed): types text into an idle session's prompt and presses Enter only when the session is idle again
    and its prompt reads exactly text. Any other state gets no further key: a key would answer a dialog that opened
    in between (Enter approves a permission prompt, Esc cancels the tool call and the turn). keyed: whether any key
    went to the pane. check: None when the session is idle with a prompt showing, else why not (Claude Code's
    registry by default). record: called right before Enter."""
    check = check or (lambda: ready(pane, pid))
    why = check()
    if why:
        return False, why, False
    line = prompt(pane)
    if line is None:
        return False, "no prompt shows", False
    if line not in ("", text):
        return False, f"its prompt holds other text: {line[:60]!r}", False
    keyed = line == ""
    if keyed:
        rex_send(pane, text)
        sleep(STEP_S)
    why = check()
    line = None if why else prompt(pane)
    if why or line != text:
        why = f"after typing {text}, " + (why or f"its prompt reads {line!r}")
        return False, why + (erase(pane, text, check) if keyed else ""), keyed
    record()
    rex_key(pane, "enter")
    return True, "", True


def erase(pane, text, check):
    """After a failed type of text, Backspace over the prompt when it holds a piece of text, so the session is left
    as found; what to add to the why. Only once the session is ready again by type_command's check (a key would
    answer a dialog), and never over other text: a human's."""
    if not until(lambda: check() is None, ANSWER_S):
        return f"; {text!r} may be left in its prompt"
    line = prompt(pane)
    if line is None:
        return "; its prompt cannot be read"
    if line not in text:
        return f"; its prompt holds {line!r}, left alone"
    for _ in line:
        rex_key(pane, "backspace")
    sleep(STEP_S)
    left = prompt(pane)
    return "" if left == "" else f"; after erasing, its prompt reads {left!r}"


def until(check, seconds):
    end = now() + seconds
    while True:
        got = check()
        if got or now() >= end:
            return got
        sleep(STEP_S)


def onto(pid, to):
    """The stale pass's landed check: the same process runs version to, by lsof and by its own registry."""
    return lambda: binary(pid) == to and (registry(pid) or {}).get("version") == to


def started(reg):
    """The registry's startedAt (ms): /restart rewrites it larger on the same pid, on the same version too."""
    value = (reg or {}).get("startedAt")
    return value if isinstance(value, int) else 0


def attempt(s, landed):
    """(entered, why, keyed, reply): /restart typed and entered; reply "landed" once landed() says so, else one of
    FINAL once Claude Code writes it to the session's transcript, else None. landed() first: a re-exec'd session can
    redraw old replies. The transcript, not the screen: a screen wraps a reply and scrolls an old one off."""
    pane, pid = s["pane"], s["pid"]
    check = lambda: ready(pane, pid, s["config"])
    log = transcript(pid, s["config"])
    try:
        at = log.stat().st_size if log else 0
    except OSError:
        log = None
    ok, why, keyed = type_command(pane, pid, "/restart", check)
    if not ok:
        return False, why, keyed, None

    def reply():
        if landed():
            return "landed"
        try:
            with open(log, "rb") as f:
                f.seek(at)
                new = f.read().decode("utf-8", "replace")
        except (OSError, TypeError):
            return None
        return next((m for m in FINAL if m in new), None)
    return True, "", True, until(reply, RESTART_S)


def restart(s, landed, goal):
    """(ok, why, keyed): /restart, ok once landed() says it took; why is FINAL's when Claude Code will not. goal: what
    landed() waits for, as why words it ("on 2.1.333")."""
    ok, why, keyed, got = attempt(s, landed)
    if not ok:
        return False, why, keyed
    if got == "landed":
        return True, "", True
    if got in FINAL:
        return False, FINAL[got], True
    line = next((l.strip() for l in screen(s["pane"]).splitlines() if "restart" in l.lower() and "⎿" in l), "")
    return False, f"still not {goal} after {RESTART_S} s" + (f": {line}" if line else ""), True


def chief_record(ledger):
    """The ledger's chief.json, or {} when it holds no record."""
    try:
        rec = json.loads((Path(ledger) / "chief.json").read_text())
    except (OSError, ValueError):
        return {}
    return rec if isinstance(rec, dict) else {}


@contextmanager
def reopening(ledger):
    """Ledger's chief.reopen.lock, or None while another pass holds it: two passes that reach one ledger, linked into
    another state root, would each type its line into the Claude Code the other's started."""
    with open(Path(ledger) / "chief.reopen.lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock = None
        yield lock


def reopen_chief(s, text, stuck, to=None, fresh=False):
    """(ok, why, entered): the chief s (chief_sessions') exits and comes back on its conversation, or with fresh on a
    new one, as /restart cannot while Remote Control is connected, which a chief's is the human's to keep: /exit typed
    at a safe point (type_command) while its own process is its pane's foreground, then bring_back, with
    revive.chief_line, text as its first prompt, under its own config. entered: whether /exit was. Its OWED record is
    on disk before the Enter, so a later pass brings back the chief this one leaves down when it is killed."""
    pane, pid, sid, config = s["pane"], s["pid"], s["conv"].split(":", 1)[1], s["config"]
    # The default account is no CLAUDE_CONFIG_DIR: CLAUDE_CONFIG_DIR=~/.claude is another, unconfigured one.
    default = not config or Path(config) == Path.home() / ".claude"
    line = revive.chief_line(s["ledger"], chief_record(s["ledger"]), None if fresh else sid, text,
                             "" if default else config)
    owed = Path(s["ledger"]) / OWED
    with reopening(s["ledger"]) as mine:
        if not mine or owed.exists():
            return False, "an earlier pass's reopen is not settled" if mine else "another pass is reopening it", False

        def check():  # a suspended chief has another program in front of it, which a key would reach instead
            if foreground(pane) != pid:
                return f"its pane's foreground is not its Claude Code (pid {pid})"
            return ready(pane, pid, config)
        rec = {"line": line, "pane": pane, "pid": pid, "start": s["start"], "sid": sid, "config": config,
               "fresh": fresh, "stuck": stuck, "at": now(), "why": ""}
        ok, why, _ = type_command(pane, pid, "/exit", check, lambda: store(owed, rec))
        if not ok:
            return False, why, False
        return bring_back(s["ledger"], rec, to)


def bring_back(ledger, rec, to=None, later=False):
    """(ok, why, True): once the process of the chief rec (OWED) ended and its pane shows its shell, rec's line typed
    there. ok once a Claude Code process in its pane runs that conversation, or with fresh the one chief.json then
    records, once that is not the old one; why names its version when to is given and it runs another. Each failure
    leaves the chief down, so it pops up the human: stuck, then why and the line to run by hand; for a chief that has
    not exited, to run once its pane shows its shell with fresh, else to look at its pane. later: a pass after the one
    that typed /exit types the line only if none typed it or popped up, within OWED_S; any live chief is ok."""
    owed, pane, fresh = Path(ledger) / OWED, rec["pane"], rec["fresh"]

    def down(why, then=f". By hand: {rec['line']}"):
        with suppress(OSError):  # a full disk must not stop the pop-up
            store(owed, dict(rec, why=why))
        if popup(f"{rec['stuck']}, but {why}{then}"):
            owed.unlink(missing_ok=True)
        return False, why, True

    def back():  # its registry, once a Claude Code in its pane runs the conversation it comes back on
        fg = foreground(pane)
        reg = registry(fg, rec["config"]) if fg else None
        if not reg:
            return None
        if fresh:  # cos chief --fresh records the conversation it starts in chief.json
            new = reg["sessionId"] != rec["sid"] and reg["sessionId"] == chief_record(ledger).get("conv")
            return reg if new else None
        return reg if reg["sessionId"] == rec["sid"] else None
    late = lambda: now() - rec["at"] > OWED_S
    exited = until(lambda: not alive(rec["pid"], rec["start"]), EXIT_S)
    if later and not exited and not late():
        return False, "it has not exited yet, so the next pass looks again", True
    found = until(lambda: "chief" if later and chief_sessions(ledger) else
                  "shell" if exited and not rec["why"] and not (later and running(chief_record(ledger)))
                  and effects.husk(pane) else "", EXIT_S if exited else 0)
    if found == "chief":
        owed.unlink(missing_ok=True)
        return True, "", True
    if not exited:
        return down(f"it has not exited after {EXIT_S} s",
                    f"; once its pane shows its shell, run by hand: {rec['line']}" if fresh else "; look at its pane.")
    if late() or not found:
        return down(rec["why"] or (f"that was over {OWED_S // 60} min ago" if late() else
                                   "its pane shows no shell to reopen it in"))
    store(owed, dict(rec, why="the pass that typed its line, maybe still on its prompt, ended before it was back"))
    if rex_send(pane, rec["line"]):
        rex_key(pane, "enter")
    reg = until(back, START_S)
    if not reg:
        return down(("cos chief --fresh did not bring it back on a new conversation" if fresh else
                     "cos chief did not bring it back") + f" in {START_S} s")
    owed.unlink(missing_ok=True)
    version = reg.get("version")
    return True, "" if not to or version == to else f"it came back on Claude Code {version}, not {to}", True


def finish(ledger, to):
    """Bring back the chief an earlier pass left down in ledger, by its OWED record; whether that failed."""
    owed, ok, why = Path(ledger) / OWED, False, "its record does not parse"
    with reopening(ledger) as mine:
        if not mine or not owed.exists():
            return False
        rec, head = read(owed, OWED_KEYS), chief_record(ledger)
        if rec:
            ok, why, _ = bring_back(ledger, rec, to, later=True)
        elif popup(f"cos restart-stale: a pass that ended early may have left the chief of {ledger} down, but {why}: "
                   f"{owed.read_bytes()!r}. If it is down, by hand: "
                   + revive.chief_line(ledger, head, head.get("conv"), "", head.get("config") or "")):
            owed.unlink(missing_ok=True)
    print(f"{Path(ledger).name}: the chief an earlier pass was restarting is {'back' if ok else 'not back'}"
          + (f": {why}" if why else ""))
    return not ok


def alive(pid, start):
    """Whether pid is the process that started at start (identities.lstart), so a reused pid is not: chief.json's start,
    say. A pid ps cannot read is not alive."""
    return bool(start) and identities.lstart(pid) == start


def chiefs():
    """Each ledger's live chief processes, as sessions."""
    return [s for ledger in effects.ledgers()[1] for s in chief_sessions(ledger)]


def running(rec):
    """The processes the chief.json record rec holds that still run, each by its pid and the start it had."""
    return [p for p in rec.get("procs") or [] if isinstance(p, dict) and isinstance(p.get("pid"), int)
            and alive(p["pid"], str(p.get("start")))]


def chief_sessions(ledger):
    """The ledger's live chief processes, from <ledger>/chief.json, as sessions with their ledger and start."""
    rec = chief_record(ledger)
    found = []
    for proc in running(rec):
        # Its registry names the conversation it runs now; chief.json's can predate a /clear.
        config = proc.get("config") or rec.get("config")
        reg = registry(proc["pid"], config)
        # Rex sets REX_BLOCK in a pane but not REX_SESSION, so chief.json's session is mostly null; Rex takes a
        # block ID wherever a session goes.
        pane = {"session": proc.get("session") or proc["pane"], "block": proc["pane"]} if proc.get("pane") else None
        if reg:
            found.append(dict(session(reg, pane, "chief", config), ledger=str(ledger), start=str(proc["start"])))
    return found


def workers(name=None, timeout=None):
    """This machine's rex-agents panes running Claude Code, as sessions; None when rex-agents cannot be read within
    timeout (effects.live_workers')."""
    live = effects.live_workers(timeout=timeout)
    if live is None:
        return None
    found = []
    for w in live:
        if name and w["name"] != name:
            continue
        pid = foreground(w)
        reg = registry(pid) if pid else None
        if reg:
            found.append(session(reg, w, "worker"))
    return found


def alert(conv, text):
    """Who was told text, about the session conv: the chief of the task it leads, else the human by pop-up, also when
    a ledger cannot be read (no chief can be found without its board); None when no one was reached, so the next pass
    tries again."""
    import review_queue  # here, not at the top: review_queue imports restart
    found = deliver.lead_of(conv)
    found = None if found is effects.READ_FAILED else found
    text += f" It leads {found[1].get('lead') or found[1]['id']} in {Path(found[0]).name}." if found else ""
    if found and review_queue.send_chief(found[0], text)[0]:
        return "its chief"
    return "the human by pop-up" if popup(text) else None


def stalled(s, v, to, kind, why):
    """alert() once per session, installed version to (v, the session's record of to) and kind of stall."""
    if kind in v.get("alerted", []):
        return
    who = alert(s["conv"], f"cos restart-stale: {s['name']} ({s['conv']}) runs Claude Code {s['version']}, not the "
                           f"installed {to}, and cos cannot restart it: {why}.")
    if who:
        v["alerted"] = v.get("alerted", []) + [kind]
        print(f"{s['name']}: alerted {who}: {why}")


@contextmanager
def nullrecords():
    yield {}, lambda: None


def requests_dir():
    return Path(state_root()) / ".sessions" / "restart-me"


def store(path, req):
    """Write the request whole: a reader sees the old file or the new one."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".", suffix=".tmp")
    with os.fdopen(fd, "w") as f:
        f.write(json.dumps(req) + "\n")
    os.replace(tmp, path)


def create(path, req):
    """Write the request whole only where no file is, in one step (a link fails on one there); False when one was."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".", suffix=".tmp")
    with os.fdopen(fd, "w") as f:
        f.write(json.dumps(req) + "\n")
    try:
        os.link(tmp, path)
        return True
    except FileExistsError:
        return False
    finally:
        os.unlink(tmp)


def read(path, keys=REQUEST):
    """The request, or the record of keys, in path, or None when it holds none."""
    try:
        req = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return req if isinstance(req, dict) and set(keys) <= req.keys() else None


def put(path, req, keep=True):
    """Store req in path, or remove it when not keep, while path still holds it by (pid, started, at); else say so and
    leave it, True only when written: restart-me writes without the pass's lock, so it can have replaced req since the
    pass read it, and the next pass takes the new one. shortcut: a replacement in the instant between this read and
    the write is still lost; lock both around it if one is ever seen."""
    got = read(path)
    if not got or any(got[k] != req[k] for k in ("pid", "started", "at")):
        print(f"{req['conv']}: its restart-me request changed while this pass acted on it; the next pass takes it")
        return False
    if keep:
        store(path, req)
    else:
        path.unlink(missing_ok=True)
    return True


def receipts():
    try:
        got = json.loads((requests_dir() / RECEIPTS).read_text())
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def receipt(s):
    """Record that the session s restarted onto its registry's version, with what it loaded then, under the
    conversation that registry names (a fresh reopen's new one); once per restart (its registry's startedAt). Entries
    a day old go: by then a restart-me finds something changed anyway."""
    reg, got = registry(s["pid"], s["config"]) or {}, receipts()
    conv = f"claude-code:{reg['sessionId']}" if reg else s["conv"]
    if (got.get(conv) or {}).get("started") == started(reg):
        return
    got = {c: r for c, r in got.items() if isinstance(r, dict) and now() - r.get("at", 0) < FORGET_S}
    got[conv] = {"started": started(reg), "version": reg.get("version"), "at": now(),
                 "reloads": reloads(s["pid"], s["config"])}
    store(requests_dir() / RECEIPTS, got)


def stamp(text):
    """A transcript line's ISO 8601 timestamp as epoch seconds, or None."""
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%S.%f%z").timestamp()
    except (TypeError, ValueError):
        return None


def overtaken(req):
    """The first prompt or message that reached the session after it asked, or None: a transcript line of type user
    from after req["at"] with text of its own (a tool result has none), no meta line (a Reason message is one) and
    none of NO_TURN."""
    try:
        with open(transcript(req["pid"], req.get("config")), "rb") as f:
            f.seek(req["offset"])
            lines = f.read().decode("utf-8", "replace").splitlines()
    except (OSError, TypeError):
        return None
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict) or entry.get("type") != "user" or entry.get("isMeta"):
            continue
        message = entry.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        parts = content if isinstance(content, list) else [{"text": content}]
        text = " ".join(p["text"] for p in parts if isinstance(p, dict) and isinstance(p.get("text"), str)).strip()
        when = stamp(entry.get("timestamp"))
        if text and not text.startswith(NO_TURN) and when and when > req["at"]:
            return text
    return None


def due(req, reg, t, chief, head):
    """drop (its session is gone), deliver (it restarted), "cancel: <why>", "give up: <why>", "wait: <why>" or restart:
    the one place that says what a pass does with a restart-me request. chief: whether the requester is a chief; head:
    its session from a ledger's chief.json, which its reopen needs, else None. A fresh request is never delivered: a
    /restart in place keeps its conversation, which only the reopen on a new one leaves; and it is given up while
    another process its chief.json records runs."""
    if not reg or f"claude-code:{reg['sessionId']}" != req["conv"]:
        return "drop"
    if started(reg) > req["started"] and not req.get("fresh"):
        return "deliver"
    prompt = overtaken(req)
    if prompt:
        return f"cancel: a newer prompt reached it after it asked: {prompt[:60]!r}"
    if req.get("final"):  # a refusal no try changes, whose alert reached nobody yet
        return f"give up: {req['final']}"
    block = not chief and blocked(session(reg, req["pane"], "request"))
    if block:
        return f"give up: {block[1]}"
    last = f", the last: {req['why']}" if req["why"] else ""
    if t - req["at"] >= REQUEST_TTL_S:
        return f"give up: not restarted within {REQUEST_TTL_S // 60} min{last}"
    if len(req["tries"]) >= CAP:
        return f"give up: {CAP} tries to /restart it failed{last}"
    wait = settled(session(reg, req["pane"], "request"), t, REQUEST_IDLE_S)
    if wait:
        return wait
    if chief and not head:
        return "wait: no ledger's chief.json names its process, so cos cannot reopen it"
    if chief and not head["pane"]:
        return "wait: its chief.json records no pane, so cos cannot reopen it"
    # cos chief --fresh refuses to start while another process holds the ledger, so /exit would leave the chief down.
    other = req.get("fresh") and next((p for p in running(chief_record(head["ledger"])) if p["pid"] != head["pid"]),
                                      None)
    if other:
        return (f"give up: pid {other['pid']}" + (f", in pane {other['pane']}," if other.get("pane") else "")
                + " holds its ledger too, and `cos chief --fresh` refuses to start while it runs, so cos typed nothing "
                f"and left it running; exit pid {other['pid']}, then have it ask again")
    return "restart"


def give_up(path, req, s, why):
    """Tell the chief of the task the requester leads, else the human, that cos could not restart it, then drop the
    request; it stays when nobody was reached, so the next pass tries again."""
    who = alert(s["conv"], f"cos restart-me: {s['name']} ({s['conv']}) asked to restart and cos could not: {why}.")
    if who:
        put(path, req, keep=False)
    print(f"{s['name']}: gave up on its restart-me request: {why}; "
          + (f"alerted {who}" if who else "nobody reached, so the next pass tries again"))


def fresh_start(sid, log, handoff):
    """The first prompt of a chief that restart-me --fresh starts on a new conversation: the conversation sid it
    leaves, its transcript log when one is on disk, and the handoff."""
    where = (f", transcript {log}: search it with grep for an id when you need its detail, never read it whole"
             if log else "")
    return f"cos: fresh start; the conversation before this one is {sid}{where}. Handoff: {handoff}"


def answer(name, dry, heads):
    """(the conversations that have one, how many failed): act on each restart-me request, only that of --name's
    worker when given (by its registry's name or its rex-agents pane); heads: the ledgers' chief sessions by pid. A
    chief's request is done once reopen_chief brings it back with its note as the first prompt, a fresh one's (its
    request's fresh) on a new conversation with fresh_start's; a worker's once /restart landed and the pass after sent
    its note over Reason."""
    asked, failed = set(), 0
    blocks = {w["block"] for w in effects.live_workers() or [] if w["name"] == name} if name else set()
    for path in sorted(p for p in requests_dir().glob("*.json") if p.name != RECEIPTS):
        req = read(path)
        if not req:
            print(f"cos restart-me: {path} holds no request" + ("" if dry else "; removed"))
            if not dry:
                path.unlink(missing_ok=True)
            continue
        asked.add(req["conv"])
        reg = registry(req["pid"], req.get("config"))
        if name and (reg or {}).get("name") != name and req["pane"].get("block") not in blocks:
            continue
        head = heads.get(req["pid"])
        chief = req.get("chief") or bool(head)  # its COS_ROLE, or a ledger's chief.json
        what = due(req, reg, now(), chief, head)
        if what == "drop" or what.startswith("cancel"):
            why = "its session is gone" if what == "drop" else what[len("cancel: "):]
            if dry or put(path, req, keep=False):
                print(f"{req['conv']}: {'would drop' if dry else 'dropped'} its restart-me request: {why}")
            continue
        s = session(reg, req["pane"], "chief" if chief else "request", req.get("config"))
        label = f"{s['name']}: "
        if what.startswith("wait"):
            print(label + what.replace("wait:", "restart-me waits:", 1))
            continue
        if dry:
            print(label + {"deliver": "would send its restart-me note over Reason",
                           "restart": "would restart on request"}.get(what, "would " + what))
            continue
        if what.startswith("give up"):
            give_up(path, req, s, what[len("give up: "):])
        elif what == "restart":
            req["tries"].append(now())
            if not put(path, req):  # the try is on disk before any key is typed
                continue
            if head and req.get("fresh"):
                ok, why, keyed = reopen_chief(
                    head, fresh_start(s["conv"].split(":", 1)[1], transcript(s["pid"], s["config"]), req["note"]),
                    f"cos restart-me --fresh: {s['name']} ({s['conv']}) asked to start on a new conversation; cos "
                    "typed /exit to start it anew", installed(), fresh=True)
                done = "restarted on request on a new conversation"
            elif head:
                to = installed()
                version = to or s["version"]
                ok, why, keyed = reopen_chief(
                    head, f"cos: restarted onto {version}" + (f"; continue: {req['note']}" if req["note"] else "."),
                    f"cos restart-me: {s['name']} ({s['conv']}) asked to restart; cos typed /exit to restart it onto "
                    f"{version}", to)
                done = "restarted on request"
            else:
                ok, why, keyed = restart(s, lambda: started(registry(s["pid"], s["config"])) > req["started"],
                                         "restarted")
                done = "restarted on request; its note goes over Reason on the next pass"
            print(label + (done if ok else "not restarted on request") + (f": {why}" if why else ""))
            failed += not ok
            if ok and head:
                receipt(dict(head, pid=foreground(head["pane"])))
                put(path, req, keep=False)
            elif ok:
                receipt(s)
            elif why in FINAL.values():
                req["final"] = why  # on disk first: when the alert reaches nobody, the next pass alerts, never types
                if put(path, req):
                    give_up(path, req, s, why)
            else:
                if keyed:
                    req["why"] = why  # the last failed try's, for the alert at CAP
                else:  # no key reached the pane: a race, not a try
                    req["tries"].pop()
                put(path, req)
        else:  # deliver: it restarted on an earlier pass, since Reason can lose a message sent while a session re-execs
            receipt(s)
            line = f"cos: restarted onto {reg.get('version') or '?'}" + (
                f"; continue: {req['note']}" if req["note"] else ".")
            if tell(s["conv"], line):
                print(label + "its restart-me note went over Reason")
                put(path, req, keep=False)
            elif now() - req["at"] >= REQUEST_TTL_S:
                give_up(path, req, s, "it restarted, but its note reached nobody over Reason")
            else:
                failed += 1
                print(label + "its restart-me note did not go over Reason; the next pass tries again")
    return asked, failed


def whoami():
    """The Rex pane this command runs in, {session, block}, by rex whoami; None outside one."""
    got = effects.read_json(lambda d: isinstance(d, dict), "rex", "--autostart=false", "whoami", "--json",
                            timeout=effects.PANE_READ_S) or {}
    pane = {"session": got.get("session_id"), "block": got.get("block_id")}
    return pane if all(isinstance(v, str) and v for v in pane.values()) else None


def refuse(why):
    print(why if why.startswith("usage:") else f"cos restart-me: {why}", file=sys.stderr)
    return 2


def sweep_off():
    """Why this machine's cos serve runs no restart pass, and the fix, or None: machine.json's auto_restart off, or
    COS_AUTO_RESTART=0 here. A COS_AUTO_RESTART=1 here is the caller's, not cos serve's, so machine.json's off wins
    over it. shortcut: cos serve's own COS_AUTO_RESTART, from its launchd job, is not read, so a 1 there that runs
    the pass despite machine.json is refused here anyway; read the job's (cli._plist) when one sets it."""
    if os.environ.get("COS_AUTO_RESTART") == "0":
        return "COS_AUTO_RESTART=0 is set; unset it"
    return ("machine.json's auto_restart is off; turn it on with `cos machine --write --auto-restart on`"
            if (machine.read() or {}).get("auto_restart") == "off" else None)


def me(argv):
    """cos restart-me: ask the next pass to /restart the Claude Code session this runs under, then send it the note;
    with --fresh, a chief alone, to exit it and start it on a new conversation with the note, its handoff, in its first
    prompt. Refused, and nothing written, anywhere a pass could not restart it: outside a Claude Code session in a Rex
    pane, or with this machine's pass off; and, unless --force or --fresh, when its last restart loaded what a new one
    would."""
    opts = []
    while argv[:1] in (["--force"], ["--fresh"]) and argv[0] not in opts:
        opts, argv = opts + argv[:1], argv[1:]
    force, fresh = "--force" in opts, "--fresh" in opts
    if len(argv) > 1 or argv[:1] and argv[0].startswith("-"):
        return refuse(ME_USAGE)
    note = " ".join(argv[0].split()) if argv else ""  # one line: it is sent as one
    if len(note) > NOTE_MAX:
        return refuse(f"the note has {len(note)} characters, over {NOTE_MAX}; put the rest in a file and name it")
    if fresh and not note:
        return refuse('--fresh needs a handoff, the first prompt of the new conversation: cos restart-me --fresh '
                      '"<the action in flight, its ids, what to do next>"')
    if fresh and os.environ.get("COS_ROLE") != "chief":
        return refuse("--fresh is a chief's alone: a lead's or worker's context is its task, which a new conversation "
                      'would lose; `cos restart-me "<note>"` restarts it in place')
    conv = identities.current()
    kind, _, sid = conv.partition(":")
    if not conv:
        return refuse("not inside an agent session (none of " + ", ".join(identities.ID_ENV) + " is set); "
                      "run it from a Claude Code session's shell")
    if kind != "claude-code":
        harness = "codex" if kind == "codex" else "agy"
        if os.environ.get("COS_ROLE") == "chief":
            return refuse(f"cos cannot restart this {harness} chief: a chief runs on Claude Code only, and no cos "
                          "command reopens this one; keep running")
        record = os.environ.get("REX_AGENTS_RECORD")  # rex-agents' <state>/<owner>/<worker>.json
        how = ("exit (your pane closes with you), and have your chief or the human run "
               f"`rex-agents resume --name {Path(record).stem if record else '<this worker>'}`"
               + (f" (or `codex resume {sid}` by hand)" if harness == "codex" else ""))
        return refuse(f"{harness} cannot restart a session in place; {how}")
    off = sweep_off()
    if off:
        return refuse(f"cos serve's restart pass is off on this machine, so nothing would act on the request: {off}")
    reg = next((r for r in map(registry, sorted(ancestors())) if r and r["sessionId"] == sid), None)
    if not reg:
        return refuse(f"no Claude Code process above this command has session {sid} in its registry")
    if not isinstance(reg.get("startedAt"), int):
        return refuse(f"the registry of Claude Code pid {reg['pid']} has no startedAt, so no restart could be seen")
    config = home_of(reg["pid"])
    last = receipts().get(conv)
    if (not force and not fresh and isinstance(last, dict) and last.get("version") == installed()
            and last.get("reloads") == reloads(reg["pid"], config)):
        return refuse(f"already restarted onto {last['version']} at "
                      f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(last['at']))}; nothing it reloads changed "
                      "since (the installed Claude Code, its settings.json and installed plugins, cos); after a "
                      "change it does not see (a hook script, a skill, a local plugin, a project's .claude/settings), "
                      "run `cos restart-me --force`")
    pane = whoami()
    if not pane:
        return refuse("not in a Rex pane (`rex whoami --json` names none), so no pass can type /restart here")
    if foreground(pane) != reg["pid"]:
        return refuse(f"this Rex pane's foreground process is not this session's Claude Code (pid {reg['pid']})")
    log = transcript(reg["pid"], config)
    path = requests_dir() / f"{sid}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    req = {"conv": conv, "pid": reg["pid"], "started": reg["startedAt"], "pane": pane, "note": note, "at": now(),
           "offset": log.stat().st_size if log else 0, "tries": [], "why": "",
           "config": str(config) if config else None, "chief": os.environ.get("COS_ROLE") == "chief",
           **({"fresh": True} if fresh else {})}
    if not create(path, req):
        old = read(path)
        if old and (old["pid"], old["started"], bool(old.get("fresh"))) == (reg["pid"], reg["startedAt"], fresh):
            print(f"cos restart-me: one is already pending, and its {'handoff' if fresh else 'note'} stands: "
                  f"{old['note']!r}. End your turn now.")
            return 0
        # One left from before this session's last restart, from another process, or of the other kind (--fresh or
        # not): the kind asked last is the one meant.
        store(path, req)
    if fresh:
        what = ("types /exit here, then `cos chief --fresh` in this pane: a new conversation, whose first prompt "
                "names this one and its transcript, then gives your handoff")
    elif req["chief"]:
        what = "types /exit here, then `cos chief --resume` in this pane" + (
            " with your note as its first prompt" if note else "")
    else:
        what = "types /restart here, and the pass after sends " + (
            "your note" if note else "a line saying it restarted") + " over Reason"
    print(f"cos restart-me: asked. End your turn now: once this session has been idle {REQUEST_IDLE_S} s, the next "
          f"`cos restart-stale` pass (`cos serve` runs one each minute) {what}; a prompt that reaches you first drops "
          "the request. The restart loads the installed Claude Code, plugins, skills, settings files and hook code "
          + ("and your terms anew." if req["chief"] else
             "anew; your appended system prompt (your terms) stays as launched, and a session cos launched with "
             "`cos terms --hook` gets a note at the restart naming a file of cos's current terms when they changed."))
    return 0


def main(argv):
    auto, dry = argv == ["--auto"], "--dry-run" in argv
    name = argv[argv.index("--name") + 1] if "--name" in argv and argv.index("--name") + 1 < len(argv) else None
    if not auto and ([a for a in argv if a not in ("--dry-run", "--name", name)]
                     or "--name" in argv and not (name and not name.startswith("-"))):
        print(USAGE, file=sys.stderr)
        return 2
    to = installed()
    with (nullrecords() if dry else records("restarts.json")) as (recs, save):
        down = 0 if dry or name else sum(finish(d, to) for d in effects.ledgers()[1] if (Path(d) / OWED).exists())
        heads = chiefs()
        asked, failed = answer(name, dry, {s["pid"]: s for s in heads})
        failed += down
        found = workers(name, effects.SUPERVISOR_S if auto else None)
        if found is None:
            print("cos restart-stale: rex-agents status --all failed", file=sys.stderr)
            return 1
        if not name:
            found += [s for s in heads if s["pane"]]
        for s in found:
            if s["conv"] in recs:  # seen while current too, so a later pass that misses it keeps its record
                recs[s["conv"]]["seen"] = now()
            if s["conv"] in asked:  # its restart-me request decides when it restarts
                continue
            what = verdict(s, to, now())
            label = f"{s['name']}: "
            if what == "current":
                continue
            r = recs[s["conv"]] = {"seen": now(), "versions": (recs.get(s["conv"]) or {}).get("versions") or {}}
            v = r["versions"].setdefault(to, {"tries": []})
            block = s["kind"] != "chief" and blocked(s)
            if block:
                print(label + "cannot restart: " + block[1])
                if not dry:
                    stalled(s, v, to, *block)
                continue
            if what != "restart":
                print(label + what.replace("wait:", "waits:", 1))
                held = now() - s["since"] if s["since"] else 0
                if not dry and s["kind"] != "chief" and s["status"] == "shell" and held >= SHELL_S:
                    shell = hung(s["pid"])
                    stalled(s, v, to, "shell", (f"its oldest background shell, `{shell[0]}`, has run "
                                                f"{shell[1] // 3600} h {shell[1] // 60 % 60} min" if shell else
                                                f"its background shell or Monitor has run {int(held // 3600)} h")
                            + "; stop it, or restart the session by hand with /restart")
                continue
            if dry:
                print(label + f"would restart {s['version']} -> {to}")
                continue
            if v.get("cannot"):
                print(label + "cannot restart: " + v["cannot"])
                stalled(s, v, to, "cannot", v["cannot"])
                continue
            if len(v["tries"]) >= CAP:
                print(label + f"stopped after {CAP} tries on {to}; restart it by hand")
                stalled(s, v, to, "cap", f"{CAP} tries to /restart it failed"
                        + (f", the last: {v['why']}" if v.get("why") else "") + "; restart it by hand")
                continue
            last = max((x["tries"][-1] for x in r["versions"].values() if x["tries"]), default=0)
            if now() - last < RETRY_S:
                print(label + f"waits: next try in {int(RETRY_S - (now() - last))} s")
                continue
            v["tries"].append(now())
            save()  # the try is on disk before any key is typed
            if s["kind"] == "chief":
                ok, why, keyed = reopen_chief(s, f"cos: restarted onto {to}.", f"cos restart-stale: {s['name']} "
                                              f"({s['conv']}) runs Claude Code {s['version']}; cos typed /exit to "
                                              f"restart it onto {to}", to)
            else:
                ok, why, keyed = restart(s, onto(s["pid"], to), f"on {to}")
            print(label + (f"restarted {s['version']} -> {to}" if ok else "not restarted")
                  + (f": {why}" if why else ""))
            failed += not ok
            if ok:
                v["done"] = now()
            elif why in FINAL.values():  # never tried again on this version
                v["cannot"] = why
            elif not keyed:  # no key reached the pane: a race, not a try
                v["tries"].pop()
            else:
                v["why"] = why  # the last failed try's, for the alert at CAP
        if not name:  # a session unseen FORGET_S needs no record
            seen = {s["conv"] for s in found}
            for conv in [c for c in recs if c not in seen and now() - recs[c].get("seen", 0) > FORGET_S]:
                del recs[conv]
    return 1 if failed and not auto else 0


if __name__ == "__main__":  # cos restart-me reaches me() alone: cos restart-stale passes its arguments through
    sys.exit((me if os.environ.get("COS_INVOKED_AS") == "cos restart-me" else main)(sys.argv[1:]))
