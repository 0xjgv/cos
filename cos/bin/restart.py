#!/usr/bin/env python3
"""cos restart-stale: move each agent session that runs a stale Claude Code onto the installed one, at a safe point.

A session is a rex-agents worker pane on this machine (leads, role workers, poteto runners) or a ledger's chief. Claude
Code's own registry, <config>/sessions/<pid>.json, gives its version and its state. A worker that has been idle IDLE_S
gets Claude Code's /restart typed into its prompt: the same process, pane and conversation, on the installed binary,
with no SessionEnd. /restart refuses while Remote Control is connected, so only that refusal gets Remote Control
disconnected and /restart typed again (it reconnects by itself after); a build without /restart keeps it. A chief is
told once per version and never restarted. A worker cos cannot restart (a shell held SHELL_S, CAP failed tries, no
/restart) is reported once per installed version: to the chief of the task it leads, else to the human by pop-up. A
record outlives a pass that misses its session (a failed pane read) until the session is unseen FORGET_S."""
import json
import os
import re
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import deliver
import effects
from revive import popup, records

USAGE = "usage: cos restart-stale [--dry-run] [--name <worker>] | cos restart-stale --auto"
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
CANNOT = f"its Claude Code has no /restart ({UNKNOWN}); restart it by hand"
TELL = ("cos: this session runs Claude Code {old}; {new} is installed. When you are idle, run /remote-control, "
        "disconnect, then /restart: it keeps this conversation.")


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


def vim(pid):
    """Whether the session's prompt has vim keys: editorMode in the user settings of the config dir holding its
    registry entry. shortcut: project, local and --settings files are not read; read them when a session sets
    editorMode there."""
    for home in homes():
        if (Path(home) / "sessions" / f"{pid}.json").is_file():
            try:
                return json.loads((Path(home) / "settings.json").read_text()).get("editorMode") == "vim"
            except (OSError, ValueError, AttributeError):
                return False
    return False


def transcript(pid):
    """The session's transcript, <config>/projects/<dir>/<sessionId>.jsonl in the config dir holding its registry
    entry, or None: a session cos failover moved left an older copy in the account it left."""
    for home in homes():
        reg = registry(pid, home)
        if reg:
            return next(Path(home).glob(f"projects/*/{reg['sessionId']}.jsonl"), None)
    return None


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


def session(reg, pane, kind):
    return {"pid": reg["pid"], "conv": f"claude-code:{reg['sessionId']}", "name": reg.get("name") or "?",
            "version": reg.get("version"), "status": reg.get("status"), "waiting": reg.get("waitingFor"),
            "since": (reg.get("statusUpdatedAt") or 0) / 1000 or None, "pane": pane, "kind": kind}


def verdict(s, to, t):
    """current, tell (a chief), restart, or "wait: <why>": the one place that says when a session is safe."""
    if not to or not s["version"] or s["version"] == to:
        return "current"
    if s["kind"] == "chief":
        return "tell"
    if s["status"] in BUSY:
        return f"wait: {BUSY[s['status']]}" + (f" ({s['waiting']})" if s["waiting"] else "")
    if s["status"] != "idle":
        return f"wait: status {s['status']!r} is not idle"
    if not s["since"]:
        return "wait: its registry says idle but not since when"
    if t - s["since"] < IDLE_S:
        return f"wait: idle {int(t - s['since'])} s of {IDLE_S}"
    return "restart"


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


def ready(pane, pid):
    """None when the session is idle with a prompt showing, else why not."""
    reg = registry(pid)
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
    if "-- NORMAL --" in footer or vim(pid) and "-- INSERT --" not in footer:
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
    ok, why, keyed = type_command(pane, pid, "/remote-control")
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
    if not until(lambda: not ((registry(pid) or {}).get("bridgeSessionId")), ANSWER_S):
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


