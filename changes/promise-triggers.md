A chief's promise now fires itself: `ledger request --promise --when "<terms>"` (or `ledger set <req> when=`) holds it with its trigger,
a task or another ledger's task ended,
a PR merged or closed,
a UTC time passed,
`queue<N`,
`leads<N` or `load<N`,
and `cos promises --auto`,
a new `cos serve` loop on every machine,
files one `FIRED` item for the chief and rings it once every term holds,
so a chief restart loses nothing.
A request waiting on its trigger reads `held` under `cos` on `cos board`, and a blocked task's `wait_for` fires the same way once its task ends.
Each fire is one ledger write, `ledger fire`, which files the item only while the trigger is still due and has not fired since it was set, so setting a `when` or `wait_for` again arms it again.
`cos machine --write --auto-promises off` or `COS_AUTO_PROMISES=0` switches the loop off.
