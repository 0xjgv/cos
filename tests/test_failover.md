`tests/test_failover.py`: `cos failover` (`cos/bin/failover.py`) with HOME a temp dir holding the default account (`~/.claude`, `~/.claude.json`),
`~/.claude-work` (with `.claude.json`) and `~/.claude-old` (without, so no account),
Claude Code's registry entries and transcripts written there,
a model of each session's Rex pane (its prompt, `/exit`, and what Rex shows after: a lead's pane closed, a chief's shell),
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
on the usage-cap dialog a typed digit picks the row it numbers at once, wherever the cursor is, and one that numbers no row does nothing, as Claude Code 2.1.337's numbered pickers took digits in a probe pane;
when the test says so, it draws other lines above the dialog (an earlier menu), its heading wrapped, or another login than the capture's in the copy row or the confirmation.
It also holds the whole screens Claude Code 2.1.337 drew in a probe pane resumed on a transcript another account owns, verbatim, each dialog indented 2 columns (a row off its cursor 4) above its footer.
They are the copy dialog on `Exit Claude Code` (`copy-dialog.probe-2.1.337.txt`) and on its Copy row (`copy-dialog-on-copy.probe-2.1.337.txt`), then its confirmation just opened, with no cursor row (`copy-confirm-unarmed.probe-2.1.337.txt`), and armed on `Go Back` (`copy-confirm.probe-2.1.337.txt`).
It draws the copy dialog and its confirmation from the probe's screens, as Claude Code 2.1.337 opens them: the copy dialog on `Exit Claude Code`, the confirmation on `Go Back` with no `❯` for its first 0.5 s (longer when the test says so).
While either shows, the process's registry entry is the probe's, `registry-dialog.probe-2.1.337.json` (status `waiting`, waiting for `dialog open`), with its pid and the conversation it resumed.
When the test says so, every Rex read of a pane fails (a lead's pane Rex closed with its process reads so too), `rex-agents` lists a resumed lead's pane only from a later pass, and its reply to a resume is lost to a timeout though the lead launched.
A successful `rex-agents resume` brings the lead back in a new pane on the account it names, with the same conversation, the copied transcript and its registry entry there, on a dialog when the test says so; a chief comes back so in its own pane once its reopen line runs.
Enter on `Copy to <account> and continue` opens the confirmation, and Enter on `Continue` runs the session there as a new conversation, each copy's its own, whose transcript is a copy of the old one;
Enter on `Exit Claude Code` ends it;
a row cos must never pick (`Change login`, `Add funds`) is only recorded.
`ledger ask` prints the item it filed, #41 for the first and one more for each after it, and a stub call whose arguments hold the test's `STUB_FAIL` fails.
Enter on `Go Back` in the confirmation shows the copy dialog again, its cursor on `Exit Claude Code`.
As Claude Code 2.1.337 took keys in a probe pane, Esc on the copy dialog ends it from any row, Esc on the confirmation, armed or not, shows the copy dialog again on `Exit Claude Code`, and a character typed on either confirms nothing and puts the cursor back on the row the dialog opens on.
Classify: the real cap record is a cap with its `rate_limit_info.resetsAt`;
the real per-minute 429 is `rate` and the real 529 `overloaded`;
the reset is `rate_limit_info`'s, not `quotaLimits`', and the text is never read (other words on a cap, and the cap's words on a 429);
a normal reply, a metadata record and no record are none.
The transcript scan: each real transcript reads as its error past the metadata records after it; a later normal reply clears the cap; no transcript, a missing file or an unreadable line is none.
Dialogs: each capture reads as its dialog, its cursor row and its login.
So do the probe's copy dialogs above their `Enter to confirm · Esc to exit` footer, and its confirmation with no cursor row while unarmed, as the 2026-12-05 one.
Leads: a capped idle lead gets `/exit`, its transcript is copied to the next account under the same project directory, and it is resumed with `rex-agents resume --name <lead> --task <text> --env CLAUDE_CONFIG_DIR=<dir>` in its ledger, the text naming the cap and the account;
then `ledger set <task> --if lead=<its lead> --if owner=<its owner> account=<dir>` and a `failover:` line on its task, with the cap and the move in `failover.json` (the cap's uuid, its reset and the account it hit), and no rebind, since its task names that conversation already;
a move to the default account passes `--env CLAUDE_CONFIG_DIR=` and runs `rex-agents` with no `CLAUDE_CONFIG_DIR` in its environment, though the caller has one, and records `account=default`;
the copy leaves the original byte-identical, takes the directory of the same name beside it, and keeps the original's private mode;
a file of that name beside the transcript, not a directory, is never copied, and the lead moves;
a transcript archived as the lead exits, with an earlier copy of its first bytes there, gets no resume: the pass fails, saying it is not a regular file, the earlier copy stays as it was, and the human gets one pop-up saying so;
a copy over a file there that holds what the original lacks, one in the directory beside its transcript, gets no `/exit` and no resume, leaves that file as it was, and pops up the human once per cap naming both files, the pass saying it waits;
once that file is set aside it moves, overwriting the earlier copy of its transcript there, which held the original's first bytes;
a file written there while it exits, after that check, is not overwritten either: the pass fails, naming both, with no resume and one pop-up;
a turn another writer appends there while cos copies the transcript, to a file in that directory that held the original's first bytes, is kept: the copy stops, the pass fails naming that file as changed since cos compared it, with no resume and one pop-up;
a directory beside the transcript that is a link to another one gets no `/exit` and no resume, leaves the file there it would have overwritten as it was, and pops up the human naming the link, the pass saying it waits;
a busy lead gets no key and no record, and moves at a later pass once idle;
a lead idle under restart-stale's 120 s waits, and moves once idle that long;
a lead whose registry says idle but not since when waits;
a human's text in its prompt keeps it where it is;
the real 429 and 529 move nothing and record no cap;
a lead the resume guard refuses (a merged PR) gets no key, and the pass prints why;
a lead whose pane shows the usage-cap dialog gets the key 1 alone, no Enter, which picks `1. Stop and wait for limit to reset`, and the pass says it answered it;
it then waits out restart-stale's 120 s from that answer, and the pass after moves it;
with the cursor on 2 or 3 it gets 1 alone just the same, which picks row 1, so nothing picks `Add funds`;
so does one whose cursor the human moves to 3 after a screen read and before the next process check;
one whose dialog still shows 30 s after its 1 (a frame Claude Code does not redraw) gets no further key, no `/exit` and no resume, and the pass says so;
one whose pane Rex cannot capture after its 1 is not said to have answered it: the pass says its pane cannot be read, and it gets no further key and no resume;
with its process registered as waiting for a permission prompt behind that frame, or with another conversation (a `/resume` as cos reads its pane), it gets no key, and the pass names that registration;
a lead whose process registers another conversation once cos read its pane gets no `/exit`, no resume and no move recorded, the pass naming that conversation;
with an earlier usage menu drawn above a copy dialog whose cursor is on `Change login`, it gets no key, so nothing picks `Change login`, and no answer is reported;
with an earlier menu, its cursor on 1, above a usage-cap dialog whose heading wrapped and whose cursor is on 3, it gets no key, so nothing picks `Add funds`;
a copy dialog at the screen's end reads as its name, its cursor row and its login, and as none with a second `❯` row, a line after its rows, a row missing or its heading cut short;
a lead left on the capped account whose transcript ends with the cap record another moved for, a fork that shares it, moves once idle;
so does one beside a receipt in `failover.json` that names no account (`[uuid, reset]`, as cos wrote it before it kept the account), which holds back its own session alone;
three capped at once, each with its own cap record, one busy, each move once to the same account across two passes, while the two moved first read their copied cap and it counts for neither account;
with every account capped, one pop-up names the earliest reset, its account and the 2 sessions waiting, nothing moves, and the next pass pops up nothing;
a moved session's copied cap is known by its record's uuid, so a fresh cap on its new account with the same reset still marks that account capped and pops up the every-account line;
a copied branch that hits a fresh cap of its own, under another uuid, before its move is confirmed is moved, and the pass after marks its new account capped too;
once a cap's reset passes it is dropped and that account takes a capped session again, while the session that was capped there stays;
a lead that does not exit after `/exit` pops up the human once, nothing resumes, and the next pass types nothing;
a pid alive after `/exit` under another start time (reused) reads as exited, and a lead whose start ps cannot read gets no key;
a transcript copy that fails (no space left) pops up the error and the line to resume it, and the pass moves the next lead;
when the resume fails, the pop-up's by-hand line, run, makes the same `rex-agents` call the failed resume made: argv, ledger, no `CLAUDE_CONFIG_DIR`, and its task's owner as `CLAUDE_CODE_SESSION_ID`;
a lead whose process exited but whose pane Rex left open with no shell gets that pane closed (`rex block close`) before its one resume;
`--dry-run` prints the move and types, runs and writes nothing;
`--dry-run` reads `failover.json`: a session it records as moved for this cap prints no move, an account it records as capped turns the move into the every-account pop-up line, and the file stays as it was with no lock beside it;
bad usage is refused.
Chiefs: each `chief.json` records `session` null, as `cos chief` does under Rex, which sets `REX_BLOCK` but not `REX_SESSION`, so the pane is reached by its block alone.
A capped chief from `chief.json` goes through `restart.reopen_chief`,
as `cos restart-stale` restarts one: it gets `/exit`,
then its pane's shell gets `cd <cwd> && env CLAUDE_CONFIG_DIR=<dir> COS_CHIEF_PROMPT=<text> LEDGER_DIR=<ledger> cos chief --resume <id>` and Enter,
with its transcript copied,
no `rex-agents` and no pop-up;
a chief's reopen line passes its recorded flags (`--model`, an inline `--settings`, `--permission-mode`) and drops `--session-id`, `--resume` and `--continue`, which name its conversation;
a chief on its usage-cap dialog gets the key 1 alone, and moves once idle 120 s after it;
a chief whose footer is restart's, its status line and then its mode, each indented as Claude Code draws them, moves;
a chief whose pane has another program in front gets no key on its usage-cap dialog, and the pass says its pane's foreground is not its Claude Code;
a chief whose process registers another conversation after cos's idle check gets no `/exit` from `restart.reopen_chief`, which checks it before each key, nothing typed and no move recorded;
one conversation in two chief panes whose second, joined on `~/.claude-work`, is not capped there gets no key in either, and its transcript there stays as it was;
once the human closes the second pane on the pop-up naming both, a transcript there that holds a turn the original lacks still gets no key and stays as it was, and the pass says so and pops up the human naming both files;
a chief found through its ledger and through a link to it runs in one pane and moves;
one conversation in two chief panes (a second process joined to it in `chief.json`) gets no key in either, the pass says it waits on its two panes, and the human one pop-up naming both, not repeated on the next pass;
a chief whose human has text in its prompt gets no key;
a chief on Remote Control moves, and nothing pops up: its link comes back by itself;
a chief whose reopen line brings no Claude Code back on its conversation pops up the human once with `cos chief --resume <id>` and the line to run;
a chief whose transcript copy fails after `/exit` gets nothing typed in its shell, and the human one pop-up with the error and the line to reopen it;
a chief whose shell runs a Claude Code by the time its transcript is copied gets no reopen line, its pane read again after the copy: the pass fails, saying its pane shows no shell, and the human gets one pop-up with the line to reopen it;
a chief another pass is reopening (its ledger's `chief.reopen.lock` held) gets no key and no record of a move, and moves on the next pass;
a chief moving to the default account gets `env -u CLAUDE_CONFIG_DIR` instead;
a chief whose `chief.json` records no cwd gets `cd <home>`, not a quoted `~`;
a chief whose pane shows no shell after `/exit` gets nothing typed, and the human a pop-up with that exact line.
Copy: each session comes back on its new account to the account-copy dialog, its registry entry already there.
The pane model draws each probe screen byte for byte: the copy dialog on `Exit Claude Code` and on its Copy row, the confirmation just opened and then armed on `Go Back`, and after `Go Back` the copy dialog on `Exit Claude Code` again, which Claude Code's capture after it is too.
The pane model takes keys as Claude Code did: a digit on the copy dialog's Copy row puts the cursor back on `Exit Claude Code`,
Esc on the unarmed and then the armed confirmation shows the copy dialog again,
`x` on the confirmation's `Continue` puts it back on `Go Back`,
and Esc on the copy dialog's Copy row ends Claude Code with its registry entry gone and nothing copied.
On those screens a copy gets Down on `Exit Claude Code`, Down, Enter on the Copy row, no key on the unarmed confirmation, then Up on `Go Back` and Enter, and moves, the ask filed on the probe's registry entry with the process's pid and the conversation moved.
A lead on it is not moved: the pass files `ledger ask - <text> --to human --as failover --json --key failover-copy:<the hash of its id, both accounts, its cap's uuid, its login and the asks it had before, none> --option wait:... --option copy:...`,
the text naming it,
its task,
both accounts,
the login Claude Code would copy it to,
the reset and that copying shares the files Claude read,
never saying moved,
nor does the pop-up about the asker,
says it waits on that ask,
and records the ask's number;
a pass with no decision sends no key and files no second ask;
once the human approves with `copy` (a decision and its answer in `events.jsonl`, as `ledger decide` writes them),
the next pass sends Down,
Down and Enter,
picking `Copy to juan@corgea.com and continue`,
then Up from `Go Back` and Enter on `Continue`,
and only then says moved,
sets `account=` and writes the `failover:` line,
answering nothing,
since the decision closed the ask,
and pops up no one but about the asker;
its copy is a new conversation whose transcript still ends with the cap it left, which counts for no account on the pass after.
On a `wait` with its cursor on the Copy row,
the pass sends Esc alone,
which ends Claude Code,
says it closed and resumes on `default` at its reset,
and sets `held_until=<reset>` and `account=default` on its task while it still has the lead and owner it had at its move (`--if lead=lead-1 --if owner=<owner>`);
a wait on a task given to another lead since its move sends Esc alone, sets nothing, and says it holds nothing.
Two leads on the dialog in one pass share one ask, keyed by the hash of both ids, accounts, caps, logins and asks before, that names each with its task and the one's PR, and an approve moves both.
With no asker recorded, the ask pops up the human naming the ledger and the ask number; an asker running on `~/.claude-work` pops up no one, and one on the capped default account does.
A lead the human copied in its own pane runs there with no dialog: it is moved with no key, its ask, still open, is answered that it runs there, and its branch, ending with the cap it copied, marks no account capped and pops up no one.
A pane whose Claude Code another replaced after the ask, with another start, conversation and login, gets no key and no second ask: the pass says it is left alone, the human gets one pop-up naming it, its ledger and its pane, it leaves `pending`, and the pass after pops up nothing.
With the human's wait read and a shell in front of the Claude Code asked about, which still runs behind it, the pass says another program is in front of it, and with ps unread that ps cannot read whether it still runs, with no key and no hold either way; once ps says it ended, the pass holds it.
One on the human's wait whose Claude Code exits, its pane closing, and whose pid another process takes and registers another conversation under is held all the same: a registry counts only while its pid is still the process asked about.
One whose pid runs another process from the first key on gets that Down alone and picks nothing, the pass saying its pane may run another process.
One whose cursor the human moves onto `Change login` after the read that showed it on the Copy row and before the next process check gets no Enter there.
Another Claude Code at its prompt in the pane after the ask is not moved: the pass names its pid and says it is left alone, and its open ask is answered with that.
A copy dialog that names another login after the ask gets no key on the human's copy: the pass says so and files a new ask, #42, naming the new login under another key.
One whose process resumes another conversation after the ask, with the same pid, start, pane and login, on that one's copy dialog, gets no key on the human's copy: the pass says ask #41 covers it no more and that Claude Code registers its process as that conversation, so it asks nothing;
once it runs the conversation moved again, the pass sends no key and files ask #42 under another key than #41's, so a ledger that hands an open ask's number back for its key never gives #41 back.
One whose ask is still open when its process resumes another conversation has that ask answered that the session changed, with no key.
So does one whose process runs another conversation, idle and never copied, while Rex cannot read its pane: with no read of its pane finding it running, the answer says the session changed, never that it runs there.
One whose registry still names the conversation moved, waiting for a dialog open, but no status keeps its ask: the pass says it waits on ask #41, answers nothing and files no other ask.
One whose process Claude Code on `~/.claude-work` does not register yet gets no ask, the pass saying so, and the pass after it registers files one; once that registration is gone again, the human's copy sends no key, the pass saying Claude Code registers no conversation for its process.
A confirmation that names another login than the copy row gets no Enter after the copy row's: the pass says which login it names and that the decision is spent, and the next pass files ask #42 naming that login.
One that names the login the ask named until its cursor reaches `Continue`, and another login only on the read right after the process check before that Enter, gets no Enter either: the login is checked on the last read before the key, and the pass says the decision is spent.
The ask names, besides the login the dialog shows, the one `~/.claude-work`'s `.claude.json` is logged in as, in `oauthAccount.emailAddress`;
a copy whose account logs in as another from the process check before `Continue`'s Enter on,
every screen still naming the login asked about,
gets no Enter: the pass says the account is logged in as the other login,
not the one the human was asked about,
and that the decision is spent,
and the next pass files ask #42,
which names the other as the login the account is logged in as.
A wait on a copy whose account's `.claude.json` names no login by then still gets its Esc, which copies nothing, and is held.
A usage menu that opens, its cursor on `3. Add funds`, while that `.claude.json` is read before `Continue`'s Enter gets no Enter: the login is read before the last read of the pane, which no longer shows the confirmation, and the pass says so and that the decision is spent.
A pass that dies just after the resume launches leaves the lead pending, so the next pass asks the human about it.
A resume whose reply is lost leaves the lead pending, and the pass that first finds its pane asks the human about it.
A copy that runs under the id it was copied from and hits a cap of its own on `~/.claude-work` before its move resolves is not moved on to a third account, `~/.claude-zed`: its move there stays the pending one, and `~/.claude-work` reads capped.
A chief whose reopen line brings nothing back within its 30 s fails the pass but stays pending, and once it comes back on the copy dialog a later pass asks the human about it.
A chief whose new Claude Code draws nothing for 5 s below the composer the old one left and the shell's echo of its reopen line is not moved: once its copy dialog shows, the pass asks the human about it and it stays pending.
So is one whose echo is indented as Claude Code's footer is, its registry already waiting for its dialog open.
An ask the driver answers, with no decision of the human's, sends no key and no hold: the pass says so and files #42; once that is closed so too, the pass asks no more and it stays pending.
One the human copies by hand in its pane after that is still moved, and leaves `pending`.
A closed ask's refile names only the sessions of that ask: with another lead on the copy dialog in the same pass, the refile, #42, names `lead-1` alone and the other lead gets an ask of its own, #43.
With two leads named in ask #41, one the human copies in its pane is moved and the answer it owes the ask is kept, unsent while the other waits on it, and `--dry-run` says the other waits on ask #41 and predicts no answer to it.
A lead whose PR cannot be read gets no ask: the pass says so; once its PR reads, the next pass files the ask, naming the PR.
One whose task the chief gives, with another PR, to another lead while that PR is looked up gets no ask, its task read again just before the ask: the pass says it is dropped, its task having changed hands, and it leaves `pending` with no key.
A lead whose unarmed confirmation has its heading wrap below a composer an earlier screen left is not moved, its top border starting its line: the pass says its pane shows neither its prompt nor a dialog cos knows, asks nothing, and it stays pending.
A lead first seen on the confirmation is asked about, naming the login its heading names, and on copy gets Up from `Go Back` and Enter on `Continue` and is moved.
A wait on the confirmation, which a human opened by hand, sends Esc on the probe's unarmed screen, with no wait for its cursor row, then Esc on its copy dialog, and holds it.
A wait whose confirmation the human moved to `Continue`, while the frame cos reads still shows it on `Go Back` until cos's first key, sends Esc and Esc alone, so nothing picks `Continue`: no branch, no copied transcript, and it is held.
When Claude Code redraws its pane only some time after Enter,
every read until then giving the screen Enter went to,
no key goes on such a read: a redraw that takes longer than two passes' `restart.START_S` after the Enter on the Copy row leaves that pass with no further key,
saying its pane does not show the confirmation with a cursor row;
the next pass, the screen still the one Enter went to, sends no key and files ask #42, and the human's copy on it, once the confirmation is drawn, gets Up and Enter on `Continue` and moves it.
With that screen shown for 5 s after the Enter on the Copy row and the first process check after it unable to read the pane, no key goes while that screen shows, so nothing picks `Go Back`.
A decision is spent before its first key: a pass that dies at that key leaves `failover.json` with no ask on it, and the next pass sends no key and files ask #42 under another key.
On a copy approved while its pane still shows the confirmation on `Continue`,
which the human already chose,
and Claude Code registers the process waiting for a permission prompt,
no key goes: the pass says the ask covers it no more,
naming that registration,
and the next files no ask while it lasts.
A copy approved, keyed and run whose `account=` the ledger refused, or whose Claude Code still registers the id it was copied from, sends no key once its process resumes the conversation moved onto its copy dialog again: the next pass files ask #42.
So does an open ask about a session the human then copied in its pane, once its process reopens that dialog and the human approves the old ask.
So does an approved ask whose copy the human made in the pane before the pass acted on it,
while the branch's first turn waits on a permission prompt behind its old composer: that pass reads no running session,
yet says the ask covers it no more and saves it ended,
so once its process reopens the conversation moved onto its copy dialog the next pass sends no key and files ask #42.
So does one whose copy the human made while the pass cannot read its board: that pass says it waits on its ledger, yet saves the ask ended.
So does one whose copy the human made while its branch still registers the id it was copied from, waiting for a permission prompt: the pass says the ask covers it no more, naming that registration, and saves it ended.
So does one whose process reopens the conversation moved onto its copy dialog right after the read that finds the copy running: that read ends the ask, saved by that pass.
So does one whose copy the human made while `rex-agents` cannot be read: that pass reads no pane and exits 1, yet the registry of its pinned process ends the ask, saved.
One whose process registers another conversation right after the first key of an approved copy gets that Down alone, the pass saying so and that the decision is spent; once it runs the conversation moved again, the next pass sends no key and files ask #42 under another key.
A hold the ledger refuses keeps it pending and says the next pass tries again, which writes it.
So does one refused a day after its resume, with no pop-up about the day: what cos owes on the human's decision outlasts the day.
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
A lead whose process reopens the conversation moved on its copy dialog while `account=` is written is not moved: its pane, read again after the ledger writes, no longer shows it running, so the pass says so and it stays pending, and the next pass files ask #42.
An answer to its ask the ledger refuses is kept in `failover.json` and sent again on the next pass, which drops it.
While `rex-agents` cannot be read the pass fails, but the pop-up about an ask that failed goes again, a queued answer is sent, and `--dry-run` previews the pending lead and the queued answer.
A pop-up about the ask that fails is tried again the next pass, and the one after pops up nothing.
An asker running on `~/.claude-work` when the ask is filed pops up no one; once it exits, the next pass pops up the human once.
The ask's options are `wait`, then `copy`, so the asker's question recommends `wait` and nothing marks `copy`, and its text says that only choosing `copy` copies and that any other answer, a bare approve or a reject included, keeps them closed until the account each left resets;
a bare approve sends Esc alone.
With every Rex read of its pane failing, a pending lead says Rex cannot read its pane, with its ask open and after a wait, and gets no hold, no answer to its ask and stays pending; once its pane reads again, the wait sends Esc alone and holds it.
A pending chief whose pane Rex cannot read gets no `held` in its `chief.json` on a reject, and stays pending.
A lead whose pane `rex-agents` lists only on the pass after its resume is asked about then, its process pinned then, so once its pid runs another process the human's copy sends no key and it is left alone; one whose process ps cannot read when its pane is first listed gets no ask until it can.
A confirmation still drawn with no `❯` `restart.START_S` after the Copy row's Enter gets no further key: the pass says its pane does not show it with a cursor row and that the decision is spent, nothing pops up, and it stays pending;
once it shows its cursor, the next pass sends no key and files ask #42, and the human's copy on that gets Up and Enter on `Continue` and moves it.
A lead still pending on its ask a day after its resume waits with no pop-up at exactly a day; a second later the human gets one pop-up naming it, its ledger and its ask, it leaves `pending`, and its open ask is answered; the pass after pops up and files nothing.
An asker ps cannot read pops up the human with the ask, saying its asker cannot be read; an asker whose `asker.json` records no account runs on its chief's (`chief.json`'s `config`, `~/.claude-work` here, not capped), so the ask pops up no one.
A chief on the dialog is asked about as `cos-x chief`, its reopen pops up no failure, and on `copy: go ahead` its confirmation, opened on `Go Back`, gets Up before Enter on `Continue`;
a chief whose copy continues into a turn whose registry waits for a permission prompt, below the composer its pane still shows, is not moved: the pass says its pane shows neither its prompt nor a dialog cos knows, it stays pending, and once it is idle the next pass moves it;
a chief whose copy the human rejects gets Esc alone, which leaves its shell, and `held: {until: <reset>, config: null}` in its `chief.json`;
one whose `chief.json` names another conversation by then gets Esc alone, no `held`, and the pass says it holds nothing.
Rebinds run against a fake Restate whose `PR.subscribe` with `take` makes its conversation the owner and whose `PR.get` reads the owner back; `effects.lead_pr` gives a test's PR, else the task's recorded one, open.
A lead whose task has a PR and a worktree,
copied on the human's approve,
its rex-agents record then naming the branched conversation: the pass calls `PR.subscribe` for it with `take: true` and its address,
then `PR.get`,
which names it the owner,
both before it sets its task's `lead_conversation` to the new one (`ledger set t1 --as directory --if ... lead_conversation=<new> lead_profile=`),
sends no `PR.decline`,
never sets its owner,
says its task and the PR's wakes follow it,
and keeps no rebind in `failover.json`.
A take the PR does not apply, `PR.get` still naming the old conversation, keeps the rebind, the pass saying whom the wakes go to, declines no one, and the next pass takes it again.
With its record still naming the conversation it left when the move is confirmed, the pass takes the PR at once, sets nothing, says its task waits on that record, and keeps the rebind (keyed by the old id, with its task, the new conversation and `took`);
the next pass calls nothing and sets nothing, the first pass after rex-agents rewrites the record sets `lead_conversation` and drops the rebind, and the pass after that calls and sets nothing.
With Restate refusing, the pass says the PR's wakes may still go to the old conversation and why, sets `lead_conversation` meanwhile and keeps the rebind; the next pass, its board naming the new conversation, takes the PR, sets nothing more and drops it.
A record that names the new conversation when the rebind reads it and none when `identities.remember_worker` reads it again sets nothing and keeps the rebind.
A PR its lead opened but did not record on its task, which `effects.lead_pr` finds, is named in the ask and taken; a PR `effects.lead_pr` cannot read keeps the rebind, saying so, while the task follows.
A copy whose registry names the conversation it was copied from on the confirming pass stays pending, with no move and no rebind, and the pass after its registry names the copy moves it and rebinds its task and PR; one whose registry keeps that id for `SAME_S` is moved then with no rebind.
One whose registry still names that id after `SAME_S` while its rex-agents record names the copy's is moved, and its rebind waits, with no take and nothing set, the pass saying Claude Code still registers it as the conversation it ran before its move;
once the registry names the copy's, the next pass takes the PR, sets `lead_conversation` and drops it.
A second copy, approved `SAME_S` after the first, which registered the id it was copied from, reopened the conversation moved onto its copy dialog, and registered so too, is not moved on its first look: it waits for the copy's id, still pending, its wait timed from its own run.
So is one the human copies by hand in its pane, `SAME_S` after the first copy, after a pass that saw its copy dialog while its ledger could not be read.
A task the chief gave to another lead, with another PR, while its ask was open is copied on the human's approve and said moved, but its task stays as it was: no `account=`, no PR take, no rebind.
A rebind whose task changed hands after the move takes no PR on the next pass and is dropped, the pass saying its task no longer follows it.
So is one whose task changes hands while its PR is looked up for the take, the task read again just before it.
An `account=` the ledger refuses holds back neither the rebind nor its PR take, which run in the same pass, and the next pass moves it with nothing left over.
Once that rebind is done, a retry of `account=` after the process resumed another task's conversation, which rex-agents then records, moves it with no rebind, no PR take and no `lead_conversation` for that conversation.
A pass that dies right after the ledger takes `account=` has already saved the copy's conversation and its rebind, so once the process resumes another task's conversation, which rex-agents records, the next pass moves it with no PR take, no rebind and no `lead_conversation` for that conversation.
A copy the human made in its pane, first seen running while its board cannot be read, has that branch pinned with its rebind in the save that ends its ask, nothing taken or set while the board cannot be read;
once its process resumes another task's conversation, which rex-agents records, the next pass moves it and the rebind stops, saying its process runs that conversation now, with no PR take and no `lead_conversation` for it.
A pass that dies right after the first save that ends the open ask of a lead the human copied in its pane has saved,
in that save,
the copy's conversation,
its rebind and the answer cos owes the ask,
so once the process resumes another task's conversation,
which rex-agents records,
the next pass moves it with no PR take and no `lead_conversation` for that conversation,
and answers the ask that it runs on `~/.claude-work`.
A second copy the human approves,
after the first copy's `account=` failed while its rebind waited on rex-agents and its process reopened the conversation moved,
gets its own conversation pinned and its own rebind in place of the first's,
which a pass that died before reading it left in `failover.json`: the task's `lead_conversation` and the PR's wakes go to the second copy,
and `lead_conversation` is never set to the first.
After that same first copy,
a wait the human decides on the reopened dialog whose pane Rex then captures no more gets no Esc,
its decision spent,
and keeps the first copy's conversation pinned,
so once the process resumes another task's conversation,
which rex-agents records,
the pass that moves it takes no PR for that conversation and sets no `lead_conversation` to it.
One whose Esc went, after a pass that filed the wait's ask died before reading the first copy's rebind, holds it, and that rebind stops: no `lead_conversation` is set to the first copy, which rex-agents names by then, after the hold.
So does one whose pass dies right after its Esc closed the session: the next pass stops that rebind before it writes the hold, so the hold is the last ledger write and no `lead_conversation` follows it.
A second copy whose pass dies once its keys went, in its wait for the copy to run, takes the task and the PR's wakes to its own branch on the next pass, which sets `lead_conversation` to that branch alone.
So does a second copy the human makes in its pane once ask #42 is filed: its branch, whose transcript holds the cap record the move was for, replaces the first copy's pin and its rebind.
A second copy whose `Continue` Enter never reaches Claude Code,
its confirmation left open,
keeps the first copy's conversation pinned,
so once the process resumes another task's conversation,
which rex-agents records and whose transcript holds no such record,
the pass that moves it takes no PR for it and sets no `lead_conversation` to it.
A rebind still waiting a day after the move pops up the human once, naming the task, its ledger and the stale record, saying cos keeps trying, and is kept;
at exactly a day it still waits with no pop-up, the pass after the pop-up pops up nothing, and once the record names the new conversation the pass sets `lead_conversation` and drops it.
A rebind whose task is done is dropped with nothing set.
A rebind whose PR take went to the copy and whose task waits on its rex-agents record,
once its process runs another task's conversation that rex-agents then records,
sets no `lead_conversation`,
takes no PR and stops: the pass says its task no longer follows it,
naming both conversations,
the human gets one pop-up naming the task,
and the pass after sets,
takes and pops up nothing.
Chained into `cos teammate host`'s close path (`deliver.closing`, with `cos close` a stub): before the move, a close from the PR's owner, the conversation the lead left, is refused while rex-agents names the copy's;
after the human's copy and the rebind, the board applying what `identities.remember_worker` set, the PR's owner is the copy's conversation, and a close from it runs `cos close t1` in its ledger.
`--dry-run` with a lead whose copy the human approved and a rebind still waiting on its record says it would pick the copy rows and move the one, and have the other's task follow its new conversation, and sends no key, files no ask, calls no Restate and leaves `failover.json` as it was.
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
The fake `os.kill` raises for any pid but the asker's, so a regression cannot signal a real process.
