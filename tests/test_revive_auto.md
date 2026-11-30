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
`chief_resume` opens `cos chief --resume <id>` with the ledger and the transcript's config dir in the transcript's last cwd, and fails with no transcript.
