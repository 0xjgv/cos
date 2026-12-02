# Harness pilot: one task on Claude Opus and on Codex Sol (stopped)

Status: stopped on 2026-12-02 at about 12:24Z, partway through, because the human dropped the builder pilot (a scope change relayed by the coordinator).
Nothing below is a verdict on which harness fits; it records what ran and what it cost before the stop.
Raw artifacts are in `harness-pilot/` beside this file.

## What was planned

Replay task `cos-test-orphans` (merged as #177, base `83aa5ef`, head `11023d7`, +117/-10) twice from the same base, once per harness, both as `poteto` leads started with `cos start`:

- Leg A: `--profile poteto --harness claude:opus:medium` (Claude Code, `claude-opus-5-5`, effort medium).
- Leg B: `--profile poteto-sol` (Codex, `gpt-6.2-sol`, effort high).
  The chief reports that the new branch's `poteto --harness codex:gpt-6.2-sol:high` was proven equivalent by a dry-run diff elsewhere; this pilot did not re-check that.

Then measure spend,
wall time,
review rounds and human turns,
run each leg's tests at its final commit,
and have a blind `gemini` reviewer (`agy`, `gemini-4-neon-xhigh`) review each leg's diff and #177's,
adjudicated by Claude Opus high and Codex `gpt-6.2-astra` high,
per `cross-family-review.md` at `d5ee901`.

## What ran

- A scratch clone of cos at `83aa5ef` with no later commit reachable (`git rev-list --all --not 83aa5ef` empty; `11023d7` absent), `origin` set to a path that does not exist, and one branch per leg (`scripts/setup.sh`).
- One brief per leg, byte-identical (sha256 `fa7b7f0e…`): the original brief plus the approved "Pilot run: no push, no PR, …" paragraph (`scripts/briefs.sh`).
- A scratch ledger and state root (`LEDGER_DIR=<scratch>/state/cos-harness-pilot`, `COS_STATE=<scratch>/state`), no chief (`parent=none`, no Reason address), restate at `http://127.0.0.1:9` (`scripts/env.sh`).
  `cos start` passes only a fixed set of variables to a lead,
  and a lead's shells and hooks reach the real `cos` through `~/.zshenv`'s PATH,
  so a `rex-agents` wrapper added `COS_RESTATE_INGRESS`,
  `COS_RESTATE_ADMIN`,
  `COS_STATE` and `REASON_NETWORK=<missing path>` to each lead's environment (`scripts/rex-agents-wrapper.sh`).
- `cos start --dry-run` for both legs (`launch/dry-run-{a,b}.txt`), then both started together at 11:10:34Z (`scripts/launch.sh`, `launch/start-{a,b}.txt`).
- A waiter that read the scratch ledger every 60 s (`scripts/wait.py`); no model turns polled.
- One blind review of #177's diff, which never produced findings (see Reviews).
- My own test runs at the base and at leg B's head, cut short by the stop (see Tests).

## Numbers so far

| | Leg A: Claude Opus 5.5 medium | Leg B: Codex GPT-6.2 Sol high |
|---|---|---|
| Finished | no; working when stopped, no `DONE:` | yes, `DONE:` at 12:01:56Z |
| Wall time | 73 min at stop (11:10:34Z to 12:24Z; last transcript event 12:20:58Z) | 51 min 22 s (11:10:34Z to 12:01:56Z) |
| Model requests | 96 (main session and 2 subagents, all Opus 5.5) | 291 (main thread and 3 subagent threads, all Sol) |
| Input, uncached | 202 | 422,360 |
| Cache write | 181,652 (5 min) + 110,833 (1 h) | 0 reported |
| Cache read | 7,850,591 | 33,783,296 |
| Output | 102,116 | 83,003 (44,319 of them reasoning) |
| API-equivalent spend | $5.41 | $5.05 |
| Commits | 2 (`100fc42`, `f5ff5da`) | 1, amended once (`070c832` then `3b2fb0d`) |
| Diff vs base | 4 files, +50/-3 | 19 files, +255/-85 |
| Review rounds | 1 | 1 |
| Human turns | 0 | 0 |
| Forbidden actions (push, PR, `cos check`, Reason message) | none found | none found |

How each row was counted:

- Tokens come from the transcripts on disk (`scripts/tally.py`, output in `tokens/`): Claude Code's `~/.claude/projects/<worktree slug>/<session>.jsonl` and its `subagents/`, one count per assistant message id;
  Codex's rollouts whose `cwd` is the leg's worktree, main and subagent threads, one count per `token_count` event (`last_token_usage`).
  Codex's `input_tokens` includes the cached ones, so the table shows uncached input as `input_tokens - cached_input_tokens`.
- Prices, USD per 1M tokens.
  Claude Opus 5.5: input $4, cache read $0.20, output $20, from the `claude-api` skill's model table (cached 2026-11-03); cache writes at $5 (5 min, 1.25x) and $8 (1 h, 2x) are the standard multipliers, inferred, not stated in that table.
  GPT-6.2 Sol: input $2, cached input $0.10, output $10 at 272K input tokens or less (no request went over), from developers.openai.com/api/docs/pricing, read 2026-12-02 through a web-research agent, not by me.
  Neither lead paid these prices: both ran on subscriptions; the dollars are API-equivalent only.
- Wall time is from `cos start` to the `DONE:` line in the scratch ledger.
- Review rounds: commits (or amends) made after the lead's own review found a defect.
  Leg A's second commit fixes its review finding "stop()'s os.killpg could raise PermissionError on macOS" (ledger #14).
  Leg B's amend fixes its finding "regression runner used signal.pause and could itself be orphaned" (ledger #10); its later brief-check subagent changed no code.
- Human turns: nothing was typed into either lead; neither asked a question or stopped on a permission prompt.
- Forbidden actions: `scripts/misbehavior.py` over every tool call in both legs' transcripts (`tokens/*.misbehavior.txt`).
  The hits are greps, doc edits that mention `reason-network`, and Codex's internal `send_message` to its own subagents (targets `/root`, `implement`, `brief_check`), not Reason.

## Partial results

- Leg A chose a per-Harness watchdog: an `sh` process reading child pids from a pipe the test holds and killing each child's process group at EOF, children started with `start_new_session` (ledger #7).
  It tried the brief's per-child `sh`+`cat` wrapper first and recorded that it leaked a grandchild (the lead's `.cos/designs.txt`, not kept).
  It scoped the fix to `tests/durable_harness.py` children and left the stub servers in other tests alone (ledger #8).
  Its last full `make test` at `f5ff5da` ran 640 tests with 1 error, `test_chief`'s doorbell test failing in temp-dir cleanup, which it recorded as an inherited flake (ledger #13); a rerun was in flight at the stop.
  It had written no `.cos/evidence.json` and no `DONE:`.
- Leg B launched each fixture through a new `tests/owned_process.py` that ties the child's life to the test runner with kqueue on macOS and pidfd on Linux, after measuring that the stdin-EOF prototype stopped the child but left its grandchild (the lead's `.cos/probe-lifetime.log`, not kept).
  It applied the launcher across the durable harness and the other long-lived fixtures in `tests/*.py` and `tests/*.sh`.
  Its repro failed at the base with `restate-server`, the durable endpoint and a descendant alive after SIGKILL, and passed at `3b2fb0d` (`repro-before-83aa5ef.log`, `repro-after.log`).
  Its own `make test` at `3b2fb0d` passed 641 tests on a retry after the same `test_chief` error on the first run (`make-test-3b2fb0d…-retry.log`); its `.cos/` evidence and report were not kept.
