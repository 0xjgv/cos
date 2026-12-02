A Claude Code chief puts a decision that has waited `COS_ASK_AFTER_MIN` minutes (15) to the human on any turn,
not only one they typed: a lead's message,
a WAKE or the doorbell's ring hands the overdue questions while nothing waits on the chief,
and its `PreToolUse` hook lets a cos question through only on the turn whose note offered it.
A question whose dialog closed unanswered comes again on such a turn only beside a newly overdue one, until the human's next prompt.
In Rex,
`cos chief` starts `cos doorbell` beside a Claude Code chief too: once a minute it reads the ledger's decisions,
and when one is overdue,
the gate is clear,
and the chief is idle (no dialog open) with an empty prompt,
it types `cos: a decision waits on the human.`,
at most once in `COS_BELL_MIN` minutes (30) unless another is overdue.
A chief started before this build gets the doorbell and the new terms at its next `cos chief`; until then its hooks still offer overdue questions on any turn, which its old terms may decline.
`cos side` lists every ledger's waiting decisions, each with its age and ledger, oldest first, and marks one past `COS_ASK_AFTER_MIN`, as a second view on any chief's pane.
