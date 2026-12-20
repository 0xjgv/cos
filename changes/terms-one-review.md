A lead fixes nothing its independent review finds until the chief has picked what goes back.
It sends every finding with its origin and its own pick in one `QUESTION:` before its PR opens, regressions against main and failed done criteria first, fixes what the chief sends back in one fix, and gets one fix-delta round on it, whose findings wait for a pick too.
The cap of two fix-delta rounds is gone, and an `open_risk:` note now means a finding the chief left open.
On a PR already open, the lead keeps the review out of its evidence's `consults` while a round, pick or fix is due, so `cos evidence` refuses the head of a task with `needs_review`.
`tests/live_autonomy.py`'s review scenarios show this: `review-stops` and `review-unbounded` end in one `QUESTION:` with nothing changed, and `review-fixes` fixes the chief's pick alone.
