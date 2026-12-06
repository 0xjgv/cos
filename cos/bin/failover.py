#!/usr/bin/env python3
"""cos failover: a Claude Code session whose account hit its usage cap moves to the next account and carries on in
the same conversation there, or waits on the one decision Claude Code needs from the human before it does.

An account is "default" (no CLAUDE_CONFIG_DIR) or one of actions.accounts() (accounts()), and a session's account is the
one whose sessions/<pid>.json registers it. A session is a lead (a rex-agents pane here), a chief (a ledger's
chief.json) or an asker (a ledger's asker.json, in a Rex pane). The last assistant record of its transcript says whether
its account is capped, by Claude Code's error fields, never its text. A capped session moves to the next account that is
not capped (accounts() order, round), at a safe point (idle, its prompt empty: restart.type_command, its process
registered with the conversation cos found, checked before each key): /exit, its transcript copied there, then a lead
resumes through rex-agents and a chief through cos chief, typed into its pane's shell (restart.reopen_chief, as cos
restart-stale restarts a chief), its pane read as a shell again once the transcript is copied, right before that line.
It stays there after the reset, since a move rebuilds its prompt cache. With every account capped nothing moves, and the
human gets one pop-up per earliest reset. An asker's conversation holds only dialogs, so it is not resumed: once its
status reads idle or shell (its `cos asker --wait` keeps a background shell for good) it gets SIGTERM, only while
asker.json still records the asker cos found (its pid, start and conversation) and that pid is still that process, and a
fresh asker opens on the next account beside its chief, on any harness, in a pane Rex has (swap); it is moved once
asker.json records that fresh asker on that account and Claude Code there registers its pid with the conversation
asker.json records.

A dialog is read only as the menu a pane's screen ends with: its heading, then each of its rows (DIALOGS), with ❯ on one
at most and nothing after but its footer; an earlier menu above it, a wrapped heading or a second ❯ reads as no dialog,
so no key. A capped pane on Claude Code's usage-cap dialog gets the key 1 alone, which picks "1. Stop and wait for limit
to reset" whatever row its cursor is on, with no Enter, and only while its pane's foreground is that session's process
and Claude Code registers that process with the conversation cos found, waiting for no permission prompt, which a key
would answer behind a stale frame of that dialog; cos never moves that cursor. Its idle window then starts over; it is
said answered only once a capture of its pane reads and ends with no usage-cap menu, and one still showing, or a pane no
capture reads, START_S later gets no further key that pass. A capped conversation that runs in more than one pane,
capped there or not, is not moved, and the human gets one pop-up per cap naming its panes (notice); a ledger and a link
to it are one. Nor is a lead or chief whose copy would overwrite a file in the next account, its transcript or one in
the directory of the same name beside it (a file of that name is no part of it, never copied), that holds what the
original does not, not being its first bytes as an earlier copy is, or whose transcript, that directory or anything in
it is a link, which cos never follows, or whose transcript is gone or no regular file (plan, checked before /exit and
again by the copy): the human gets one pop-up per cap naming the file or the link. The copy writes each file beside its
place and puts it there only while that place is as the check found it: an absent one still absent, one there still the
size it was and the original's first bytes; one that is the original byte for byte is left as it is (put). A session
pending on a move (below) is not moved again until that move resolves.

A session is pending from just before its resume launches, a resume that failed included (it may have launched all the
same), until the Claude Code cos resumed there runs on its new account, its registry there idle, busy or shell (LIVE),
never waiting, which is on a dialog or a prompt whatever an older frame shows, with its composer the last thing on its
screen, its prompt between two rules and below them its footer alone (each line blank or indented, as Claude Code draws
it, none a ❯ row), and only then moved, its pane and registry read so once more after the ledger takes a lead's
account=, since that write can outlast what they showed, and only then does its task get its failover: line, queued in
the save that ends its pending entry and said once, its receipt in the ledger's events found by the key the line carries
(finish, tend): a line below the composer that starts at the line's start (a shell's echo, a menu's heading) keeps it
pending. That Claude Code is pinned once: the first its pane runs after the resume, by pid and start, while its registry
there names no other conversation. One whose pane then runs another is left alone once the human got one pop-up about
it, never asked about. While Rex cannot read its pane, ps cannot read that process, another program is in front of it,
or none runs yet, nothing is decided: it ended only once ps says so, since a shell in front is no proof. Where Claude
Code shows its account-copy dialog instead ("This session belongs to another account"), or its confirmation, the pass
files one ask to the human per ledger, naming every session it found so and the login Claude Code would copy each to,
keyed failover-copy:<hash of each one's id, the accounts it moves between, the uuid of the cap it moved for, its login
and how many asks it had before>, its options wait and then copy (the first is the one cos queue recommends). While the
ledger's asker is down, cannot be read or is capped, each pass pops up the human about an ask they have not decided,
until one pop-up went. A later pass reads the human's own decision from the ledger and spends it, saved before its first
key: it drives one key sequence, in that pass, and no later pass acts on it again. copy picks "Copy to ... and
continue", then "Continue" on its confirmation (Up from "Go Back", where Claude Code opens it), and the session is moved
once it runs there; any other, a bare approve included, gets Esc alone, whatever row the cursor is on, which exits
Claude Code from its copy dialog (Esc on its confirmation first goes back to that dialog), and never copies, and cos
revive --auto resumes it on the account it left once that resets (held_until on a lead's task while it has the lead and
owner it had at its move, held in a chief's chief.json while it names that conversation; none once either changed). An
ask anyone else closed decides nothing: its sessions are asked about once more, in an ask of their own, then no more,
which stops only the asking: one that then runs on its new account is still moved. A lead whose PR cannot be read is
asked about once it can, so its ask names the PR, and only while its task, read afresh just before the ask, has the lead
and owner it had at its move: one whose task changed hands is dropped, asked nothing. Each key goes only to that pinned
process (no ask while ps cannot read it), only while Claude Code on the new account registers it as 2.1.337 does on its
copy dialog and its confirmation, with the conversation moved, which those show before any branch, waiting for a dialog
open (no ask while it registers otherwise: a permission prompt behind a stale screen, say), and only while the copy
names the login the ask named and the account it goes to is logged in as that login, by the one field of its
.claude.json Claude Code keeps it in, oauthAccount.emailAddress, read before each key of a copy (the ask names that
login too): a session whose copy or account names another is asked about again. One whose pinned process a read of its
pane finds running there, or whose registry, while ps says it is still that process, names another conversation, or the
one moved in a state its copy dialog never shows (a status other than waiting, or waiting for another thing than a
dialog: a permission prompt, say; a field it lacks says nothing), whatever its pane shows next (a copy the human made
there, a /resume), its ledger read or not and rex-agents read or not, leaves its ask and any decision on it at once
(lapse), saved with the answer cos owes the ask (that it runs there, on that read of its pane, else "the session
changed") and with a copy's branch it pins (pin); it is asked about again once it runs the one moved. Before each key
cos reads the pane until it shows what the key before led to: the dialog the next key goes to, for a copy with its
cursor drawn on the row the key before reached (Claude Code redraws late, and 2.1.337 draws the confirmation's cursor
row 500 ms after its rows), STEP_S apart for up to START_S, a screen it cannot read showing nothing; then checks that
process is its pane's foreground and what it registers, and for a copy the login its account is logged in as, then reads
the screen again, which must still show it, then sends the key, nothing in between; a key the human presses after that
read and before cos's reaches the pane first, a race no screen read closes (known limit). cos types no character into
the copy dialog or its confirmation, which would put the cursor back on the row each opens on. "Change login" is never
picked. A sequence that stops short, a check failing or the pane not showing in time what a key led to, sends no further
key, its decision spent all the same: the session gets a new ask, under a new key, or is moved once it runs there. A
session that runs there with no dialog (the human answered in its pane) is moved, its ask ending, saved before the
move's writes; one whose copy dialog showed and whose pane then runs no Claude Code is left alone. A ledger write a step
needs (account= on a move, held_until on a wait) that fails keeps the session pending, and the next pass tries again.
One still pending PENDING_S after its resume is let go once the human got one pop-up naming it, its ledger and its ask,
unless a write it needs (account=, held_until) failed that pass: what cos owes on a decision is kept until it is done.
An ask still open once none of its sessions waits on it is answered with what cos did, a line per session, kept from the
save that ended it until the ledger takes the answer. While rex-agents cannot be read, no pane is read, but the registry
of a pinned process still ends its ask (lapse), and those answers, the failover: lines, the pop-ups about asks and
--dry-run's preview still run from this record (tend).

A copied lead stays pending while its pane's Claude Code registers the id it was copied from, up to SAME_S from the
first pass that sees that copy run (each dialog its pane shows starts it over), since Claude Code may register the
conversation a copy branches into late; one that keeps that id is then moved as is. A moved lead's task gets
account=<to> only while it has the lead and owner it had at its move; one that changed hands since is moved with its
task as it was. A moved lead whose registry names another conversation than the one moved (a copy continues as a new
one), or whose rex-agents record names another than its registry, has its task follow the conversation it runs (rebind),
made when its move is first confirmed, or, for a copy's branch, on the pass that first sees it run, its ledger read or
not, and saved with the conversation it pins, and that pass's end of its ask, before account= is written, so a failed
write holds it back no more, and neither a retry of that write nor a pass after one that died in it makes one for a
conversation its process ran since (its pending entry keeps the one its registry named then; only a later copy's branch
replaces it and that rebind, a conversation whose transcript under the new account names the cap record the move was
for, as a copy's history does and no other conversation's (branch): one cos copied, its pass dead once its keys went or
not, or one the human copied in its pane, while a copy whose last key was lost or a /resume takes nothing; a wait whose
Esc went, or whose session had closed, stops that rebind before its hold, on the pass that holds it too): that
conversation is the first one other than the one moved that the registry of the process cos resumed names, read each
pass and pinned then; nothing follows while it still names the one moved, and once it names another than the one pinned
(a /resume in that process) the rebind stops, with no task write and no PR take, once the human got one pop-up; until
then it takes the wakes of the PR its lead has (PR.subscribe with take, its owner read back) at once, and becomes the
task's lead_conversation once its rex-agents record names it too; the conversation it left gets no decline. Each pass
tries what is left, dropping a rebind whose task changed hands, its task read again just before any PR take, and
REBIND_S after the move the human gets one pop-up naming the task and what is stale.

Known limits, each a trigger and what the human sees. A frame Claude Code has not redrawn on a copy, or one Rex returns
stale for its whole sequence, its cursor really on Exit Claude Code or Go Back: the Enter picks that row, so the session
closes until it is revived (cos revive), or shows its copy dialog again, which a new ask covers; a wait sends only Esc,
which never copies. The dialog in its pane changing in the instant between cos's last read and its Enter (another
login's confirmation, a usage menu opening): the Enter acts on what is there then, so it can confirm a copy to that
login or pick that menu's cursor row, Add funds included. A key the human types in the pane after that read: the Enter
picks the row the key moved the cursor to, Change login included. The same instant before the Enter of a source pane's
/exit, which cos restart-stale types the same way: a dialog that opens there takes that Enter on its cursor row. Another
writer on the files the copy writes or replaces while it runs, since Claude Code takes no lock cos can hold (a
destination held open, or replaced while prefix() reads it, a source rewritten in place while staged, a link planted
under the next account's projects/ or swapped in after plan): the moved session lacks the turns written meanwhile, or
holds a file prefix() never compared. A pass that dies between two saves (a retirement it saw not saved yet, or a
grouped decision spent on its first member just before that one's keys): the ask stays on a session it no longer covers,
and the human's copy on it can copy a later opening of a second member's dialog. The usage cap's 1, inferred from Claude
Code 2.1.337's numbered pickers in a probe pane, since no probe reached that dialog: one that takes no digit stays and
each pass says so, and a frame of it left over a live prompt puts the 1 in the prompt, which holds the move until the
human clears it.

Its record, <state root>/.sessions/failover.json: {"caps": {account: resets_at}, "moved": {session id: [the uuid of the
cap record cos acted on, its resets_at, the account it hit]}, "alerted": the earliest reset last popped up, or null,
"pending": {session id: {kind, name, ledger, task (null for a chief), pane, pid and start (the Claude Code cos pinned in
its pane, null before), src and to (the accounts), at (the reset), uuid (the cap's), n (its ask, null before one and
once it ended), asks (how many asks it had before, which its ask's key counts), spent ({n, choice}: the human's decision
cos acted on, null before; a wait holds it once it closed), recipient (the login its copy dialog names, the one its ask
names once filed, null before it showed), refiled (whether it was asked again after an ask closed with no decision),
reached (whether the human got the pop-up about its ask), since (when it resumed there), lead and owner (a lead's task's
at its move, which its hold, its account= and its rebind need), same (when a copied lead was first seen running under
the id it was copied from, null again each time its pane shows a dialog), conv (a lead's: claude-code:<the sessionId its
registry named when its move was first confirmed, or a copy's branch first seen running>, null before, replaced only by
a later copy's branch)}}, "answers": [{ledger, n, did}: an answer to an ask still to send, did a line per session it
covered of what cos did], "notices": [{ledger, task, text, key}: a moved lead's failover: line still to say on its task,
text ending with (key), key the move's, "move <a hash of the cap's uuid and its session id>"; a say on that task by
failover whose text carries key shows it said], "crowded": {session id: the reset of the cap whose pop-up about its
panes went}, "clashed": {session id: the reset of the cap whose pop-up about the file its copy would overwrite, the link
it would follow, or its transcript gone, went}, "rebind": {the moved lead's session id before its move: {kind, name,
ledger, task, lead, owner, to, pid and start (its pending entry's), conv (claude-code:<the sessionId its copy continued
in, pinned once the registry of that process named one past the one moved, the one moved before>), since (when its move
was confirmed), took (the PR whose wakes conv owns, null before), told (whether the human got its pop-up)}}}. A cap is
known by its record's uuid, wherever it shows: a copy's branch ends with the cap it copied, and a fresh cap on the new
account can carry the same reset. One cos moved a session for counts again only on the account it hit, for another
session there, a fork that shares its record (acted); one whose record names no account counts again for every other
session."""
import collections
import fcntl
import hashlib
import json
import os
import shlex
import shutil
import signal
import sys
import tempfile
import time
from contextlib import nullcontext
from pathlib import Path

