You can approve a ready PR once, to merge when verified, and cos merges it later at a newer head with no further question.
The chief's question on a ready PR offers `Merge when verified @<sha7>` beside `Merge #<n> @<sha7>` and `Hold`;
`cos decide --standing <id>...` and `cos queue --serve`'s Merge when verified button give the same standing approval, which `ledger decide --standing --sha <40-hex head> --pr <url> --base <branch>` records through the same human check as every decision.
While it lives,
`cos queue` lists the PR last as `merging when verified: waits on <why>` (or `not judged at <sha7> yet`),
and `cos board` shows the same as its next: what `cos merge-verified` last noted it waits on at that head (`standing-waits:<seq>@<sha7>: <why>` on the task, written only when it changes, never by `--dry-run`).
It takes no approve there and the chief never asks it; a reject of yours of that same item or its merge ends it, and the chief's held= at its head withdraws it.
New `cos merge-verified [--auto] [--dry-run]`,
which `cos serve` runs each minute on the orchestrator unless `cos machine --write --auto-merge off` (machine.json's `auto_merge`, `COS_AUTO_MERGE`),
merges such a PR at its head H' once it is ready and MERGEABLE,
its after= PR has merged,
its check log and `cos evidence` pass at H',
and every commit since the approved head is a merge of its base,
first parent the PR's,
whose changes past `git merge-tree`'s stay in the paths that conflicted;
it reads the task,
the approval and the PR on GitHub again right before it merges (a PR with no checks ready there as Restate reads it) and waits on any change but another base,
open review threads or changes requested,
which end the approval,
fetches into `refs/cos/verify/<n>/` (never the lead's `FETCH_HEAD` or `origin/*`) and waits unless the base it fetched is the tip GitHub reads now of the PR's base branch,
and refuses unless you run it (`--auto`, from `cos serve`, skips only the terminal check);
it tells the lead and you, naming both heads, the method and each resolved conflict's paths.
The task naming another PR,
the PR another base,
a commit of the lead's own,
a merge of anything but the base,
any other change in a merge,
no check field,
failing evidence or check,
held=,
open review threads,
changes requested or a closed PR ends the approval: it asks you why,
then ends it (a failed ask ends nothing, so the next run asks again),
and the PR is back in `cos queue`.
A PR held by its after= field is now in `cos queue`, offering Merge when verified, Hold and the repo grant but no merge now, and an after= ends once that task's PR reads merged rather than once cos closes the task.
You can also grant once,
with `cos decide --standing-repo <owner>/<repo>` (`--off --reason <why>` withdraws it) or the chief's new `Merge every <owner>/<repo> PR when verified`,
that `cos merge-verified` merges every PR of that repo in the ledger once it is verified and the review state comment of Codex's that GitHub updated last reads it clean at its head or at one it adds only clean merges of the base to,
read again right before the merge,
waiting with no lapse otherwise (a reject of yours at its head, or any read that fails, included),
each PR listed as merging when verified with what it waits on;
what would lapse a standing approval asks you, once per PR and head;
it asks its lead once per PR and head to comment `@codex review` when Codex has not reviewed it;
`cos merge-verified --covers <worktree> <base> <C> <H'>` runs that coverage rule from git alone.
