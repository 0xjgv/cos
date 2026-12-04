A session that answers a WAKE with a push after its ack timer (`COS_ACK_MIN`) ran out no longer has that push offer it the WAKE again.
A push of another head than the missed wake's, from the session it was delivered to, as `cos claim-hook` sends it through the branch, clears `missed` and any offer of that wake to another subscriber.
A push `Branch.promote` carries does not answer a missed wake: it may predate the wake.
