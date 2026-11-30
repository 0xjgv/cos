`tests/test_improve.py`: `cos improve` (`cos/bin/improve.py`) on synthetic transcripts in a temp `CLAUDE_CONFIG_DIR` and a temp `HOME`'s `~/.claude`, two temp git repositories, a stub `gh` and a stub `claude`.
`metrics`: the typed-turn rule (human prompts counted, an accepted suggestion counted and reported apart; a peer prompt, a WAKE packet, a prompt with only a `<system-reminder>`, a task notification, a cos notice and a tool result not; a forked transcript's copy counted once);
the product and overhead split (a product repository's worktree branch product, its `main` and another repository overhead, a product list from `improve.json`);
the change join (a cross-repository body link, a shared ticket key across weeks landing in the week its last PR merged, an unrelated `UTF-8` title or `vanta-2026` branch not a ticket);
the guardrails (a `Reverts` PR within 14 days, reviews requesting changes per PR, units on product and overhead calls);
the rolling 4 weeks, transcript coverage (from the earliest call read, before the window too), one file per week and a paginated search.
`mine`: one Sonnet call per batch of one repository's turns with no tools and no session saved, the agent's last reply as context and injected blocks cut;
rows keyed by record uuid and a ledger lesson labeled too;
the counts by type and theme and the cost;
a rerun labeling none;
the budget cap passing what is left to each call and stopping;
an unparseable answer leaving its batch unlabeled and exit 1.
`sample` and `score`: 50 flagged and 50 unflagged turns with their stratum sizes, no labels exit 1, precision and the weighted recall and the 80% gate, incomplete while any sampled row is unlabeled.
Bad usage.
