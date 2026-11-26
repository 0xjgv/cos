# One poller on Restate: design

Status: proposed, not built. Base: main @ 9fc9238. It assumes two PRs in flight land first:

- **Branch ack** (worktree `fix-durable-gotchas`). `Branch` keeps a pointer to its promoted PR, so a push acks at once. `PR.ack` is deleted. `cos doctor` reports paused invocations.
- **Settle** (worktree `durable-settle`). A pure settle rule in `prstate` makes a wake key due after one confirming read with no checks pending, capped at 10 minutes, and makes a conflict due at once. `PR.observe` uses it. `Poller.tick` runs every 60 s while any key is hot and every 330 s when idle.

## Decision

- One GitHub poller: Restate's `Poller`. It reads every PR that cos cares about: ledger tasks' PRs, subscribed PRs and branches, and the ledger history PRs that `cos directory` shows.
- Two new virtual objects take over the heartbeat's ledger work. `Ledger` (one per ledger directory) runs a durable tick that replaces the launchd job, the lease and the pace file. `Lead` (one per open task) owns everything the heartbeat did for one lead.
- A lead is a PR subscriber with its own delivery. `PR` stores it in a `leads` map beside `subscribers`. While a lead is bound, it is the only recipient. Its delivery is `Lead.observe`, which sends to the live lead, resumes a gone one as its owner, or leaves an inbox item. A lead is never failed over to another session.
- The heartbeat retires: `heartbeat.py`'s cycle, `cos-heartbeat`, `cos-heartbeat-owner.py`, `pace.py`, `--once --all`, the launchd heartbeat job, `pr-state.json`, `heartbeat-sent.json` and `directory-prs.json`.
- One launchd job stays outside Restate. `cos doctor --alert` runs every 15 minutes and pops up the human when Restate stops ticking. Nothing inside Restate can report that Restate is down.
- Migration: 8 PRs and one live step. Each ledger moves over on its own under its heartbeat lease, with its marks imported, and it can move back with its marks exported.

Runner-up: a slim launchd supervisor that reads PR state from Restate instead of GitHub. It loses because it keeps two schedulers, two state stores and two owners of each wake (section 2).

## 1. Why two pollers exist

### History

| When | PR or commit | What it decided about polling |
|---|---|---|
| 2026-11-19 | #9 (`docs/heartbeat-daemon.md:6-23`) | launchd runs `cos heartbeat --once --all` every 5½ minutes, one stateless cycle over every ledger. Marks in `heartbeat-sent.json` stop repeats. |
| 2026-11-22 | #46 `cos pace` | The chief can slow a ledger's cycle (6 to 60 min) when everything waits on review or the human. It cannot stop it. |
| 2026-11-23 | #59 claim hook | "On 2026-11-23 that was the wrong agent": a bystander got 5 packets in 35 minutes. Only the pusher is woken, and other sessions get a one-line offer. The heartbeat stays the router. |
| 2026-11-25 | #76 durable foundation | "First step of moving PR wake routing (push claims and solo `cos watch`) onto Restate." "The heartbeat still polls and wakes." |
| (not merged) | #79 file store | Its plan: "The heartbeat stays the one GitHub poller", and in phase 4 "**Leads.** `cos start` subscribes the lead ... only wake routing moves. This is a separate decision." Superseded by #80 to #85. |
| 2026-11-25 | #80 PR wake | `PR.observe` gets one subscriber per WAKE and failover on an ack timeout. "Ledger-tracked PRs are skipped." |
| 2026-11-25 | #82 Restate poller | `Poller.tick` reads subscribed PRs and "open non-solo ledger-task PRs", which it marks `tracked`. "A failed ledger board read marks every PR tracked, so no subscriber is woken over a lead." This is the second poller. |
| 2026-11-26 | #83 cutover | Claims and `cos watch` move to Restate. "Ledger leads stay on the heartbeat." Offers stay, but they skip PRs that have a Restate subscriber. |
| 2026-11-26 | #84, #85 | Session hand-off on `SessionEnd` and resume. `cos watch` ready items and `cos decide` move to `PR`. |

The split is by owner type, and README.md:320 states it: "The heartbeat is the one poller of ledger tasks' PRs; `cos durable serve` reads the PRs sessions subscribed to." No PR argues that leads must stay off Restate. #79's phase 4 left it as "a separate decision". The heartbeat kept leads because only the heartbeat knew Rex panes, owner resume, `cos close` and the evidence gate.

### What the split costs today

| Overlap | Evidence |
|---|---|
| A Claude lead's PR is read twice. The lead's push subscribes its branch (`claim.py:231-234`), the Poller promotes it and reads it every tick, and the heartbeat reads it again. | `poller.py:74-80`, `heartbeat.py:635-637` |
| The Poller reads every ledger board on every tick only to learn which PRs not to act on. | `poller.py:27-35`, `objects.py:321-323` |
| The heartbeat reads Restate's state every cycle only to learn which sessions not to offer a PR to. | `heartbeat.py:1107-1111` |
| `cos/durable` imports the heartbeat module for its helpers. | `objects.py:15`, `poller.py:13` |
| Both pollers run every 330 s with separate dedup state. 14 of 138 lead wakes re-woke the same head one cycle later. | `.audit/one-poller.tsv` (measured 2026-11-26, before the settle PR) |

Measured on 2026-11-26: one read of `prstate.FRAGMENT` costs GitHub 2 GraphQL points per PR (1 PR costs 2, 5 cost 10, 20 cost 42).

### Is one poller possible

Yes. Every heartbeat duty is either a GitHub read, which the Poller already does with the same `prstate.states` call, or a local effect: `ledger`, `rex`, `rex-agents`, `reason-network`, `git`, `wt-impl`, `cos close` and `cos evidence`. A Restate handler can run each of those in a `ctx.run`. The durable launchd job already gets PATH and REX_SERVER (`cos install-launchd`, AGENTS.md). `rex-agents resume` as the task's owner works from a process with no session (`docs/heartbeat-daemon.md`, fact 1).

Three things stay outside Restate, each for a reason:

| Duty | Why it stays out |
|---|---|
| Telling the human that Restate itself stopped | A dead `restate-server` or a wedged endpoint cannot report itself. A launchd `cos doctor --alert` job does it (section 3.8). |
| `cos board`, `cos pr`, `cos queue`, `cos watches` and `cos directory` | They are read-only CLIs. They read Restate state through admin `/query` and shared `get` handlers. They are not pollers. |
| `cos close`, `cos evidence`, `wt-impl` and `git merge --ff-only` | They stay programs with their own tests. `Lead` runs them in `ctx.run`, at least once, which is how the heartbeat runs them today. |

## 2. Shapes considered

| | A. Restate owns everything (picked) | B. Slim launchd supervisor (runner-up) | C. Heartbeat owns all reads | D. Restate with no Lead object |
|---|---|---|---|---|
| GitHub poll | `Poller` alone | `Poller` alone | heartbeat alone; it calls `PR.observe` for sessions | `Poller` alone |
| Ledger supervision | `Ledger` tick fans out to `Lead` objects | launchd loop with no GitHub reads; it reads PR state from Restate | heartbeat as today | one `Ledger` handler walks every task in turn, as `act()` does |
| Schedulers | Restate timers | launchd and Restate | launchd, plus Restate ack timers | Restate timers |
| Wake owner | `Lead` for leads, `PR` for sessions | split: Restate builds the packet, the loop resumes gone leads | heartbeat for leads, `PR` for sessions | `Ledger` |
| State stores | Restate, plus the ledger and `wakes.jsonl` | Restate plus `heartbeat-sent.json` | `heartbeat-sent.json` plus Restate | Restate |
| A lead's wake latency | one hot tick (60 s) after it settles | the loop cadence (330 s) | 330 s | one hot tick, but queued behind the whole ledger's work |
| Fails when Restate is down | everything | everything: no PR reads | session wakes only | everything |
| Test port | large: `tests/cos-heartbeat.sh` moves to harness and unit tests | medium: bash tests stay, with Restate stubbed | small | large |
| Verdict | **Pick.** One scheduler, one state store and one owner per wake. Per-task keys isolate a slow resume. | It still depends on Restate, so it saves no availability and keeps the lease, the pace file and the marks file. | It is the opposite of the ask, and its 330 s launchd cadence cannot carry hot ticks. | A `rex-agents resume` or a 120 s `wt-impl` for one lead holds the key for every other lead's wake. |

