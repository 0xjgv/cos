`tests/test_rsi_replay.py` compares two reviewer policies through the replay CLI.
Distinct defect and review fixtures check union recall, weighted blockers, and wrong findings and material findings on clean controls.
An arm missing a reviewer, a failed review, and a parse error each exclude the case from both policies with a reason.
Spend includes only measured runs, and the denominator exposes missing measurements.
A pilot-only reviewer scores on the pilot and finds no paired cases in the held-out split.
That review has different grades under the strict and default rules.
Bad reviewer arguments and unreadable or malformed metrics return a nonzero exit.
The default command's output matches the example in `tests/rsi_replay.md` on the checked-in metrics.
