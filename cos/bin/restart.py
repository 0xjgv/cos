#!/usr/bin/env python3
"""cos restart-stale: move each agent session that runs a stale Claude Code onto the installed one, at a safe point.

A session is a rex-agents worker pane on this machine (leads, role workers, poteto runners) or a ledger's chief. Claude
Code's own registry, <config>/sessions/<pid>.json, gives its version and its state. A worker that has been idle IDLE_S
gets Claude Code's /restart typed into its prompt: the same process, pane and conversation, on the installed binary,
with no SessionEnd. /restart refuses while Remote Control is connected, so only that refusal gets Remote Control
disconnected and /restart typed again (it reconnects by itself after); a build without /restart keeps it. A chief is
told once per version and never restarted unasked. A worker cos cannot restart (a shell held SHELL_S, CAP failed
tries, no /restart) is reported once per installed version: to the chief of the task it leads, else to the human by
pop-up. A record outlives a pass that misses its session (a failed pane read) until the session is unseen FORGET_S.

cos restart-me, run by a Claude Code session in a Rex pane, asks for its own restart: it writes REQUEST to
<state root>/.sessions/restart-me/<sessionId>.json, unless one is pending, this machine's pass is off, or (without
--force) its last restart's RECEIPTS entry shows nothing a restart reloads has changed. Each pass first restarts each
requester, a chief too and on any version, once idle REQUEST_IDLE_S, and counts it done when the registry's startedAt
grows (/restart rewrites it on the same pid, on the same version too); the pass after sends `cos: restarted onto
<version>; continue: <note>` over Reason, never into the prompt. A prompt that reaches the session after it asked
drops the request. A chief (by its COS_ROLE or a ledger's chief.json) with Remote Control connected is asked once to
disconnect it, never disconnected. A request gets CAP tries within REQUEST_TTL_S, and none after a FINAL refusal;
then the chief of the task it leads or the human is told. The stale pass leaves a session with a request alone. A
restart reloads the Claude Code binary, plugins, skills, settings files and hook code; the appended system prompt (a
lead's terms) stays as launched."""
import json
import os
import re
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import deliver
import effects
import identities
import machine
from claim import ancestors, state_root
from revive import popup, records

USAGE = "usage: cos restart-stale [--dry-run] [--name <worker>] | cos restart-stale --auto"
ME_USAGE = 'usage: cos restart-me [--force] ["<note>"]'
CLAUDE = Path.home() / ".local/bin/claude"
# The safe point: Claude Code's registry status idle, unchanged this long. Every other status waits, with its why.
IDLE_S = 120
BUSY = {"busy": "mid-turn", "shell": "a background shell or Monitor runs", "waiting": "waits on a human"}
CAP, RETRY_S = 3, 600  # tries per session and installed version, this far apart; then it waits for a human
SHELL_S = 3600  # a worker whose status stays shell this long is reported: it never reaches idle by itself
FORGET_S = 86400  # a session's record outlives passes that miss it this long: one failed read must not re-alert
STEP_S, ANSWER_S, RESTART_S = 0.5, 10, 30
PROMPT = "\N{HEAVY RIGHT-POINTING ANGLE QUOTATION MARK ORNAMENT}"  # ❯, Claude Code's prompt
DISCONNECT = "Disconnect this session"
RC_REFUSAL = "Can't restart while Remote Control is connected"
UNKNOWN = "Unknown command: /restart"  # Claude Code without /restart: a binary outside its native install root, say
# Launched with a flag /restart cannot carry over (--append-system-prompt-file, a tool allowlist, restricted settings);
# Claude Code checks it before Remote Control.
PINNED = "Can't switch to the new version from inside this session"
CANNOT = f"its Claude Code has no /restart ({UNKNOWN}); restart it by hand"
FLAGS = (f"its launch flags rule out /restart ({PINNED}); exit it and start it again, with --continue to keep the "
         "conversation")
FINAL = {UNKNOWN: CANNOT, PINNED: FLAGS}  # the replies no retry changes, and the why each gives
TELL = ("cos: this session runs Claude Code {old}; {new} is installed. When you are idle, run /remote-control, "
        "disconnect, then /restart: it keeps this conversation.")
