`tests/test_tell.py`: `cos tell` (`cos/bin/tell.py`), run through `cos` on the real ledger over a temp ledger, with Reason and the chief's session registry faked.
A lead's message files one open item `--to driver` from the lead on no task, its text `<LEDGER_AS>: <message>`, and rings the ledger's live chief from the lead's own session at the address Reason lists for the chief's conversation now, not the one the lead was launched with;
the item stays open once the lead's task ends, and its ring reads `rung`.
With no live chief the item's ring stays `pending` and the output says, literally, that `cos watchdog --auto` rings its chief again until one is reached, with no send;
a send Reason only queues (`queued:`, a chief gone offline since its lookup) reaches no one, and the output says `its chief went offline as it was rung (queued)` with the same retry line.
A send Reason fails at the chief's address, or a `who` that fails for its conversation, prints `Reason failed, so whether its chief got it is unknown`, or `Reason could not be read, so its chief was not reached`, with the retry line, and the ring stays `pending`.
A registry at the chief's pid naming a conversation live at its address gets no send,
and the ring stays `pending`,
when its `startedAt` is a minute before the chief's process started (an earlier process's, under a reused pid),
and when `chief.json` names a Codex chief,
whose own conversation has no address.
A chief whose registry comes to name another conversation while Reason looks up the first (a `/clear`) gets no send: the output says `no live chief reached` with the retry line, and the ring stays `pending`.
A directory at `<ledger>/deliver.lock` files the item with its ring `pending`, sends nothing, prints `filed #3 in cos-x; not rung: its deliver.lock: `, the cause and `, so cos watchdog --auto rings its chief once it can take the lock` and exits 0 with nothing on stderr;
a `LEDGER_DIR` whose parent does not exist exits 1 with the ledger's refusal, sends nothing and makes no folder;
a relative `LEDGER_DIR`, naming the ledger from the folder above it or a folder not made, exits 1 with the ledger's refusal and leaves no `deliver.lock` in the ledger and no folder;
an absolute `LEDGER_DIR` not made yet files its item in the folder its `ledger ask` makes and rings no one,
though another ledger's chief is live: it prints `not rung: its deliver.lock: [Errno 2] No such file or directory: <its path>` with the lock's retry line,
the ring `pending` and the folder holding `events.jsonl` and `lock` alone.
A ledger outside the state root, which the watchdog does not read, prints `filed #1 in cos-z; no live chief reached; it waits in the inbox for its chief's next start`, and with a directory at its `deliver.lock` the `not rung` line with that ending;
cos-x named through a link to the state root still prints the watchdog's retry line.
A `ledger show` that fails before the send prints `filed #3 in cos-x; ledger show #3 failed: show refused` with the retry line,
sends nothing and leaves the ring `pending`,
and `cos/agents/lead.md` names `ledger show #<n> failed`,
the phrase that line holds,
among the lines on which a lead tells its user.
No message, an empty or second argument, or a missing or empty `LEDGER_DIR` or `LEDGER_AS` is refused with exit 2 and the usage, writing and sending nothing; a name the ledger refuses exits 1 with its reason and rings no one.
