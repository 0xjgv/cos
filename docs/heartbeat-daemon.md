Retired by P5 of [docs/one-poller.md](one-poller.md), its successor: Restate's `Ledger` and `Lead` objects replace this heartbeat. Kept for why launchd and owner identity were chosen.

# Heartbeat daemon: design

Status: approved by the chief (D1-D5). The proposal below is kept as written; where it differs from the code (ensure from `cos start`, idle exit, the no-owner fallback), "As built" is what shipped. Base origin/main @ 027cc33.


## Revision: launchd's bounded cycle, not daemons (chief and user, 2026-11-19)

Shipped in PR #9 instead of D1/D2's supervisor and Q5:

- No per-ledger detached daemon, no `--ensure`, no beat file, no wedge-kill.
  launchd runs `cos heartbeat --once --all` every 5 minutes: one stateless cycle
  over every ledger with an open task or open inbox item (the ledgers `cos board
  --all` walks), every open PR in one GraphQL call per repo owner across them,
  each ledger's cycle under its own lease taken without waiting, so overlapping
  runs never act twice. What was sent persists in each ledger's
  heartbeat-sent.json, so runs never repeat an ask, bell or pop-up. Nothing is
  left running to supervise. `cos install-launchd` installs the job with the
  installing shell's PATH and REX_SERVER.
- The chief is woken over Reason and reads `ledger inbox` on each wake instead of
  running and re-arming a heartbeat (`ledger inbox --wait` is gone); alerts are
  keyed `ledger ask - --to driver --key`.
- Solo sessions (`cos watch`, `unwatch`, `--take`) came back in 0.3.1 on the
  launchd job: `cos watch` writes the `solo` ledger and starts no heartbeat.
- Kept: the owner field and owner+name matching, fail-closed `cos close`,
  alerts as messages, task-independent lead asks, the `.person` notify fix.

The rest of this document is the approved first design, kept for its trade-offs.

## Today, and what breaks

- `cos-heartbeat-owner.py` holds `$LEDGER_DIR/heartbeat.lock` (flock) and, when
  started with `COS_CHIEF_TOKEN`, kills its worker as soon as `chief.lock` no
  longer carries that token. `cos chief` refuses to start while a heartbeat
  runs. The heartbeat dies with its chief, by design.
- The loop exits on every new alert; the chief re-arms it with the handled
  line. A chief that forgets, or is closed, leaves nobody watching.
- Found while reading the code (verified on this machine):
  1. **Worker ownership is per chief conversation.** rex-agents records a worker
     under `owner = sha256("claude-code:<chief conversation id>")[:16]`
     (`rex_agents/core.py:154`, `resume` at :608, `cleanup` needs a native
     identity). A heartbeat with no `CLAUDE_CODE_SESSION_ID` (detached, launchd)
     cannot `rex-agents resume` a lead, and `cos close` (which runs
     `rex-agents cleanup --name`) fails. A *new* chief has a new identity, so
     today it cannot resume the previous chief's leads either.
  2. **`notify` finds the human through `.sessions[] | select(.is_me)`.** From a
     detached process (`setsid`, `env -i`) `reason-network who --json` lists no
     `is_me` session, so every pop-up fails. The top-level `.person` field is
     there and is the right source.
  3. `rex --autostart=false ls` and `gh` (keyring) work from a detached process
     with only `HOME` and `PATH` set.
  4. `pr-state.json`'s `checked_at` moves only when a cycle's reads succeed, so
     it cannot tell "wedged" from "Rex is down".

## Q1. Supervisor

| Option | For | Against |
|---|---|---|
| A. launchd KeepAlive, one per machine, looping over every ledger | survives reboot; one process | the cycle is per ledger (cos-hb-loop's Python loop too); one bad ledger can stall all; a new ledger needs nothing but is watched forever |
| B. launchd KeepAlive, one plist per ledger | survives reboot | a plist per ledger to install and remove; KeepAlive fights the lease when two exist |
| C. `cos heartbeat --ensure` detaches one process per ledger (`setsid`, stdio to `$LEDGER_DIR/heartbeat.log`), flock lease as the only guard | no install; reuses the owner/lease code; per-ledger isolation | nothing restarts it after a reboot or crash until someone calls ensure |
| **D. C, plus one launchd job (StartInterval 300) running `cos heartbeat --ensure --all`** | C's isolation, and reboot/crash recovery without a session | one more plist (`cos install-launchd` installs both) |

**Pick D.** Callers of ensure: `cos chief` (before exec), `cos start` (before
launch), `cos watch` (Q5), and the launchd job. `--ensure --all` ensures every
ledger under `$COS_STATE` that has an open task. A heartbeat exits on its own
after a cycle that finds no open task and no open inbox item, so finished
ledgers stop costing a process; the next `cos start`/`cos watch` restarts it.

## Q2. Idempotent ensure

`cos heartbeat --ensure [--all]` follows `cos start` and `rex-agents launch`:

1. Take `$LEDGER_DIR/ensure.lock` (blocking flock, like rex-agents'
   `launch.lock`), so concurrent ensures serialize.
2. Read `heartbeat.lock` (shared probe, `leases.lease_status`).
   - Held and healthy → print `heartbeat <ledger>: running, pid N, last cycle Ns ago`, exit 0. No change.
   - Held and wedged → SIGTERM the owner's process group (pids from the lease
     record: supervisor and worker), wait 5 s, SIGKILL, then start. Print each step.
   - Free → start detached, wait until the new owner writes its record
     (≤ 5 s), print it, exit 0.
