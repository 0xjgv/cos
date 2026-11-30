Dead sessions come back only when there is work for them.
`cos serve` runs `cos revive --auto` each minute: it resumes an active lead with no PR that died without a clean exit after 3 minutes, and a chief that died that way while a `--to driver` inbox item waits over `COS_ACK_MIN`, with a prompt naming the items;
retries wait 1 then 5 minutes, and a fourth resume within an hour becomes one pop-up and a stop until the session is seen live or `cos revive` runs by hand.
`cos claim-hook` records a clean `SessionEnd` (any reason but `other`, which a closed or killed pane gives) in `.sessions/ended/<conversation>` and its next `SessionStart` removes it.
A lead whose PR is merged or closed is never resumed: `cos revive` prints `closed PR: run cos close <task>`, and `deliver` answers `failed` (`unknown` while the PR cannot be read).
