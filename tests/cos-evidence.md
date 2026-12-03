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
an answer at a head not in the worktree,
an answer by a model of no known family (`auto`) and a `design-advisor`'s answer,
which is no review;
it passes a `reviewer`'s answer by another family at the PR head with an `independent review: <teammate> <thread> (<model>) at <sha7>` line;
a task whose `model` names no family takes its `harness`'s: an `opus` lead on `claude:opus:high` is refused a `claude-opus-5-5` answer, a codex lead a `gpt` one while a `reviewer-claude`'s passes, an `agy` lead on gemini a gemini one, and an `agy` lead on another model has no family and is refused.
In a git worktree whose PR base commit (`baseRefOid`) moved,
an answer at an older head passes when the head is a clean merge of that base since,
and is refused when the merge holds an edit of its own,
when the head adds a commit of the lead's own (also when the local `origin/main` holds it),
when the base commit is not in the worktree,
or when the head dropped the reviewed commit.
The chief's `review_waived` passes with a `review waived by <actor>: <reason>` line (the fixture's task carries one, so the other cases pass on it);
one the lead set last, after the chief's, one another lead set (an actor the ledger knows as a task), and the chief's with a blank reason are refused with the missing review.
The `gh` stub answers the `-q` query over the PR's head, URL and base, as `gh` does, and the `ledger` stub shows a second task, `b`, when a case writes it.
With a `check` field it refuses a PR head with no `cos check` log, a red log and a log for another command, and passes a green log at the head with a `check: <cmd> passed at <sha7> in <s>s` line after the `ok` line; a log `cos check` itself wrote passes, end to end.
