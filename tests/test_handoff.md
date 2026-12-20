`tests/test_handoff.py`: `cos handoff` (`cos/bin/handoff.py`), run through `cos` from a thread in a worktree of the repo, on the real ledger over temp ledgers and git repos, with Reason and the chief's session registry faked.
A hand-off files one request on the repo's ledger keyed `handoff:<brief stem>`, its text naming the brief's real path, the sender as `cos flag` names one (`-/-` and the conversation for a thread outside any lead), the evidence folder beside the brief, shell-quoted, and `overlap: none`;
its ring is an inbox item on the request, given to the live chief at the address Reason lists for its conversation, naming the request and `ledger show`.
A chief `cos chief` registered with no `events.jsonl` yet takes `--where` and the hand-off, which writes the ledger's first event.
A second run, from the main checkout with another evidence folder, finds the open request and rings no one; once the chief closes it, a rerun says it is done and files nothing.
A brief name a ledger key cannot hold, one with a space or past 112 characters, is keyed `handoff#<hash>`, apart from every literal key, and a rerun finds it.
With no live chief the request is filed, its ring stays pending and the output says what rings it, with no send.
A brief out of the spec's shape is refused with exit 2 and exactly `spec.py`'s problem lines and template, and writes nothing.
A repo with no ledger exits 3 with one line on stdout, from its own directory or with `--repo`, `--where` included; a folder git cannot read, and a repo two ledgers share, are refused with exit 2; none writes anything.
A brief or evidence path outside the ledger's `briefs/` (a link under it to a scratchpad included), a brief in a subfolder of `briefs/`, a brief not named `*.md`, a missing brief and missing evidence are each refused with exit 2, naming the folder to write to, and write nothing.
So is a brief whose evidence holds no folder: none, or a file alone.
`--where` prints the brief's and the evidence's paths and the template, and creates nothing; a name that is empty, starts with a dot or holds `/`, `--where` beside a brief or `--evidence`, and no argument are refused.
`--where` refuses with exit 2 a name whose brief exists, leaving that brief as it was, and an evidence folder that is a link out of `briefs/`; a name with only its evidence folder saved still prints.
An open task of the repo whose brief shares a path prints its `overlap:` line, which lands in the request, the open task started from this brief included; an ended task is left out.
A request past the argv limit, one overlap line of 1.2 MB, is filed.
An overlap path git holds in bytes that are no UTF-8 prints as those bytes and lands in the request as a backslash escape.
A task whose worktree git cannot read makes the lookup fail: the hand-off is still filed, the failure on stderr and in the request as `overlap: lookup failed:`.
A ledger that refuses the write exits 1 with its reason.
The `handoff` skill ships in the package, names `cos handoff --where` and `cos handoff <brief path>`, and holds none of the brief's four `## ` headings, which the command prints.
A caller whose Python I/O encoding is Latin-1 files a brief path with é as it is.
`--where` refuses a name whose evidence folder would lie under a `briefs/evidence/` linked outside `briefs/`, or where a file stands in for that folder, for `briefs/evidence/` or for `briefs/`.
When no ledger matches and a ledger folder's `chief.json` cannot be looked at (no search permission on the folder), the hand-off refuses with exit 2, not exit 3, since that ledger may be the repo's.
