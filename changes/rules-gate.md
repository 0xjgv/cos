A ready PR whose task has a brief now reaches the human's merge question only once the brief check's file at its head, `<worktree>/.cos/brief-check/<head>.md`, reads with no problem.
Until then `cos queue` lists it as stalled, `rules not checked at <sha7>: <problem>: <line>`, beside the `cos verify` gate, and one stalled item joins both reasons with `; ` when both fail.
That row is cut at 200 characters, in `cos queue --json` too, so it can lose the second reason; a lead's refused push names both.
A task with no brief is held to no brief check, as before.
A lead's `git push` from its task's worktree is now held to that readiness before it leaves the machine.
In a session `cos start` launched as a lead (`COS_ROLE=lead` and `LEDGER_AS`),
its git shim (`cos/shims/git`) asks `prepush.py scope` whether a `git push` is the lead's and only on `held` runs it with cos's pre-push hook (`cos/bin/prepush.py`) defined in git's config (`hook.cos-push-hold-<pid>-<16 random hex digits>.command`, git 2.54 or later;
a name no config holds, so it replaces no hook the repo or the caller configures, and none of their config turns it off),
which refuses each commit git sends that lacks a passing `cos verify` record of the task's check or,
on a task with a brief,
a brief check at that SHA that reads clean,
through the same check `cos queue` runs (`review_queue.readiness`).
It reads a tag as the commit it points at, and a refusal names only the checks that fail, each refused ref on one line.
It holds only a push it identifies as the lead's: the ledger names the open task `LEDGER_AS` within 30 s,
found as `cos verify` finds it (`ledger show`),
the task has a check field or a brief,
and the task's worktree is the root of a worktree of the push's repository or that repository itself when bare;
any other outcome of that check, no `python3` or a failure among them, runs git as the caller ran it.
A delete and an object that points at no commit (a tag of a tree) give the hook no commit to judge, so they pass, and the rest of the same push is judged.
A chief's push reads no ledger.
A dry run publishes nothing, and `--recurse-submodules=only` no commit of the repository, so the shim leaves either to the repo's own hooks; help (`git push -h`, `--help`, `--help-all`) and git's completion queries go to git before any check.
Git runs the repo's own configured pre-push hooks before cos's, and the file-backed one last, for a push cos refuses too.
On a push it identifies as the lead's, the shim refuses `--no-verify` and a git before 2.54, one that would send nothing too.
The gh shim keeps `cos/shims` on gh's PATH for `gh pr create` (`gh pr new`) alone, so its own push is held too, and every other gh command runs as before.
The git and gh shims set no variable but `PATH` (and `COS_GH_BIN` for `cos-gh`),
and `cos-gh` none but `GH_TOKEN` and `COS_GH`,
so a caller's exported variable reaches git,
its hooks,
gh,
gh's extensions and the probes the shims run (`prepush.py scope`, `git version`, `git remote get-url origin`) as the caller set it;
before, one named like a shim's own (`n`, `bin`, `cmd`, `url`) reached them with the shim's value.
The hold stops a lead's mistake;
it is not a boundary, and these pass unheld: a push while the ledger cannot be read or gives no answer in 30 s;
one whose `LEDGER_AS` names no open task as `cos verify` reads it (a done or dropped task, or an all-digit ID);
one whose task's worktree is gone, or a plain directory inside a checkout;
one `prepush.py scope` cannot judge (no `python3`, an installed `prepush.py` missing or failing);
one from another clone or repository than the task's worktree's (a test's scratch one, or a submodule whose commits git pushes first, which cos's hook judges in its own repository);
git plumbing such as `git send-pack`;
git by absolute path, with `cos/shims` off `PATH` or as another git binary, and a git alias;
a gh alias of `gh pr create`, and `gh pr create` with `--head` or on a branch already on the remote, which pushes nothing and opens the PR at a tip that only a held push, or one of these, put there;
git's pre-push hooks turned off by config (`hook.pre-push.enabled=false`);
a git before 2.31;
and a task whose every applicable receipt sits at the zero SHA, which neither `cos verify` nor the brief check writes, and which is then not held at all.
`cos queue` refuses an unchecked head anyway.
A push with `push.recurseSubmodules=only` in git's effective config, read as `git push` reads it (without `GIT_CONFIG`), passes as a submodule-only push, so one whose command line overrides it passes unheld too.
An all-digit task ID gets no `cos verify` record or `cos evidence`, which read it with `ledger show`, and the hold finds a task the same way, so it does not hold such a task's pushes.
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
A lead whose `git` is 2.31 to 2.53 is refused on such a push, `needs git >= 2.54`, until git is upgraded.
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
