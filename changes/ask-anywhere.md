A Claude Code chief puts a decision that has waited `COS_ASK_AFTER_MIN` minutes (15) to the human on any turn,
not only one they typed: a lead's message,
a WAKE or the doorbell's ring hands the overdue questions while nothing waits on the chief,
and its `PreToolUse` hook lets a cos question through only on the turn whose note offered it.
A question whose dialog closed unanswered is not offered on such a turn until the human's next prompt.
In Rex,
`cos chief` starts `cos doorbell` beside a Claude Code chief too: once a minute it reads the ledger's decisions,
and when one is overdue,
the gate is clear,
and the chief is idle (no dialog open) with an empty prompt,
it types `cos: a decision waits on the human.`,
at most once in `COS_BELL_MIN` minutes (30) unless another comes into the first 4 the turn would offer,
and again at the next minute's read when a ring did not enter.
`cos chief` records `overdue` in `chief.json`,
and only such a chief is offered questions on a turn the human did not type: one started before this build,
which has no `PermissionRequest` hook to close an unanswered dialog,
is offered them on the human's prompt alone,
and gets the doorbell and the new terms at its next `cos chief`.
`cos side` lists every ledger's waiting decisions, each with its age and ledger, oldest first, and marks one past `COS_ASK_AFTER_MIN`, as a second view on any chief's pane.
Each cos question a Claude Code chief asks says, before its `[cos <id>]` tag, when cos closes it unanswered (`closes HH:MM`, `COS_ASK_MIN` after the note, local time), so an answer given later on another copy of the dialog is no surprise.
