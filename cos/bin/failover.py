#!/usr/bin/env python3
"""cos failover: a Claude Code session whose account hit its usage cap moves to the next account and carries on in the
same conversation there, or waits on the one decision Claude Code needs from the human before it does.

An account is "default" (no CLAUDE_CONFIG_DIR) or one of actions.accounts() (accounts()), and a session's account is the
one whose sessions/<pid>.json registers it. A session is a lead (a rex-agents pane here), a chief (a ledger's
chief.json) or an asker (a ledger's asker.json, in a Rex pane). The last assistant record of its transcript says whether
its account is capped, by Claude Code's error fields, never its text. A capped session moves to the next account that is
not capped (accounts() order, round), at a safe point (idle restart.IDLE_S, its registry naming the conversation cos
found, nothing in its prompt: one holding text, a draft or the "continue" Claude Code may leave once its usage-cap
dialog closes, or one cos cannot read, waits, and the human gets one pop-up per cap naming its pane, never what it
holds): SIGTERM, which types nothing, so no dialog that opens meanwhile takes it, sent only while its prompt, read again
first (draft), is still empty, and then its process is its pane's foreground, still the one cos found and registered
idle with that conversation (stop); once strong evidence shows its end within restart.EXIT_S (ps reading its pid gone or
another process's start; or, while ps cannot be read, its registry entry absent, its stat raising FileNotFoundError, and
its pane ready too, whatever its role: its shell, or a block Rex itself no longer finds (its not-found reply naming that
block; any other error, or a reply that is no JSON object, tells nothing), never a listing that lags it; ps reading that
process still there shows it runs, read once more after that evidence, just before the mark, a registry entry stat fails
on otherwise tells nothing, ps gets only what is left of that window, its last read too, the window checked again just
before the mark, and a sign read after it says nothing; with weak, unknown or no evidence, the human gets one pop-up and
nothing is marked, copied or resumed, its cap kept, so no pass stops it again for that cap), only then its conversation
is marked as a clean exit's SessionEnd hook marks it (claim.end_mark), so cos revive --auto leaves it to the move; its
PRs are told nothing, as after an unclean exit, so a wake it holds waits for the resumed session, whose SessionStart
hook, in the same conversation, gets it again (claim.resumed; one an earlier delivery marked started, by resuming a
session with it or by a session start that printed it, is not printed again and keeps that delivery's timer), or for the
take of a copy's rebind, which is offered it, else its acknowledgement timeout hands it on; then its transcript is
copied there, and a lead resumes through rex-agents as cos revive --auto resumes one, its old pane closed only when it
is a husk (effects.husk: a bare shell with no agent status records), as cos revive closes one (any other pane Rex still
has once it ended, or one Rex cannot read, stays as it is, and the human gets one pop-up naming it, by Rex's own read of
its block once the resume ran, failed or not: still open, a husk its placement did not close included, or unreadable; a
refused resume read live counts only by a pane lead_pane finds), a chief through cos chief run as the command of a Rex
session of its own (revive.open_chief, as cos revive --auto reopens a chief), read there alone (chief_pane: the one live
process chief.json records in the session Rex's reply to the launch named, once it runs on that account and Claude Code
there registers it with the conversation moved, pinned, so its screen is read only while that process is in front),
under the ledger's chief.reopen.lock, which cos restart-stale holds too (restart.reopening), its old pane left as it is.
It stays there after the reset, since a move rebuilds its prompt cache. With every account capped nothing moves, and the
human gets one pop-up per earliest reset. An asker's conversation holds only dialogs, so it is not resumed: once its
status reads idle or shell (its `cos asker --wait` keeps a background shell for good) it gets SIGTERM (stop), only while
asker.json still records the asker cos found (its pid, start and conversation), that process is its pane's foreground
and that pid is still that process, and a fresh asker opens on the next account beside its chief, on any harness, in a
pane Rex has (swap); it is moved once asker.json records that fresh asker on that account and Claude Code there
registers its pid with the conversation asker.json records.

A dialog is read only as the menu a pane's screen ends with: its heading, then each of its rows (DIALOGS), with ❯ on one
at most and nothing after but its footer; an earlier menu above it, a wrapped heading or a second ❯ reads as no dialog,
so no key. A capped pane on Claude Code's usage-cap dialog gets Esc alone, the dialog's cancel, which stops and waits as
"Stop and wait for limit to reset" does and picks no row, whatever row its cursor is on and whatever order its rows are
in, and only while its pane's foreground is that session's process and Claude Code registers that process with the
conversation cos found, waiting for no permission prompt, which a key would answer behind a stale frame of that dialog;
cos never moves that cursor, types no digit and presses no Enter there. Its idle window then starts over; it is said
answered only once a capture of its pane reads and ends with no usage-cap menu, and one still showing, or a pane no
capture reads, START_S later gets no further key that pass. A capped conversation that runs in more than one pane,
capped there or not, is not moved, and the human gets one pop-up per cap naming its panes (notice); a ledger and a link
to it are one. Nor is a lead or chief whose copy would overwrite a file in the next account, its transcript or one in
the directory of the same name beside it (a file of that name is no part of it, never copied), that holds what the
original does not, not being its first bytes as an earlier copy is, or whose transcript, that directory or anything in
it is a link, which cos never follows, or whose transcript is gone or no regular file (plan, checked before its stop and
again by the copy): the human gets one pop-up per cap naming the file or the link. The copy writes each file beside its
place and puts it there only while that place is as the check found it: an absent one still absent, one there still the
size it was and the original's first bytes; one that is the original byte for byte is left as it is (put). A session
pending on a move (below) is not moved again until that move resolves.

A session is pending from just before its resume launches, a resume that failed included (it may have launched all the
same), until the Claude Code cos resumed there runs on its new account, its registry there idle, busy or shell (LIVE),
never waiting, which is on a dialog or a prompt whatever an older frame shows, with its composer the last thing on its
screen, its prompt between two rules and below them its footer alone (each line blank or indented, as Claude Code draws
it, and no menu: restart.prompt_row with menu_below, where a ❯ row, two or more numbered rows or a menu's footer is one,
and one lone numbered status line is not), and only then moved, never while either copy dialog shows, its pane and
registry read so once more after the ledger takes a lead's account=, since that write can outlast what they showed, and
again once cos read any transcript that read named (pin), which must show the same conversation running, and only then
does its task get its failover: line, queued in the save that ends its pending entry and said once, its receipt in the
ledger's events found by the key the line carries (finish, tend): a line below the composer that starts at the line's
start (a shell's echo, a menu's heading) keeps it pending. That Claude Code is pinned once, by pid and start, with its
pane, only once ps reads it and Claude Code there registers it with the conversation moved: a lead's in the one pane
rex-agents lists for its lead, never the one it left, whose Claude Code registers that conversation or a copy's branch
(lead_pane), so a worker that only shares its label and owner, or one whose process or registry cannot be read, is never
taken and its search stays pending; a chief's as chief_pane finds it. One whose pane then runs another is left alone
once the human got one pop-up about it, never asked about. While Rex cannot read its pane, ps cannot read that process,
another program is in front of it, or none runs yet, nothing is decided: it ended only once ps says so, since a shell in
front is no proof. Where Claude Code shows its account-copy dialog instead ("This session belongs to another account"),
or its confirmation, the pass files one ask to the human per ledger, naming every session it found so, keyed
failover-copy:<hash of each one's id, the accounts it moves between and the uuid of the cap it moved for>, its options
wait and then copy (the first is the one cos queue recommends), its text saying cos copies nothing. While the ledger's
asker is down, cannot be read or is capped, each pass pops up the human about an ask they have not decided, until one
pop-up went. Each pass reads the human's own decision from the ledger. cos sends no key for a copy: on copy, each
session the ask named gets one pop-up while Claude Code registers its pinned process as on either copy dialog with the
conversation moved (guard) and then a fresh read of its pane shows its copy dialog or its confirmation, that opening
saved as expected only then (expect, below), and both read so again just before, naming it, its task and the PR its ask
named, its ledger, the account it goes to and the ask, with its pane and the rows to pick there, "Copy to ... and
continue", then "Continue" (told; one that fails is tried on the next pass). Any other decision, a bare approve
included, gets Esc alone on each pass that finds either dialog, whatever row the cursor is on, which exits Claude Code
from its copy dialog (Esc on its confirmation first goes back to that dialog), and never copies, and cos revive --auto
resumes it on the account it left once that resets (held_until on a lead's task while it has the lead and owner it had
at its move, held in a chief's chief.json while it names that conversation; none once either changed). An ask anyone
else closed decides nothing: its sessions are asked about once more, in an ask of their own, then no more, which stops
only the asking: one that then runs on its new account is still moved. A lead whose PR cannot be read is asked about
once it can, so its ask names the PR, and only while its task, read afresh just before the ask, has the lead and owner
it had at its move: one whose task changed hands is dropped, asked nothing. Each Esc goes only to that pinned process
(no ask while ps cannot read it), only while Claude Code on the new account registers it as 2.1.337 does on its copy
dialog and its confirmation, with the conversation moved, which those show before any branch, waiting for a dialog open
(guard; no ask while it registers otherwise: a permission prompt behind a stale screen, say). Before each key cos reads
the pane until it shows the dialog the key goes to, STEP_S apart for up to START_S, a screen it cannot read showing
nothing; then checks that process is its pane's foreground and what it registers, then reads the screen again, which
must still show that dialog, then sends the key, nothing in between (press). One that stops short, a check failing or
the pane not showing its dialog in time, sends no further key that pass, and the next pass tries again. A session that
runs there is moved whether or not the human decided first; one whose copy dialog showed and whose pane then runs no
Claude Code is left alone, unless the decision on its ask cannot be read, when it waits. A ledger write a step needs
(account= on a move, held_until on a wait) that fails keeps the session pending, and the next pass tries again. One
still pending PENDING_S after its resume is let go once the human got one pop-up naming it, its ledger and its ask,
unless a write it needs (account=, held_until) failed that pass: what cos owes on a decision is kept until it is done.
An ask the human decided is closed already, by ledger decide; one still open once none of its sessions waits on it is
answered with what cos did, a line per session, each kept from the save that ends that session's pending entry until the
ledger takes the answer. While rex-agents cannot be read, no pane is read, but those answers, the failover: lines, the
pop-ups about asks and --dry-run's preview still run from this record (tend).

A copied lead stays pending while its pane's Claude Code registers the id it was copied from, up to SAME_S from the
first pass that sees that copy run (each dialog its pane shows starts it over), since Claude Code may register the
conversation a copy branches into late; one that keeps that id is then moved as is. A moved lead's task gets
account=<to> only while it has the lead and owner it had at its move; one that changed hands since is moved with its
task as it was. A moved lead whose registry names another conversation than the one moved (a copy continues as a new
one), or whose rex-agents record names another than its registry, has its task follow the conversation it runs (rebind).
Any conversation other than the one moved is pinned, or taken by a rebind, only as a copy's branch, the first one too:
its transcript (the one regular file of that name, by device and inode, in any directory under the new account's
projects/, a link to it or a directory of that name none; two or more decide nothing yet) holds the cap record the move
was for, a record whose uuid is the cap's and that classify reads as a cap, as a copy's history does and no other
conversation's (branch); a line that only quotes that uuid is none, so a /resume of another task's conversation takes
nothing; and never one known: one with a transcript in any of those directories before the move, or a branch pinned
before, so an earlier copy takes nothing. A lead whose inventory of those directories cannot be taken (one cos cannot
list, which glob would skip in silence) is not moved: it waits, saying why. While the transcript of a conversation it
newly sees does not tell (none there, an empty one, one whose last line has no newline yet, or a cap record whose uuid
is no string), finish waits with no write, and a rebind waits. The pin and its rebind are made when the move is first
confirmed, or, for a copy's branch, on the pass that first sees it run, its ledger read or not, and saved before
account= is written, so a failed write holds them back no more, and neither a retry of that write nor a pass after one
that died in it makes one for a conversation its process ran since; finish pins again from its read after that write, so
a copy Claude Code registered meanwhile is pinned before cos says moved, and a copy dialog that read shows arms expect,
saved before it returns. A branch replaces an earlier branch's pin and its rebind only while pending's expect is set,
which either copy dialog sets while guard holds, never a usage-cap menu, and each branch pin consumes. A move that ends
with expect still set and a branch pinned leaves its rebind expecting a copy: it waits while that registry names the one
moved or the branch pinned, or cannot be read, taking nothing and dropping nothing, and takes the first branch it names
that is not known, which the task and PR then follow; while the move is still pending, a rebind waits so whenever
pending's expect is set. A wait whose Esc went, or whose session had closed, stops an earlier copy's rebind before its
hold, on the pass that holds it too. The rebind's conversation is the first one other than the one moved that the
registry of the process cos resumed names, read each pass and pinned then, once it is a copy's branch; nothing follows
while that registry still names the one moved, a change waits while the move is still pending, whose pin decides it, and
once it names another than the one pinned, or a first one that is no copy (a /resume in that process), the rebind stops,
with no task write and no PR take, once the human got one pop-up. Only once its rex-agents record names it, the one tie
between that copy and the worker cos resumed, does it take the wakes of the PR its lead has (PR.subscribe with take, its
owner read back) and become the task's lead_conversation, that process's registry read again just before the first
write, which goes only while it shows that process running that conversation (not while it ran another, exited, or
cannot be read); the conversation it left gets no decline. Each pass tries what is left, dropping a rebind whose task
changed hands, its task read again just before any PR take and its conversation's transcript just before any write
(branch: none while it shows no copy), and REBIND_S after the move the human gets one pop-up naming the task and what is
stale.

Known limits, each a trigger and what the human sees. Another writer on the files the copy writes or replaces while it
runs, since Claude Code takes no lock cos can hold (a destination held open, or replaced while prefix() reads it, a
source rewritten in place while staged, a link planted under the next account's projects/ or swapped in after plan): the
moved session lacks the turns written meanwhile, or holds a file prefix() never compared. So does a copy's transcript
replaced, or a second one of its id added, between rebind's read of it (branch) and the write that read allowed (its PR
take, its lead_conversation), or between branch's count of its file and its open: the write goes through on what the
read showed. The usage cap's Esc: Claude Code 2.1.337's bundle binds Esc on that dialog to its cancel, which logs and
closes it as "Stop and wait" does, and a probe pane saw Esc take that path from any row on its copy dialog, built the
same way, but nothing ran live on the usage-cap dialog, where another live UI (a survey prompt, say) could take the Esc
first: the dialog then stays and each pass says so. A frame of it left over a live prompt gives that prompt the Esc,
which cancels what Esc cancels there (an automatic continue, say). With tengu_jade_anvil_4 on, its rows come in another
order, which cos does not read as that dialog: no key. A copy made entirely within cos's account= write, after an
earlier copy's branch was pinned: cos never saw its dialog open, so its task and PR do not follow it, since adopting a
copy unseen would also adopt a /resume of the earlier one. branch assumes Claude Code's copy keeps the cap record's
uuid, as the test model's copy does: a copy that drops it is moved with its task and PR left on the conversation moved.
So is one whose transcript, when cos reads it, ends on a whole line before the cap record. A reopened chief whose cos
chief never records a live process for its conversation in chief.json, on the account it moved to and in the Rex session
the launch's reply named, or two there (one ps cannot read, or one that runs recorded with no start, counting), whose
process Claude Code there never registers with that conversation, or whose launch reply Rex lost, has no pane cos reads:
it stays pending until PENDING_S. So does a chief the human brings up by hand after Rex refused its rex new: cos has no
Rex session to read it in, so its copy dialog gets no ask. An ask whose ledger ask committed but whose reply was lost,
retried once its task names another PR: the ledger hands back the first ask, naming the first PR, and the human's copy
pop-up names the later one. A cap record with no uuid, or one that is no string: a copy of its session is never
confirmed as one, so it stays pending until PENDING_S; and two moves of one session on cap records with no uuid share
one failover: line key, so the second line is never said. A session whose end no strong evidence shows within EXIT_S of
its SIGTERM is never stopped again for that cap: the human gets one pop-up, and a lead or chief that ended later is
resumed by cos revive --auto on the account it hit and moves on its next cap there, while an asker that ended later gets
a fresh asker from cos revive --auto on the next account not capped. With cos machine --write --auto-revive off, a
session held after the human's wait, or a lead or chief whose end showed only after EXIT_S, stays closed until the human
runs cos revive --auto, through which both resume (plain cos revive reopens no chief, and refuses a held lead until its
reset), save a chief whose end showed late, which cos revive --auto reopens only once a lead wrote to it: the human runs
cos chief; with cos machine --write --auto-chief-revive off it reopens no chief, held or not: the human runs cos chief
for one whose end showed late, and for one held after their wait, once its reset passed, CLAUDE_CONFIG_DIR=<dir> cos
chief --resume <id>, <dir> its chief.json's held config (env -u CLAUDE_CONFIG_DIR when that is null, the default), since
bare cos chief resumes on the account chief.json last recorded.
A Rex read of a SIGTERM's end (its pane's shell, its block) still running when EXIT_S is up holds the pass, and its
lock, until Rex answers or its call times out, and that answer counts for nothing; ps gets only what is left. A lead's
old pane Rex still has once its process ended is never closed: rex-agents refuses the resume while it carries the lead's
label, so the human gets the pop-up naming it with the line to run once it is closed, a resume rex-agents read as live
by that pane alone included, and no pass takes that pane for the one it resumed in. A program that takes over a lead's
husk pane between cos's husk read and its close inside rex-agents' placement is closed with it, as cos revive --auto
closes a husk (effects.resume_placed); passing no pane would fail every move whose old pane Rex left a husk. Text typed
into a capped session's prompt between cos's last read of it (draft) and its SIGTERM is lost with the session: the
resumed one's prompt is empty. A resume whose reply rex-agents lost, which it then read as live, and whose new pane the
listing right after does not show: the human gets the failure pop-up though it runs, and a later pass moves it. A copy
whose lead's rex-agents record is rewritten late, or never: the PR's wakes and its task stay with the conversation it
left until that record names the copy, and REBIND_S after the move the human gets one pop-up. A fork made after the
move that shares the lead's label and owner and carries the move's cap record, while the lead sits unlisted on its copy
dialog, can get account= and "moved" while the real lead waits on that dialog; its PR and lead_conversation wait for
rex-agents' record. A /resume in the copy's process while the rebind's take looks up the copy's Reason address sends
the take and the task to the conversation it left; a rex-agents record rewritten while the rebind looks up its PR moves
the PR while lead_conversation does not. A pending entry with no old, an earlier build's (no machine ran those), gets
no step, but its saved rebind can still take the PR and write lead_conversation, and an open ask on it still gets its
pop-up. A Rex reply for the chief's pane that is JSON but no object ([42], say), read as a capped asker moves (swap):
the asker is stopped, no fresh one opens and the pass ends with no pop-up, until cos revive --auto reopens it once Rex
reads that pane again, or the human runs cos asker there.

Its record, <state root>/.sessions/failover.json: {"caps": {account: resets_at}, "moved": {session id: [the uuid of the
cap record cos acted on, its resets_at, the account it hit]}, "alerted": the earliest reset last popped up, or null,
"pending": {session id: {kind, name, ledger, task (null for a chief), pane, pid and start (the Claude Code cos pinned in
its pane, a chief's the process chief.json records there, null before), src and to (the accounts), at (the reset), uuid
(the cap's), n (its ask, null before one), opened (whether a dialog showed since its resume), expect (whether either
copy dialog showed, guard holding, since a branch was last pinned, which lets the next branch replace it), refiled
(whether it was asked again after an ask closed with no decision), reached (whether the human got the pop-up about its
ask), told (whether the human got the pop-up to copy it in its pane), since (when it resumed there), lead and owner (a
lead's task's at its move, which its hold, its account= and its rebind need), same (when a copied lead was first seen
running under the id it was copied from, null again each time its pane shows a dialog), conv (a lead's: claude-code:<the
sessionId its registry named when its move was first confirmed, or a copy's branch first seen running>, null before,
replaced only by a later copy's branch while expect is set), pr (its lead's PR as its ask named it, null before one),
known (a lead's: claude-code:<each id with a transcript in a directory under to's projects/ before its move>, then each
branch pinned since), session (a chief's: the Rex session its launch's reply named, where chief_pane reads its pane,
null before or for a lead), old (the block of the pane it left, which a lead's pane lookup never takes: lead_pane); an
entry with no old, an earlier cos's, gets no step, each pass saying so, and PENDING_S after its resume lets it go
(settle)}}, "answers": [{ledger, n, did}: an answer to an ask still to send, did a line per session it covered of what
cos did], "notices": [{ledger, task, text, key}: a moved lead's failover: line still to say on its task, text ending
with (key), key the move's, "move <a hash of the cap's uuid and its session id>"; a say on that task by failover whose
text carries key shows it said], "crowded": {session id: the reset of the cap whose pop-up about its panes went},
"clashed": {session id: the reset of the cap whose pop-up about the file its copy would overwrite, the link it would
follow, or its transcript gone, went}, "drafted": {session id: the reset of the cap whose pop-up about what its prompt
holds went}, "rebind": {the moved lead's session id before its move: {kind, name, ledger, task, lead, owner, to, pid and
start (its pending entry's), uuid (the cap's), known (its pending entry's, which the rebind reads), conv
(claude-code:<the sessionId its copy continued in: a copy's branch the registry of that process named past the one
moved, the one moved before>), since (when its move was confirmed), took (the PR whose wakes conv owns, null before),
told (whether the human got its pop-up), expect (whether it takes the next branch not known that registry names: its
move ended with a copy dialog shown since its last branch)}}}. A cap is known by its record's uuid, wherever it shows: a
copy's branch ends with the cap it copied, and a fresh cap on the new account can carry the same reset. One cos moved a
session for counts again only on the account it hit, for another session there, a fork that shares its record (acted);
one whose record names no account counts again for every other session."""
import collections
import fcntl
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import stat
import sys
import tempfile
import time
from contextlib import nullcontext
from pathlib import Path

