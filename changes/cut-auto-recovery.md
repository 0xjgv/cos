Account failover is gone: `cos serve` no longer moves a lead or chief whose Claude account hit its usage cap onto the next account.
`cos failover` now prints the command list and exits 2, `cos machine --write --auto-failover` is refused as an unknown option, and `COS_AUTO_FAILOVER` is no longer read.
A capped lead or chief now stays where it is until its account's cap resets; then the chief or you tell it to carry on, or you start the work again on another account with `cos start --account <name>`.
A `machine.json` that still holds `auto_failover` reads as before, and the next `cos machine --write` drops the key.
`cos serve` removes the `.sweeps/failover` stamp at start, so `cos doctor` does not report it as a late loop.
`<state root>/.sessions/failover.json` and each ledger's `chief.reopen.lock` are no longer read or written, and nothing deletes them.
Before updating a machine,
switch failover off there with `cos machine --write --auto-failover off` and wait until no `cos failover` process runs (`pgrep -f failover.py` prints nothing): the new `cos restart-stale` no longer takes `chief.reopen.lock`,
so an old failover pass still moving a chief could type into the same pane.
