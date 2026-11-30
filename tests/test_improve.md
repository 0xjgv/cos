`tests/test_improve.py`: `cos improve` (`cos/bin/improve.py`) on synthetic transcripts in a temp `CLAUDE_CONFIG_DIR` and a temp `HOME`'s `~/.claude` and `~/.claude-work`, temp git repositories with GitHub origins, a stub `gh` and a stub `claude`.
`metrics`: the typed-turn rule (human prompts counted, an accepted suggestion counted and reported apart; a peer prompt, a WAKE packet, a prompt with only a `<system-reminder>`, a task notification, a cos notice and a tool result not; a forked transcript's copy counted once);
the product and overhead split (a product origin's worktree branch product, its default branch and another repository overhead, a product list from `improve.json`; a fork with the product's name and a repository whose origin/HEAD is `trunk` overhead, a renamed checkout of the product product);
the change join (a cross-repository body link, a ticket key across weeks landing in the week its last PR merged, an unrelated `UTF-8` title or dated branch not a ticket);
the guardrails (a `Reverts` PR within 14 days, change-request rounds by distinct commit, units on product and overhead calls);
the rolling 4 weeks, transcript coverage from the earliest record of any transcript (one untouched since, older than the window, included, and `--weeks 1` and `--weeks 2` agreeing), one file per week and a paginated search;
an unreadable transcript reported and exit 1.
The join rules on their own: distinct CVE titles and dated branches apart, a short ticket shared across repositories together, a `UTF-8` title no ticket, a revert by full PR URL joining nothing and counted as a revert.
`mine`: one Sonnet call per batch of one repository's turns with no tools, no session saved and `--setting-sources project,local` (no user hooks), the agent's last reply as context and injected blocks cut;
rows keyed by record uuid and a ledger lesson labeled too;
the counts by type and theme and the cost;
a rerun labeling none;
the budget cap passing what is left to each call and stopping, an overrun exit 1;
an answer with no cost stopping the run with exit 1;
a correction with no fields or a lesson labeled a question not cached;
a second run while one holds the lock exiting 1 with no call;
output under `COS_STATE` even with a `LEDGER_DIR` in a repository, the directory 0700 and the turn and sample files 0600 under umask 022.
`sample` and `score`: 50 flagged and 50 unflagged turns with their stratum sizes, no labels exit 1, a second sample refused, precision and the weighted recall, provisional until 50 labels per stratum, and recall 399/499 failing the 80% gate unrounded.
Bad usage.
