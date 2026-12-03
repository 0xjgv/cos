`tests/test_standing.py`: `cos merge-verified` (`cos/bin/standing.py`) on real git repos (a bare origin whose PR heads live at `refs/pull/<n>/head` as on GitHub, a clone that moves main, and each task's worktree),
a real ledger,
a stub admin `/query` holding each PR's `last`,
and stub `gh`,
`rex-agents` and `reason-network`.
A standing approval at head H merging at a later head H' that only merges main (`--match-head-commit H'`, the say `standing-merged:<seq>:`, the lead's and the human's notices naming both heads and the method, nothing more on the next run);
a merge whose resolution stays in the conflicted paths merging and naming each with its lines changed from the PR's side;
an evil merge (a path with no conflict changed) lapsing;
a commit of the lead's own lapsing, even inside a series of merges of main;
a lapse asking the human once under `standing-lapsed:<seq>`, noting `standing-lapsed:<seq>:` on the task and leaving no live approval, a new standing approval at the new head live again;
evidence not yet at H' waiting and failing there lapsing;
a check log not yet written at H' waiting, a failed one lapsing, a passing one merging;
open review threads, changes requested, a closed PR and the chief's held= at H' lapsing;
CONFLICTING, UNKNOWN, checks pending and a stale read waiting;
a head past the last read waiting, and a failed fetch waiting with one stderr line;
an after= PR waiting until its first PR reads merged, then merging;
`--auto` printing only what it did, a failed merge waiting with nothing recorded;
a `standing` field set by `ledger set` and a plain approve approving nothing;
and a refusal with an agent marker (`LEDGER_AS`, `CLAUDECODE`, `COS_ROLE`) or with restate-server unreachable, nothing merged.
