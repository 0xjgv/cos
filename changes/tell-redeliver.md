A `cos tell` or `cos flag` whose ring reached no chief is rung again: both now file their item with `ledger ask --ring`,
its ring `pending` until one reaches the ledger's chief (`ledger rung`, which only `cos` may run, records it `rung`),
and each pass of `cos serve`'s `cos watchdog --auto` rings the chief with each open item whose ring is pending,
once a chief is reachable.
Each ring, theirs and the watchdog's, holds the ledger's `deliver.lock` from its read of the item to its `ledger rung`, so two rings at once send it once and an item answered before that read is never rung; the watchdog never waits for that lock.
A ring whose send went out but whose `ledger rung` failed stays pending, so the next pass sends it again.
Their line for a chief not reached now reads `no live chief reached, so the next cos watchdog --auto pass that reads this ledger rings its chief`,
where it used to say the item waits for the chief's next start,
and `Reason failed` replaces `no live chief reached` when Reason could not be read or its send failed.
`cos doctor` lists each item whose ring is pending, as `<ledger>: inbox #<n> not rung yet (filed <age> ago)`, and a ledger whose inbox it cannot read as `<ledger>: ledger inbox failed: <cause>`.
The retry does not reach a Claude Code chief idle after `/clear`: Reason Network 0.12.17 keys a session to the conversation it saw at its last Reason tool call, so the chief's new conversation has no address, and its rings stay pending, until the chief makes such a call or restarts;
cos never rings the conversation before the `/clear`, which may run elsewhere.
A `cos tell` or `cos flag` item filed before this build has no ring and is never rung again, and `cos promises`'s FIRED items and `cos handoff`'s requests still ring once.
