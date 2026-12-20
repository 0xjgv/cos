`cos update main` installs the head of main in one command: it clones the repo, builds and installs it as `make install` does, restarts `cos serve` onto it, and prints the steps left to you, the `cos asker` line of each ledger whose chief runs without one and `cos restart-me`.
At a head already installed it builds nothing and only refreshes.
`cos install-launchd --refresh`, which every install runs, no longer copies the shell's `SSH_AUTH_SOCK` into a LaunchDaemon that has none, so an update from a Rex pane restarts `cos serve` with no admin command.
