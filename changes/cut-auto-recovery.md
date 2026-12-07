Account failover is gone: `cos serve` no longer moves a lead or chief whose Claude account hit its usage cap onto the next account.
`cos failover` now prints the command list and exits 2, `cos machine --write --auto-failover` is refused as an unknown option, and `COS_AUTO_FAILOVER` is no longer read.
A capped lead or chief now stays where it is until its account's cap resets; then the chief or you tell it to carry on, or you start the work again on another account with `cos start --account <name>`.
A `machine.json` that still holds `auto_failover` reads as before, and the next `cos machine --write` drops the key.
`cos serve` removes the `.sweeps/failover` stamp at start, so `cos doctor` does not report it as a late loop.
`<state root>/.sessions/failover.json` is no longer read or written, and nothing deletes it.
Automatic revive is gone: `cos serve` no longer runs `cos revive --auto` each minute, so nothing reopens a dead lead, chief or asker by itself.
`cos revive --auto` now prints the usage and exits 2, `cos machine --write --auto-revive` and `--auto-chief-revive` are refused as unknown options, `COS_AUTO_REVIVE` is no longer read, and `cos chief` no longer reads `COS_CHIEF_REVIVE`.
`cos revive [--all] [--dry-run]` by hand works as before, and a PR wake still resumes the gone lead it is for.
No sweep reopens dead sessions on a timer any more; a PR wake still resumes the gone lead it is for, as before.
Any other dead lead now stays down until someone runs `LEDGER_DIR=<ledger> cos revive`.
For a lead killed before it wrote a transcript, run `LEDGER_DIR=<ledger> cos revive --dry-run`, run the `husk: rex --autostart=false block close ...` line it prints for that lead's restored pane, then `LEDGER_DIR=<ledger> cos start --recover <task>` from the chief that owns the task.
A dead chief stays down until someone runs `LEDGER_DIR=<the dead chief's ledger> cos chief` in a Rex pane (plain `cos chief` in the repo for its default ledger), which resumes its last conversation when run on the account that chief ran on and opens the asker beside it.
A dead asker beside a live chief stays down until someone runs `cd <chief.json's cwd> && env CLAUDE_CONFIG_DIR=<chief.json's config> COS_STATE=<the chief's state root> LEDGER_DIR=<ledger> cos asker`,
with `env -u CLAUDE_CONFIG_DIR` when `chief.json`'s `config` is null,
in a Rex pane beside the chief.
A `machine.json` that still holds `auto_revive` or `auto_chief_revive` reads as before, and the next `cos machine --write` drops them.
`cos serve` removes the `.sweeps/revive` stamp at start, so `cos doctor` does not report it as a late loop.
`<state root>/.sessions/revives.json`, `chief-revives.json`, `asker-revives.json`, their `.lock` files and `revive-all-leads-since` are no longer read or written, and nothing deletes them.
Before updating a machine, stop its old `cos serve`, so no old failover or revive pass runs into the new build.
Switching them off in `machine.json` is not enough: an old `cos serve` with `COS_AUTO_FAILOVER=1` or `COS_AUTO_REVIVE=1` in its own environment runs them whatever `machine.json` says.
With a LaunchAgent, run `launchctl bootout gui/$(id -u)/com.0xjgv.cos`, then update; the update's `cos install-launchd --refresh` loads the job again from its file, since it finds the job file running this cos.
With LaunchDaemons (no screen login), an admin runs `sudo launchctl bootout system/com.0xjgv.cos`, then you update, then the admin runs the `launchctl bootstrap` line the refresh prints.
Before updating, check that `pgrep -fl 'failover.py|revive.py --auto'` prints nothing.
Without that, the update's refresh restarts `cos serve` only after the new build is installed, and a pass that had already started runs on until it ends.
A chief reopen an old revive pass handed to Rex can still run `cos chief --resume` later, on the new build.
If the chief came back on that conversation meanwhile, that late `cos chief` joins it as a second process, where the old build refused it.
To spot one, look for a Rex session named after the ledger's directory (`cos-<repo>`) running `cos chief`, or a `chief.json` that lists two processes in `procs`.
Type `/exit` in the extra one; the chief keeps running in the other.
The watchdog's quiet-lead ladder is gone: `cos watchdog --auto` no longer nudges a lead with no PR that went quiet, tells its chief, or pops you up.
It keeps its PR pass unchanged: it subscribes a PR task's lead whose push went unseen, and files and rings the chief with a PR wake no live session takes.
`cos watchdog` alone prints only what that pass would do, and `auto_watchdog` and `COS_AUTO_WATCHDOG` switch it as before.
A quiet lead with no PR now stays quiet until the chief or you look: `cos board` marks a pane with no Rex status update for `COS_HUNG_MIN` minutes hung.
`<state root>/.sessions/watchdog.json` loads as before: the ladder's keys in an entry (`gen`, `nudged`, `incident`) are no longer read or written, and go when the task ends.
No upgrade order is needed for the watchdog: an old pass mid-nudge sends at most one more message.
