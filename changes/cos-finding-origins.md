A lead records each review finding it leaves open as `ledger say "$LEDGER_AS" "open_risk: [<origin>] <finding>"`,
and the chief each send-back as `ledger say <lead> "send-back: [<origin>] <finding>"`,
`<origin>` one of `brief-gap`,
`design`,
`fix-induced`,
`inherited`,
`constructed` and `reviewer-wrong`.
`ledger recall --tag open_risk` and `--tag send-back` read them: a note's tag may now hold `_` and `-`, and the default tags are unchanged.
`cos report` counts open findings and send-backs per origin in its window,
with the count of notes with no or an unknown origin,
and lists under each `repairs` task the `open_risk:` notes of the task that built the repaired PR,
so a reader sees whether the escaped defect was left open at the review cap.
A brief's `files:` line is overlap data, not a fence: a lead changes any file its change makes false, adds it to the brief's `files:` line and tells the chief.
A re-ask `cos evidence` requires, for a counted answer that logged no `## Rules` rows, sits outside the review cap.