def attempt(s, to):
    """(entered, why, keyed, reply): /restart typed and entered; reply "landed" once the same process runs version to,
    by lsof and by its own registry, else RC_REFUSAL or UNKNOWN once Claude Code writes it to the session's
    transcript, else None. The transcript, not the screen: a screen wraps a reply and scrolls an old one off."""
    pane, pid = s["pane"], s["pid"]
    if prompt(pane) == "/remote-control":  # an earlier pass's, left when its session stopped being ready
        erase(pane, "/remote-control", lambda: ready(pane, pid))
    log = transcript(pid)
    try:
        at = log.stat().st_size if log else 0
    except OSError:
        log = None
    ok, why, keyed = type_command(pane, pid, "/restart")
    if not ok:
        return False, why, keyed, None

    def reply():
        if binary(pid) == to:  # re-exec'd: only the registry tells when it is done
            return "landed" if (registry(pid) or {}).get("version") == to else None
        try:
            with open(log, "rb") as f:
                f.seek(at)
                new = f.read().decode("utf-8", "replace")
        except (OSError, TypeError):
            return None
        return next((m for m in (RC_REFUSAL, UNKNOWN) if m in new), None)
    return True, "", True, until(reply, RESTART_S)


def restart(s, to):
    """(ok, why, keyed): /restart, and when Claude Code refuses it for Remote Control, Remote Control off and /restart
    again. Remote Control stays on until Claude Code has shown it has /restart: why is CANNOT when it has none."""
    ok, why, keyed, got = attempt(s, to)
    if got == RC_REFUSAL:
        ok, why, _ = disconnect(s)
        if not ok:
            return False, f"Remote Control: {why}", True
        ok, why, keyed, got = attempt(s, to)
        keyed = True
    if not ok:
        return False, why, keyed
    if got == "landed":
        return True, "", True
    if got == UNKNOWN:
        return False, CANNOT, True
    line = next((l.strip() for l in screen(s["pane"]).splitlines() if "restart" in l.lower() and "⎿" in l), "")
    return False, f"still not on {to} after {RESTART_S} s" + (f": {line}" if line else ""), True


def started(pid):
    """pid's start as ps prints it in UTC (cos/chief.py started()), or None when ps finds no such process or fails."""
    ok, out, _ = effects.run("ps", "-o", "lstart=", "-p", str(pid), env=dict(os.environ, TZ="UTC", LC_ALL="C"))
    return out.strip() if ok else None


def alive(pid, start):
    """Whether pid is the process that started at start, so a reused pid is not: chief.json's start, say."""
    return started(pid) == start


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


def alert(s, to, why):
    """Who was told that cos cannot move the stale worker s onto to, and why: the chief of the task it leads, else the
    human by pop-up, also when a ledger cannot be read (no chief can be found without its board); None when no one
    was reached, so the next pass tries again."""
    import review_queue  # here, not at the top: review_queue imports restart
    found = deliver.lead_of(s["conv"])
    found = None if found is effects.READ_FAILED else found
    task = f" It leads {found[1].get('lead') or found[1]['id']} in {Path(found[0]).name}." if found else ""
    text = (f"cos restart-stale: {s['name']} ({s['conv']}) runs Claude Code {s['version']}, not the installed {to}, "
            f"and cos cannot restart it: {why}.{task}")
    if found and review_queue.send_chief(found[0], text)[0]:
        return "its chief"
    return "the human by pop-up" if popup(text) else None


def stalled(s, r, to, kind, why):
    """alert() once per session, installed version (r, its record, starts over on a new one) and kind of stall."""
    if kind in r.get("alerted", []):
        return
    who = alert(s, to, why)
    if who:
        r["alerted"] = r.get("alerted", []) + [kind]
        print(f"{s['name']}: alerted {who}: {why}")


@contextmanager
def nullrecords():
    yield {}, lambda: None


def main(argv):
    auto, dry = argv == ["--auto"], "--dry-run" in argv
    name = argv[argv.index("--name") + 1] if "--name" in argv and argv.index("--name") + 1 < len(argv) else None
    if not auto and ([a for a in argv if a not in ("--dry-run", "--name", name)]
                     or "--name" in argv and not (name and not name.startswith("-"))):
        print(USAGE, file=sys.stderr)
        return 2
    to = installed()
    found = workers(name)
    if found is None:
        print("cos restart-stale: rex-agents status --all failed", file=sys.stderr)
        return 1
    if not name:
        found += chiefs()
    failed = 0
    with (nullrecords() if dry else records("restarts.json")) as (recs, save):
        for s in found:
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
                print(label + "cannot restart: " + CANNOT)
                stalled(s, r, to, "cannot", CANNOT)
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
            ok, why, keyed = restart(s, to)
            print(label + (f"restarted {s['version']} -> {to}" if ok else f"not restarted: {why}"))
            failed += not ok
            if ok:
                r["done"] = now()
            elif why == CANNOT:  # never tried again on this version
                r["cannot"] = True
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


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
