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
`resume_lead` rechecks the PR after its worktree refresh;
`tracked()` on its own: a Claude transcript written since `revive-since`, which a first pass with nothing dead makes, under a config with the SessionEnd hook, never Codex;
`branch_has_pr` (stub `gh` and a real repo) counts an open PR from the lead's repository or one at the worktree's head, not an older merged one or a fork's, and is unknown with no worktree or a failed read;
`popup` notifies this machine's person and reports a failed send.
