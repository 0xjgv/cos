# Repository Guidelines

Moved from `~/.utils` at 5cda6bf: the chief-of-staff test commands, verbatim.

- `bash test/cos-heartbeat.sh`: verify routine heartbeat actions, dependency waits and release/retry behavior, invalid dependency alerts, silence while healthy or when reads fail, the handled-line skip, and the `--board` lines.
- `bash test/cos-start.sh`: verify `cos-start` refusals before any change, `--dry-run` matching a real start, a failed launch rerun to one task, worktree and worker, and `COS_LEAD_CONFIG`.
- `bash test/cos-close.sh`: verify `cos-close` refusals (open PR, dirty worktree, missing fields) and the close order, never `-f` or a bare cleanup.
- `bash test/cos-evidence.sh`: verify `cos-evidence` accepts a valid file at the PR head and refuses a stale SHA, a failing criterion, a missing file, malformed JSON, a schema gap and another PR.
- `bash test/retro.sh`: verify `retro` records (window, metrics, lessons, PR counts, nulls when `gh` fails).
- `bash test/distill.sh`: verify `distill` skips an empty week, the dry run, that only a good run moves the cursor, and that distill itself opens at most 3 PRs of at most 150 changed lines from the session's manifest; it never runs `bypassPermissions`.
- `python3 test/cos-heartbeat-owner.py`: verify one heartbeat per ledger, independent ledgers, owner inspection and restart after exit.
