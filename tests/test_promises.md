`tests/test_promises.py`: `cos promises` (`cos/bin/promises.py`) and the `when` grammar (`cos/bin/when.py`),
run in this process on the real ledger over temp ledgers,
with Reason and the chief's session registry faked,
the test's own `wakes.db` under its scratch state root,
and the clock,
the load average and `cos queue` patched.
A promise on a task fires once when the task ends: held under `cos` before, one item on the request for the driver from `cos`, keyed `fired:<req>`, holding `FIRED <req>: <text> (when <terms>)`, and one ring to the live chief at its address now, after which the request waits on the driver;
a second pass, a pass after the chief answers the item, and a pass that read the board before another fired, file and ring nothing.
A time term fires at its second and not one second before.
With no live chief the item waits open in the inbox for the driver with its ring `pending`, the output says what rings it, and the next pass files nothing.
A chief that restarted between filing and firing, each pass its own `cos promises --auto` process, gets the ring at the conversation and address it has when the promise fires.
A request whose stored `when` an earlier cos wrote as a PR URL prints one `<ledger>/<req>: check failed: ValueError: <url>: a term names a task in this ledger: for a PR, the PR's task; for another ledger's task, file the promise there` line under `--auto`, stays held, and fires and rings nothing.
`queue<N` counts only ready and stalled items, `leads<N` only open tasks with a lead, a request with one left out by the pass and the ledger alike, `load<N` the 1-minute load average, and each fires on its condition;
`cos queue` unreadable (a `wakes.db` that cannot be read) does not hold, its line naming the file and the cause.
Every term must hold.
A blocked task's `wait_for` fires once its task ends,
keyed `fired:<task>`,
holding ``FIRED <task>: <wait_for> is done; run `ledger set <task> --if wait_for=<wait_for> --if state=blocked state=active wait_for=`, then tell its lead.``,
with one ring,
after which the read-only pass prints it `fired already`;
a dropped one holds `FIRED <task>: <wait_for> was dropped; decide whether <task> still applies, and tell its lead.` instead.
A `wait_for` left on a task no longer blocked never fires, nor does a pass that read the board while it was blocked.
A `wait_for` between two 63-character task names fires once, under a key the ledger takes, and a task named `123` fires (its inbox item keyed `fired:123`).
Each fire is the ledger's one write (`ledger fire`), so a change made after the pass read the board files and rings nothing: a `when` set again just before the write (the old trigger passed, the new one in 2099) fires nothing then and fires the new one once at its time;
a `when` cleared and set again to the same terms just before the write, which have not held since, fires nothing until they hold;
a request a child finished since reads `done` and fires nothing;
a task term reopened since fires nothing.
Each fire judges its terms on fresh reads just before it: two `queue<2` promises the pass judged due on one PR waiting fire one, the second's fresh read finding three.
The item's text and its ring are the ledger's as it writes: a request's text edited, and a `wait_for` task done, then reopened and dropped, just before the write file `Deploy B` and `was dropped`.
One ledger's reads never stand for the next's: `queue<2` in `cos-x` waits on the three PRs its own read finds, not the one `cos-a` read before it.
A task given a new `wait_for` before the chief answered its last item has that item closed by the set (`superseded: wait_for set again`), fires nothing until the new task ends, then files one, which the inbox and a keyed `ledger ask` find.
An open item on another task holding the key a promise fires under stays open, the pass prints `not fired: Key fired:<req> is on open item ...` for that promise and still fires the ledger's next wait.
A task unblocked with its `wait_for` cleared, its dependency reopened and blocked on it again fires again once the dependency ends again, and a request given a new `when` after it fired fires again once.
A ledger whose lock another process holds gives up at the pass's `ledger` time limit (patched to 1 second) once, not once per due item, prints `ledger fire failed, so <ledger>'s other fires wait for the next pass` and lets the next ledger fire in that pass, then fires both once the lock is free.
The read-only pass prints `would fire` and writes and sends nothing; an unreadable ledger is one line and the others still fire; bad usage is refused with exit 2.
The grammar parses each kind of term to its value (a task as its id, a time with or without seconds, `queue<N`, `leads<N`, `load<N`),
and counts as exact whole numbers (`queue<9007199254740993`, a 309-digit `leads<N`),
and refuses by name no term,
a request ID,
a bad date,
a non-UTC time,
a cap below 1,
a fractional count,
`load<0` and `load>4`;
a term holding `/` it refuses shows quoted and escaped when it holds a character that is not printable.
