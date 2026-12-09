# test_wakes_close.py

Covers the lead auto-close `cos/bin/wakes.py` runs once a session was told its PR ended: the close request, when it goes, what is kept of its answer, and the human's pop-up.
The fake deliver (`Outside.closes`) answers each request; what `cos close` does with it is `tests/test_deliver.py`'s.

- `CloseAtOnceTests`: a close_idle right after the end notice, to the lead and the watcher alike, with the notice, pane and end it names;
  busy asked again a minute later and kept nowhere;
  a busy chain ended by a reopen, which retires its close, and a new end starting its own;
  a reopen retiring a close left unknown, so no pop-up asks for a close by hand;
  the bound, an ack delay after the notice, carried by every retry, and a plain close at it;
  an unknown or resumed answer asked again at the bound;
  and an ended PR not pruned while a close is due, its retry going past the week and the PR pruned in the pass that took its answer.
- `AutoCloseTests` (an ack delay of 4 s): a plain close at the bound whatever the pane reads,
  busy using up no try,
  three tries of an unknown close and then one pop-up,
  a close whose lead declines after an unknown answer asked again and its last try popping nobody up,
  and one whose lead declines while its last try is out popping nobody up,
  a close that ran while its lead declined,
  its driver item failing,
  asked again so deliver writes the item,
  a close left unknown whose pop-up failed popping nobody up once its lead declined,
  an ended PR not pruned while its close-by-hand pop-up is owed,
  kept until it goes,
  a gone lead's close naming its notice gone,
  a refused close never asked again,
  and a lead whose notice failed asked with its notice missed.
