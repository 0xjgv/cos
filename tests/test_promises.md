`tests/test_promises.py`: `cos promises` (`cos/bin/promises.py`) and the `when` grammar (`cos/bin/when.py`),
run in this process on the real ledger over temp ledgers,
with Reason,
the chief's session registry and Restate's ingress (`PR.get`) faked,
the test's own `wakes.db` under its scratch state root,
and the clock,
the load average and `cos queue` patched.
A promise on a task fires once when the task ends: held under `cos` before, one item on the request for the driver from `cos`, keyed `fired:<req>`, holding `FIRED <req>: <text> (when <terms>)`, and one ring to the live chief at its address now, after which the request waits on the driver;
a second pass, a pass after the chief answers the item, and a pass that read the board before another fired, file and ring nothing.
A time term fires at its second and not one second before.
With no live chief the item waits open in the inbox for the driver, the output says so, and the next pass files nothing.
A chief that restarted between filing and firing, each pass its own `cos promises --auto` process, gets the ring at the conversation and address it has when the promise fires.
A PR term fires once its PR object reads it merged or closed (an owner and repo in capitals read by their lowercase key), and a PR whose read fails is printed as unread and does not hold.
A PR with no PR object, or one never read, is printed as unread under `--auto`, its reason `no PR object: run cos watch <url> so cos reads it`, and does not hold.
`queue<N` counts only ready and stalled items, `leads<N` only open tasks with a lead, a request with one left out by the pass and the ledger alike, `load<N` the 1-minute load average, and each fires on its condition;
`cos queue` unreadable (a `wakes.db` that cannot be read) does not hold, its line naming the file and the cause.
Every term must hold.
A term on another ledger's task fires once that task ends, the ledger's name dotted (`cos-y.codex`), and one on a ledger removed since it was filed is printed as unread.
In `cos-app.codex`, a symlink to another disk's `cos-app` whose `build` was dropped, `cos-app/build` waits on the `cos-app` beside the symlink, whose `build` is active, and fires once that one is done.
A blocked task's `wait_for` fires once its task ends, keyed `fired:<task>`, holding `FIRED <task>: <wait_for> is done; set <task> active, clear wait_for and tell its lead.`, with one ring, after which the read-only pass prints it `fired already`;
a dropped one holds `FIRED <task>: <wait_for> was dropped; decide whether <task> still applies, and tell its lead.` instead.
A `wait_for` left on a task no longer blocked never fires, nor does a pass that read the board while it was blocked.
A `wait_for` between two 63-character task names fires once, under a key the ledger takes, and a task named `123` fires (its inbox item keyed `fired:123`).
Each fire is the ledger's one write (`ledger fire`), so a change made after the pass read the board files and rings nothing: a `when` set again just before the write (the old trigger passed, the new one in 2099) fires nothing then and fires the new one once at its time;
a `when` cleared and set again to the same terms just before the write, which have not held since, fires nothing until they hold;
a request a child finished since reads `done` and fires nothing;
a task term reopened since fires nothing, one named by the ledger's own name (`cos-x/build`) too, and by `cos-X/build` where the volume folds case.
Where it does, the read-only pass judges `cos-X/build` on its own board and reads no second one; a case-sensitive volume skips that case.
Each fire judges its terms on fresh reads just before it: two `queue<2` promises the pass judged due on one PR waiting fire one, the second's fresh read finding three.
The item's text and its ring are the ledger's as it writes: a request's text edited, and a `wait_for` task done, then reopened and dropped, just before the write file `Deploy B` and `was dropped`.
One ledger's reads never stand for the next's: `queue<2` in `cos-x` waits on the three PRs its own read finds, not the one `cos-a` read before it.
A task given a new `wait_for` before the chief answered its last item has that item closed by the set (`superseded: wait_for set again`), fires nothing until the new task ends, then files one, which the inbox and a keyed `ledger ask` find.
An open item on another task holding the key a promise fires under stays open, the pass prints `not fired: Key fired:<req> is on open item ...` for that promise and still fires the ledger's next wait.
A task unblocked with its `wait_for` cleared, its dependency reopened and blocked on it again fires again once the dependency ends again, and a request given a new `when` after it fired fires again once.
A ledger whose lock another process holds gives up at the pass's `ledger` time limit (patched to 1 second) once, not once per due item, prints `ledger fire failed, so <ledger>'s other fires wait for the next pass` and lets the next ledger fire in that pass, then fires both once the lock is free.
The read-only pass prints `would fire` and writes and sends nothing; an unreadable ledger is one line and the others still fire; bad usage is refused with exit 2.
The grammar parses each kind of term to its value (a task, a task in another ledger, a PR URL as its change key, a time with or without seconds, `queue<N`, `leads<N`, `load<N`),
a dotted ledger name,
a ledger name as long as a directory's (a 71-character `cos-<repo dir>.claude`, 255 characters),
a PR URL pasted with a trailing `/`,
a sub-path,
a `#fragment` or a query as the PR's own key,
owner and repo in lowercase,
a term an earlier build stored (a zero-padded number of up to 20 digits, a dotted owner),
and counts as exact whole numbers (`queue<9007199254740993`, a 309-digit `leads<N`),
and refuses by name no term,
a request ID,
a bad date,
a non-UTC time,
an issue URL,
a change's compare key,
plain HTTP,
a cap below 1,
a fractional count,
`load<0`,
`load>4`,
a malformed task path,
a ledger name that starts with a dot (`../qa`, `.cos-y/qa`) or holds 256 characters,
and a PR URL with a `.` or `..` segment anywhere in its path (`/pull/12/../13`, `%2E%2e` too, `/o/../pull/12`, `/./r/pull/12`; `%2e%2e` as its repo is no term),
saying `a PR URL holds no . or .. segment`,
a PR URL holding a backslash (`#notes\text`, `/pull/12\files`, `/o/r\pull\12`),
saying `a PR URL holds no backslash`,
and PR 0,
saying `no PR is numbered 0`.
