A profile's `permission_mode` now sets its lead's Claude Code permission mode, so a profile can trial `auto` on some leads; a lead with no profile, or a profile without the field, still runs `bypassPermissions`.
`cos start` and `cos start --recover` read it from the profile.
Once the launch succeeds, a mode other than `bypassPermissions` goes on the task as `permission=<mode>`, and a recovered lead whose profile dropped its mode clears the field.
`cos retro` reports it as `permission`: `bypassPermissions` for a Claude lead with none, null for a Codex lead or a task that never had a lead.
A mode outside the choices `claude --help` lists for `--permission-mode` (`acceptEdits`, `auto`, `bypassPermissions`, `dontAsk`, `manual`, `plan`) refuses `cos start` and `--recover` before any change (a conversation `--recover` can resume still resumes), and `cos profile` before it launches.
A profile with `permission_mode: default`, which `cos profile` used to pass through, now fails: write `manual`, its name in Claude Code's help.