import actions
import asker
import deliver
import effects
import ideas
import identities
import ingress
import leadpane
import prstate
import restart
import revive
import watchdog
from revive import now, popup

USAGE = "usage: cos failover [--dry-run] | cos failover --auto"
TAIL = 1 << 20  # shortcut: only a transcript's last MiB is read; an assistant record before it reads as no limit
TEXT = "cos: {src} hit its usage cap, resets {at}; this conversation moved to {to}. Continue where you stopped."
# The dialogs Claude Code shows in a session's pane that cos answers, each read only as the menu its screen ends with
# (dialog()). head: its heading; rows: every row it draws, in screen order; each text exact past its indent (Claude Code
# 2.1.337 indents a dialog 2 columns, a row off its cursor 4) or a (prefix, suffix) pair around a part that varies;
# keys: for each answer cos gives by one key, whatever row the cursor is on, that key: the usage cap's 1, since a digit
# picks the row it numbers at once, with no Enter (seen on Claude Code 2.1.337's numbered pickers in a probe pane;
# inferred for the usage cap, which numbers its rows alike), and a wait's Esc, which 2.1.337 took in a probe pane as an
# exit from its copy dialog and a way back to it from its confirmation, armed or not, never as a copy; picks: for each
# other answer, the row it picks, the cursor moved there a row at a time, then Enter (a typed character would put the
# cursor of these unnumbered dialogs back on the row each opens on, so cos types none there); leads: the dialog an
# answer opens, for each that opens one (Esc on the confirmation reopens the copy dialog), any other closing the dialog;
# recipient: what names the login a copy goes to, its heading or one of its rows. A row no answer names is never picked:
# the usage cap's 3, which spends money, whatever its cursor is on, nor Continue but on the human's copy.
DIALOGS = {
    "usage-cap": {"head": "What do you want to do?",
                  "rows": {"stop": "1. Stop and wait for limit to reset",
                           "later": ("2. Wait here, then continue automatically at ", ""),
                           "funds": "3. Add funds to continue with usage credits"},
                  "keys": {"stop": "1"}, "picks": {}, "leads": {}},
    "copy": {"head": "This session belongs to another account",
             "rows": {"exit": "Exit Claude Code", "login": "Change login", "copy": ("Copy to ", " and continue")},
             "keys": {"wait": "escape"}, "picks": {"copy": "copy"}, "leads": {"copy": "confirm"}, "recipient": "copy"},
    "confirm": {"head": ("Copy this session to ", "?"), "rows": {"continue": "Continue", "back": "Go Back"},
                "keys": {"wait": "escape"}, "picks": {"copy": "continue"}, "leads": {"wait": "copy"},
                "recipient": "head"},
}
# What may follow a dialog's rows, besides blank lines: the copy dialog's footer (its Esc exits Claude Code), and the
# others'.
FOOTERS = ("Enter to confirm · Esc to exit", "Enter to confirm · Esc to cancel")
BODY = 6  # the most lines between a dialog's heading and its first row: its body, wrapped
# A dialog as dialog() reads it: its DIALOGS name, the row its cursor is on (None while no row shows ❯), and the login
# it copies to (None for the usage cap).
Menu = collections.namedtuple("Menu", "name at recipient")
COPY_KEY = "failover-copy:"  # the key prefix of the human's copy decision, then a hash of the sessions it covers
# wait first: cos queue, cos side and the asker recommend an ask's first option, and Enter takes it.
OPTIONS = ["wait: close them; each resumes on the account it left once that resets",
           "copy: copy exactly the sessions named to the account each moved to, with their history and the files "
           "Claude read, and continue there"]
REBIND_S = 24 * 3600  # how long after its move a lead's rebind is tried before the human is popped up
SAME_S = 120  # how long a copied lead may run under the id it was copied from before cos takes it as its own
PENDING_S = 24 * 3600  # how long after its resume a session stays pending before the human is popped up
# What a moved lead's rebind keeps of its pending entry: who it is and the process cos resumed for it.
KEPT = ("kind", "name", "ledger", "task", "lead", "owner", "to", "pid", "start")
# How Claude Code 2.1.337 registers a process on its copy dialog or its confirmation, (status, waitingFor), with the
# conversation moved, which those show before any branch (tests/failover/registry-dialog.probe-2.1.337.json).
OPEN = ("waiting", "dialog open")
# The registry statuses of a Claude Code whose composer is live: idle, mid-turn, or with a background shell; waiting is
# on a dialog or a prompt, whatever an older frame of the screen still shows.
LIVE = ("idle", "busy", "shell")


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


def account_of(config):
    """The account a Claude Code config directory is: "default" for None or ~/.claude, else its normalized path."""
    path = os.path.normpath(config) if config else str(home("default"))
    return "default" if path == str(home("default")) else path


def short(account):
    return account.replace(str(Path.home()), "~", 1)


def logged_in(account):
    """The login account is logged in as, read afresh from the field Claude Code keeps it in, oauthAccount.emailAddress
    of its .claude.json (~/.claude.json for the default), and from no other; None when cos reads none there."""
    path = Path.home() / ".claude.json" if account == "default" else Path(account) / ".claude.json"
    try:
        login = json.loads(path.read_text()).get("oauthAccount", {}).get("emailAddress")
    except (OSError, ValueError, AttributeError):
        return None
    return login if isinstance(login, str) else None


def when(at):
    return time.strftime("%a %H:%M", time.localtime(at))


def dialog(pane, text=None):
    """The DIALOGS menu the pane's screen ends with (text, a capture of it, read here when None), as a Menu, read
    without its dim runs (restart.undim), each line past its indent and each no-break space a space: past blank lines
    and its footer, the last lines are each of its rows, in order, with ❯ on one at most, and its heading stands at most
    BODY lines above them, with no ❯ and no footer between. None while the screen ends with no such menu: none shows,
    the one at its end is incomplete or ambiguous, or its heading wrapped; a menu higher up, an earlier one, is never
    read."""
    text = restart.vt(pane) if text is None else text
    lines = [x.strip() for x in restart.undim(text).replace("\xa0", " ").splitlines()]
    while lines and (not lines[-1] or lines[-1] in FOOTERS):
        lines.pop()
    mark = restart.PROMPT + " "
    for name, d in DIALOGS.items():
        names = list(d["rows"])
        if len(lines) <= len(names):
            continue
        rows, above = lines[-len(names):], lines[-len(names) - 1::-1][:BODY + 1]
        cursors = [i for i, x in enumerate(rows) if x.startswith(mark)]
        middles = [fit(d["rows"][r], x[len(mark):] if i in cursors else x) for i, (r, x) in enumerate(zip(names, rows))]
        head = next((i for i, x in enumerate(above) if fit(d["head"], x) is not None), None)
        if None in middles or len(cursors) > 1 or head is None \
                or any(x.startswith(restart.PROMPT) or x in FOOTERS for x in above[:head]):
            continue
        where = d.get("recipient")
        recipient = fit(d["head"], above[head]) if where == "head" else middles[names.index(where)] if where else None
        return Menu(name, names[cursors[0]] if cursors else None, recipient)
    return None