# A restart-me request, one file per conversation: its Claude Code pid, the registry's startedAt (ms) when it asked,
# its pane {session, block}, the note to send after, when it asked (epoch s), its transcript's size then, its tries,
# the last failed one's why, and whether a chief was asked to disconnect Remote Control. Read with a default, since a
# request from before them has none: config, its Claude Code config dir; chief, whether its COS_ROLE is chief; and
# final, a FINAL refusal's why, once one came.
REQUEST = ("conv", "pid", "started", "pane", "note", "at", "offset", "tries", "why", "told")
REQUEST_IDLE_S = 5  # a requester ended its turn after asking: this short an idle is its safe point
REQUEST_TTL_S = 1800  # a request not done in this long is dropped, and its chief or the human told
NOTE_MAX = 500
RC_ASK = ("cos restart-me: Remote Control is connected; run /remote-control, choose Disconnect this session, and the "
          "restart follows.")
# A transcript line of type user that starts no turn of its own: a local command (/restart, /remote-control) and its
# output, and a background task's notice.
NO_TURN = ("<command-name>", "<local-command-", "<task-notification>")
# The last restart of each conversation: {conv: {started, version, at, reloads}}, beside the requests.
RECEIPTS = "receipts.json"


def now():
    return time.time()


def sleep(s):
    time.sleep(s)


def installed():
    """The version ~/.local/bin/claude points at, or None when it is no versions/<v> link."""
    target = Path(os.path.realpath(CLAUDE))
    return target.name if target.parent.name == "versions" and target.is_file() else None


def accounts():
    """Each Claude Code account here: "default" (no CLAUDE_CONFIG_DIR: ~/.claude, its login in ~/.claude.json), then
    each ~/.claude-* directory holding a .claude.json, as its path."""
    return ["default", *sorted(str(f.parent) for f in Path.home().glob(".claude-*/.claude.json"))]


def homes():
    """The Claude Code config dirs cos runs sessions under: its own, the leads' (COS_LEAD_CONFIG), the default and
    each other account (cos failover moves sessions between them)."""
    found = [os.environ.get("CLAUDE_CONFIG_DIR"), os.environ.get("COS_LEAD_CONFIG"), str(Path.home() / ".claude"),
             *accounts()[1:]]
    return [h for i, h in enumerate(found) if h and h not in found[:i]]


def registry(pid, config=None):
    """Claude Code's registry entry for its process pid, under config or the first of homes() that has one, or None."""
    for home in [config] if config else homes():
        try:
            reg = json.loads((Path(home) / "sessions" / f"{pid}.json").read_text())
        except (OSError, ValueError):
            continue
        if isinstance(reg, dict) and reg.get("pid") == pid and isinstance(reg.get("sessionId"), str):
            return reg
    return None


def home_of(pid, config=None):
    """The session's config dir: config, else the one of homes() that holds its registry entry, or None."""
    if config:
        return Path(config)
    return next((Path(h) for h in homes() if (Path(h) / "sessions" / f"{pid}.json").is_file()), None)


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
    of the session's config dir, and cos itself. The session's dir, not each of homes(): cos serve and the session
    have different homes(), and Claude Code reads its own dir alone. shortcut: project settings and skills outside
    plugins are not read; `cos restart-me --force` asks anyway after a change to one of them."""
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
    session cos failover moved left an older copy in the account it left."""
    home = home_of(pid, config)
    sid = (registry(pid, home) or {}).get("sessionId") if home else None
    return next(home.glob(f"projects/*/{sid}.jsonl"), None) if sid else None


def binary(pid):
    """The versions/<v> the process runs, from lsof, or None."""
    ok, out, _ = effects.run("lsof", "-p", str(pid), "-Fn", timeout=effects.PANE_READ_S)
    found = {line.rsplit("/", 1)[1] for line in out.splitlines() if ok and "/claude/versions/" in line}
    return found.pop() if len(found) == 1 else None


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


def undim(text, grey=False):
    """VT capture to plain text without its dim runs (SGR 2): Claude Code draws its placeholder and its suggested
    next prompt dim on the prompt line, where a plain capture cannot tell them from typed text. grey: grey runs
    (SGR 38;5;8) go too, as agy draws its placeholder."""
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
                    dim = True if grey and codes[i:i + 3] == ["38", "5", "8"] else dim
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


