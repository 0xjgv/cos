After a reboot or any unclean kill, `cos revive --auto` brings back each Claude Code chief and lead it tracks by itself, PR leads included.
It resumes a lead whose task is active, in review or blocked, with a PR or not, once it died uncleanly, unless `effects.refusal` objects (a merged, closed or unread PR, a clean exit, Reason elsewhere or unread), which it now asks like every other resume path.
Its clock starts at the upgrade: it counts only a transcript written since its first pass (`.sessions/revive-all-leads-since`, not the older `revive-since`), so a lead that died before then stays down.
A lead that last wrote its transcript before the machine booted died with it: it comes back at the first pass that can read Rex,
Reason,
the process table and its ledger,
with no 3-minute wait and a note that the machine restarted and that what it had running died,
which a hand-run `cos revive` gives such a lead too.
A chief that last wrote before the boot, that a pass before the boot saw live and none saw dead, died with the machine too: it comes back so without lead mail while its ledger has a task active, in review or blocked, after the 3-minute wait, in which Rex may resume it itself;
a chief seen dead before the boot, or never seen live, still waits for lead mail.
An `--auto` record from before the boot is dropped, so its tries count from the boot, and a pass that cannot read Rex decides nothing for the chief either.
A WAKE delivered to a session that died before it answered is printed again by its resume's `SessionStart` hook, with a new ack timer, unless the session started with that WAKE.
An unclean end (Claude Code's `SessionEnd` reason `other`: a SIGTERM, which a restart or `pkill` sends first, or a closed pane) no longer hands the session's wakes on, which with no other subscriber popped up the human while `cos revive --auto` was bringing it back;
it keeps them as a SIGKILL does, and a wake it never answers goes on after `COS_ACK_MIN`.
`rex-agents status --all` gets 60 s instead of 10 in the per-minute supervisors `cos serve` runs (`cos revive`, `cos watchdog`, `cos failover` and `cos restart-stale`, each with `--auto`), and still 10 s for a reader someone waits on, such as `cos board`;
its failure says why (timed out, its exit status and stderr, or no worker list) above each caller's own line.
`deliver`'s resume of a lead closes its husk pane first,
as `cos revive` does: rex-agents refuses to resume a worker any pane is labelled with (`already has a Rex pane`),
and Rex restores a lead's pane after a reboot as a bare shell that keeps that label,
so that resume failed and the WAKE went on to the next session.
A resume that fails while the lead's pane runs lost to another resume: `cos revive` reports the lead live and `deliver` answers `unknown`, so its WAKE is offered again rather than handed on.
`cos start` sets a new task `active` once its launch succeeded, not the lead at its first `ledger set`: a lead killed before that call stayed `todo`, which `cos revive --auto` never resumes, after a boot either.
A lead killed before Claude Code wrote its transcript,
which `cos revive --auto` never acted on and a resume reopened to nothing,
is now relaunched as `cos start --recover` does,
as its task's owner,
after the 3-minute wait and through the same backoff,
cap and pop-up,
kept by task since each relaunch is a new conversation,
when its rex-agents record says it launched since `--auto` first ran;
`cos start --recover` relaunches such a conversation too, where it resumed it and reported nothing to recover.
