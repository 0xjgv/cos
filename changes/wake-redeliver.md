A session that answers a WAKE with a push after its ack timer (`COS_ACK_MIN`) ran out no longer gets that WAKE again seconds later: a push of another head than the missed wake's,
from the session it was delivered to,
as `cos claim-hook` sends it through the branch,
clears `missed` and any offer of that wake to another subscriber,
and makes that session,
unless it declined the PR,
the owner.
A push `Branch.promote` carries answers nothing: it may predate the wake.
A delivered wake's ack timer waits while the PR's last read has another wake key, firing again an ack delay later, so a read back at an earlier, delivered key no longer marks the session `no ack` and hands the later wake to the next subscriber;
its holder can still ack it, and once the reads come back to its key the timer hands it on as before.
While GitHub reads a conflicting PR's `mergeable` as `UNKNOWN` on the same head and base branch, as it does while it recomputes after the base moves, the PR keeps the conflict and the SHA it was read against, and such a read wakes nobody when the conflict is its only flag;
one with another flag too, a red CI say, settles and wakes as any read does.