import actions
import asker
import claim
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
# The dialogs Claude Code shows in a session's pane, each read only as the menu its screen ends with (dialog()). head:
# its heading; rows: every row it draws, in screen order; each text exact past its indent (Claude Code 2.1.337 indents a
# dialog 2 columns, a row off its cursor 4) or a (prefix, suffix) pair around a part that varies; keys: for each answer
# cos gives, its one key, Esc, whose meaning no cursor row or row order changes: on the usage cap its cancel, which
# stops and waits as "Stop and wait" does and picks no row (2.1.337's bundle binds Esc there to the dialog's onCancel,
# not to the Select inside it, and a probe pane saw Esc on its copy dialog, built the same way, run that onCancel from
# its Copy row), and a wait's, which 2.1.337 took in a probe pane as an exit from its copy dialog and a way back to it
# from its confirmation, armed or not, never as a copy; leads: the dialog an answer opens, for each that opens one (Esc
# on the confirmation reopens the copy dialog), any other closing the dialog. cos sends no other key: no digit, which
# on the usage cap picks whatever row holds its number as the key lands, no Enter, and no row of any dialog, neither the
# usage cap's Add funds, which spends money, nor one of the copy dialog or its confirmation, which only the human picks.
DIALOGS = {
    "usage-cap": {"head": "What do you want to do?",
                  "rows": {"stop": "1. Stop and wait for limit to reset",
                           "later": ("2. Wait here, then continue automatically at ", ""),
                           "funds": "3. Add funds to continue with usage credits"},
                  "keys": {"stop": "escape"}, "leads": {}},
    "copy": {"head": "This session belongs to another account",
             "rows": {"exit": "Exit Claude Code", "login": "Change login", "copy": ("Copy to ", " and continue")},
             "keys": {"wait": "escape"}, "leads": {}},
    "confirm": {"head": ("Copy this session to ", "?"), "rows": {"continue": "Continue", "back": "Go Back"},
                "keys": {"wait": "escape"}, "leads": {"wait": "copy"}},
}
# What may follow a dialog's rows, besides blank lines: the copy dialog's footer (its Esc exits Claude Code), and the
# others'.
FOOTERS = ("Enter to confirm · Esc to exit", "Enter to confirm · Esc to cancel")
BODY = 6  # the most lines between a dialog's heading and its first row: its body, wrapped
COPY_KEY = "failover-copy:"  # the key prefix of the human's copy decision, then a hash of the sessions it covers
# wait first: cos queue, cos side and the asker recommend an ask's first option, and Enter takes it.
OPTIONS = ["wait: close them; each resumes on the account it left once that resets",
           "copy: you copy each session named in its pane, which shares its history and the files Claude read with "
           "the account it moved to; cos then moves it there"]
