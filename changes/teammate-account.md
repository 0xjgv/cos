`account: <name>` in a claude teammate's `PROFILE.md` runs it on that Claude Code account, `~/.claude-<name>`, and `account: default` on `~/.claude` with no `CLAUDE_CONFIG_DIR`, whoever asks.
Its usage and its threads' transcripts then stay on one account, so `--thread` resumes from any asker.
Without `account:` a run keeps the asker's `CLAUDE_CONFIG_DIR`, as before.
A bad name, or an `account` on a codex or agy teammate, is refused wherever the profile is read.
An account the running machine does not hold (no `~/.claude-<name>/.claude.json`) is one line, an `error` in the log and no run.
A thread begun on another account before the profile named one answers fresh once.
