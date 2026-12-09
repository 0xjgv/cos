A lead's review stops after one full-diff review and at most two fix-delta rounds on the same `--thread`.
After the second round the lead fixes nothing more: it lists every open finding under `open_risks`, each regression against main first and marked so, and reports `DONE:` once the other gates pass.
A fix that a `WAKE` or the chief's send-back requires after `DONE:` gets one fix-delta round at its new head, so `cos evidence` still finds the review there.