def prompt(pane, marker=PROMPT, grey=False):
    """What is typed on the session's prompt, or None when no prompt shows. grey: the prompt row's grey runs go too
    (agy's placeholder; its rules are grey as well, so they are found first)."""
    rows = vt(pane).rstrip("\n").split("\n")
    at = prompt_row([undim(r) for r in rows], marker)
    return None if at is None else undim(rows[at], grey)[len(marker):].replace("\xa0", " ").strip()


def rex_send(pane, text):
    rex(pane, "send", text)


def rex_key(pane, key):
    rex(pane, "send-key", key)


def tell(conv, text):
    address = effects.conversation_address(conv)
    return isinstance(address, str) and bool(address) and effects.run(effects.REASON, "send", address, text,
                                                                       timeout=60)[0]


def session(reg, pane, kind, config=None):
    """config: the session's Claude Code config dir, when homes() may not hold it."""
    return {"pid": reg["pid"], "conv": f"claude-code:{reg['sessionId']}", "name": reg.get("name") or "?",
            "version": reg.get("version"), "status": reg.get("status"), "waiting": reg.get("waitingFor"),
            "since": (reg.get("statusUpdatedAt") or 0) / 1000 or None, "pane": pane, "kind": kind, "config": config}


def verdict(s, to, t):
    """current, tell (a chief), restart, or "wait: <why>": the one place that says when a session is safe."""
    if not to or not s["version"] or s["version"] == to:
        return "current"
    if s["kind"] == "chief":
        return "tell"
    return settled(s, t, IDLE_S) or "restart"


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


def prompt_row(lines, marker=PROMPT):
    """The index of the prompt (Claude Code's ❯, agy's >), the one line between the screen's last two rules, or None
    when no prompt shows there (a dialog is open, or the text wraps)."""
    rules = [i for i, line in enumerate(lines) if rule(line)]
    if len(rules) < 2 or rules[-1] - rules[-2] != 2 or not lines[rules[-2] + 1].startswith(marker):
        return None
    return rules[-2] + 1


def prompt_line(text, marker=PROMPT):
    """The text on the prompt, or None when no prompt shows."""
    lines = text.rstrip("\n").splitlines()
    at = prompt_row(lines, marker)
    return None if at is None else lines[at][len(marker):].replace("\xa0", " ").strip()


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


def type_command(pane, pid, text, check=None, marker=PROMPT, keys=((), ("enter",)), grey=False):
    """(entered, why, keyed): types text into an idle session's prompt and presses Enter only when the session is idle again
    and its prompt reads exactly text. Any other state gets no further key: a key would answer a dialog that opened
    in between (Enter approves a permission prompt, Esc cancels the tool call and the turn). keyed: whether any key
    went to the pane. check: None when the session is idle with a prompt showing, else why not (Claude Code's
    registry by default); marker: the prompt's first character; keys: the keys before the text and the keys that
    enter it (agy in vim mode: Esc and i, then Esc and Enter); grey: a grey placeholder reads as empty (agy's)."""
    check = check or (lambda: ready(pane, pid))
    before, enter = keys
    why = check()
    if why:
        return False, why, False
    line = prompt(pane, marker, grey)
    if line is None:
        return False, "no prompt shows", False
    if line not in ("", text):
        return False, f"its prompt holds other text: {line[:60]!r}", False
    keyed = line == ""
    if keyed:
        for key in before:
            rex_key(pane, key)
        rex_send(pane, text)
        sleep(STEP_S)
    why = check()
    line = None if why else prompt(pane, marker, grey)
    if why or line != text:
        why = f"after typing {text}, " + (why or f"its prompt reads {line!r}")
        return False, why + (erase(pane, text, check, marker, grey) if keyed else ""), keyed
    for key in enter:
        rex_key(pane, key)
    return True, "", True


def erase(pane, text, check, marker=PROMPT, grey=False):
    """After a failed type of text, Backspace over the prompt when it holds a piece of text, so the session is left
    as found; what to add to the why. Only once the session is ready again by type_command's check (a key would
    answer a dialog), and never over other text: a human's."""
    if not until(lambda: check() is None, ANSWER_S):
        return f"; {text!r} may be left in its prompt"
    line = prompt(pane, marker, grey)
    if line is None:
        return "; its prompt cannot be read"
    if line not in text:
        return f"; its prompt holds {line!r}, left alone"
    for _ in line:
        rex_key(pane, "backspace")
    sleep(STEP_S)
    left = prompt(pane, marker, grey)
    return "" if left == "" else f"; after erasing, its prompt reads {left!r}"


