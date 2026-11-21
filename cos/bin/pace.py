"""cos pace: a slower heartbeat for one ledger, never a stopped one.

  cos pace <every> [--for <duration>]   every 6m to 60m, --for up to 12h (8h by default)
  cos pace off | normal                 back to every launchd run

`cos pace` writes $LEDGER_DIR/heartbeat-pace.json atomically:
{"every_s", "until", "last_full", "head"}, times in epoch seconds; last_full and head
stay null until the first full cycle. `cos heartbeat --once --all` skips a paced ledger
(skip) until last_full + every_s, unless the ledger's head seq moved (any event: a lead's
say or set, an ask, an answer) or a reminder came due; after each full cycle it records
last_full and head (ran). An expired or unreadable file is removed and never blocks a
cycle. Runs under the system python3 (3.9); stdlib only.
"""

import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

try:
    from prstate import epoch, now_iso  # beside heartbeat.py
except ImportError:  # imported as cos.bin.pace by cos/cli.py
    from .prstate import epoch, now_iso

NAME = "heartbeat-pace.json"
EVERY_MIN, EVERY_MAX = 6 * 60, 60 * 60
FOR_MAX, FOR_DEFAULT = 12 * 3600, 8 * 3600
USAGE = "usage: cos pace <every: 6m..60m> [--for <duration: up to 12h, default 8h>] | cos pace off"


def seconds(text):
    """Seconds in '<n>s', '<n>m' or '<n>h'; None when it is not one."""
    m = re.fullmatch(r"([1-9][0-9]{0,5})([smh])", text)
    return int(m[1]) * {"s": 1, "m": 60, "h": 3600}[m[2]] if m else None


def hhmm(at):
    return datetime.fromtimestamp(at).strftime("%H:%M")


def write(ledger, pace):
    """Replace the pace file with pace: a temp file beside it, then a rename."""
    fd, tmp = tempfile.mkstemp(dir=ledger, prefix=f".{NAME}.")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(pace, f)
            f.write("\n")
        os.replace(tmp, Path(ledger) / NAME)
    except BaseException:
        os.unlink(tmp)
        raise


def read(ledger, now):
    """(pace, problem): the valid, unexpired pace or None, and why a file there is not one."""
    try:
        p = json.loads((Path(ledger) / NAME).read_text())
    except FileNotFoundError:
        return None, None
    except (OSError, ValueError) as exc:
        return None, f"unreadable ({exc})"
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    if not (isinstance(p, dict) and num(p.get("every_s")) and EVERY_MIN <= p["every_s"] <= EVERY_MAX
            and num(p.get("until")) and p["until"] <= now + FOR_MAX
            and (p.get("last_full") is None or num(p["last_full"]))
            and (p.get("head") is None or num(p["head"]))):
        return None, "unreadable (not {every_s, until, last_full, head} within the caps)"
    if now >= p["until"]:
        return None, "expired"
    return p, None


def skip(ledger, board, now):
    """When this --once --all run may skip the paced ledger, the time its next full cycle is
    due; None to run it. An expired or unreadable pace file is removed, with one line."""
    p, problem = read(ledger, now)
    if problem:
        try:
            os.remove(Path(ledger) / NAME)
        except FileNotFoundError:
            pass
        except OSError as exc:
            problem += f"; not removed: {exc}"
        print(f"cos-heartbeat: {now_iso()} {ledger}: pace {problem}; removed, full cycles", file=sys.stderr)
        return None
    if not p or p.get("last_full") is None or board.get("head") != p.get("head"):
        return None
    # A reminder that came due since the last full cycle is sent now, not when the pace allows;
    # data this cannot read runs the cycle, which reports it.
    try:
        for t in board.get("tasks") or []:
            if t.get("state") in ("done", "dropped"):
                continue
            for r in t.get("reminders") or []:
                due = epoch(r.get("due") or "")
                if due is None or p["last_full"] < due <= now:
                    return None
    except (AttributeError, TypeError):
        return None
    due = p["last_full"] + p["every_s"]
    return due if now < due else None


def ran(ledger, head, at):
    """Record a full cycle that started at `at` on a ledger still paced."""
    p, problem = read(ledger, at)
    if p:
        # shortcut: a `cos pace` between this read and the rename is overwritten (or a
        # `cos pace off` undone) by the old pace; the window is one write long. Lock if it bites.
        write(ledger, dict(p, last_full=at, head=head))


def board_line(ledger, now):
    """`paced: every <m>m until <HH:MM> (next <HH:MM>)`, or None when not paced. Read-only."""
    p, _ = read(ledger, now)
    if not p:
        return None
    nxt = max(now, (p.get("last_full") or 0) + p["every_s"])
    return f"paced: every {p['every_s'] // 60}m until {hhmm(p['until'])} (next {hhmm(nxt)})"


def main(args):
    ledger = os.environ.get("LEDGER_DIR")
    if not ledger or not (Path(ledger) / "events.jsonl").is_file():
        print(f"cos pace: LEDGER_DIR {ledger or '(unset)'} is not a ledger; run it from the chief's shell",
              file=sys.stderr)
        return 2
    if args in (["off"], ["normal"]):
        try:
            os.remove(Path(ledger) / NAME)
            print(f"cos pace: {Path(ledger).name} back to every heartbeat run")
        except FileNotFoundError:
            print(f"cos pace: {Path(ledger).name} was not paced")
        return 0
    if len(args) not in (1, 3) or (len(args) == 3 and args[1] != "--for"):
        print(USAGE, file=sys.stderr)
        return 2
    every = seconds(args[0])
    span = seconds(args[2]) if len(args) == 3 else FOR_DEFAULT
    if every is None or not EVERY_MIN <= every <= EVERY_MAX or every % 60:
        print(f"cos pace: every must be whole minutes from 6m to 60m, not {args[0]}; {USAGE}", file=sys.stderr)
        return 2
    if span is None or span > FOR_MAX:
        print(f"cos pace: --for must be a duration up to 12h, not {args[2]}; {USAGE}", file=sys.stderr)
        return 2
    now = int(time.time())
    write(ledger, {"every_s": every, "until": now + span, "last_full": None, "head": None})
    print(f"cos pace: {Path(ledger).name} runs a full heartbeat cycle every {every // 60}m until {hhmm(now + span)}, "
          "and at once on a ledger event, inbox item or due reminder; cos pace off ends it")
    return 0
