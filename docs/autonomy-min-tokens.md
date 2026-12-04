# Autonomy at minimum tokens: plan

Status: plan for one unattended run on branch `autonomy-min-tokens`. Base: main @ e998a5c. Nothing here is installed on any machine by this run.

## Goal

Make agents more autonomous while keeping tokens at a minimum. This plan measures both sides of that goal first, then adds the cheapest nudge, switched off until the numbers support it.

## What one week of data says

Source: `wakes.jsonl` in every ledger for 2026-11-21 to 2026-11-27, joined to the woken sessions' transcripts on the MacBook. 215 wakes on 47 PRs.

| Measure | Value |
|---|---|
| Wake packet | median 1,428 characters |
| Context of the woken session at its first call | median 196,548 tokens |
| Cost of one wake, in input-token equivalents | median 126,469 |
| Share of that cost that is cache reads | 76% |
| Wake windows as a share of the woken sessions' whole spend | 17% measured, about 26% scaled |
| Wakes from review threads or PR comments | 170 of 215 |
| Wakes on PRs woken on five or more heads | 118 of 215, on 9 PRs |
| Wakes with no push and no flag cleared at the next read | 42 of 213 |
| Subscribers per `PR` object on the mini | 1 on each of 26 |

Three facts shape the plan:

- cos reports neither tokens nor human touches per merged PR, so no change can be judged against the goal.
- Nothing writes `wakes.jsonl` since 8f4de3c, so the per-wake record that produced the table above has stopped.
- A session that stops without answering its wake is found 15 minutes later by the ack timer, which then has nobody to fail over to.

## Changes, in build order

### C1. `cos cost`: the two numbers

A read-only tool, `cos/bin/cost.py`, run as `cos cost [--since <date>] [--json]` on the machine that holds the transcripts.

Every API call is charged once, to the PR of the worktree and branch it ran in. Each assistant record in a transcript carries its own `cwd` and `gitBranch` (10,413 of 10,413 records checked), and so does each subagent record. A ledger task's `owner` is the chief that launched it, not the worker, so charging by task owner would bill one chief session to every PR it launched.

Data shape, one row per PR:

```
{"pr": url, "state": "MERGED" | "CLOSED" | "OPEN", "opened_at": iso, "ended_at": iso | null,
 "sessions": [conv, ...],
 "tokens":  {"before_open": T, "after_open": T, "in_wakes": T},   T = {calls, input, cache_read, cache_write, output, units}
 "prompts": {"human": int, "peer": int},
 "decisions": int, "wakes": int, "nudges": int, "would_nudge": int, "acks": int}
```

- The lookup from a call to its PR is a table of `(worktree, branch) -> pr`, built from ledger tasks (`worktree`, `branch`, `pr`) and from the `PR` objects on the mini (each subscriber's `worktree`, the PR's branch). A call whose `cwd` is inside a ledger task's worktree goes to that task's PR on the task's branch, the default branch or none, as a lead's first calls run before its branch exists. A `PR` subscriber's worktree also needs the PR's branch, since it is the cwd of `cos watch` and can be the main checkout.
- A call no row places, on a branch that is not its repository's default and not a detached `HEAD`, goes to the PR GitHub names for that branch. One on the default branch or none in a worktree under `.worktrees/` is looked up by the worktree's own branch, since Claude Code keeps the branch a session started on. The repository is the nearest ancestor of the `cwd` that holds `.git` (for a removed worktree, of the path before `/.worktrees/`), with a GitHub `origin`. The branch reads ride the PR reads' GraphQL call, and a fork's PR from a branch of the same name is not one. Of the PRs that place a call, it goes to the first opened that had not ended when it ran, else to the last that ended within a day before it.
- `units` weights the classes as input 1, cache write 1.25, cache read 0.1, output 5.
- `before_open` and `after_open` split at the PR's `createdAt`. `in_wakes` is the part of the spend between a WAKE receipt and the next human or peer prompt, the rule `cos/bin/actions.py` uses.
- `prompts.human` counts prompts whose origin is `human`. A chief that types through Rex counts as human, so this is an upper bound. `decisions` counts what only you can record: ledger `decision` events and the `PR` object's `decisions`.
- `nudges` and `would_nudge` come from `stops.jsonl`, which C2's hook writes.
- The summary prints, for PRs merged in the window: median and p90 `units` per PR, median and p90 human prompts and decisions per PR, the `in_wakes` share, and the `units` spent on PRs closed unmerged.
- A cohort line accounts for every call read: charged to a PR plus on no PR's branch is the total. A transcript that could not be read and a session in a harness the reader does not support have no countable calls, so they are counted apart, as transcripts and sessions. The five places with the most units on no PR's branch follow, as `cohort.no_pr_top`.
- `acks` counts the `PR` object's `acks` rows, which C4 writes.

