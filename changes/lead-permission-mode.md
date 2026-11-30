A profile's `permission_mode` now sets its lead's Claude Code permission mode, so a profile can trial `auto` on some leads; a lead with no profile, or a profile without the field, still runs `bypassPermissions`.
`cos start` and `cos start --recover` read it from the profile.
The task records the mode the worker actually launched with, read from its rex-agents record when cos records the lead's conversation: `permission=<mode>` for any mode but `bypassPermissions`, cleared when a relaunch runs `bypassPermissions`, untouched by a record without the mode.
`cos retro` reports it as `permission`: `bypassPermissions` for a Claude lead with none, null for a Codex worker or a task with no recorded lead conversation (a task whose only launch failed, or one closed before 2026-11-23, when cos began recording it).
A mode outside the choices `claude --help` lists for `--permission-mode` (`acceptEdits`, `auto`, `bypassPermissions`, `dontAsk`, `manual`, `plan`) refuses `cos start` before any change,
`cos profile` before it launches,
and `--recover` before it refreshes the worktree unless the worker's rex-agents record holds a conversation,
which is refreshed and resumes with its recorded flags.
A profile with `permission_mode: default`, which `cos profile` used to pass through, now fails: write `manual`, its name in Claude Code's help.
