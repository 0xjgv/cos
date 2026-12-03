`tests/test_promises.py`: `cos promises` (`cos/bin/promises.py`) and the `when` grammar (`cos/bin/when.py`),
run in this process on the real ledger over temp ledgers,
with Reason,
the chief's session registry and Restate's ingress (`PR.get`) faked and the clock,
the load average and `cos queue` patched.
A promise on a task fires once when the task ends: held under `cos` before, one item on the request for the driver from `cos`, keyed `fired:<req>`, holding `FIRED <req>: <text> (when <terms>)`, and one ring to the live chief at its address now, after which the request waits on the driver;
a second pass, a pass after the chief answers the item, and a pass that read the board before another fired, file and ring nothing.
A time term fires at its second and not one second before.
With no live chief the item waits open in the inbox for the driver, the output says so, and the next pass files nothing.
A chief that restarted between filing and firing, each pass its own `cos promises --auto` process, gets the ring at the conversation and address it has when the promise fires.
A PR term fires once its PR object reads it merged or closed (an owner and repo in capitals read by their lowercase key), and a PR whose read fails is printed as unread and does not hold.
A PR with no PR object, or one never read, is printed as unread under `--auto`, its reason `no PR object: run cos watch <url> so cos reads it`, and does not hold.
`queue<N` counts only ready and stalled items, `leads<N` only open tasks with a lead, `load<N` the 1-minute load average, and each fires on its condition; `cos queue` unreadable (Restate's admin API down) does not hold.
Every term must hold.
A term on another ledger's task fires once that task ends, and one on a ledger removed since it was filed is printed as unread.
A blocked task's `wait_for` fires once its task ends,
keyed `fired:<task>:` and the first 12 hex digits of its `wait_for`'s SHA-256,
holding `FIRED <task>: <wait_for> is <state>; set <task> active, clear wait_for and tell its lead.`,
with one ring,
after which the read-only pass prints it `fired already`.
A `wait_for` left on a task no longer blocked never fires, nor does a pass that read the board while it was blocked.
A `wait_for` between two 63-character task names fires once, under a key the ledger takes.
The read-only pass prints `would fire` and writes and sends nothing; an unreadable ledger is one line and the others still fire; bad usage is refused with exit 2.
The grammar parses each kind of term to its value (a task, a task in another ledger, a PR URL, a time with or without seconds, `queue<N`, `leads<N`, `load<N`) and refuses by name no term,
a request ID,
a bad date,
a non-UTC time,
an issue URL,
plain HTTP,
a cap below 1,
a fractional count,
`load<0`,
`load>4` and a malformed task path.