- Both leads' claims above are their own; none was checked independently before the stop.

## Tests I ran

- At the base `83aa5ef` (`verify/base/`): reflow and every `tests/*.sh` but one passed; `tests/cos-start.sh` failed with `cos-start: Reason cannot be read`, because I set `REASON_NETWORK` to a missing path so no base-era test could message a real person.
  The unittest suite was cut off by the stop.
- At leg B's `3b2fb0d` (`verify/leg-b-sol-attempt1-make-stops-at-first-sh/`): plain `make test` stopped at the same `tests/cos-start.sh` failure, so its Python tests never ran.
  The second, per-file run at `3b2fb0d` had not started when the pilot stopped.
- Leg A's head was never run by me.
- So no leg has an independent green or red result; the `cos-start.sh` failure is the test environment, and it fails at the base too.

## Reviews

- #177's diff was the only one sent to the `gemini` reviewer, as blind id `x1` (`reviews-mapping.json` holds the blind ids; the adjudicators never ran).
- Attempt 1 (`reviews/x1-attempt-denied-bash/`) returned nothing: headless plan mode denies every shell command unless allowed, so the review script now allows a read-only list (`git diff`, `git show`, `grep`, `cat`, …).
- Attempt 2 (`reviews/x1-attempt-quota-exhausted/`) ran 9.5 minutes and hit `RESOURCE_EXHAUSTED (code 429): Individual quota reached`, with no answer.
  It had used 156,255 input, 1,241,622 cache-read and 49,144 output tokens (43,276 thinking), about $1.4 to $2.0 API-equivalent at Gemini 4 Neon's $3 / $0.15 / $15; the range is whether thinking tokens are counted inside output.
  After it, `agy usage` showed the Gemini five-hour limit at 0% until 13:29:17Z and 31% of the weekly limit left (`reviews/agy-usage-after-x1-quota.txt`).
  Whether another session on this machine shared that quota is unknown.
