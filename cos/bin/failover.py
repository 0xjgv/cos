#!/usr/bin/env python3
"""cos failover: a Claude Code session whose account hit its usage cap moves to the next account and carries on in
the same conversation.

An account is "default" (no CLAUDE_CONFIG_DIR) or an actions.accounts() directory holding .claude.json (accounts()),
and a session's account is the one whose sessions/<pid>.json registers it. A session is a lead (a rex-agents pane
here) or a chief (a ledger's chief.json). The last assistant record of its transcript says whether its account is
capped, by Claude Code's error fields, never its text. A capped session moves to the next account that is not capped
(accounts() order, round), at a safe point (idle, its prompt empty: restart.type_command): /exit, its transcript
copied there, then a lead resumes through rex-agents and a chief through cos chief, typed into its pane's shell. It
stays there after the reset, since a move rebuilds its prompt cache. With every account capped nothing moves, and the
human gets one pop-up per earliest reset.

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
from revive import popup

USAGE = "usage: cos failover [--dry-run] | cos failover --auto"
TAIL = 1 << 20  # shortcut: only a transcript's last MiB is read; an assistant record before it reads as no limit
EXIT_S = 30  # how long a session has to exit after /exit, and its pane to close or show its shell
START_S = 30  # how long a chief's reopen line has to run Claude Code again
TEXT = "cos: {src} hit its usage cap, resets {at}; this conversation moved to {to}. Continue where you stopped."


def now():
    return time.time()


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


def sessions():
    """Each lead and chief here that runs Claude Code under an account, as {kind, name, pid, pane, ledger, account,
    sid, conv, transcript}; None when rex-agents cannot be read."""
    live = effects.live_workers()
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
    """"default", then each actions.accounts() directory holding a .claude.json: the logins a session can run on."""
    return ["default", *(d for d in actions.accounts() if os.path.isfile(os.path.join(d, ".claude.json")))]


def target(account, caps):
    """The next account after account, in accounts() order and round, that is not capped; None when all are."""
    order = accounts()
    i = order.index(account) if account in order else len(order)
    return next((a for a in order[i + 1:] + order[:i] if a not in caps), None)


def flags(args):
    """The chief's own launch flags from chief.json (--model, --settings, ...), less the ones that name its
    conversation, which the move gives as --resume; [] for a record from before cos kept them."""
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        return []
    out, skip = [], False
    for a in args:
        if skip and not a.startswith("-"):
            skip = False
        elif a in ("--resume", "-r", "--session-id"):
            skip = True
        elif a not in ("--continue", "-c", "--fork-session") and not a.startswith(("--resume=", "--session-id=")):
            skip = False
            out.append(a)
    return out


def copy(transcript, to):
    """The transcript, and the directory of the same name beside it if any, copied into the account to under the same
    project directory, private as the original; the original stays as it is."""
    dest = home(to) / "projects" / transcript.parent.name
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy(transcript, dest / transcript.name)
    if transcript.with_suffix("").is_dir():
        shutil.copytree(transcript.with_suffix(""), dest / transcript.stem, dirs_exist_ok=True)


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
    if revive.husk(s["pane"]):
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
    config = ["-u", "CLAUDE_CONFIG_DIR"] if to == "default" else [f"CLAUDE_CONFIG_DIR={to}"]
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
                              *revive.resume_argv(t, text, "" if to == "default" else to)])
    else:
        ledger = s["ledger"]
        try:
            rec = json.loads((Path(ledger) / "chief.json").read_text())
        except (OSError, ValueError):
            rec = {}
        rec = rec if isinstance(rec, dict) else {}
        cwd = rec.get("cwd") or str(Path.home())
        by_hand = f"cd {shlex.quote(cwd)} && " + shlex.join(
            ["env", *config, f"LEDGER_DIR={ledger}", "cos", "chief", *flags(rec.get("args")), "--resume", s["sid"],
             text])
    remote = bool((restart.registry(s["pid"]) or {}).get("bridgeSessionId"))
    start = restart.lstart(s["pid"])  # read before /exit, so a pid reused after it reads as exited
    if start is None:
        say("waits: ps cannot read its process")
        return True
    moved[s["sid"]] = [uuid, at]
    save()  # before any key: the conversation it resumes still ends with this cap, which is not its new account's
    ok, why, _ = restart.type_command(s["pane"], s["pid"], "/exit", check=lambda: safe(s))
    if not ok:
        del moved[s["sid"]]
        say(f"waits: {why}")
        return True
    stuck = f"cos failover: {s['name']} hit {src}'s usage cap, resets {when(at)}, and cos typed /exit to move it to {dst}"
    if not restart.until(lambda: not restart.alive(s["pid"], start), EXIT_S):
        popup(f"{stuck}, but it has not exited after {EXIT_S} s; look at its pane.")
        say(f"failed: not exited after {EXIT_S} s")
        return False
    try:
        copy(s["transcript"], to)
    except OSError as exc:
        popup(f"{stuck}, but copying its transcript there failed ({exc}); copy {s['transcript']} into "
              f"{home(to) / 'projects'}/, then by hand: {by_hand}")
        say(f"failed: copying its transcript: {exc}")
        return False
    if s["kind"] == "lead":
        # A pane Rex has not closed, a shell or not, goes to reopen to close, so the lead never has two.
        closed = restart.until(lambda: exited(s), EXIT_S) and not revive.husk(s["pane"])
        notes = []
        if not revive.reopen(ledger, t, None if closed else s["pane"], text, notes.append,
                             "" if to == "default" else to):
            popup(f"{stuck}, but its resume failed: {notes[-1] if notes else 'no reason given'}. By hand: {by_hand}")
            say(f"failed: {'; '.join(notes)}")
            return False
        env = dict(os.environ, LEDGER_DIR=ledger)
        effects.run("ledger", "set", t["id"], "--as", "failover", f"account={to}", env=env, timeout=20)
        effects.run("ledger", "say", t["id"], "--as", "failover",
                    f"failover: {src} hit its usage cap, resets {when(at)}; moved to {dst}", env=env, timeout=20)
    else:
        if not restart.until(lambda: revive.husk(s["pane"]), EXIT_S):
            popup(f"{stuck}, but its pane shows no shell to reopen it in. By hand: {by_hand}")
            say("failed: no shell in its pane after /exit")
            return False
        restart.rex_send(s["pane"], by_hand)
        restart.rex_key(s["pane"], "enter")
        if not restart.until(lambda: restart.foreground(s["pane"]), START_S):
            popup(f"{stuck}, but cos chief did not run Claude Code again in {START_S} s. By hand: {by_hand}")
            say(f"failed: no Claude Code in its pane {START_S} s after its reopen line")
            return False
    say(f"moved from {src} to {dst}")
    if remote:
        popup(f"cos failover: {s['name']} moved from {src} to {dst} at its usage cap, and its Remote Control link "
              "ended with the old session; run /remote-control in it to connect again.")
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
    found = sessions()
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
