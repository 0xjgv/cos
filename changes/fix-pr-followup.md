Every open PR a ledger task holds is read, and a wake no live session takes reaches the ledger's chief.
`cos watchdog --auto` now reads each open PR task's `PR` object once a pass through the ingress (`PR.get`),
on every machine,
and subscribes a PR task's lead when its `PR` object lists no entry for the lead's conversation (`via: ledger`, which `PR.subscribe` takes only for a conversation it lists no entry for),
unless a read found the PR merged or closed.
Before, a lead that ran `git push` in the background got its `cos claim-hook` before the push landed, so nothing subscribed it and its PR was never read (thumper-v0 #117 and #119, one of which went conflicting unseen).
A PR read open whose wake is `missed`, or flagged or ready to merge while its lead has no live pane and no other active subscriber owns it, files one inbox item to the driver per wake key and rings the chief until Reason delivers it or finds no live chief, unless the item is answered first;
before, only the human's pop-up heard of it, and a wake delivered to a lead that then died never set `missed` at all.
A subscriber the ack timer marked `no ack` is offered the PR's next wake key again; before, a live lead that missed one ack timer got no wake until it pushed, acked or resumed (cos#205).
`cos watches` flags an open PR row that a ledger task or a subscriber that has not declined follows, when its last read is missing (`never read`) or two polls old (`not read <age>`).
It no longer flags a pushed branch with no PR, or a PR an earlier build's lifecycle-only read found merged or closed, for its gone owner.
`cos board`'s first line names each open task whose PR was never read or not read in two polls; before, a never-read PR was left out of the oldest read.
