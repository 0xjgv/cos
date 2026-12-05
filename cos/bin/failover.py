#!/usr/bin/env python3
"""cos failover: a Claude Code session whose account hit its usage cap moves to the next account and carries on in
the same conversation.

An account is "default" (no CLAUDE_CONFIG_DIR) or one of actions.accounts() (accounts()),
and a session's account is the one whose sessions/<pid>.json registers it. A session is a lead (a rex-agents pane
here) or a chief (a ledger's chief.json). The last assistant record of its transcript says whether its account is
capped, by Claude Code's error fields, never its text. A capped session moves to the next account that is not capped
(accounts() order, round), at a safe point (idle, its prompt empty: restart.type_command): /exit, its transcript
copied there, then a lead resumes through rex-agents and a chief through cos chief, typed into its pane's shell
(restart.reopen_chief, as cos restart-stale restarts a chief). It stays there after the reset, since a move rebuilds
its prompt cache. With every account capped nothing moves, and the human gets one pop-up per earliest reset.

Its record, <state root>/.sessions/failover.json: {"caps": {account: resets_at}, "moved": {session id: [the uuid of
the cap record it moved for, its resets_at]}, "alerted": the earliest reset last popped up, or null}: the uuid, since a
fresh cap on the new account can carry the same reset as the copied one."""
import json
import os
import shlex
import shutil
import sys
import time
from contextlib import nullcontext
from pathlib import Path

import actions
import deliver
import effects
import identities
import restart
import revive
from revive import now, popup

USAGE = "usage: cos failover [--dry-run] | cos failover --auto"
TAIL = 1 << 20  # shortcut: only a transcript's last MiB is read; an assistant record before it reads as no limit
TEXT = "cos: {src} hit its usage cap, resets {at}; this conversation moved to {to}. Continue where you stopped."
# The dialogs Claude Code shows in a session's pane that cos answers. shows: the lines that tell it, the first its
# heading (its cursor row is the first ❯ row below the last line that reads it); rows: the rows cos knows, in screen
# order, each its exact text or a (prefix, suffix) pair; picks: the row cos picks for each answer it gives. A row no
# answer names is never picked, and the cursor moves only between the rows named, so the usage cap's 3, which spends
# money, is never reached: its cursor must already be on 1.
DIALOGS = {
    "usage-cap": {"shows": ("What do you want to do?", "Stop and wait for limit to reset"),
                  "rows": {"stop": "1. Stop and wait for limit to reset"}, "picks": {"stop": "stop"}},
}


def classify(record):
    """("cap", resets_at) for a usage cap, ("rate", None) for a per-minute 429, ("overloaded", None) for a 529, else
    None."""
    if not isinstance(record, dict) or not record.get("isApiErrorMessage"):
        return None
    if record.get("apiError") == "usage_limit_reached":
        at = ((record.get("apiErrorParams") or {}).get("rate_limit_info") or {}).get("resetsAt")
        return "cap", at if isinstance(at, (int, float)) else None
    if record.get("error") == "rate_limit":
        return "rate", None
    if record.get("apiErrorType") == "overloaded_error":
        return "overloaded", None
    return None


def last_limit(path):
    """classify() of the transcript's last assistant record, past the metadata Claude Code writes after it, with that
    record's uuid; None when there is none, it is no limit or the file cannot be read."""
    try:
        with open(path, "rb") as f:
            f.seek(max(0, f.seek(0, os.SEEK_END) - TAIL))
            lines = f.read().splitlines()
    except (OSError, TypeError):
        return None
    for line in reversed(lines):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get("type") == "assistant":
            got = classify(r)
            return got and (*got, r.get("uuid"))
    return None


def home(account):
    return Path.home() / ".claude" if account == "default" else Path(account)


def short(account):
    return account.replace(str(Path.home()), "~", 1)


def when(at):
    return time.strftime("%a %H:%M", time.localtime(at))


def dialog(pane):
    """(name, cursor row) of the DIALOGS entry the pane shows, read without its dim runs (restart.undim) and with each
    no-break space a space, the cursor row stripped ("" when none shows); None when it shows none."""
    lines = restart.undim(restart.vt(pane)).replace("\xa0", " ").splitlines()
    for name, d in DIALOGS.items():
        head = max((i for i, line in enumerate(lines) if d["shows"][0] in line), default=None)
        if head is not None and all(any(sign in line for line in lines[head:]) for sign in d["shows"][1:]):
            return name, next((x.strip() for x in lines[head + 1:] if x.lstrip().startswith(restart.PROMPT)), "")
    return None


def row(name, cursor):
    """The name of DIALOGS[name]'s row that the cursor row reads exactly (❯, a space, the row), else None."""
    mark = restart.PROMPT + " "
    text = cursor[len(mark):] if cursor.startswith(mark) else None
    return next((r for r, want in DIALOGS[name]["rows"].items() if text is not None and (
        text == want if isinstance(want, str) else text.startswith(want[0]) and text.endswith(want[1]))), None)


