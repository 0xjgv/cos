A lead's review stops after one full-diff review and at most two fix-delta rounds on the same `--thread`.
After the second fix-delta round answers, the lead makes no further fix that moves the reviewed head before `DONE:` (a gate that still fails is a `FAILED:`) and lists every open finding under `open_risks`, each regression against main first and marked so.
A fix after `DONE:` that a `WAKE` or the chief's send-back requires gets one fix-delta round at its new head, so `cos evidence` still finds the review at the head.
