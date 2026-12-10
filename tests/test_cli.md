`tests/test_cli.py`: the dispatcher,
`cos help` (the index by stage with every dispatched command and its tags,
no line over 80 columns and each row holding its command,
tags and every word of its summary in order,
`cos help <command>` with its usage and at least two hints,
a script's usage line matching the script's own,
`cos help env`,
and no topic or `cos help env` naming Restate,
its ingress or admin API,
the orchestrator,
`cos durable` or a handler of the objects that ran on it),
`cos <command> -h` and `--help` alone printing `cos help <command>` for every command `cos help` lists but `ledger` and running no script or handler (`cos tell --help` sends nothing, and a list or a tuple of arguments alike),
while `cos tell x --help`,
`cos ledger -h` and `cos ledger --help` reach the command unchanged,
an unknown command (`bogus` and the removed `distill`, `improve`, `cost`, `retro` and `durable`) exiting 2 with the index,
`cos` and `ledger` as the installed commands,
`cos ledger` running ledger's `main`,
`cos board` running `board.py`,
`cos wakes` running `wakes.py`,
its `cos help` usage the script's own (`usage: cos wakes`),
`cos pr` from one GraphQL call and the PR's row in `<state root>/wakes.db` (a lead, a number, a PR URL, a PR URL in capitals or with no scheme, `GitHub.com/` and a trailing `/` too, and a PR URL with no ledger),
the row's acks answering the comments they name at the head,
and with a wakes.db that does not read (a directory, or a file that is no database) no ack applied and one stderr line naming the file and the cause,
as the installed `cos` runs it (`cos.bin.change` and its siblings, with an unrelated top-level `keys` module loaded),
a compare key,
though its branch spells a PR's URL,
read as no PR,
a target read whole,
`https://` put before one with no scheme that starts with `github.com/`,
so a URL the parser refuses names no PR (`/pull/2/../2838`, with a scheme in capitals or none, a compare URL with no fragment, with a scheme or none, `http://`, `ftp://`, another host, `www.github.com`) nor does a PR URL inside other text,
for `cos pr`,
`cos unwatch` and `cos ack`,
with nothing read,
a URL finding the task that recorded it as given,
else the one task with its key (none when two hold it),
and a node with a head but no lifecycle refused as a failed read,
with no traceback,
`cos prompt`,
its `brief` holding the chief's Brief,
Sharpen,
Start and Overlap bullets word for word as `cos.md` held them (the Brief bullet with its `files:` sentence since),
none of them left in `cos.md`,
which points at it,
a bad name or flag refused with the full usage line,
`cos profile` opening the poteto lead here with `COS_ROLE=profile` and `COS_PROFILE=lead`: on Claude with `bypassPermissions`,
every other skill off: the user's by their folders and each name `skills_off` lists,
but `code-review` and `simplify` left alone,
the claude.ai connectors off,
Claude Code's own memory off and edits denied under the state root's `memory/` and `profiles/*/memory/`,
making no memory folder,
terms under `## Poteto lead` with none of the lead-only terms,
the plugin's path filled in and its skill and Claude Code adapter inlined,
and `--harness` picking the model and effort;
`cos profile --harness codex:…` opening Codex with the lead's Codex terms, the plugin's path filled in and its skill and Codex adapter inlined;
a name,
a missing or empty `--harness` or another argument a usage error,
and an unknown harness refused,
`cos doctor` (a gh account whose `state` in a stub `gh auth status --json hosts` is not `success` a problem naming its host, though the same login succeeds on another host, while the others still list;
the lead resolving on its default harness a plain line, on another harness kind an `unavailable here` line (`lead on codex: …`), and failing on its default harness a problem naming the refused `cos start`, as a fake machine with no pstack plugin in its lead config has it;
`leads.json`'s `*` as that default, a repo entry its launch would refuse (over the limits, or a Codex one with no readable plugins) a problem naming its pattern, and a file that does not parse a problem naming the file;
a resolved lead's `skills_on` name with no `SKILL.md` in the lead config's `skills/` a plain line, a symlinked skill there counting as present;
`rex-agents` missing from PATH, or a `launch --help` without `--settings` or `--append-system-prompt-file`, a problem each;
a Claude Code config whose `settings.json` lacks `cos claim-hook` on an event a problem naming the events, a config with none at all naming the push, one that lacks only `Stop` a plain line and a problem under a `block` stop gate, and one that does not exist no line;
each account a lead can run on (`COS_LEAD_CONFIG` and each `~/.claude-<name>` holding `.claude.json`, not one without it, nor a copy such as `~/.claude-work.bak`) a problem each when not logged in (no `oauthAccount`),
or without the `reason-network` MCP server,
or without `pstack@cursor-plugins` in its `plugins/installed_plugins.json`,
which the poteto lead needs,
with its claim hooks checked too,
and a line each once it has them;
whether `cos serve` runs `cos restart-stale --auto`,
`cos watchdog --auto` and `cos promises --auto`,
and why (on by default, off from `machine.json`'s `auto_watchdog` or `auto_promises`, off from `COS_AUTO_RESTART=0` in the installed `com.0xjgv.cos` job, this shell's `COS_AUTO_WATCHDOG=1` ignored),
never a problem;
each open inbox item whose ring is pending as `<ledger>: inbox #<n> not rung yet (filed <age> ago)`,
none for one filed with no ring,
rung or answered,
and a ledger whose inbox the ledger refuses (a log that is no ledger's) as `ledger inbox failed` with the ledger's own `corrupt_log` refusal,
none of them a problem;
the launchd jobs loaded as LaunchAgents or as LaunchDaemons,
`com.0xjgv.cos` and `com.0xjgv.cos-doctor` on every machine,
whatever an old `machine.json` names as orchestrator,
with no Restate check and no line naming Restate or the orchestrator,
a still-loaded retired job (distill, cos-durable, cos-teammates, heartbeat, restate-server) a problem naming `install-launchd --refresh` or,
for a LaunchDaemon,
its `sudo launchctl bootout`,
a restate-server LaunchDaemon only once `wakes.db` holds its import,
the cutover before;
a loaded LaunchDaemon that differs from the job `cos install-launchd` staged in `<state root>/boot/` a problem naming the admin's commands, one that only lacks a variable staged empty none;
more interactive `claude` or `codex` processes in a terminal (from a stub `ps`) than `reason-network who --json` lists on this machine (the `is_me` entry's, else the top-level one) a problem line with each kind's counts,
equal counts none,
`-p`,
`--print`,
`claude mcp`,
`codex exec`,
`codex app-server` and a process with no terminal not counted and no `who` read with none left,
a failed `who` its own line,
no `reason-network listen --as cos-actions` process a problem line,
popped up once by `--alert` and cleared once one runs,
while a `machine.json` with no orchestrator,
or none at all,
is none,
`ledger` on PATH the one installed beside `cos`;
and from this machine's wakes.db, the loop: a fresh pass (the `("Loop", "pass")` row `cos wakes` stamps with its start and end) with nothing past due no problem;
no pass for 2 × COS_POLL_S, or none yet with `cos serve` started longer ago, while PR or branch reads wait one `loop-lag` problem naming how many wait and the last pass, popped up once over two runs, and none once no read waits;
no lag and no stuck PR when the machine slept since the last pass, or `cos serve` started since, until the bound passes again on `serve.uptime()`;
a case that seeds a pass or a `cos serve` start 12 or more minutes old by that clock skips itself on a machine up less than 13 minutes by the OS clock, as a fresh CI runner is, since the doctor counts a stamp from before the boot from the boot and may not give the answer the case asserts;
with a fresh pass, a PR whose ack or retry timer is 13 minutes past due one `loop-stuck:<hash of its kind and key>` problem naming the PR and the timer, popped up once, one 5 minutes past due none, a branch whose key holds control and format characters named escaped, and an old pass the lag instead;
an ended PR's close 49 minutes past due the lag with a pass 50 minutes old, and with a fresh pass one `loop-stuck` naming its close, then its unsent end notice, and a PR's stuck next read named though a missed wake's pop-up is owed;
an end notice 1,000 s past due named though its PR's next read is due at 0;
a reject whose send lock another process holds not named, its PR's newer overdue read named instead, and named again once the lock is free;
a read due a minute after the last pass began, which ended 14 minutes later, none, and one due 13 minutes before that start one `loop-stuck`;
a PR subscribed since the last pass none;
a wakes.db that does not read (a directory) one `wakes` problem naming the file and the cause;
and no wakes.db made where none is),
`cos doctor --alert` (a wakes.db that does not read and the sessions missing from Reason popped up once and again after they clear,
one line each and exit 1,
one `reason-network send --notify` per problem to `machine.json`'s notify person's `cos-actions` session (no `who` read),
else to `who`'s: a problem that persists not sent again,
one that cleared and came back sent again,
a failed send or `who` sent again next run;
two runs at once (a stub send that sleeps) popping a problem up once;
`cos serve` loops whose `.sweeps/<name>` stamps are older than the deadline each holds by the uptime clock it holds,
one problem line naming each late loop with its mtime and deadline,
the log and both restart commands,
popped up once,
not again when a third loop goes late,
and printed by plain `cos doctor` too;
a fresh stamp, one late by its mtime but not by the uptime (the machine asleep), one holding one number, three, or a deadline that is not one, or none, no problem;
a stamp whose uptime is past the clock's (a boot since), `_sweep_problems` in process with `serve.uptime` patched, late only once the clock is past its deadline;
from the real ledger's open tasks and the PR rows in wakes.db,
a lag replayed: open tasks' PRs last read 22 and 12 minutes ago,
the loop's reads 330 s apart,
one `poller-lag` problem naming the count,
the bound,
the stalest PR and its age and the load on the cores,
filed once for the cos ledger and printed by plain `cos doctor` too,
while a read 5 minutes ago and a PR never read are none,
and a machine an old `machine.json` calls another than the orchestrator reads its own wakes.db alike;
with no cos ledger yet, `--alert` prints the lag, writes one stderr line naming the flag's failure and no record, so the run after the cos ledger appears files the item once, with no pop-up;
in process with the load patched, a load at or over the cores says the machine is overloaded, and one under it says the loop is not reading them;
from the PR and Branch rows' `unread` in wakes.db,
each counted while its doc is due a read (a branch's while a session pushed it),
a PR no read has stored,
unread for 10 minutes,
is no lag,
and for 12 minutes is one `poller-lag` problem naming it as gone unread for 12m and quoting the newest failed read with its key,
age and cause,
filed once and printed by plain `cos doctor`,
while an unread PR the loop reads no more,
an unread branch no session pushed,
an entry with no dates and one that is no object count for nothing;
a pushed branch unread for 30 minutes is counted beside two PRs (`2 open PRs and 1 pushed branch`) and named the stalest by its tree URL, its cause, `x`, a newline, `ESC[2J` and U+061C, shown quoted and escaped on the one line as `"x\n\u001b[2J\u061c"`;
a PR read 22 minutes ago whose reads fail is late once, by its last read, and a failed read 14 minutes old leaves the advice at the loop not reading them, or at the load when it is over the cores;
a key holding a bidirectional format character is shown escaped too;
A #212-like PR flagged `conflict` for 33 minutes with no push since and a `cos verify` record of 1587 s at its head is within its bound (2 × 330 s + 1587 s), so no problem, and neither is one pushed 10 minutes ago, and one past it whose last read is 12 minutes old is only the loop's lag;
past the bound it is one `stuck:<hash of the PR and head>` problem naming the flags, the age, the bound and how it is made, the lead's pane (gone from Rex) and what to do, filed once in its task's ledger and printed by plain `cos doctor` too;
once the task's lead is cleared (the chief's own), it names no pane and tells the chief what to do on the PR, not to revive a lead;
a PR past its bound is no problem while its lead's `cos teammate ask` (held by the test) is under an hour old, and is filed once it is older, while the PR of the task named like that lead (task `ana`, the chief's own, beside task `login`, led by `ana`) is filed at once;
the lag's item answered, a run whose wakes.db does not read only a `wakes` problem, `poller-lag` kept in `.doctor-alerted.json`, so the lag still standing once it reads files no second item;
a `loop-stuck:` key kept alike, so a stuck PR still standing once it reads pops up once;
two open PRs of one GitHub owner (one of them in two tasks) reading CI blocked for billing are one `ci-blocked:<owner>` problem naming the count and the first PR, popped up once over two runs, no chief's item, printed by plain `cos doctor` too, and cleared once the PRs read green;
an item filed under the state root `LEDGER_DIR` names, the one its ledgers were read from, even with `COS_STATE` elsewhere, where the PR's read in wakes.db stays;
an unwritable state root (`chmod 555`) printing the problem and popping it up, with one `no lock` line first on stderr and no traceback;
only `.doctor-alerted.json` and its lock written, no `gh`, `launchctl`, `rex-agents` or `codex` call),
`cos install-launchd` against a stub `launchctl` and a temp `/Library/LaunchDaemons` (every machine's `cos serve` and doctor jobs and no restate-server job,
whatever an old `machine.json` names or with none,
though restate-server is on PATH and COS_RESTATE_INGRESS in the shell: no `--host-only`,
no `RESTATE` variable and no `.restate` dir;
the doctor job `cos doctor --alert` every 900 s (StartInterval, no KeepAlive or RunAtLoad) with PATH and REX_SERVER and its own log, `com.0xjgv.cos` with PATH and REX_SERVER;
a loaded job with the same file not reloaded, an unloaded one reloaded, and `--refresh` restarting `com.0xjgv.cos` with `launchctl kickstart -k` at once;
a disabled job skipped and a failed bootstrap not stopping the next;
a `--refresh` removing the retired distill,
heartbeat,
durable and restate-server jobs (restate-server's loaded LaunchAgent booted out first once `wakes.db` holds its `("Cutover", "restate")` row, its state dir kept) and one this cos never shipped,
keeping another program's and a retired teammate host job another install runs,
rewriting its old doctor job in place,
and installing `com.0xjgv.cos` with PATH and REX_SERVER from the retired jobs (the distill job's PATH never winning, a durable job without REX_SERVER getting the heartbeat job's);
another cos's refresh calling no `launchctl`;
a loaded restate-server LaunchAgent kept while `wakes.db` holds no such row,
or cannot be read: its file left and no `bootout` of it,
the other jobs refreshed,
no `wakes.db` made,
and exit 1 with one stderr line naming why and the fix (`python3 scripts/restate_cutover.py` from a cos checkout, then `cos install-launchd --refresh`);
with the import there, the job kept too, with exit 1 and one line naming the cause, while `launchctl print` fails for it or its `bootout` fails and leaves it loaded;
`launchctl print` exiting 112 (no such domain) read as no job, as 113 is, and any other exit as unknown;
with no gui domain the two jobs staged in `<state root>/boot/` as daemons running as this user with its HOME,
USER and LOGNAME (and the shell's SSH_AUTH_SOCK for `com.0xjgv.cos` alone),
a staged retired job removed,
nothing written to `/Library/LaunchDaemons` and no launchctl call but `print`,
and the admin's commands printed in order (bootout and rm of each loaded retired daemon, restate-server's among them once `wakes.db` holds its import, rm alone for a restate-server daemon not loaded, then bootout of a loaded changed one, install and bootstrap);
a `--refresh` with an unchanged `com.0xjgv.cos` daemon SIGTERMing the pid `launchctl print` names and an unchanged doctor daemon left alone, a gui domain there since writing no LaunchAgent, and a changed one printing the commands instead;
a plain install from a shell with no SSH_AUTH_SOCK keeping the installed daemon's and reporting it unchanged, with no admin commands;
this install's retired commands and heartbeat loops stopped, `--once`, `--owned`, other installs' and checkouts' kept),
`cos watch` against a scratch state root's wakes.db (the session's entry stored with its conversation,
Reason address,
cwd as its worktree,
`pane` (`REX_BLOCK`),
real `cwd` and `via` `watch`,
and a read due at once: this session first,
another session that took the PR first naming it,
`--take` putting this session first as the owner;
a session that declined refused with exit 1 until `--take`;
refusals with no conversation or Reason session writing no wakes.db) and `cos unwatch` (this session declined, though no entry held it, beside another left active;
already declined;
outside a session, each subscriber still on the PR's pushed branch (read with one `gh` call) declined, then everyone;
nobody active;
a failed `gh` read exit 1 with nothing written),
`cos ack` (the wake this session holds answered: its row in the PR's acks with the key, the conversation, the reason as every word after the URL and `ask`, the wake no longer pending;
its line for an ack, and for `--ask` before or after the reason with the pop-up sent (`reason-network send --notify` to `who`'s person, naming the session's address, the question and its resume line) or failed, a `/files` URL taken as the PR's;
with the pop-up's record failing after it went or failed, that line, with no ask another way, then one on stderr naming the cause and the pass's pop-up 10 minutes on, and exit 1;
with its send lock's folder not made (a file in its place), the ack's line alone, then one on stderr saying the question did not go, naming the cause and the pass's pop-up 10 minutes on, nothing sent, and exit 1;
exit 1 with nothing on stdout and nothing written when this session holds no delivered wake (its line naming the usual cause, a newer state of the PR that replaced the wake), and with no conversation id;
usage refused with no reason, a blank one, `--ask` and a URL alone, or an issue URL),
`cos watch`,
`cos unwatch` and `cos ack` each exiting 1 with `cos <command>: <wakes.db>: database is locked` and nothing written while another writer holds wakes.db past the 5 s timeout,
and with `unable to open database file` when wakes.db is a directory (`cos unwatch` outside a session failing on its read of the branch first),
`cos update` running the bundled installer with `COS_VERSION`,
every `cos/bin/*.py` parsing as Python 3.9 (the system `python3` runs them).
`cos watch` from an agy session subscribes `antigravity:<id>` with the address Reason gives it when told its agent and conversation.
