A ready PR whose task has a brief now reaches the human's merge question only once the brief check's file at its head, `<worktree>/.cos/brief-check/<head>.md`, reads with no problem.
Until then `cos queue` lists it as stalled, `rules not checked at <sha7>: <problem>: <line>`, beside the `cos verify` gate, and one stalled item joins both reasons with `; ` when both fail.
That row is cut at 200 characters, in `cos queue --json` too, so it can lose the second reason; a lead's refused `gh pr create` names both.
A task with no brief is held to no brief check, as before.
A lead's `gh pr create` (`gh pr new`, a draft too) and a bare `gh pr ready` in its own worktree are now refused at a head that is not ready, through the same check (`review_queue.readiness`), and name each failing gate and what to run (`cos verify`, the brief check).
The gh shim asks `cos/bin/prhold.py` before it picks an account, so a caller's `GH_TOKEN` or `GITHUB_TOKEN` is held too; every other gh call runs as before.
It runs the check as `python3 -I -S`, so no `PYTHON*` variable, site-packages or `sitecustomize` reaches it, on no stdin, and takes its exit status alone: exit 3 refuses gh and any other runs it, so gh gets the caller's stdin, arguments and environment.
It holds only when `LEDGER_AS` names a task `ledger show --json` gives led by `LEDGER_AS`,
in an open state and not a request,
and whose `worktree` field is an absolute path naming the worktree root git finds in the cwd,
where git finds the same git directory as in that worktree,
with no `GIT_DIR`,
`GIT_WORK_TREE` or `GIT_COMMON_DIR` set,
even empty.
The hold stops a lead's mistake and is not a boundary: a push, `gh api`, `gh pr edit`, `gh pr create` with `-R`/`--repo`, `-H`/`--head`, `GH_REPO` (even empty), `--dry-run` or help, `gh pr ready` with any argument, another checkout and gh outside the shim pass unheld.
The whole check answers within 30 s of `python3` starting: a slow interpreter start adds to that, and a caller that blocks `SIGALRM` leaves the check unbounded.
A failure before the call is known to be in scope (the ledger, git finding the root, `python3`) passes with nothing printed,
and one after (git gives no HEAD, named by git's last line on stderr, the readiness check raises, gives no answer in 30 s or is interrupted) passes with one line on stderr naming the cause,
an interrupt then stopping the check as it would;
a check killed by another signal passes with no line of its own.
`cos queue` refuses an unchecked head anyway.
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
A `worktree` that holds a NUL byte is not supported: `cos evidence` reads it in Bash, which drops the byte, where `cos queue` reports it as bad.
`briefcheck.py` takes `<brief> <worktree> <head>` in place of `<file> <head>`, the first two as the task's JSON values, prints `unheld` for a task with no brief, and gives an `unasked` event the mark as a fourth field.
Its `head` event is now a `problem`.
The brief check's prompt (`cos/agents/lead.md` step 3) asks for the `deletes data` mark, and limits an `asked by` line to the cases its quoted line names, a rule that goes further split with the rest UNASKED.

At the deploy, a running lead's `gh pr create` and `gh pr ready` are held too: `cos start` put the installed package's `cos/shims` on its `PATH`, which the install rewrites at the same path; an install on another Python minor version moves it, and such a lead runs gh unheld until it restarts.
At the deploy, every ready PR of a lead whose task has a brief, and whose head has no brief-check file or one with a problem, drops to stalled, `rules not checked at <sha7>: ...`.
For each, the chief tells its lead to restart with `cos restart-me`, so `cos terms --hook` loads the new terms.
A Codex lead, or one launched before the hook, gets the current step-3 prompt pasted instead.
The lead then runs the brief check at its head, carries each UNASKED id into the evidence's `rules`, updates the PR body, and runs `cos evidence`.
No push is needed, since the file lives in the worktree.
A ready PR whose brief check reads clean but was written before the `deletes data` mark stays ready, with its UNASKED rules in file order, so a rule that deletes data may sit past the first 3: have its lead rerun the brief check under the new terms too.
A lead whose worktree is gone shows `worktree <worktree> is gone`.
The chief recreates the worktree at the task's `worktree` path from its branch (`wt-impl <branch>`), checks that its HEAD is the PR head, then revives the lead; or the human merges the stalled PR on GitHub.