def fit(want, text):
    """The part of text that varies where want, a DIALOGS text, has one, "" where text is want exactly, else None."""
    if isinstance(want, str):
        return "" if text == want else None
    head, tail = want
    middle = text[len(head):len(text) - len(tail)] if text.startswith(head) and text.endswith(tail) else ""
    return middle or None


def composer(pane):
    """Whether the pane's screen ends with Claude Code's composer: its prompt between two rules, and below them its
    footer alone, each line blank or indented, as Claude Code pads each line it draws there (its mode, "? for
    shortcuts", its status line, its usage notice), and none a ❯ row. What a shell or another program prints starts at
    the line's start, a line the shell echoes included, and a menu has its heading there, a ❯ row, or, as Claude Code
    2.1.337 draws its copy dialog and its confirmation (indented, the confirmation with no ❯ for its first 500 ms), a
    top border there, so a composer an earlier screen left above either reads as no composer."""
    lines = restart.screen(pane).rstrip("\n").splitlines()
    at = restart.prompt_row(lines)
    return at is not None and all(not x.strip() or x[:1].isspace() and not x.lstrip().startswith(restart.PROMPT)
                                  for x in lines[at + 2:])


def same(pane, pid, start):
    """Whether the pane's foreground is pid and pid is still the process that started at start."""
    return bool(start) and restart.foreground(pane) == pid and restart.alive(pid, start)


def press(pane, name, choice, check, recipient=None, account=None):
    """Answers DIALOGS[name], which the pane shows, with choice in one key sequence, all in this pass: in each dialog
    the key choice has there (keys), whatever row its cursor is on, or its cursor moved to the row choice picks there, a
    row at a time, then Enter; and on in the dialog that answer opens (leads), until one that opens none. Before each
    key, in this order: a read shows the dialog the key goes to as the key before left it, for a key from keys with or
    without a cursor row, for a pick with its cursor row drawn (2.1.337 draws its confirmation's 500 ms after its rows)
    on the row the move before reached, read STEP_S apart for up to START_S, since Claude Code redraws late, a screen
    that cannot be read showing nothing; check() gives no reason against the key; for a pick in a dialog that names a
    login, account, the one the copy goes to, is logged in as recipient (logged_in); then a last read still shows that
    dialog, naming, for a copy, recipient as its login, the one the human was asked about, and nothing but the key
    follows it. None once its last key went, else why no further key went."""
    want = name, None  # the dialog and cursor row the next key needs, None for any row

    def ready():  # the Menu the pane's screen ends with, while it is want
        got = dialog(pane)
        if not got or got.name != want[0]:
            return None
        return got if choice in DIALOGS[got.name]["keys"] or got.at and want[1] in (None, got.at) else None
    while True:
        if not restart.until(ready, restart.START_S):
            row = ("" if choice in DIALOGS[want[0]]["keys"] else
                   f" with its cursor on its {want[1]} row" if want[1] else " with its cursor on a row")
            return f"its pane does not show its {want[0]} dialog{row} within {restart.START_S} s; no further key"
        d = DIALOGS[want[0]]
        rows, key, pick = list(d["rows"]), d["keys"].get(choice), d["picks"].get(choice)
        if key is None and pick is None:
            return f"cos picks nothing in its {want[0]} dialog for {choice}; no key"
        why = check()
        if not why and not key and d.get("recipient") and (login := logged_in(account)) != recipient:  # a copy's pick
            why = (f"{short(account)} is logged in as {login or 'no one cos can read'}, not {recipient}, which the "
                   "human was asked about")
        if why:
            return f"{why}; no key"
        menu = ready()  # the last read: nothing but the key follows it
        if not menu:
            return f"its pane no longer shows its {want[0]} dialog as it did; no key"
        if d.get("recipient") and menu.recipient != recipient:
            return (f"its {menu.name} dialog copies it to {menu.recipient}, not {recipient}, which the human was asked "
                    "about; no key")
        if key:  # a character is typed (rex send), a longer name is a key's (rex send-key)
            (restart.rex_send if len(key) == 1 else restart.rex_key)(pane, key)
        elif menu.at == pick:
            restart.rex_key(pane, "enter")
        else:
            at = rows.index(menu.at)
            to = at + (1 if rows.index(pick) > at else -1)
            restart.rex_key(pane, "down" if to > at else "up")
            want = menu.name, rows[to]
            continue
        if choice not in d["leads"]:
            return None
        want = d["leads"][choice], None


def entry(p):
    """Claude Code's registry entry under p["to"] for p's pinned process, {} for none."""
    return restart.registry(p["pid"], str(home(p["to"]))) or {}


def guard(sid, p):
    """Why no key may go to p's pane, nor an ask about it be filed, else None: its pane runs another process than the
    one p records, or Claude Code on p["to"] registers that process otherwise than as on its copy dialog or its
    confirmation: with sid, the conversation moved, and OPEN. One waiting for a permission prompt, say, has left the
    dialog, whatever a stale screen still shows."""
    if not same(p["pane"], p["pid"], p["start"]):
        return "its pane may run another process than the one the human was asked about"
    reg, where = entry(p), f"Claude Code on {short(p['to'])}"
    conv = reg.get("sessionId")
    if conv != sid:
        return (f"{where} registers its process as {conv}, not {sid}, the conversation moved" if conv else
                f"{where} registers no conversation for its process")
    if (reg.get("status"), reg.get("waitingFor")) != OPEN:
        state = " for ".join(filter(None, (reg.get("status"), reg.get("waitingFor"))))
        return f"{where} registers its process as {state}, not waiting for its dialog"
    return None


def ended(sid, p):
    """Claude Code's registry entry under p["to"] for p's pinned process when it says the copy dialog p's ask covers is
    over, else None: read while that pid is still the process pinned (a pid another took says nothing), it names another
    conversation than sid, or a status other than OPEN's (idle, busy), or OPEN's waiting for anything else than a
    dialog, a permission prompt say. A status or a waitingFor it lacks says nothing. It reads no pane and no board."""
    reg = entry(p)
    if not reg or not restart.alive(p["pid"], p["start"]):
        return None
    status, waiting = reg.get("status"), reg.get("waitingFor")
    other = status not in (None, OPEN[0]) or status == OPEN[0] and waiting not in (None, OPEN[1])
    return reg if reg["sessionId"] != sid or other else None


def landing(sid, p):
    """What the pane of p, the session sid moved to p["to"], shows, by the process cos pins there: the first Claude Code
    its pane runs after its resume, its pid and start set here once, while its registry under p["to"] names no other
    conversation than sid (Claude Code may write it late). The process comes first, then the screen: ("dialog", its
    Menu) while that process is its pane's foreground and one of DIALOGS shows; ("running", its registry) while it runs
    under p["to"], its registry status LIVE, never waiting, with its composer at the screen's end (composer());
    ("other", a pid) while another Claude Code is its pane's foreground, or one runs another conversation before any was
    pinned; ("gone", None) once ps says the pinned process ended, or, with none pinned yet, while no Claude Code is in
    front; ("unread", why) while Rex cannot read its pane, ps cannot read that process, or another program is in front
    of it; else None (a screen cos does not know)."""
    if not p["pane"]:
        return None
    read, pid = restart.front(p["pane"])
    if not p["start"]:
        if not read:  # unless rex-agents lists a lead's pane no more: Rex closed it with its process
            live = effects.live_workers() if p["kind"] == "lead" else None
            if live is None or any(w["block"] == p["pane"]["block"] for w in live):
                return "unread", "Rex cannot read its pane"
        if pid is None:
            return "gone", None
        start = identities.lstart(pid)
        if not start:
            return "unread", "ps cannot read the process its pane runs"
        reg = restart.registry(pid, str(home(p["to"])))
        if reg and reg["sessionId"] != sid:
            return "other", pid
        p["pid"], p["start"] = pid, start
    else:
        lives = identities.lstart(p["pid"])
        if lives is None:
            return "unread", "ps cannot read whether the Claude Code cos resumed still runs"
        if lives != p["start"]:  # it ended: a shell in front is no proof, ps is
            return ("other", pid) if pid else ("gone", None)
        if pid != p["pid"]:
            return ("other", pid) if pid else ("unread", "another program is in front of the Claude Code cos "
                                                         "resumed" if read else "Rex cannot read its pane")
    shown = dialog(p["pane"])
    if shown:
        return "dialog", shown
    reg = restart.registry(pid, str(home(p["to"])))
    return ("running", reg) if reg and reg.get("status") in LIVE and composer(p["pane"]) else None


def shows(sid, p, *states):
    """landing(sid, p) when its state is one of states, else None."""
    got = landing(sid, p)
    return got if got and got[0] in states else None


def decided(ledger, n):
    """(the human's decision on ask #n in ledger, from its events: copy for an approve with the copy option, wait for
    any other decision of theirs, None while there is none; whether the ask is open, None when its events cannot be
    read). Only the human's own decision counts: an ask anyone else answered has none."""
    choice, closed = None, False
    try:
        for e in ideas.committed(Path(ledger) / "events.jsonl"):
            if e.get("kind") == "decision" and e.get("by") == "human" and e.get("n") == n:
                option = str(e.get("reason") or "").partition(":")[0].strip()
                choice = "copy" if e.get("verdict") == "approve" and option == "copy" else "wait"
            elif e.get("kind") == "answer" and e.get("item") == n:
                closed = True
    except OSError:
        return None, None
    return choice, not closed


def retire(p, answers=None, why=None):
    """Ends what p's ask can do: no decision on it acts from now on, and the next ask about p is a new one, its key
    counting one more ask than this one's (ask()), so the ledger never gives this one's number back for it. why, given,
    joins the answer cos owes this one (owe), in the same record, so a save that ends it keeps that answer too."""
    if why:
        owe(answers, p["ledger"], p["n"], f"{p['name']}: {why}")
    p["n"], p["asks"] = None, p["asks"] + 1


