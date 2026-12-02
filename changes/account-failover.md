`cos failover`,
which `cos serve` runs each minute unless `cos machine --write --auto-failover off`,
moves a lead or chief whose Claude account hit its usage cap to the next account (the default or a `~/.claude-*` directory holding `.claude.json`) in the same conversation,
at a safe point,
and pops you up once when every account is capped (see Account failover).
A moved lead's task records its new `account`, which `cos start --recover` relaunches on.
`cos restart-stale` and `cos watchdog` read a moved session's transcript in the account it runs on, not the copy it left, and `cos teammate host` resumes a session on the account holding its newest copy.
This ends 0.14.0's rule that a lead keeps its account for its whole life: a capped lead or chief now moves to the next account.
