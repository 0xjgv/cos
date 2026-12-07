A ready PR whose task has a brief now reaches the human's merge question only once the brief check's file at its head, `<worktree>/.cos/brief-check/<head>.md`, reads with no problem.
Until then `cos queue` lists it as stalled, `rules not checked at <sha7>: <problem>: <line>`, beside the `cos verify` gate, and one stalled item joins both reasons with `; ` when both fail.
That row is cut at 200 characters, in `cos queue --json` too, so it can lose the second reason; a lead's refused push names both.
A task with no brief is held to no brief check, as before.
A lead's head now meets that readiness before it leaves the machine.
In a session `cos start` launched as a lead (`COS_ROLE=lead` and `LEDGER_AS`),
its git shim (`cos/shims/git`) runs a `git push` with cos's pre-push hook (`cos/bin/prepush.py`) defined in git's config (`hook.cos-push-hold-<pid>.command`, git 2.54 or later; named for each push, so it replaces no hook the repo or the caller configures),
which refuses each commit git sends that lacks a passing `cos verify` record of the task's check or,
on a task with a brief,
a brief check at that SHA that reads clean,
through the same check `cos queue` runs (`review_queue.readiness`).
It reads a tag as the commit it points at, and a refusal names only the checks that fail, each refused ref on one line.
It refuses a lead's delete of a remote branch, an object that points at no commit, input from git it cannot read (naming the plain form, `git push origin HEAD:refs/heads/<branch>`), and a push while it cannot read the ledger, while the ledger gives no answer in 30 s, or when the ledger has no event;
a task with neither field, a `LEDGER_AS` that names no task in a ledger with events (one holding only requests too), a push for which git gives no ref update, and a push from another repository than the task's (its worktree's, or its `repo`'s once the worktree is gone; a test's scratch one) push.
A chief's push reads no ledger.
A dry run publishes nothing, and `--recurse-submodules=only` no commit of the repository, so the shim leaves either to the repo's own hooks; help (`git push -h`, `--help`) goes to git before any check.
Git runs the repo's own configured pre-push hooks before cos's, and the file-backed one last, for a push cos refuses too.
On a push cos holds, the shim refuses `--no-verify` and a git before 2.54; there is no bypass.
The gh shim keeps `cos/shims` on gh's PATH for `gh pr create` (`gh pr new`) alone, so its own push is held too, and every other gh command runs as before.
The git and gh shims set no variable but `PATH` (and `COS_GH_BIN` for `cos-gh`), and `cos-gh` none but `GH_TOKEN` and `COS_GH`, so a caller's exported variable reaches git, its hooks, gh and gh's extensions as the caller set it;
before, one named like a shim's own (`n`, `bin`, `cmd`, `url`) reached them with the shim's value.
`cos queue`'s gate stays, for a push the hold misses: git by absolute path, a git alias, or a gh alias of `gh pr create`;
`gh pr create` with `--head`, or on a branch already on the remote, which pushes nothing and opens the PR at a tip that only a held push, or one the hold missed, put there;
git's pre-push hooks turned off by config (`hook.pre-push.enabled=false`);
a task whose every applicable receipt sits at the zero SHA, which neither `cos verify` nor the brief check writes, and which is then not held at all.
A push with `push.recurseSubmodules=only` in config and no `--recurse-submodules` on the command line is held as a push of the repository's commits; `--recurse-submodules=only` pushes it.
An all-digit task ID gets no `cos verify` record or `cos evidence`, which read it with `ledger show`, so its pushes stay held.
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

At the deploy,
a lead's `git push` of a head that is not ready is refused,
in leads already running too: `cos start` put the installed package's own `cos/shims` on the lead's PATH (`<uv tool dir>/cos/lib/python3.<minor>/site-packages/cos/shims`),
which the install's `uv tool install --force` rewrites at the same path,
so the lead's next `git push` runs the new shim and hook.
A lead whose `git` is older than 2.54 is refused on such a push, `needs git >= 2.54`, until git is upgraded.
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
