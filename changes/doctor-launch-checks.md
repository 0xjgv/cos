`cos doctor` reports what a lead launch needs, so a broken setup shows there and not at the next `cos start`.
Every profile must resolve: a user profile that fails, or the one `COS_DEFAULT_PROFILE` names when it fails or does not exist, is a problem, and a packaged one that fails is a plain `unavailable here` line.
A resolved profile's `skills_on` name with no skill in the lead config's `skills/` gets a plain line.
`rex-agents` must be on PATH with `launch --help` naming `--settings` and `--append-system-prompt-file`, else a problem says what the lead loses and to update rex-agents.
Each Claude Code config cos launches into (`CLAUDE_CONFIG_DIR` else `~/.claude`, and `COS_LEAD_CONFIG`) that exists must run `cos claim-hook` on `PostToolUse`, `SessionStart` and `SessionEnd`, else a problem names the events missing.
A missing `Stop` hook is a plain line, and a problem only when `machine.json`'s `stop_gate` is `block`.
A gh account whose login gh reports as anything but `success` on a host is a problem naming that host, `gh auth status` and `gh auth login`; before, any such account made `gh auth status` exit 1 and doctor printed `gh accounts: none logged in`.
Doctor reads `gh auth status --json hosts`, and a gh too old for `--json` keeps the old reading.
Resolving a Codex profile runs `codex plugin list`, so doctor can take up to 10 s more.
`cos doctor --alert` checks none of this.
