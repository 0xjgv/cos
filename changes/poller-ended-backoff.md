A PR leaves its owner's poller once every subscriber has been told it merged or closed, not 7 days later at `PR.prune`, and a read of an ended PR removes it again, so the PRs ended before this build leave at their next read.
A reopened PR is read again when a subscriber pushes to it or runs `cos watch`; a reopen with neither goes unseen.
A read offers a wake to a subscriber whose offer of that wake went `failed` or unread again only after a backoff that starts at `COS_POLL_HOT_S` (60 s) and doubles up to an hour, kept in the PR's `backoff`;
meanwhile the next subscriber gets the wake in place of one whose offer failed, one whose offer went unread holds it outside a failover, and a failed pop-up is tried again at each read;
the subscriber's push, `cos watch`, live session start, delivery or ack, or a new wake key, starts it over.
The ack-timeout failover, the next subscriber and the pop-up do not wait on it.
