`tests/test_revive_auto.py`: `cos revive --auto` (`cos/bin/revive.py`) with Rex, rex-agents, Reason, the ledger, the PR read and the clock patched, so nothing real runs.
An active lead with no PR that died uncleanly is resumed once seen dead 3 minutes, not before;
one with a clean end recorded is never resumed until its next start removes the record;
a lead with a PR, or in review, blocked, done or dropped, is never resumed, and no PR state is read;
a lead live elsewhere on Reason, or with Reason unread, is not resumed;
a lead that dies on every resume gets 3 resumes, 1 then 5 minutes apart, then one pop-up 15 minutes after the third, then nothing for two hours, until it is seen live and dies again, when it starts over;
a hand-run `cos revive` (`forget`) lifts the stop;
an unreadable pane or inbox keeps a lead's or a chief's backoff and stop, and so does an inbox emptied before a new item waits;
a ledger that raises is one line, and the tries other ledgers made in that pass are kept;
every death waits the grace period, a later one after a resume too;
a chief that died uncleanly is resumed, as the owner of the item's task, when a `driver` item waits over 15 minutes, with the item in its packet and not another lead's item, and not at 14 minutes;
a chief live, elsewhere, unread, with only other items waiting, or with a clean end is not resumed;
the chief is a task's owner, never a lead's conversation, one known only by its rex-agents record included;
each item goes to its own chief, a taskless one to its sender's task's owner, and one with neither to none;
a live chief does not hold back another dead one, whose packet names only its items;
a reopened chief is looked for in the pane cos opened, so it is not reopened again;
an untracked session (`tracked()`, patched here and tested on its own: a Claude transcript written since `revive-since`, which a first pass with nothing dead makes, under a config with the SessionEnd hook, never Codex) is never resumed;
a lead whose branch has a PR on GitHub, or cannot be read, is not resumed, and a check that holds it back uses no try;
an owner `cos chief` did not register is never resumed as a chief;
a session whose process runs is live whatever Rex and Reason read;
a stopped chief started by hand while nothing waits starts over;
`branch_has_pr` (stub `gh` and a real repo) counts an open PR or one at the worktree's head, not an older merged one, and is unknown with no worktree or a failed read;
`popup` notifies this machine's person and reports a failed send;
a failed pop-up keeps the stop past the hour and is sent again each pass until it goes;
a try is on disk before its resume runs;
a transcript whose last record is over the first read window still gives its cwd;
`chief_resume` opens `cos chief --resume <id>` with the ledger and the transcript's config dir in the transcript's last cwd, and fails with no transcript.
