A suggestion box: `cos flag <repo> "<idea>" --idea --problem "<what you observed>" --evidence <path>` files an improvement idea for any repo as an item to `ideas` in its ledger, which rings no one, and refuses an idea with neither a problem nor evidence.
`cos distill` triages the box each run, an empty week included: its session gives each idea a cause, recorded as an `idea` row in `outcomes.jsonl`;
ideas fold by ledger and cause, rank by their sources plus the tasks whose lessons share the cause, and the run asks the human about at most 3 rows in `cos queue`, none while it holds `COS_QUEUE_MAX` items.
The human's build, later or drop is remembered: a built or dropped row's ideas are answered and their senders' ledgers told, and a dropped idea filed again folds into its row without asking again unless it brings new evidence.
The ranked backlog is `distill/<date>.suggestions.md`, and `cos distill --dry-run` prints the triage first, filing nothing.
