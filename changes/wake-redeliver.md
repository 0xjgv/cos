A session that answers a WAKE with a push after its ack timer (`COS_ACK_MIN`) ran out no longer gets that WAKE again seconds later.
A push of another head than the missed wake's now answers it: `missed` is cleared and the pusher, unless it declined the PR, owns it, so the next read of the new head wakes it as usual.
A push of the missed wake's own head, a `cos watch` and a `SessionStart` resume still get the missed packet.
A read back at a wake key already delivered now retires a later key's pending or missed wake, so its ack timer, a subscribe or a resume no longer hands out the packet of a state the PR has left.
While GitHub reads a conflicting PR's `mergeable` as `UNKNOWN` on the same head, as it does while it recomputes after the base moves, the PR keeps the conflict and the last read's base.
Such a read no longer drops a conflict-only wake, nor wakes the session for the PR's other flags alone.
