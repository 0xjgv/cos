A session that answers a WAKE with a push after its ack timer (`COS_ACK_MIN`) ran out no longer gets that WAKE again seconds later: a push of another head than the missed wake's,
from the session it was delivered to,
as `cos claim-hook` sends it through the branch,
clears `missed` and any offer of that wake to another subscriber,
and makes that session,
unless it declined the PR,
the owner.
A push `Branch.promote` carries does not answer a missed wake: it may predate the wake.
A delivered or retried wake's timer waits while the PR's last read has another wake key, firing again an ack delay later, so a read back at an earlier, delivered key no longer marks the session `no ack` and hands the later wake to the next subscriber;
its holder can still ack it, and once the reads come back to its key the timer hands it on as before.
A read of an open conflicting PR's `mergeable` as `UNKNOWN` on the same head and base branch,
as GitHub answers while it recomputes after the base moves,
now changes nothing but when the PR was last read,
so the PR keeps its conflict,
a session woken for `conflict+ci-failed` is not woken again for `ci-failed` alone,
and the next read is weighed against the one before it.