It does not bring `wakes.jsonl` back. The two numbers do not need it. A `PR` object is pruned a week after its PR ends, so a session that no ledger task names is found only inside that week.

### C2. Stop gate: nudge at the stop, off until you turn it on

A `Stop` hook case in `cos claim-hook`. When a session tries to stop, the hook asks the mini whether that session holds a wake it has not answered. The mini records it. With `machine.json`'s `stop_gate` at `block` on the mini (`cos machine --write --stop-gate block`), the hook also refuses the stop once. `Owner.stop` reads it at each stop that owes a wake.

- New handler `Owner.stop` (exclusive, key: the conversation). For each PR in its `prs` that has a `wake`, it reads `PR.get`. The wake is owed when all of these hold:
  - `owner` is this conversation, and its subscriber entry is `active`.
  - `pending.to` is this conversation and `pending.phase` is `delivered`. A `pending` with no `phase` reads as `delivered`.
  - `pending.key` equals `last.wake_key`, `last.state` is `OPEN`, and `last.flags` is not empty.
  - The session has not pushed since `pending.at`. A push that lands while the offer is still `offered` cannot ack it.
  - `prs[url].nudged` is not this key, and the hook's `seen` (the `{pr, key}` of its `stops.jsonl` rows for the session) does not hold this PR and key.
- With no `seen` (an earlier hook) it marks `prs[url].nudged = key`. It answers `{"owed": [{"pr", "key", "flags"}], "reason": text | null}`. `reason` is set only in block mode.
- The hook appends one row per owed wake to `<state root>/.sessions/stops.jsonl`: `{"v": 1, "at", "conv", "pr", "key", "flags", "blocked"}`. With a `reason` it prints `{"decision": "block", "reason": text}`. It always exits 0.
- With `stop_hook_active` true the hook sends nothing. With the mini slow or down, it waits for `Owner.stop` 5 s from its start in all (10 ms minimum); then it prints nothing, and the stop stands.
- The reason is two lines. It names the PR and the flags, says the packet is above, and says: if you already handled this, stop again. It does not repeat the packet or its `WAKE` header, which `cos/bin/actions.py` would count as a second receipt.

Known limits, accepted:

- A reply or a resolved thread needs no push, and `last` keeps the old flags until the next read. The gate then refuses a stop it should allow, once. The reason tells the session to stop again.
- The hook writes its row only after it prints the reason, so a hook that times out names nothing and the next stop names the wake again.

Checked by prototype: Claude Code's `Stop` hook refused one stop, the agent continued with the reason as its next prompt, and the second stop arrived with `stop_hook_active: true`.

### C3. Review rounds: dropped from the build

The first draft counted review rounds per PR and narrowed the ask from round 3. astra's objection holds: a CI round requires the same named check to fail twice, and a review round has no such link. A new reviewer can ask for a real fix on the third head, and a narrower ask would invite the session to resolve it unfixed.

The read-only study of the nine heavy PRs still runs. Its result goes in the report as evidence for your call.

### C4. `cos ack`: let a session answer a wake without a push

Added after a replay of the week's wakes, before any builder finished.

The replay took the wakes that ended with no push and no flag cleared and read what each session did before it stopped. 32 of 35 were found in a transcript:

| What the session did | Wakes |
|---|---|
| Read the PR, decided nothing needed a push, stopped | 15 |
| Replied or resolved on GitHub, no code | 8 |
| Stopped at once, with no tool call | 7 |
| Pushed, seen late by the next read | 1 |
| Edited or committed and did not push | 1 |

The final messages of the first and third rows say why: an automated review that found nothing to fix, a red check that `main` fails too, a thread that waits on your decision, a signing key that only you can unlock. One thread that waited on you woke the same session four times.

So a stop with an unanswered wake is almost never abandoned work. It is a session that has an answer and no way to give it. At the base, the only answer `PR` hears is a push. After `COS_ACK_MIN` the ack timer marks that session `no ack`, finds nobody else, and pops you up to reopen a session that is still open. A `no ack` entry is not offered the next wake either.

The change:

- `cos ack <PR url> <reason>` from the session that holds the wake. It calls a new `PR.ack {conv, reason, ask}`. When that conversation is the PR's `owner`, its entry is `active`, `pending.to` is that conversation and the phase is `delivered`, it clears `pending` and keeps `{key, conv, reason, ask, popped, at}` in `acks` (the last 20). The ack timer then finds nothing pending. The wake key stays in `delivered`, so the same state does not wake again.
- `cos ack --ask <PR url> <question>` does the same and pops you up once with the question, for a wake that waits on you.
- The wake's footer gains one line that names the command.
- C2's reason names it too: push, or `cos ack`, then stop.
- `cos cost` counts `acks` per PR, so the reasons become the list of wakes that should never have fired.

