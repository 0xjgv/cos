# Autonomy at minimum tokens: plan

Status: plan for one unattended run on branch `autonomy-min-tokens`. Base: main @ e998a5c. Nothing here is installed on any machine by this run.

## Goal

Make agents more autonomous while keeping tokens at a minimum. This plan measures both sides of that goal first, then adds the two cheapest nudges.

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

Data shape, one row per PR:

```
{"pr": url, "state": "MERGED" | "CLOSED" | "OPEN", "opened_at": iso, "ended_at": iso | null,
 "sessions": [conv, ...],
 "tokens":  {"before_open": T, "after_open": T},     T = {calls, input, cache_read, cache_write, output, units}
 "prompts": {"before_open": P, "after_open": P},     P = {human, peer, system}
 "wakes": int, "nudges": int}
```

- `sessions` comes from two places: ledger tasks (`pr` and `owner` fields) and the `PR` objects' subscribers (one admin query). An unreachable admin API leaves the ledger tasks and one line saying so.
- `tokens` sums the `usage` of every assistant message in each session's transcript, its subagents' transcripts included, once per message id. `units` weights the classes as input 1, cache write 1.25, cache read 0.1, output 5.
- The split is the PR's `createdAt`. After it, the heartbeat governs the spend.
- `prompts.human` counts prompts whose origin is `human`. A chief that types through Rex counts as human, so this is an upper bound on your own touches.
- `wakes` counts WAKE receipts in the transcripts. `nudges` counts stop refusals from C2.
- The summary prints, for PRs merged in the window: median and p90 `units` per PR, median and p90 human prompts per PR, the after-open share, and the `units` spent on PRs closed unmerged.

It does not bring `wakes.jsonl` back. The two numbers do not need it.

### C2. Stop gate: nudge at the stop

A `Stop` hook case in `cos claim-hook`. When a session tries to stop, the hook asks the mini whether that session holds a wake it has not answered. If so, the hook refuses the stop once and hands the packet back.

- New handler `Owner.stop` (exclusive, key: the conversation). For each PR in its `prs` that has a `wake`, it reads `PR.get`. The wake is owed when `pending.to` is this conversation, `pending.phase` is `delivered`, `pending.key` equals `last.wake_key`, and `last.flags` is not empty.
- It answers `{"reason": text | null}` and marks `prs[url].nudged = key`, so one wake key is nudged at most once per session.
- The hook prints `{"decision": "block", "reason": text}` and exits 0. With `stop_hook_active` true it sends nothing. With the mini slow or down it prints nothing within 1.5 s and the stop stands.
- The text names the PR and the flags, repeats the packet, and says: if you already handled this, stop again.

A push still acks the wake, so a session that pushed is never refused. `PR` state and the ack timer are unchanged.

Checked by prototype: Claude Code 's `Stop` hook refused one stop, the agent continued with the reason as its next prompt, and the second stop arrived with `stop_hook_active: true`.

### C3. Review rounds: say the round, narrow the ask

`Owner.offer` counts review rounds per PR the way it counts CI rounds: one more each time a wake with a review flag lands on a new head. From round 2 the packet says `review round <k>`. From round `COS_REVIEW_FOCUS` (default 3) the `do:` line asks for fixes to behavior and security only, and a reply and resolve for the rest with no code change.

No hard cap and no new state in `PR`. A cap that stops waking is a product call, left for you with the numbers from C1.

Gate: a read-only study of the nine heavy PRs runs beside C1 and C2. C3 is built only if the study shows that late rounds mostly produced no code change, and its default comes from that study.

## Approaches weighed

| Question | Options | Pick |
|---|---|---|
| Where the wake record for measuring comes from | (a) bring back a `wakes.jsonl` writer in `cos-actions`; (b) rebuild wakes from transcripts; (c) measure per PR from transcripts and skip per-wake rows | (c). The goal's two numbers are per PR. (a) and (b) restore a feature 8f4de3c dropped on purpose. |
| Who decides that a stop is refused | (a) the hook, from an admin SQL read of `PR` state; (b) `PR.session`-style call per PR; (c) one `Owner.stop` call | (c). One round trip, the rule lives on the mini, and the once-per-key mark has one writer. |
| How to stop review loops | (a) hold wakes longer; (b) hard cap, then your queue; (c) round line and a narrower ask | (c). A replay of the week showed (a) removes 8% at 10 minutes. (b) is your call. |

## Not in this run

- Sessions on the mini by default. It changes where `cos start` launches and needs the mini itself.
- A triage model in front of wakes.
- Installing the hook in `~/.claude/settings.json`, or any deploy to the mini.

## Done means

1. `make test` passes at the branch head, as it did at the base.
2. `cos cost` prints hand-computed numbers on a fixture, and on a copy of the real week its total `units` match an independent recount within 1%.
3. In the durable harness a session holding an unanswered wake is refused once with the packet. It is not refused after a push, on a healthy PR, when declined, twice for one key, or when restate-server is down.
4. A real `claude -p` session on a mock repo, wired to the harness, continues after the refusal and stops the second time.
5. The packet shows the round line from round 2 and the narrower ask from the default round, if C3 is built.
6. No test or scenario reached the mini or a real ledger.

## How it runs

One worker per change, each in its own worktree, then one merge into `autonomy-min-tokens`. C1 and C2 touch disjoint files. C3 follows C2 because both edit `cos/durable/owner.py`. A separate worker checks each diff against this plan. Decisions are logged in `docs/autonomy-min-tokens.decisions.tsv`.
