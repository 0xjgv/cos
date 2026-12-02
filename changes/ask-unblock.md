A Claude Code chief's question dialog no longer leaves it stuck.
Its `UserPromptSubmit` hook hands no question while an open item in the chief's ledger inbox from anyone else (a lead's message, a flag, a heartbeat alert) or a lead's relayed permission prompt waits on it, and says so; the questions come with the human's next prompt.
A new `PermissionRequest` hook on the chief's `AskUserQuestion` closes a dialog left unanswered for `COS_ASK_MIN` minutes (10) with a deny, which records nothing, so the items stay in `cos queue`.
A chief started before this build gets the hook at its next `cos chief`.
