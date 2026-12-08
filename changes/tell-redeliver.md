A `cos tell` or `cos flag` whose ring reached no chief is rung again: both now file their item with `ledger ask --ring`,
its ring `pending` until one reaches the ledger's chief (`ledger rung` records it `rung`),
and each minute `cos serve`'s `cos watchdog --auto` rings the chief with each open item whose ring is pending,
once a chief is reachable.
Their line for a chief not reached now reads `no live chief reached, so cos watchdog --auto rings its chief again, each minute in cos serve, until one is reached`, where it used to say the item waits for the chief's next start;
one whose Reason could not be read says `Reason could not be read, so whether its chief is live is unknown` instead of `no live chief reached`.
Both hold the ledger's `deliver.lock` from their `ledger ask` until their ring returns, and exit 1 having filed nothing when it cannot be opened; the watchdog never waits for it, and rings that ledger's items next pass.
A Claude Code chief that ran `/clear` is reachable at once: its ring also tries `chief.json`'s new `cleared`, the conversation its live process ran before its latest `/clear` or `/resume`, which Reason Network 0.12.17 keeps the chief's address keyed to until its next Reason tool call.
A `cos tell` or `cos flag` item filed before this build has no ring and is never rung again, and `cos promises`'s FIRED items and `cos handoff`'s requests still ring once.
