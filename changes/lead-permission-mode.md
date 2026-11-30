A profile's `permission_mode` now sets its lead's Claude Code permission mode, so a profile can trial `auto` on some leads; a lead with no profile, or a profile without the field, still runs `bypassPermissions`.
`cos start` and `cos start --recover` read it from the profile, and a mode other than `bypassPermissions` goes on the task as `permission=<mode>`, which `cos retro` reports as `permission` (`bypassPermissions` when absent);
`--recover` rewrites the field when the profile's mode changed since the start.
A mode outside the choices `claude --help` lists for `--permission-mode` (`acceptEdits`, `auto`, `bypassPermissions`, `dontAsk`, `manual`, `plan`) refuses `cos start` before any change, and `cos profile` before it launches.
