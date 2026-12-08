A `cos tell` or `cos flag` whose ring reached no chief is rung again: both now file their item with `ledger ask --ring`,
its ring `pending` until one reaches the ledger's chief (`ledger rung` records it `rung`),
and each pass of `cos serve`'s `cos watchdog --auto` rings the chief with each open item whose ring is pending,
once a chief is reachable.
Their line for a chief not reached now reads `no live chief reached, so the next cos watchdog --auto pass that reads this ledger rings its chief`, where it used to say the item waits for the chief's next start;
one whose Reason `who` failed says `Reason could not be read, so its chief was not reached`,
one whose send Reason only queued `its chief went offline as it was rung (queued)`,
one whose chief moved during the lookup `its chief moved as it was rung, before any send`,
and one whose send failed `Reason failed, so whether its chief got it is unknown`,
each instead of `no live chief reached`.
Both hold the ledger's `deliver.lock` from their `ledger ask` until their ring returns,
and when it cannot be opened,
a ledger folder not made yet included,
they file the item unrung and print `not rung: its deliver.lock: <cause>, so the next cos watchdog --auto pass that reads this ledger and can take the lock rings its chief`.
For a ledger outside the state root, which the watchdog does not read, each such line ends `; it waits in the inbox for its chief's next start` instead.
The watchdog never waits for that lock, asks Reason once per conversation of the chief per pass for a ledger whose chief has no live address, and rings that ledger's items next pass.
`cos doctor` lists each item whose ring is pending,
as `<ledger>: inbox #<n> not rung yet (filed <age> ago)`,
from the ledgers under the state root `cos serve` reads,
and a ledger whose inbox it cannot read within 10 s,
or a folder or state root it cannot read,
a link that loops or leads nowhere and a state root that is no folder included,
as a line with its cause.
A Claude Code chief's registry entry with no `startedAt`,
one past what a time holds,
or one before the chief's process started (an earlier process's, under a reused pid),
now names no conversation of that chief,
for a ring,
a `cos decide` answer or `cos restart-stale`,
and a chief on another harness has no registry read;
a send to a conversation a chief process that ran it stops running while Reason looks it up, whatever Reason found, does not run, and its item waits for the next retry, while the watchdog goes on to the ledger's next item.
A pass of `cos watchdog --auto` that cannot read `rex-agents` still rings each pending item, from each ledger's inbox alone.
The retry does not reach a Claude Code chief idle after `/clear`: Reason Network 0.12.17 keys a session to the conversation it saw at its last Reason tool call, so the chief's new conversation has no address, and its rings stay pending, until the chief makes such a call or restarts;
cos never rings the conversation before the `/clear`, which may run elsewhere.
A `cos tell` or `cos flag` item filed before this build has no ring and is never rung again, and `cos promises`'s FIRED items and `cos handoff`'s requests still ring once.
