`tests/test_revive_auto.py`: `cos revive --auto` (`cos/bin/revive.py`) with Rex, rex-agents, Reason, the ledger, the process table, the GitHub branch read and the clock patched, so nothing real runs.
An active lead with no PR that died uncleanly is resumed once seen dead 3 minutes, not before;
one with a clean end recorded is never resumed until its next start removes the record;
a lead with a PR, or in review, blocked, done or dropped, is never resumed, and no PR state is read;
a lead live elsewhere on Reason, or with Reason unread, is not resumed, nor one whose process runs;
a lead that dies on every resume gets 3 resumes, 1 then 5 minutes apart, then one pop-up 15 minutes after the third, then nothing for two hours, until it is seen live and dies again, when it starts over;
a hand-run `cos revive` (`forget`) lifts the stop;
an unreadable pane, Reason or process table keeps the backoff and the stop;
a ledger that raises is one line, and the tries other ledgers made in that pass are kept;
every death waits the grace period, a later one after a resume too;
an untracked session is never resumed;
a lead whose branch has a PR on GitHub, or cannot be read, is not resumed, and a check that holds it back uses no try, nor stops or pops up after the third;
a failed pop-up keeps the stop past the hour and is sent again each pass until it goes;
a try is on disk before its resume runs;
a lead whose task and rex-agents record name different conversations, or whose recorded one is malformed, is skipped and the ledger's next lead still resumes;
a task dropped during a pass is not resumed (a fresh read when the resume is due);
a pending pop-up is not sent once the branch has a PR;
`running` matches the id as a whole argument, not inside a path, and is unknown when `ps` fails;
`tracked()` on its own: a Claude transcript written since `revive-since`, which a first pass with nothing dead makes, under a config with the SessionEnd hook, never Codex;
`branch_has_pr` (stub `gh` and a real repo, through `lead_pr`) counts an open PR from the lead's repository or one at the worktree's head, not an older merged one or a fork's, and is unknown with no worktree or a failed read;
`popup` notifies this machine's person and reports a failed send.
The chief pass runs with `chief.json`, the transcript and the clean-exit mark on disk, and `restart.alive`, the ledger inbox and `rex new` patched.
A Claude Code chief whose recorded process is dead,
with no clean-exit mark,
not live on Reason or in the process table,
and with an open item to `driver` from a lead filed in or after the second of its transcript's last write when first seen dead,
is reopened 3 minutes after it is first seen so,
by `rex new <ledger> --interactive --keep-open -c <cwd> --json -- env COS_CHIEF_REVIVE=1 zsh -c '<line>'`,
the line `cd <cwd> && env CLAUDE_CONFIG_DIR=<the config chief.json records> COS_CHIEF_PROMPT=<text> LEDGER_DIR=<ledger> cos chief <its flags> --resume <id>` (`env -u CLAUDE_CONFIG_DIR` for `~/.claude`),
a config `deliver.transcript_home` does not search included,
and its try is in `chief-revives.json`.
Each of these reopens nothing: no record,
a record with no `args` (a cos before 0.15.0),
a Codex or agy chief,
a search-term or null conversation,
a recorded process that runs,
a clean exit,
a live Reason session,
a process running its id,
an unread Reason or process table,
an unread inbox,
no transcript under its recorded config,
and mail that is answered,
to someone else,
from `driver` or from before the second of the transcript's last write.
Mail filed in the second the chief died counts, and keeps counting after a reopen writes to the transcript and dies before it answers; once the chief is seen live, its next death counts from that death's last write.
A chief that dies on every reopen gets 3 in an hour, then one pop-up naming the line, and an unread Reason or process table keeps that stop;
seen live by its recorded process or on Reason, a stopped chief starts over and waits the grace period again;
and `auto_chief_revive: off` in `machine.json` reopens nothing.
The asker pass runs against `tests/test_side.py`'s stateful fake Rex, with `chief.json` and `asker.json` on disk and `restart.alive` and the asker's `ps` read patched; every other test sees the asker running.
A chief whose recorded process runs in a Rex pane Rex has,
with its asker down,
gets one asker pane on the second pass that sees it so: `rex split -b <the side pane> --split=below --ratio 50 --cwd <the chief's cwd> --label cos-asker:<ledger> ... -- env LEDGER_DIR=<ledger> CLAUDE_CONFIG_DIR=<chief.json's config> cos asker`,
its try in `asker-revives.json`;
while that pane runs and the asker has not recorded itself, the next pass reuses it and opens no second one;
a Codex chief, with no config and no side pane, gets it on the chief's right, a third of the tab, with no `CLAUDE_CONFIG_DIR`.
Nothing opens, and no pop-up, for a running asker (with no Rex call at all), a dead chief, a chief outside Rex, a chief pane Rex no longer has, or a `ps` that cannot read the asker.
An asker closed after every reopen gets 3 in an hour, then one pop-up naming the `cd <cwd> && env LEDGER_DIR=... cos asker` line, then nothing for two hours; seen running, it starts over.