B is the honest runner-up. Its argument is a smaller first PR. It loses because GitHub reads move to Restate under either shape, so B keeps the launchd job, `heartbeat.lock`, `heartbeat-pace.json` and `heartbeat-sent.json` while depending on Restate anyway. B also splits each wake: Restate knows the wake is due, and the loop knows whether the lead's pane is live.

## 3. Target

### 3.1 Objects

```
claim hook --Branch.subscribe--> Branch --promote--> PR <--observe-- Poller (key: repo owner)
cos watch/unwatch --PR.subscribe/decline--> PR                         ^
                                                                       | Poller.add
Ledger (key: ledger) --tick--> Ledger --PR.bind/unbind--> PR ----------+
        |                                                 |
        +--Lead.check (each tick)--> Lead <--Lead.observe-+ (each read of a bound PR)
                                      |
        Ledger.report / Ledger.log <--+    Lead.stale (delayed, wake + 120 min)
```

| Object | Key | Owns | Handlers (E = exclusive, S = shared) |
|---|---|---|---|
| `Poller` | repo owner login, lowercased (`corgea`, `0xjgv`) | The GitHub poll and the tick chain. | `add` E, `remove` E, `start` E, `tick` E |
| `Branch` | `o/r branch` | Push subscribers until a PR exists, and the pointer to the PR (Branch ack PR). | `subscribe` E, `promote` E, `prune` E, `get` S |
| `PR` | `pr_key` URL | The settled read, session subscribers and their failover, bound leads, `cos watch` ready items and decisions. | `subscribe`, `decline`, `observe`, `timeout`, `session`, `prune`, `decide`, **`bind`**, **`unbind`** E; `get` S |
| `Ledger` **new** | ledger directory name (`cos-cos`), matching `[\w.-]+` | The tick chain, which PR each task is bound to, alert delivery, the `driver` and `human` wait reminders, the vanished guard, adoption, and the only writer of `wakes.jsonl`. | `start` E, `tick` E, `report` E, `log` E, `adopt` E, `release` E, `stop` E, `get` S |
| `Lead` **new** | `<ledger>/<task>` | Everything about one lead: liveness, wakes, resume, chase, reminders, wait release, CI rounds, re-requests, the evidence gate, the ready notice, the lessons ask, the stalled notice and the end of its PR. | `check` E, `observe` E, `stale` E, `adopt` E, `retire` E, `get` S |

### 3.2 State

Types are JSON. `iso` is an ISO-8601 UTC string, `sha7` is a 7-character head prefix, `s` is the dict `prstate.derive` returns after settle and the no-checks grace.

**`PR`: fields added; the existing fields are unchanged.**

| Field | Type | Written by | Notes |
|---|---|---|---|
| `leads` | `{"<ledger>/<task>": {"via": "push" or "ledger", "since": iso}}` | `bind`, `unbind`, `subscribe` (a push from a lead) | While it is non-empty, `subscribers` get no wake, no failover, no ready pop-up and no end notice. |
| `last` | `s` plus `read_at: iso`, or `{"url", "state", "read_at", "full": false}` for a lifecycle-only key | `observe` | The read side reads it in place of `pr-state.json` and `directory-prs.json`. |

**`Ledger`**

| Field | Type | Replaces |
|---|---|---|
| `dir` | str, the absolute ledger path, set by `start` | `LEDGER_DIR` in the heartbeat's environment |
| `slot`, `due`, `next_id` | int, float, the invocation id of the scheduled tick | `heartbeat.lock` and launchd's `StartInterval` |
| `adopted` | iso or null; mirrors the `restate-owned` file | nothing (exists during the migration only) |
| `bound` | `{task: pr_key}` | `active_urls()` on each cycle |
| `reports` | `{task: {"slot": int, "alerts": {name: note}, "resumable": bool, "pr_ended": bool}}` | the cycle's in-memory `alerts` and `notes` |
| `alerts` | `{name: {"item": int, "?" or "-", "count": int, "rang": bool}}` | `alert:*`, `count:*`, `rang:*` marks |
| `driver_waits` | `[int]` | `driver-wait:#n` marks |

**`Lead`**

| Field | Type | Replaces (marks in `heartbeat-sent.json`) |
|---|---|---|
| `task` | the task row from `ledger board`: `id`, `lead`, `state`, `title`, `updated`, `reminders`, `fields` (`pr`, `owner`, `branch`, `worktree`, `repo`, `evidence`, `after`, `wait_for`, `cwd`) | the board read on each cycle |
| `wait` | `{"status": "none", "waiting", "ready" or "invalid", "after": str}` | `open_rows()` |
| `seen` | `{"where": "live", "gone", "owner", "vanished" or "unread", "activity": str, "prompt": str, "conv": str or null, "at": float}` | `locate()` and `classify()` on each cycle |
| `pr`, `pr_cycle` | `s`, str | the snapshot entry in `pr-state.json` |
| `wake` | `{"key": "<wake_key>@<owner>", "id": str, "open": bool, "at": int}` | `<pr>:wake`, `<pr>:wake-open`, `<pr>:woken-at` |
| `ci` | `{"pr", "owner", "sha", "failed": [str], "round": int}` or null | `ci-rounds:<task>` |
| `evidence` | `{"key", "sha", "ok": bool, "lines", "review", "unproven", "told": sha}` or null | `<pr>:evidence`, `<pr>:evidence-told` |
| `ready` | `{"sha": sha7, "said": str, "told": str, "lessons_asked": sha7}` | `<pr>:ready`, `:ready-said`, `:ready-told`, `:lessons-asked` |
| `stalled`, `rerequested` | sha7; `{login: "sha7 epoch"}` | `<pr>:stalled`, `<pr>:rerequested:<login>` |
| `chase`, `resumed`, `reminded` | int; owner or ""; `[int]` | `chase:<task>`, `resume:<task>`, `remind:#n` |
| `end` | `{"told": {address: 1}, "root": str, "item": int or "-", "rang": bool, "close_told": bool, "popped": bool, "who_held": int}` | `<pr>:ended-told:*`, `:root`, `:ended`, `:ended-rang`, `:close-told`, `:ended-popped`, `:who-held` |
| `alerts` | `{"tick": {name: note}, "pr": {name: note}}` | the cycle's findings for this task |

One owner per piece of state:

| State | Owner | Everyone else |
|---|---|---|
| A PR's settled read and its no-checks clock | `PR` | Reads it from the `s` that `observe` forwards, or through `get`. |
| Which ledger task leads a PR | `Ledger`, through `PR.bind` and `PR.unbind`. A lead's push may bind first (`via: push`); the next tick confirms it or unbinds it. | `PR` stores it. |
| A lead's wake, its CI rounds, evidence and ready marks | `Lead` | `PR` never dedups a lead's wake. |
| Inbox items for alerts, and the bell | `Ledger` | `Lead` reports alerts. It never asks or rings for them. |
| `wakes.jsonl` | `Ledger.log`, the only writer | `Lead` sends it records. Retro, distill and watches read the file. |
| Task state, fields, reminders, inbox | the ledger (`events.jsonl`) | Restate holds copies taken at the tick. Writes go through `ledger set --if`, `ledger ask --key` and `ledger say`. |
| The repo's root checkout | `git`, under a flock on `<root>/.git/cos-root.lock`, taken inside the `ctx.run` that fast-forwards it or runs `wt-impl` | Two `Lead`s that merge at once take turns. They do not hit a locked index. |

### 3.3 Who calls what