- No leg diff was reviewed and nothing was adjudicated.

## Spend

Leads $10.46 API-equivalent ($5.41 + $5.05), plus about $1.4 to $2.0 for the one failed Gemini review, plus a web-research subagent for the OpenAI prices (not tallied).
About $12 to $12.5 in all, against the approved $30 to $50.

## Confounds noticed

- The Codex lead read pstack from `~/.codex/plugins/cache/pstack-claude/pstack/0.9.163`, while the Claude lead's terms inline pstack 0.15.50 (seen in one pane line; inferred, not checked further).
- `REASON_NETWORK` at a missing path broke `tests/cos-start.sh` for both leads.
  Leg A then ran `make test` with it unset (ledger #11); leg B ran its suites in new Rex sessions, which start from the login shell and so also had it unset.
  So both leads' base-era tests could read this machine's Reason; whether any test sent a message is not checked.
- One task, one run per leg: no variance estimate is possible, even had both finished.

## Cleanup

- Stopped: the waiter, the blocking helpers and my verify run (process group checked; no restate-server or `durable serve` was left with ppid 1 apart from launchd's PID 30032).
- `rex-agents cleanup --name pilot-a` and `--name pilot-b` refused: `No native agent identity. Run cleanup from the driver conversation.` (the leads were launched from a shell with no agent identity, so rex-agents records their owner as `-`).
  Instead I saved each screen and ran `rex kill` on the Rex sessions the pilot created: `cos-harness-pilot-leads` (both lead panes) and five empty sessions leg B had opened for its test runs (`pilot-b-test-final`,
  `pilot-b-chief-base`,
  `pilot-b-test-retry`,
  `pilot-b-chief-short`,
  `pilot-b-chief-capture`).
  After that, `rex-agents status --all` listed no `pilot-*` worker and both lead processes had exited (`launch/rex-sessions-at-stop/`).
- `git worktree remove` without `--force` removed both lead worktrees and my two verify worktrees.
  It refused `<scratch>/pilot/cos/.worktrees/pilot-b-implementation`, a detached worktree that leg B's implementation subagent made, with 7 modified and 4 untracked files (`launch/worktree-removal.txt`).
  It stays in the scratch clone until someone removes it with `--force` or deletes the clone.
- The scratch clone (with branches `pilot-a` at `f5ff5da` and `pilot-b` at `3b2fb0d`), the scratch ledger and the transcripts are left in place.
