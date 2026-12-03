`cos improve decisions [--weeks <n>]` reports how often the human took the chief's recommendation (an ask's first option, a ready PR's merge), per ISO week, decision kind and ledger, with a Wilson 95% interval, in `<state root>/improve/decisions/<ISO week>.json`.
It scores a baseline and a first intent predictor,
the bucket predictor,
on one chronological 80/20 holdout (`decisions/holdout.json`),
and runs the bucket predictor in shadow mode: `decisions/shadow.jsonl` records its guess for each decision,
learned only from the decisions made before its question was asked,
and never rewritten once recorded.
`cos serve` runs it on the orchestrator before each weekend `cos distill` run.
A decision on an ask with no options is unclear, since that ask recommends nothing, and so is an answer that names an option id two options share.
It is read-only on the ledgers: nothing acts on a guess, a merge is never treated as permission, and no permission or ask path changes.
