`tests/test_tell.py`: `cos tell` (`cos/bin/tell.py`), run through `cos` on the real ledger over a temp ledger, with Reason and the chief's session registry faked.
A lead's message files one open item `--to driver` from the lead on no task, its text `<LEDGER_AS>: <message>`, and rings the ledger's live chief from the lead's own session at the address Reason lists for the chief's conversation now, not the one the lead was launched with;
the item stays open once the lead's task ends, and its ring reads `rung`.
With no live chief the item's ring stays `pending` and the output says, literally, that the next `cos watchdog --auto` pass that reads this ledger rings its chief, with no send;
a send Reason only queues (`queued:`, a chief gone offline since its lookup) reaches no one, and the output says `its chief went offline as it was rung (queued)` with the same retry line.
A send Reason fails at the chief's address, or a `who` that fails for its conversation, prints `Reason failed, so whether its chief got it is unknown`, or `Reason could not be read, so its chief was not reached`, with the retry line, and the ring stays `pending`.
A registry at the chief's pid naming a conversation live at its address gets no send,
and the ring stays `pending`,
when its `startedAt` is a minute before the chief's process started (an earlier process's, under a reused pid),
when its `startedAt` is `10**330`,
past what a time holds,
which exits 0 with nothing on stderr,
and when `chief.json` names a Codex chief,
whose own conversation has no address.
A chief that moves while Reason looks up its conversation gets no send,
its registry coming to name another conversation (a `/clear`),
or `chief.json` coming to name another process,
the test runner,
whose registry names the same conversation: the output says `its chief moved as it was rung, before any send` with the retry line,
and the ring stays `pending`.
So does a chief replaced while the check after the lookup reads its registry, `chief.json` coming to name the test runner as that check's `ps` runs: the check reads `chief.json` once more after the registry and finds this process no longer listed.
A `chief.json` that comes to hold `"procs": 7` during the lookup, for a Claude Code chief and then a Codex one, lists no process: the tell exits 0 with nothing on stderr and prints that moved line, sends nothing, and both rings stay `pending`.
A directory at `<ledger>/deliver.lock` files the item with its ring `pending`,
sends nothing,
prints `filed #3 in cos-x; not rung: its deliver.lock: `,
the cause and `, so the next cos watchdog --auto pass that reads this ledger and can take the lock rings its chief` and exits 0 with nothing on stderr;
a `LEDGER_DIR` whose parent does not exist exits 1 with the ledger's refusal, sends nothing and makes no folder;
a relative `LEDGER_DIR`, naming the ledger from the folder above it or a folder not made, exits 1 with the ledger's refusal and leaves no `deliver.lock` in the ledger and no folder;
an absolute `LEDGER_DIR` not made yet files its item in the folder its `ledger ask` makes and rings no one,
though another ledger's chief is live: it prints `not rung: its deliver.lock: [Errno 2] No such file or directory: <its path>` with the lock's retry line,
the ring `pending` and the folder holding `events.jsonl` and `lock` alone.
A ledger outside the state root, which the watchdog does not read, prints `filed #1 in cos-z; no live chief reached; it waits in the inbox for its chief's next start`, and with a directory at its `deliver.lock` the `not rung` line with that ending;
cos-x named through a link to the state root still prints the watchdog's retry line.
A `LEDGER_DIR` that names cos-x through a link, retargeted to cos-y right after the send, cos-y holding a pending `#3` of its own, prints `filed #3 in cos-x; rang its chief`, marks cos-x's `#3` rung and leaves cos-y's pending.
A `ledger show` that fails before the send prints `filed #3 in cos-x; ledger show #3 failed: show refused` with the retry line,
sends nothing and leaves the ring `pending`,
and `cos/agents/lead.md` names `ledger show #<n> failed`,
the phrase that line holds,
among the lines on which a lead tells its user.
No message, an empty or second argument, or a missing or empty `LEDGER_DIR` or `LEDGER_AS` is refused with exit 2 and the usage, writing and sending nothing; a name the ledger refuses exits 1 with its reason and rings no one.
