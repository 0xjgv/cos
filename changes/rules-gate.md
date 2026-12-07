A ready PR whose task has a brief now reaches the human's merge question only once the brief check's file at its head, `<worktree>/.cos/brief-check/<head>.md`, reads with no problem.
Until then `cos queue` lists it as stalled, `rules not checked at <sha7>: <problem>: <line>`, beside the `cos verify` gate, and one stalled item joins both reasons with `; ` when both fail.
A task with no brief is held to no brief check, as before.
A lead's head now meets that readiness before it leaves the machine: `cos claim-hook` on `PreToolUse` denies a lead's `git push` and `gh pr create` unless the commit it sends has a passing `cos verify` record of the task's check and,
on a task with a brief,
a brief check at that SHA that reads clean,
through the same check `cos queue` runs (`review_queue.readiness`).
It applies to a session whose `LEDGER_AS` names a task with a check field or a brief; a chief's, a task with neither and a session with no `LEDGER_AS` or `LEDGER_DIR` are untouched.
A push whose commit it cannot name (`--all`, `--mirror`, `--tags`, a variable as the refspec) is denied with the plain form to use, a ledger it cannot read denies, and there is no bypass.
`cos queue`'s gate stays, for a push the hook does not see.
A Rules line may end `| UNASKED, deletes data` for an UNASKED rule that deletes or overwrites stored data, and the merge question names those rules first.
A file without marks reads as before.
A merge answered on a ready PR's question that is no longer the one its item asks now (its text changed at the same head: a brief check rewritten so the rules it shows, the first 3 in order and the count, differ, or its title or notes changed) is refused,
nothing recorded,
and the question asked again;
a send-back keeps the human's words.
The merge question no longer says `No brief check names this head's rules.` or `Its brief check is incomplete, so there may be more.`, since such a PR is stalled, not asked.
`cos evidence` drops the old-terms exemption.
A task with a brief is held to the file and the evidence's `rules` whatever its terms file says, and a task with no brief prints `unverified: rules: <task> has no brief` and does not fail.
Its rules problems name the file relative to the worktree (`rules: .cos/brief-check/<head>.md is missing`), and a worktree that is gone prints `rules: worktree <worktree> is gone` when the evidence file is kept outside it (else `no evidence file` comes first).
`briefcheck.py` takes `<brief> <worktree> <head>` in place of `<file> <head>`, the first two as the task's JSON values, prints `unheld` for a task with no brief, and gives an `unasked` event the mark as a fourth field.
Its `head` event is now a `problem`.
The brief check's prompt (`cos/agents/lead.md` step 3) asks for the `deletes data` mark, and limits an `asked by` line to the cases its quoted line names, a rule that goes further split with the rest UNASKED.

At the deploy, every lead push and `gh pr create` of a head without a passing `cos verify` record (on a task with a check) or a clean brief check (on a task with a brief) is refused, in leads already running too, since their hook runs the installed `cos`.
Such a lead runs `cos verify` and the brief check at its head, then pushes again; one on old terms gets the current step-3 prompt as below.
At the deploy, every ready PR of a lead whose task has a brief, and whose head has no brief-check file or one with a problem, drops to stalled, `rules not checked at <sha7>: ...`.
For each, the chief tells its lead to restart with `cos restart-me`, so `cos terms --hook` loads the new terms.
A Codex lead, or one launched before the hook, gets the current step-3 prompt pasted instead.
The lead then runs the brief check at its head, carries each UNASKED id into the evidence's `rules`, updates the PR body, and runs `cos evidence`.
No push is needed, since the file lives in the worktree.
A ready PR whose brief check reads clean but was written before the `deletes data` mark stays ready, with its UNASKED rules in file order, so a rule that deletes data may sit past the first 3: have its lead rerun the brief check under the new terms too.
A lead whose worktree is gone shows `worktree <worktree> is gone`.
The chief recreates the worktree at the task's `worktree` path from its branch (`wt-impl <branch>`), checks that its HEAD is the PR head, then revives the lead; or the human merges the stalled PR on GitHub.
