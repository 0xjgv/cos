`tests/test_tell.py`: `cos tell` (`cos/bin/tell.py`), run through `cos` on the real ledger over a temp ledger, with Reason and the chief's session registry faked.
A lead's message files one open item `--to driver` from the lead on no task, its text `<LEDGER_AS>: <message>`, and rings the ledger's live chief from the lead's own session at the address Reason lists for the chief's conversation now, not the one the lead was launched with;
the item stays open once the lead's task ends, and its ring reads `rung`.
With no live chief the item's ring stays `pending` and the output says, literally, that `cos watchdog --auto` rings its chief again until one is reached, with no send;
a send Reason only queues (`queued:`, a chief gone offline since its lookup) reaches no one, and the output says `its chief went offline as it was rung (queued)` with the same retry line.
A Claude chief whose registry names a conversation Reason has no address for is rung at `chief.json`'s `cleared` (`{conv, pid, start}`: the conversation its process ran before its `/clear`,
a Claude Code conversation id,
in lower or upper case,
looked up as recorded at an address of its own) only while the process `cleared` names runs and the record lists it: not once its pid is listed with another start,
nor with its start not the one listed,
nor for a live process the record does not list (the test's parent);
another process listed, live or exited, does not matter;
only for a Claude chief (no harness, or `claude`; not `codex`), only when `cleared`'s conversation is not empty and never for a `cleared` string, which names no process;
`previous` alone, with no `cleared`, is never rung, though Reason lists it live.
The Reason stub's `who` matches a conversation's file name in its case on any disk.
A send Reason fails at the registry's conversation's address,
or a `who` that fails for that conversation,
sends nothing to `cleared`'s,
live too: the output says `Reason failed, so whether its chief got it is unknown`,
or `Reason could not be read, so its chief was not reached`,
with the retry line,
and the ring stays `pending`.
A send Reason only queues at the registry's conversation's address goes on to `cleared`'s, which takes it: `rang its chief`.
A directory at `<ledger>/deliver.lock` files the item with its ring `pending`, sends nothing, prints `filed #3 in cos-x; not rung: its deliver.lock: `, the cause and `, so cos watchdog --auto rings its chief once it can take the lock` and exits 0 with nothing on stderr;
a `LEDGER_DIR` whose parent does not exist exits 1 with the ledger's refusal, sends nothing and makes no folder;
a relative `LEDGER_DIR`, naming the ledger from the folder above it or a folder not made, exits 1 with the ledger's refusal and leaves no `deliver.lock` in the ledger and no folder;
an absolute `LEDGER_DIR` whose folder is not made yet, under one that is, is made, and its item filed and rung at once (`no live chief reached`, its new ledger having no chief), its `deliver.lock` there.
No message, an empty or second argument, or a missing or empty `LEDGER_DIR` or `LEDGER_AS` is refused with exit 2 and the usage, writing and sending nothing; a name the ledger refuses exits 1 with its reason and rings no one.