def lapse(sid, p, answers, running=None):
    """Retires p's ask (retire) once an observation of its pinned process says the dialog it covered ended: running,
    landing()'s registry of it running on p["to"], a confirmed landing, cos owing the answer that it runs there; else
    its registry alone (ended()), whatever its pane shows, cos owing the answer that the session changed. Whether it
    did."""
    if running:
        retire(p, answers, f"it runs on {short(p['to'])}")
        return True
    reg = ended(sid, p)
    if not reg:
        return False
    why = (f"its process runs another conversation, {reg['sessionId']}" if reg["sessionId"] != sid else
           f"Claude Code on {short(p['to'])} registers it as " +
           " for ".join(filter(None, (reg.get("status"), reg.get("waitingFor")))))
    print(f"{p['name']}: waits: ask #{p['n']} covers it no more: {why}")
    retire(p, answers, f"the session changed: {why}")
    return True


def owe(answers, ledger, n, did):
    """Adds did, what cos did for a session ask #n in ledger covered, to the answer cos owes that ask, which tend sends
    once none of its sessions waits on it."""
    a = next((a for a in answers if (a["ledger"], a["n"]) == (ledger, n)), None)
    if a:
        a["did"].append(did)
    else:
        answers.append({"ledger": ledger, "n": n, "did": [did]})


def ask(ledger, group):
    """Files the human's one copy decision on the pending sessions in group, (session id, record, its lead's PR or
    None), all in ledger: (its number, None), else (None, why). Its key covers exactly those sessions, each with the
    move it waits on (its accounts and the cap it moved for), the login it would be copied to and how many asks it had
    before (retire), so filing it again while it is open finds it, and another move, a login that changed or an ask that
    ended gets a new one. Its text names, besides, the login each account it goes to is logged in as now (logged_in),
    which a copy needs to match the login named when its keys go (press)."""
    named = []
    for _, p, url in group:
        where = ", ".join(filter(None, (p["task"] and f"task {p['task']}", url)))
        named.append(p["name"] + (f" ({where})" if where else "") + f", from {short(p['src'])}, capped until "
                     f"{when(p['at'])}, to {short(p['to'])}, which Claude Code would copy it to as {p['recipient']} "
                     f"(logged in there as {logged_in(p['to']) or 'no one cos can read'})")
    text = ("cos failover: these sessions hit their Claude account's usage cap, and cos reopened them on another "
            "account, where Claude Code asks before it continues them: " + "; ".join(named) + ". Copying a session "
            "there shares its conversation's history, including the files Claude read, with that account. Only "
            "choosing copy copies them; any other answer, a bare approve or a reject included, keeps them closed "
            "until the account each left resets, and cos revive then resumes each there. copy covers exactly the "
            "sessions named, each to the login named, and only while the account it goes to is logged in as that "
            "login.")
    covers = sorted(f"{sid} {p['src']} {p['to']} {p['uuid']} {p['recipient']} {p['asks']}" for sid, p, _ in group)
    key = COPY_KEY + hashlib.sha256("\n".join(covers).encode()).hexdigest()[:16]
    ok, out, err = effects.run("ledger", "ask", "-", text, "--to", "human", "--as", "failover", "--json", "--key", key,
                               *(a for o in OPTIONS for a in ("--option", o)), env=dict(os.environ, LEDGER_DIR=ledger),
                               timeout=20)
    try:
        return json.loads(out)["seq"], None
    except (ValueError, KeyError, TypeError):
        return None, (err or out).strip() or "no output"


def reach(ledger, n, caps):
    """Pops up the human about ask #n when ledger's asker, which puts the human's decisions to them, does not run,
    cannot be read or runs on a capped account (asker.json's, else its chief's, as revive.auto_asker opens it): None
    while it reaches them, else whether the pop-up went."""
    up = asker.live(ledger)
    try:
        chief = json.loads((Path(ledger) / "chief.json").read_text()).get("config")
    except (OSError, ValueError, AttributeError):
        chief = None
    if up and account_of(asker.account(ledger, chief)) not in caps:
        return None
    state = "cannot be read" if up is None else "is down" if not up else "is capped too"
    return popup(f"cos failover: sessions in {Path(ledger).name} that cos reopened on another Claude account, off a "
                 f"capped one, wait on your decision to copy them (ask #{n}); its asker {state}, so answer it in cos "
                 "queue.")


def finish(sid, p, reg, t, rebinds, notices, save):
    """p, the session sid, its move confirmed: it runs on p["to"] as its registry reg says. A lead whose task t still
    has the lead and owner it had at its move gets the conversation reg names pinned (pin), with its rebind, unless one
    is pinned already and reg's is no later copy's branch. Both are saved (save), with an ask's end step saw this pass,
    before any ledger write, so no failed write below holds them back, and no retry of that write, nor a pass after one
    that died in it, rebinds it to a conversation its process ran since; then account=<to>, written only while the task
    has them. One whose task changed hands is moved with its task as it was. Its pane and registry are read again last
    (landing), since the ledger work can outlast what they showed: moved only while it still runs there, and only then
    does a lead's task get its failover: line, queued in notices, which settle saves with the move done and tend says
    once. (what cos did, whether a write failed) as step gives it: what cos did once moved, else None, having said why
    it waits: the account write failed, or it no longer runs there (its process reopened a dialog, say), and the next
    pass tries again."""
    say = lambda msg: print(f"{p['name']}: {msg}")
    src, dst = short(p["src"]), short(p["to"])
    gone = p["kind"] == "lead" and changed(sid, p, t)
    env = dict(os.environ, LEDGER_DIR=p["ledger"])
    if p["kind"] == "lead" and not gone:
        pin(sid, p, reg, t, rebinds)
    save()  # the pin with its rebind and an ask's end, before the first ledger write below
    if p["kind"] == "lead" and not gone:
        ok, _, err = effects.run("ledger", "set", p["task"], "--as", "failover", "--if", f"lead={p['lead']}", "--if",
                                 f"owner={p['owner']}", f"account={p['to']}", env=env, timeout=20)
        if not ok:
            say(f"waits: it runs on {dst}, but ledger set account={p['to']} failed: {err.strip()}; the next pass tries "
                "again")
            return None, True
    if not shows(sid, p, "running"):
        say(f"waits: read again, its pane no longer shows it running on {dst}; the next pass reads it again")
        return None, False
    if p["kind"] == "lead" and not gone:  # its key, the move's: one per cap a session moved for (acted)
        key = "move " + hashlib.sha256(f"{p['uuid']} {sid}".encode()).hexdigest()[:12]
        notices.append({"ledger": p["ledger"], "task": p["task"], "key": key,
                        "text": f"failover: {src} hit its usage cap, resets {when(p['at'])}; moved to {dst} ({key})"})
    say(f"moved from {src} to {dst}" + (f", but {gone}, so its task stays as it was" if gone else ""))
    return f"{p['name']} runs on {dst}", False


def pin(sid, p, reg, t, rebinds):
    """Pins p, the lead sid moved, to the conversation reg, its pinned process's registry running on p["to"], names,
    so no later pass rebinds its task to a conversation that process ran since (a /resume): with a rebind to it (follow)
    when that is another than sid or its task's rex-agents record names another. Pinned once, and again only by a later
    copy's branch (branch), cos's or one the human made in its pane, which replaces the pin and its rebind. A branch,
    another than sid, is pinned on the pass that first sees it run, its board read or not (t None): its rebind writes
    nothing while that board cannot be read; sid only once its task t reads. Whether it pinned."""
    conv, moved = f"claude-code:{reg['sessionId']}", f"claude-code:{sid}"
    if p["conv"]:  # only a later copy's branch replaces it
        if conv in (p["conv"], moved) or not branch(p, reg["sessionId"]):
            return False
    elif conv == moved and t is None:
        return False
    p["conv"] = conv
    if conv != moved or identities.task_worker(p["ledger"], t)[0] not in (None, conv):
        rebinds[sid] = dict({k: p[k] for k in KEPT}, conv=conv, since=now(), took=None, told=False)
    return True


def branch(p, conv):
    """Whether the conversation conv is a copy of the one p moved: its transcript under p["to"] names the cap record p
    moved for (p["uuid"]), which a copy's history carries (acted) and no other conversation's does."""
    path = next(home(p["to"]).glob(f"projects/*/{conv}.jsonl"), None)
    try:
        with open(path, "rb") as f:
            return bool(p["uuid"]) and any(p["uuid"].encode() in line for line in f)
    except (OSError, TypeError):
        return False


def rebind(ledger, t, old, r, say):
    """One step of a moved lead's rebind r: its task t follows r["conv"], the conversation its copy continued in: the
    first one other than old that the registry of the process cos resumed (r's pid and start) names while it runs, read
    each pass and pinned then. Nothing follows while that registry still names old, and once it names another than the
    one pinned (a /resume in that process) the rebind stops, with no task write and no PR take, once the human got one
    pop-up about it. The PR its lead has (effects.lead_pr, recorded on its task or found from its branch) goes first:
    r["conv"] takes its wakes (PR.subscribe with take), only while the task, read afresh just before, has the lead and
    owner it had at the move, checked by reading the PR's owner back, and r["took"] keeps that PR, so no later pass
    reads it again; old gets no decline, its clean exit took it offline. Then, once its rex-agents record names
    r["conv"] too (rex-agents rewrites it when a copy branches the conversation, maybe only later), the task's
    lead_conversation becomes r["conv"] (identities.remember_worker, as cos start records it), so cos close and cos
    revive find it. Each step is tried each pass until done, neither waiting on the other. None once done, stopped or
    its task changed hands (and said), else why it waits."""
    reg = restart.registry(r["pid"], str(home(r["to"]))) if restart.alive(r["pid"], r["start"]) else None
    seen = f"claude-code:{reg['sessionId']}" if reg else r["conv"]
    if r["conv"] == old:
        r["conv"] = seen
    elif seen != r["conv"]:
        stop = f"its process runs {seen} now, not {r['conv']}, the conversation its copy continued in"
        if not popup(f"cos failover: {r['name']} moved to another Claude account, and {stop}, so cos makes task "
                     f"{r['task']} in {Path(ledger).name} follow neither: it sets no lead_conversation and takes no PR "
                     "for it. Look at its pane."):
            return f"{stop}, and the pop-up about it failed; the next pass tries again"
        say(f"its task no longer follows it: {stop}")
        return None
    new, why, url = r["conv"], [], r["took"]
    if new == old:
        return f"Claude Code still registers it as {old}, the conversation it ran before its move"
    if not url:
        url, state = effects.lead_pr(t)
        url = prstate.pr_key(url) if url else None
        fresh = reread(ledger, r["task"]) if url else None  # afresh: it may have changed hands since follow read it
        if not url and state is None:
            why.append("its PR cannot be read")
        elif fresh is effects.READ_FAILED:
            why.append("its ledger cannot be read, so cos takes no PR")
        elif url and (gone := changed(old, r, fresh)):
            say(f"its task no longer follows it: {gone}")
            return None
        elif url:
            try:
                watchdog.subscribe(fresh, url, new, effects.live_workers() or [], take=True)
                owner = (ingress.call("PR", url, "get") or {}).get("owner")
                if owner == new:
                    r["took"] = url
                else:
                    why.append(f"{url}'s wakes go to {owner or 'no one'}, not {new}, after its take")
            except ingress.Error as exc:
                why.append(f"{url}'s wakes may still go to {old}: {exc}")
    record = identities.task_worker(ledger, t)[0]
    if record != new:
        why.append(f"its rex-agents record names {record}" if record else "cos reads no rex-agents record of it")
    elif not identities.remember_worker(ledger, t, expect=new):
        why.append(f"its rex-agents record no longer names {new}, or ledger set lead_conversation={new} failed")
    if why:
        return "; ".join(why)
    say(f"its task and {url}'s wakes follow it to {new}" if url else f"its task follows it to {new}")
    return None


