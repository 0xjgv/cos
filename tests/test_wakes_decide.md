# test_wakes_decide.py

Covers a ready PR in `cos/bin/wakes.py`: the human's pop-up once per head while a session watches it, the `cos queue` item `review_queue.watch_items` reads from the docs, and `wakes.decide`'s record.

- `DecideTests`: one pop-up and one queue item per head, a reject told to the owner's session, one decision per head (a second returns the first), an approve at a new head;
  no pop-up for a push-only session until it watches;
  a PR with no checks ready once its grace passes, once per head;
  and bad verdicts raising `ValueError`, a reject that reaches nobody still recorded (told ""), a note once per reason, and a reject at a new head sent to the stored address Reason does not resolve;
  two rejects at once sending one message, the second returning the first's decision;
  a decide whose receipt write fails after its reject went reporting the reject recorded and sent and its receipt unwritten, which `cos decide` prints with exit 1;
  a decide whose read fails after its record reporting the reject recorded and not sent, which `cos decide` prints with exit 1, the reject left for a pass;
  a decide that reached nobody and whose receipt write fails printing one line, the pass's retry, with exit 1;
  a decide whose reject a pass sent while it waited for the lock and 20 notes pushed out of the doc printing that who was told is unknown, with exit 1, and sending nothing;
  a pass while `cos decide` sends its reject not sending it too, under an ack delay of 2 s, nor past the 10 minutes a pass waits, while `cos decide` holds the reject's send lock;
  a `cos decide` that waited for that lock while a pass sent the reject sending nothing and returning who the pass told;
  a reject trying no subscriber that declined while the send to an earlier one was out, and sent to none that went offline before its turn or declined while Reason looked up its address;
  a reject sent to a subscriber that took the PR while Reason looked up the only one it had, which declined;
  a reject left unsent kept past the last 20 decisions until a pass sends it, then gone from them, so an approve at its head records;
  and an older reject left unsent displacing none of the last 20, so a sent reject among them still refuses an approve at its head.