def until(check, seconds):
    end = now() + seconds
    while True:
        got = check()
        if got or now() >= end:
            return got
        sleep(STEP_S)


def disconnect(s):
    """(ok, why, keyed): Remote Control off through its /remote-control dialog. Esc goes only to that dialog, shown on
    screen: anywhere else it would cancel a turn."""
    pane, pid = s["pane"], s["pid"]
    ok, why, keyed = type_command(pane, pid, "/remote-control", lambda: ready(pane, pid, s["config"]))
    if not ok:
        return False, why, keyed
    rows = until(lambda: menu(screen(pane)), ANSWER_S)
    if not rows:
        return False, "the Remote Control dialog did not show", True
    at = next((i for i, r in enumerate(rows) if r.lstrip().startswith(PROMPT)), None)
    want = next((i for i, r in enumerate(rows) if DISCONNECT in r), None)
    if at is None or want is None:
        rex_key(pane, "escape")
        return False, f"the Remote Control dialog did not offer {DISCONNECT} with a cursor", True
    for _ in range(abs(want - at)):
        rex_key(pane, "up" if want < at else "down")
    rows = menu(screen(pane))
    if not rows:  # gone or unread: something else may hold the screen, so no key
        return False, "the Remote Control dialog went away", True
    if not any(DISCONNECT in r and r.lstrip().startswith(PROMPT) for r in rows):
        rex_key(pane, "escape")
        return False, "the cursor did not reach " + DISCONNECT, True
    rex_key(pane, "enter")
    if not until(lambda: not ((registry(pid, s["config"]) or {}).get("bridgeSessionId")), ANSWER_S):
        return False, "Remote Control is still connected", True
    return True, "", True


def menu(text):
    """The Remote Control dialog's options, cursor row marked with ❯, or None when that dialog is not on screen."""
    lines = text.splitlines()
    head = next((i for i, line in enumerate(lines) if line.strip() == "Remote Control"), None)
    foot = next((i for i, line in enumerate(lines) if "to navigate" in line), None)
    if head is None or foot is None or foot < head:
        return None
    rows = [line for line in lines[head + 1:foot] if line.startswith("    ") or line.lstrip().startswith(PROMPT)]
    return rows or None


def onto(pid, to):
    """The stale pass's landed check: the same process runs version to, by lsof and by its own registry."""
    return lambda: binary(pid) == to and (registry(pid) or {}).get("version") == to


def started(reg):
    """The registry's startedAt (ms): /restart rewrites it larger on the same pid, on the same version too."""
    value = (reg or {}).get("startedAt")
    return value if isinstance(value, int) else 0


def attempt(s, landed):
    """(entered, why, keyed, reply): /restart typed and entered; reply "landed" once landed() says so, else RC_REFUSAL
    or UNKNOWN once Claude Code writes it to the session's transcript, else None. landed() first: a re-exec'd session
    can redraw old replies. The transcript, not the screen: a screen wraps a reply and scrolls an old one off."""
    pane, pid = s["pane"], s["pid"]
    check = lambda: ready(pane, pid, s["config"])
    if prompt(pane) == "/remote-control":  # an earlier pass's, left when its session stopped being ready
        erase(pane, "/remote-control", check)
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
        return next((m for m in (RC_REFUSAL, *FINAL) if m in new), None)
    return True, "", True, until(reply, RESTART_S)