REBIND_S = 24 * 3600  # how long after its move a lead's rebind is tried before the human is popped up
SAME_S = 120  # how long a copied lead may run under the id it was copied from before cos takes it as its own
PENDING_S = 24 * 3600  # how long after its resume a session stays pending before the human is popped up
# What a moved lead's rebind keeps of its pending entry: who it is and the process cos resumed for it.
KEPT = ("kind", "name", "ledger", "task", "lead", "owner", "to", "pid", "start", "uuid", "known")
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


def when(at):
    return time.strftime("%a %H:%M", time.localtime(at))


def dialog(pane, text=None):
    """The DIALOGS name of the menu the pane's screen ends with (text, a capture of it, read here when None), read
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
        head = next((i for i, x in enumerate(above) if fit(d["head"], x)), None)
        if len(cursors) > 1 or head is None or any(x.startswith(restart.PROMPT) or x in FOOTERS for x in above[:head]) \
                or not all(fit(d["rows"][r], x[len(mark):] if i in cursors else x)
                           for i, (r, x) in enumerate(zip(names, rows))):
            continue
        return name
    return None


def fit(want, text):
    """Whether text is want, a DIALOGS text: exactly, or around a part that varies, which is not empty."""
    if isinstance(want, str):
        return text == want
    head, tail = want
    return len(text) > len(head) + len(tail) and text.startswith(head) and text.endswith(tail)


def menu_below(lines):
    """Whether lines, those below a composer's rules, hold a menu, as composer and draft read them: a ❯ row, two or more
    rows numbered as a menu's (restart.MENU_ROW), its cursor drawn or not, or a menu's footer (FOOTERS). One lone
    numbered line is no menu: a footer line can start with a number ("1. Review queue · idle")."""
    rows = [x for x in lines if restart.MENU_ROW.match(x)]
    return len(rows) > 1 or any(x.lstrip().startswith(restart.PROMPT) for x in rows) \
        or any(x.replace("\xa0", " ").strip() in FOOTERS for x in lines)


def composer(pane):
    """Whether the pane's screen ends with Claude Code's composer: its prompt between two rules, with no menu below
    them (restart.prompt_row with menu_below; a menu cos knows reads as its dialog first, landing), and below them its
    footer alone, each line blank or indented, as Claude Code pads each line it draws there (its mode, "? for
    shortcuts", its status line, its usage notice). What a shell or another program prints starts at the line's start,
    a line the shell echoes included, and a menu has its heading there, a ❯ row, or, as Claude Code 2.1.337 draws its
    copy dialog and its confirmation (indented, the confirmation with no ❯ for its first 500 ms), a top border there,
    so a composer an earlier screen left above either reads as no composer."""
    lines = restart.screen(pane).rstrip("\n").splitlines()
    at = restart.prompt_row(lines, menu=menu_below)
    return at is not None and all(not x.strip() or x[:1].isspace() for x in lines[at + 2:])


def same(pane, pid, start):
    """Whether the pane's foreground is pid and pid is still the process that started at start."""
    return bool(start) and restart.foreground(pane) == pid and restart.alive(pid, start)


def press(pane, name, choice, check):
    """Answers DIALOGS[name], which the pane shows, with choice, all in this pass: the key choice has there (keys),
    whatever row its cursor is on, and on in the dialog that answer opens (leads), until one that opens none. Before
    each key, in this order: a read shows the dialog the key goes to, read STEP_S apart for up to START_S, since Claude
    Code redraws late, a screen that cannot be read showing nothing; check() gives no reason against the key; a last
    read still shows that dialog, and nothing but the key follows it. None once its last key went, else why no further
    key went."""
    want = name
    while True:
        if not restart.until(lambda: dialog(pane) == want, restart.START_S):
            return f"its pane does not show its {want} dialog within {restart.START_S} s; no further key"
        key = DIALOGS[want]["keys"].get(choice)
        if key is None:
            return f"cos presses nothing in its {want} dialog for {choice}; no key"
        why = check()
        if why:
            return f"{why}; no key"
        if dialog(pane) != want:  # the last read: nothing but the key follows it
            return f"its pane no longer shows its {want} dialog; no key"
        (restart.rex_send if len(key) == 1 else restart.rex_key)(pane, key)  # a character is typed, a name is a key
        if choice not in DIALOGS[want]["leads"]:
            return None
        want = DIALOGS[want]["leads"][choice]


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


def lead_pane(sid, t, p):
    """p's pane, the lead sid moved, set here with its process pinned (p's pid and start), as chief_pane pins a chief's:
    the one pane rex-agents lists for t's lead that its owner's conversation runs, never p["old"], the pane it left,
    whose foreground Claude Code ps reads and Claude Code on p["to"] registers with sid, the conversation moved, or with
    a copy's branch (branch, never one in p["known"]). A worker that only shares its label and owner, or one whose
    process or registry cannot be read, is no evidence of its resume: None until one is, the search left pending."""
    found = []
    for w in effects.lead_panes(t, effects.live_workers() or [])[1]:
        if w["block"] == p["old"]:
            continue
        pid = restart.foreground(w)
        start = identities.lstart(pid) if pid else None
        reg = restart.registry(pid, str(home(p["to"]))) if start else None
        if reg and (reg["sessionId"] == sid or f"claude-code:{reg['sessionId']}" not in p["known"] and branch(p, reg)):
            found.append((w, pid, start))
    p["pane"], p["pid"], p["start"] = found[0] if len(found) == 1 else (None, None, None)
    return p["pane"]


def landing(sid, p):
    """What the pane of p, the session sid moved to p["to"], shows, by the process cos pinned there (p's pid and start,
    set only with its pane, by lead_pane or chief_pane, once Claude Code on p["to"] registers it with the conversation
    moved). The process comes first, then the screen: ("dialog", its DIALOGS name) while that process is its pane's
    foreground and one of DIALOGS shows; ("running", its registry) while it runs under p["to"], its registry status LIVE,
    never waiting, with its composer at the screen's end (composer()); ("other", a pid) while another Claude Code is its
    pane's foreground; ("gone", None) once ps says the pinned process ended; ("unread", why) while Rex cannot read its
    pane, ps cannot read that process, or another program is in front of it; else None (no process pinned yet, or a
    screen cos does not know)."""
    if not p["start"]:
        return None
    read, pid = restart.front(p["pane"])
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


def arm(sid, p, got):
    """Notes a dialog that got, landing(sid, p), shows: a close then copied nothing (opened), and SAME_S counts afresh
    from its next run under sid (same); and only its copy dialog or its confirmation, while guard holds, arms a branch
    to replace the one pinned (expect), never a usage-cap menu, nor a dialog of another conversation or process.
    Whether it armed one."""
    if not got or got[0] != "dialog":
        return False
    p["same"], p["opened"] = None, True
    if got[1] not in ("copy", "confirm") or guard(sid, p):
        return False
    p["expect"] = True
    return True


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


def owe(answers, ledger, n, did):
    """Adds did, what cos did for a session ask #n in ledger covered, to the answer cos owes that ask, which tend sends
    once none of its sessions waits on it."""
    a = next((a for a in answers if (a["ledger"], a["n"]) == (ledger, n)), None)
    if a:
        a["did"].append(did)
    else:
        answers.append({"ledger": ledger, "n": n, "did": [did]})


def label(p, url):
    """p's name, with its task and its lead's PR url when it has them."""
    where = ", ".join(filter(None, (p["task"] and f"task {p['task']}", url)))
    return p["name"] + (f" ({where})" if where else "")


def ask(ledger, group):
    """Files the human's one copy decision on the pending sessions in group, (session id, record, its lead's PR or
    None), all in ledger: (its number, None), else (None, why). Its key covers exactly those sessions, each with the
    move it waits on (its accounts and the cap it moved for), so filing it again while it is open finds it, and another
    move gets a new one."""
    named = [label(p, url) + f", from {short(p['src'])}, capped until {when(p['at'])}, to {short(p['to'])}"
             for _, p, url in group]
    text = ("cos failover: these sessions hit their Claude account's usage cap, and cos reopened them on another "
            "account, where Claude Code asks before it continues them: " + "; ".join(named) + ". Copying a session "
            "there shares its conversation's history, including the files Claude read, with that account. cos copies "
            "nothing: on copy, it pops you up with each one's pane and the keys to press there, and moves each once it "
            "runs there. Any other answer, a bare approve or a reject included, closes them until the account each left "
            "resets, and cos revive then resumes each there.")
    covers = sorted(f"{sid} {p['src']} {p['to']} {p['uuid']}" for sid, p, _ in group)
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
    has the lead and owner it had at its move gets the conversation reg names pinned (pin), with its rebind, as pin
    allows, and waits with no write while that conversation's transcript does not tell yet. Both are saved (save) before
    any ledger write, so no failed write below holds them back, and no retry of that write, nor a pass after one that
    died in it, rebinds it to a conversation its process ran since; then account=<to>, written only while the task has
    them. One whose task changed hands is moved with its task as it was. Its pane and registry are read again (landing),
    since the ledger work can outlast what they showed, a copy dialog that read shows arming expect (arm), saved: moved
    only while it still runs there, the conversation that read names pinned as pin allows (a copy Claude Code registered
    during the writes), and, read once more after that pin's transcript read, it still runs that conversation; only then
    does a lead's task get its failover: line, queued in notices, which settle saves with the move done and tend says
    once. A copy dialog opened with no branch pinned since (p["expect"]) leaves its rebind expecting one (rebind). (what
    cos did, whether a write failed) as step gives it: what cos did once moved, else None, having said why it waits: a
    transcript that does not tell yet, the account write failed, or it no longer runs there (its process reopened a
    dialog, say), and the next pass tries again."""
    say = lambda msg: print(f"{p['name']}: {msg}")
    src, dst = short(p["src"]), short(p["to"])
    gone = p["kind"] == "lead" and changed(sid, p, t)
    lead = p["kind"] == "lead" and not gone
    env = dict(os.environ, LEDGER_DIR=p["ledger"])
    if lead and pin(sid, p, reg, t, rebinds) is None:
        say(f"waits: it runs claude-code:{reg['sessionId']} on {dst}, whose transcript does not tell cos yet whether "
            "it is a copy; the next pass reads it again")
        return None, False
    save()  # the pin with its rebind, before the first ledger write below
    if lead:
        ok, _, err = effects.run("ledger", "set", p["task"], "--as", "failover", "--if", f"lead={p['lead']}", "--if",
                                 f"owner={p['owner']}", f"account={p['to']}", env=env, timeout=20)
        if not ok:
            say(f"waits: it runs on {dst}, but ledger set account={p['to']} failed: {err.strip()}; the next pass tries "
                "again")
            return None, True
    got = landing(sid, p)
    if arm(sid, p, got):
        save()
    if not got or got[0] != "running":
        say(f"waits: read again, its pane no longer shows it running on {dst}; the next pass reads it again")
        return None, False
    conv = f"claude-code:{got[1]['sessionId']}"
    if lead and pin(sid, p, got[1], t, rebinds) is None:
        say(f"waits: read again, it runs {conv} on {dst}, whose transcript does not tell cos yet whether it is a copy; "
            "the next pass reads it again")
        return None, False
    last = landing(sid, p)  # the transcript pin read took time
    if arm(sid, p, last):
        save()
    if not last or last[0] != "running" or f"claude-code:{last[1]['sessionId']}" != conv:
        say(f"waits: read once more, its pane no longer shows it running {conv} on {dst}; the next pass reads it again")
        return None, False
    if lead and p["expect"] and p["conv"] not in (None, f"claude-code:{sid}"):
        rebinds.setdefault(sid, dict({k: p[k] for k in KEPT}, conv=p["conv"], since=now(), took=None,
                                     told=False))["expect"] = True
    if lead:  # its key, the move's: one per cap a session moved for (acted)
        key = "move " + hashlib.sha256(f"{p['uuid']} {sid}".encode()).hexdigest()[:12]
        notices.append({"ledger": p["ledger"], "task": p["task"], "key": key,
                        "text": f"failover: {src} hit its usage cap, resets {when(p['at'])}; moved to {dst} ({key})"})
    say(f"moved from {src} to {dst}" + (f", but {gone}, so its task stays as it was" if gone else ""))
    return f"{p['name']} runs on {dst}", False


def pin(sid, p, reg, t, rebinds):
    """Pins p, the lead sid moved, to the conversation reg, its pinned process's registry running on p["to"], names, so
    no later pass rebinds its task to a conversation that process ran since (a /resume): with a rebind to it (follow)
    when that is another than sid or its task's rex-agents record names another. sid is pinned once its task t reads,
    and only while nothing is pinned. Any other conversation is pinned only as a copy's branch (branch), the first one
    too, and never one in p["known"] (there before the move, or pinned before), which each branch pin joins, so a
    /resume of another task's conversation or of an earlier copy takes nothing: on the pass that first sees it run, its
    board read or not (t None), its rebind writing nothing while that board cannot be read. A branch replaces another,
    with its rebind, only once a copy dialog of the conversation moved opened since that one was pinned (p["expect"],
    which arm sets and each branch pin consumes). True once it pinned, None while its transcript does not tell (branch),
    else False."""
    conv, moved = f"claude-code:{reg['sessionId']}", f"claude-code:{sid}"
    if conv == p["conv"] or conv == moved and (p["conv"] or t is None):
        return False
    if conv != moved:
        if conv in p["known"] or p["conv"] not in (None, moved) and not p["expect"]:
            return False
        copy = branch(p, reg)
        if not copy:
            return copy  # None while its transcript does not tell
        p["expect"] = False
        p["known"].append(conv)
    p["conv"] = conv
    if conv != moved or identities.task_worker(p["ledger"], t)[0] not in (None, conv):
        rebinds[sid] = dict({k: p[k] for k in KEPT}, conv=conv, since=now(), took=None, told=False, expect=False)
    return True


def branch(p, reg):
    """Whether the conversation reg, the registry entry of p's process, names is a copy of the one p moved: its
    transcript holds the cap record p moved for, a record whose uuid is p["uuid"] that classify reads as a cap, which a
    copy's history carries (acted) and no other conversation's does. A line that only quotes that uuid is none. Its
    transcript is the one regular file of its name in a directory under p["to"]'s projects/ (projects), counted by
    device and inode, so a link to it or to its directory is that file again, and a directory of that name is none.
    None while that tells nothing: no transcript of it there can be read, there is more than one (two histories of one
    id, of which cos cannot tell the copy's), it is empty or its last line has no newline yet (Claude Code still writes
    it), or p["uuid"] is no string."""
    if not isinstance(p["uuid"], str) or not p["uuid"]:
        return None
    conv, key, last, found = reg["sessionId"], p["uuid"].encode(), None, {}
    try:
        for d in projects(p["to"]):
            try:
                st = (d / f"{conv}.jsonl").stat()
            except FileNotFoundError:
                continue
            if stat.S_ISREG(st.st_mode):
                found.setdefault((st.st_dev, st.st_ino), d / f"{conv}.jsonl")
        if len(found) != 1:
            return None
        (path,) = found.values()
        with open(path, "rb") as f:
            for line in f:
                last = line
                if key not in line:
                    continue
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if isinstance(record, dict) and record.get("uuid") == p["uuid"] and \
                        (classify(record) or (None,))[0] == "cap":
                    return True
    except OSError:
        return None
    return None if last is None or not last.endswith(b"\n") else False


def projects(account):
    """Each directory under the account's projects/, where Claude Code keeps a transcript per conversation, listed by
    os.scandir, which raises OSError for a directory it cannot list (glob would skip it in silence); none while
    projects/ is absent."""
    try:
        with os.scandir(home(account) / "projects") as found:
            return [Path(d.path) for d in found if d.is_dir()]
    except FileNotFoundError:
        return []


def inventory(account, sid):
    """claude-code:<id> of each conversation but sid with a transcript in a directory under the account's projects/
    (projects), sorted: those a move there finds before it, which no copy of it may take for its own. Raises OSError
    while one cannot be listed."""
    found = []
    for d in projects(account):
        with os.scandir(d) as files:
            found += [f"claude-code:{x.name.removesuffix('.jsonl')}" for x in files
                      if x.name.endswith(".jsonl") and x.name != f"{sid}.jsonl"]
    return sorted(found)


def rebind(ledger, t, old, r, say, settling):
    """One step of a moved lead's rebind r: its task t follows r["conv"], the conversation its copy continued in: the
    first one other than old that the registry of the process cos resumed (r's pid and start) names while it runs, read
    each pass and pinned then, once it is a copy's branch (branch) and not known (r["known"]: there before the move, or
    pinned before). Nothing follows while that registry still names old, and once it names another than the one pinned,
    or a first one that is no copy (a /resume in that process), the rebind stops, with no task write and no PR take,
    once the human got one pop-up about it. A rebind that expects a copy (r["expect"], or while its move is settling,
    settling["expect"]: a copy dialog opened with no branch pinned since) waits while that registry names old or
    r["conv"], or cannot be read, with no take and no drop, and takes the first branch not known it names instead of
    r["conv"]. A change waits while the transcript does not tell (branch), and while the move is settling (settling, its
    pending entry while still pending, else None), whose pin decides it. Before any write, a retry for the conversation
    pinned included, branch reads r["conv"]'s transcript again: while it does not show a copy (a second file of that id
    there since, say), nothing is written. Nor is anything while its rex-agents record names another conversation
    (rex-agents rewrites it when a copy branches the conversation in the worker cos resumed, maybe only later), the one
    tie between that copy and that worker, so a fork that only shares its label takes nothing; nor unless its process,
    read again just before the first write, positively runs r["conv"]: no write while it runs another (a /resume
    meanwhile), has exited, or its registry entry cannot be read. The PR its lead has
    (effects.lead_pr, recorded on its task or found from its branch) goes first: r["conv"] takes its wakes (PR.subscribe
    with take), only while the task, read afresh just before, has the lead and owner it had at the move, checked by
    reading the PR's owner back, and r["took"] keeps that PR, so no later pass reads it again; old gets no decline: the
    take makes r["conv"] the owner. Then the task's lead_conversation becomes r["conv"] (identities.remember_worker, as
    cos start records it), so cos close and cos revive find it. Each write is tried each pass until done, neither
    waiting on the other. None once done, stopped or its task changed hands (and said), else why it waits."""
    reg = registered_now(r)
    seen = f"claude-code:{reg['sessionId']}" if reg else None
    if (r["expect"] or settling and settling["expect"]) and seen in (None, r["conv"]):
        return (f"Claude Code registers it as {seen}" if seen else "cos reads no registry entry of its process") + \
            ", so the copy it expects is not known yet"
    seen = seen or r["conv"]
    if seen != r["conv"]:
        if settling:
            return f"its process runs {seen} now, and its move is not confirmed yet"
        if seen == old and r["expect"]:
            return f"Claude Code still registers it as {old}, the conversation it copied"
        copy = seen != old and seen not in r["known"] and branch(r, reg)
        if copy is None:
            return (f"the transcript of {seen}, the conversation its process runs now, does not tell cos yet whether "
                    "it is a copy")
        if not copy or r["conv"] != old and not r["expect"]:
            stop = (f"its process runs {seen} now, which is no copy of {old}" if r["conv"] == old else
                    f"its process runs {seen} now, not {r['conv']}, the conversation its copy continued in")
            if not popup(f"cos failover: {r['name']} moved to another Claude account, and {stop}, so cos makes task "
                         f"{r['task']} in {Path(ledger).name} follow neither: it sets no lead_conversation and takes no "
                         "PR for it. Look at its pane."):
                return f"{stop}, and the pop-up about it failed; the next pass tries again"
            say(f"its task no longer follows it: {stop}")
            return None
        r.update(conv=seen, took=None, expect=False)
    new, why, url = r["conv"], [], r["took"]
    if new == old:
        return f"Claude Code still registers it as {old}, the conversation it ran before its move"
    if not branch(r, {"sessionId": new.removeprefix("claude-code:")}):  # read again: another file of it may be there
        return f"the transcript of {new} does not show it is a copy of {old} now, so cos writes nothing for it"
    record = identities.task_worker(ledger, t)[0]
    if record != new:  # the one gate for both writes below
        return f"its rex-agents record names {record}" if record else "cos reads no rex-agents record of it"
    take = None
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
            take = fresh
    reg = registered_now(r)  # read last, just before the first write: a /resume or an exit may have left the copy since
    if not reg:
        return f"cos reads no registry entry of its process running {new} just before it writes"
    if f"claude-code:{reg['sessionId']}" != new:
        return f"its process runs claude-code:{reg['sessionId']} now, read just before cos writes for {new}"
    if take:
        try:
            watchdog.subscribe(take, url, new, effects.live_workers() or [], take=True)
            owner = (ingress.call("PR", url, "get") or {}).get("owner")
            if owner == new:
                r["took"] = url
            else:
                why.append(f"{url}'s wakes go to {owner or 'no one'}, not {new}, after its take")
        except ingress.Error as exc:
            why.append(f"{url}'s wakes may still go to {old}: {exc}")
    if not identities.remember_worker(ledger, t, expect=new):
        why.append(f"its rex-agents record no longer names {new}, or ledger set lead_conversation={new} failed")
    if why:
        return "; ".join(why)
    say(f"its task and {url}'s wakes follow it to {new}" if url else f"its task follows it to {new}")
    return None


def registered_now(r):
    """Claude Code's registry entry under r["to"] for r's pinned process (its pid and start) while ps reads it running,
    else None."""
    return restart.registry(r["pid"], str(home(r["to"]))) if restart.alive(r["pid"], r["start"]) else None


def follow(rebinds, pending, save):
    """Takes each moved lead's rebind a step on, its pending entry while its move is still pending, and says why one
    still waits. A rebind is dropped once done, or once its task is gone, closed, or led or owned by another than at its
    move (read each pass, before any PR take); one still waiting REBIND_S after its move pops up the human once (told),
    naming its task and what is stale, and is tried on."""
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
            why = rebind(ledger, t, f"claude-code:{old}", r, say, pending.get(old))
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
    on that dialog (guard). A copy's branch seen running is pinned (pin) on that pass, saved then, its board read or
    not. One whose ask was closed with no decision of the human's is asked about once more, in an ask of its own with
    the others of the ask closed, under (its ledger, that ask's number); closed so again, it is asked no more, and the
    rest of its step goes on. The human's decision is read from the ledger each pass: a wait gets Esc (press) on each
    pass that finds its copy dialog or its confirmation, and once it closed, its hold, an earlier copy's rebind dropped
    and saved first, so nothing moves its task after it; a copy gets no key, but one pop-up (told) while its copy dialog
    or its confirmation shows and Claude Code registers its process as on it with the conversation asked about (guard),
    then a fresh read of its pane shows either dialog, that opening saved as expected (expect) only then, and both read
    so again just before the pop-up, naming its pane, the task and PR its ask named, and the rows the human picks there.
    One whose session closed while the decision on its ask cannot be read waits for it. One whose pane runs another
    Claude Code than the one cos pinned there is left alone once the human got one pop-up about it, never asked about.
    boards: each ledger's board, as this pass read it."""
    say = lambda msg: print(f"{p['name']}: {msg}")
    t, read = None, True
    if p["kind"] == "lead":
        if p["ledger"] not in boards:
            boards[p["ledger"]] = effects.read_board(dict(os.environ, LEDGER_DIR=p["ledger"]))
        read = boards[p["ledger"]] is not None
        t = next((x for x in boards[p["ledger"]]["tasks"] if x.get("id") == p["task"]), None) if read else None
        if not p["start"] and t:  # no pane yet that runs the conversation moved: listed or registered late
            lead_pane(sid, t, p)
    elif p["kind"] == "chief":  # its cos chief may record its pane late
        chief_pane(sid, p)
    got = landing(sid, p)
    arm(sid, p, got)  # its ledger read or not
    running = got[1] if got and got[0] == "running" else None
    if running and p["kind"] == "lead" and running["sessionId"] != sid and not (read and changed(sid, p, t)) \
            and pin(sid, p, running, None, rebinds):
        save()  # its board read or not, before any ledger write: a conversation its process runs later takes nothing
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
    choice, open_ = decided(p["ledger"], p["n"]) if p["n"] else (None, True)
    closed, again = bool(p["n"]) and choice is None and open_ is False, None  # closed by someone other than the human
    if closed and not p["refiled"]:
        say(f"waits: its ask #{p['n']} was closed with no decision of the human's, so cos asks once more")
        again, p["refiled"], closed, p["n"] = p["n"], True, False, None
    if choice == "wait" and menu:
        why = press(p["pane"], menu, choice, lambda: guard(sid, p))
        if why:
            say(f"waits: {why}; the next pass tries again")
            return None, False
        got = restart.until(lambda: shows(sid, p, "running", "gone"), restart.START_S) or landing(sid, p)
        menu = got[1] if got and got[0] == "dialog" else None
    if got and got[0] == "running" and p["kind"] == "lead" and p["opened"] and got[1]["sessionId"] == sid:
        p["same"] = p["same"] or now()  # Claude Code may register the conversation a copy branches into late
        if now() - p["same"] < SAME_S:
            save()
            say(f"waits: it runs on {short(p['to'])}, but Claude Code still registers it as the conversation it "
                "copied, so cos waits for the copy's id")
            return None, False
    if got and got[0] == "running":
        return finish(sid, p, got[1], t, rebinds, notices, save)
    if got and got[0] == "gone" and p["n"] and open_ is None:
        say(f"waits: its session closed, and the human's decision on its ask #{p['n']} cannot be read; the next pass "
            "reads it again")
        return None, False
    if got and got[0] == "gone" and choice == "wait":
        if rebinds.pop(sid, None):  # an earlier copy's: saved before the hold, so nothing moves its task after it
            save()
        gone = changed(sid, p, t)
        if gone:
            say(f"closed: the human chose to wait (ask #{p['n']}), but {gone}, so cos holds nothing")
            return f"{p['name']} closed; {gone}, so nothing holds it", False
        why = hold(sid, p)
        if why:
            say(f"waits: it closed on the human's choice to wait (ask #{p['n']}), but {why}; the next pass tries again")
            return None, True
        say(f"closed: the human chose to wait (ask #{p['n']}); cos revive resumes it on {short(p['src'])} at its "
            f"reset, {when(p['at'])}")
        return f"{p['name']} closed; it resumes on {short(p['src'])} at {when(p['at'])}", False
    if got and got[0] == "gone" and p["opened"]:  # it showed its copy dialog, then closed
        say(f"left alone: its session closed in its pane before it ran on {short(p['to'])}")
        return f"{p['name']} closed in its pane, nothing copied", False
    if got and got[0] == "gone":  # one starting (cos chief's line runs before its Claude Code) shows none yet either
        say("waits: no Claude Code runs in its pane yet")
    elif got and got[0] == "unread":
        say(f"waits: {got[1]}")
    elif menu in ("copy", "confirm") and not p["n"]:
        why = guard(sid, p)
        url, state = (None, "NONE") if why or not t else effects.lead_pr(t)
        if why or not url and state is None:
            say(f"waits: {why or 'its PR cannot be read'}, so cos asks the human nothing yet")
        else:
            asks.setdefault((p["ledger"], again), []).append((sid, p, url))
    elif closed:
        say(f"waits: its ask #{p['n']} was closed again with no decision of the human's, so cos asks no more")
    elif choice == "copy" and menu in ("copy", "confirm") and not p["told"]:
        # Its process, then its screen, read afresh: menu is from before the ledger reads, and the save takes time.
        opening = lambda: guard(sid, p) or (None if dialog(p["pane"]) in ("copy", "confirm") else
                                            "its pane no longer shows its copy dialog")
        why = opening()
        if not why:
            p["expect"] = True  # that opening verified, saved before the pop-up sends the human to copy it there
            save()
            why = opening()
        if why:
            say(f"waits: the human chose to copy it (ask #{p['n']}), but {why}, so cos pops up no one yet")
            return None, False
        p["told"] = popup(f"cos failover: you chose to copy {label(p, p['pr'])} in {Path(p['ledger']).name} to "
                          f"{short(p['to'])} (ask #{p['n']}). cos presses no key for a copy: in its pane "
                          f"{p['pane']['block']}, pick \"Copy to ... and continue\", then \"Continue\". cos moves it "
                          "once it runs there.")
        say(f"waits: the human chose to copy it (ask #{p['n']}); cos presses no key for a copy, and popped them up to "
            "copy it in its pane" if p["told"] else f"waits: the human chose to copy it (ask #{p['n']}), and the pop-up "
            "telling them to copy it in its pane failed; the next pass tries again")
    elif choice == "copy" and menu in ("copy", "confirm"):
        say(f"waits for the human to copy it in its pane (ask #{p['n']})")
    elif p["n"] and not choice and menu:
        say(f"waits on the human's copy decision (ask #{p['n']})")
    elif not p["start"]:
        say(f"waits: cos has found no pane where Claude Code on {short(p['to'])} runs it yet")
    else:
        say("waits: its pane shows " + (f"its {menu} dialog" if menu else "neither its prompt nor a dialog cos knows"))
    return None, False


