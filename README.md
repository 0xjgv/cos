# cos

The chief of staff's tools, as one installed command. A chief (`cos chief`,
also used by `ses cos` in `~/.utils`) drives leads, each a Claude session in its own worktree with one
PR, and keeps their state in a [ledger](https://github.com/0xjgv/ledger) under
`${XDG_STATE_HOME:-~/.local/state}/cos/<session name>`. Moved out of `~/.utils`
at 5cda6bf so chiefs and leads run a versioned, checksummed release instead of
a live dotfiles checkout, like `ledger` and `s1r`.

## Install

Build and install from this checkout:

```sh
make test      # every test
make package   # dist/: cos-<version>-py3-none-any.whl, install.sh, checksums.txt
make install   # installs dist/ with `uv tool install --force` into `uv tool dir --bin`
cos doctor     # check the machine
```

`make install` honours `UV_TOOL_DIR`, `UV_TOOL_BIN_DIR` and `COS_HOME`, so a
trial install can go to a throwaway directory. Bump `__version__` in
`cos/__init__.py` for each local release: `cos start` records it on every task.

## Commands

| Command | What it does |
|---|---|
| `cos chief [<claude args>]` | Launches one interactive chief per ledger. On a conflict, prints the current owner's Rex location |
| `cos heartbeat [--once] [<handled-line>]` | Watches the ledger board and wakes the chief only when it needs it |
| `cos board` | The board once, one line per open task (`cos heartbeat --board`) |
| `cos start <lead> …` | Starts a lead: task, worktree, brief terms and launch in one rerunnable step; `--recover` relaunches a lead whose conversation is lost; `--code-mode` pilots Claude Code's Code Mode on one lead (`mode=codemode` on the task, kept by `--recover`, split out by `cos retro`) |
| `cos close <task>` | Closes a lead whose PR merged or closed |
| `cos evidence <task>` | Checks a lead's evidence file against its PR head |
| `cos retro` | One JSON line per closed task, for `cos distill` |
| `cos distill` | Weekend run that turns retros into draft PRs |
| `cos prompt <cos\|lead\|distill> [--chief ADDR]` | Prints a packaged prompt; `--chief` fills in `CHIEF` |
| `cos doctor` | Read-only check: cos, ledger and s1r versions, heartbeats per ledger, gh accounts, `rex`, `reason-network`, and that every cos command on PATH is this install. Exits 1 on a problem; warns about processes started under an old name |
| `cos install-launchd` | Installs the weekend `cos distill` launchd job |
| `cos version` | Prints the version |

The old names `cos-heartbeat`, `cos-close`, `cos-start`, `cos-evidence`, `retro`
and `distill` are installed too and take the same args with the same output,
for one release: running chiefs re-arm their heartbeats by them. Use the
subcommands in anything new.

Exit Claude or close only its Rex pane to release chief ownership. The heartbeat
started by that chief stops, and the next chief on the same ledger can start its
own heartbeat. Lead panes, worktrees and ledger entries survive. Closing a whole
Rex session closes the worker panes it contains.

When upgrading from an older launcher, end any heartbeat and chief for that
ledger in their own panes before starting a managed chief. An existing heartbeat
blocks the launch and its owner is printed. Older chiefs without a running
heartbeat are outside the managed lock.

## Heartbeat

The heartbeat is the board watcher behind each lead's own `pr-watch`. It
resumes a lead whose worker is gone, chases a silent one, sends a lead the open
events of a PR quiet for two hours or tells you it waits on review, and closes
a lead whose PR merged or closed with `cos close <task>` (lead, worktree, task;
it refuses an open PR or a dirty worktree). It tells you once per push that a
PR is ready for you to merge on GitHub (a task with `after=<task>` waits for
that task to finish), and wakes the chief only when one of those fails or an
ask waits on you and the reminder fails. `LEDGER_DIR=<ledger> cos board` prints
the board for zero tokens: one line per open task with its PR, checks, review,
threads, worker and next action. A worker is live while its rex-agents pane is
open in any Rex session, whichever chief launched it, so the board reads the
same from any shell. PRs of a repo whose owner is a logged-in gh account are
read with that account's token (`cos/bin/cos-gh`).

A lead reports done as data: `.cos/evidence.json` in its worktree (format in
`cos prompt lead`) holds the PR, the head SHA it tested and, per done criterion,
the command, exit code, output tail and verdict, plus assumptions and open
risks. `cos evidence <task>` re-runs nothing; it prints `ok` only when that file
parses, matches the task's PR and its current head, and every criterion passed,
else one line per problem.

Leads keep ownership of their PRs when follow-up requests arrive. Their brief
names the starting revision, review scope and verified test runner. Existing-PR
maintenance reviews the assigned changes; a new feature reviews the full diff.
Detailed logs stay in evidence files, and messages carry decisions and changes.

Only one heartbeat may act on a ledger at a time.
`LEDGER_DIR=<ledger> cos heartbeat --owner` reports the lock status, supervisor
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

`cos heartbeat` suppresses resumes, chases and PR notices for that task while its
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
`cos retro [--since <time>]` prints one JSON line per closed task across every
ledger: the cos release it ran on (`sha`, `cos-<version>`; tasks started before
cos carry a `~/.utils` short sha), hours, blocked transitions, asks, lessons and
PR counts. `cos distill` runs on Saturday and Sunday at 10:00 through launchd
(`cos install-launchd` installs the job). It feeds the retros since its last
good run to a headless Claude session on `cos prompt distill`, which acts only
on causes seen in several tasks and commits one `distill-*` branch per cause on
this repo (`$COS_SRC`, default `~/Code/cos`) or `~/.claude`. The session runs
with `dontAsk` and an allowlist of commands without push or PR creation.
`cos distill` then pushes and opens the draft PRs itself: at most 3 per run,
each at most 150 changed lines; it lists refused branches in the report. You
merge them. Reports and logs land in `~/.local/state/cos/distill/<date>.{md,log}`.
`cos distill --dry-run` prints the prompt for the current window.

## Files

| File | Purpose |
|---|---|
| `cos/cli.py` | The `cos` command and the old-name entry points; `prompt`, `doctor`, `install-launchd` |
| `cos/bin/` | The tools, Bash scripts run from the installed package |
| `cos/agents/` | Prompts: `cos.md` (the chief), `lead.md` (terms appended to each lead's brief), `distill.md` |
| `cos/launchd/` | The distill launchd job template |
| `tests/` | Bash tests per tool and `test_cli.py` for the command |
| `scripts/package.sh`, `install.sh` | The release: wheel, installer and checksums |
| `scripts/release.sh`, `.github/workflows/release.yml` | Tag and publish, for when cos has a GitHub remote |
