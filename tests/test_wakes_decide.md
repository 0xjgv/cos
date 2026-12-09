# test_wakes_decide.py

Covers a ready PR in `cos/bin/wakes.py`: the human's pop-up once per head while a session watches it, the `cos queue` item `review_queue.watch_items` reads from the docs, and `wakes.decide`'s record.
`DecideTests` keeps the method names of the `tests/test_durable_decide.py` cases it ports.

- `DecideTests`: one pop-up and one queue item per head, a reject told to the owner's session, one decision per head (a second returns the first), an approve at a new head;
  no pop-up for a push-only session until it watches;
  a PR with no checks ready once its grace passes, once per head;
  and bad verdicts raising `ValueError`, a reject that reaches nobody still recorded, a note once per reason, and a reject at a new head sent to the stored address Reason does not resolve.