def answer(pane, name, choice):
    """Picks DIALOGS[name]'s row for choice in the pane: its cursor moved there a row at a time (down or up), then
    Enter, each key only once a fresh read shows that dialog with its cursor on a row named there. None once Enter
    went, else why no further key went."""
    rows, want = list(DIALOGS[name]["rows"]), DIALOGS[name]["picks"].get(choice)
    if want is None:
        return f"cos picks nothing in its {name} dialog for {choice}; no key"
    for _ in range(2 * len(rows)):
        shown = dialog(pane)
        if not shown or shown[0] != name:
            return f"its pane no longer shows its {name} dialog"
        at = row(name, shown[1])
        if at is None:
            return f"its {name} dialog's cursor row reads {shown[1]!r}, no row cos picks from; no key"
        if at == want:
            restart.rex_key(pane, "enter")
            return None
        restart.rex_key(pane, "down" if rows.index(want) > rows.index(at) else "up")
        restart.sleep(restart.STEP_S)
    return f"its {name} dialog's cursor did not reach its row in {2 * len(rows)} keys"


def sessions(timeout=None):
    """Each lead and chief here that runs Claude Code under an account, as {kind, name, pid, pane, ledger, account,
    sid, conv, transcript}; None when rex-agents cannot be read within timeout (effects.live_workers')."""
    live = effects.live_workers(timeout=timeout)
    if live is None:
        return None
    found = [("lead", w["name"], restart.foreground(w), w, None) for w in live]
    found += [("chief", f"{Path(ledger).name} chief", s["pid"], s["pane"], ledger)
              for ledger in effects.ledgers()[1] for s in restart.chief_sessions(ledger) if s["pane"]]
    out = []
    for kind, name, pid, pane, ledger in found:
        regs = [(a, restart.registry(pid, str(home(a)))) for a in accounts()] if pid else []
        account, reg = next(((a, r) for a, r in regs if r), (None, None))
        if account:
            sid = reg["sessionId"]
            out.append({"kind": kind, "name": name, "pid": pid, "pane": pane, "ledger": ledger, "account": account,
                        "sid": sid, "conv": f"claude-code:{sid}",
                        "transcript": restart.transcript(pid, str(home(account)))})
    return out


def accounts():
    """"default", then each of actions.accounts(): the logins a session can run on."""
    return ["default", *actions.accounts()]


def target(account, caps):
    """The next account after account, in accounts() order and round, that is not capped; None when all are."""
    order = accounts()
    i = order.index(account) if account in order else len(order)
    return next((a for a in order[i + 1:] + order[:i] if a not in caps), None)


def copy(transcript, to):
    """The transcript, and the directory of the same name beside it if any, copied into the account to under the same
    project directory, private as the original; the original stays as it is. None, or why it failed and what to do."""
    dest = home(to) / "projects" / transcript.parent.name
    try:
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copy(transcript, dest / transcript.name)
        if transcript.with_suffix("").is_dir():
            shutil.copytree(transcript.with_suffix(""), dest / transcript.stem, dirs_exist_ok=True)
    except OSError as exc:
        return f"copying its transcript there failed ({exc}); copy {transcript} into {home(to) / 'projects'}/ first"
    return None


def safe(s):
    """None when the session may take /exit: idle restart.IDLE_S by its registry (restart.settled, as restart-stale
    waits), then restart.ready (a prompt showing, not vim normal mode); else why not."""
    config = str(home(s["account"]))
    reg = restart.registry(s["pid"], config)
    if not reg:
        return "its registry entry is gone"
    wait = restart.settled(restart.session(reg, s["pane"], s["kind"], config), now(), restart.IDLE_S)
    return wait[len("wait: "):] if wait else restart.ready(s["pane"], s["pid"], config)


def exited(s):
    """Whether the session's pane is ready for its next step after /exit: a shell, or for a lead closed by Rex,
    which closes a rex-agents worker's pane with its process."""
    if effects.husk(s["pane"]):
        return True
    live = effects.live_workers() if s["kind"] == "lead" else None
    return live is not None and all(w["block"] != s["pane"]["block"] for w in live)