## Review by astra

astra (`gpt-6.2-astra`, xhigh) read the plan and the code. What changed because of it:

| Finding | Checked at | Action |
|---|---|---|
| A ledger task's `owner` is the launching chief, so C1 would bill a chief to every PR | `cos/bin/cos-start:107-109`, `cos/bin/identities.py:54-61` | C1 charges each call by its own `cwd` and `gitBranch`, and prints a cohort line. |
| `createdAt` is a descriptive split, not wake cost | `cos/bin/actions.py:270-322` | C1 adds `in_wakes`. |
| Operator decisions are cheaper to count from the ledger | `cos/ledger/cli.py:201` | C1 reports `decisions` beside `prompts.human`. |
| `decline` clears `owner` and leaves `pending`, so C2 would refuse a session that unwatched | `cos/durable/objects.py:419-428` | The predicate requires `owner` and an `active` entry. |
| A `pending` with no `phase` means delivered | `cos/durable/objects.py:543` | The predicate reads it that way. |
| A push during `offered` cannot ack | `cos/durable/objects.py:389-392` | The predicate compares the last push with `pending.at`. |
| The nudge would repeat the `WAKE` header | `cos/bin/actions.py:279` | The reason names the PR and flags only. |
| Start C2 by recording, not refusing | | Block mode is off by default. `stops.jsonl` holds the sample. |
| Drop C3's narrowing | `cos/bin/effects.py:59-69` | Dropped. |

Not taken in this run: accepting a stop after a verified reply or resolution, which needs a GitHub read at every stop; comparing receipts with retained `PR.report` rows for delivery coverage; and a pilot of a short-context handoff against resuming the full conversation, which astra and the data both point to as the next experiment.

## Approaches weighed

| Question | Options | Pick |
|---|---|---|
| Where the wake record for measuring comes from | (a) bring back a `wakes.jsonl` writer in `cos-actions`; (b) rebuild wakes from transcripts; (c) measure per PR from transcripts and skip per-wake rows | (c). The goal's two numbers are per PR. (a) and (b) restore a feature 8f4de3c dropped on purpose. |
| Who decides that a stop is refused | (a) the hook, from an admin SQL read of `PR` state; (b) `PR.session`-style call per PR; (c) one `Owner.stop` call | (c). One round trip, the rule lives on the mini, and the once-per-key mark has one writer. |
| How to stop review loops | (a) hold wakes longer; (b) hard cap, then your queue; (c) round line and a narrower ask | None in this run. A replay of the week showed (a) removes 8% at 10 minutes. (b) is your call. (c) risks unfixed defects, as astra showed. |

## Not in this run

- Sessions on the mini by default. It changes where `cos start` launches and needs the mini itself.
- A triage model in front of wakes.
- Any change to what a review wake asks for.
- Installing the hook in `~/.claude/settings.json`, or any deploy to the mini.

## Done means

1. `make test` passes at the branch head, as it did at the base.
2. `cos cost` prints hand-computed numbers on a fixture, and on a copy of the real week its total `units` match an independent recount within 1%.
3. In the durable harness, in block mode, a session holding an unanswered wake is refused once. It is not refused after a push, on a healthy PR, when declined, twice for one key, or when restate-server is down. Without block mode it is never refused, and `stops.jsonl` still gets the row.
4. A real `claude -p` session on a mock repo, wired to the harness, continues after the refusal and stops the second time.
5. In the durable harness a session that acks is not marked `no ack` and causes no pop-up when the ack timer fires. Without the ack, the same scenario shows both.
6. No test or scenario reached the mini or a real ledger.

## How it runs

One worker per change, each in its own worktree, then one merge into `autonomy-min-tokens`. C1 and C2 touch disjoint files but for `cos/cli.py`. A separate worker checks each diff against this plan. Decisions are logged in `docs/autonomy-min-tokens.decisions.tsv`.

## Results

Written at the end of the run, 2026-11-29. Nothing is pushed, installed or deployed.

### Against "Done means"