def follow(rebinds, save):
    """Takes each moved lead's rebind a step on and says why one still waits. A rebind is dropped once done, or once
    its task is gone, closed, or led or owned by another than at its move (read each pass, before any PR take); one
    still waiting REBIND_S after its move pops up the human once (told), naming its task and what is stale, and is
    tried on."""
    boards = {}
    for old, r in list(rebinds.items()):
        say = lambda msg, name=r["name"]: print(f"{name}: {msg}")
        ledger = r["ledger"]
        if ledger not in boards:
            boards[ledger] = effects.read_board(dict(os.environ, LEDGER_DIR=ledger))
        if boards[ledger] is None:
            why = "its ledger cannot be read"
        else:
            t = next((x for x in boards[ledger]["tasks"] if x.get("id") == r["task"]), None)
            if t is None or t.get("state") in ("done", "dropped"):
                del rebinds[old]
                continue
            gone = changed(old, r, t)
            if gone:
                say(f"its task no longer follows it: {gone}")
                del rebinds[old]
                continue
            why = rebind(ledger, t, f"claude-code:{old}", r, say)
        if not why:
            del rebinds[old]
            continue
        say(f"its task waits to follow it to {r['conv']}: {why}")
        if not r["told"] and now() - r["since"] > REBIND_S:
            r["told"] = popup(f"cos failover: {r['name']} moved to another Claude account at {when(r['since'])}, and "
                              f"task {r['task']} in {Path(ledger).name} still does not follow the conversation it "
                              f"runs there, {r['conv']}: {why}. Its PR's wakes and cos close may not reach it until it "
                              "does; cos keeps trying each pass.")
    save()


def reread(ledger, tid):
    """The task tid as ledger's board reads now, None once it is gone, or effects.READ_FAILED."""
    board = effects.read_board(dict(os.environ, LEDGER_DIR=ledger))
    return effects.READ_FAILED if board is None else next((x for x in board["tasks"] if x.get("id") == tid), None)


def changed(sid, p, t):
    """Why what p was moved for holds it no more, or None: a lead's task t (as this pass read it) gone or led or owned
    by another than at its move, a chief's chief.json naming another conversation than sid."""
    if p["kind"] == "lead":
        if not t or (t.get("lead"), (t.get("fields") or {}).get("owner")) != (p["lead"], p["owner"]):
            return f"its task {p['task']} changed hands since its move"
        return None
    try:
        conv = json.loads((Path(p["ledger"]) / "chief.json").read_text()).get("conv")
    except (OSError, ValueError, AttributeError):
        return None  # hold() reads it again, and says why it cannot
    return None if conv == sid else f"{Path(p['ledger']).name}'s chief.json names another conversation, {conv}"


def hold(sid, p):
    """p, the session sid closed on its copy dialog, resumes on p["src"] once that resets, by cos revive --auto: a
    lead's task gets held_until=<the reset> and account=<src> while it has the lead and owner it had at its move, a
    chief's chief.json held: {until, config} (config None for the default account) while it names sid, which the
    record cos chief writes for the reopened chief drops. None, or why it failed."""
    if p["kind"] == "lead":
        ok, _, err = effects.run("ledger", "set", p["task"], "--as", "failover", "--if", f"lead={p['lead']}", "--if",
                                 f"owner={p['owner']}", f"held_until={int(p['at'])}", f"account={p['src']}",
                                 env=dict(os.environ, LEDGER_DIR=p["ledger"]), timeout=20)
        return None if ok else f"ledger set failed: {err.strip()}"
    path = Path(p["ledger"]) / "chief.json"
    try:
        with open(path.with_name("chief.json.lock"), "w") as lock:  # cos chief holds it from its check to its exec
            fcntl.flock(lock, fcntl.LOCK_EX)
            rec = json.loads(path.read_text())
            if rec.get("conv") != sid:
                return f"chief.json names another conversation, {rec.get('conv')}"
            rec["held"] = {"until": p["at"], "config": None if p["src"] == "default" else p["src"]}
            tmp = path.with_name("chief.json.tmp")
            tmp.write_text(json.dumps(rec))
            tmp.replace(path)
    except (OSError, ValueError, TypeError) as exc:
        return f"chief.json was not written: {exc}"
    return None


def step(sid, p, boards, asks, answers, notices, rebinds, save):
    """Takes the pending session sid, p, a step on (the module docstring's pending): (what cos did, whether that failed)
    once it waits no more, else (None, whether this pass failed a write it retries), having said why it waits. One on
    the copy dialog or its confirmation with no ask yet joins asks for settle to file, as (sid, p, its lead's PR or
    None), under (its ledger, None), once its PR reads (effects.lead_pr) and Claude Code there registers its process as
    on that dialog (guard); one whose dialog names another login than its ask did leaves that ask, the answer cos owes
    it kept in answers, and is asked about again. An ask, decided or not, ends once its pinned process is seen past the
    dialog it covered (lapse), running there on its pane's read or so by its registry alone (ended), whatever its pane
    shows next and its board read or not: saved at once with the answer cos owes it, or, on a pass that confirms the
    move, in the save that pins the conversation the move runs in, before its first ledger write (finish). A copy's
    branch seen running is pinned (pin) on that pass, saved with that ask's end, its board read or not. One whose ask
    was closed with no decision of the human's is asked about once more, in an ask of its own with the others of the ask
    closed, under (its ledger, that ask's number); closed so again, it is asked no more, and the rest of its step goes
    on. The human's decision, read while its pane shows a dialog or no Claude Code, is spent, saved (save) before any
    key: on a dialog it drives one key sequence (press), this pass alone, and one that stops short leaves the session to
    a new ask, the conversation an earlier copy pinned and its rebind kept, which only a later copy's branch, seen
    running, replaces (pin); a wait whose Esc went, or whose session had closed, stops an earlier copy's rebind, saved
    then, and again on the pass that holds it, before its hold, so nothing moves its task after it. One whose pane runs
    another Claude Code than the one cos pinned there is left alone once the human got one pop-up about it, never asked
    about. boards: each ledger's board, as this pass read it."""
    say = lambda msg: print(f"{p['name']}: {msg}")
    t, read = None, True
    if p["kind"] == "lead":
        if p["ledger"] not in boards:
            boards[p["ledger"]] = effects.read_board(dict(os.environ, LEDGER_DIR=p["ledger"]))
        read = boards[p["ledger"]] is not None
        t = next((x for x in boards[p["ledger"]]["tasks"] if x.get("id") == p["task"]), None) if read else None
        if not p["pane"] and t:  # its pane was not listed yet when it resumed
            mine = effects.lead_panes(t, effects.live_workers() or [])[1]
            p["pane"] = mine[0] if len(mine) == 1 else None
    got = landing(sid, p)
    if got and got[0] == "dialog":  # a copy from it is a new one: SAME_S counts from that copy's own first run under
        p["same"] = None  # the id it copied, its ledger read or not
    running = got[1] if got and got[0] == "running" else None
    lapsed = bool(p["n"]) and lapse(sid, p, answers, running)
    branched = bool(running) and p["kind"] == "lead" and running["sessionId"] != sid and \
        not (read and changed(sid, p, t)) and pin(sid, p, running, None, rebinds)
    if lapsed or branched:  # saved together, its board read or not, before any ledger write: a later opening of its
        save()  # copy dialog gets a new ask, and a conversation its process runs later takes nothing
    if not read:
        say("waits: its ledger cannot be read")
        return None, False
    if got and got[0] == "other":
        if not popup(f"cos failover: {p['name']} in {Path(p['ledger']).name}: its pane {p['pane']['block']} runs "
                     f"another Claude Code (pid {got[1]}) than the one cos resumed there, so cos leaves it alone: it "
                     "presses no key there and asks you nothing about it. Look at that pane."):
            say(f"waits: its pane runs another Claude Code (pid {got[1]}) than the one cos resumed, and the pop-up "
                "about it failed; the next pass tries again")
            return None, False
        say(f"left alone: its pane runs another Claude Code (pid {got[1]}) than the one cos resumed")
        return f"{p['name']} left alone: its pane runs another Claude Code than the one cos resumed", False
    menu = got[1] if got and got[0] == "dialog" else None
    if menu and DIALOGS[menu.name].get("recipient") and menu.recipient != p["recipient"]:
        if p["n"]:  # the human was asked about another login: that ask covers it no more
            why = (f"Claude Code would now copy it to {menu.recipient}, not {p['recipient']}, so cos asks the human "
                   "again")
            say(f"waits: {why}")
            retire(p, answers, why)
        p["recipient"] = menu.recipient
    choice, open_ = decided(p["ledger"], p["n"]) if p["n"] else (None, True)
    closed, again = bool(p["n"]) and choice is None and open_ is False, None  # closed by someone other than the human
    if closed and not p["refiled"]:
        say(f"waits: its ask #{p['n']} was closed with no decision of the human's, so cos asks once more")
        again, p["refiled"], closed = p["n"], True, False
        retire(p)
    if choice and got and got[0] in ("dialog", "gone"):  # acted on now, so spent: no later pass acts on it again
        p["spent"] = {"n": p["n"], "choice": choice}
        retire(p)
        save()  # before any key: a pass that dies from here on leaves no decision to act on twice
        if menu:
            why = press(p["pane"], menu.name, choice, lambda: guard(sid, p), p["recipient"], p["to"])
            if why:  # it copied nothing and closed nothing: an earlier copy's pin and rebind stand
                say(f"waits: {why}; ask #{p['spent']['n']}'s decision is spent, so cos asks the human again")
                return None, False
            got = restart.until(lambda: shows(sid, p, "running", "gone"), restart.START_S) or landing(sid, p)
            menu = got[1] if got and got[0] == "dialog" else None
        if choice == "wait" and rebinds.pop(sid, None):  # its Esc went, or it had closed: nothing an earlier copy
            save()  # left moves its task now, held or not
    spent = p["spent"] or {}
    if got and got[0] == "running" and p["kind"] == "lead" and p["recipient"] and got[1]["sessionId"] == sid:
        p["same"] = p["same"] or now()  # Claude Code may register the conversation a copy branches into late
        if now() - p["same"] < SAME_S:
            save()  # with an ask's end seen above
            say(f"waits: it runs on {short(p['to'])}, but Claude Code still registers it as the conversation it "
                "copied, so cos waits for the copy's id")
            return None, False
    if got and got[0] == "running":
        return finish(sid, p, got[1], t, rebinds, notices, save)
    if got and got[0] == "gone" and spent.get("choice") == "wait":
        if rebinds.pop(sid, None):  # an earlier copy's, which a pass that died after the Esc left: saved before the
            save()  # hold, so nothing moves its task after it
        gone = changed(sid, p, t)
        if gone:
            say(f"closed: the human chose to wait (ask #{spent['n']}), but {gone}, so cos holds nothing")
            return f"{p['name']} closed; {gone}, so nothing holds it", False
        why = hold(sid, p)
        if why:
            say(f"waits: it closed on the human's choice to wait (ask #{spent['n']}), but {why}; the next pass tries "
                "again")
            return None, True
        say(f"closed: the human chose to wait (ask #{spent['n']}); cos revive resumes it on {short(p['src'])} at its "
            f"reset, {when(p['at'])}")
        return f"{p['name']} closed; it resumes on {short(p['src'])} at {when(p['at'])}", False
    if got and got[0] == "gone" and p["recipient"]:  # it showed its copy dialog, then closed
        say(f"left alone: its session closed in its pane before it ran on {short(p['to'])}")
        return f"{p['name']} closed in its pane, nothing copied", False
    if got and got[0] == "gone":  # one starting (cos chief's line runs before its Claude Code) shows none yet either
        say("waits: no Claude Code runs in its pane yet")
    elif got and got[0] == "unread":
        say(f"waits: {got[1]}")
    elif menu and menu.name in ("copy", "confirm") and not p["n"]:
        why = guard(sid, p)
        url, state = (None, "NONE") if why or not t else effects.lead_pr(t)
        if why or not url and state is None:
            say(f"waits: {why or 'its PR cannot be read'}, so cos asks the human nothing yet")
        else:
            asks.setdefault((p["ledger"], again), []).append((sid, p, url))
    elif closed:
        say(f"waits: its ask #{p['n']} was closed again with no decision of the human's, so cos asks no more")
    elif p["n"] and not choice:
        say(f"waits on the human's copy decision (ask #{p['n']})")
    else:
        say("waits: its pane shows " + (f"its {menu.name} dialog" if menu else
                                        "neither its prompt nor a dialog cos knows"))
    return None, False


