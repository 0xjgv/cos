`tests/test_restate_cutover.py`: `scripts/restate_cutover.py` run on the system `python3` as `make install` runs it,
against a fake admin SQL API on a free local port that answers `/query` with rows in the last Restate build's shapes,
a stub `launchctl` on PATH,
a scratch state root and HOME,
and `/Library/LaunchDaemons` at a scratch folder.
With machine.json naming this machine's person,
one SELECT carries into `wakes.db` the PRs not ended,
and those ended under a week ago,
that hold an entry of this machine,
and only those entries: an entry with no cwd takes its worktree,
one with no person its address's machine,
one an earlier build bound to a ledger task keeps its conversation,
and another machine's entry,
one naming no machine,
one with no conversation and a repeat are left out.
A PR keeps its last, no_checks, acks, decisions, ready, delivered, missed, notified, wake and its owner while that is one of its entries carried, and is read at the first pass while Restate's Poller holds it; its settle and backoff go.
A wake awaiting its ack, and one an earlier build stored with no phase, get their timers armed an ack delay on;
an offer in flight is kept to be made again, its footer naming the next;
a wake another machine's session holds gets its timer due at once;
a pending with no wake of its key is dropped, and its key leaves delivered.
Each Owner's wake and CI round land in the PR doc's `sessions` for its entries carried only, and every Owner's re-requests and ready pop-ups, with the PR's own older marks, in `rerequested` (a mark at the head kept over an older one read later) and `popped`.
An ended PR keeps its last, acks and told and telling of this machine's entries alone, and an entry told whose close its Owner left unknown before its last try, one that declined since, stays told and is being told again from the import, at its old told;
an entry whose close was delivered or tried REAPS times stays told;
and the PR keeps Restate's end and stays out of the reads, as Restate left it.
A branch keeps its entries of this machine, and its pointer only to a PR `wakes.db` holds after the import; a PR that ended a week ago or more, and a PR with only another machine's entries or none naming a machine, are left out.
The `("Cutover", "restate")` row and the printed lines hold the exact counts, a row with no JSON counted unreadable, and the PR left to another machine is named, then the supported path; the stop gate still owes the session its held wake.
The first pass makes the offer in flight again with its CI round 2 line and hands the other machine's wake on, while the armed timer waits; a pass past the ack delay sets its holder offline (no ack) and offers the wake to the next, and a wake with no one left goes missed.
The first pass also tells the ended PR's entry still being told its end, and the entry whose close was unfinished though it declined since, then asks each one's close before its bound, carrying how its notice went and its old told or telling as the close's end, and the PR ends at Restate's end.
A second run exits 0 with one line, sends no query and changes no row.
`CaseTests` runs the cutover on one case each.
A PR and a branch `wakes.db` already holds keep their docs as they are and gain nothing from Restate, while a PR and a branch it lacks import, the branch's pointer to the PR `wakes.db` holds included; the row counts the two as kept, and the output names each with its loss, then the supported path.
An ended PR keeps its decisions and acks, so a reopen at its head still refuses an approve, and a reject Restate recorded as reaching no one (told null) is stored told "", so no pass sends it.
A decline that names no machine stays whatever its conversation: when this machine's branch entry holds it, the branch's promotion wakes nobody;
when no entry of this machine does (a stranger's `cos unwatch`), its push after the import keeps it declined, so the PR's end tells and closes the other entry alone.
An ended PR keeps its end, so its first read, merged, tells a watcher whose `cos watch` after the end put it back in Restate's reads nothing, closes nothing and takes the PR out of the reads.
A PR Restate stopped reading at its end stays unread, so its reopen with no push or `cos watch` wakes nobody.
machine.json with no person exits 1 naming it and writes nothing.
With no admin answering: Restate never ran here exits 0 with one line after asking launchd for the gui and system jobs, and creates no `wakes.db`, on a Mac with no screen login (no gui domain, exit 112) too;
its launchd job loaded, `launchctl print` exiting neither 0, 112 nor 113, `<state root>/.restate` present, or the data dir a LaunchAgent or LaunchDaemon plist names present exits 1 naming why;
the import already in `wakes.db` exits 0 even with the job loaded.
