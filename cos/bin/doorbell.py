#!/usr/bin/env python3
"""cos doorbell <ledger> <chief pid> <Rex block> [<Rex session>]: a chief's doorbell, started by `cos chief` in Rex
beside the chief and gone with it. It types one line into the idle chief's empty prompt (restart.type_command, which
checks idle and an empty prompt before typing and again before Enter), so the chief takes a turn.
An agy chief's: Reason hands an Antigravity CLI session its mail only at its next invocation, so a lead's DONE, a WAKE
or a relayed permission prompt would wait for the human's next prompt; when Reason holds unread mail for the chief while
it is idle, it rings, and Reason's PreInvocation hook delivers the mail with that turn.
A Claude Code chief's that asks the human its decisions (chief.json's asks): when one is overdue, that turn's
UserPromptSubmit hook would put it to the human (overdue), and the chief is idle, it rings, at most once in COS_BELL_MIN
minutes unless another is overdue, and a ring that did not enter again at the next read; it reads the decisions once a
minute, since that reads Restate."""
import io
import json
import os
import re
import sys
import time
from contextlib import redirect_stdout
from pathlib import Path

import claim
import effects
import ingress
import restart

LINE = "cos: you have mail."
DECISION = "cos: a decision waits on the human."
# shortcut: polls local Reason every ~3 s; drop it when Reason pushes to antigravity CLI sessions
STEP_S = 3
AGAIN_S = 60  # mail left unread after a ring rings again this much later
READ_S = 60  # a Claude Code chief's decisions are read this often
BELL_MIN = 30  # an overdue decision rings again this much later (COS_BELL_MIN)
MARKER = ">"  # agy's prompt


def now():
    return time.monotonic()


def sleep(s):
    time.sleep(s)


def alive(pid):
    return os.getppid() == pid


def vim():
    """Whether agy's composer is in vim mode (editorMode: vim): a key typed in its normal mode is a command. The mode
    the launch's per-session settings name (COS_AGY_EDITOR) wins over the user's settings.json."""
    if os.environ.get("COS_AGY_EDITOR"):
        return os.environ["COS_AGY_EDITOR"] == "vim"
    try:
        return json.loads((Path.home() / ".gemini/antigravity-cli/settings.json").read_text()).get("editorMode") == "vim"
    except (OSError, ValueError, AttributeError):
        return False


def me(conv):
    """Reason's live session for conv (its status and unread count), or None."""
    who = effects.read_json(lambda d: isinstance(d, dict) and isinstance(d.get("sessions"), list),
                            effects.REASON, "who", "--json", env=effects.as_reason(conv), timeout=20)
    live = [s for s in (who or {}).get("sessions", []) if s.get("is_me") and s.get("status") != "offline"]
    return live[-1] if live else None


def ring(pane, conv):
    def idle():
        s = me(conv)
        return None if s and s.get("status") == "idle" else "it is not idle"
    keys = (("escape", "i"), ("escape", "enter")) if vim() else ((), ("enter",))
    return restart.type_command(pane, None, LINE, check=idle, marker=MARKER, keys=keys, grey=True)


def conversation(ledger):
    """An agy chief's conversation, from chief.json, else None."""
    try:
        rec = json.loads((Path(ledger) / "chief.json").read_text())
        conv = rec.get("conv") if rec.get("harness") == "agy" else None
    except (OSError, ValueError, AttributeError):
        return None
    return f"antigravity:{conv}" if isinstance(conv, str) and conv else None


def rejoin(conv):
    """What Claude Code's SessionStart resume hook does, which agy has no event for: the chief's PR subscriptions name
    this pane (claim.resumed). Returns the WAKEs that came while it was closed, which PR.session now counts as
    delivered, so main sends them to the chief as Reason mail until a send succeeds."""
    out = io.StringIO()
    try:
        with redirect_stdout(out):
            claim.resumed(conv, os.getcwd())
    except ingress.Error as e:
        print(f"{conv}: rejoin: {e}", flush=True)
    return out.getvalue()


def overdue(ledger, pid):
    """The ids of the overdue decisions the Claude Code chief pid's next turn would put to the human (claim.fresh), the
    first claim.BATCH. An open question needs no check here: its registry reads waiting, so restart.type_command types
    nothing."""
    reg = restart.registry(pid)
    if not reg:
        return []
    conv = f"claude-code:{reg['sessionId']}"  # its registry's: chief.json's predates a /clear
    state = claim.asks_state(claim.asks_path(ledger, conv))
    return [qid for _, qid in claim.tags({"questions": claim.fresh(ledger, conv, state, False)[:claim.BATCH]})]


def unquoted(why):
    """restart.type_command's why less any prompt it quotes (repr), which may be the human's unsent draft."""
    return re.split("['\"]", why, maxsplit=1)[0].rstrip(":; ")


def said(who, ok, why, what=""):
    print(f"{time.strftime('%FT%TZ', time.gmtime())} {who}: {'rang' + what if ok else 'no ring: ' + why}", flush=True)


def main(ledger, pid, pane):
    asks = claim.asks_in_chief(ledger)
    rang, joined, missed, read, rung = None, None, "", None, []
    while alive(pid):
        if asks and (read is None or now() - read >= READ_S):
            read, ids = now(), []
            try:
                ids = overdue(ledger, pid)
            except Exception as e:  # a bad read costs this minute's ring, never the doorbell
                said(Path(ledger).name, False, f"{type(e).__name__}: {e}")
            if ids and (set(ids) - set(rung) or now() - rang >= claim.env_minutes("COS_BELL_MIN", BELL_MIN) * 60):
                ok, why, _ = restart.type_command(pane, pid, DECISION)
                said(Path(ledger).name, ok, unquoted(why), f" for {', '.join(ids)}")
                if ok:  # one that did not enter (a draft, a busy chief) is tried at the next read
                    rang, rung = now(), ids
        conv = conversation(ledger)
        s = me(conv) if conv else None
        # Only once Reason lists the chief (a resumed one after its first turn): its missed WAKEs need its address.
        if s and conv != joined:
            missed, joined = rejoin(conv), conv
        if s and missed and s.get("address") and \
                effects.run(effects.REASON, "send", s["address"], missed, timeout=60)[0]:
            missed = ""
        if s and (s.get("unread") or 0) > 0 and s.get("status") == "idle" and (rang is None or now() - rang >= AGAIN_S):
            ok, why, _ = ring(pane, conv)
            said(conv, ok, unquoted(why))
            # A ring that failed (a draft in the prompt, a turn starting) waits as long as an unanswered one.
            rang = now()
        elif s and not s.get("unread"):
            rang = None
        sleep(STEP_S)


if __name__ == "__main__":
    if len(sys.argv) not in (4, 5) or not sys.argv[2].isdigit():
        print("usage: cos doorbell <ledger> <chief pid> <Rex block> [<Rex session>]", file=sys.stderr)
        sys.exit(2)
    block = sys.argv[3]
    print(f"doorbell: watching pid {sys.argv[2]} in {block}", flush=True)
    main(sys.argv[1], int(sys.argv[2]), {"block": block, "session": sys.argv[4] if len(sys.argv) == 5 else block})
