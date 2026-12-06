Account failover is gone: `cos serve` no longer moves a lead or chief whose Claude account hit its usage cap onto the next account.
`cos failover` now prints the command list and exits 2, `cos machine --write --auto-failover` is refused as an unknown option, and `COS_AUTO_FAILOVER` is no longer read.
A capped lead or chief now stays where it is until its account's cap resets; then the chief or you tell it to carry on, or you start the work again on another account with `cos start --account <name>`.
A `machine.json` that still holds `auto_failover` reads as before, and the next `cos machine --write` drops the key.
`cos serve` removes the `.sweeps/failover` stamp at start, so `cos doctor` does not report it as a late loop.
`<state root>/.sessions/failover.json` and each ledger's `chief.reopen.lock` are no longer read or written, and nothing deletes them.
Before updating a machine,
switch failover off there with `cos machine --write --auto-failover off` and wait until no `cos failover` process runs (`pgrep -f failover.py` prints nothing): the new `cos restart-stale` no longer takes `chief.reopen.lock`,
so an old failover pass still moving a chief could type into the same pane.
Automatic revive is gone: `cos serve` no longer runs `cos revive --auto` each minute, so nothing reopens a dead lead, chief or asker by itself.
`cos revive --auto` now prints the usage and exits 2, `cos machine --write --auto-revive` and `--auto-chief-revive` are refused as unknown options, `COS_AUTO_REVIVE` is no longer read, and `cos chief` no longer reads `COS_CHIEF_REVIVE`.
`cos revive [--all] [--dry-run]` by hand works as before, and a PR wake still resumes the gone lead it is for.
A dead lead now stays down until someone runs `LEDGER_DIR=<ledger> cos revive` (or `cos start --recover <task>` for a lead killed before it wrote a transcript).
A dead chief stays down until someone runs `cos chief` in its repo, in a Rex pane, which resumes its last conversation and opens the asker beside it.
A dead asker stays down until someone runs `LEDGER_DIR=<ledger> cos asker` in a Rex pane beside the chief.
A `machine.json` that still holds `auto_revive` or `auto_chief_revive` reads as before, and the next `cos machine --write` drops them.
`cos serve` removes the `.sweeps/revive` stamp at start, so `cos doctor` does not report it as a late loop.
`<state root>/.sessions/revives.json`, `chief-revives.json`, `asker-revives.json`, their `.lock` files and `revive-all-leads-since` are no longer read or written, and nothing deletes them.
Before updating a machine, switch the revive off there with `cos machine --write --auto-revive off` and wait until no `revive.py --auto` process runs: a reopen an old pass started could otherwise reach a new `cos chief` that no longer refuses to join a chief that came back meanwhile.
The watchdog's quiet-lead ladder is gone: `cos watchdog --auto` no longer nudges a lead with no PR that went quiet, tells its chief, or pops you up.
It keeps its PR pass unchanged: it subscribes a PR task's lead whose push went unseen, and files and rings the chief with a PR wake no live session takes.
`cos watchdog` alone prints only what that pass would do, and `auto_watchdog` and `COS_AUTO_WATCHDOG` switch it as before.
A quiet lead with no PR now stays quiet until the chief or you look: `cos board` marks a pane with no Rex status update for `COS_HUNG_MIN` minutes hung.
`<state root>/.sessions/watchdog.json` loads as before: the ladder's keys in an entry (`gen`, `nudged`, `incident`) are no longer read or written, and go when the task ends.
No upgrade order is needed for the watchdog: an old pass mid-nudge sends at most one more message.
