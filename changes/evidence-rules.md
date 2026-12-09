A PR's rules list is now written by its cross-model reviewer: a `reviewer` or `reviewer-<x>` teammate asked with a brief ends its answer with a `## Rules` section, and `cos teammate ask` logs its rows, or what kept them from parsing, in that answer's log entry.
The answer's unindented lines of `#`s then the word rules, writers or deleting, in any case, must read exactly `## Rules`, `## Writers` and `## Deleting paths`, in that order, and the section runs from the first to the second: another, such as a sample's or a mistyped `## Rules:`, refuses it.
So does a line of three backticks or tildes anywhere in the answer, or a whole row indented under 4 spaces outside the section, since a sample report may hold the headings: the reviewer indents a sample 4 spaces instead.
`cos evidence` and `cos queue` read the rules from the answer `cos evidence` counts as the independent review, the latest such answer at the head, so a fix-delta round's list is the one read.
`unasked:` lines carry no decision now: `unasked: <id>: <rule>`, or `unasked: <id> (deletes data): <rule>`, and a waived review with no answer prints `unverified: rules: review waived`.
Gone: the lead's brief-check file (`.cos/brief-check/<head>.md`), `cos/bin/briefcheck.py`, the transcript audit (`audit.agent_after`) and the evidence file's `rules` decisions; a lead's decision on each UNASKED rule goes in its PR body.
A lead started before this release still writes its brief-check file and its evidence's `rules`,
both now ignored,
and `cos evidence` refuses it with one line: it gets through by asking its reviewer again on its thread for the `## Rules` section in the format `cos help teammate` gives (`cos teammate ask <reviewer> --thread <thread> "<that request, with the format>"`,
with the reviewer its evidence's consults name),
and when that reply comes on a new thread (the old one's last answer over a day old, or its resume failed) it needs the full review,
and the new thread cited in the evidence's consults.
`cos verify` and `cos evidence` name a failed `ledger show`'s cause, refuse a request the chief gave a lead as `a request, not a lead's task` and the chief's own task (`ledger new` with no `--lead`) as `not a lead's task`;
`cos queue` stalls the ready PR of such a task with a `check` or a brief rather than offer it.