def settle(pending, rebinds, answers, notices, save):
    """Takes each pending session a step on (step), and lets one still waiting PENDING_S after its resume go once the
    human got a pop-up about it, unless a write it needs failed this pass (account=, held_until): what cos owes on a
    decision is kept until it is done. One it lets go leaves pending in a save of its own, with what cos did for it in
    the answer it owes the ask on it (owe) and any failover: line its move queued (finish), so no ledger call comes
    between the read that confirmed a move and that save. Then files one ask per ledger for those this pass found on the
    copy dialog with none yet, and one per closed ask for those asked about once more, each lead's task read afresh just
    before: one whose task changed hands since its move is dropped, asked nothing. An entry an earlier cos wrote, with
    no old, gets no step: no key, no write and no look for its pane, one line each pass saying so, until PENDING_S lets
    it go; its peers go on. The number that failed."""
    boards, asks, failed = {}, {}, 0
    for sid, p in list(pending.items()):
        if "old" in p:
            did, bad = step(sid, p, boards, asks, answers, notices, rebinds, save)
        else:  # an earlier cos's, which took and pinned a pane on less evidence
            print(f"{p['name']}: its pending entry is from an earlier cos, so cos takes no step on it; the day's "
                  "pop-up lets it go")
            did, bad = None, False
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
        for _, p, url in named:
            p["n"], p["reached"], p["pr"] = n, False, url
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
    """None while the usage-cap dialog in the pane of s may take its Esc: its process, by start, is its pane's
    foreground, and Claude Code registers it with s's conversation, waiting for no permission prompt, which a key would
    answer behind a stale frame of that dialog (no probe says what Claude Code registers on it); else why not."""
    if not same(s["pane"], s["pid"], start):
        return f"its pane's foreground is not its Claude Code (pid {s['pid']})"
    reg, why = registered(s)
    if why:
        return why
    if reg.get("waitingFor") == "permission prompt":
        return "Claude Code registers its process as waiting for a permission prompt, which a key would answer"
    return None


