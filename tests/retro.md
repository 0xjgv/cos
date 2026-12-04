`tests/retro.sh`: `cos retro` records (window,
metrics,
lessons,
decisions (cos decide's, not a v2 log's),
wakes from `wakes.jsonl` with their ids,
outcomes and time to clear (a `via: session` wake left out),
their `actions` from `actions.jsonl` (the last row per wake, a torn row skipped, null with none),
a lesson attached to the latest wake at or before it and none before the first,
torn lines and outcomes with no wake skipped,
mode,
harness (an old task's `profile` field left out),
permission (from the recorded worker, whatever the harness field says: `bypassPermissions` for a Claude one with none or a cleared one, null for a Codex one or none),
PR counts,
nulls when `gh` fails),
a request (`kind: request` on its `new` event) closed by hand left out,
and each lesson's outcome from `distill/outcomes.jsonl` (default `watching`, cause null, count 1;
a cause's distinct tasks across ledgers and newest lesson;
the last row per lesson wins;
`fixed-by` only for a merged PR holding code, an open, closed or prose PR leaving it `watching`;
a lesson on a task created at or after the merge making every lesson of the cause a `failed_fix` with its `merged_at`, a later merged fix clearing it;
torn, foreign and unreadable files skipped).
