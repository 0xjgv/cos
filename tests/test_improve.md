`tests/test_improve.py`: `cos improve` (`cos/bin/improve.py`) on synthetic transcripts in a temp `CLAUDE_CONFIG_DIR` and a temp `HOME`'s `~/.claude` and `~/.claude-work`, temp git repositories with GitHub origins, a stub `gh` and a stub `claude`.
`metrics`: the typed-turn rule (human prompts counted, an accepted suggestion counted and reported apart;
a peer prompt, a WAKE packet, a prompt with only a `<system-reminder>`, a task notification, a cos notice and a tool result not;
a forked transcript's copy counted once;
a lead's brief (read first from a fork, or a later recovery brief) and `cos revive`'s notices, after a reboot too, not);
the product and overhead split (a product origin's worktree branch product, its default branch and another repository overhead, a product list from `improve.json`;
a fork with the product's name, a repository whose origin/HEAD is `trunk` and a detached HEAD in a removed worktree overhead, a renamed checkout of the product product);
the change join (a one-to-one cross-repository body link, a ticket key across weeks landing in the week its last PR merged, an unrelated `UTF-8` title or dated branch not a ticket);
the guardrails (a `Reverts` PR within 14 days, change-request rounds by distinct commit, units on product and overhead calls);
the rolling 4 weeks,
transcript coverage from the earliest call or transcript file (one untouched since, older than the window, included, and `--weeks 1` and `--weeks 2` agreeing) but no earlier than `cleanupPeriodDays`,
a turn before its first reply counted,
a rerun after sessions were deleted keeping the week measured whole and every earlier week of its rolling total,
one file per week and a paginated search;
an unreadable transcript reported, coverage `incomplete` and exit 1.
The join rules on their own: distinct CVE titles and dated branches apart,
a short ticket shared across repositories together,
a `UTF-8` title no ticket,
a revert by full PR URL joining nothing and counted as a revert,
a shared prerequisite joining neither PR that names it (2 ambiguous),
a one-to-one companion joined,
a link to a revert joining nothing,
a PR naming two targets (one outside the search) joining neither,
a ticket-bearing revert joining nothing,
a lowercase ticket prefix in `improve.json` read as uppercase.
The rules shown to the miner: a repository `AGENTS.md` symlinked outside the repository not read; a rule citation valid only as `none` or a file:line within the lines shown.
`mine`: one Sonnet call per batch of one repository's turns with no tools, no session saved and `--setting-sources project,local` (no user hooks), the agent's last reply as context and injected blocks cut;
rows keyed by record uuid and a ledger lesson labeled too;
a live worktree with its own `AGENTS.md` in its own batch with its own rules;
a theme outside the list counted in the summary, its text not printed;
the counts by type and theme and the cost;
a rerun labeling none;
the budget cap passing what is left to each call rounded down to the cent and stopping, an overrun exit 1;
an answer with no cost stopping the run with exit 1;
a correction with no fields, a lesson labeled a question or an answer whose id is no string not cached;
a second run while one holds the lock exiting 1 with no call;
output under `COS_STATE` and lessons read from every ledger under it even with a `LEDGER_DIR` in a repository, the directory 0700 and the turn and sample files 0600 under umask 022.
`sample` and `score`: refused with fewer than 50 of either, a cached kickoff not counted;
50 flagged and 50 unflagged turns shuffled, the sample showing no miner answer or stratum and its key holding them with the stratum sizes;
no labels exit 1, a second sample refused, a key left behind when only the labels moved surviving a new sample byte for byte, a labeled file with no final newline read whole, a line that is no JSON object named;
precision and the weighted recall, provisional until 50 labels per stratum, recall 399/499 failing the 80% gate unrounded, and exactly 0.8 both ways (which floating point puts at 0.7999999999999999) passing.
Bad usage.