| Caller | Callee | Kind | When |
|---|---|---|---|
| `cos durable serve` at boot | `Poller.start`, and `Ledger.start` for each ledger directory under the state root | ingress send | each endpoint start |
| `cos chief`, `cos start` | `Ledger.start` | ingress send, key `start:<ledger>:<nonce>` | each run. A failed send prints one line and changes nothing. |
| `Ledger.tick` | `PR.bind`, `PR.unbind`, `Lead.check`, `Lead.retire`, `Poller.add` (lifecycle keys), `Ledger.tick` (delayed) | object_send | each tick |
| `PR.bind` | `Poller.add` | object_send | first bind |
| `Poller.tick` | `PR.observe`, `Branch.promote`; `Branch.get` (shared) | object_send; object_call | each tick |
| `PR.observe` | `Lead.observe` for each bound lead | object_send | each read of a bound PR |
| `Lead.*` | `Ledger.report`, `Ledger.log`, `Lead.stale` (delayed) | object_send | as needed |
| `Ledger.release` | `Lead.get` | object_call (shared) | rollback only |

Rule: awaited calls between exclusive handlers go one way only, so no two keys can wait on each other. Everything else calls shared `get` handlers or sends. The one exclusive call is `Branch.subscribe` awaiting `PR.subscribe` (#89), and no `PR` handler ever awaits a `Branch`. `Ledger` and `Lead` await only shared `get` handlers.

### 3.4 Timers

| Timer | Mechanism | Delay | Handler checks on arrival |
|---|---|---|---|
| Poll | `Poller.tick` delayed self-send | 60 s hot, 330 s idle (Settle PR) | `slot` matches |
| Ledger tick | `Ledger.tick` delayed self-send, scheduled first in the handler, so a failing tick still schedules the next | `COS_LEDGER_S`, 330 s | `slot` matches. The `restate-owned` file exists until the retire PR. |
| Ack failover | `PR.timeout` | `COS_ACK_MIN`, 15 min | unchanged |
| Unresolved wake | `Lead.stale` | `COS_WAKE_STALE_MIN`, 120 min after delivery | `wake.id` matches, the wake is open, the PR's head and flags are the delivered ones |
| Prunes | `PR.prune`, `Branch.prune` | 7 days | unchanged |
| Silent (90 min), hung (30 min), human and driver waits (60 min), stalled (120 min) | evaluated at a tick or a read against `ctx.time()` | none | They compare to timestamps from outside Restate (ledger `updated`, Rex `updated_at`, GitHub `updatedAt`), so a timer cannot fire them. |

`Ledger.stop` and `Ledger.release` cancel the scheduled tick with `ctx.cancel_invocation(next_id)`, so no tick is left to fire against a released or removed object.

### 3.5 Idempotency keys

| Send | Key |
|---|---|
| `Poller.tick` (self), `PR.observe`, `Branch.promote`, `Poller.add` and `Poller.remove` | unchanged: `tick:<owner>:<slot>`, `observe:<pr>:<owner>:<slot>`, `promote:<tree>:<owner>:<slot>`, `add:<key>:<invocation>`, `remove:<key>:<at>` |
| `Ledger.tick` (self) | `ltick:<ledger>:<slot>` |
| `PR.bind`, `PR.unbind` | `bind:<pr>:<ledger>/<task>:<slot>` and `unbind:...`, sent only when `bound` changes |
| `Lead.check` | `check:<ledger>/<task>:<slot>` |
| `Lead.retire` | `retire:<ledger>/<task>:<slot>` |
| `Lead.observe` | `lobserve:<ledger>/<task>:<cycle>`, where `cycle` is the Poller's `<owner>:<slot>` |
| `Lead.stale` | `stale:<ledger>/<task>:<wake id>` |
| `Ledger.report` | `report:<ledger>/<task>:<invocation>` |
| `Ledger.log` | `log:<ledger>:<record id>:<kind>`. The wake id is the record id. |
| `Lead.adopt` | `adopt:<ledger>/<task>:<invocation>` |
| `Branch.subscribe` from the hook | unchanged `sub:<repo>:<branch>:<conv>:<sha>:<pushed>`. The hook adds `lead: {ledger, task}` when `LEDGER_DIR` and `LEDGER_AS` are set. |
| `ledger ask` for alerts and `ended:` items | unchanged `--key alert:<name>#<count>` and `<pr>:ended`, so a replayed ask reuses its item |

### 3.6 A lead is a PR subscriber with its own delivery

Decision: yes. It is stored apart from `subscribers`.

| Rule | How |
|---|---|
| Sole recipient | While `PR.leads` is non-empty, `observe` sends the read to each bound `Lead` and runs no session delivery. `ready()` pop-ups and `end()` notices skip subscribers too. That is today's "a tracked task's lead alone and no other session on its branch". |
| Resumed as its owner | `Lead` runs `rex-agents resume --name <lead>` with `CLAUDE_CODE_SESSION_ID` set from the task's `owner` field, as `Cycle.reopen` does (`heartbeat.py:469-472`). |
| Never failed over | `Lead` has no ack timer and no failover. An undelivered wake stays due. The next `Lead.check` resumes the lead or alerts `no-worker:`. |
| Untouched by `cos unwatch` | `PR.decline` touches `subscribers` only. This is why a lead is not a `subscribers` entry: `cos unwatch <url>` outside a session declines everyone (`objects.py:301`), and that would silence the lead. |
| Bound without lag | The claim hook adds `lead: {ledger, task}` from the lead's `LEDGER_DIR` and `LEDGER_AS`, so the lead's first push binds its PR at promote, before any read. `Ledger.tick` binds every lead, Codex leads with no hook included, and unbinds a push binding that names no open task with that PR. |
| A read before the task row | `Lead.observe` stores `pr` and acts at the first `Lead.check`, at most one Ledger tick later. Until a ledger is adopted, no `Lead.check` comes, so a bound `Lead` stays dark. |
| Two ledgers on one PR | `leads` is a map. Each bound `Lead` gets every read. |

`cos watch` on a lead's PR still records the subscriber and prints `led by <ledger>/<task>: its lead gets the wakes`.

### 3.7 Where each piece of ledger supervision lives

| Duty | Home | Trigger | Effects (named `ctx.run`) |
|---|---|---|---|
| Lead liveness from Rex | `Ledger.tick` reads `rex-agents status --all` once (`workers`). `Lead.check` reads its own pane (`pane`) and classifies it. | tick | `rex block call program_status`, 10 s timeout |
| Owner and vanished guards | `owner:` in `Lead.check`. `vanished:` in `Ledger.tick`, over the rows, the worker list and each `Lead`'s last report. | tick | none |
| Hung-lead chase and `silent:` | `Lead.check` | tick | Reason send `chase` |
| `wait_for` release | `Ledger.tick` computes the wait state (pure, `open_rows`). `Lead.check` runs `ledger set --if`, wakes or resumes the lead, and re-parks it on a failed delivery. | tick | `release-set`, `send:release` or `resume:release`, `repark` |
| Reminders | `Lead.check`. A live lead gets one message per reminder. A gone lead gets them in its resume text. | tick | `send:remind:<n>` |
| Reason status | `Lead.check`, each tick, live leads only | tick | `status` |
| Lead identity record | `Lead.check` (`remember_worker`) | tick | `remember` |
| Resume of a gone lead | `Lead.check`, with the due packet or `RESUME_TEXT`, after the include refresh | tick | `includes`, `resume:<wake key or tick>` |
| WAKE delivery | `Lead.observe` sends to a live lead. A gone lead is resumed by the next `Lead.check`. A blind lead gets nothing. | read | `packet:<key>`, `addr:<conv>`, `send:wake:<key>` |
| Outcome lines and `wakes.jsonl` | `Lead.observe` builds the wake and outcome records. `Ledger.log` appends them, cuts a torn tail, and prunes on each tick, idle ledgers included. | read, tick | `log`, `prune` |
| CI rounds and `ci-rounds:` | `Lead.observe` | read | none |
| Unresolved wake | `Lead.stale` raises `unresolved:<task>@<sha7>`. `Lead.observe` clears it on a push or an end. | timer | none |
| Reviewer re-requests | `Lead.observe` | read | `rerequest:<sha7>` (`cos-gh ... requested_reviewers`) |
| Evidence gate and ready notice | `Lead.observe`: `cos evidence` once per head and evidence file stamp, the lead told once per head, then the pop-up, `ledger say ready:` and the chief told | read | `evidence:<sha>:<stamp>`, `send:evidence:<sha>`, `popup:ready:<sha>`, `say:ready:<sha>`, `chief:ready:<sha>` |
| Lessons ask | `Lead.observe`, once per ready head, for a woken lead with no `lesson:` line | read | `lessons`, `send:lessons:<sha>` |
| Stalled notice | `Lead.observe` | read | `popup:stalled:<sha>` |
| End of a PR | `Lead.observe` on MERGED or CLOSED, retried on each read until the task is done. It tells the lead (held up to 3 reads while `who` fails), fast-forwards the root under its flock, asks the `ended:` item, rings the chief with the human's pop-up as fallback, runs `cos close`, tells the lead once why a close was refused, and pops up the human unless the human merged it in the last 10 minutes. | read | `who`, `send:ended`, `root`, `ask:ended`, `chief:ended`, `close`, `send:close-refused`, `popup:ended` |
| Include refresh | `Lead`, before a resume, and before a live wake when the worktree is clean at `origin/<branch>` | read, tick | `includes` (flock on the root) |
| Alerts to the chief | `Ledger.tick` takes the union of the latest `reports` and its own alerts, then asks, answers `cleared`, rings the chief, or pops up the human. A `Lead` whose report is stale keeps its alerts, which is today's "PR alerts kept while the PR cannot be read". | tick | `ask:alert:<name>#<n>`, `answer:<n>`, `chief:ring:<slot>`, `popup:ring:<slot>` |
| `human-wait:#n`, `driver-wait:#n` | `Ledger.tick` | tick | `inbox:human`, `inbox:driver`, `popup:human-wait:<n>`, `chief:driver-wait:<n>` |
| `bad-data:` | `Ledger.tick` validates each row with the same parsers before the fan-out. A malformed row gets the alert and no `Lead.check`. | tick | none |
| Directory history | `Ledger.tick` adds the board's `pr_urls` that are not yet MERGED as lifecycle keys (`Poller.add {key, full: false}`). `PR.last` holds `{state, read_at}`. | tick | none |

Alert delivery moves from the cycle that finds an alert to the next Ledger tick, at most 330 s later. Wakes do not wait for the tick.

### 3.8 The one launchd job left

`com.0xjgv.cos-doctor` runs `cos doctor --alert` every 15 minutes. It reads the Restate admin API only. It sends one `reason-network send --notify` to the human, once per problem, when any of these holds:

- the admin API does not answer;
- a ledger directory with open tasks has no `Ledger` object, or its `due` is more than 3 intervals old;
- an invocation of `Poller`, `PR`, `Branch`, `Ledger` or `Lead` is paused (Branch ack PR).

It writes one file of its own, `.doctor-alerted.json`, to stop repeats. It reads no GitHub and acts on no lead.

## 4. Restate practices applied

| Practice | Applied as | Where it bites |
|---|---|---|
| No long waits inside exclusive handlers | `Ledger.tick` runs only local reads (`ledger board`, `rex-agents status --all`, two inbox reads) and alert sends. Long effects (`rex-agents resume`, `wt-impl`, `cos close`) run in `Lead`, which holds only its own key. Nothing awaits a `Lead`. No handler uses `ctx.sleep`. | A hung subprocess holds its `Lead` key, so every effect gets a timeout: Reason 60 s, Rex 10 s, `ledger` 20 s, `git` 30 s, `gh` 60 s, `cos evidence` 60 s, `cos close` and `wt-impl` 120 s. `heartbeat.run()` passes no timeout to most calls today. |
| Every side effect in a named `ctx.run` | The names are in the table in 3.7. Names are built from task, sha, key and slot, never from wall time. Effect functions return a result (`ok`, `out`) and raise only on infrastructure errors. A non-zero exit is a result, not a retry. | A send whose process dies after delivery and before the journal entry repeats once. Today a crash between send and `save()` does the same (#80: "a Reason send repeats if the endpoint dies between send and journal entry"). |
| Deterministic handlers | Time comes from `await ctx.time()`. `classify`, `since` and `human_merged` take `now` as an argument instead of calling `time.time()`. Every file and process read is in a `ctx.run`. Iteration is over sorted keys. Thresholds are module constants read at endpoint start. | `ack_delay()` reads the environment inside a handler (`objects.py:72-77`). Move it to a module constant. |
| Idempotency keys on every send | The table in 3.5. CLI sends through `ingress.send` carry keys as they do today. | Keys built from `<invocation>` dedup a replay of the same invocation only. A second invocation that sends the same fact uses a key built from the fact (`bind:...:<slot>`, `stale:...:<wake id>`). |
| Durable timers through delayed sends | The ticks, `Lead.stale`, `PR.timeout` and the prunes. A tick schedules its successor first, then works. A stop cancels the scheduled tick by invocation id. | A tick that pauses still holds its key. The next scheduled tick waits behind it, and `cos doctor --alert` reports the pause. |
| `TerminalError` for bad input | Key shapes (`Ledger`: `[\w.-]+`; `Lead`: `<ledger>/<task>` with each part a ledger name; `PR`: `pr_key`) and argument shapes, before any state write. A `ctx.run` with `RunOptions(max_attempts=3)` that keeps failing ends in a `TerminalError`, which the handler catches and treats as a failed read, as `Poller.tick` does (`poller.py:66-73`). | `except Exception` also catches `TerminalError`. Catch it by name. SDK suspension raises `SdkInternalBaseException`, a `BaseException`, so a broad catch does not swallow it (`restate/exceptions.py:46`). |
| Safe redeploys of in-flight invocations | `cos durable serve` registers with `force: true` (#76), so an in-flight invocation replays on the new code. Rules: (1) handler arguments only gain optional fields; (2) a handler that can have delayed sends pending (`Poller.tick`, `Ledger.tick`, `Lead.stale`, `PR.timeout`, `PR.prune`, `Branch.prune`) is never removed or renamed in the same release that stops scheduling it; it stays as a no-op for 8 days, the idempotency retention and longer than the 7-day prunes; (3) a change to the order of `ctx.run` or sends in a handler deploys only while `cos durable status` shows no running invocation of that handler. | A replay that does not match its journal retries and then pauses. The pause holds the key, so that `Lead` gets nothing until someone kills the invocation. Each handler rebuilds its work from state on the next tick, so killing one loses at most one tick. |
| Retry policy | The server default stays: 70 attempts, then pause. A bounded `ctx.run` turns transient failures into results, so a pause means a code bug or a journal mismatch. | `cos doctor --alert` is the only thing that sees a pause. |
| `ingress_private` | Considered and declined. The tests drive `PR.observe` with fabricated states through ingress (`test_durable_pr`), and so will the `Lead` tests. Ingress listens on 127.0.0.1. | Any local process can call internal handlers. That is true of `PR.observe` today. |
| Per-key concurrency and no deadlock | Calls go only to shared `get` handlers. Two `Lead`s on one repo serialize the root through a flock, not through a call. | none |
| State size | `PR.last` is a few KB (100 threads at most, 5 comments, 5 files). `Lead` state is under 10 KB. Lazy state is not needed. | `cos board` reads `last` for every bound PR in one admin query. |

### Read side

| Reader | Reads today | Reads after the retire PR |
|---|---|---|
| `cos board`, `--all` | `pr-state.json`, `heartbeat-sent.json`, `heartbeat-pace.json` (`heartbeat.py:1298-1339`) | `ledger board`, Rex, and one admin query for the ledger's `Lead` state with its bound `PR` `last` values. A new `cos/bin/board.py` turns them into the dicts `prstate.board()` takes today, so the renderer does not change. Restate unreachable: one line and exit 1. |
| `cos board --live` | GitHub, then rewrites `pr-state.json` | GitHub, read-only. It prints and writes nothing. |
| `cos pr` | GitHub plus `<pr>:wake` and `:woken-at` marks (`cli.py:448`) | GitHub plus `Lead.wake` from `Lead.get` |
| `cos queue` | `pr-state.json`, `<pr>:evidence` (`review_queue.py:100,102,133,217`), and `PR` `ready` for `watch:` items | `Lead.ready`, `Lead.evidence`, `Lead.alerts` and `PR.last` in one admin query; `watch:` items as today |
| `cos watches` | ledger and `.sessions` `pr-state.json`, ledger and `.sessions` `wakes.jsonl`, Restate (`watches.py:116,146,231,233`) | Restate (`PR.leads`, `subscribers`, `Lead`) and the ledgers' `wakes.jsonl` |
| `cos directory` | `directory-prs.json` and the `pr-state.json` observations (`directory.py:142,178`) | `PR.last` with `full: false` and `PR.last.state` |
| `cos retro`, `cos distill`, `actions.py` | `wakes.jsonl` | `wakes.jsonl`, unchanged. `Ledger.log` writes the same v1 `wake` and `outcome` records with the same `via` values (`lead`, `resume`, `release`). |
| `cos revive` | `chief.lock` | unchanged |
| `cos doctor` | `heartbeat.lock` leases and the heartbeat job (`cli.py:716-741`) | Ledger ticks, paused invocations, and the doctor job. The heartbeat job must be absent. |

## 5. Behavior map of `tests/cos-heartbeat.sh`

New tests: **TL** `tests/test_durable_lead.py` and **TG** `tests/test_durable_ledger.py` run through `tests/durable_harness.py` with stub `rex`, `rex-agents`, `reason-network`, `cos` (`close`, `evidence`), `wt-impl`, `cos-gh` and the poller's `gh` fixtures, and the package's real `ledger`. **TR** `tests/test_lead_rules.py` holds unit tests of the pure functions moved to `effects.py` (`open_rows`, `classify`, `ci_round`, `gone_together`, the outcome record, the mark mapping). **RH** `tests/root-hub.sh` keeps the temp-repo cases for `effects.fast_forward` and `effects.refresh_includes`. **TB** `tests/test_board.py` uses a stub admin `/query`. **TP**, **TPR** and **TD** are the existing `test_durable_poller`, `test_durable_pr` and `test_durable_decide`.

| # | Behavior in AGENTS.md | New home | New test |
|---|---|---|---|
| 1 | A lead's pane read from Rex: `waiting:` in one cycle for any `blocked` kind, kept through a failed read | `Lead.check`, then `Ledger` alerts | TL `waiting`, TR `classify` |
| 2 | A working lead not chased until `COS_HUNG_MIN` with no report; an unreadable one chased as before; only lead panes read | `Lead.check` | TL `hung`, TR |
| 3 | Board `worker=` state; a waiting lead's prompt on one line | `board.py` from `Lead.seen` | TB |
| 4 | WAKE once per (sha, flags, threads) | `Lead.observe` with `wake.key`, and the Settle rule | TL `wake once` |
| 5 | One `wakes.jsonl` line per delivered wake that changes the wake mark, on each delivery path; none for a failed send or an old bare mark; torn tail cut; an unwritable log costs one stderr line | `Lead` builds it, `Ledger.log` writes it | TG `log`, TL per path |
| 6 | One outcome line per wake: at the first changed read, on merge, or when the next wake replaces it; none when the read failed | `Lead.observe` | TL `outcome` |
| 7 | Lines older than 90 days pruned, a fresh log left alone, at most 20,000 lines | `Ledger.tick` prune, idle ledgers included. This fixes the shortcut at `heartbeat.py:34-36`. | TG `prune` |
| 8 | Reviewer re-requests once per (sha, reviewer) | `Lead.observe` | TL `rerequest` |
| 9 | A resumed lead's wake names its conversation from the worker record | `Lead` | TL `resumed conv` |
| 10 | Dependency waits; invalid dependency alerts | `Ledger.tick` (pure) and `Lead.check` | TR `open_rows`, TG `dependency` |
| 11 | A released wait set active with `wait_for` cleared by `ledger set --if` before the wake; a wait the lead changed first left alone with nothing sent; a failed delivery parks the lead again | `Lead.check` | TL `release` (3 cases) |
| 12 | Silence while healthy or when reads fail | all objects | TL, TG `quiet` |
| 13 | Each live lead's Reason status set every cycle as its own conversation; none for a gone lead; a failed set retried next cycle | `Lead.check` | TL `status` |
| 14 | The handled-line skip | dropped: it seeds loop mode's alert set, and the launchd `--once --all` never passes one | none |
| 15 | Ready notice held until `cos evidence` passes at the head, once per head and evidence file, a rewritten file at the same head checked again; a failure is a `decision: evidence:<task>` alert with its lines, the lead told once per head, the board's `evidence ✗`; a pass clears it and sends the notice with the review and unproven lines | `Lead.observe` | TL `evidence` (6 cases), TB |
| 16 | `unresolved:<task>@<sha7>` once a delivered wake's key is still the PR's `COS_WAKE_STALE_MIN` after delivery, by wall time and not before, once per key, kept through a failed read, cleared by a push or the PR ending | `Lead.stale` timer and `Lead.observe` | TL `stale` |
| 17 | CI rounds: a new head that shares a failed check counts, through pending CI, not a conflict wake or a failed send; another check, a green read or a new owner starts over; `round <k>` from 2; `ci-rounds:` at 3 and per further red head; the board's `ci round <k>, chief told:` | `Lead.observe` | TR `ci_round`, TL `rounds`, TB |
| 18 | `--board` groups read from the snapshot with no `gh` call; the `inbox:` line | `board.py` | TB |
| 19 | `--board --all`: a section per ledger, one line for no snapshot or no open task, no `gh` call or write; `--live` refreshes every ledger | `board.py`. `--live` reads GitHub and writes nothing. | TB |
| 20 | One cycle's call counts: one GraphQL call for one owner's PRs, one `who`, `heartbeat-sent.json` saved after each send | one GraphQL call per owner per tick, in `Poller` (TP). "Saved after each send" becomes one journal entry per `ctx.run`. | TP, TL `journal` |
| 21 | A task with bad data skipped with a `bad-data:` alert while the rest act | `Ledger.tick` validation | TG `bad-data` |
| 22 | Liveness and sends matched on the task's owner; `owner:` alerts; resume as the owner | `Lead.check` | TL `owner` |
| 23 | Alerts delivered once as inbox items and bells, with retries and `cleared` answers | `Ledger.tick` | TG `alerts` |
| 24 | The loop never exits on an alert | dropped: there is no loop | none |
| 25 | A lead's item popped up when no chief is live, or sent once to a live chief; the human's pop-up when the chief has no address | `Ledger.tick` driver waits | TG `driver-wait` |
| 26 | A ready notice recorded for the chief; none while any flag is set; an approval's body is no flag | `Lead.observe`; flags in `prstate.derive` (unchanged) | TL `ready`, existing `prstate` cases |
| 27 | An ended PR's failed inbox item or chief ring falls back to the human's pop-up once; the close held only when that fails too | `Lead` end | TL `end fallback` |
| 28 | A head with no checks not ready until it has had none for two minutes; a new push starts the wait over | `PR` grace (`objects.py:200-207`) and the Settle rule | TD (exists), TL `no checks` |
| 29 | The base sha in a conflict's wake key | `prstate.wake_key`, unchanged | existing |
| 30 | `--once --all`: one GraphQL call across ledgers, inbox-only ledgers included, the `solo` ledger skipped, a held lease skipped, nothing repeated across runs | dropped as a mode. Across ledgers is one `Poller` per owner. Inbox-only ledgers tick. `solo` is gone. The lease becomes per-key exclusivity. Repeats are stopped by `Lead` state. | TP, TG `inbox-only` |
| 31 | A ready notice's say retried once | `Lead.observe` | TL `say retry` |
| 32 | PR alerts kept while the PR cannot be read | `Lead.alerts.pr` persists with no read | TG `unread` |
| 33 | Old wake marks honoured | the adopt import only | TR `marks` |
| 34 | Due reminders sent once to a live lead (a failed send alerts and retries) or added to a gone lead's resume text | `Lead.check` | TL `remind` |
| 35 | A tracked task's lead alone gets a PR's WAKE, and no other session on its branch | `PR.leads` | TL `sole recipient`, TPR |
| 36 | The lead told once when its PR ends; the lead of a refused close told why once; the human's pop-up for the close that succeeds, none when the human merged it in the last 10 minutes | `Lead` end | TL `end` |
| 37 | Untracked sessions offered the PR in one line (all the offer cases with the stub admin `/query`) | dropped in PR 1 (section 6) | none |
| 38 | A failed `who` changes nothing and holds an ended PR's close at most 3 cycles, then tells only the lead | `Lead` end (`who_held`) | TL `who hold` |
| 39 | The lessons ask, once per head, to a lead woken with no `lesson:` line when its PR turns ready; never with a lesson or unwoken | `Lead.observe` | TL `lessons` |
| 40 | Paced ledgers: skip, `paced:` line, due runs, `last_full`, expiry, unreadable files, board line | dropped with pace (section 6) | none |
| 41 | The root hub: a merge fast-forwards a clean root on its default branch; a dirty, off-branch, diverged, failed-fetch, locked-index or would-overwrite root left byte for byte and named once in the `ended:` item; a closed PR leaves the root | `effects.fast_forward` under the root flock, called by `Lead` end | RH (all cases), TL `root note` |
| 42 | The include refresh through stub `wt-impl`: from the root before a resume; before a live wake only for a clean worktree at `origin/<branch>`; a failure costs one stderr line and not the resume | `effects.refresh_includes`, called by `Lead` | RH, TL `includes` |
| 43 | Unknown options refused | `cos durable adopt` and `release` usage | test_cli |
| 44 | `vanished:` when more than half of the resumable leads, 2 at least, leave `rex-agents status --all` in one cycle | `Ledger.tick` | TR `gone_together`, TG `vanished` |
| 45 | Silent chase: one chase, then `silent:` after 3 ignored ticks | `Lead.check` | TL `chase` |
| 46 | The stalled notice after `COS_STALLED_MIN` with no flags | `Lead.observe` | TL `stalled` |
| 47 | `human-wait:#n` alerts and the human's reminder | `Ledger.tick` | TG `human-wait` |
| 48 | The directory PR cache: lifecycle reads, merges final, closes rechecked | `Poller` lifecycle keys and `PR.last` | TP `lifecycle`, test_directory |

Other suites the retirement touches: `tests/cos-heartbeat-owner.py` is deleted. `test_chief`'s "a heartbeat outliving its chief" becomes "a Ledger tick outliving its chief". `test_cli`'s `cos pace` and heartbeat-job cases are deleted. `test_watches`, `test_queue` and `test_directory` switch their fixtures from snapshot files to a stub admin `/query`.

## 6. Deprecated systems

| System | Keep or delete | Reason |
|---|---|---|
| Untracked-session offers (`Untracked`, `heartbeat.py:1068-1175`), `.sessions/pr-state.json`, `.sessions/lock`, the `<url>:offered:<to>` marks | Delete, PR 1 | They message a session that never pushed and never ran `cos watch`, which is the noise #59 set out to stop. A session that pushes is subscribed by the hook. Anyone else runs `cos watch`. They are also the only reason the heartbeat reads Restate (`heartbeat.py:1107`). |
| `.sessions/wakes.jsonl` reader | Delete, PR 1 | Nothing has written it since #83. `watches.py:233` still reads it. |
| `watch:` marks and their cleanup in `cos durable migrate` | Delete, PR 1 | No reader is left (#85). Only the migrate cleanup touches them (`cli.py:594-602`). |
| `cos durable migrate`, `claim.read_claims`, `claim.claim_path`, the doctor's migration check | Delete, PR 1 | On this machine `.sessions/claims` holds 0 files and the `solo` ledger has 0 open tasks (measured 2026-11-26). |
| The `solo` ledger and `kind=solo`: `acted_ledgers()`, the `kind` filter in `poller.tracked()`, `directory.py`'s `solo` role, `cli.py:763-770` | Delete, PR 1 (`tracked()` in PR 4) | `cos watch` stopped writing it in #83. The data stays on disk. Only the code that reads it goes. |
| Old bare wake marks (`<pr>:wake` without `@owner`) | Honour in the adopt import, then delete in PR 8 | cos-Code holds 5 and cos-corgea holds 1 (measured). The import turns them into `wake.key` so they are not re-woken. |
| v2 ledger folding (`cos/ledger/model.py:35-43,109`) | Delete, PR 2 | All 7 live ledgers hold only v3 events (measured: `jq .v` over every `events.jsonl`). It is dead code, not WAKE noise, so it gets its own PR. |
| `cos pace`, `heartbeat-pace.json`, `pace.py` | Delete, PR 8 | Pace skips whole cycles to save GitHub and Rex reads when nothing moves (#46). After the move, GitHub reads run per repo owner at 60 s only while a key is hot, and at 330 s otherwise. The Ledger tick reads only local state. Nothing is left to slow down. The chief loses a knob. If cost ever needs one, `COS_LEDGER_S` is the place. |
| `heartbeat.lock`, `cos-heartbeat-owner.py`, `cos heartbeat --owner` | Delete, PR 8 | Restate's per-key exclusivity gives one `Ledger` tick at a time. `leases.py` stays because `chief.lock` uses it. |
| `--once --all`, loop mode, the handled line, `COS_HEARTBEAT_INTERVAL` | Delete, PR 8 | Durable ticks replace them. AGENTS.md already bans loop mode on a real ledger. |
| `pr-state.json`, `heartbeat-sent.json`, `directory-prs.json` | Delete, PR 8 | `PR.last`, `Lead` and `Ledger` state replace them (section 4, read side). The files stay on disk as history, and nothing reads them. |
| `poller.tracked()` and the `tracked` flag in `PR.observe` | Delete, PR 4 | `PR.leads` replaces them. The Poller stops reading every ledger board on every tick. |
| `PR.ack` | Deleted by the Branch ack PR | A push acks through Branch's pointer. |
| `chief.lock`, chief address, `cos revive` | Keep | They make the chief exclusive and resume it. They do not poll. |
| `docs/heartbeat-daemon.md` | Keep, with a first line pointing here (PR 8) | It records why launchd and owner identity were chosen. |

## 7. Migration

Each step is one PR with its own checks. Until PR 7, the heartbeat wakes every lead. PR 7 moves one ledger at a time, under that ledger's heartbeat lease, with its marks. A lead is never owned by both sides or by neither side. PR 8 lands only after every ledger has run on Restate for 3 days with no release.

### PR 1. `refactor(heartbeat): delete untracked-session offers and solo leftovers`

- Change: delete `Untracked` and its call sites in `once_all` and `loop`, `.sessions/pr-state.json`, the `.sessions` lease, the `.sessions/wakes.jsonl` reader, `cos durable migrate`, the claim-file readers, the doctor's migration check, `acted_ledgers()`'s `solo` filter (the function returns `ledgers()`), and `directory.py`'s `solo` role.
- Unit: delete the offer cases from `tests/cos-heartbeat.sh`. Add one case: a session in a worktree on an untracked flagged PR's branch gets nothing, and `.sessions/pr-state.json` is not written. In `test_watches`, nothing reads `.sessions/wakes.jsonl`.
- Live, after `make install`, scenario "no offers, leads unchanged". Pass when, over 2 launchd cycles (11 min): `.sessions/pr-state.json`'s mtime does not move; `heartbeat-launchd.log` has a `== cos-cos` line for each run and no `Traceback`; and a lead PR that turns red in that window has a `wake` line in its ledger's `wakes.jsonl`.
- Rollback: revert and `make install`. The offer marks are still in `.sessions/heartbeat-sent.json`, so no offer repeats.

### PR 2. `refactor(ledger): drop v2 event folding`

- Change: delete `_apply_v2` and its branch in `fold`. Independent of the rest, and it can land in parallel.
- Unit: `fold` sends every event to `_apply_v2` unless `v` is 3 (`model.py:39-42`). After the change, an event whose `v` is not 3 is refused with its seq named. `test_ledger`'s "v2 events folded" case becomes that refusal.
- Live: `cos board --all` prints the same boards before and after install (`diff` of the two outputs is empty).
- Rollback: revert.

### PR 3. `refactor(bin): move the heartbeat's effect helpers to effects.py`

- Change: move `run`, `read_json`, `git`, `main_checkout`, `fast_forward`, `refresh_includes`, `read_board`, `live_workers`, `pane_records`, `classify`, `open_rows`, `conversation_address`, `resume_hint`, `as_reason` and the packet fallback from `heartbeat.py` to `cos/bin/effects.py`, which stays 3.9-compatible. `classify` and `since` take `now`. Add timeouts to every subprocess call. Add the root flock to `fast_forward` and `refresh_includes`. `heartbeat.py`, `objects.py`, `poller.py`, `review_queue.py` and `watches.py` import from `effects`.
- Unit: `make test` green with no test changed but imports. New TR cases for `classify(now)` and the root flock: two `fast_forward` calls at once both succeed, and one waits.
- Live, scenario "same heartbeat". Pass when 1 day of `heartbeat-launchd.log` has no `Traceback`, and `cos board --all` shows the same groups as before.
- Rollback: revert.

### PR 4. `feat(durable): Ledger binds lead PRs; Poller drops tracked()`

- Change: add `Ledger` with `start`, `tick` (bind, unbind and lifecycle keys only), `stop` and `get`. Add `PR.bind`, `PR.unbind`, `PR.leads` and `PR.last`. `PR.observe` skips session delivery while `leads` is non-empty and records `last`. It forwards nothing yet. Delete `poller.tracked()` and the `tracked` argument (an old `tracked` key is ignored, rule 1 of safe redeploys). Lifecycle keys go into `Poller`. `cos durable serve` starts each `Ledger`. The claim hook sends `lead: {ledger, task}`.
- Harness: TG `bind` (a task's PR is bound within one tick, unbound when the task is done or dropped, a push binding with no matching task unbound), TP `lifecycle`, TPR `leads silence subscribers` (a bound PR wakes no subscriber, sends no ready pop-up and no end notice), and a `Ledger.stop` case that cancels the scheduled tick.
- Live, scenario "shadow binding". Pass when, for 2 hours:
  - `cos durable status` shows one `Ledger` object per ledger directory;
  - every open task with a `pr` appears in its `PR`'s `leads` within 330 s of `ledger set pr=`;
  - for each lead PR, `PR.last.wake_key` equals `pr-state.json`'s `wake_key` in every sample taken 60 s after a heartbeat cycle;
  - no `PR` with `leads` gains a `delivered` entry.
- Rollback: `cos durable` sends `Ledger.stop` to each ledger, then revert. Until the stop has run, a scheduled `Ledger.tick` would target a removed service.

### PR 5. `feat(durable): Lead handles its PR's reads (dark)`

- Change: add `Lead` with `observe`, `stale`, `adopt`, `retire` and `get`, and `Ledger.log` and `Ledger.report`. `PR.observe` sends each read to each bound `Lead`. `Lead.observe` holds rows 4-9, 15-17, 26-29, 31-32, 35-36, 38-39, 41-42 and 46 of the map in section 5. It acts only once it has a task row, so it does nothing in this PR.
- Harness: TL for each row named. TG `log` and `prune`.
- Live, scenario "dark Leads". Pass when, for 1 day: the admin query `SELECT count(*) FROM state WHERE service_name='Lead' AND key='task'` returns 0; the `Lead` objects of bound PRs hold `pr` with a `pr_cycle` that is at most one poll old; and `wakes.jsonl` gains no line from `Ledger.log` (no record has an id that the heartbeat did not write).
- Rollback: revert. `Lead` state is `pr` only and has no effects.

### PR 6. `feat(durable): Lead and Ledger supervise on the tick (dark)`

- Change: add `Lead.check` (rows 1-2, 10-13, 22, 34, 45 and the resume path) and the rest of `Ledger.tick`: the fan-out, alert delivery, driver and human waits, `bad-data:` and `vanished:`. Everything is gated on `adopted`. No ledger is adopted in this PR.
- Harness: TL and TG for each row named. TR for the pure functions.
- Live: the same predicate as PR 5. No `Lead` has `task`, and no `ledger ask --as heartbeat` item has a key that the heartbeat did not write.
- Rollback: revert.

### PR 7. `feat(durable): adopt and release a ledger; the read side and the doctor job`

- Change:
  - `cos durable adopt <ledger>|--all` calls `Ledger.adopt`. In one `ctx.run`, it takes `heartbeat.lock` (waits up to 60 s for a running cycle), reads `heartbeat-sent.json`, writes `restate-owned`, and lets the lock go. It then sends `Lead.adopt` with each open task's marks, using the table below, and starts the fan-out.
  - `cos durable release <ledger>|--all` calls `Ledger.release`. It reads each `Lead` through `get`, writes the marks back into `heartbeat-sent.json` with the same table, removes `restate-owned` under the lock, retires the `Lead`s and stops the fan-out.
  - The heartbeat skips a ledger that holds `restate-owned`, checked again after it takes the ledger's `heartbeat.lock` and before `run_cycle`. `once_all` lists its ledgers and reads GitHub before it takes each lease, so an adoption in that gap would otherwise leave both sides acting. Filtering `acted_ledgers()` alone is not enough. A loop-mode heartbeat holds the lease for its whole life, so `adopt` times out on its ledger and changes nothing until it stops. PR 8 deletes both checks.
  - `cos board`, `cos queue`, `cos pr`, `cos watches` and `cos directory` read an adopted ledger from Restate through `board.py`, and the others from the files.
  - Add the `cos doctor --alert` launchd job (3.8).
- Harness: TG `adopt` (no duplicate wake, alert, ready pop-up or reminder after adopt; an open wake's outcome line is written by `Ledger.log`; an alert item keeps its number and is answered `cleared` later), TG `release` (the heartbeat's next cycle sends nothing that `Lead` had sent), and a round trip: adopt, release, adopt leaves the same `Lead` state. TB against a stub `/query`. test_cli for the doctor job and the `adopt` and `release` usage.
- Live: the cutover below, cos-cos first.
- Rollback: `cos durable release --all`, then revert.

| Mark in `heartbeat-sent.json` | Field after import |
|---|---|
| `<pr>:wake` (a bare value gets `@<owner>` added), `<pr>:wake-open`, `<pr>:woken-at` | `Lead.wake` |
| `ci-rounds:<task>` | `Lead.ci` |
| `<pr>:evidence`, `<pr>:evidence-told` | `Lead.evidence` |
| `<pr>:ready`, `:ready-said`, `:ready-told`, `:lessons-asked` | `Lead.ready` |
| `<pr>:stalled`, `<pr>:rerequested:<login>` | `Lead.stalled`, `Lead.rerequested` |
| `chase:<task>`, `resume:<task>` (a value of `1` means the current owner) | `Lead.chase`, `Lead.resumed` |
| `remind:#n` | `Lead.reminded` of the task that holds reminder `n` |
| `<pr>:ended*`, `<pr>:root`, `<pr>:who-held`, `<pr>:close-told` | `Lead.end` |
| `alert:<name>`, `count:<name>`, `rang:<name>` | `Ledger.alerts` |
| `driver-wait:#n` | `Ledger.driver_waits` |
| marks of PRs whose task is done or dropped | not imported |

### Live step. Adopt the ledgers (no code)

1. Check before the first adoption: `cos doctor` is clean (no paused invocations, the `Ledger` ticks on time), and PR 4's shadow predicate held for the last day.
2. `cos durable adopt cos-cos`. It is the dogfood ledger and had 4 open tasks on 2026-11-26.
3. Watch it for 1 day. Pass when all of these hold:
   - `heartbeat-launchd.log` has no `== cos-cos` line after the adoption time.
   - `wakes.jsonl` has no two `wake` lines with the same (task, sha, flags) within 30 minutes.
   - The rate of re-wakes on the same head at the next cycle is at or below the baseline of 14 in 138.
   - Every lead PR that gains flags in `PR.last` has a `wake` line within 3 minutes of the read that settled it.
   - A merged PR's task reaches `done` within 2 Ledger ticks, with an `ended:` item and a successful `cos close`.
   - `cos board` shows the same groups from Restate as `cos board --live` shows from GitHub.
4. Drill the rollback once. `cos durable release cos-cos`. Pass when `== cos-cos` returns to the heartbeat log within 6 minutes and the heartbeat sends nothing that `Lead` had already sent. Then `cos durable adopt cos-cos` again.
5. `cos durable adopt cos-corgea`, the busiest ledger (292 marks), and watch it for 1 day with the same predicates.
6. `cos durable adopt --all`. Leave it for 3 days.

The rollback for each ledger is `cos durable release <ledger>`.

### PR 8. `refactor: retire the heartbeat`

- Change:
  - delete `heartbeat.py`'s cycle (`Cycle`, `deliver`, `once_all`, `loop`, `main`), `cos-heartbeat`, `cos-heartbeat-owner.py`, `pace.py`, `cos heartbeat` and `cos pace`;
  - delete the `restate-owned` gate, `adopt`, `release` and the mark table. A new ledger's `Ledger.start` acts at once;
  - remove the launchd heartbeat job through `install-launchd --refresh`, which already removes a retired job that runs this cos (AGENTS.md);
  - delete the file readers of `pr-state.json`, `heartbeat-sent.json` and `directory-prs.json`, and `tests/cos-heartbeat.sh` and `tests/cos-heartbeat-owner.py`;
  - update README (Heartbeat and "Who gets a WAKE"), AGENTS.md, `cos/agents/cos.md` (lines 10-26, 51, 59-65: alerts come from `cos durable`, no pace) and `cos/agents/lead.md` (lines 40, 80, 100, 108: "`cos durable` reads every PR").
- Unit: `make test` green, with every row of section 5 now in TL, TG, TR, RH or TB.
- Live, scenario "heartbeat gone". Pass when:
  - `launchctl list | grep cos-heartbeat` prints nothing;
  - no `pr-state.json`, `heartbeat-sent.json` or `heartbeat-pace.json` mtime moves for a day;
  - `cos board --all` works;
  - a drill of `launchctl kill TERM gui/$UID/com.0xjgv.cos-durable` with KeepAlive off pops up the human within 15 minutes through the doctor job. Turn KeepAlive back on after the drill.
- Rollback: `cos update <previous tag>`, then `cos install-launchd --refresh`, which reinstalls the heartbeat job, then `cos durable release --all` from that version.

### Why this order

- PR 1 to PR 3 subtract and move. The heartbeat still does everything, so a broken step shows up as a test failure or a `Traceback`, not as a lost wake.
- PR 4 proves on live data that Restate reads lead PRs the way the heartbeat does, before anything acts on those reads.
- PR 5 and PR 6 land the new code dark. Their live check is that nothing acts.
- PR 7 is the first change in who owns a lead. Ownership moves under the lease that every heartbeat cycle takes, together with the marks. One switch, the `restate-owned` file, decides ownership for both sides.
- PR 8 deletes only after every ledger has run 3 days with no release.

## 8. Risks and what stays unproven

| Risk | Effect | Mitigation | Status |
|---|---|---|---|
| Restate becomes the single point of failure for every lead | If `restate-server` or `cos durable serve` is down, no lead gets a wake, a resume, a close or an alert. Today the heartbeat needs only launchd, `gh`, Rex and Reason. | KeepAlive on both launchd jobs; the `cos doctor --alert` job; `cos board` says `restate: unreachable`. | The doctor job is new. Its 15-minute bound is a design value, not measured. |
| A redeploy replays in-flight invocations on new code | A journal mismatch pauses the invocation, and the pause holds its key. That `Lead` or `Ledger` stops until someone kills the invocation. | The rules in section 4; short handlers; the doctor job reports pauses; a killed invocation is rebuilt from state on the next tick. | Unproven that a paused exclusive invocation holds the key in restate-server 1.8.1. A TG case in PR 4 settles it. |
| The behavior port drops an edge case | 48 behaviors move from 2,608 lines of bash to new tests. A missed case is a lost wake, a duplicate wake or a wrong close. | The map in section 5 is the checklist. Dark landing. One ledger at a time, cos-cos first. A rollback drill before the second ledger. | Open until PR 8. |
| The lead and push binding lags | A session subscribed by push to a PR that a new ledger task adopts, such as maintenance of an existing PR, can get a wake before the next Ledger tick binds the lead. | The hook binds a lead's own pushes at once. The window is one Ledger tick, at most 330 s. | Accepted. It is a bystander's extra message, not a missed wake. |
| GitHub GraphQL budget | Hot ticks read a hot PR 5.5 times as often. At 2 points per PR per read, 10 PRs hot for an hour cost 1,200 of the 5,000 points per hour on one account. | One read per PR instead of two (the double read ends in PR 4); hot only while a key settles (Settle PR). | 2 points per PR is measured. Hot hours per day are not. |
| Thread pool exhaustion in the endpoint | A synchronous `ctx.run` runs in the default executor (`restate/server_context.py:903-910`), which has min(32, CPUs + 4) threads. Many long effects at once could queue every handler. | Timeouts on every effect; about 10 leads at once on this machine. | Inferred from the SDK source, not load-tested. |
| At-least-once effects | A crash between an effect and its journal entry repeats it: a second Reason message, a second `rex-agents resume`, or a second `ledger ask` (the `--key` makes that one safe). | The same exposure as the heartbeat between a send and `save()`. `rex-agents resume` of a live pane: see below. | Unproven what `rex-agents resume` does when the pane is already open. |
| Alert delivery is one tick later | An alert reaches the chief up to 330 s after the read that found it. | Wakes do not wait for the tick, and only alerts do. | Accepted. |
| A delayed send to a removed service | A rollback that reverts a new object while a tick is scheduled. | `Ledger.stop` cancels the tick by its invocation id before any revert. | Unproven that `cancel_invocation` cancels a scheduled send in 1.8.1 and SDK 1.4.2. A TG case in PR 4 settles it. |
| `rex-agents resume` racing a release | A release while a `Lead` is mid-resume can let the heartbeat resume the same lead again. | Release only as rollback, under `heartbeat.lock`. | Accepted for rollback. |
| Hook environment | Binding at push needs `LEDGER_DIR` and `LEDGER_AS` in the hook's environment. | `Ledger.tick` binds every lead anyway. | Unproven: no live `PostToolUse` capture of the hook's environment. #59 flagged the same gap for its payload. |
| The read side needs Restate | `cos board` and `cos queue` fail while Restate is down, and that is when the chief needs them. | `cos board --live` reads GitHub directly. | Accepted. |

Not designed here:

- GitHub webhooks in place of polling (`docs/protocol-loop-design.md:239`).
- Codex leads' session hooks (#84).
- A `rex-agents --owner` flag in place of setting `CLAUDE_CODE_SESSION_ID` (`docs/heartbeat-daemon.md`, follow-ups).
