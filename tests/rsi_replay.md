# Replay a review policy

`python3.13 tests/rsi_replay.py` compares two policies using the frozen results of the [cross-family review experiment](../docs/experiments/cross-family-review.md).
It reads [the adjudicated per-case metrics](../docs/experiments/cross-family-review.metrics.json) and runs no models.
Use `--baseline` and `--candidate` for space-separated lists of reviewer names from `claude-a`, `claude-b`, `codex` and `gemini`.
Use `--metrics <file>` to replay the same metrics format with another frozen corpus.
Use `--grades r2_strict` or `--grades r2_lenient` for the two-adjudicator bounds defined by the original experiment.
The default uses the original `r3` grades.

Use `--split pilot` to try a policy during development on d03 and d12, the two cases chosen before the original experiment.
The default `--split held-out` reads the other 17 cases, including all five clean controls.
Keep the held-out results out of the improvement author's context until the policy and criteria are fixed.
The original results and grades are public, so this split reproduces the original holdout and cannot establish independence for a proposal informed by those results.
Use a fresh set of cases withheld from the author for an independent test.

A case enters both arms only if every selected reviewer supplied a completed, parseable review.
The report lists each excluded case and why, and exits 1 if none can be paired.
For example, `python3.13 tests/rsi_replay.py --split pilot --candidate claude-a gemini` covers both pilot cases.
On the held-out split, the same policy has no data because Gemini completed no held-out reviews.

Known-defect recall counts a known defect once per case even if multiple reviews find it.
The weighted count gives blockers three points and other material defects one.
Wrong findings count by reviewer and use the selected adjudication rule.
Material findings on clean controls are shown separately because the clean controls only establish that no later fix was found.
Dollars are historical API-equivalent review spend, and time is the sum of recorded reviewer durations.
Runs can overlap, so the sum does not estimate time a lead waited.
The cost and time lines give coverage and sum only the values recorded.

## Recorded comparison

```text
held-out (r3): 17/17 paired cases, clean controls 5
baseline claude-a + claude-b
  known defects found 22/41 (weighted 24/47)
  wrong findings 14, 5 on clean controls
  material findings on clean controls 13
  review cost USD 30.71 (34/34 runs), total review time 5564s (34/34 runs)
candidate claude-a + codex
  known defects found 26/41 (weighted 30/47)
  wrong findings 13, 5 on clean controls
  material findings on clean controls 14
  review cost USD 41.67 (34/34 runs), total review time 13584s (34/34 runs)
```

The mixed pair found four more known defects for $10.96 more across these paired cases.
The strict and lenient grades give the same known-defect recall and show how sensitive other counts are to adjudication.
On the five clean controls, the strict bound counts 13 versus 14 material findings, while the lenient bound counts 28 versus 63.
The original study identifies where the gain comes from: defects that Codex had found before.
A decision to expand the policy depends on fresh comparable evidence, especially where the known defects were first found by humans or other reviewer families.
