# test_wakes_close.py

Covers the lead auto-close `cos/bin/wakes.py` runs once a session was told its PR ended: the close request, when it goes, what is kept of its answer, and the human's pop-up.
The fake deliver (`Outside.closes`) answers each request; what `cos close` does with it is `tests/test_deliver.py`'s.

- `CloseAtOnceTests`: a close_idle right after the end notice, to the lead and the watcher alike, with the notice, pane and end it names;
  busy asked again a minute later and kept nowhere;
  a busy chain ended by a reopen, which retires its close, and a new end starting its own;
  a reopen retiring a close left unknown, so no pop-up asks for a close by hand;
  the bound, an ack delay after the notice, carried by every retry, and a plain close at it;
  and an unknown or resumed answer asked again at the bound.
- `AutoCloseTests` (an ack delay of 4 s): a plain close at the bound whatever the pane reads,
  busy using up no try,
  three tries of an unknown close and then one pop-up,
  a close cancelled by its lead's decline after an unknown answer popping nobody up,
  and by a decline while its last try is out,
  recorded cancelled,
  not unknown,
  a close left unknown whose pop-up failed popping nobody up once its lead declined,
  a gone lead's close naming its notice gone,
  a refused close never asked again,
  and a lead whose notice failed asked with its notice missed.
