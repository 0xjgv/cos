After a reboot or any unclean kill, `cos revive --auto` brings back each Claude Code chief and lead it tracks by itself, PR leads included.
It resumes a lead whose task is active, in review or blocked, with a PR or not, once it died uncleanly, unless `effects.refusal` objects (a merged, closed or unread PR, a clean exit, Reason elsewhere or unread), which it now asks like every other resume path.
Its clock starts at the upgrade: it counts only a transcript written since its first pass (`.sessions/revive-all-leads-since`, not the older `revive-since`), so a lead that died before then stays down.
A lead that last wrote its transcript before the machine booted died with it: it comes back at the first pass that can read Rex, Reason, the process table and its ledger, with no 3-minute wait and a note that the machine restarted and that what it had running died.
A chief that last wrote before the boot, that a pass before the boot saw live and none saw dead, died with the machine too: it comes back so without lead mail while its ledger has a task active, in review or blocked, after the 3-minute wait, in which Rex may resume it itself;
a chief seen dead before the boot, or never seen live, still waits for lead mail.
An `--auto` record from before the boot is dropped, so its tries count from the boot, and a pass that cannot read Rex decides nothing for the chief either.
A WAKE delivered to a session that died before it answered is printed again by its resume's `SessionStart` hook, with a new ack timer, unless the session started with that WAKE.
`rex-agents status --all` gets 60 s instead of 10 in the per-minute supervisors `cos serve` runs (`cos revive`, `cos watchdog`, `cos failover` and `cos restart-stale`, each with `--auto`), and still 10 s for a reader someone waits on, such as `cos board`;
its failure says why (timed out, its exit status and stderr, or no worker list) above each caller's own line.
`cos revive` reports a lead that rex-agents refuses because another reviver reopened it meanwhile (`already has a Rex pane`) as live, not failed, and `deliver`'s resume of such a lead answers `unknown`, so its WAKE is offered again rather than handed on.
