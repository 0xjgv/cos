`cos evidence` asks for a review by another model family only on a task with `needs_review`, which `cos start` stores from a line `review: <reason>` in the brief's `## Scope` and the chief may set later with `ledger set <task> needs_review="<reason>"`;
without it a head with no review passes, saying `independent review: not required`, and the `cos` commit status says `no review`.
`cos start` refuses a `review:` line with no reason, in a fenced block or outside `## Scope`.
`review_waived` is gone: no code reads it, and `cos queue` no longer leads a title with `[review waived: ...]`.
`cos evidence` refuses an evidence file with fewer criteria than the task's `done_items`, the number of done criteria `cos start` read in the brief, plus the skills in its `requires`.
`cos start` prints both fields as it read them; a task an older cos started has neither, so it needs no review and is not counted.
A lead sends `DONE: PR ...` only when a criterion is on its word; otherwise it is done once `cos evidence` prints `ok` at the pushed head.
A lead's PR body no longer holds a decision on each UNASKED rule, and it names the evidence's assumptions; the merge question ends a long rules list with `(+<k> more)`.
A PR in flight passes without a review once this is installed: set `needs_review` on the task of one that needs it.
