A ready PR whose task has a brief now reaches the human's merge question only once the brief check's file at its head, `<worktree>/.cos/brief-check/<head>.md`, reads with no problem.
Until then `cos queue` lists it as stalled, `rules not checked at <sha7>: <problem>: <line>`, beside the `cos verify` gate, and one stalled item joins both reasons with `; ` when both fail.
A task with no brief is held to no brief check, as before.
A lead's head now meets that readiness before it leaves the machine.
In a session `cos start` launched as a lead (`COS_ROLE=lead` and `LEDGER_AS`),
its git shim (`cos/shims/git`) runs a `git push` with cos's pre-push hook (`cos/hooks/pre-push`, which runs `cos/bin/prepush.py`),
which refuses each commit git sends that lacks a passing `cos verify` record of the task's check or,
on a task with a brief,
a brief check at that SHA that reads clean,
through the same check `cos queue` runs (`review_queue.readiness`).
It reads a tag as the commit it points at, and a refusal names only the checks that fail, each refused ref on one line.
It refuses a lead's delete of a remote branch, a tag that points at no commit, and a push while it cannot read the ledger, while the ledger gives no answer in 30 s, or when `LEDGER_AS` names no task;
a task with neither field and a push from another repository than the task's worktree (a test's scratch one) push.
A chief's push reads no ledger.
A dry run publishes nothing, so the shim leaves it to the repo's own hooks.
Once cos's checks pass, the repo's own pre-push hook runs, as git would run it.
The shim refuses `--no-verify` and a caller's own `core.hooksPath`; there is no bypass.
The gh shim keeps `cos/shims` on gh's PATH, so `gh pr create`'s own push is held too.
`cos queue`'s gate stays, for a push the hold misses: git by absolute path or a git alias;
`gh pr create` with `--head`, or on a branch already on the remote, which pushes nothing and opens the PR at a tip that only a held push, or one the hold missed, put there;
a missing or non-executable installed `cos/hooks/pre-push`, or `hook.pre-push.enabled=false`;
a pre-push hook defined in config (`hook.<name>.command`), which may run before cos's check, and the repo's `reference-transaction` hook, which does not run for a lead's push;
a delete, held by readiness at the zero SHA, which a passing `cos verify` record or clean brief check at that SHA would let through, though neither `cos verify` nor the brief check writes one.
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

At the deploy,
a lead's `git push` of a head that is not ready is refused,
in leads already running too: `cos start` put the installed package's own `cos/shims` on the lead's PATH (`<uv tool dir>/cos/lib/python3.<minor>/site-packages/cos/shims`),
which the install's `uv tool install --force` rewrites at the same path,
so the lead's next `git push` runs the new shim and hook.
An install on another Python minor version moves that directory, and a lead launched before it then pushes unheld, with no stash refusal either, until it restarts; `cos queue` still holds its PR.
A lead refused runs `cos verify` and the brief check at its head, then pushes again; one on old terms gets the current step-3 prompt as below.
At the deploy, every ready PR of a lead whose task has a brief, and whose head has no brief-check file or one with a problem, drops to stalled, `rules not checked at <sha7>: ...`.
For each, the chief tells its lead to restart with `cos restart-me`, so `cos terms --hook` loads the new terms.
A Codex lead, or one launched before the hook, gets the current step-3 prompt pasted instead.
The lead then runs the brief check at its head, carries each UNASKED id into the evidence's `rules`, updates the PR body, and runs `cos evidence`.
No push is needed, since the file lives in the worktree.
A ready PR whose brief check reads clean but was written before the `deletes data` mark stays ready, with its UNASKED rules in file order, so a rule that deletes data may sit past the first 3: have its lead rerun the brief check under the new terms too.
A lead whose worktree is gone shows `worktree <worktree> is gone`.
The chief recreates the worktree at the task's `worktree` path from its branch (`wt-impl <branch>`), checks that its HEAD is the PR head, then revives the lead; or the human merges the stalled PR on GitHub.
