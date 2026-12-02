`cos failover`,
which `cos serve` runs each minute unless `cos machine --write --auto-failover off`,
moves a lead or chief whose Claude account hit its usage cap to the next account (the default or a `~/.claude-*` directory holding `.claude.json`) in the same conversation,
at a safe point,
and pops you up once when every account is capped (see Account failover).
`cos restart-stale` and `cos watchdog` now find sessions on every such account.
