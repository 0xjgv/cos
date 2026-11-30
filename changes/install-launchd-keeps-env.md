`cos install-launchd` without `--refresh` no longer stages a daemon that drops a variable the installed one has when the shell lacks it.
Run from a shell with no `SSH_AUTH_SOCK`, it printed admin commands that would reinstall `com.0xjgv.cos` with no ssh agent, so `cos serve` would lose git over ssh.
Now a blank in the shell keeps the installed job's value, and a value the shell sets still wins.
