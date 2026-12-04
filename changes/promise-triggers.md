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
Each fire is one ledger write, `ledger fire`, which composes the item from the ledger as it writes and files it only while the setting the pass judged still arms the trigger and it is due.
Setting a request's `when` or a task's `wait_for` again, to the same terms too, arms it again and closes the task's FIRED item still open.
`cos machine --write --auto-promises off` or `COS_AUTO_PROMISES=0` switches the loop off.