def safe(s):
    """None when the session may be stopped: its registry names its conversation (registered) and has said idle
    restart.IDLE_S (restart.settled, as restart-stale waits); else why not. SIGTERM types nothing, so no dialog drawn
    there can take it; what its prompt holds is draft's."""
    reg, why = registered(s)
    if why:
        return why
    wait = restart.settled(restart.session(reg, s["pane"], s["kind"], str(home(s["account"]))), now(), restart.IDLE_S)
    return wait and wait[len("wait: "):]


def draft(s):
    """Why the SIGTERM of s would lose what its prompt holds, else None: its composer, read undimmed (restart.prompt, so
    Claude Code's dim suggestion reads as empty, and with menu_below, as composer reads it), holds text, a draft or the
    "continue" Claude Code may leave there once its usage-cap dialog closes, which cos cannot tell from one; or cos
    cannot read it. The why never quotes that text: it goes to the pass's output and the human's pop-up."""
    typed = restart.prompt(s["pane"], menu=menu_below)
    if typed is None:
        return "cos cannot read its prompt, which may hold a draft its SIGTERM would lose"
    return "its prompt holds text, which its SIGTERM would lose" if typed else None


def stop(s, start, check, cap, moved, save, say, stuck, held=lambda: None):
    """Ends the process of s, which started at start, for its move, by SIGTERM, which types nothing, so no dialog that
    opens meanwhile can take it: moved records cap first, saved before the signal (the conversation it resumes still
    ends with this cap, which is not its new account's: acted), and the signal goes only once held() gives no reason
    against it (what its prompt holds, read first, since that read takes time), then only while that process is its
    pane's foreground, still that process, and check() gives no reason against it, all read after held() and just before
    the signal; no signal drops cap. Its end counts only on strong evidence, read for up to restart.EXIT_S: ps reading
    its pid gone or another process's start; or, while ps cannot be read, Claude Code's registry entry for its pid
    absent (its stat raising FileNotFoundError: any other error tells nothing) and its pane ready too (exited: its
    shell, or a block Rex itself no longer finds, whatever its role). ps reading that process still there shows it runs,
    read once more after that evidence and just before the mark. Each ps read, that last one too, is given no more time
    than is left of that window, which is checked again just before the mark: a read that answers once it is up shows
    nothing, so nothing moves. None once that evidence shows, its conversation only then marked as a clean exit's
    SessionEnd hook marks it (claim.end_mark), since SIGTERM's is no clean one, so cos revive --auto leaves it to this
    move, as after /exit; its PRs are told nothing, as after an unclean exit (the module docstring says where a wake it
    holds goes); else move's result, said: True when no signal went, False when no strong evidence shows it ended
    (nothing marked, copied or resumed, the human popped up: stuck, its cap still recorded, so no pass stops it again
    for that cap)."""
    moved[s["sid"]] = cap
    save()
    pid = s["pid"]
    why = held() or (f"its pane's foreground is not its Claude Code (pid {pid})" if restart.foreground(s["pane"]) != pid
                     else None if restart.alive(pid, start) else f"pid {pid} no longer runs the process cos found") \
        or check()
    if not why:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError as exc:
            why = str(exc)
    if why:
        del moved[s["sid"]]
        save()
        say(f"waits: no SIGTERM went: {why}")
        return True
    own = home(s["account"]) / "sessions" / f"{pid}.json"
    end = restart.now() + restart.EXIT_S
    left = lambda: max(0.0, end - restart.now())

    def ended():  # whether strong evidence shows it ended: ps, or, ps unread, its registry entry absent and its pane
        ps = identities.lstart(pid, timeout=left())
        if ps is not None:
            return ps != start
        try:
            own.stat()
        except FileNotFoundError:
            return exited(s)
        except OSError:  # an entry cos cannot look up tells nothing
            return False
        return False

    shown = restart.until(lambda: ended() and restart.now() <= end, restart.EXIT_S)  # a late answer shows nothing
    # Read last, given only what is left of the window: ps that reads it again outweighs a sign read while it could not.
    again = identities.lstart(pid, timeout=left()) if shown else None
    if not shown or restart.now() >= end:  # no end shown, or that last read answered once the window was up
        popup(f"{stuck}, but nothing shows it exited {restart.EXIT_S} s after its SIGTERM; look at its pane.")
        say(f"failed: nothing shows it exited {restart.EXIT_S} s after its SIGTERM")
        return False
    if again == start:
        popup(f"{stuck}, but ps reads it running after its SIGTERM; look at its pane.")
        say("failed: ps reads it running after its SIGTERM")
        return False
    mark = claim.end_mark(f"claude-code:{s['sid']}")
    try:
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text("failover")
    except OSError as exc:
        say(f"its end mark was not written ({exc}): cos revive --auto may resume it should this move fail")
    return None


