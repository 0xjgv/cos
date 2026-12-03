A suggestion box: `cos flag <repo> "<idea>" --idea --problem "<what you observed>" --evidence <path>` files an improvement idea for any repo as an item to `ideas` in its ledger, which rings no one, and refuses an idea with neither a problem nor evidence.
`cos distill` triages the box each run, an empty week and a failed session included: its session gives each idea a cause, recorded as an `idea` row in `outcomes.jsonl`;
ideas fold by ledger and cause, rank by their sources plus the tasks whose lessons share the cause, and the run asks the human about at most 3 rows in `cos queue`, none while it holds `COS_QUEUE_MAX` items.
Which ideas each ask covers is recorded as an `idea-ask` row in `outcomes.jsonl`,
and the human's answer is the decision `cos decide` records,
so it follows each idea through a change of its cause: a built or dropped row's ideas are answered and their senders' ledgers told,
and a dropped idea filed again folds into its row without asking again unless it brings new evidence.
The ranked backlog is `distill/<date>.suggestions.md`, written every run, and `cos distill --dry-run` prints the triage first, filing nothing.
