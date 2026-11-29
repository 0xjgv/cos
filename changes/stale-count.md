`cos durable status` prints, for each rule cos reads an earlier build's stored values through, how many values on this restate-server still need it, as `stale <rule>: <count> (<what the earlier build wrote>: <what it reads as>)`.
The rules are the three subscriber fields in `ingress.UPGRADES` (owner, person, cwd), subscriber entries the reader drops, the `popped` and `rerequested` marks still kept on a `PR`, and pendings with no `phase`, with no `tried`, or offered to a lead `Owner`.
A rule whose count is 0 on the orchestrator can be deleted, and the shortcut comments in `cos/durable/` now name the count that clears each one.
The count reads the `subscribers`, `pending`, `popped` and `rerequested` state of every `PR` and `Branch` in one admin query, and never changes the exit code.
