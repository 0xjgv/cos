# test_rules.py

Covers `cos/bin/rules.py`, `cos set` and `cos rules` (`cos/cli.py`), and what a rule changes in a pass and a replay (`cos/bin/wakes.py`).
Each test runs the commands in its own process on `tests/wake_harness.py`'s scratch `wakes.db` and clock, as the session `claude-code:me`.

- `CommandTests`: a rule at each of the four scopes set and listed with who set it (a conversation, or `shell`) and when, a PR's URL kept as `owner/repo#N` in lower case, and the narrowest scope holding for a PR, key by key;
  removing a rule;
  a `--for 2h` rule held for two hours to the second, then out of every read, and out of the store at the next `cos set`;
  bad input of each sort (exit 2, the usage line, nothing written);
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
- `SettledKindsTests`: a late ack by a session that resumed under a rule, and was shown nothing, does not answer a thread edited since it saw it, whose wake still goes.
- `HistoryTests`: on `tests/rules_histories.py`'s promises, the histories written out as its steps, each of which broke one once, and 150 seeds of its random histories in mode `rules`, in a few seconds.

`tests/test_watchdog.py` covers what `cos watchdog` files for the chief under a `kinds` rule.
