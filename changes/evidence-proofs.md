Once the check passes, `cos verify` runs each criterion's `command` from the evidence file the task's `evidence` field names, written at the head, in the same checkout of the head merged onto the default branch, each ended past 600 s.
The record's new `proofs` holds each one's command, exit, output tail and wall seconds, and `wall_s` covers the check and every proof.
A proof that exits non-zero, runs past 600 s, moves HEAD or changes a tracked file fails the head with a reason naming the criterion, and one whose command names the lead's worktree fails unrun.
The lead writes the evidence file before `cos verify`, and its criteria take a new shape.
Each is `{criterion, command, tests}`, a proof cos runs, with `tests` optional, or `{criterion, command, run: false, claimed: {exit, tail}}`, one cos cannot run, such as a live session or a capture, with the lead's own exit and output.
`exit_code`, `output_tail` and `pass` are gone.
A proof with `tests` is red-green: each path must change in the PR, and cos runs the proof again in a checkout of its own of the merge-base with the head's version of those paths laid over, where it must exit other than 0, 126 or 127 within 600 s.
On a task with a brief and a check, `cos evidence` fails unless a proof went red on the base and green at the head, or the brief states `red-green: none, <reason>` under `## Done criteria`, a line `cos start` does not require, whose reason `cos evidence` and the merge question show.
`cos evidence` prints `ok <task>: <n> criteria at <sha> (<r> run, <g> red-green, <c> on the lead's word)`, naming only the counts that are not 0, in place of `ok <task>: <n> criteria pass at <sha>`, then one `ran:` or `red-green:` line per proof.
After the rules it prints labels, such as `1 criterion on the lead's word: <criterion>` for a criterion cos did not run, which also end the PR's ask in `cos queue` and follow the rules in the merge question.
`cos evidence`, and `cos verify` when its head is the PR's, post the verdict as a commit status named `cos` on the PR head, once per verdict and repo, only in a repo whose owner is a GitHub login `gh auth status` lists on the machine.
In any other repo they post nothing, a failed post, or a failed `gh auth status` in any repo, prints `status: not posted: <why>` and changes no verdict, and `cos queue` posts none.
`cos check` is removed: `cos verify` is the one runner of a task's check.
A lead started before this release does nothing new: its task lacks `evidence_shape=2`, so its criteria in the older shape read as on the lead's word (one whose `pass` is false still fails), an evidence file it writes after `cos verify` adds no reason, and it needs no red-green proof.
With a brief and a check, its `cos evidence` prints `red-green: not required: <task> was started before cos ran proofs` instead.
`cos start` sets `evidence_shape=2` and renders the new terms on a new task and on a `--recover` that starts a new session, so a lead it starts writes the new shape, and the older one is refused;
a `--recover` that reopens the lead's old conversation (`rex-agents resume`) sets nothing, so that lead keeps the shape its task already had.