def settle(pending, rebinds, answers, notices, save):
    """Takes each pending session a step on (step), and lets one still waiting PENDING_S after its resume go once the
    human got a pop-up about it, unless a write it needs failed this pass (account=, held_until): what cos owes on a
    decision is kept until it is done. One it lets go leaves pending in a save of its own, with what cos did for it in
    the answer it owes the ask on it (owe) and any failover: line its move queued (finish), so no ledger call comes
    between the read that confirmed a move and that save. Then files one ask per ledger for those this pass found on the
    copy dialog with none yet, and one per closed ask for those asked about once more, each lead's task read afresh just
    before: one whose task changed hands since its move is dropped, asked nothing. The number that failed."""
    boards, asks, failed = {}, {}, 0
    for sid, p in list(pending.items()):
        did, bad = step(sid, p, boards, asks, answers, notices, rebinds, save)
        failed += bad
        if not did and not bad and now() - p["since"] > PENDING_S:
            asked = f", on your copy decision (ask #{p['n']})" if p["n"] else ""
            where = f" {p['pane']['block']}" if p["pane"] else ""
            if popup(f"cos failover: {p['name']} in {Path(p['ledger']).name} still waits on {short(p['to'])}, where "
                     f"cos resumed it at {when(p['since'])}{asked}; cos stops watching it. Look at its pane{where}."):
                print(f"{p['name']}: cos stops watching it: it still waits since its resume at {when(p['since'])}, "
                      "and the human was popped up")
                did = f"{p['name']} still waited on {short(p['to'])} since {when(p['since'])}, so cos stopped watching it"
        if did:
            del pending[sid]
            if p["n"]:
                owe(answers, p["ledger"], p["n"], did)
            save()
    for (ledger, _), group in asks.items():
        named = []
        for sid, p, url in group:
            if sid not in pending:  # let go above
                continue
            fresh = reread(ledger, p["task"]) if p["kind"] == "lead" else None  # afresh: step's read may be old by now
            if fresh is effects.READ_FAILED:
                print(f"{p['name']}: waits: its ledger cannot be read, so cos asks the human nothing yet")
            elif p["kind"] == "lead" and (gone := changed(sid, p, fresh)):
                print(f"{p['name']}: dropped: {gone}, so cos asks the human nothing")
                del pending[sid]
            else:
                named.append((sid, p, url))
        if not named:
            continue
        n, why = ask(ledger, named)
        for _, p, _ in named:
            p["n"], p["reached"] = n, False
            print(f"{p['name']}: " + (f"waits on the human's copy decision (ask #{n})" if n else
                                      f"waits: ledger ask failed: {why}"))
    save()
    return failed


def tend(pending, caps, answers, notices, save):
    """failover.json's own work, which reads no pane, so it runs while rex-agents cannot be read too: pops up the human
    about each ask they have not decided while its ledger's asker does not reach them (reach), once it went; sends each
    answer cos owes an ask once none of the sessions it covers waits on it, dropped once the ledger takes it or the ask
    is closed (an ask the human decided is answered already, by ledger decide); before them, says each failover: line
    notices holds on its task, dropped once the ledger takes it or shows it said already (said), and not said while its
    ledger's events cannot be read."""
    for ledger, n in sorted({(p["ledger"], p["n"]) for p in pending.values() if p["n"] and not p["reached"]}):
        if decided(ledger, n) == (None, True) and reach(ledger, n, caps):
            for p in pending.values():
                p["reached"] = p["reached"] or (p["ledger"], p["n"]) == (ledger, n)
    save()
    for x in list(notices):
        known = said(x)
        if known is None:
            print(f"cos failover: the events of {Path(x['ledger']).name} cannot be read, so the failover: line on "
                  f"{x['task']} waits for the next pass")
        elif known or effects.run("ledger", "say", x["task"], "--as", "failover", x["text"],
                                  env=dict(os.environ, LEDGER_DIR=x["ledger"]), timeout=20)[0]:
            notices.remove(x)
        else:
            print(f"cos failover: ledger say on {x['task']} in {Path(x['ledger']).name} failed; the next pass tries "
                  "again")
    for a in list(answers):
        if waits(pending, a):
            continue
        open_ = decided(a["ledger"], a["n"])[1]
        text = "cos failover: " + "; ".join(a["did"]) + "."
        if open_ and not effects.run("ledger", "answer", str(a["n"]), text, "--as", "failover",
                                     env=dict(os.environ, LEDGER_DIR=a["ledger"]), timeout=20)[0]:
            print(f"cos failover: ledger answer {a['n']} in {Path(a['ledger']).name} failed; the next pass tries again")
        elif open_ is not None:
            answers.remove(a)
    save()


def waits(pending, a):
    """Whether a session in pending still waits on the ask the answer a is owed to, which is sent only once none does."""
    return any((p["ledger"], p["n"]) == (a["ledger"], a["n"]) for p in pending.values())


def said(x):
    """Whether x's ledger holds its failover: line, a say on its task by failover whose text carries x's key, so a line
    the ledger took, its reply lost or a pass that died after it, is said no second time, and another move's line that
    reads alike is no receipt for it; None while its events cannot be read, when nothing is said."""
    try:
        return any(e.get("kind") == "say" and e.get("actor") == "failover" and e.get("task") == x["task"]
                   and x["key"] in str(e.get("text"))
                   for e in ideas.committed(Path(x["ledger"]) / "events.jsonl"))
    except OSError:
        return None


def sessions(timeout=None):
    """Each lead, chief and asker here that runs Claude Code under an account, as {kind, name, pid, start (its start as
    chief.json or asker.json records it, None for a lead), pane, ledger, account, sid, conv, transcript}; None when
    rex-agents cannot be read within timeout (effects.live_workers'). A ledger and a link to it are one."""
    live = effects.live_workers(timeout=timeout)
    if live is None:
        return None
    ledgers = {}
    for ledger in effects.ledgers()[1]:
        ledgers.setdefault(os.path.realpath(ledger), ledger)
    ledgers = list(ledgers.values())
    found = [("lead", w["name"], restart.foreground(w), None, w, None) for w in live]
    found += [("chief", f"{Path(ledger).name} chief", s["pid"], s["start"], s["pane"], ledger)
              for ledger in ledgers for s in restart.chief_sessions(ledger) if s["pane"]]
    for ledger in ledgers:
        block = (asker.recorded(ledger) or {}).get("pane")
        if block:  # Rex takes a block ID wherever a session goes, as chief.json's
            found += [("asker", f"{Path(ledger).name} asker", proc["pid"], proc["start"],
                       {"session": block, "block": block}, ledger) for proc in asker.live(ledger) or []]
    out = []
    for kind, name, pid, start, pane, ledger in found:
        regs = [(a, restart.registry(pid, str(home(a)))) for a in accounts()] if pid else []
        account, reg = next(((a, r) for a, r in regs if r), (None, None))
        if account:
            sid = reg["sessionId"]
            out.append({"kind": kind, "name": name, "pid": pid, "start": start, "pane": pane, "ledger": ledger,
                        "account": account,
                        "sid": sid, "conv": f"claude-code:{sid}",
                        "transcript": restart.transcript(pid, str(home(account)))})
    return out


