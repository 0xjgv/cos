A session that answers a WAKE with a push after its ack timer (`COS_ACK_MIN`) ran out no longer gets that WAKE again seconds later.
A push of another head than the missed wake's, made after the wake went missed, now answers it: `missed` is cleared and the pusher, unless it declined the PR, owns it, so the next read of the new head wakes it as usual.
A push older than the missed wake, a push of its own head, a `cos watch` and a `SessionStart` resume still get the missed packet, and a wake missed before this release is answered by no push.
A stored wake now goes out only while the PR's last read has its key: an ack timer, a failed send, a `--take`, a session's end or its resume no longer hands out the packet of a state the PR has left, and a missed wake stays kept and goes out again once a read finds its key.
While GitHub reads a conflicting PR's `mergeable` as `UNKNOWN` on the same head and base branch, as it does while it recomputes after the base moves, the PR keeps the conflict and the SHA it was read against.
Such a read no longer drops a conflict-only wake, nor wakes the session for the PR's other flags alone.
A conflict alone wakes at once only when GitHub reads it `CONFLICTING`; one held through `UNKNOWN` settles like any other wake.
