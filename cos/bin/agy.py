"""Starts a turn in an open, idle Antigravity (agy) session: Reason holds a message for one until its next prompt, so
after the send cos types LINE, its own fixed text, into the session's Rex pane.

No key goes to the pane unless three reads agree, each right before the key (look):
1. its foreground agy holds one conversation's lock (<agy's folder>/presence/<id>.lock), the wake's: a TUI switches
   conversations, and Reason keeps listing the one it left as live;
2. Rex reads its state as idle or done, not working or blocked on a dialog;
3. its screen ends in an empty composer with no menu below it, since Rex reads idle under a menu too.
The screens were read on agy 1.6.4, with and without vim mode."""
import re
import shutil
import subprocess
import time

import effects
import leadpane

LINE = "cos: read the WAKE below"  # short, to fit one row of a narrow pane
PASTE = f"\x1b[200~{LINE}\x1b[201~"  # a bracketed paste: in vim's normal mode typed letters are commands
OPEN = "its agy pane is open, but"  # starts each cause to settle in the pane; wakes.pop_missed matches it
EMPTY = re.compile(r"(-- INSERT -- )?\? for shortcuts(\s|$)")  # the footer agy shows only while nothing is typed
TYPED = re.compile(r"(-- INSERT --)?(\s{2}|$)")
PLACEHOLDER = "(shift+tab to cycle)"  # ends the hint a session with no turn since its launch draws in the composer
STEP_S, TYPED_S, TURN_S = 0.2, 3, 10


def composer(text):
    """What the composer at the foot of the screen text holds: "" for nothing, the typed text (" " for spaces alone), or
    None when a menu, a dialog, bash mode or anything else is there."""
    lines = text.rstrip("\n").split("\n")
    rules = [i for i, line in enumerate(lines) if effects.rule(line)]
    if len(rules) < 2 or rules[-1] != len(lines) - 2 or not lines[rules[-2] + 1].startswith(">"):
        return None
    # Each row past its two cells of "> " or indent, less the blanks that pad it: any other space is typed.
    typed = "\n".join(line[2:].rstrip() for line in lines[rules[-2] + 1:rules[-1]])
    if EMPTY.match(lines[-1]):
        return "" if not typed or typed.endswith(PLACEHOLDER) else None
    return (typed or " ") if TYPED.match(lines[-1]) else None


def conversation(pid, native):
    """None when the agy process pid shows the conversation native and no other, else (result, why)."""
    if not shutil.which("lsof"):
        return "failed", f"{OPEN} lsof is not installed, so cos cannot tell which conversation it shows"
    try:
        done = subprocess.run(["lsof", "-a", "-p", str(pid), "-Fn"], capture_output=True, text=True, errors="replace",
                              stdin=subprocess.DEVNULL, timeout=effects.PANE_READ_S)
    except subprocess.TimeoutExpired:
        return "unknown", "lsof timed out, so which conversation its agy pane shows is unknown"
    except OSError as exc:
        return "failed", f"{OPEN} lsof did not run: {exc}"
    if done.returncode:
        return "failed", f"{OPEN} lsof could not read its process (exit {done.returncode}): {done.stderr[-200:]!r}"
    held = set(re.findall(r"^n.*/presence/([0-9A-Za-z-]+)\.lock$", done.stdout, re.M))
    if held == {native}:
        return None
    if not held:
        return "failed", f"{OPEN} it holds no conversation lock, so cos cannot tell which conversation it shows"
    return "failed", (f"{OPEN} it shows another conversation ({', '.join(sorted(held - {native}))}): switch it back "
                      f"with /resume {native}")


