`tests/test_flag.py`: `cos flag` (`cos/bin/flag.py`), run through `cos` on the real ledger over temp ledgers and git repos, with Reason and the chief's session registry faked.
A flag files one open item `--to driver` from `flag`, its text naming the sender's ledger, task, conversation, repo, branch and commit, then each evidence path made absolute and shell-quoted; it rings the live chief at the address Reason lists for its conversation, not the ledger's name.
A sender outside a ledger, a session and a repo is named by dashes.
With no live chief the item's ring stays `pending` and the output says, literally, that the next `cos watchdog --auto` pass that reads this ledger rings its chief, with no send; flagged again once a chief is live, it rings no one and its ring stays `pending`.
The same issue flagged again by another agent, in other case and spacing, finds the open item and rings no one; once the chief answers it, the issue is a new item and rings again; `--key` names the item whatever the issue.
A target is a ledger's name, `cos-<target>`, a worktree or relative path of the chief's repo, or `owner/repo` in any case or a GitHub URL.
A repo directory on disk comes before a ledger whose name it shares, and one no chief works in is refused rather than read as that name; where no such directory is, the name finds that ledger.
An evidence path holding a newline, given whole or relative inside a folder whose name holds one, is refused with exit 2 and writes nothing.
A repo with two ledgers is refused naming both, and its ledgers stay reachable by name; a target with no ledger here, an empty issue or a missing evidence path is refused with exit 2 and writes nothing; a key the ledger refuses exits 1 with its reason.
A directory at the target ledger's `deliver.lock` files the item with its ring `pending`,
sends nothing,
prints `filed #1 in cos-x; not rung: its deliver.lock: `,
the cause and `, so the next cos watchdog --auto pass that reads this ledger and can take the lock rings its chief` and exits 0 with nothing on stderr;
flagged again, it prints the open item's line, `not rung again`.
A relative state root (`COS_STATE=state`, run from the folder above it), which names the ledger `state/cos-x`, exits 1 with the ledger's refusal and leaves no `deliver.lock` there, no item and no send.