def restart(s, landed, goal):
    """(ok, why, keyed): /restart until landed() says it took, and when Claude Code refuses it for Remote Control,
    Remote Control off and /restart again, a chief's excepted. Remote Control stays on until Claude Code has shown it
    would restart: why is FINAL's when it will not. goal: what landed() waits for, as why words it ("on 2.1.333")."""
    ok, why, keyed, got = attempt(s, landed)
    if got == RC_REFUSAL and s["kind"] == "chief":  # its Remote Control is the human's to end
        return False, "Remote Control is connected", True
    if got == RC_REFUSAL:
        ok, why, _ = disconnect(s)
        if not ok:
            return False, f"Remote Control: {why}", True
        ok, why, keyed, got = attempt(s, landed)
        keyed = True
    if not ok:
        return False, why, keyed
    if got == "landed":
        return True, "", True
    if got in FINAL:
        return False, FINAL[got], True
    line = next((l.strip() for l in screen(s["pane"]).splitlines() if "restart" in l.lower() and "⎿" in l), "")
    return False, f"still not {goal} after {RESTART_S} s" + (f": {line}" if line else ""), True


def lstart(pid):
    """pid's start as ps prints it in UTC (cos/chief.py started()), or None when ps finds no such process or fails."""
    ok, out, _ = effects.run("ps", "-o", "lstart=", "-p", str(pid), env=dict(os.environ, TZ="UTC", LC_ALL="C"))
    return out.strip() if ok else None


def alive(pid, start):
    """Whether pid is the process that started at start, so a reused pid is not: chief.json's start, say."""
    return lstart(pid) == start


def chiefs():
    """Each ledger's live chief processes, as sessions."""
    return [s for ledger in effects.ledgers()[1] for s in chief_sessions(ledger)]


def chief_sessions(ledger):
    """The ledger's live chief processes, from <ledger>/chief.json, as sessions. A chief from cos 0.9.0 holds
    chief.lock instead, which carries its token, so it is not read: such a chief is not told."""
    try:
        rec = json.loads((Path(ledger) / "chief.json").read_text())
    except (OSError, ValueError):
        return []
    found = []
    for proc in (rec.get("procs") or []) if isinstance(rec, dict) else []:
        if isinstance(proc, dict) and isinstance(proc.get("pid"), int) and alive(proc["pid"], str(proc.get("start"))):
            # Its registry names the conversation it runs now; chief.json's can predate a /clear.
            reg = registry(proc["pid"], proc.get("config") or rec.get("config"))
            # Rex sets REX_BLOCK in a pane but not REX_SESSION, so chief.json's session is mostly null; Rex takes a
            # block ID wherever a session goes.
            pane = {"session": proc.get("session") or proc["pane"], "block": proc["pane"]} if proc.get("pane") else None
            if reg:
                found.append(session(reg, pane, "chief"))
    return found


def workers(name=None):
    """This machine's rex-agents panes running Claude Code, as sessions; None when rex-agents cannot be read."""
    live = effects.live_workers()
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


def stalled(s, r, to, kind, why):
    """alert() once per session, installed version (r, its record, starts over on a new one) and kind of stall."""
    if kind in r.get("alerted", []):
        return
    who = alert(s["conv"], f"cos restart-stale: {s['name']} ({s['conv']}) runs Claude Code {s['version']}, not the "
                           f"installed {to}, and cos cannot restart it: {why}.")
    if who:
        r["alerted"] = r.get("alerted", []) + [kind]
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


