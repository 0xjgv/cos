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
| `cos chief [<claude args>]` | Launches one interactive chief per ledger, after `cos heartbeat --ensure`. On a conflict, prints the current owner's Rex location |
| `cos chief-address` | The live chief's Reason address. The chief's SessionStart hook records its Claude session in `$LEDGER_DIR/chief-address.json` (`cos start` records its address too); Reason resolves that session to its current address, which moves when the chief restarts. The record carries the chief's `chief.lock` lease token, so a record from an ended chief never resolves. Exits 1 with the reason when no chief is live or the lookup fails; the dead address is reported, never printed as live. Leads resolve the chief through it at send time |
| `cos heartbeat [--once] [<handled-line>]` | Watches the ledger board and wakes the chief only when it needs it |
| `cos heartbeat --ensure [--all]` | Starts the ledger's heartbeat detached unless a healthy one runs; replaces a wedged one. `--all`: every ledger under `~/.local/state/cos` with an open task or inbox item |
| `cos watch <PR url> [--take]` | From a plain agent session (no chief): adds the PR to the shared `solo` ledger under this session's Reason name and conversation, and ensures its heartbeat; `--take` takes over another session's watch |
| `cos unwatch <PR url>` | Ends a watch |
| `cos board [--live]` | The board from the heartbeat's snapshot, no GitHub call (`cos heartbeat --board`); `--live` reads GitHub first |
| `cos board --all [--live]` | Every chief's board on this machine: one section per ledger beside `$LEDGER_DIR` (else under `~/.local/state/cos`), no GitHub call and no write; `--live` refreshes each ledger's snapshot first |
| `cos pr <lead\|number\|PR url>` | One PR's live state from one GraphQL call: head, mergeable, checks, review, open threads, ledger fields, flags and the last wake. Read-only |
| `cos start <lead> …` | Starts a lead: task, worktree, terms and launch in one rerunnable step, the terms as the lead's appended system prompt (`x.terms.md` beside brief `x.md`, or the end of the brief when rex-agents lacks `--append-system-prompt-file`); `--recover` relaunches a lead whose conversation is lost; `--code-mode` pilots Claude Code's Code Mode on one lead (`mode=codemode` on the task, kept by `--recover`, split out by `cos retro`) |
| `cos close <task>` | Closes a lead whose PR merged or closed |
| `cos evidence <task>` | Checks a lead's evidence file against its PR head |
| `cos retro` | One JSON line per closed task, for `cos distill` |
| `cos distill` | Weekend run that turns retros into draft PRs |
| `cos prompt <cos\|lead\|distill> [--chief ADDR]` | Prints a packaged prompt; `--chief` fills in `CHIEF` |
| `cos doctor` | Read-only check: cos, ledger and s1r versions, heartbeats per ledger, gh accounts, `rex`, `reason-network`, and that `cos` on PATH is this install. Exits 1 on a problem; warns about a heartbeat or process started by an old install's command, and about an old command still on PATH |
| `cos install-launchd [--heartbeat]` | Installs the weekend `cos distill` launchd job; `--heartbeat` installs the job that runs `cos heartbeat --ensure --all` at login and every 5 minutes, with the installing shell's PATH |
| `cos version` | Prints the version |

Exit Claude or close only its Rex pane to release chief ownership. The heartbeat
keeps running: it belongs to the ledger, not the chief, and the next chief's
`cos heartbeat --ensure` finds it healthy and leaves it. Lead panes, worktrees
and ledger entries survive. Closing a whole Rex session closes the worker panes
it contains.

`cos start` records the launching conversation on the task (`owner=claude-code:<id>`
or `codex:<id>`). rex-agents lets only that conversation resume or close the
lead's worker, so `cos close` and the heartbeat act as it, even after that chief
is gone. A task with no owner field (started before it) is never resumed, woken
or closed by name: `cos close` refuses it and the heartbeat raises `owner:<task>`
until the chief sets it.

## Heartbeat

The heartbeat is the one poller. Leads do not watch their PRs and the chief
does not ask them for status. Every cycle (`COS_HEARTBEAT_INTERVAL`, 300
seconds) it reads every open task's PR (`cos/bin/prstate.py`), one
`gh api graphql` call per repo owner and 20 PRs (a PR whose read fails fails
alone), and derives each PR's state: head, mergeable, merge state,
review decision, requested reviewers, unresolved threads, check rollup, the
actionable flags and the next action. The same function backs `cos pr`. The
cycle itself runs in `cos/bin/heartbeat.py`: it reads `reason-network who` at
most once for all its messages, and `heartbeat-sent.json` once. It saves that
file atomically right after each send or resume, so a killed heartbeat does not
repeat one, and once at the end of the cycle for its other marks. A task (or
inbox item) with data it cannot read, such as a malformed timestamp, is skipped
with a `bad-data:<id>` alert; the rest of the cycle still acts.

