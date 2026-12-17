A push of another head than a PR's missed wake answers that wake whichever session pushes it, not only the session it was delivered to, so the pusher is no longer sent the wake of the head it just replaced.
The pusher, unless it declined, owns the PR, and the push moves the PR's next read to now, so a wake the new head needs goes to the pusher first, at the next pass instead of up to `COS_POLL_S` later.
A push of the missed wake's own head still gets the missed wake, and a push a branch's move onto its PR carries still leaves it alone.