def exited(s):
    """Whether the session's pane is ready for its next step once it ended, whatever its role: a shell, or a block Rex
    itself finds no more (Rex closes a rex-agents worker's pane with its process), by its not-found reply naming that
    block (inspect), never by a listing, which can lag Rex; a block Rex cannot read, a not-found naming another target,
    or a reply that is no JSON object is neither."""
    if effects.husk(s["pane"]):
        return True
    try:
        return inspect(s["pane"]["block"]) is None
    except leadpane.Error:
        return False


def inspect(target):
    """The Rex session holding target (a block or session id), or None when Rex says it has no such target, naming that
    target, as Rex names the one it was given: leadpane.view reads any not-found as none, and this read tells cos a
    pane is gone. Any other failure, a not-found naming another target included, or a reply that is no JSON object
    raises leadpane.Error."""
    try:
        found = leadpane.rex("session", "inspect", target, "--json")
    except leadpane.Error as exc:
        if re.search(rf'(block|session) target "{re.escape(target)}" not found', str(exc)):
            return None
        raise
    if not isinstance(found, dict):
        raise leadpane.Error(f"rex session inspect {target}: the reply is no JSON object")
    return found


def move(s, at, uuid, to, moved, pending, save, dry, drafted):
    """Moves the capped session s (capped until at) to the account to, at a safe point (safe) with nothing in its prompt
    (draft), its process ended by SIGTERM (stop); one whose prompt holds text, or cannot be read, waits, and the human
    gets one pop-up per cap naming its pane (notice; drafted keeps its reset once it went). A lead's pending entry
    lists, as known, each conversation with a transcript under to's projects/ before the move (inventory); one whose
    list cannot be read waits. A lead resumes as cos revive --auto resumes one (revive.reopen), which closes its old
    pane only when it is a husk (effects.husk true), as cos revive does; any other pane Rex still has once it ended, or
    one Rex cannot read, stays as it is, and the human gets one pop-up naming it, by Rex's own read of its block once
    the resume ran, whether it failed or not (still open, a husk its placement did not close included, or Rex cannot
    read it), never by an earlier one. A resume rex-agents refused while a pane it lists runs the lead, which
    revive.reopen reads as live, counts only once lead_pane finds the lead's new pane, never the one it left, whose
    label outlives it: else it failed, said so with the pop-up, and stays pending, so a later pass that finds its pane
    takes it on. Its pane after is never the one it left (lead_pane). It is recorded pending just before its resume
    launches, so a pass that dies after the launch leaves it to the next, then again with what its pane shows within
    restart.START_S. False when it failed after the signal went."""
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
    if dialog(s["pane"]) == "usage-cap":  # it shows no prompt until answered; the idle window then starts over
        why = press(s["pane"], "usage-cap", "stop", lambda: stoppable(s, start))
        capture = None  # the last read after the Esc, "" while Rex captures nothing

        def closed():  # answered only by a capture that reads and ends with no usage-cap menu
            nonlocal capture
            capture = restart.vt(s["pane"])
            return bool(capture) and dialog(s["pane"], capture) != "usage-cap"
        if not why and not restart.until(closed, restart.START_S):
            why = ("its usage-cap dialog still shows" if capture else "its pane cannot be read") + \
                f" {restart.START_S} s after its Esc; no further key"
        say("waits: " + (why or "answered its usage-cap dialog with Esc (stop and wait)"))
        return True
    stuck = f"cos failover: {s['name']} hit {src}'s usage cap, resets {when(at)}, and cos stopped it to move it to {dst}"
    if s["kind"] == "asker":
        return swap(s, at, uuid, to, moved, save, say, stuck)
    try:
        there = inventory(to, s["sid"]) if s["kind"] == "lead" else []
    except OSError as exc:
        say(f"waits: cos cannot list the conversations on {dst}, which no copy of it may take for its own: {exc}")
        return True
    p = {"kind": s["kind"], "name": s["name"], "ledger": s["ledger"], "task": None, "pane": None, "pid": None,
         "start": None, "src": s["account"], "to": to, "at": at, "uuid": uuid, "n": None, "opened": False,
         "expect": False, "refiled": False, "reached": False, "told": False, "lead": None, "owner": None, "same": None,
         "conv": None, "pr": None, "known": there, "session": None, "old": s["pane"]["block"]}
    wait = safe(s)
    if wait:
        say(f"waits: {wait}")
        return True
    held = draft(s)
    if held:
        notice(s, at, held, f"send or clear what its prompt holds, in its pane {s['pane']['block']}", drafted, False)
        return True
    # Both read again: its prompt first, then its process, conversation and idle, just before its SIGTERM.
    stop_it = lambda: stop(s, start, lambda: safe(s), [uuid, at, s["account"]], moved, save, say, stuck,
                           lambda: draft(s))
    if s["kind"] == "chief":
        return reopen(s, stop_it, text, p, pending, save, say, stuck)
    stopped = stop_it()
    if stopped is not None:
        return stopped
    failed = copy(s["transcript"], to)
    if failed:
        popup(f"{stuck}, but {failed}. By hand: {by_hand}")
        say(f"failed: {failed}")
        return False
    # Rex closes a lead's pane with its process. cos closes only a husk it leaves; any other pane is the human's.
    restart.until(lambda: exited(s), restart.EXIT_S)
    husk = s["pane"] if effects.husk(s["pane"]) else None
    notes = []
    p.update(ledger=ledger, task=t["id"], lead=t.get("lead"), owner=owner)
    landed(s["sid"], p, pending, save)
    resumed = revive.reopen(ledger, t, husk, text, notes.append, config)
    live = resumed and notes[-1:] != ["resumed"]  # refused while a pane rex-agents lists runs it: maybe its old one
    if live and not lead_pane(s["sid"], t, p):
        resumed, notes[-1:] = False, [f"rex-agents refused it, and cos could not verify the pane it resumed in on "
                                      f"{dst}"]
    try:  # what the human is told of the pane it left: Rex's own read of its block once the resume ran
        why = None if inspect(p["old"]) is None else f"its old pane {p['old']} is still open"
    except leadpane.Error as exc:
        why = f"Rex cannot read whether its old pane {p['old']} is still open ({exc})"
    tail = "" if husk else ", and cos closes no pane but a husk"  # a husk the resume's placement did not close
    left = f" {why[0].upper()}{why[1:]}{tail}: look at it." if why else ""
    if not resumed:
        # It may have launched all the same (a reply lost to a timeout): it stays pending, so a later pass that finds
        # its pane takes it on, and one still pending PENDING_S after is let go with a pop-up.
        popup(f"{stuck}, but its resume failed: {notes[-1] if notes else 'no reason given'}.{left} By hand: {by_hand}")
        say(f"failed: {'; '.join(notes)}; it stays pending, so a later pass reads its pane if it came up")
        return False
    if left:
        popup(f"{stuck}; its resume: {notes[-1] if notes else 'done'}.{left}")
        say(f"{why}{tail}")
    if live or lead_pane(s["sid"], t, p):
        restart.until(lambda: shows(s["sid"], p, "dialog", "running"), restart.START_S)
    return landed(s["sid"], p, pending, save)


