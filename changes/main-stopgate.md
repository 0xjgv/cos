The Stop hook refuses a stop that owes a WAKE again: #218's merge onto main dropped the `owner_hash` import that #236's per-session Stop lock calls, so every Stop hook raised `NameError` and printed nothing.
`cos claim-hook` still exits 0 when it raises, but now appends the traceback to `.sessions/hook.log`, so a hook that breaks this way leaves a trace.
A `PreToolUse` or `PostToolUse` for a tool with no command (Codex's hooks match every tool) returns quietly instead of raising `KeyError`.
