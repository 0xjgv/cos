Four retired design notes are gone from `docs/` (`heartbeat-daemon.md`, `protocol-loop-design.md`, `reason-network-hatchet-parity.md`, `one-owner.md`); git history keeps them.
A Claude Code account has one definition,
`actions.accounts()`: a `~/.claude-<name>` directory holding `.claude.json`,
which `cos failover`,
`cos doctor`,
`cos start --account`'s refusal and the transcript homes all read,
so a `~/.claude-<name>` without `.claude.json` is no longer searched for transcripts.
The ps start read behind chief liveness is one helper (`identities.lstart`), and `cos restart-stale`, `cos watchdog` and `cos failover` share `revive.now`.
README's command table is one line per command, and `cos help <command>` holds every detail its rows held.
