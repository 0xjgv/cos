A `cos tell` or `cos flag` whose ring reached no chief is rung again: both now file their item with `ledger ask --ring`,
its ring `pending` until one reaches the ledger's chief (`ledger rung` records it `rung`),
and each pass of `cos serve`'s `cos watchdog --auto` rings the chief with each open item whose ring is pending,
once a chief is reachable.
Their line for a chief not reached now reads `no live chief reached, so cos watchdog --auto rings its chief again until one is reached`, where it used to say the item waits for the chief's next start;
one whose Reason `who` failed says `Reason could not be read, so its chief was not reached`, one whose send Reason only queued `its chief went offline as it was rung (queued)`, and one whose send failed `Reason failed, so whether its chief got it is unknown`, each instead of `no live chief reached`.
Both hold the ledger's `deliver.lock` from their `ledger ask` until their ring returns, and when it cannot be opened, a ledger folder not made yet included, they file the item unrung and print `not rung: its deliver.lock: <cause>, so cos watchdog --auto rings its chief once it can take the lock`.
For a ledger outside the state root, which the watchdog does not read, each such line ends `; it waits in the inbox for its chief's next start` instead.
The watchdog never waits for that lock, asks Reason once per conversation of the chief per pass for a ledger whose chief has no live address, and rings that ledger's items next pass.
`cos doctor` lists each item whose ring is pending, as `<ledger>: inbox #<n> not rung yet (filed <age> ago)`.
A pass of `cos watchdog --auto` that cannot read `rex-agents` still rings each pending item, from each ledger's inbox alone.
The retry does not reach a Claude Code chief idle after `/clear`: Reason Network 0.12.17 keys a session to the conversation it saw at its last Reason tool call, so the chief's new conversation has no address, and its rings stay pending, until the chief makes such a call or restarts;
cos never rings the conversation before the `/clear`, which may run elsewhere.
A `cos tell` or `cos flag` item filed before this build has no ring and is never rung again, and `cos promises`'s FIRED items and `cos handoff`'s requests still ring once.
