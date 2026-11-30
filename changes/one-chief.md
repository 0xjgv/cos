`cos chief` enforces one chief per ledger.
It records the chief's processes (each pid and start time, which exec keeps), conversation (a new chief gets a `--session-id`), Rex pane and directory in `<ledger>/chief.json`, under `<ledger>/chief.json.lock`, and refuses a second chief while one of them runs.
The refusal names the live chief's conversation (from Claude Code's session record of its pid, so a `/clear` shows), Reason address, Rex session and pane, and its resume lines.
A chief that exited does not block, and the new start prints `cos chief --resume <id>` to reopen it; `cos chief --resume <id>` of the recorded chief is allowed.
A `cos chief --resume <id>` of the live chief's current conversation (as Claude Code's session record names it), or a launch past the override, joins its record, and the ledger stays held while any of its processes runs.
`-p` gets no exemption, and `--bg` and `--background` are refused.
When `ps` cannot be read it warns and starts, leaving the record; a launch that fails puts the previous record back.
`cos help chief` names the human's override.
A chief from cos 0.9.0, which holds `chief.lock` for its life, also refuses a new one.
