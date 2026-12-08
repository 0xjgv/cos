`tests/test_tell.py`: `cos tell` (`cos/bin/tell.py`), run through `cos` on the real ledger over a temp ledger, with Reason and the chief's session registry faked.
A lead's message files one open item `--to driver` from the lead on no task, its text `<LEDGER_AS>: <message>`, and rings the ledger's live chief from the lead's own session at the address Reason lists for the chief's conversation now, not the one the lead was launched with;
the item stays open once the lead's task ends, and its ring reads `rung`.
With no live chief the item's ring stays `pending` and the output says, literally, that `cos watchdog --auto` rings its chief again until one is reached, with no send; a send Reason only queues (`queued:`, a chief gone offline since its lookup) reaches no one, and the output says so too.
A Claude chief whose registry names a conversation Reason has no address for is rung at `chief.json`'s `cleared` (the conversation its live process ran before its `/clear`,
a Claude Code conversation id,
in lower or upper case,
looked up as recorded at an address of its own) only while its process runs as the record's only one,
not for a joined record of two live processes,
only for a Claude chief (no harness, or `claude`; not `codex`) and only when `cleared` is not empty;
`previous` alone, with no `cleared`, is never rung, though Reason lists it live.
The Reason stub's `who` matches a conversation's file name in its case on any disk.
A send Reason fails at the registry's conversation's address is not sent again to `cleared`'s, live too: the output says `Reason failed, so whether its chief got it is unknown` with the retry line, and the ring stays `pending`.
A directory at `<ledger>/deliver.lock` files the item with its ring `pending`, sends nothing, prints `filed #3 in cos-x; not rung: its deliver.lock: `, the cause and `, so cos watchdog --auto rings its chief once it can take the lock` and exits 0 with nothing on stderr;
a `LEDGER_DIR` whose parent does not exist exits 1 with the ledger's refusal, sends nothing and makes no folder.
No message, an empty or second argument, or a missing or empty `LEDGER_DIR` or `LEDGER_AS` is refused with exit 2 and the usage, writing and sending nothing; a name the ledger refuses exits 1 with its reason and rings no one.