**Snapshot.** The cycle writes those states to `$LEDGER_DIR/pr-state.json`
with `checked_at`. `LEDGER_DIR=<ledger> cos board` reads it with no GitHub
call, so it is as old as the heartbeat's last cycle (5 minutes while it runs;
older if it stopped); its first line prints the age. It groups each open task
under needs the human (ready to merge, held by `after=`, or waiting on review
with the head's age), leads working (woken and not pushed since, CI running,
no PR yet) and quiet (waiting on a dependency, worker gone, read failed), then
since last look: PRs that merged or closed and reviewers it re-requested in
the last 24 hours. `cos board --live` refreshes the snapshot first.

**Every chief.** `cos board --all` prints one section per ledger, a directory
with `events.jsonl`, in the parent of `$LEDGER_DIR` (else
`${COS_STATE:-${XDG_STATE_HOME:-~/.local/state}/cos}`): a `== <chief> (<ledger
dir>)` line, then that ledger's board, or `no ledgers under <dir>` when it
finds none. A ledger with no open task prints `no open tasks`. A ledger with
no `pr-state.json` (its heartbeat is older than 0.2.0 or not running) prints
one line saying so; the rest still print. It reads snapshots only. `cos board
--all --live` refreshes every ledger's snapshot first.

`pr-state.json` (other tools may read it; `schema` changes only on an
incompatible change):

