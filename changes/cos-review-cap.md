A lead's review stops after one full-diff review and at most two fix-delta rounds before `DONE:` on the same `--thread`; a full review restarted on a new thread keeps the count.
After the second round the lead fixes nothing more, whichever reviewer named the finding, an other-harness reviewer included: it lists every open finding under `open_risks`, each regression against main first and marked so, and reports `DONE:` once the other gates pass.
A fix that a `WAKE` or the chief's send-back requires after `DONE:` gets one fix-delta round at its new head, as does the lead's fix of a `cos verify` that still fails after the cap, so `cos evidence` still finds the review there.
The chief sends back only a finding marked as a regression against main.
`tests/live_autonomy.py`'s `review-stops` and `review-fixes` seed one review-fix round and deliver the first fix-delta answer, so a lead under the cap still has a round to fix in.
