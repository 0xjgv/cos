# cos

The chief-of-staff tooling, moved from `~/.utils` at 5cda6bf. The sections below are copied verbatim from its README.

## Agent sessions

`ses` launches an agent session and, run bare, lists every session with what it
does. `alpha`, `beta`, `cos`, `cld` and `cdx` are shell functions for
`ses <name>`; arguments pass through to `claude` or `codex`. Prefix `work` to
use the work subscription: `work alpha`. Before it starts the agent, `ses`
prints one stderr line if the checkout it runs from is dirty or ahead of or
behind `origin/main`, such as
`ses: ~/.utils is 4 ahead, 5 behind origin/main, dirty`. It fetches for at most
3 s and adds `(not fetched)` when the fetch fails. The approach appended to `alpha`,
`beta` and `cos` lives in `agents/<name>.md`. `cos` keeps its state in a
[ledger](https://github.com/0xjgv/ledger) under
`${XDG_STATE_HOME:-~/.local/state}/cos/<session name>` and runs
`cos-heartbeat`, the board watcher behind each lead's own `pr-watch`. It
resumes a lead whose worker is gone, chases a silent one, sends a lead the open
events of a PR quiet for two hours or tells you it waits on review, and closes a lead whose PR merged or closed with
`cos-close <task>` (lead, worktree, task; it refuses an open PR or a dirty
worktree). It tells you once per push that a PR is ready for you to merge on
GitHub (a task with `after=<task>` waits for that task to finish), and wakes
`cos` only when one of those fails or an ask waits on you and the reminder fails. `LEDGER_DIR=<ledger> cos-heartbeat --board` prints
the board for zero tokens: one line per open task with its PR, checks, review,
threads, worker and next action. A worker is live while its rex-agents pane is
open in any Rex session, whichever chief launched it, so the board reads the same
from any shell. PRs of a repo whose owner is a logged-in gh account are read
with that account's token.

A lead reports done as data: `.cos/evidence.json` in its worktree (format in
`agents/lead.md`) holds the PR, the head SHA it tested and, per done criterion,
the command, exit code, output tail and verdict, plus assumptions and open
risks. `cos-evidence <task>` re-runs nothing; it prints `ok` only when that file
parses, matches the task's PR and its current head, and every criterion passed,
else one line per problem.

Leads keep ownership of their PRs when follow-up requests arrive. Their brief
names the starting revision, review scope and verified test runner. Existing-PR
maintenance reviews the assigned changes; a new feature reviews the full diff.
Detailed logs stay in evidence files, and messages carry decisions and changes.

Only one heartbeat may act on a ledger at a time.
`LEDGER_DIR=<ledger> cos-heartbeat --owner` reports the lock status, supervisor
PID, session and start time. A second heartbeat fails before sending anything;
a different ledger is independent. The lease uses Python 3's file locking and
survives a supervisor crash while its worker still runs. `--board` remains
available during a watch.

For a shared failure, record its evidence and fix owner once in the ledger.
Affected leads compare their failing logs, reuse the diagnosis and keep doing
independent work. When a lead has nothing left until that fix lands, stop its
watcher and park it:

```sh
ledger set <lead> state=active  # if currently in review
ledger set <lead> state=blocked wait_for=<fix-task>
```

`cos-heartbeat` suppresses resumes, chases and PR notices for that task while its
dependency is open. Once the dependency is `done`, it wakes or resumes the lead.
The lead verifies the result and clears its own wait with
`ledger set <lead> state=active wait_for=`. The heartbeat never overwrites the
owner's newer state. Failed deliveries retry; a delivered wake stays quiet even
if the lead records progress before clearing the wait. Missing, dropped or
cyclic dependencies, or a wait still uncleared three cycles after delivery,
produce `dependency:<lead>` for the chief.
The `--board` output names the wait. `after=<task>` still only orders merge
notices; it does not park a lead. A task without a PR must be marked done by
its owner after verifying the result.

## Self-improvement

Leads and the chief record each correction as `ledger say <task> "lesson: …"`.
`retro [--since <time>]` prints one JSON line per closed task across every
ledger: the `~/.utils` revision it ran on, hours, blocked transitions, asks,
lessons and PR counts. `distill` runs on Saturday and Sunday at 10:00 through
launchd (`launchd/com.0xjgv.distill.plist`, loaded by `install.sh`). It feeds
the retros since its last good run to a headless Claude session on
`agents/distill.md`, which acts only on causes seen in several tasks and
commits one `distill-*` branch per cause on `~/.utils` or `~/.claude`. The
session runs with `dontAsk` and an allowlist of commands without push or PR
creation. `distill` then pushes and opens the draft PRs itself: at most 3 per
run, each at most 150 changed lines; it lists refused branches in the report.
You merge them. Reports and logs land in
`~/.local/state/cos/distill/<date>.{md,log}`. `distill --dry-run` prints the
prompt for the current window.

## Files

| File | Purpose |
|---|---|
| `bin/cos-heartbeat` | Background watcher that wakes `cos` when its ledger board needs it |
| `bin/cos-start` | Starts a `cos` lead: task, worktree, brief terms and launch in one rerunnable step; `--recover` relaunches a lead whose conversation is lost |
| `bin/cos-close` | Closes a `cos` lead whose PR merged or closed |
| `bin/cos-evidence` | Checks a lead's evidence file against its PR head |
| `bin/cos-gh` | Runs `gh` as the owner's account of a PR's repo when it is logged in |
| `bin/retro` | One JSON line per closed `cos` task, for `distill` |
| `bin/distill` | Weekend run that turns retros into draft PRs on `~/.utils` and `~/.claude` |
| `launchd/` | launchd job that runs `distill` on weekends |
| `agents/` | Approach prompts appended to agent sessions |