def swap(s, at, uuid, to, moved, save, say, stuck):
    """The capped asker s stops and a fresh one opens on the account to beside its chief (asker.open_pane): its
    conversation holds only dialogs, so it is neither copied nor asked about. Its status can stay shell for good (its
    `cos asker --wait` runs in the background), so no idle window: SIGTERM (stop), only while its registry reads idle or
    shell (no turn, no hook and no dialog mid-way) and, checked again just before, asker.json still records the asker
    cos found (its pid, start and conversation, as discovery read them). Its chief, on any harness, is found as cos
    revive --auto finds it (revive.chief_panes). Moved once asker.json records a fresh asker on to whose Claude Code
    registers its pid there with the conversation asker.json records. False when it failed after the signal."""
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

    def gone():  # why the asker cos found is not the one asker.json records, else None
        now_rec = asker.recorded(s["ledger"]) or {}
        if now_rec.get("conv") != s["sid"] or not any((p["pid"], p["start"]) == (s["pid"], s["start"])
                                                      for p in now_rec.get("procs", [])):
            return f"asker.json no longer records the asker cos found, pid {s['pid']}"
        return None
    cwd = rec.get("cwd") or chief.get("cwd") or str(Path.home())
    by_hand = f"cd {shlex.quote(cwd)} && {shlex.join(asker.command(s['ledger'], config))}"
    why = gone()
    if why:
        say(f"waits: {why}")
        return True
    stopped = stop(s, s["start"], gone, [uuid, at, s["account"]], moved, save, say, stuck)
    if stopped is not None:
        return stopped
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


