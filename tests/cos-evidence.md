`tests/cos-evidence.sh`: `cos evidence` accepts a valid file at the PR head, printing its review places and open risks one line each, and refuses a stale SHA, a failing criterion, no review place (none, missing, four, an empty `why`), a missing file, malformed JSON, a schema gap and another PR.
For the brief check it refuses a lead transcript with no fresh-context `Agent` call after the evidence SHA's commit time: none at all, one only before it, one within the commit's second, a `fork` after it, or one only in a subagent's transcript (a review skill's reviewer);
it passes one after it in the lead's transcript and names it;
and it passes with an `unverified: brief check` line when the SHA is not a commit in the worktree, the lead's transcript is not on this machine (another conversation, or a Codex lead), the lead runs Code Mode, or `cos audit` fails.
Each entry of a `consults` list prints a `consult: <teammate> <thread>: <outcome>` line when the teammate's log under `COS_STATE` answered that thread `from` the task (or `<task> via <sender>`, as a host logs it),
else an `unverified: consult: <teammate> <thread>: <outcome>` line (an errored thread, another lead's thread, another teammate's thread, a name that climbs out of `teammates/`);
an empty list prints none, and a list that is not of objects with four strings (or `null`) is refused.
The independent review: it refuses a head with no consult,
a consult answered by the lead's own model family,
an answer logged before `model` and `head` were,
another task's answer,
an answer at another head while the worktree is no repo yet (git fails, so `independent review: could not judge the answer at <sha7>: <--covers' stderr line>`),
an answer by a model of no known family (`auto`) and a `design-advisor`'s answer,
which is no review;
it passes a `reviewer`'s answer by another family at the PR head with an `independent review: <teammate> <thread> (<model>) at <sha7>` line;
a task whose `model` names no family takes its `harness`'s: an `opus` lead on `claude:opus:high` is refused a `claude-opus-5-5` answer, a codex lead a `gpt` one while a `reviewer-claude`'s passes, an `agy` lead on gemini a gemini one, and an `agy` lead on another model has no family and is refused.
In a git worktree whose PR base commit (`baseRefOid`) moved,
an answer at an older head H passes when each commit since is a merge of that base and what the head lands on it is git's merge of H with it (`cos merge-verified --covers`): one merge,
two (the second of a base edit two lines below the change),
one of a base commit older than the PR's,
and one that resolves a conflict beside the change keeping both sides;
it is refused when a merge holds an edit of its own (a line added, or a space dropped from the reviewed line) or commits its conflict,
when a merge is of a branch the base lacks (which the local `origin/main` holds),
when the head adds a commit of the lead's own,
at the head or under a base merge,
or when the head dropped the reviewed commit or the worktree lacks it;
a base commit the worktree lacks fails git, so it is refused as `could not judge`, which `cos merge-verified` waits on.
The chief's `review_waived` passes with a `review waived by driver: <reason>` line (the fixture's task carries one, so the other cases pass on it);
one the lead set last, after the chief's, one an actor that names no task set, and the chief's with a blank reason (a space or one newline) are refused with the missing review.
`--strict <head> <PR URL> <base>`, as `cos merge-verified` runs it, refuses the chief's waiver alone (`independent review: none at <sha7>, and --strict takes no waiver (...)`) and passes a reviewer's answer beside it;
it fails first when GitHub's head is not the one named (`head: GitHub reads <sha>, not <head>`) or the task's PR not the one named (`pr: the task's is <url>, not <PR URL>`).
It judges the evidence file as read once, before GitHub: one at another head whose criteria pass, copied into its place while `gh pr view` runs (the `gh` stub runs the shell in `on-view` once), lends it no field, so the failing criterion of the file it read fails it;
and evidence at a 7-character or a 6-character SHA of the head fails (`sha: evidence at <sha7>, not at the whole PR head <head>, which --strict takes alone`), which the plain run accepts at 7.
It judges an answer at an earlier head against the base it is given, not GitHub's `baseRefOid`: the answer at the change kept through a merge of main against that main, and refused against main's commit that edits the changed line.
The `gh` stub answers the `-q` query over the PR's head, URL and base, as `gh` does.
No task, two tasks, `--strict` with no head, PR, base or task, a head or base that is not 40 hex digits, or another flag before the task prints the usage line, `cos evidence [--strict <40-hex head> <PR URL> <40-hex base>] <task>`.
With a `check` field (each record it writes beside `<sha>.running`, the marker a run makes before its record) it refuses a PR head with no `cos verify` record under `COS_STATE`,
a failed record (its first why),
a record for another command,
a passing record of another head copied to the head's name,
and a run in progress at the head (`verify: <why>; run cos verify`),
and passes a passing record at the head with a `verify: <cmd> passed at <sha7> (<record>)` line after the `ok` line;
a record `cos verify` itself wrote passes, end to end, the base fetched from an `origin` added for that case alone.
A last log record still being written (cut short, no newline) leaves the reviewer's earlier answer counted.
