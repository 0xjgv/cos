`cos evidence` asks for a review by another model family only when the brief's `## Scope` has a line `review: <reason>`; without it a head with no review passes, saying `independent review: not required`, and the `cos` commit status says `no review`.
`cos start` refuses a `review:` line with no reason.
`review_waived` is gone: a task that still holds it is judged by its brief, and `cos queue` no longer leads a title with `[review waived: ...]`.
`cos evidence` refuses an evidence file with fewer criteria than the brief's `## Done criteria` has items plus the skills the task's `requires` names, on a task started with `evidence_shape=2`, and a brief it cannot read.
A lead sends `DONE: PR ...` only when a criterion is on its word; otherwise it is done once `cos evidence` prints `ok` at the pushed head.
A lead's PR body no longer holds a decision on each UNASKED rule, and it names the evidence's assumptions; the merge question ends a long rules list with `(+<k> more)`.
A PR in flight whose brief has no `review:` line passes without a review once this is installed: add the line to the brief of one that needs it.
`cos start --recover` builds its brief from the one the task names now, so an edit the chief made there, a `review:` line too, survives a second recovery, and writes it whole before the task points at it.
A fenced block in a brief ends only at a line of its own character, as long as its opening or longer.