def look(pane, native):
    """(refusal, typed): refusal None when the pane is native's, idle, with LINE or nothing (typed) in its
    composer, else the (result, why) to answer. unknown is only for what a later offer may find changed with no
    human, since it pops nobody up."""
    call = ("block", "call", "-s", pane["session"], "-b", pane["block"])
    try:
        fg, status = (leadpane.rex(*call, method) for method in ("process", "program_status"))
    except leadpane.Error as exc:
        return ("unknown", f"Rex could not read its pane: {exc}"), None
    fg = fg.get("foreground") if isinstance(fg, dict) else None
    if not isinstance(fg, dict) or fg.get("name") != "agy" or not isinstance(fg.get("pid"), int):
        return ("failed", f"{OPEN} agy is not its foreground program: quit what runs there"), None
    refusal = conversation(fg["pid"], native)
    if refusal:
        return refusal, None
    try:
        state = effects.classify(status["records"], time.time())
    except (AttributeError, KeyError, TypeError, ValueError):
        return ("failed", f"{OPEN} cos cannot read the state Rex gives for it"), None
    if state == "working":
        return ("unknown", "it is mid-turn, where agy may never read a message; offered again later"), None
    if state != "idle":
        why = {"waiting_input": "it waits on a dialog: answer it",
               "hung": f"its turn has not moved for {effects.HUNG_S // 60} minutes: look at it",
               "error": "its last turn ended in an error: look at it"}.get(state, "Rex has no state for it: look at it")
        return ("failed", f"{OPEN} {why}"), None
    ok, screen, err = effects.rex(pane, "capture", "--trim")
    if not ok:
        return ("unknown", f"Rex could not capture its pane: {' '.join(err.split())[-200:]}"), None
    typed = composer(screen)
    if typed is None:
        return ("failed", f"{OPEN} no empty prompt shows, as under a menu: close what is open there"), None
    if typed not in ("", LINE):
        return ("failed", f"{OPEN} its prompt holds a draft: send or clear it"), typed
    return None, typed


def wake(pane, native, send):
    """(result, why) of starting a turn in the live session native in Rex block pane that reads the message send()
    sends it, itself (result, why). delivered only once Rex shows the turn. Nothing is sent unless look() passes:
    each later offer would queue one more copy. shortcut: Enter acts on what a human types or opens after the last
    look, whose screen read is its last; close it when agy takes a prompt for an open session some other way."""
    if not pane:
        return "failed", (f"{OPEN} cos does not know it as a Rex pane, so cannot start a turn: tell it to run cos pr "
                          "on this PR")
    try:
        found = leadpane.view(pane)
    except leadpane.Error as exc:
        return "unknown", f"Rex could not find its pane: {exc}"
    if not found:
        return "unknown", "its pane closed since cos looked"
    pane = {"session": found["session_id"], "block": pane}
    refusal, _ = look(pane, native)
    if refusal:
        return refusal
    result, sent = send()
    if result != "delivered":
        return result, f"{OPEN} {sent}; tell it to run cos pr on this PR"
    refusal, typed = look(pane, native)
    if refusal:
        return refusal
    if not typed:  # else LINE is there alone: an earlier offer left it
        ok, _, err = effects.rex(pane, "send", PASTE)
        if not ok:
            return "failed", f"{OPEN} Rex could not type there: {' '.join(err.split())[-200:]}"
        end = time.monotonic() + TYPED_S
        while not refusal and not typed and time.monotonic() < end:  # the first other look is the human's or a dialog
            time.sleep(STEP_S)
            refusal, typed = look(pane, native)
        if typed != LINE:  # no more keys, not even to erase: what is there may be the human's
            return refusal if refusal and typed is None else \
                ("failed", f"{OPEN} its prompt does not read just the line cos typed: send or clear it")
    ok, _, err = effects.rex(pane, "send-key", "enter")
    if not ok:
        return "failed", f"{OPEN} Rex could not press Enter there: {' '.join(err.split())[-200:]}"
    end = time.monotonic() + TURN_S
    while time.monotonic() < end:
        if effects.root(effects.pane_records(pane) or []).get("state") == "working":
            return "delivered", f"{sent}, and its turn started"
        time.sleep(STEP_S)
    return "failed", f"{OPEN} no turn started within {TURN_S} s of Enter: look at it"