3. Exit 1 only when the start fails; print the step, error and rerun line.

Health: the loop touches `$LEDGER_DIR/heartbeat.beat` at the end of **every**
iteration, including skipped cycles (Rex/ledger down), so "alive but blind" is
not "wedged". Wedged = lease held and beat older than 3 × the interval the
owner recorded in the lease (plus the first cycle's grace from `started_at`).

"Never two acting" rests on the flock: the worker inherits the lease fd
(today's behaviour), so the lease is free only when supervisor and worker are
both gone; replacement kills the group before starting. Ensure never kills an
owner whose lease record names another ledger or a pid that is not a
`cos-heartbeat` process (pid reuse).

Rejected: health from `pr-state.json` `checked_at` (fact 4); a pidfile (stale
after crash, the flock is not).

## Q3. Alerts without exits

The loop never exits on an alert (`--once` still prints the line and exits, so
tests and manual runs keep working). For each alert that is new against the
handled set — now stored in `heartbeat-sent.json` as `alerts`, not argv:

1. **Mailbox:** `ledger ask <task> --to driver "<alert>: <one-line hint>"`
   (`human-wait` goes on the inbox item's task). The item number is kept in
   `heartbeat-sent.json`; when the alert clears, the heartbeat answers the item
   `cleared` (`ledger answer`), so the inbox holds only live problems.
2. **Doorbell:** one Reason message per cycle to the live chief (address from
   cos-chief-addr's record) with the cycle's new alerts and item numbers.
3. **No live chief** (no record, record offline, or send not delivered): one
   `send --notify` to the human (`.person`, fact 2) with the same line. The
   item stays in the inbox.

Plain `cos heartbeat '<handled-line>'` keeps its argv: the line seeds the
handled set. Old chiefs that re-arm get "already running" (exit 1), which
cos.md already tells them to keep.

## Q4. Where messages land when nobody is live

Reason is the doorbell; the ledger is the mailbox.

| From → to | Today | Proposed |
|---|---|---|
| heartbeat → chief | exit line in the chief's background shell | ledger ask + Reason; human pop-up when no chief (Q3) |
| lead → chief (`QUESTION:`/`FAILED:`/`DONE:`) | Reason only; lost if the chief is gone | `ledger ask "$LEDGER_AS" --to driver "<first line>"` first, then Reason with `#n`; the chief closes it with `ledger answer n` |
| heartbeat → lead (WAKE, chase, dependency) | Reason, or `rex-agents resume` with the packet | same, but resume runs as the task's recorded owner (below) |
| anyone → human | Reason pop-up | same; plus the heartbeat pops up a `driver` inbox item open ≥ `$COS_HUMAN_WAIT_MIN` when no chief is live |

A new chief's first step: `cos board`, then `ledger inbox`.

**Owner identity (fact 1).** `cos start` records the launching conversation on
the task (`ledger set <lead> owner=claude-code:<id>`). The heartbeat runs
`rex-agents resume` and `cos close` for that task with
`CLAUDE_CODE_SESSION_ID=<id>` (and `CODEX_THREAD_ID` cleared), so it acts as the
worker's owner even after that chief is gone. (Proposed: tasks without the field
fall back to the heartbeat's own environment. As built: they fail closed.) The clean alternative is
a `rex-agents resume/cleanup --owner <hash>` flag in rex-agents; it is another
repo and lead, so I propose the env route now with a `shortcut:` comment, and a
follow-up for the flag. **Decision needed (D2).**

## Q5. Solo sessions

| Option | For | Against |
|---|---|---|
| **A. `cos watch <PR url>`, run by the session, adds a task to a shared `solo` ledger** (`$COS_STATE/solo`): id from repo+PR number, `pr`, `lead` = the session's Reason name, `conv` = its conversation id, `cwd`, Rex block | explicit; one heartbeat for all solo work; reuses every PR rule | a session must run one command |
| B. same, in the repo's chief ledger (`cos-<repo>`) | no new ledger | the chief inherits work it did not start; alerts reach the wrong owner |
| C. PostToolUse hook on `gh pr create` that runs A | zero effort for the session | magic; fires for PRs nobody wants watched; hook config lives in ~/.utils |

**Pick A**; C is a later one-liner on top of A (not built). Behaviour for a
solo task (no `worktree` field):
- live = its Reason session is online (rex-agents panes do not apply);
- WAKE packets and chases go to that session over Reason, as for leads;
- gone → no auto-reopen in v1: pop up the human once with the resume line
  (`cd <cwd> && claude --resume <conv>`). Reopening it in a new Rex pane is
  possible but adds pane placement code; I would skip it now. **Decision (D4).**
- PR merged/closed → a line to the session if live, then `ledger set
  state=done|dropped` and a pop-up (no worktree or worker to clean, so not
  `cos close`);
- every alert goes to the human, since no chief is ever live on `solo`.

## Q6. Multiple chiefs

| Option | For | Against |
|---|---|---|
| **A. One chief per ledger (keep `chief.lock`); several chiefs = several ledgers** | one owner for each lead's QUESTION; matches ledger names `cos-<repo>`; the address record names one chief | two chiefs on one repo need a second `LEDGER_DIR` |
| B. Many chiefs per ledger, first `ledger answer` wins | flexible | two chiefs answer the same lead differently; the address record must pick one; leads' QUESTION has no single owner |
| C. One chief per ledger with explicit handoff command | clean transfer | `chief.lock` already gives handoff: close the old, start the new; the heartbeat and inbox carry over |

**Pick A.** Remove the chief↔heartbeat coupling only (`COS_CHIEF_TOKEN` watch in
the owner, the chief's refusal while a heartbeat runs). Handoff = old chief
exits, new chief starts (`cos chief`), records its address, ensures the
heartbeat (no-op), reads `cos board` + `ledger inbox`.

## Failure scenarios

| Scenario | Result |
|---|---|
| Two ensures at once | `ensure.lock` serializes; second sees healthy, no-op |
| Ensure while an old-style chief-owned heartbeat runs | healthy → no-op; the chief exits → old owner kills its worker (old code) → next ensure (launchd ≤ 5 min) starts a detached one. Gap ≤ one interval during rollout |
| Heartbeat hangs in a `gh` call | beat goes stale → next ensure kills the group and restarts |
| Rex or ledger down | cycle skipped, beat still moves, no false restart |
| pid reuse after crash | lease is free (flock dies with the process), so ensure just starts |
| Chief closed with open alerts | items stay in `ledger inbox --for driver`; pop-up to human |
| Reason down | ledger still records; pop-up fails → stderr in heartbeat.log; retried next cycle (alert stays new until delivered) |
| Machine sleeps/reboots | launchd job ensures every ledger with open tasks at login and every 5 min |
| Lead's chief is gone and its pane ends | resume runs as the recorded owner (D2) |
| A test runs `--ensure` | `LEDGER_DIR` is a temp dir; `--all` walks only `$COS_STATE`; tests set `COS_STATE` to a temp dir |

## Interaction with other leads

- **cos-hb-loop** moves the cycle to Python: I build ensure/beat/alert delivery
  on its loop after it lands on main.
- **cos-chief-addr**: I call its lookup for the doorbell; no queue of my own.
- **rex-agents-status-all**: switch `live_workers` to `rex-agents status --all`
  once installed.

## Decisions needed

- **D1** Supervisor D (detached ensure + launchd `--ensure --all` every 5 min,
  idle exit). Alternative: C only, no launchd.
- **D2** Owner identity via recorded `owner=` + `CLAUDE_CODE_SESSION_ID` env now,
  rex-agents `--owner` flag as follow-up. Alternative: block on a rex-agents change.
- **D3** Leads write `QUESTION:`/`FAILED:`/`DONE:` to the ledger (`ledger ask
  --to driver`) before the Reason send; chiefs close with `ledger answer`. Costs
  one extra command per message on both sides.
- **D4** Solo: `cos watch` + `solo` ledger, wake over Reason, pop-up (no
  auto-reopen) when gone, no `gh pr create` hook.
- **D5** One chief per ledger stays.

## As built

- Ensure runs from `cos chief`, `cos watch` and the launchd job, not `cos start`;
  no idle exit. A heartbeat a chief ensured runs until killed, so a new lead is
  always watched; an ensure step in `cos start` would also spawn a real daemon
  in every `cos start` test.
  Cost, approved: one idle process per ledger ever used, reading the ledger
  every 5 minutes with no GitHub call while nothing is open. No idle exit also
  means no shutdown race with a concurrent ensure.
- `cos close` fails closed: no valid `owner=` field, another conversation's
  live worker with the lead's name, or a pane still open after cleanup stops
  it before the worktree goes. Tasks from before the field get it by hand
  (`ledger set <lead> owner=claude-code:<launching chief's id>`); no automatic
  backfill.
- `cos watch` keys a PR by its canonical URL (one open task per PR in `solo`),
  refuses another conversation's watch without `--take`, and `cos unwatch`
  drops it.
- The launchd job is installed only by `cos install-launchd --heartbeat`; its
  plist records the installing shell's PATH (launchd's lacks `rex`).
- The heartbeat reads live workers with `rex-agents status --all`.

## Follow-ups

- Replace the long-running loop and its watchdog with a launchd-scheduled,
  bounded cycle (`cos heartbeat --once` per ledger under the lease), so no
  process needs supervising. Not now (chief, 2026-11-19).
- `rex-agents resume/cleanup --owner <hash>` in place of setting the owner's
  conversation id on the subprocess.

## Skipped

Auto-reopen of gone solo sessions; the PostToolUse hook; a machine-wide single
process; Codex solo sessions (`conv` resume line is Claude's).
