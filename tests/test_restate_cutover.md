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
A PR keeps its last, no_checks, acks, decisions, ready, delivered, missed, notified, wake and its owner while that is one of its entries carried, and is read at the first pass; its settle and backoff go.
A wake awaiting its ack, and one an earlier build stored with no phase, get their timers armed an ack delay on;
an offer in flight is kept to be made again, its footer naming the next;
a wake another machine's session holds gets its timer due at once;
a pending with no wake of its key is dropped, and its key leaves delivered.
Each Owner's wake and CI round land in the PR doc's `sessions` for its entries carried only, and every Owner's re-requests and ready pop-ups, with the PR's own older marks, in `rerequested` (a mark at the head kept over an older one read later) and `popped`.
An ended PR keeps its last, acks and told and telling of this machine's entries alone, and an entry told whose close its Owner left unanswered or unknown before its last try is being told again from the import;
an entry whose close was delivered or tried REAPS times stays told;
so the PR, with an entry not yet told, is not ended and is read until each is.
A branch keeps its entries of this machine, and its pointer only to a PR `wakes.db` holds after the import, one written before it included; a PR that ended a week ago or more, and a PR with only another machine's entries or none naming a machine, are left out.
A PR or branch doc `wakes.db` already holds keeps its entries, wakes.db's own on a conversation both hold, and its fields, its pointer included, and gains the other entries and the fields it lacks;
one that holds a read of its own gains no field of a read, and the key of the pending it does not gain leaves delivered.
The `("Cutover", "restate")` row and the printed lines hold the exact counts, a row with no JSON counted unreadable, and the PR left to another machine is named; the stop gate still owes the session its held wake.
The first pass makes the offer in flight again with its CI round 2 line and hands the other machine's wake on, while the armed timer waits; a pass past the ack delay sets its holder offline (no ack) and offers the wake to the next, and a wake with no one left goes missed.
The first pass also tells the ended PR's entry still being told its end, and the entry whose close was unfinished, then asks each one's close before its bound, carrying how its notice went.
A second run exits 0 with one line, sends no query and changes no row.
`MergeTests` runs the cutover on one PR or branch per case, as Restate and `wakes.db` each hold it.
Each record of both stays: acks, sessions per conversation, re-requests (the one at the head standing), ready pop-ups and missed pop-ups.
Decisions keep one verdict per sha, the first, but never an approve over a reject, so `wakes.decide` still refuses an approve at a rejected head.
A reject Restate recorded as reaching no one (told null) is stored told "", so a pass sends nothing.
The newer read's fields stand, Restate's when it found the PR merged later, but an open read never replaces a merged one, newer or not; the older read's pending goes and its wake leaves delivered.
Restate's owner stays while `wakes.db`'s doc names none, unless that doc declined it.
An ended PR keeps its decisions and acks, so a reopen at its head still refuses an approve.
Told and telling cover the entries of both, so the end notice goes to each entry neither told, and the PR ends after.
A decline that names no machine stays when this machine's branch entry holds its conversation, so the branch's promotion wakes nobody.
machine.json with no person exits 1 naming it and writes nothing.
With no admin answering: Restate never ran here exits 0 with one line after asking launchd for the gui and system jobs, and creates no `wakes.db`, on a Mac with no screen login (no gui domain, exit 112) too;
its launchd job loaded, `launchctl print` exiting neither 0, 112 nor 113, `<state root>/.restate` present, or the data dir a LaunchAgent or LaunchDaemon plist names present exits 1 naming why;
the import already in `wakes.db` exits 0 even with the job loaded.
