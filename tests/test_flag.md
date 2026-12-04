`tests/test_flag.py`: `cos flag` (`cos/bin/flag.py`), run through `cos` on the real ledger over temp ledgers and git repos, with Reason and the chief's session registry faked.
A flag files one open item `--to driver` from `flag`, its text naming the sender's ledger, task, conversation, repo, branch and commit, then each evidence path made absolute and shell-quoted; it rings the live chief at the address Reason lists for its conversation, not the ledger's name.
A sender outside a ledger, a session and a repo is named by dashes.
With no live chief the item waits and the output says so, with no send.
The same issue flagged again by another agent, in other case and spacing, finds the open item and rings no one; once the chief answers it, the issue is a new item and rings again; `--key` names the item whatever the issue.
A target is a ledger's name, `cos-<target>`, a worktree or relative path of the chief's repo, or `owner/repo` in any case or a GitHub URL.
A repo directory on disk comes before a ledger whose name it shares, and one no chief works in is refused rather than read as that name; where no such directory is, the name finds that ledger.
An idea (`--idea`) files one open item `--to ideas` from `flag`, its text the same header with `IDEA` and its problem and evidence lines, keyed `idea:`, and rings no one, a live chief included;
the same idea filed again by its sender with the same evidence finds it, said to be already in the box, and from another source is an item of its own, and `claim.owed` counts it as nothing waiting on the chief, where a plain flag beside it counts one.
The same idea from the same sender with an evidence path it did not have is an item of its own, and the same paths in another order, one given twice, are the same evidence.
An evidence path holding a newline, given whole or relative inside a folder whose name holds one, is refused with exit 2 for an idea and a plain flag alike, and writes nothing.
An idea whose sender's folder, its repo in the header, holds a newline, which the triage would not read back, is refused with exit 2 and writes nothing; a plain flag from there is filed.
An idea with neither a problem nor evidence, a blank problem included, a problem without `--idea`, a problem of two lines, an idea with a line starting `problem: ` or `evidence: `, and an idea with `--key`, are refused with exit 2 and write nothing.
A repo with two ledgers is refused naming both, and its ledgers stay reachable by name; a target with no ledger here, an empty issue or a missing evidence path is refused with exit 2 and writes nothing; a key the ledger refuses exits 1 with its reason.
