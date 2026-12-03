# Wake triage: can a cheap check skip review wakes that change nothing?

Result: no triage earns a place in front of review wakes.
The one clear waste is a stale wake redelivered after its session already pushed, which needs a fix in the wake path, not a triage.

## Method

`scripts/wake_triage.py rebuild` finds each review WAKE (flags `review-threads`, `pr-comments` or `changes-requested`) in this machine's Claude Code transcripts and labels it by what the woken session did in its wake window: `change` (a push after an edit or commit),
`answer` (a reply or resolved thread the session sent to GitHub, or `cos ack`, no push),
or `nothing`.
`score` prints base rates per item class and scores skip rules.
Rules were fixed on the train set (wakes before 2026-12-02) before any held-out scoring, then scored on the held-out set (2026-12-02 to 2026-12-03).
After that scoring, review found two history rules could use a delivery to another session or an answer given after the scored wake arrived; both now count only outcomes that existed when the scored wake arrived, and a redelivery only to the same session, which moved one held-out row.
The labelled rows hold private review text, so they stay out of git; this file holds aggregates only.

Labels were checked against GitHub.
The push signal agreed with GitHub's activity API on 142 of 142 wakes, and the change label agreed with the PR's commits in the window on 309 of 322.
A hand check of 10 random wakes agreed on 10.

## Data

456 WAKE deliveries arrived from 2026-11-29 to 2026-12-03 13:04 UTC; 322 were review wakes, to 84 sessions, on 233 heads.
No Codex or Antigravity session received one.
31 review wakes also carried `ci-failed` or `conflict`, so no triage could skip them.

| Review-only wakes | change | answer | nothing |
|---|---|---|---|
| 291 | 130 | 145 | 16 |

A review-only wake costs a median 201k units (input 1, cache write 1.25, cache read 0.1, output 5), p90 693k.

Share of items whose wake changed code, all 322 wakes:

| Item class | Items | Changed |
|---|---|---|
| Codex thread, P2 | 46 | 83% |
| Human thread | 24 | 62% |
| Corgea bot thread, high | 162 | 39–45% |
| Corgea bot thread, nitpick | 155 | 39% |
| Corgea bot thread, medium | 144 | 26% |
| Codex thread, P1 | 6 | 83% |
| Corgea bot review body | 133 | 2%, and 84% came with threads, so its own effect is unknown |
| Codex review body | 39 | none alone: each is only the review receipt and came with threads |

No class has a change rate near zero, so no split by author, kind or priority skips safely.

## Rules on held-out data

186 held-out wakes over 1.54 days; per week is scaled by 7 / 1.54.

| Rule | Skipped | Wrong skips | Units saved per week |
|---|---|---|---|
| only bot review bodies of low risk | 9 | 1 | 5.2M |
| only review bodies | 11 | 3 | 8.8M |
| wake key redelivered to the same session | 14 | 3 (none a lost review) | 21.7M |
| only Corgea medium threads | 32 | 5 | 33.2M |
| only nitpick threads | 26 | 10 | 26.8M |
| only bot items | 134 | 58 | 210.8M |
| every item already answered or changed before the wake arrived | 19 | 4 | 24.8M |
| low-risk bot review bodies or a redelivered key | 23 | 4 | 26.9M |

Delaying a skipped wake to the next wake on its PR saves almost nothing: most later wakes come from the session's own push, so a skipped wake has no later one to ride.

## Why a model triage is not worth trying

The wakes that change nothing are mostly `answer` wakes (145 of 161): the session reads a bot finding, declines it, replies and resolves the thread.
Skipping such a wake does not remove that work; the thread stays open, keeps the PR off ready, and returns in the next wake.
The findings behind them change code 26–45% of the time, so even a model with 90% recall would hide about 4 in 100 bot findings that needed a fix.
True `nothing` wakes are 17 of 322, and 10 of them are redeliveries.

## The waste worth fixing

17 wakes were a key already delivered to the same session 1 to 100 minutes earlier (median 32).
Every first delivery was labelled `change` and had pushed before its redelivery arrived, so each redelivery named a head the session had already pushed past.
They cost 9.0M units, about 16.1M per week over the 3.94 days of data.
The held-out rule row saves more per week (21.7M) because redeliveries bunch there: 15 of the 17 fall in the 1.54 held-out days and 2 in the 2.39 train days.
That bunching suggests a recent change in the wake path, not a steady rate; it is unproven.

## Limits

- Transcripts from this mini only, 2026-11-29 to 2026-12-03; the MacBook's are not here, and held-out covers 1.54 days, so the weekly numbers are rough.
- GitHub's activity API returns 404 on two Corgea repos, so their pushes rest on the commit check alone.
- A GraphQL thread reply cannot be mapped to its thread, so item labels on wakes with several threads are coarser than wake labels.
- Codex P3 threads never occurred, so a P3 rule is untested.
- 21 wakes' windows ran to the end of a transcript less than a day old when the rows were rebuilt, so a later push could still relabel them.
- A reply or resolve counts only when a command, or a script whose text the transcript holds, sends it; a script made outside the transcript counts as nothing.
