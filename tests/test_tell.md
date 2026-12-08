`tests/test_tell.py`: `cos tell` (`cos/bin/tell.py`), run through `cos` on the real ledger over a temp ledger, with Reason and the chief's session registry faked.
A lead's message files one open item `--to driver` from the lead on no task, its text `<LEDGER_AS>: <message>`, and rings the ledger's live chief from the lead's own session at the address Reason lists for the chief's conversation now, not the one the lead was launched with;
the item stays open once the lead's task ends, and its ring reads `rung`.
With no live chief the item's ring stays `pending` and the output says, literally, that `cos serve`'s watchdog rings its chief again each minute until one is reached, with no send;
a send Reason only queues (`queued:`, a chief gone offline since its lookup) reaches no one, and the output says so too.
A Claude chief whose registry names a conversation Reason has no address for is rung at `chief.json`'s `previous` (the conversation before its `/clear`) only while one of its processes runs, only for a Claude chief (no harness, or `claude`; not `codex`) and only when `previous` is not empty.
No message, an empty or second argument, or a missing or empty `LEDGER_DIR` or `LEDGER_AS` is refused with exit 2 and the usage, writing and sending nothing; a name the ledger refuses exits 1 with its reason and rings no one.