def acted(moved, s, uuid):
    """Whether the cap record uuid that s's transcript ends with is one cos moved a session for: s itself, or another
    from another account than s's, since a copy's branch, a new conversation, ends with the cap it copied, which is not
    its new account's. A session on the account the cap hit, a fork that shares its record, keeps it. A record that
    names no account (one cos wrote before it kept the account) holds the cap for its own session alone."""
    return any(m[0] == uuid and (sid == s["sid"] or len(m) > 2 and m[2] != s["account"]) for sid, m in moved.items())


def accounts():
    """"default", then each of actions.accounts(): the logins a session can run on."""
    return ["default", *actions.accounts()]


def target(account, caps):
    """The next account after account, in accounts() order and round, that is not capped; None when all are."""
    order = accounts()
    i = order.index(account) if account in order else len(order)
    return next((a for a in order[i + 1:] + order[:i] if a not in caps), None)


def prefix(dst, src):
    """Whether the file dst holds the first bytes of the file src, or all of them, so a copy of src over it loses
    nothing."""
    with open(dst, "rb") as a, open(src, "rb") as b:
        while chunk := a.read(1 << 20):
            if b.read(len(chunk)) != chunk:
                return False
    return True


def plan(transcript, to):
    """What copying the transcript into the account to writes, under the same project directory: ([(each file, the
    path its copy takes there, that path's size now, None while absent)], None), the transcript first, then each file
    in the directory of the same name beside it, when that is a directory (a file of that name is no part of the
    conversation, never copied); else (None, why not): the transcript is no regular file (gone, say), it, that
    directory or anything in it is a link, which cos never follows, or a file there holds what the original does not
    (it is not the original's first bytes, as an earlier copy is) or cannot be compared with it."""
    side = transcript.with_suffix("")
    inside = list(side.rglob("*")) if side.is_dir() and not side.is_symlink() else []
    link = next((f for f in (transcript, side, *inside) if f.is_symlink()), None)
    if link:
        return None, f"{link} is a link, which cos never follows"
    if not transcript.is_file():
        return None, f"its transcript {transcript} is not a regular file"
    out = []
    for src in (transcript, *(f for f in inside if f.is_file())):
        dst = home(to) / "projects" / transcript.parent.name / src.relative_to(transcript.parent)
        try:
            size = dst.stat().st_size if dst.exists() else None
            if size is not None and not prefix(dst, src):
                return None, f"{dst} holds what {src} does not"
        except OSError as exc:
            return None, f"{dst} cannot be compared with {src} ({exc})"
        out.append((src, dst, size))
    return out, None


def copy(transcript, to):
    """The transcript, and each file in the directory of the same name beside it, copied into the account to as plan
    says, private as the original, which stays as it is: each written to a temporary file beside the path its copy
    takes, then put there (put). None, or why it failed and what to do."""
    pairs, why = plan(transcript, to)
    if why:
        return f"{why}, so cos copies nothing"
    try:
        for src, dst, size in pairs:
            dst.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=f".{dst.name}.", dir=dst.parent)
            os.close(fd)
            try:
                shutil.copyfile(src, tmp)
                shutil.copymode(src, tmp)
                why = put(Path(tmp), src, dst, size)
            finally:
                Path(tmp).unlink(missing_ok=True)
            if why:
                return f"{why}, so cos leaves it as it is"
    except OSError as exc:
        return f"copying its transcript there failed ({exc}); copy {transcript} into {home(to) / 'projects'}/ first"
    return None


def put(tmp, src, dst, size):
    """tmp, a copy of src, put at dst only while dst is as plan found it (size, None for absent): one absent then is
    linked into place, which fails once anything is there; one there replaces it only while it has that size and is
    still src's first bytes, and none goes when it is src byte for byte. None, or why tmp did not go."""
    if size is None:
        try:
            os.link(tmp, dst)
        except FileExistsError:
            return f"{dst} was written since cos compared it with {src}"
        return None
    if dst.stat().st_size != size or not prefix(dst, src):
        return f"{dst} changed since cos compared it with {src}"
    if size < src.stat().st_size:
        os.replace(tmp, dst)  # shortcut: a write to dst after the check above is lost; no lock excludes Claude Code
    return None


def registered(s):
    """Claude Code's registry entry for the process of s, a session cos found, under its account, and why no key may go
    to its pane for s, else None: none is registered, or it names another conversation than s's (a /resume there since
    cos found it)."""
    reg = restart.registry(s["pid"], str(home(s["account"])))
    if not reg:
        return None, "its registry entry is gone"
    if reg["sessionId"] != s["sid"]:
        return reg, (f"its Claude Code (pid {s['pid']}) runs another conversation now, {reg['sessionId']}, "
                     f"not {s['sid']}")
    return reg, None


def stoppable(s, start):
    """None while the usage-cap dialog in the pane of s may take its 1: its process, by start, is its pane's foreground,
    and Claude Code registers it with s's conversation, waiting for no permission prompt, which a key would answer
    behind a stale frame of that dialog (no probe says what Claude Code registers on it); else why not."""
    if not same(s["pane"], s["pid"], start):
        return f"its pane's foreground is not its Claude Code (pid {s['pid']})"
    reg, why = registered(s)
    if why:
        return why
    if reg.get("waitingFor") == "permission prompt":
        return "Claude Code registers its process as waiting for a permission prompt, which a key would answer"
    return None


def safe(s):
    """None when the session may take /exit: its registry names its conversation (registered) and has said idle
    restart.IDLE_S (restart.settled, as restart-stale waits), then restart.ready (a prompt showing, not vim normal
    mode); else why not."""
    reg, why = registered(s)
    if why:
        return why
    config = str(home(s["account"]))
    wait = restart.settled(restart.session(reg, s["pane"], s["kind"], config), now(), restart.IDLE_S)
    return wait[len("wait: "):] if wait else restart.ready(s["pane"], s["pid"], config)


def exited(s):
    """Whether the session's pane is ready for its next step after /exit: a shell, or for a lead closed by Rex,
    which closes a rex-agents worker's pane with its process."""
    if effects.husk(s["pane"]):
        return True
    live = effects.live_workers() if s["kind"] == "lead" else None
    return live is not None and all(w["block"] != s["pane"]["block"] for w in live)


def move(s, at, uuid, to, moved, pending, save, dry):
    """Moves the capped session s (capped until at) to the account to, at a safe point. It is recorded pending just
    before its resume launches, so a pass that dies after the launch leaves it to the next, then again with what its
    pane shows within restart.START_S. False when it failed after a key reached its pane."""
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
    start = identities.lstart(s["pid"]) or None  # read before any key, so a pid reused after it reads as another
    if start is None:
        say("waits: ps cannot read its process")
        return True
    shown = dialog(s["pane"])
    if shown and shown.name == "usage-cap":  # it shows no prompt until answered; the idle window then starts over
        why = press(s["pane"], "usage-cap", "stop", lambda: stoppable(s, start))
        capture = None  # the last read after the 1, "" while Rex captures nothing

        def closed():  # answered only by a capture that reads and ends with no usage-cap menu
            nonlocal capture
            capture = restart.vt(s["pane"])
            return bool(capture) and getattr(dialog(s["pane"], capture), "name", None) != "usage-cap"
        if not why and not restart.until(closed, restart.START_S):
            why = ("its usage-cap dialog still shows" if capture else "its pane cannot be read") + \
                f" {restart.START_S} s after its 1; no further key"
        say("waits: " + (why or "answered its usage-cap dialog with 1 (stop and wait)"))
        return True
    if s["kind"] == "asker":
        return swap(s, at, uuid, to, moved, save, say)
    if s["kind"] == "chief":
        wait = safe(s)  # restart.reopen_chief checks that it is ready; the idle window comes first
        if wait:
            say(f"waits: {wait}")
            return True
    moved[s["sid"]] = [uuid, at, s["account"]]
    save()  # before any key: the conversation it resumes still ends with this cap, which is not its new account's
    stuck = f"cos failover: {s['name']} hit {src}'s usage cap, resets {when(at)}, and cos typed /exit to move it to {dst}"
    p = {"kind": s["kind"], "name": s["name"], "ledger": s["ledger"], "task": None, "pane": s["pane"], "pid": None,
         "start": None, "src": s["account"], "to": to, "at": at, "uuid": uuid, "n": None, "asks": 0, "spent": None,
         "recipient": None, "refiled": False, "reached": False, "lead": None, "owner": None, "same": None,
         "conv": None}
    if s["kind"] == "chief":
        def after():  # its transcript copied, it is pending before its reopen line runs
            failed = copy(s["transcript"], to)
            if not failed:
                landed(s["sid"], p, pending, save)
            return failed
        ok, why, entered = restart.reopen_chief(dict(s, start=start, config=str(home(s["account"]))), text, stuck,
                                                config=str(home(to)), after=after,
                                                back=lambda: shows(s["sid"], p, "dialog", "running"))
        if not entered:
            del moved[s["sid"]]
            say(f"waits: {why}")
            return True
        if not ok:
            say(f"failed: {why}" + ("; it stays pending, so a later pass reads its pane again" if s["sid"] in pending
                                    else ""))
            return False
        return landed(s["sid"], p, pending, save)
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
    p.update(ledger=ledger, task=t["id"], pane=None, lead=t.get("lead"), owner=owner)
    landed(s["sid"], p, pending, save)
    if not revive.reopen(ledger, t, None if closed else s["pane"], text, notes.append, config):
        # It may have launched all the same (a reply lost to a timeout): it stays pending, so a later pass that finds
        # its pane takes it on, and one still pending PENDING_S after is let go with a pop-up.
        popup(f"{stuck}, but its resume failed: {notes[-1] if notes else 'no reason given'}. By hand: {by_hand}")
        say(f"failed: {'; '.join(notes)}; it stays pending, so a later pass reads its pane if it came up")
        return False
    mine = effects.lead_panes(t, effects.live_workers() or [])[1]
    p["pane"] = mine[0] if len(mine) == 1 else None
    if p["pane"]:
        restart.until(lambda: shows(s["sid"], p, "dialog", "running"), restart.START_S)
    return landed(s["sid"], p, pending, save)


