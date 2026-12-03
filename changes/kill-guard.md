`cos claim-hook` on `PreToolUse` now also denies a pattern kill on every harness: `pkill`, `killall`, a `kill` of pid -1 or 0, or a `kill` in one command with a pid lookup (`pgrep`, `pidof`, `ps`).
Every chief's and lead's command line carries cos's terms, so one lead's `pkill -f 'cos check'` killed every session on its machine.
The guard reads the command's words as bash would, wrappers (`sudo`, `nice`, `xargs`) and scripts (`bash -c`, `eval`) included, not its text, so a commit message or heredoc that names `pkill` still runs.
The lead terms say to stop one's own background command with the harness's stop or `kill -- -<pgid>`.
