Only the human records a decision: `ledger decide`, and so `cos decide`, `cos queue --next` and `--serve` and `cos side`, now also refuse when an agent CLI (`claude`, `codex`, `agy`) is among the caller's parents or the caller has no terminal.
So `env -u CLAUDECODE` or `CLAUDECODE=` no longer lets an agent record one.
The chief's dialog hook records through `ledger decide --dialog <tool_use_id>`, only while its `AskUserQuestion` call is cleared, instead of dropping its markers, and each decision event now says `via: terminal` or `via: dialog`.
A command typed into an agent (Claude Code's `!`) refuses too: run it in your own terminal.
