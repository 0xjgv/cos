A claude teammate's `PROFILE.md` can name the Claude Code account its runs use, `account: <name>|default`, so the choice no longer rides the asker's or `cos serve`'s `CLAUDE_CONFIG_DIR`, which `cos serve`'s launchd job does not keep across `cos update`.
`<name>` is the `~/.claude-<name>` that holds `.claude.json` on the machine that answers, as typed, and `default` runs with no `CLAUDE_CONFIG_DIR`.
A name that is not `[a-z0-9][a-z0-9_-]*` (a blank `account:` included), or any name on a codex or agy teammate, is refused wherever the profile is read, and one the machine lacks before its harness starts, each refusal naming the profile, the value and that machine's accounts.
`cos teammates` shows `account: <name>` for a teammate that names one, and `--json` gives each entry an `account` field.
Its usage and its threads' transcripts then stay on one account, so `--thread` resumes from any asker; a thread begun on another account before the profile named one answers fresh once.