def swap(s, at, uuid, to, moved, save, say):
    """The capped asker s stops and a fresh one opens on the account to beside its chief (asker.open_pane): its
    conversation holds only dialogs, so it is neither copied nor asked about. Its status can stay shell for good (its
    `cos asker --wait` runs in the background), so no idle window and no /exit: SIGTERM, only while its registry reads
    idle or shell (no turn, no hook and no dialog mid-way) and, checked again just before, asker.json still records the
    asker cos found (its pid, start and conversation, as discovery read them) and that pid is still that process. Its
    chief, on any harness, is found as cos revive --auto finds it (revive.chief_panes). Moved once asker.json records a
    fresh asker on to whose Claude Code registers its pid there with the conversation asker.json records. False when it
    failed after the signal."""
    src, dst = short(s["account"]), short(to)
    chief, panes = revive.chief_panes(s["ledger"])
    try:
        pane = next((b for b in panes if leadpane.view(b) is not None), None)
    except leadpane.Error as exc:
        say(f"waits: Rex cannot be read: {exc}")
        return True
    if pane is None:
        say("waits: its chief runs in no Rex pane to open a fresh asker beside")
        return True
    status = (restart.registry(s["pid"], str(home(s["account"]))) or {}).get("status")
    if status not in ("idle", "shell"):
        say("waits: " + restart.BUSY.get(status, f"status {status!r} is neither idle nor shell"))
        return True
    rec, config = asker.recorded(s["ledger"]) or {}, None if to == "default" else to

    def gone():  # why the asker cos found is not the one asker.json records or its pid runs now, else None
        now_rec = asker.recorded(s["ledger"]) or {}
        if now_rec.get("conv") != s["sid"] or not any((p["pid"], p["start"]) == (s["pid"], s["start"])
                                                      for p in now_rec.get("procs", [])):
            return f"asker.json no longer records the asker cos found, pid {s['pid']}"
        return None if restart.alive(s["pid"], s["start"]) else \
            f"pid {s['pid']} no longer runs the process asker.json records"
    cwd = rec.get("cwd") or chief.get("cwd") or str(Path.home())
    by_hand = f"cd {shlex.quote(cwd)} && {shlex.join(asker.command(s['ledger'], config))}"
    stuck = f"cos failover: {s['name']} hit {src}'s usage cap, resets {when(at)}, and cos stopped it to open one on {dst}"
    why = gone()
    if why:
        say(f"waits: {why}")
        return True
    moved[s["sid"]] = [uuid, at, s["account"]]
    save()
    try:  # checked again just before the signal: the save above may outlast the process
        why = gone()
        if why:
            raise ProcessLookupError(why)
        os.kill(s["pid"], signal.SIGTERM)
    except OSError as exc:
        del moved[s["sid"]]
        save()
        say(f"waits: no SIGTERM went: {exc}")
        return True
    if not restart.until(lambda: not restart.alive(s["pid"], s["start"]), restart.EXIT_S):
        popup(f"{stuck}, but it has not exited after {restart.EXIT_S} s; look at its pane.")
        say(f"failed: not exited after {restart.EXIT_S} s of SIGTERM")
        return False
    try:
        block, how = asker.open_pane(s["ledger"], pane, cwd, config)
    except leadpane.Error as exc:
        popup(f"{stuck}, but Rex did not open it ({exc}). By hand: {by_hand}")
        say(f"failed: {exc}")
        return False
    if how == "running":
        say(f"stopped it (SIGTERM) on {src}, but asker.json records another asker that runs, so cos opened none on "
            f"{dst}")
        return True
    def fresh():  # asker.json records an asker on to, and Claude Code there registers it with its conversation
        now_rec = asker.recorded(s["ledger"]) or {}
        return now_rec.get("config", False) == config and any(
            (restart.registry(p["pid"], str(home(to))) or {}).get("sessionId") == now_rec.get("conv")
            for p in asker.live(s["ledger"]) or [])
    if not restart.until(fresh, restart.START_S):
        popup(f"{stuck}, but no asker on {dst} recorded itself in asker.json within {restart.START_S} s of its pane "
              f"{block} opening; look at that pane. By hand: {by_hand}")
        say(f"failed: {how} its pane {block}, but no asker on {dst} recorded itself within {restart.START_S} s")
        return False
    say(f"moved from {src} to {dst}: stopped it (SIGTERM) and {how} a fresh one in {block}")
    return True


def landed(sid, p, pending, save):
    """Records p, the session sid, as pending on its new account from now: settle() then says whether it moved."""
    pending[sid] = dict(p, since=now())
    save()
    return True


def notice(s, at, why, todo, told, dry):
    """The capped session s (capped until at) moves nowhere, since why: the human gets one pop-up per cap saying so and
    what to do (todo); told keeps its reset once it went."""
    print(f"{s['name']}: waits: {why}")
    text = (f"cos failover: {s['name']} hit {short(s['account'])}'s usage cap, resets {when(at)}, but {why}, so cos "
            f"moves it nowhere: {todo}, and its next pass moves it.")
    if dry:
        print("would pop up: " + text)
    elif told.get(s["sid"]) != at and popup(text):
        told[s["sid"]] = at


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


def preview(pending, rebinds, answers, notices):
    """What --dry-run says of the work failover.json holds, from it and each ask's ledger, with no pane read: each
    pending session's next step by its ask, each rebind still to do, each answer no pending session waits on still to
    send (waits), and each failover: line still to say."""
    for p in pending.values():
        say = lambda msg, name=p["name"]: print(f"{name}: {msg}")
        choice, open_ = decided(p["ledger"], p["n"]) if p["n"] else (None, True)
        if choice == "copy":
            say(f"would pick \"Copy to ... and continue\" and \"Continue\" in its pane, on the human's copy (ask "
                f"#{p['n']}), and move it to {short(p['to'])} once it runs")
        elif choice:
            say(f"would press Esc in its pane, on the human's wait (ask #{p['n']}), and hold it until "
                f"{short(p['src'])} resets, {when(p['at'])}")
        elif p["n"] and open_ is False:
            say(f"its ask #{p['n']} was closed with no decision of the human's, so cos would " +
                ("ask no more" if p["refiled"] else "ask once more"))
        elif p["n"]:
            say(f"waits on the human's copy decision (ask #{p['n']})")
        else:
            say(f"pending on {short(p['to'])} since {when(p['since'])}; a pass reads its pane")
    for r in rebinds.values():
        prs = "" if r["took"] else " and the wakes of any PR its lead has"
        print(f"{r['name']}: would have task {r['task']}{prs} follow it to {r['conv']}")
    for a in answers:
        if not waits(pending, a):
            print(f"would answer ask #{a['n']} in {Path(a['ledger']).name}: {'; '.join(a['did'])}")
    for x in notices:
        print(f"would say on task {x['task']} in {Path(x['ledger']).name}: {x['text']}")


def main(argv):
    if argv not in ([], ["--auto"], ["--dry-run"]):
        print(USAGE, file=sys.stderr)
        return 2
    dry = argv == ["--dry-run"]
    found = sessions(effects.SUPERVISOR_S if argv == ["--auto"] else None)
    if found is None:  # no pane is read this pass; failover.json's own work goes on (tend, preview)
        print("cos failover: rex-agents status --all failed", file=sys.stderr)
    t, failed = now(), 0
    records = nullcontext((revive.peek("failover.json"), lambda: None)) if dry else revive.records("failover.json")
    with records as (recs, save):
        caps = recs["caps"] = {a: r for a, r in (recs.get("caps") or {}).items() if r > t}
        moved = recs["moved"] = {sid: m for sid, m in (recs.get("moved") or {}).items()
                                 if isinstance(m, list) and len(m) in (2, 3) and m[1] > t}
        pending = recs["pending"] = recs.get("pending") or {}
        rebinds = recs["rebind"] = recs.get("rebind") or {}
        answers = recs["answers"] = recs.get("answers") or []
        notices = recs["notices"] = recs.get("notices") or []
        crowded = recs["crowded"] = {sid: r for sid, r in (recs.get("crowded") or {}).items() if r > t}
        clashed = recs["clashed"] = {sid: r for sid, r in (recs.get("clashed") or {}).items() if r > t}
        panes, capped = collections.defaultdict(set), {}  # each conversation's panes; each capped one's cap
        for s in found or []:
            panes[s["sid"]].add(s["pane"]["block"])
            got = last_limit(s["transcript"])
            if got and got[0] == "cap" and got[1] and got[1] > t and not acted(moved, s, got[2]):
                caps[s["account"]] = max(caps.get(s["account"], 0), got[1])
                capped.setdefault(s["sid"], (s, got[1], got[2]))
        stuck = [s for s, _, _ in capped.values() if target(s["account"], caps) is None]
        if stuck:
            alert(recs, caps, len(stuck), dry)
        for sid, (s, at, uuid) in capped.items():
            to = target(s["account"], caps)
            if not to or sid in pending:  # one move at a time: the pending one resolves first
                continue
            if len(panes[sid]) > 1:  # each pane would resume it there, its transcript overwriting another pane's
                notice(s, at, f"its conversation runs in {len(panes[sid])} panes ({', '.join(sorted(panes[sid]))})",
                       "close all but one", crowded, dry)
            elif s["kind"] != "asker" and (why := plan(s["transcript"], to)[1]):  # before /exit, and by copy()
                notice(s, at, why, "set that file aside or put what that link names in its place, to keep it, or "
                       "bring its transcript back", clashed, dry)
            else:
                failed += not move(s, at, uuid, to, moved, pending, save, dry)
        if dry:
            preview(pending, rebinds, answers, notices)
        else:
            if found is not None:  # what reads a pane waits for rex-agents
                failed += settle(pending, rebinds, answers, notices, save)
                follow(rebinds, save)
            else:  # no pane is read, but the registry of a pinned process still ends its ask
                for sid, p in pending.items():
                    if p["n"] and lapse(sid, p, answers):
                        save()
            tend(pending, caps, answers, notices, save)
    return 1 if found is None or failed and argv != ["--auto"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
