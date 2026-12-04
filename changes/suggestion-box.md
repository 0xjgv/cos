A suggestion box: `cos flag <repo> "<idea>" --idea --problem "<what you observed>" --evidence <path>` files an improvement idea for any repo as an item to `ideas` in its ledger, which rings no one, and refuses an idea with neither a problem nor evidence.
`cos distill` triages the box each run, an empty week and a failed session included: its session gives each idea a cause, recorded as an `idea` row in `outcomes.jsonl`;
ideas fold by ledger and cause, rank by their sources plus the tasks whose lessons share the cause, and the box asks the human about at most 3 rows a week in `cos queue`, none while it holds `COS_QUEUE_MAX` items.
Each ask's key names the ideas it covers, as many as fit it and the question `cos queue` shows whole, the new evidence first.
The human's answer is the decision `cos decide` records,
which follows each idea by its ledger,
sender and words through a change of its cause or evidence: a built or dropped row's ideas are told to their senders' ledgers once per decision and answered,
and a dropped idea filed again asks no one unless it brings a source or evidence path the human was not shown.
A run asks once about an idea, and an ask whose answer the ledger lost takes no second decision (`ledger decide --answer` refuses an item a decision already names): the triage gives the driver the decision and answers the ask.
The ranked backlog is `distill/<date>.suggestions.md`, written every run, and `cos distill --dry-run` prints the triage first, filing nothing.
