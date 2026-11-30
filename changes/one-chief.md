`cos chief` enforces one chief per ledger.
It records the chief's process (its pid and start time, which exec keeps), conversation (a new chief gets a `--session-id`), Rex pane and directory in `<ledger>/chief.json`, under `<ledger>/chief.lock`, and refuses a second chief while that process runs.
The refusal names the live chief's conversation (from Claude Code's session record of its pid, so a `/clear` shows), Reason address, Rex session and pane, and its resume lines.
A chief that exited does not block, and the new start prints `cos chief --resume <id>` to reopen it; `cos chief --resume <id>` of the recorded chief is allowed.
A `cos chief --resume <id>` of the live chief's current conversation joins its record, and the chief stays live while either process runs.
When `ps` cannot be read it warns and starts, leaving the record; a launch that fails puts the previous record back.
`cos help chief` names the human's override.
A chief from cos 0.9.0, which holds `chief.lock` for its life, also refuses a new one; the new launch serializes on `chief.json.lock` instead.
