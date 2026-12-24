# Can a failed launch get credit for a later merge?

Two reviews in the [historical corpus](cross-family-review.corpus.json) caught a launch writing state that survived its failure.
Both fixes landed before merge.
The [report test](../../tests/test_intervention.py) gives those findings one class, `failed-launch-record`, and reconstructs their tasks in a scratch ledger alongside a control from PR #182 (c01).
The report shows the two affected tasks.
The reconstruction includes no clone or transcripts, so the report flags incomplete coverage on all three tasks.

```text
improvement opportunities:
  0xjgv/cos: 3 merged, incomplete outcome coverage 3/3
    [failed-launch-record] 2/3 affected, confirmed escapes 0
      tasks: cos-lead-permission-mode, cos-one-chief
      human asks 0 on 0/2 tasks
      weighted tokens median unavailable (0/2 tasks)
      no intervention recorded
```

We selected the examples because we knew their outcomes, so this fraction says nothing about how often cos makes the mistake in production.

## Replay

I ran each fix's regression case against both revisions in isolated copies of the package, using the current `scripts/test.py` runner.

| Case | Before the fix | After the fix |
|---|---|---|
| PR #158, d08-k3 | On `7b848b5b`, a failed resume replaced the old chief record with the requested conversation. | On `4ee73c22`, `test_a_failed_launch_restores_the_record` passed. |
| PR #161, d11-k1 | On `bddddc7a`, the failed launch wrote `permission=auto` to the task. | On `1caa60c0`, the failed launch and retry checks in `tests/cos-start.sh` passed. |

## Apply the lesson to build attribution

If a failed attempt publishes its build ID, a successful retry on a second build looks like work by both.
The report then excludes the task as mixed and understates the successful build's workload.

The regression test makes the first build fail to launch the second task, then retries on a different build under the same release tag.
It checks which tasks each build gets in the report.
In a scratch copy, I changed the prepare step in [cos-start](../../cos/bin/cos-start) to write `cos_build` and `terms_digest` alongside `launch_pending`.
The test failed because the candidate lost its one merge and the task appeared as `excluded from build comparisons: mixed`.
The test passes with the existing launch order, which keeps the build and digest pending until launch succeeds.

Run the check with `python3.13 scripts/test.py test_intervention`.
Keep the regression test and the current launch order.
The replay establishes that the test catches this failure mode.
Measuring recurrence in routine work still requires [task outcomes on two clean builds](../../README.md#compare-two-builds).
