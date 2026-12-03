`cos claim-hook` on `PreToolUse` now also denies a pattern kill (`pkill`, `killall`, or a `kill` fed by `pgrep` or `pidof`) on every harness, since every chief's and lead's command line carries cos's terms and one lead's `pkill -f 'cos check'` killed every session on its machine.
It reads the command's words, not its text, so a commit message or heredoc that names `pkill` still runs.
The lead terms say to stop one's own background command with the harness's stop or `kill -- -<pgid>`.