| Field | Meaning |
|---|---|
| `schema` | `1` |
| `checked_at` | UTC time of the cycle that wrote it, `YYYY-MM-DDTHH:MM:SSZ` |
| `cycle` | Id of that cycle; an entry is fresh when its `cycle` equals this |
| `prs.<task>` | One entry per task, open or ended in the last 7 days |
| `.task`, `.lead`, `.task_url` | The ledger task, its lead and its `pr` field |
| `.state` | `OPEN`, `MERGED` or `CLOSED` |
| `.number`, `.title`, `.url`, `.branch`, `.sha` | The PR and its full head SHA |
| `.base`, `.base_sha` | The base branch and its SHA |
| `.mergeable`, `.merge_state`, `.review` | GitHub's mergeable, mergeStateStatus and reviewDecision (`NONE` when null) |
| `.requested` | Logins and team slugs with a pending review request |
| `.threads[]` | Unresolved threads: `id`, `path`, `line`, `author`, `body` (first line), `url`, `seen` (newest non-author comment id), `reply` (`<login>: <first line>` of it, or empty) |
| `.checks` | `rollup` (GitHub's state), `pass` (count), `failed[]` (`name`, `url`), `pending[]` (names) |
| `.updated_at`, `.committed_at` | The PR's last activity and its head commit's date |
| `.flags` | Subset of `conflict`, `ci-failed`, `changes-requested`, `review-threads`, in that order |
| `.ready` | Approved or no review required, checks green, mergeable, no open threads |
| `.next` | `close`, `lead fixing`, `CI running`, `human merges` or `waiting on review` |
| `.rerequest` | Logins the heartbeat should re-request now |
| `.wake_key` | `<sha>/<flags>/<thread ids+seen>`, then `/<base sha>` while it conflicts: what a wake was sent for |
| `.read_failed` | `true` when the last read failed; the rest is the previous good entry, under its old `cycle` |

Wakes and re-requests sent are kept in `$LEDGER_DIR/heartbeat-sent.json`
(`<pr url>:wake`, `<pr url>:woken-at`, `<pr url>:rerequested:<login>`).

**Wake rule.** The actionable flags are `conflict` (mergeable is
CONFLICTING), `ci-failed`, `changes-requested` (a review requested changes on
the current head) and `review-threads` (unresolved threads). When they are
non-empty and differ from the last wake for that head SHA, flags and set of open
threads, the heartbeat sends the lead's live Reason session one message, the
work packet:

```
WAKE conflict+ci-failed · PR #12 @ 03ffe30
conflict: feat conflicts with main @ 9c1d2e4
failed: tests https://github.com/o/r/actions/runs/1/job/2
  <the failed job's last log lines, 15 at most>
thread: a.py:3 alice: rename this https://github.com/o/r/pull/12#discussion_r1
do: merge main in and resolve the conflicts; fix the failed checks; reply to and resolve each thread; push once, then end your turn.
```

Each (sha, flags, threads) wakes once: a push, a new flag, a new thread or a
reviewer's answer in an open thread wakes again; the lead's own reply and a PR
conversation comment do not. Green checks, running checks, a pending review and a base that
moved without conflict never wake a lead. A gone lead is resumed with the
packet (`rex-agents resume --task`). A failed send is retried next cycle and
reported as `no-worker:<lead>`.

**Re-request.** When a reviewer's latest review commented or requested
changes on an older head, they have not approved, every thread that reviewer
opened is resolved, and no request is pending for them by name, the heartbeat re-requests them in one GitHub
call, once per (sha, reviewer). Leads never re-request. A failure is
`rerequest:<lead>` for the chief.

It also resumes a lead whose worker is gone, chases a silent one, tells you
when a PR with nothing for its lead sat quiet two hours waiting on review, and
closes a lead whose PR merged or closed with `cos close <task>` (lead,
worktree, task; it refuses an open PR or a dirty worktree). It tells you once
per push that a PR is ready for you to merge on GitHub (and records it on the
task, `ready: #<n> @ <sha7>`, and tells the live chief) (a task with
`after=<task>` waits for that task to finish), and tells the chief only when
one of those fails or an ask waits on you and the reminder fails. A lead is
live while a rex-agents pane of the conversation its task records as `owner`
is open in any Rex session (`rex-agents status --all`), so the board reads the
same from any shell; its messages go to that worker's own conversation, which
Reason resolves to its live session. A task with no owner, or whose lead's name
is on another conversation's pane, gets an `owner:<task>` alert instead of a
resume or a wake.

**Alerts are messages.** The heartbeat never exits on an alert. Each alert new
since it last cleared gets one `ledger inbox` item for the chief (`ledger ask
<task> --to driver`, keyed by alert and occurrence when the ledger has `ask
--key`) and one doorbell line: to the live chief over Reason (`cos
chief-address`), else a pop-up for you. An alert that clears answers its item
`cleared`. With no chief live, an item a lead left for the chief (leads `ledger
ask - "<lead>: <message>" --to driver` before each `QUESTION:`, `DONE:` or
`FAILED:`) pops up for you after `COS_HUMAN_WAIT_MIN`. A chief that starts later
reads them with `ledger inbox`. Reason is the doorbell; the ledger is the
mailbox.

**Solo sessions.** A Claude or Codex session with no chief runs `cos watch <PR
url>` from its own shell: the PR becomes a task in the shared
`~/.local/state/cos/solo` ledger, keyed by its canonical URL, with the
session's Reason name, conversation and directory, and the solo heartbeat is
ensured. It wakes that session like a lead while its Reason session is live.
Gone, the session cannot be reopened by rex-agents: the wake waits as an inbox
item for it, and you get the line that reopens it (`claude --resume <id>` or
`codex resume <id>`) and reads the item. A merged or closed PR ends the watch;
`cos unwatch <PR url>` ends it early, and another session takes it over with
`cos watch <PR url> --take`. PRs of a repo whose
owner is a logged-in gh account are read with that account's token
(`cos/bin/cos-gh`).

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
and worker PIDs, interval, session and start time. A second heartbeat fails before sending anything;
a different ledger is independent.

`cos heartbeat --ensure` is the idempotent way to start one, like `cos start`
for leads. Under `$LEDGER_DIR/ensure.lock` it prints the owner and exits 0 when
the lease is held and the loop touched `$LEDGER_DIR/heartbeat.beat` within three
intervals (every iteration touches it, even one whose reads failed). An owner
with an older beat is wedged: ensure sends its supervisor and worker group TERM,
then KILL, and starts a new one. Otherwise it starts one in its own session,
with output in `$LEDGER_DIR/heartbeat.log`, and waits for its lease record.
It kills only `cos-heartbeat` processes. `cos chief` and `cos watch` run it;
call it blindly from anywhere else. The lease uses Python 3's file locking and
survives a supervisor crash while its worker still runs. `--board` remains
available during a watch.

For a shared failure, record its evidence and fix owner once in the ledger.
Affected leads compare their failing logs, reuse the diagnosis and keep doing
independent work. When a lead has nothing left until that fix lands, park it:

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
| `cos/cli.py` | The `cos` command; `pr`, `watch`, `unwatch`, `chief-address`, `prompt`, `doctor`, `install-launchd` |
| `cos/bin/` | The tools, Bash scripts run from the installed package; `prstate.py` is the PR state function, snapshot and board; `heartbeat.py` is the heartbeat's cycle, loop and board, behind the `cos-heartbeat` entry that holds its lease (`cos-heartbeat-owner.py`, which also runs `--ensure`); `chiefaddr.py` records and resolves the chief's address |
| `cos/agents/` | Prompts: `cos.md` (the chief), `lead.md` (each lead's terms, appended to its system prompt), `distill.md` |
| `cos/launchd/` | The distill and heartbeat launchd job templates |
| `docs/heartbeat-daemon.md` | Design of the heartbeat that outlives chiefs |
| `tests/` | Bash tests per tool and `test_cli.py` for the command |
| `scripts/package.sh`, `install.sh` | The release: wheel, installer and checksums |
| `scripts/release.sh`, `.github/workflows/release.yml` | Tag and publish, for when cos has a GitHub remote |