def reopen(s, stop_it, text, p, pending, save, say, stuck):
    """The capped chief s moves to p["to"], under its ledger's chief.reopen.lock (restart.reopening), at a safe point:
    its process ended (stop_it, its stop), its transcript copied, it is pending (p, its pane None), then cos chief
    resumes it there as the command of a Rex session of its own (revive.open_chief, as cos revive --auto reopens a
    chief), so nothing is typed into any pane; its pane is the one cos chief records in chief.json in that session
    (chief_pane). False when it failed after the signal went: a pop-up names the line to run by hand."""
    try:
        rec = json.loads((Path(s["ledger"]) / "chief.json").read_text())
    except (OSError, ValueError):
        rec = None
    rec = rec if isinstance(rec, dict) else {}
    line = revive.chief_line(s["ledger"], rec, s["sid"], text, "" if p["to"] == "default" else p["to"])
    with restart.reopening(s["ledger"]) as mine:
        if not mine:
            say("waits: another pass is reopening it")
            return True
        stopped = stop_it()
        if stopped is not None:
            return stopped
        failed = copy(s["transcript"], p["to"])
        if failed:
            popup(f"{stuck}, but {failed}. By hand: {line}")
            say(f"failed: {failed}")
            return False
        landed(s["sid"], p, pending, save)
        try:
            made = revive.open_chief(s["ledger"], rec, line)
        except leadpane.Error as exc:
            popup(f"{stuck}, but Rex did not open a session for it ({exc}). By hand: {line}")
            say(f"failed: Rex did not open a session for it: {exc}; it stays pending, so a later pass reads its pane if "
                "it came up")
            return False
        p["session"] = (made or {}).get("session_id")
        landed(s["sid"], p, pending, save)  # the session its pane is read in, saved before the wait below
        if not restart.until(lambda: chief_pane(s["sid"], p) and shows(s["sid"], p, "dialog", "running"),
                             restart.START_S):
            popup(f"{stuck}, but cos chief did not bring it back in {restart.START_S} s. By hand: {line}")
            say(f"failed: cos chief did not bring it back in {restart.START_S} s; it stays pending, so a later pass "
                "reads its pane again")
            return False
    return landed(s["sid"], p, pending, save)


def chief_pane(sid, p):
    """p's pane, the chief sid's, set here once: the pane of the one live process (by pid and start) its ledger's
    chief.json records, while that names sid, in the Rex session cos reopened it in (p["session"], as Rex's reply to the
    launch names it, its blocks read in one inspection of it, which decides nothing while its windows, their layers or
    their blocks are no lists of objects or a block has no id), as cos chief records itself before it becomes Claude
    Code, once that process is on p["to"] and Claude Code there registers it with sid, with that process pinned (p's pid
    and start), so landing reads its screen only while that process is in front, and its first screen only after its
    registry named the conversation moved; None until then, so a chief started meanwhile on another account or in
    another Rex session, one that runs another conversation, or one of two live in that session (one joined there, say),
    is never read as the one cos reopened. Each recorded process is read three ways (identities.recorded_proc): one ps
    reads gone drops out, whatever start chief.json records; one ps cannot read, or one ps reads running that chief.json
    records with no start (cos chief records "" when its own ps fails), may run as the one recorded, so it counts as one
    there: none is adopted beside it, nor it, until ps reads it against a recorded start, the one proof of its
    identity."""
    if p["start"] or not p["session"]:
        return p["pane"]
    try:
        rec = json.loads((Path(p["ledger"]) / "chief.json").read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(rec, dict) or rec.get("conv") != sid:
        return None
    try:
        there = inspect(p["session"]) or {}  # read once: a process recorded in a block outside it never counts
    except leadpane.Error:
        return None
    try:
        blocks = {b["block_id"] for w in objects(there, "windows") for layer in objects(w, "layers")
                  for b in objects(layer, "blocks")}
    except (KeyError, TypeError):
        return None
    if not all(isinstance(b, str) and b for b in blocks):
        return None
    mine = []  # each process recorded there that may run, and whether ps proves it the one recorded
    for x in rec.get("procs") or []:
        if isinstance(x, dict) and x.get("pane") in blocks:
            seen = identities.recorded_proc(x.get("pid"), str(x.get("start") or ""))
            if seen != "gone":
                mine.append((x, seen == "same"))
    if len(mine) != 1 or not mine[0][1]:  # the one process in that session that may run, ps reading it as recorded
        return None
    x = mine[0][0]
    reg = restart.registry(x["pid"], str(home(p["to"]))) or {}
    if account_of(x.get("config")) == p["to"] and reg.get("sessionId") == sid:  # and only then the chief moved there
        p["pane"] = {"session": p["session"], "block": x["pane"]}
        p["pid"], p["start"] = x["pid"], str(x["start"])  # pinned: landing accepts no other in front
    return p["pane"]


def objects(x, key):
    """x[key], a list of objects in Rex's JSON object x; else TypeError (KeyError when x has no key)."""
    got = x[key]
    if not isinstance(got, list) or not all(isinstance(i, dict) for i in got):
        raise TypeError(f"{key}: no list of objects")
    return got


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
    send (waits), and each failover: line its ledger does not hold yet (said), none while its events cannot be read."""
    for p in pending.values():
        say = lambda msg, name=p["name"]: print(f"{name}: {msg}")
        choice, open_ = decided(p["ledger"], p["n"]) if p["n"] else (None, True)
        if choice == "copy":
            say(("waits for the human to copy it" if p["told"] else "would pop up the human to copy it") + f" in its "
                f"pane (ask #{p['n']}), and would move it to {short(p['to'])} once it runs there")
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
        known = said(x)
        if known is None:
            print(f"cos failover: the events of {Path(x['ledger']).name} cannot be read, so the failover: line on "
                  f"{x['task']} would wait for the next pass")
        elif not known:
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
        drafted = recs["drafted"] = {sid: r for sid, r in (recs.get("drafted") or {}).items() if r > t}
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
            elif s["kind"] != "asker" and (why := plan(s["transcript"], to)[1]):  # before its stop, and by copy()
                notice(s, at, why, "set that file aside or put what that link names in its place, to keep it, or "
                       "bring its transcript back", clashed, dry)
            else:
                failed += not move(s, at, uuid, to, moved, pending, save, dry, drafted)
        if dry:
            preview(pending, rebinds, answers, notices)
        else:
            if found is not None:  # what reads a pane waits for rex-agents
                failed += settle(pending, rebinds, answers, notices, save)
                follow(rebinds, pending, save)
            tend(pending, caps, answers, notices, save)
    return 1 if found is None or failed and argv != ["--auto"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
