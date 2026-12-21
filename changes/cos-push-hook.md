**Change your own `settings.json`**,
in each Claude Code config (`~/.claude` or `$CLAUDE_CONFIG_DIR`, `$COS_LEAD_CONFIG`, each `~/.claude-<account>`),
so that no push goes unseen: under `hooks`,
the push hook has no `if` now and runs on failed commands too: `"PostToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "cos claim-hook"}]}]` and `"PostToolUseFailure": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "cos claim-hook"}]}]`.
The old `"if": "Bash(git *)"` skipped a push inside a script the command wrote and ran, and a command that pushed and then exited nonzero fires only `PostToolUseFailure`.
`cos watchdog --auto` no longer subscribes a lead, or prints `lists no entry for its lead`, while the lead's push waits on its branch's doc for the read that finds the PR; it subscribes the lead if two reads leave it there.
