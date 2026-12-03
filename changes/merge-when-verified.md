You can approve a ready PR once, to merge when verified, and cos merges it later at a newer head with no further question.
The chief's question on a ready PR offers `Merge when verified @<sha7>` beside `Merge #<n> @<sha7>` and `Hold`;
`cos decide --standing <id>...` and `cos queue --serve`'s Merge when verified button give the same standing approval, which `ledger decide --standing` records through the same human check as every decision.
While it lives, the PR is not in `cos queue`.
New `cos merge-verified [--auto] [--dry-run]`,
which `cos serve` runs each minute on the orchestrator unless `cos machine --write --auto-merge off` (machine.json's `auto_merge`, `COS_AUTO_MERGE`),
merges such a PR at its head H' once it is ready and MERGEABLE,
its after= PR has merged,
its check log and `cos evidence` pass at H',
and every commit since the approved head is a merge of its base whose changes past `git merge-tree`'s stay in the paths that conflicted;
it tells the lead and you, naming both heads, the method and each resolved conflict's paths.
A commit of the lead's own, any other change in a merge, failing evidence or check, held=, open review threads, changes requested or a closed PR ends the approval: it asks you why and the PR is back in `cos queue`.
A PR held by its after= field is now in `cos queue`, offering only Merge when verified and Hold, and an after= ends once that task's PR reads merged rather than once cos closes the task.
