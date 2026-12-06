`tests/test_revive.py`: `cos revive` (`cos/bin/revive.py`) run by hand, with Rex, rex-agents, Reason, the ledger, the lead's PR read (`effects.lead_pr`) and `reopen` patched, so nothing real runs.
`ByHand`: a lead that last wrote its transcript before the machine booted is reopened with the text that the machine restarted, that what it had running died, and to check its worktree, `cos pr` and `ledger show`;
one that wrote since gets the usual text;
`--auto` is refused with the usage line (exit 2) and reopens nothing.
`Externals`: `effects.live_workers` against a stub `rex-agents` says why it read nothing: its exit status and one-line stderr, no worker list (what it printed), or the time it waited, and reads a list with nothing on stderr;
`booted()` is the boot time the OS reports (`sysctl kern.boottime`, or now less `/proc/uptime`) within 2 s, and none when it cannot be read;
`deliver.popup` notifies this machine's person and reports a failed send.