| # | Result | Evidence |
|---|---|---|
| 1 | Met. | `make test` at the branch head: 372 tests, exit 0. The base passed too. |
| 2 | Met. | `tests.test_cost` holds hand-computed fixtures. On a copy of the real week, `cos cost` read 35,696 calls and 978,966,038 units. A recount written separately, run seconds later, read 35,698 and 978,992,778. Two sessions were still writing. |
| 3 | Met. | `tests.test_durable_pr` `StopGateTests` and `StopRecordTests`, and the Stop cases in `tests/claim.sh`. |
| 4 | Met once, on haiku, by a refusal that was itself wrong. | `tests/live_autonomy.py`, scenario `asks-the-human`, second try: refused once, then the second stop stood. The session had resolved its thread one second earlier, so nothing was owed. No session was seen refused and then answering with `cos ack` or a push. The run scored 3 scenarios pass and 4 inconclusive, so the script exits 1. |
| 5 | Met. | `tests.test_durable_pr` `PRAckTests` and `AckTests`. The live run also showed the old path: a session that could not ack went `no ack` and the "reopen one" pop-up fired. |
| 6 | Not met. | One request from a mock session's `cos ack` reached the mini's ingress during a debug run. The mini answered 404, and a read-only query found no state and no invocation for that key. That query proves nothing was left under that PR key. It cannot count the requests sent, and the 404 held only because the mini does not have the `ack` handler yet. `~/.zshenv` exports the mini's addresses and the Bash tool runs zsh. The rig now redirects `ZDOTDIR`. |

### The two numbers, for 2026-11-21 to 2026-11-28

From `cos cost --since 2026-11-21` on the MacBook, with a copied state root.

| Measure | Value |
|---|---|
| PRs merged in the window | 90 |
| Units per merged PR | median 1.65M, p90 7.94M |
| Typed prompts per merged PR | median 1.5, p90 6 |
| Merged PRs with no typed prompt at all | 22 of 90 |
| Decisions recorded per merged PR | median 0 |
| Share of a merged PR's units spent before it opened | 42.8% |
| Share spent inside wake windows | 18.9% |
| Units on PRs closed unmerged | 18.7M on 4 PRs |
| Share of all units charged to any PR | 35.5% of 979M |

The other 64.5% ran on no PR's branch. Sessions on `main` in `~/Code/corgea`, `~/Code/cos`, `thumper` and `doghouse` hold 445M units, more than every PR together. The tool cannot tell a chief from an interactive session there.

A unit is one input token. Cache writes weigh 1.25, cache reads 0.1 and output 5. Typed prompts include a chief that types through Rex.

### What the evidence says about each change

- `cos cost` works and is cheap: about 15 seconds and 5 GraphQL calls a run. The head and the commit before its last refactor gave the same 106 rows on 2026-11-29. The recount checks total units, not which PR a call is charged to. Only the fixtures in `tests.test_cost` check placement.
- `cos ack` is the change that matters. In the live run a haiku session answered every clean no-op wake with `cos ack` on its own, from the footer line alone, and stayed active with no pop-up.
- The stop gate should stay off. The replay found 1 abandoned stop in 32, and the live run refused a session one second after it had resolved its thread. Its record, `stops.jsonl`, is still useful as a count.
- `--ask` was never used in three live tries. The session answered the human's question itself and resolved the thread. That was haiku without the lead prompt, so it is not settled.
- The review round rule was dropped. A study of 77 review items from ten sampled PRs found real defects in 5 of 29 early items and 8 of 48 late ones. That sample cannot show a difference and cannot rule one out.

### What stays open

- `cos ack` can hide a wake the human needed. The live sessions answered the human's question themselves and never used `--ask`, and an ack clears the wake with no pop-up. Nothing measures how often an ack is wrong. Read the `acks` reasons for a week before trusting it.
- Neither the stop gate nor `cos ack` has a measured saving. The replay that motivated `cos ack` classified 32 of 42 candidate wakes by text and command patterns.
- `cos cost` does not say why GitHub refused a read. On 2026-11-29 three runs started within a minute lost 19, 62 and 119 of 171 reads. Two runs a few minutes later read everything, with quota left on both accounts.
- No lead on Opus has run any of this. The live run used haiku, a stub for Reason and a stub for GitHub.
- A wake that arrives while a session is mid-turn may be counted as owed at the end of that turn. A reviewer suspected it and nobody proved it.
- GitHub refused the work account's GraphQL calls on this MacBook twice during the run. A poller-style read costs 42 points per 20 PRs. What used the quota is unknown, and the mini's own reads were fresh.
- `acks` and a session's place in Restate are pruned a week after a PR ends, so `cos cost` over a longer window undercounts both.
- The next experiment, from astra and from the data: hand a wake to a short-context session and compare it with resuming the full conversation.

### To try it

1. Install this branch on the mini and the MacBook.
2. Nothing else is needed for `cos ack`: the wake footer and the lead prompt name it.
3. Add the `Stop` entry from the README to `~/.claude/settings.json` to start recording `stops.jsonl`.
4. Run `cos cost` weekly and watch units and typed prompts per merged PR.
