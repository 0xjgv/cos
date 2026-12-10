One SQLite file per machine, `<state root>/wakes.db`, and a one-minute pass in `cos serve` replace Restate: restate-server, the `restate-sdk` dependency, `cos durable` and the orchestrator are gone, and every wake rule stays.
The wheel has no dependency and no server runs beside `cos serve`.
A hook writes only this machine's file, so a push, a session's end or resume and a stop no longer wait on a server, another machine's included.
Measured on the mini against a scratch state, 20 runs each before and five sets of 20 after: a Stop hook's median went from 181 ms to 59 ms, a SessionEnd's from 147 to 66 and a resume's from 254 to 62.
Each machine reads and wakes its own sessions' PRs.
The stop gate (`cos machine --write --stop-gate block`) now gates only the sessions of the machine whose `machine.json` sets it, where the orchestrator's setting gated every machine's.
A pass reads each PR and pushed branch whose read is due (every `COS_POLL_S`, or every `COS_POLL_HOT_S` by that PR's own state), fires its timers, delivers its wakes, end notices and closes through this machine's deliver, and makes its re-requests and pop-ups.
A wake a hook hands on (a clean session end, a `cos watch --take`) and the end notice of a merge you approve in `cos queue` go at a later pass of the loop, not at once.
`cos board`, `cos queue`, `cos watches`, `cos directory`, `cos pr`, the doctor's PR checks and `queue<N` read this machine's `wakes.db`, so they work on every machine and show the PRs of that machine's sessions.
On the machine that ran restate-server, update with `make install` from a clean clone of this build, into an absent `wakes.db`: the one supported path.
It runs `scripts/restate_cutover.py` first,
which reads restate-server's admin API once and writes into `wakes.db`,
in one transaction,
each PR not ended,
or ended under a week ago,
telling its end again to each session whose close its Owner left unfinished,
that has an entry of this machine (its Reason person is `machine.json`'s) and each branch's entries of this machine.
It writes nothing over a PR or branch a hook already wrote into `wakes.db`: that doc stays as it is, and the cutover names its key on a line, since Restate's entries, history, wake and end state for it are lost.
It ends with a `("Cutover", "restate")` row holding the counts it prints.
A wake pending at the cutover is offered again or has its ack timer armed, so none is left that no timer ends.
Then the installer's `cos install-launchd --refresh` retires `com.0xjgv.restate-server`, and the Restate data dir stays where it was.
With no admin answering, the cutover exits 1 where Restate ran or may have (its job loaded, `launchctl` unable to say, or its data dir present) and `wakes.db` holds no import, so `make install` stops before the retire: start restate-server, then run `make install` again.
`cos update` on that machine installs the new cos,
then stops at its refresh: `cos install-launchd` leaves a loaded restate-server job in place and exits 1 while `wakes.db` holds no cutover row,
and keeps its plist,
exiting 1 with the cause,
when `launchctl` cannot say whether it runs or its bootout leaves it loaded.
It names the fix: `python3 scripts/restate_cutover.py` from a checkout, then `cos install-launchd --refresh`.
Another machine gets no wakes until it installs this build, and each of its sessions comes back on its PRs by its next push, `cos watch` or `cos watchdog --auto`.
`cos durable` is gone and `cos wakes` runs one pass by hand.
`cos serve` starts each of its minute loops a minute after its last start, or at once when that one ran longer, where it waited a minute after each ended.
With no screen login, `cos install-launchd` prints a retired daemon's removal joined to its bootout (`sudo launchctl bootout system/<label> && sudo rm <plist>`), and the removal alone only when launchd says the job is not loaded.
`cos machine --write --orchestrator` is refused as a usage error, and an old `machine.json`'s `orchestrator` is dropped.
`cos serve --host-only` changes nothing, so an older `com.0xjgv.cos` still starts, and `cos install-launchd` copies no `COS_RESTATE_INGRESS` into its jobs.
`cos teammate host` runs no deliver requests: its cos-actions session logs the pop-ups another machine sends here and acts on none.
`cos doctor` drops its Restate and orchestrator checks and adds `wakes` (a `wakes.db` that does not read), `loop-lag` (no pass finished for 2 × `COS_POLL_S` while a read waits) and `loop-stuck:<hash>` (a PR or branch past due while the loop passes), which `--alert` pops up.
`cos board`'s `restate:` line reads `wakes:`, `cos watches` shows `wakes:<via>` and its JSON field `restate` is `wakes`, and `cos directory`'s `restate` lines and JSON section are `wakes`.