def read(path):
    """The request in path, or None when it holds none."""
    try:
        req = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return req if isinstance(req, dict) and set(REQUEST) <= req.keys() else None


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
    """Record that the session s restarted onto its registry's version, with what it loaded then; once per restart
    (its registry's startedAt). Entries a day old go: by then a restart-me finds something changed anyway."""
    reg, got = registry(s["pid"], s["config"]) or {}, receipts()
    if (got.get(s["conv"]) or {}).get("started") == started(reg):
        return
    got = {c: r for c, r in got.items() if isinstance(r, dict) and now() - r.get("at", 0) < FORGET_S}
    got[s["conv"]] = {"started": started(reg), "version": reg.get("version"), "at": now(),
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


def due(req, reg, t, chief):
    """drop (its session is gone), deliver (it restarted), "cancel: <why>", "give up: <why>", "wait: <why>", defer (a
    chief to ask to disconnect Remote Control) or restart: the one place that says what a pass does with a restart-me
    request. chief: whether the requester is a ledger's chief."""
    if not reg or f"claude-code:{reg['sessionId']}" != req["conv"]:
        return "drop"
    if started(reg) > req["started"]:
        return "deliver"
    prompt = overtaken(req)
    if prompt:
        return f"cancel: a newer prompt reached it after it asked: {prompt[:60]!r}"
    if req.get("final"):  # a refusal no try changes, whose alert reached nobody yet
        return f"give up: {req['final']}"
    last = f", the last: {req['why']}" if req["why"] else ""
    if t - req["at"] >= REQUEST_TTL_S:
        return f"give up: not restarted within {REQUEST_TTL_S // 60} min{last}"
    if len(req["tries"]) >= CAP:
        return f"give up: {CAP} tries to /restart it failed{last}"
    wait = settled(session(reg, req["pane"], "request"), t, REQUEST_IDLE_S)
    if wait:
        return wait
    if chief and reg.get("bridgeSessionId"):
        return "wait: Remote Control is connected; it was asked to disconnect it" if req["told"] else "defer"
    return "restart"


def give_up(path, req, s, why):
    """Tell the chief of the task the requester leads, else the human, that cos could not restart it, then drop the
    request; it stays when nobody was reached, so the next pass tries again."""
    who = alert(s["conv"], f"cos restart-me: {s['name']} ({s['conv']}) asked to restart and cos could not: {why}.")
    if who:
        put(path, req, keep=False)
    print(f"{s['name']}: gave up on its restart-me request: {why}; "
          + (f"alerted {who}" if who else "nobody reached, so the next pass tries again"))


def answer(name, dry, chief_pids):
    """Act on each restart-me request, only that of --name's worker when given (by its registry's name or its
    rex-agents pane); chief_pids: the pids of the ledgers' chiefs. (the conversations that have one, how many
    failed)."""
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
        chief = req.get("chief") or req["pid"] in chief_pids  # its COS_ROLE, or a ledger's chief.json
        what = due(req, reg, now(), chief)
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
            print(label + {"deliver": "would send its restart-me note over Reason", "restart": "would restart on request",
                           "defer": "would ask it to disconnect Remote Control"}.get(what, "would " + what))
            continue
        if what.startswith("give up"):
            give_up(path, req, s, what[len("give up: "):])
        elif what == "defer":
            if tell(s["conv"], RC_ASK):
                req["told"], req["why"] = True, "its Remote Control stayed connected"
                put(path, req)
            print(label + ("asked it to disconnect Remote Control, which cos leaves to it" if req["told"] else
                           "Remote Control is connected, and asking it to disconnect reached nobody"))
        elif what == "restart":
            req["tries"].append(now())
            if not put(path, req):  # the try is on disk before any key is typed
                continue
            ok, why, keyed = restart(s, lambda: started(registry(s["pid"], s["config"])) > req["started"],
                                     "restarted")
            print(label + ("restarted on request; its note goes over Reason on the next pass" if ok else
                           f"not restarted on request: {why}"))
            failed += not ok
            if ok:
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
    """cos restart-me: ask the next pass to /restart the Claude Code session this runs under, then send it the note.
    Refused, and nothing written, anywhere a pass could not restart it: outside a Claude Code session in a Rex pane,
    or with this machine's pass off; and, unless --force, when its last restart loaded what a new one would."""
    force = argv[:1] == ["--force"]
    argv = argv[1:] if force else argv
    if len(argv) > 1 or argv[:1] and argv[0].startswith("-"):
        return refuse(ME_USAGE)
    note = " ".join(argv[0].split()) if argv else ""  # one line: it is sent as one
    if len(note) > NOTE_MAX:
        return refuse(f"the note has {len(note)} characters, over {NOTE_MAX}; put the rest in a file and name it")
    conv = identities.current()
    kind, _, sid = conv.partition(":")
    if not conv:
        return refuse("not inside an agent session (none of " + ", ".join(identities.ID_ENV) + " is set); "
                      "run it from a Claude Code session's shell")
    if kind != "claude-code":
        harness = "codex" if kind == "codex" else "agy"
        record = os.environ.get("REX_AGENTS_RECORD")  # rex-agents' <state>/<owner>/<worker>.json
        how = (f"exit, then run `cos chief --harness {harness} --resume {sid}`" if os.environ.get("COS_ROLE") == "chief"
               else "exit (your pane closes with you), and have your chief or the human run "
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
    if (not force and isinstance(last, dict) and last.get("version") == installed()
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
           "offset": log.stat().st_size if log else 0, "tries": [], "why": "", "told": False,
           "config": str(config) if config else None, "chief": os.environ.get("COS_ROLE") == "chief"}
    if not create(path, req):
        old = read(path)
        if old and (old["pid"], old["started"]) == (reg["pid"], reg["startedAt"]):
            print(f"cos restart-me: one is already pending, and its note stands: {old['note']!r}. End your turn now.")
            return 0
        store(path, req)  # one left from before this session's last restart, or from another process
    print(f"cos restart-me: asked. End your turn now: once this session has been idle {REQUEST_IDLE_S} s, the next "
          "`cos restart-stale` pass (`cos serve` runs one each minute) types /restart here, and the pass after sends "
          + ("your note" if note else "a line saying it restarted") + " over Reason; a prompt that reaches you "
          "first drops the request. The restart loads the installed Claude Code, plugins, skills, settings files and "
          "hook code anew; your appended system prompt (your terms) stays as launched until a fresh launch.")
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
        heads = chiefs()
        asked, failed = answer(name, dry, {s["pid"] for s in heads})
        found = workers(name)
        if found is None:
            print("cos restart-stale: rex-agents status --all failed", file=sys.stderr)
            return 1
        if not name:
            found += heads
        for s in found:
            if s["conv"] in asked:  # its restart-me request decides when it restarts
                continue
            what = verdict(s, to, now())
            label = f"{s['name']}: "
            if what == "current":
                continue
            r = recs.get(s["conv"])
            if not r or r.get("to") != to:
                r = recs[s["conv"]] = {"to": to, "tries": []}
            r["seen"] = now()
            if what == "tell":
                if dry:
                    print(label + f"would tell it runs {s['version']}, not {to}")
                elif r.get("told") != to and tell(s["conv"], TELL.format(old=s["version"], new=to)):
                    r["told"] = to
                    print(label + f"told it runs {s['version']}, not {to}")
                continue
            if what != "restart":
                print(label + what.replace("wait:", "waits:", 1))
                held = now() - s["since"] if s["since"] else 0
                if not dry and s["status"] == "shell" and held >= SHELL_S:
                    stalled(s, r, to, "shell", f"its background shell or Monitor has run {int(held // 3600)} h; "
                                               "stop it, or restart the session by hand with /restart")
                continue
            if dry:
                print(label + f"would restart {s['version']} -> {to}")
                continue
            if r.get("cannot"):
                why = r["cannot"] if isinstance(r["cannot"], str) else CANNOT  # a record from before FINAL holds True
                print(label + "cannot restart: " + why)
                stalled(s, r, to, "cannot", why)
                continue
            if len(r["tries"]) >= CAP:
                print(label + f"stopped after {CAP} tries on {to}; restart it by hand")
                stalled(s, r, to, "cap", f"{CAP} tries to /restart it failed"
                        + (f", the last: {r['why']}" if r.get("why") else "") + "; restart it by hand")
                continue
            if r["tries"] and now() - r["tries"][-1] < RETRY_S:
                print(label + f"waits: next try in {int(RETRY_S - (now() - r['tries'][-1]))} s")
                continue
            r["tries"].append(now())
            save()  # the try is on disk before any key is typed
            ok, why, keyed = restart(s, onto(s["pid"], to), f"on {to}")
            print(label + (f"restarted {s['version']} -> {to}" if ok else f"not restarted: {why}"))
            failed += not ok
            if ok:
                r["done"] = now()
            elif why in FINAL.values():  # never tried again on this version
                r["cannot"] = why
            elif not keyed:  # no key reached the pane: a race, not a try
                r["tries"].pop()
            else:
                r["why"] = why  # the last failed try's, for the alert at CAP
        if not name:  # a session current, or unseen FORGET_S, needs no record
            current = {s["conv"] for s in found if verdict(s, to, now()) == "current"}
            seen = {s["conv"] for s in found}
            for conv in [c for c in recs
                         if c in current or c not in seen and now() - recs[c].get("seen", 0) > FORGET_S]:
                del recs[conv]
    return 1 if failed and not auto else 0


if __name__ == "__main__":  # cos restart-me reaches me() alone: cos restart-stale passes its arguments through
    sys.exit((me if os.environ.get("COS_INVOKED_AS") == "cos restart-me" else main)(sys.argv[1:]))
