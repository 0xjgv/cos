Dead sessions come back only when there is work for them.
`cos serve` runs `cos revive --auto` each minute: it resumes an active lead with no PR that died without a clean exit after 3 minutes,
and each chief that died that way while a `--to driver` inbox item for it waits over `COS_ACK_MIN`,
with a prompt naming its items,
only for Claude Code sessions written since it first ran under a config with the SessionEnd hook,
and only for chiefs `cos chief` registered (it now runs each new chief with `--session-id`);
retries wait 1 then 5 minutes, and a fourth resume within an hour becomes a stop and one pop-up until the session is seen live or `cos revive` resumes it by hand.
`cos claim-hook` records a clean `SessionEnd` (any reason but `other`, which a closed or killed pane gives) in `.sessions/ended/<conversation>` and its next `SessionStart` removes it.
A lead whose PR is merged or closed is never resumed: `cos revive` prints `closed PR: run cos close <task>`, `cos start --recover` refuses, a queue reject leaves an inbox item, and `deliver` answers `failed` (`unknown` while the PR cannot be read).
`deliver` never resumes a session that exited cleanly, or a ledger lead with no rex-agents record or a done or dropped task, and `cos revive` skips a lead that exited cleanly or runs elsewhere.
