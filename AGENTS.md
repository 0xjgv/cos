# Repository Guidelines

`cos` is the chief of staff's tools as one Python package (stdlib only, Python >= 3.11). The tools are Bash scripts in `cos/bin/`, shipped as package data and run by `cos/cli.py`; prompts live in `cos/agents/`. A script finds its siblings and prompts relative to its own path (`$(dirname "$(realpath "$0")")`), never through `~/.utils` or PATH, so the installed package is self-contained. Moved from `~/.utils` at 5cda6bf.

## Commands

- `make test`: every test below.
<<<<<<< HEAD
- `bash tests/cos-heartbeat.sh`: routine heartbeat actions, WAKE packets once per (sha, flags, threads), reviewer re-requests once per (sha, reviewer), dependency waits and release/retry behavior, invalid dependency alerts, silence while healthy or when reads fail, the handled-line skip, the `--board` groups read from the snapshot with no `gh` call, and `--board --all` (a section per ledger, one line for a ledger with no snapshot or no open task, no `gh` call or write; `--live` refreshes every ledger), and one cycle's call counts (one GraphQL call for one owner's PRs, one `who`, `heartbeat-sent.json` saved after each send), a task with bad data skipped with a `bad-data:` alert while the rest act, liveness and sends matched on the task's owner (`owner:` alerts, resume as the owner), alerts delivered once as inbox items and bells with retries and `cleared` answers, the loop never exiting on an alert, solo tasks (wake, gone, Codex hint, merged), and a lead's item popped up when no chief is live.
- `bash tests/cos-start.sh`: `cos start` refusals before any change, `--dry-run` matching a real start, a failed launch rerun to one task, worktree and worker, `COS_LEAD_CONFIG`, the cos version as the task's sha, the launching conversation as its owner, and `--code-mode` (mode field, launch variable, code-mode terms once, kept by `--recover`, refused with it).
- `bash tests/cos-close.sh`: `cos close` refusals (open PR, dirty worktree, missing fields) and the close order, never `-f` or a bare cleanup; cleanup as the task's owner conversation, refusing a missing or mismatched owner and keeping the worktree while the worker is open.
- `bash tests/cos-evidence.sh`: `cos evidence` accepts a valid file at the PR head and refuses a stale SHA, a failing criterion, a missing file, malformed JSON, a schema gap and another PR.
- `bash tests/retro.sh`: `cos retro` records (window, metrics, lessons, mode, PR counts, nulls when `gh` fails).
- `bash tests/distill.sh`: `cos distill` skips an empty week, the dry run, that only a good run moves the cursor, and that distill itself opens at most 3 PRs of at most 150 changed lines from the session's manifest; it never runs `bypassPermissions`.
- `python3.13 tests/cos-heartbeat-owner.py`: one heartbeat per ledger, independent ledgers, owner inspection and restart after exit; `--ensure` a no-op while healthy, a detached heartbeat that outlives its starter, a wedged owner replaced, concurrent ensures starting one, `--all` only for ledgers with open tasks.
- `python3.13 -m unittest discover -s tests -p test_chief.py`: exclusive chief launch, independent ledgers, the chief's ensured heartbeat surviving its quit and crash, a new chief's ensure a no-op.
- `python3.13 -m unittest tests.test_cli`: the dispatcher and the old names, `cos pr` from one GraphQL call, `cos prompt`, `cos doctor`, `cos install-launchd` (and `--heartbeat`), `cos watch`.
=======
- `bash tests/cos-heartbeat.sh`: routine heartbeat actions, WAKE packets once per (sha, flags, threads), reviewer re-requests once per (sha, reviewer), dependency waits and release/retry behavior, invalid dependency alerts, silence while healthy or when reads fail, the handled-line skip, the `--board` groups read from the snapshot with no `gh` call, and `--board --all` (a section per ledger, one line for a ledger with no snapshot or no open task, no `gh` call or write; `--live` refreshes every ledger), and one cycle's call counts (one GraphQL call for one owner's PRs, one `who`, `heartbeat-sent.json` saved after each send), and a task with bad data skipped with a `bad-data:` alert while the rest act.
- `bash tests/cos-start.sh`: `cos start` refusals before any change, `--dry-run` matching a real start, a failed launch rerun to one task, worktree and worker, `COS_LEAD_CONFIG`, the cos version as the task's sha, the terms in `x.terms.md` beside brief `x.md`, passed as `--append-system-prompt-file` (reused on a rerun, at the end of the brief when rex-agents lacks the flag or the brief already holds them), and `--code-mode` (mode field, launch variable, code-mode terms once, kept by `--recover`, refused with it).
- `bash tests/cos-close.sh`: `cos close` refusals (open PR, dirty worktree, missing fields) and the close order, never `-f` or a bare cleanup.
- `bash tests/cos-evidence.sh`: `cos evidence` accepts a valid file at the PR head and refuses a stale SHA, a failing criterion, a missing file, malformed JSON, a schema gap and another PR.
- `bash tests/retro.sh`: `cos retro` records (window, metrics, lessons, mode, PR counts, nulls when `gh` fails).
- `bash tests/distill.sh`: `cos distill` skips an empty week, the dry run, that only a good run moves the cursor, and that distill itself opens at most 3 PRs of at most 150 changed lines from the session's manifest; it never runs `bypassPermissions`.
- `python3.13 tests/cos-heartbeat-owner.py`: one heartbeat per ledger, independent ledgers, owner inspection and restart after exit.
- `python3.13 -m unittest discover -s tests -p test_chief.py`: exclusive chief launch, independent ledgers, heartbeat shutdown and recovery.
- `python3.13 -m unittest tests.test_cli`: the dispatcher, `cos pr` from one GraphQL call, `cos prompt`, `cos doctor`, `cos install-launchd`.
>>>>>>> origin/main
- `make package`, then `UV_TOOL_DIR=$tmp/tools UV_TOOL_BIN_DIR=$tmp/bin COS_HOME=$tmp/home make install`: a trial install that leaves PATH alone. Plain `make install` replaces the commands in `~/.local/bin`.

## Rules

- `cos` is the only installed command; the scripts in `cos/bin/` run through its subcommands. Write docs and prompts with the subcommands.
- Never run a heartbeat in loop mode against a real ledger under `~/.local/state/cos/`: it resumes, wakes, chases, re-requests reviewers and closes real leads. `cos board`, `cos pr` and `cos doctor` are read-only on GitHub and the ledger (`cos board --live` rewrites only the snapshot).
- One poller: `cos heartbeat` (`cos/bin/cos-heartbeat` holds the lease, `cos/bin/heartbeat.py` runs the cycle) reads PRs (`cos/bin/prstate.py`), writes `$LEDGER_DIR/pr-state.json` and wakes leads with `WAKE` packets. Leads and the chief never poll; keep it that way.
- Tests use Bash assertions, temp dirs and stubbed external commands (`ledger`, `gh`, `rex`, `rex-agents`, `claude`). New behavior gets a case that fails without it.
- Bump `__version__` in `cos/__init__.py` for each release; `cos start` records it as the task's `sha`.
