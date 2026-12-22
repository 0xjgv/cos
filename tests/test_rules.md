# test_rules.py

Covers `cos/bin/rules.py`, `cos set` and `cos rules` (`cos/cli.py`), and what a rule changes in a pass and a replay (`cos/bin/wakes.py`).
Each test runs the commands in its own process on `tests/wake_harness.py`'s scratch `wakes.db` and clock, as the session `claude-code:me`.

- `CommandTests`: a rule at each of the four scopes set and listed with who set it (a conversation, or `shell`) and when, a PR's URL kept as `owner/repo#N` in lower case, and the narrowest scope holding for a PR, key by key;
  removing a rule;
  a `--for 2h` rule held for two hours to the second, then out of every read, and out of the store at the next `cos set`;
  bad input of each sort, a login GitHub gives nobody included (exit 2, the usage line, nothing written);
  a file that is no database (exit 1, its path and the cause);
  16 `cos set` at once, and one whose row changes before it writes, losing no rule;
  a stored value that is not printable shown escaped.
- `NoteTests`: the `note:` line between a wake's `do:` line and its footer, absent out of scope; the note read at the send, and a changed one sending nothing; the replay a resumed session prints.
- `KindsTests`: a dropped kind alone waking, resuming and popping up nobody;
  a conflict beside it waking once for the conflict alone, its CI round counted;
  wakes delivered, offered, missed, about to be sent and of a read whose logs are being read when the rule lands;
  a held wake replaced once by one for the kinds left, which woke before, and that one still held after the rule ends;
  the rule's end, by removal and by expiry, sending the open kind's wake once though its session had answered it, with its threads as last read, a wake a resumed session was not shown included, and nothing for a kind that was not open under the rule, nor for another kind's answered wake;
  a rule that starts or ends between two reads: a wake missed, delivered or popped up before it, one naming no dropped kind included, waits for the next read, which sends what shows once, unless the rule both starts and ends between them;
  a resume in that time, which is shown nothing, so no timer runs on it and a `cos ack` finds no wake (its message and exit 1), while the wake goes to a session once the rule is over, with the last read's thread text, and another wake on its way and a missed wake a push may answer stay;
  a dropped kind that closes as its rule ends, where a held wake keeps its ack timer, a missed one stays missed and a retry goes to the session it was for when it is due, not before;
  a wake a rule makes new, which may go to every subscriber again, and a missed one its session can still ack, or a push take, until the next is sent;
  a rule that ends between two replays of one resume;
  the stored read whole, as `cos watches` and `cos queue` show it;
  and a store with no rules row, whose wakes and keys are those of a pass with no rules.
- `PauseTests`: a PR paused for an hour, a pass a minute, by its own rule, and what goes once the pause ended by removal and by expiry: a wake found in it resumes its gone session once, and was recorded, not counted as unread;
  its holder has a whole ack delay again;
  a wake answered before or in it does not come again;
  a session resumed in it is shown nothing, then gets its wake;
  a wake handed on in it reaches the next session though one read showed another state,
  whether the read came later,
  during the hand-on,
  as the pause began or ended,
  or both,
  or the pause came and went within the pass's first sends,
  between two of its rounds,
  between two clock reads or within one send's own check;
  a push after a resume in it takes back the missed wake it answers;
  a missed wake pops up once, and not when a session that can take it came back in the pause;
  a PR that ended in it tells and closes each session once, and one that closed and reopened in it tells nobody;
  a busy lead's close goes after it though its bound passed, a close left unknown pops up, a week-old end still to be told is not pruned, and one told is;
  a reviewer re-request and a ready pop-up go once, and one that failed as the pause began is asked for again;
  an `ack --ask` question and a rejection left unsent go once.
  In it `cos ack`, `cos ack --ask`, `cos decide` and a subscribe work at once;
  a pause set once the pass chose a send stops it, and one set while a wake is out holds the one it is handed on to;
  a `kinds` rule set in it decides what goes after it, and one that started and ended in it sends an answered wake again only if a read saw it;
  `off` at a narrower scope exempts a PR, and `cos rules <PR url>` names the rule that holds and its scope.
- `SettledKindsTests`: a late ack by a session that resumed under a rule, and was shown nothing, does not answer a thread edited since it saw it, whose wake still goes.
- `HistoryTests`: on `tests/rules_histories.py`'s promises, the histories written out as its steps, each of which broke one once, a wake lost or a false alarm around a pause included, and 150 seeds of its random histories in mode `rules`, in a few seconds.

`tests/test_watchdog.py` covers what `cos watchdog` files for the chief under a `kinds` rule and after a pause.
