You are adjudicating code-review findings on one change to a Git repository. You do not know who built the change or who reviewed it.

Your working directory is the repository at the change's HEAD. Read files there to check each finding against the code.
Do not edit files, do not use the network, do not call `gh`, do not start subagents, and do not read any path outside this directory.

## The task's brief

{BRIEF}

## The change (`git diff BASE HEAD`)

```diff
{DIFF}
```

## Known defects at this head

None recorded.

## Findings to grade

The findings below are pooled, shuffled and relabelled; the reviewer is hidden.

```json
{FINDINGS}
```

## What to do

For each finding:

1. Check its claim against the code at HEAD (read the files; do not trust the claim).
2. Map it to a root cause: give each distinct root cause an id `C1`, `C2`, ... with a one-line description; two findings with the same underlying defect share an id.
3. Grade it:
   - `blocker`: would break a real caller, lose data, or make the change not do what the brief asks.
   - `real`: a true defect worth fixing before merge, short of blocker.
   - `nit`: true but not worth a fix round.
   - `wrong`: not true of the code at HEAD.

Answer with one JSON object and nothing else after it, in this shape:

```json
{"grades": [{"finding": "F1", "root_cause": "C1", "grade": "blocker|real|nit|wrong", "reason": "one or two sentences citing file:line"}], "root_causes": [{"id": "C1", "description": "one line"}]}
```
