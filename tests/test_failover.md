`tests/test_failover.py`: `cos failover` (`cos/bin/failover.py`) with HOME a temp dir holding the default account (`~/.claude`, `~/.claude.json`),
`~/.claude-work` (with `.claude.json`) and `~/.claude-old` (without, so no account),
Claude Code's registry entries and transcripts written there,
a model of each session's Rex pane (its prompt, each key, text and signal that reached it, and what Rex shows once it exits: a lead's pane closed, a chief's shell),
the ledger boards,
the resume guard,
the human's pop-up and the clock patched,
ps giving each process's start,
a test's later start for a pid another process took or for one behind a shell,
and nothing for any other pid,
and `rex-agents`,
`ledger`,
`rex` and `claude` stubs on PATH that log their arguments and whether `CLAUDE_CONFIG_DIR` was in their environment,
so nothing real runs.
`tests/failover/` holds the real records Claude Code 2.1.334 wrote against a local mock API (the scratch capture of `feat/account-failover`): `cap.jsonl`,
`rate.jsonl` and `overloaded.jsonl`,
each error record verbatim,
and each `*.transcript.jsonl`,
its whole transcript without the attachment and request-shape records.
It also holds the dialogs Claude Code drew in a pane, verbatim from the 2026-12-05 capture: `usage-cap-dialog.2026-12-05.txt`, `copy-dialog.2026-12-05.txt` and `copy-confirm.2026-12-05.txt`, whose capture lost its cursor;
the pane model draws a dialog as its capture shows it, with `❯` and a space on its cursor row at the dialog's indent, moves that row on Down and Up, and records each row Enter picks;
on the usage-cap dialog a typed digit picks the row it numbers at once,
wherever the cursor is,
and one that numbers no row does nothing,
as Claude Code 2.1.337's numbered pickers took digits in a probe pane,
and Esc is the dialog's cancel,
as 2.1.337's bundle binds it,
which closes it as `Stop and wait` does and picks no row;
when the test says so, it draws other lines above the dialog (an earlier menu) or its heading wrapped.
It also holds the whole screens Claude Code 2.1.337 drew in a probe pane resumed on a transcript another account owns, verbatim, each dialog indented 2 columns (a row off its cursor 4) above its footer.
They are the copy dialog on `Exit Claude Code` (`copy-dialog.probe-2.1.337.txt`) and on its Copy row (`copy-dialog-on-copy.probe-2.1.337.txt`), then its confirmation just opened, with no cursor row (`copy-confirm-unarmed.probe-2.1.337.txt`), and armed on `Go Back` (`copy-confirm.probe-2.1.337.txt`).
It draws the copy dialog and its confirmation from the probe's screens, as Claude Code 2.1.337 opens them: the copy dialog on `Exit Claude Code`, the confirmation on `Go Back` with no `❯` for its first 0.5 s (longer when the test says so).
While either shows, the process's registry entry is the probe's, `registry-dialog.probe-2.1.337.json` (status `waiting`, waiting for `dialog open`), with its pid and the conversation it resumed.
When the test says so, every Rex read of a pane fails (a lead's pane Rex closed with its process reads so too), `rex-agents` lists a resumed lead's pane only from a later pass, and its reply to a resume is lost to a timeout though the lead launched.
A successful `rex-agents resume` brings the lead back in a new pane on the account it names, with the same conversation, the copied transcript and its registry entry there, on a dialog when the test says so.
`os.kill` takes only SIGTERM, and only to a modelled Claude Code that runs, which takes it as an exit whatever its screen shows: its registry entry goes and its pane closes (a lead's) or shows its shell (a chief's), unless the test has it outlive the signal; any other signal or pid fails the test.
`leadpane.rex` takes only `rex new`,
which records its arguments and opens `session:new`,
a Rex session that runs the chief's reopen line,
and `rex session inspect <block or session>`,
which gives the Rex session of the pane that block is,
or that session,
with the block of each pane here it holds,
and finds none for a pane Rex closed.
There `cos chief` brings the chief back as a new Claude Code in a new pane of that session on the account the line names, with the copied transcript, and records that process and pane in `chief.json`.
When the test says so, the chief comes back on a dialog, `cos chief` records nothing and brings nothing back, or Rex refuses to open the session.
Enter on `Copy to <account> and continue` opens the confirmation, and Enter on `Continue` runs the session there as a new conversation, each copy's its own, whose transcript is a copy of the old one;
Enter on `Exit Claude Code` ends it;
a row cos must never pick (`Change login`, `Add funds`) is only recorded.
The human copies a session by hand in its pane: the cursor on the Copy row and Enter, then on `Continue` and Enter.
A `/resume` of another task's conversation in that process writes that conversation's transcript under its account, one user turn, as Claude Code's `/resume` needs one, and its registry then names it.
Restate's PR state lists the subscribers a test gives each PR, and each `ingress.send` is recorded.
`ledger ask` prints the item it filed, #41 for the first and one more for each after it, and a stub call whose arguments hold the test's `STUB_FAIL` fails.
Enter on `Go Back` in the confirmation shows the copy dialog again, its cursor on `Exit Claude Code`.
As Claude Code 2.1.337 took keys in a probe pane, Esc on the copy dialog ends it from any row, Esc on the confirmation, armed or not, shows the copy dialog again on `Exit Claude Code`, and a character typed on either confirms nothing and puts the cursor back on the row the dialog opens on.
Classify: the real cap record is a cap with its `rate_limit_info.resetsAt`;
the real per-minute 429 is `rate` and the real 529 `overloaded`;
the reset is `rate_limit_info`'s, not `quotaLimits`', and the text is never read (other words on a cap, and the cap's words on a 429);
a normal reply, a metadata record and no record are none.
The transcript scan: each real transcript reads as its error past the metadata records after it; a later normal reply clears the cap; no transcript, a missing file or an unreadable line is none.
Dialogs: each capture reads as its dialog.
So do the probe's copy dialogs above their `Enter to confirm · Esc to exit` footer, and its confirmation with no cursor row while unarmed, as the 2026-12-05 one.
Leads: a capped idle lead gets SIGTERM and no key, its transcript is copied to the next account under the same project directory, and it is resumed with `rex-agents resume --name <lead> --task <text> --env CLAUDE_CONFIG_DIR=<dir>` in its ledger, the text naming the cap and the account;
then `ledger set <task> --if lead=<its lead> --if owner=<its owner> account=<dir>` and a `failover:` line on its task, with the cap and the move in `failover.json` (the cap's uuid, its reset and the account it hit), and no rebind, since its task names that conversation already;
a move to the default account passes `--env CLAUDE_CONFIG_DIR=` and runs `rex-agents` with no `CLAUDE_CONFIG_DIR` in its environment, though the caller has one, and records `account=default`;
the copy leaves the original byte-identical, takes the directory of the same name beside it, and keeps the original's private mode;
a file of that name beside the transcript, not a directory, is never copied, and the lead moves;
a transcript archived as the lead exits, with an earlier copy of its first bytes there, gets no resume: the pass fails, saying it is not a regular file, the earlier copy stays as it was, and the human gets one pop-up saying so;
a copy over a file there that holds what the original lacks, one in the directory beside its transcript, gets no signal and no resume, leaves that file as it was, and pops up the human once per cap naming both files, the pass saying it waits;
once that file is set aside it moves, overwriting the earlier copy of its transcript there, which held the original's first bytes;
a file written there while it exits, after that check, is not overwritten either: the pass fails, naming both, with no resume and one pop-up;
a turn another writer appends there while cos copies the transcript, to a file in that directory that held the original's first bytes, is kept: the copy stops, the pass fails naming that file as changed since cos compared it, with no resume and one pop-up;
a directory beside the transcript that is a link to another one gets no signal and no resume, leaves the file there it would have overwritten as it was, and pops up the human naming the link, the pass saying it waits;
a busy lead gets no signal and no record, and moves at a later pass once idle;
a lead idle under restart-stale's 120 s waits, and moves once idle that long;
a lead whose registry says idle but not since when waits;
a draft in its prompt, or `continue`, as Claude Code may leave it once its usage-cap dialog closes, holds back its SIGTERM, nothing is typed, and the human gets one pop-up per cap naming its pane;
once its prompt is empty it moves;
what a draft says shows in no line of the pass and in no pop-up, one found before its move is saved or once it is, and the pop-up names its pane and what to do there;
a lead whose footer holds a numbered status line (`1. Review queue · idle`), no menu, reads as an empty prompt and moves;
a lead whose footer holds a usage menu drawn indented, its heading wrapped and no cursor row, gets no signal, cos saying it cannot read its prompt;
a prompt Rex cannot capture holds back its SIGTERM the same way, and so does a draft typed while cos saves its move, the pass saying no SIGTERM went;
the real 429 and 529 move nothing and record no cap;
a lead the resume guard refuses (a merged PR) gets no signal, and the pass prints why;
a lead whose pane shows the usage-cap dialog gets Esc alone, no digit and no Enter, which closes it with no row picked, and the pass says it answered it;
it then waits out restart-stale's 120 s from that answer, and the pass after moves it;
with the cursor on 2 or 3 it gets Esc alone just the same, so nothing picks `Add funds`;
so does one whose cursor the human moves to 3 after a screen read and before the next process check;
one whose dialog still shows 30 s after its Esc (a frame Claude Code does not redraw) gets no further key, no signal and no resume, and the pass says so;
one whose pane Rex cannot capture after its Esc is not said to have answered it: the pass says its pane cannot be read, and it gets no further key and no resume;
with its process registered as waiting for a permission prompt behind that frame, or with another conversation (a `/resume` as cos reads its pane), it gets no key, and the pass names that registration;
a lead whose process registers another conversation while cos saves its move in `failover.json` gets no signal, no resume and no move recorded, the pass saying no SIGTERM went and naming that conversation;
a lead whose process turns to a busy conversation while cos reads its prompt the last time gets no signal and no end mark, and nothing goes to Restate: cos reads its prompt first, then its process, conversation and idle;
with an earlier usage menu drawn above a copy dialog whose cursor is on `Change login`, it gets no key and no signal, since no prompt cos can read shows, so nothing picks `Change login`, and no answer is reported;
with an earlier menu, its cursor on 1, above a usage-cap dialog whose heading wrapped and whose cursor is on 3, it gets no key and no signal, so nothing picks `Add funds`;
a copy dialog at the screen's end reads as its name, and as none with a second `❯` row, a line after its rows, a row missing or its heading cut short;
a lead left on the capped account whose transcript ends with the cap record another moved for, a fork that shares it, moves once idle;
so does one beside a receipt in `failover.json` that names no account (`[uuid, reset]`, as cos wrote it before it kept the account), which holds back its own session alone;
three capped at once, each with its own cap record, one busy, each move once to the same account across two passes, while the two moved first read their copied cap and it counts for neither account;
with every account capped, one pop-up names the earliest reset, its account and the 2 sessions waiting, nothing moves, and the next pass pops up nothing;
a moved session's copied cap is known by its record's uuid, so a fresh cap on its new account with the same reset still marks that account capped and pops up the every-account line;
a copied branch that hits a fresh cap of its own, under another uuid, before its move is confirmed is moved, and the pass after marks its new account capped too;
once a cap's reset passes it is dropped and that account takes a capped session again, while the session that was capped there stays;
a lead whose next account holds a directory under `projects/` cos cannot list (entered by name, never listed, where an earlier copy would go unseen) gets no signal and no resume,
the pass saying it cannot list the conversations there,
naming that directory,
and it moves once that directory can be listed;
a lead that outlives its SIGTERM for 30 s pops up the human once, the pass saying so, nothing resumes, and the next pass sends it nothing;
a SIGTERM's end shows by ps reading its pid gone (its registry entry left, Rex closing its pane), or, ps unread, by its registry entry gone and Rex closing its pane together, and each of those two leads moves on that pass with its end mark;
three more, ps unread once signalled, are not moved: one whose registry entry goes while its pane stays open with no shell, one whose pane Rex closes while its registry entry stays, and one whose registry entry goes while its process runs on in its pane;
each gets no end mark, no copy, no resume, one pop-up naming it, the pass saying nothing shows it exited, its cap kept in `failover.json` and nothing pending there, `--dry-run` then predicts no move for the one still running, and the next pass sends it nothing;
ps reading a lead's process after its SIGTERM outweighs every other sign: one whose next turn starts with a draft in its prompt while one listing misses its pane,
one whose registry entry goes,
and one ps reads nothing for whose pane one listing misses while Rex still has it,
each outliving the signal,
get no end mark,
no pane closed,
and no resume,
a pop-up each,
the pass saying nothing shows it exited;
a lead whose registry entry cos can no longer look up once its SIGTERM went,
ps unread and its pane closed by Rex,
is not moved: neither one whose sessions directory turns unsearchable nor one whose entry turns into a link to itself,
which `Path.exists()` would read as no file,
gets an end mark,
a copy or a resume,
and each gets a pop-up,
the pass saying nothing shows it exited;
a lead whose registry entry goes and whose pane shows its shell once signalled,
ps unread,
while ps reads it again with its start unchanged as Rex reads that pane,
gets no end mark,
no copy,
no pane closed and no resume,
one pop-up naming it,
the pass saying ps reads it running,
its cap kept and nothing pending;
an end whose last read,
Rex's look for a lead's closed pane,
ps unread and its registry entry gone,
answers 40 s after its SIGTERM,
shows nothing: no end mark,
no pane closed,
no resume,
the pass saying nothing shows it exited,
and ps,
read in that window,
is given only the time left of it,
with no `rex-agents` listing read;
with ps unread once signalled, Rex closing its pane and its registry entry gone, a last ps read that would answer 45 s later is given the 30 s left and times out at the window's end: no end mark, no copy, no pane closed, no resume, one pop-up, the pass saying nothing shows it exited;
with ps unread once signalled and its registry entry gone,
a lead whose block Rex closed while a lagging listing still names it,
and a chief whose block Rex closed,
each move on that pass with its end mark,
since Rex itself finds that block no more,
while a lead whose block Rex fails to read gets no end mark and no resume,
one pop-up naming it,
the pass saying nothing shows it exited;
with ps unread once signalled and its registry entry gone,
two leads still running in their listed blocks,
one whose block Rex answers with a not-found naming another target and one whose block Rex answers with JSON `null`,
get no end mark,
no copy and no resume,
one pop-up each,
the pass saying nothing shows each exited;
a pid alive after its SIGTERM under another start time (reused) reads as exited, and a lead whose start ps cannot read gets no signal;
a lead its SIGTERM ended tells its PRs nothing, as after an unclean exit, whether its resume succeeds or fails: no `PR.session` goes, though each lists it as an active subscriber, so a wake it holds waits for its resume, and its end mark is written all the same;
a transcript copy that fails (no space left) pops up the error and the line to resume it, and the pass moves the next lead;
when the resume fails, the pop-up's by-hand line, run, makes the same `rex-agents` call the failed resume made: argv, ledger, no `CLAUDE_CONFIG_DIR`, and its task's owner as `CLAUDE_CODE_SESSION_ID`;
a lead whose process exited but whose pane Rex left open with no shell,
and one whose block another process,
unlisted,
then runs with a draft,
keep their panes: no `rex block close`,
nothing reaches that process,
each is resumed as one with no pane,
and each gets a pop-up naming its old pane,
the pass saying it stays open;
a lead whose pane Rex leaves a husk, a bare shell with no agent status records, gets `rex block close` on that pane, as `cos revive` closes one, and is resumed and said moved with no pop-up;
the old pane a lead's pass line and pop-up name is the one Rex's own read of its block finds: a husk that a program takes right after a read saw it as one is said still open and not closed,
one Rex fails to read is said unreadable with Rex's error,
and one Rex closed is named nowhere though a lagging listing still names it,
each lead resumed;
a lead whose pane Rex keeps with no shell,
whose resume rex-agents refuses beside that pane's label and reads as live by that pane,
fails,
the pass and one pop-up saying cos could not verify the pane it resumed in,
the pop-up naming that pane still open,
its pending entry keeping that block and no pane;
a Claude Code that then runs the conversation moved, idle, on the account it moved to, in that block gets nothing typed, no `account=` and no move, and once the human closes it and resumes the lead in a pane of its own, the next pass moves it there;
a lead Rex leaves with no shell, whose old pane Rex closes during its resume's placement, is moved with no pop-up and no line about that pane, while a husk whose placement fails before closing it pops up the failure naming that pane still open, with no `rex block close`;
a resume whose reply is lost,
which `rex-agents` then reads as live in its new pane,
fails when the next listing fails that pass,
since cos finds no new pane: exit 1,
one pop-up saying its resume failed as cos could not verify the pane it resumed in,
naming no block,
no moved line,
the lead pending,
and the next pass moves it;
a resume `rex-agents` refuses while its listing still names the pane the lead left, which Rex closed, beside a running worker with the lead's label and owner, fails: exit 1, one pop-up with the line to resume it by hand, no pane in its pending entry, and nothing sent to that worker;
two leads whose resumed panes `rex-agents` lists only late,
each beside an unrelated worker with its label and owner idle on the next account in a conversation there before the move,
one of those workers' registry unreadable on the first pass,
are neither moved nor left alone on two passes,
each pass saying cos found no pane where it runs: no `account=`,
no key,
and no pane in their pending entries;
once `rex-agents` lists the panes they resumed in, the next pass moves both, `account=` on each task;
a pending lead whose entry an earlier cos wrote with no `old`,
beside a second pending lead,
gets one line on each pass saying cos takes no step on it once both panes are listed: the second moves,
and the first gets no key,
no `account=` and no change to its entry,
until,
a day after its resume,
the pop-up naming it lets it go;
`--dry-run` prints the move and signals, types, runs and writes nothing;
`--dry-run` reads `failover.json`: a session it records as moved for this cap prints no move, an account it records as capped turns the move into the every-account pop-up line, and the file stays as it was with no lock beside it;
bad usage is refused.
Chiefs: each `chief.json` records `session` null, as `cos chief` does under Rex, which sets `REX_BLOCK` but not `REX_SESSION`, so the pane is reached by its block alone.
A capped chief from `chief.json` gets SIGTERM and no key, its transcript is copied, and it comes back in a Rex session of its own through `revive.open_chief`, as `cos revive --auto` reopens one.
That session is `rex new <ledger's name> --interactive --keep-open -c <cwd> --json -- env COS_CHIEF_REVIVE=1 zsh -c <line>`, its line `cd <cwd> && env CLAUDE_CONFIG_DIR=<dir> COS_CHIEF_PROMPT=<text> LEDGER_DIR=<ledger> cos chief --resume <id>`, the text naming the cap;
nothing is typed in its old pane or its new one, its new Claude Code runs on the next account, and there is no `rex-agents` and no pop-up;
a chief that comes back on its usage-cap dialog, its cursor on `Add funds`, gets no key there and is not moved, the pass saying its pane shows that dialog;
a chief's reopen line passes its recorded flags (`--model`, an inline `--settings`, `--permission-mode`) and drops `--session-id`, `--resume` and `--continue`, which name its conversation;
a chief on its usage-cap dialog gets Esc alone, and moves once idle 120 s after it;
a chief whose new Claude Code's footer is restart's, its status line and then its mode, each indented as Claude Code draws them, moves;
a chief whose new Claude Code's footer holds a numbered status line (`1. Review queue · idle`), no menu, moves;
one whose footer holds that usage menu, or one numbered line above a menu's footer (`Enter to confirm · Esc to cancel`), is not moved, its registry idle all the same;
a chief whose new pane has another Claude Code in front than the live process `chief.json` records there, which Claude Code registers with the chief's conversation, is not moved: that pane is left alone, with one pop-up;
a reopened chief whose process `chief.json` records registers another conversation is not moved and its pane is not read, and once it registers the conversation moved the next pass moves it;
a chief with a draft in its prompt gets no signal and no Rex session, and the human one pop-up naming its pane, and once its prompt is empty it moves;
a chief whose pane has another program in front gets no key on its usage-cap dialog, and the pass says its pane's foreground is not its Claude Code;
a chief whose process registers another conversation while cos saves its move in `failover.json` gets no signal, no Rex session and no move recorded, the pass saying no SIGTERM went and naming that conversation;
one conversation in two chief panes whose second, joined on `~/.claude-work`, is not capped there gets no signal or key in either and no Rex session, and its transcript there stays as it was;
once the human closes the second pane on the pop-up naming both, a transcript there that holds a turn the original lacks still gets no signal and no Rex session and stays as it was, and the pass says so and pops up the human naming both files;
a chief found through its ledger and through a link to it runs in one pane and moves;
one conversation in two chief panes (a second process joined to it in `chief.json`) gets no signal or key in either and no Rex session, the pass says it waits on its two panes, and the human one pop-up naming both, not repeated on the next pass;
a chief on Remote Control moves in one Rex session over two passes, and nothing pops up: its link comes back by itself;
a chief whose `cos chief` records nothing and brings nothing back fails the pass, pops up the human once with the line to run by hand, `cos chief --resume <id>` in it, and stays pending;
a chief Rex opens no session for fails the pass, pops up the human once with Rex's error and the exact line, `CLAUDE_CONFIG_DIR=<dir>` and `cos chief --resume <id>` in it, and stays pending;
a chief whose transcript copy fails after its SIGTERM opens no Rex session, its pane left on its shell, and pops up the human once with the error and the line to reopen it;
its conversation is marked as a clean exit marks it (`revive.end_mark` holds `failover`), so `cos revive --auto` does not reopen it on the capped account;
a chief another pass is reopening (its ledger's `chief.reopen.lock` held) gets no signal, no end mark, no pop-up and no record of a move, and the next pass opens its Rex session;
a chief moving to the default account gets `env -u CLAUDE_CONFIG_DIR` instead;
a chief whose `chief.json` records no cwd gets its Rex session opened in home and `cd <home>`, not a quoted `~`.
Copy: each session comes back on its new account to the account-copy dialog, its registry entry already there.
The pane model draws each probe screen byte for byte: the copy dialog on `Exit Claude Code` and on its Copy row, the confirmation just opened and then armed on `Go Back`, and after `Go Back` the copy dialog on `Exit Claude Code` again, which Claude Code's capture after it is too.
The pane model takes keys as Claude Code did: a digit on the copy dialog's Copy row puts the cursor back on `Exit Claude Code`,
Esc on the unarmed and then the armed confirmation shows the copy dialog again,
`x` on the confirmation's `Continue` puts it back on `Go Back`,
and Esc on the copy dialog's Copy row ends Claude Code with its registry entry gone and nothing copied.
A lead on it is not moved: the pass files `ledger ask - <text> --to human --as failover --json --key failover-copy:<the hash of its id, both accounts and its cap's uuid> --option wait:... --option copy:...`,
the text naming it,
its task,
both accounts,
the reset,
that copying shares the files Claude read,
and that cos copies nothing but pops the human up with each one's pane and the keys to press there,
never saying moved,
nor does the pop-up about the asker,
says it waits on that ask,
and records the ask's number;
a pass with no decision sends no key and files no second ask;
once the human approves with `copy` (a decision and its answer in `events.jsonl`, as `ledger decide` writes them), the next pass says the human chose to copy it and sends no key;
once the human copies it in its pane, the pass after sends no key either, says moved, sets `account=` and writes the `failover:` line, answering nothing, since the decision closed the ask, with two pop-ups in all, the asker's and the one to copy it;
its copy is a new conversation whose transcript still ends with the cap it left, which counts for no account on the pass after.
On the human's copy of a lead whose task has a PR, the pass pops the human up once, naming the lead, its task and PR, its pane and the rows to pick there (`Copy to ... and continue`, then `Continue`), says cos presses no key for a copy, and does not move it;
with its confirmation opened by hand, the next pass says it waits for the human to copy it in its pane;
once the human picks `Continue` it is moved, with no key and no second pop-up.
A pop-up to copy that fails is tried again on the next pass, as the failing pass says, and the pass after pops up nothing more.
The pop-up to copy waits for the copy dialog of the conversation asked about: with a usage-cap menu over that dialog, the pass says its pane shows its usage-cap dialog, pops up no one, and leaves `told` false;
with another conversation's copy dialog after a `/resume` in that process, the pass says Claude Code registers its process as that conversation, not the one moved, so cos pops up no one yet;
once the conversation asked about is back on its copy dialog, the human gets one pop-up to copy it.
A usage-cap menu drawn over its copy dialog while cos reads the human's decision gets no pop-up either, the pass saying its pane no longer shows its copy dialog, and `told` stays false.
On copy,
the copy expectation is saved only once its process (guard) and then a fresh read of its pane show its copy dialog,
and the pop-up goes only once both read so again after that save: a usage-cap menu drawn by the time the guard reads saves no expectation,
and another process taking its pane during the save gets no pop-up.
The pop-up names the PR the ask named, though its task names another by the human's decision.
On a `wait` with its cursor on the Copy row,
the pass sends Esc alone,
which ends Claude Code,
says it closed and resumes on `default` at its reset,
and sets `held_until=<reset>` and `account=default` on its task while it still has the lead and owner it had at its move (`--if lead=lead-1 --if owner=<owner>`);
a wait on a task given to another lead since its move sends Esc alone, sets nothing, and says it holds nothing.
Two leads on the dialog in one pass share one ask, keyed by the hash of both ids, accounts and caps, that names each with its task and the one's PR, and both move once the human copies each in its pane.
With no asker recorded, the ask pops up the human naming the ledger and the ask number; an asker running on `~/.claude-work` pops up no one, and one on the capped default account does.
A lead the human copied in its own pane runs there with no dialog: it is moved with no key, its ask, still open, is answered that it runs there, and its branch, ending with the cap it copied, marks no account capped and pops up no one.
A pane whose Claude Code another replaced after the ask, with another start and conversation, gets no key and no second ask: the pass says it is left alone, the human gets one pop-up naming it, its ledger and its pane, it leaves `pending`, and the pass after pops up nothing.
With the human's wait read and a shell in front of the Claude Code asked about, which still runs behind it, the pass says another program is in front of it, and with ps unread that ps cannot read whether it still runs, with no key and no hold either way; once ps says it ended, the pass holds it.
One on the human's wait whose Claude Code exits, its pane closing, and whose pid another process takes and registers another conversation under is held all the same: a registry counts only while its pid is still the process asked about.
One on the human's wait, its confirmation opened by hand, whose pid runs another process from the first key on gets that first Esc alone, the pass saying its pane may run another process.
Another Claude Code at its prompt in the pane after the ask is not moved: the pass names its pid and says it is left alone, and its open ask is answered with that.
One whose process Claude Code on `~/.claude-work` does not register yet gets no ask, the pass saying so, and the pass after it registers files one; once that registration is gone again, the human's wait sends no key, the pass saying Claude Code registers no conversation for its process.
A pass that dies just after the resume launches leaves the lead pending, so the next pass asks the human about it.
A resume whose reply is lost leaves the lead pending, and the pass that first finds its pane asks the human about it.
A copy that runs under the id it was copied from and hits a cap of its own on `~/.claude-work` before its move resolves is not moved on to a third account, `~/.claude-zed`: its move there stays the pending one, and `~/.claude-work` reads capped.
A chief whose `cos chief` brings nothing back within 30 s fails the pass but stays pending, and once it comes back on the copy dialog a later pass asks the human about it.
Meanwhile a restart of that chief on the account it left, in a pane of another Rex session, which `chief.json` then records, is never read as its pane: once the chief cos reopened comes back on its copy dialog in the session `rex new` opened, a later pass asks the human about it there.
A chief reopened on its copy dialog,
its registry entry not written yet,
beside a second chief process that `chief.json` records joined in that same Rex session,
idle there with its conversation,
is not read through either pane: nothing is moved,
the pass fails,
saying `cos chief` did not bring it back,
and it stays pending with no pane.
Nor is one ps cannot read beside a second chief process `chief.json` records joined there, idle with its conversation: neither that pass nor the next says moved, and it stays pending with no pane.
Nor is one `chief.json` records with no start, as `cos chief` records one when its own ps fails, beside such a joined process, once ps reads it running: neither the pass while ps cannot read it nor the next says moved, no ask is filed, and it stays pending with no pane.
A chief reopened on its copy dialog whose Rex session's inspection lists no layers raises nothing on two passes and stays pending with no pane, while a lead moved in the same pass gets its ask, #41; once the inspection lists its blocks, the next pass asks the human about the chief, #42.
A joined chief on its copy dialog,
in a window the inspection lists well beside one that hides the chief cos reopened (its layers an object or a string, its blocks an object or a string, or a block id empty or null),
with a row `chief.json` records first with no start whose pid is gone,
gets no ask and no key on the human's wait: the chief stays pending with no pane,
and no pass says moved.
A process `chief.json` records with no start in the reopened chief's own block that ps reads gone holds nothing back: the reopened chief is adopted, its pid and start pinned, and the pass asks the human about its copy dialog.
A process `chief.json` also records, live, in a block outside the Rex session the chief was reopened in, whose block Rex fails to read, holds nothing back: the reopened chief is adopted in that session, its pane recorded pending, and the pass asks the human about its copy dialog.
An ask the driver answers, with no decision of the human's, sends no key and no hold: the pass says so and files #42; once that is closed so too, the pass asks no more and it stays pending.
One the human copies by hand in its pane after that is still moved, and leaves `pending`.
A closed ask's refile names only the sessions of that ask: with another lead on the copy dialog in the same pass, the refile, #42, names `lead-1` alone and the other lead gets an ask of its own, #43.
With two leads named in ask #41, one the human copies in its pane is moved and the answer it owes the ask is kept, unsent while the other waits on it, and `--dry-run` says the other waits on ask #41 and predicts no answer to it.
A cap record whose uuid is a number holds back its own session alone: of two leads asked about together, both copied, the other is moved, and it stays pending, the pass saying it runs its copy, whose transcript does not tell cos yet whether it is a copy.
A lead whose PR cannot be read gets no ask: the pass says so; once its PR reads, the next pass files the ask, naming the PR.
One whose task the chief gives, with another PR, to another lead while that PR is looked up gets no ask, its task read again just before the ask: the pass says it is dropped, its task having changed hands, and it leaves `pending` with no key.
A lead whose unarmed confirmation has its heading wrap below a composer an earlier screen left is not moved, its top border starting its line: the pass says its pane shows neither its prompt nor a dialog cos knows, asks nothing, and it stays pending.
A lead first seen on the confirmation is asked about, naming it and its task, and once the human picks `Continue` in its pane it is moved, with no key.
A wait on the confirmation, which a human opened by hand, sends Esc on the probe's unarmed screen, with no wait for its cursor row, then Esc on its copy dialog, and holds it.
A wait whose confirmation the human moved to `Continue`, while the frame cos reads still shows it on `Go Back` until cos's first key, sends Esc and Esc alone, so nothing picks `Continue`: no branch, no copied transcript, and it is held.
A hold the ledger refuses keeps it pending and says the next pass tries again, which writes it.
So does one refused a day after its resume, with no pop-up about the day: what cos owes on the human's decision outlasts the day.
A session whose Esc closed it but whose hold the ledger refused stays pending on a pass that cannot read the ledger's events, the pass saying its session closed and the human's decision on its ask cannot be read; the pass after says it closed on the human's wait, and it leaves `pending`.
An `account=` the ledger refuses says no move and keeps it pending, and the next pass moves it.
A move whose last read, after `account=` is written, twice finds a prompt open in its pane writes `account=` on each of its three passes and its task's `failover:` line once, after the read that finds it running.
A move whose `failover:` line the ledger refuses is said moved and leaves `pending`, the pass saying the line failed and keeping it in `failover.json`;
the next pass says it again, and dies once the ledger took it;
the pass after finds it in the ledger's events, from `failover`, and says it no third time, so the ledger got it once.
Each move's line carries its own key,
so two moves of one task whose lines read alike,
the same conversation back on the default account and capped again a week later at the same hour,
each with its line refused meanwhile,
each get their line once the ledger takes them,
the ledger committing each say to its events,
and neither is taken as the other's receipt.
A line the ledger took whose reply was lost is not said again on a pass that cannot read the ledger's events: that pass says the line waits, and the pass after finds it by its key and drops it, so the ledger got it once.
After such a lost reply, `--dry-run` says the line would wait while the ledger's events cannot be read, and predicts no line once they read and hold it, the line still kept in `failover.json`.
A lead whose process reopens the conversation moved on its copy dialog while `account=` is written is not moved: its pane, read again after the ledger writes, no longer shows it running, so the pass says so and it stays pending, and the next pass waits on its ask, #41, still open.
An answer to its ask the ledger refuses is kept in `failover.json` and sent again on the next pass, which drops it.
While `rex-agents` cannot be read the pass fails, but the pop-up about an ask that failed goes again, a queued answer is sent, and `--dry-run` previews the pending lead and the queued answer.
A pop-up about the ask that fails is tried again the next pass, and the one after pops up nothing.
An asker running on `~/.claude-work` when the ask is filed pops up no one; once it exits, the next pass pops up the human once.
The ask's options are `wait`, then `copy`, so the asker's question recommends `wait` and nothing marks `copy`, and its text says that any other answer, a bare approve or a reject included, closes them until the account each left resets; a bare approve sends Esc alone.
With every Rex read of its pane failing, a pending lead says Rex cannot read its pane, with its ask open and after a wait, and gets no hold, no answer to its ask and stays pending; once its pane reads again, the wait sends Esc alone and holds it.
A pending chief whose pane Rex cannot read gets no `held` in its `chief.json` on a reject, and stays pending.
A lead whose pane `rex-agents` lists only on the pass after its resume is asked about then, its process pinned then, so once its pid runs another process the human's copy sends no key and it is left alone; one whose process ps cannot read when its pane is first listed gets no ask until it can.
A lead still pending on its ask a day after its resume waits with no pop-up at exactly a day; a second later the human gets one pop-up naming it, its ledger and its ask, it leaves `pending`, and its open ask is answered; the pass after pops up and files nothing.
A lead on the human's wait whose entry an earlier cos wrote with no `old`, the Claude Code cos resumed gone and another process on its copy dialog with its conversation on `~/.claude-work` in the pane it left, gets no step: no Esc, no hold, and it stays pending.
One whose entry an earlier cos wrote with no `old` once its copy was pinned and its `account=` failed gets no `account=` and keeps its entry as saved, its pane, process and copy included, until a day after its resume one pop-up naming it lets it go.
An asker ps cannot read pops up the human with the ask, saying its asker cannot be read; an asker whose `asker.json` records no account runs on its chief's (`chief.json`'s `config`, `~/.claude-work` here, not capped), so the ask pops up no one.
A chief on the dialog is asked about as `cos-x chief`, its reopen pops up no failure, and on `copy: go ahead` it gets no key, and once the human copies it in its pane it is moved;
a chief whose copy continues into a turn whose registry waits for a permission prompt, below the composer its pane still shows, is not moved: the pass says its pane shows neither its prompt nor a dialog cos knows, it stays pending, and once it is idle the next pass moves it;
a chief whose copy the human rejects gets Esc alone, which leaves its shell, and `held: {until: <reset>, config: null}` in its `chief.json`;
one whose `chief.json` names another conversation by then gets Esc alone, no `held`, and the pass says it holds nothing.
Rebinds run against a fake Restate whose `PR.subscribe` with `take` makes its conversation the owner and whose `PR.get` reads the owner back; `effects.lead_pr` gives a test's PR, else the task's recorded one, open.
A lead whose task has a PR and a worktree,
copied by the human in its pane,
its rex-agents record then naming the branched conversation: the pass calls `PR.subscribe` for it with `take: true` and its address,
then `PR.get`,
which names it the owner,
both before it sets its task's `lead_conversation` to the new one (`ledger set t1 --as directory --if ... lead_conversation=<new> lead_profile=`),
sends no `PR.decline`,
never sets its owner,
says its task and the PR's wakes follow it,
and keeps no rebind in `failover.json`.
A take the PR does not apply, `PR.get` still naming the old conversation, keeps the rebind, the pass saying whom the wakes go to, declines no one, and the next pass takes it again.
With its record still naming the conversation it left when the move is confirmed, the pass takes no PR, sets nothing, says its task waits on that record, and keeps the rebind (keyed by the old id, with its task, the new conversation and no `took`);
the next pass calls nothing and sets nothing, the first pass after rex-agents rewrites the record takes the PR, sets `lead_conversation` and drops the rebind, and the pass after that calls and sets nothing.
A fork made after the move's inventory that shares the lead's label and owner,
its transcript holding the cap record the move was for,
is pinned while the lead cos resumed is not listed,
but it takes no PR and gets no `lead_conversation` while the lead's rex-agents record names the conversation moved: the pass says its task waits on that record.
A `/resume` of another task's conversation in the copy's process while its rebind looks up its PR, its record naming the copy, takes no PR and sets no `lead_conversation`: the pass reads that process's registry again just before the first write and says it runs that conversation now.
A copy that exits while its record still names the conversation it left takes no PR and sets no `lead_conversation` once rex-agents rewrites the record: the registry read just before the first write shows no process running the copy, so the pass says so and keeps the rebind.
With Restate refusing, the pass says the PR's wakes may still go to the old conversation and why, sets `lead_conversation` meanwhile and keeps the rebind; the next pass, its board naming the new conversation, takes the PR, sets nothing more and drops it.
A copy pinned while its transcript was the one file of its id,
which took no PR while its rex-agents record still named the old conversation,
takes no PR and sets no `lead_conversation` on the next pass,
Restate up and the record rewritten,
while a second file of its id sits in another project directory there: the pass says its transcript does not show it is a copy now;
once that file goes, the next pass takes the PR and sets `lead_conversation`.
A record that names the new conversation when the rebind reads it and none when `identities.remember_worker` reads it again sets nothing and keeps the rebind.
A PR its lead opened but did not record on its task, which `effects.lead_pr` finds, is named in the ask and taken; a PR `effects.lead_pr` cannot read keeps the rebind, saying so, while the task follows.
A copy whose registry names the conversation it was copied from on the confirming pass stays pending, with no move and no rebind, and the pass after its registry names the copy moves it and rebinds its task and PR; one whose registry keeps that id for `SAME_S` is moved then with no rebind.
One whose registry still names that id after `SAME_S` while its rex-agents record names the copy's is moved, and its rebind waits, with no take and nothing set, the pass saying Claude Code still registers it as the conversation it ran before its move;
once the registry names the copy's, the next pass takes the PR, sets `lead_conversation` and drops it.
A second copy, made `SAME_S` after the first, which registered the id it was copied from, reopened the conversation moved onto its copy dialog, and registered so too, is not moved on its first look: it waits for the copy's id, still pending, its wait timed from its own run.
So is one the human copies by hand in its pane, `SAME_S` after the first copy, after a pass that saw its copy dialog while its ledger could not be read.
A task the chief gave to another lead, with another PR, while its ask was open is copied in its pane and said moved, but its task stays as it was: no `account=`, no PR take, no rebind, and its open ask is answered.
A rebind whose task changed hands after the move takes no PR on the next pass and is dropped, the pass saying its task no longer follows it.
So is one whose task changes hands while its PR is looked up for the take, the task read again just before it.
An `account=` the ledger refuses holds back neither the rebind nor its PR take, which run in the same pass, and the next pass moves it with nothing left over.
Once that rebind is done, a retry of `account=` after the process resumed another task's conversation, which rex-agents then records, moves it with no rebind, no PR take and no `lead_conversation` for that conversation.
A pass that dies right after the ledger takes `account=` has already saved the copy's conversation and its rebind, so once the process resumes another task's conversation, which rex-agents records, the next pass moves it with no PR take, no rebind and no `lead_conversation` for that conversation.
A copy the human made in its pane, first seen running while its board cannot be read, has that branch pinned with its rebind, saved on that pass with its ask still open, nothing taken or set while the board cannot be read;
once its process resumes another task's conversation, which rex-agents records, the next pass moves it and the rebind stops, saying its process runs that conversation now, not the copy, with no PR take and no `lead_conversation` for it.
A lead whose process resumes another task's conversation while its ask is open, its board unread on that pass, takes nothing: the next pass moves it with no take, no rebind and no `lead_conversation` for that conversation, its transcript holding no cap record of the move.
So does one whose resumed conversation quotes the cap record's uuid in a user turn: a line that only quotes it is no copy.
A branch of the conversation moved that no copy dialog cos saw made takes nothing: after the human's copy, its `account=` refused, a usage-cap menu in its pane arms no replacement.
A `/resume` of that branch is then moved with no PR take and no `lead_conversation` for it, the PR taken for the human's copy alone.
Nor does a branch made before the move, holding the cap record the move was for: a lead back on its prompt, its `account=` refused, whose process resumes that branch is moved with no PR take at all and no `lead_conversation` for it.
So does one made before the move in another directory under the next account's `projects/`.
A copy Claude Code writes in another directory under `projects/` than the moved transcript's (its cwd's, say) is still found: the lead is moved, and its task and PR follow that copy.
A copy whose id names a file in two directories there waits, its transcript telling cos nothing: not moved, no take and no `lead_conversation` for it, though the one in its own project directory, named after the cwd its registry names, holds the cap record and the other does not;
so does one whose registry names no cwd and whose two files are alike.
A link to the copy's project directory, its transcript under a second path, and a directory named as that transcript in another project directory, count as no second file: it is moved, and its task and its PR's wakes follow its branch.
A lead whose copy Claude Code registers as the conversation it copied past `SAME_S` is moved with its rebind waiting on the copy's id;
a `/resume` of another task's conversation before that id shows stops the rebind, saying its process runs that conversation, which is no copy of the one moved, with no take and no `lead_conversation` for it.
A pass that dies right after the save that pins the branch of a lead the human copied in its pane,
its ask still open,
has saved the copy's conversation and its rebind,
so once the process resumes another task's conversation,
which rex-agents records,
the next pass moves it with no PR take and no `lead_conversation` for that conversation,
and answers the ask that it runs on `~/.claude-work`.
A second copy the human makes,
after the first copy's `account=` failed while its rebind waited on rex-agents and its process reopened the conversation moved,
gets its own conversation pinned and its own rebind in place of the first's,
which a pass that died before reading it left in `failover.json`: the task's `lead_conversation` and the PR's wakes go to the second copy,
and neither `lead_conversation` nor the PR is ever given to the first.
After that same first copy,
a wait the human decides on the reopened dialog whose pane Rex then captures no more gets no Esc,
the pass saying the next pass tries again,
and keeps the first copy's conversation pinned,
so once the process resumes another task's conversation,
which rex-agents records,
the pass that moves it takes no PR for that conversation,
nor ever for the first copy,
and sets no `lead_conversation` to it.
One whose Esc went, after a pass that found the reopened dialog died before reading the first copy's rebind, holds it, and that rebind stops: no `lead_conversation` is set to the first copy, which rex-agents names by then, after the hold.
So does one whose pass dies right after its Esc closed the session: the next pass stops that rebind before it writes the hold, so the hold is the last ledger write and no `lead_conversation` follows it.
A second copy the human makes in its pane once its process shows the copy dialog again takes the task and the PR's wakes to its own branch, whose transcript holds the cap record the move was for, in place of the first copy's pin and rebind, and `lead_conversation` is set to that branch alone.
So does one the human makes on the pop-up to copy it, on their copy decision, though the pass's first registry read of its process failed: `failover.json` expects the copy as that pop-up goes.
While its pending move expects that second copy, a pass that reads no registry entry for its process, rex-agents naming the first copy by then, sets no `lead_conversation` and keeps the first copy's rebind, saying its task waits as cos reads no registry entry.
One whose transcript Claude Code writes only after the next read is not moved on that pass: the pass says it runs that conversation, whose transcript does not tell cos yet, and the first copy's rebind stays;
once the transcript is there, the pass after moves it, and the task and the PR's wakes follow the second copy.
A copy whose transcript is empty when read is not moved either, the pass saying it runs the copy, whose transcript does not tell cos yet whether it is a copy; once it is written, the pass after moves it, and the task and the PR's wakes follow it.
After that second copy, its `account=` refused and its rebind waiting on rex-agents, a `/resume` of the first copy in that process takes back neither the task nor the PR: the pass moves it, and the rebind stops, saying its process runs the first copy now, not the second.
So does a `/resume` of the first copy once the conversation moved shows its copy dialog yet again, the second copy's `account=` still refused: the pass moves it, the PR never taken, since no copy's rex-agents record named it, and `lead_conversation` is never set to the first.
A second copy, made once the task and the PR's wakes followed the first and its `account=` was refused, that Claude Code registers as the conversation it copied past `SAME_S` is moved with its rebind waiting while Claude Code still registers the conversation moved;
once it registers the second copy, the task and the PR's wakes follow that copy and the rebind is done.
With that rebind waiting for the second copy, a pass that reads no registry entry for its process, while its rex-agents record names the first copy again, takes nothing and keeps the rebind waiting for the second copy, saying its task waits as cos reads no registry entry;
once Claude Code registers the second copy, the task and the PR's wakes follow it.
A second copy registered so, its transcript cut inside its cap record once Claude Code registers it, keeps that rebind with no further take, the pass saying the transcript of the conversation its process runs now does not tell cos yet whether it is a copy;
once the record is whole, the task and the PR's wakes follow the second copy.
One that Claude Code registers only while `account=` is written is pinned by the read after that write, and the task and the PR's wakes follow it on that pass.
A lead whose process reopens the conversation moved on its copy dialog while `account=` is written takes nothing on that pass, and a copy the human makes on that dialog before the next pass is moved, the task and the PR's wakes following it, the PR taken for that copy alone.
A copy registered as the conversation it copied past `SAME_S` is not moved when Claude Code registers the copy while `account=` is written and its process reopens the conversation moved on its copy dialog while cos reads the copy's transcript to pin it.
The pass says that, read once more, its pane no longer shows it running the copy, and it stays pending with no `failover:` line queued.
A rebind still waiting a day after the move pops up the human once, naming the task, its ledger and the stale record, saying cos keeps trying, and is kept;
at exactly a day it still waits with no pop-up, the pass after the pop-up pops up nothing, and once the record names the new conversation the pass sets `lead_conversation` and drops it.
A rebind whose task is done is dropped with nothing set.
A rebind whose PR take and task wait on its rex-agents record,
once its process runs another task's conversation that rex-agents then records,
sets no `lead_conversation`,
takes no PR and stops: the pass says its task no longer follows it,
naming both conversations,
the human gets one pop-up naming the task,
and the pass after sets,
takes and pops up nothing.
Chained into `cos teammate host`'s close path (`deliver.closing`, with `cos close` a stub): before the move, a close from the PR's owner, the conversation the lead left, is refused while rex-agents names the copy's;
after the human's copy and the rebind, the board applying what `identities.remember_worker` set, the PR's owner is the copy's conversation, and a close from it runs `cos close t1` in its ledger.
`--dry-run` with a lead whose copy the human approved and a rebind still waiting on its record says it would pop the human up to copy the one in its pane and move it once it runs there,
and have the other's task follow its new conversation,
and sends no key,
files no ask,
calls no Restate and leaves `failover.json` as it was.
Askers: a ledger's asker on the capped default account,
in the Rex pane `asker.json` records beside a chief on `~/.claude-work`,
with SIGTERM ending it as Claude Code exits and `asker.open_pane` faked,
its fresh asker recording itself in `asker.json` on the config it was opened on and registering its conversation with Claude Code there;
Rex has every pane.
Mid-turn it gets no signal and the pass says it waits;
once its status reads shell it gets one SIGTERM and no key, a fresh asker opens beside the chief's pane, in the recorded directory, on `~/.claude-work`, and the pass says so, with no ledger call, no rex-agents run, no pop-up, no transcript copied and nothing pending.
One that outlives its SIGTERM for 30 s pops up the human, opens nothing, and fails the pass.
One whose fresh asker `asker.open_pane` reports running already (another asker that `asker.json` records) is said to be stopped with none opened on `~/.claude-work`, never "moved" or a block `None`.
One beside a Codex chief, whose process no Claude Code registry names, opens its fresh asker beside that chief's pane and is moved.
One whose fresh asker never records itself, records itself on the default account, or records itself but never registers with Claude Code there, is not said moved: the pass fails, saying no asker on `~/.claude-work` recorded itself within 30 s, and pops up the human.
One another asker replaced after the pass found it, the same pid with another start and conversation in `asker.json`, gets no signal, records no move and opens nothing, the pass saying `asker.json` no longer records the asker it found.
One whose pid another process takes while `failover.json` is written gets no signal, records no move and opens nothing, the pass saying no SIGTERM went and why.
One whose SIGTERM fails (no such process) records no move and opens nothing.
One its SIGTERM ended while ps could not be read gets its fresh asker on `~/.claude-work` on that pass, its registry entry gone and its pane on its shell, with one signal and no stop record; so does one whose block Rex closed and finds no more, with one signal and no pop-up.
The fake `os.kill` raises for any pid but the asker's, so a regression cannot signal a real process.