def move(s, at, uuid, to, moved, save, dry):
    """Moves the capped session s (capped until at) to the account to, at a safe point; False when it failed after a
    key reached its pane."""
    say = lambda msg: print(f"{s['name']}: {msg}")
    src, dst = short(s["account"]), short(to)
    text = TEXT.format(src=src, at=when(at), to=dst)
    if dry:
        say(f"would move from {src} to {dst}")
        return True
    config = "" if to == "default" else to
    if s["kind"] == "lead":
        found = deliver.lead_of(s["conv"])
        if found is effects.READ_FAILED or not found or found[1].get("state") in ("done", "dropped"):
            say("waits: a ledger cannot be read" if found is effects.READ_FAILED else "leads no open task; left alone")
            return True
        ledger, t = found
        no = effects.refusal(t, s["conv"], elsewhere=False, clean=False)
        if no:
            say(f"not moved: {no[1]}")
            return True
        owner = (t.get("fields") or {}).get("owner") or ""
        if identities.owner_hash(owner) is None:
            say("not moved: its task records no owner")
            return True
        # What reopen runs, as its owner, before leadpane places it.
        by_hand = shlex.join(["env", "-u", "CLAUDE_CONFIG_DIR", *identities.env_args(owner), f"LEDGER_DIR={ledger}",
                              *revive.resume_argv(t, text, config)])
    shown = dialog(s["pane"])
    if shown and shown[0] == "usage-cap":  # it shows no prompt until answered; the idle window then starts over
        why = answer(s["pane"], "usage-cap", "stop")
        say("waits: " + (why or "answered its usage-cap dialog with 1 (stop and wait)"))
        return True
    if s["kind"] == "chief":
        wait = safe(s)  # restart.reopen_chief checks that it is ready; the idle window comes first
        if wait:
            say(f"waits: {wait}")
            return True
    start = identities.lstart(s["pid"]) or None  # read before /exit, so a pid reused after it reads as exited
    if start is None:
        say("waits: ps cannot read its process")
        return True
    moved[s["sid"]] = [uuid, at]
    save()  # before any key: the conversation it resumes still ends with this cap, which is not its new account's
    stuck = f"cos failover: {s['name']} hit {src}'s usage cap, resets {when(at)}, and cos typed /exit to move it to {dst}"
    if s["kind"] == "chief":
        ok, why, entered = restart.reopen_chief(dict(s, start=start, config=str(home(s["account"]))), text, stuck,
                                                config=str(home(to)), after=lambda: copy(s["transcript"], to))
        if not entered:
            del moved[s["sid"]]
            say(f"waits: {why}")
            return True
        say(f"moved from {src} to {dst}" if ok else f"failed: {why}")
        return ok
    ok, why, _ = restart.type_command(s["pane"], s["pid"], "/exit", check=lambda: safe(s))
    if not ok:
        del moved[s["sid"]]
        say(f"waits: {why}")
        return True
    if not restart.until(lambda: not restart.alive(s["pid"], start), restart.EXIT_S):
        popup(f"{stuck}, but it has not exited after {restart.EXIT_S} s; look at its pane.")
        say(f"failed: not exited after {restart.EXIT_S} s")
        return False
    failed = copy(s["transcript"], to)
    if failed:
        popup(f"{stuck}, but {failed}. By hand: {by_hand}")
        say(f"failed: {failed}")
        return False
    # A pane Rex has not closed, a shell or not, goes to reopen to close, so the lead never has two.
    closed = restart.until(lambda: exited(s), restart.EXIT_S) and not effects.husk(s["pane"])
    notes = []
    if not revive.reopen(ledger, t, None if closed else s["pane"], text, notes.append, config):
        popup(f"{stuck}, but its resume failed: {notes[-1] if notes else 'no reason given'}. By hand: {by_hand}")
        say(f"failed: {'; '.join(notes)}")
        return False
    env = dict(os.environ, LEDGER_DIR=ledger)
    effects.run("ledger", "set", t["id"], "--as", "failover", f"account={to}", env=env, timeout=20)
    effects.run("ledger", "say", t["id"], "--as", "failover",
                f"failover: {src} hit its usage cap, resets {when(at)}; moved to {dst}", env=env, timeout=20)
    say(f"moved from {src} to {dst}")
    return True


def alert(recs, caps, waiting, dry):
    """One pop-up per earliest reset while every account is capped."""
    first = min(caps, key=caps.get)
    if recs.get("alerted") == caps[first]:
        return
    text = (f"cos: every Claude account is capped; earliest reset {when(caps[first])} on {short(first)}; "
            + (f"{waiting} sessions wait" if waiting != 1 else "1 session waits"))
    if dry:
        print("would pop up: " + text)
    elif popup(text):
        recs["alerted"] = caps[first]
        print("popped up: " + text)


def main(argv):
    if argv not in ([], ["--auto"], ["--dry-run"]):
        print(USAGE, file=sys.stderr)
        return 2
    dry = argv == ["--dry-run"]
    found = sessions(effects.SUPERVISOR_S if argv == ["--auto"] else None)
    if found is None:
        print("cos failover: rex-agents status --all failed", file=sys.stderr)
        return 1
    t, failed = now(), 0
    records = nullcontext((revive.peek("failover.json"), lambda: None)) if dry else revive.records("failover.json")
    with records as (recs, save):
        caps = recs["caps"] = {a: r for a, r in (recs.get("caps") or {}).items() if r > t}
        moved = recs["moved"] = {sid: m for sid, m in (recs.get("moved") or {}).items()
                                 if isinstance(m, list) and len(m) == 2 and m[1] > t}
        capped = []
        for s in found:
            got = last_limit(s["transcript"])
            if got and got[0] == "cap" and got[1] and got[1] > t and moved.get(s["sid"], [None])[0] != got[2]:
                caps[s["account"]] = max(caps.get(s["account"], 0), got[1])
                capped.append((s, got[1], got[2]))
        stuck = [s for s, _, _ in capped if target(s["account"], caps) is None]
        if stuck:
            alert(recs, caps, len(stuck), dry)
        for s, at, uuid in capped:
            to = target(s["account"], caps)
            if to:
                failed += not move(s, at, uuid, to, moved, save, dry)
    return 1 if failed and argv != ["--auto"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
