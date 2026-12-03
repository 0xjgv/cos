You can approve a ready PR once, to merge when verified, and cos merges it later at a newer head that only merges its base, with no further question.
Only a PR whose repo is on this machine's merge list takes one: new `cos machine --write --merge-repos <owner>/<repo>,...` (machine.json's `merge_repos`; `off` empties it) writes the list,
which is empty until you do and never admits a Corgea repo: a write that names one is refused with one line and writes nothing.
Only the human adds a repo to it, through the same human check as a decision; anyone may remove one or write `off`.
The chief's question on a ready PR on the list offers `Merge when verified @<sha7>` beside `Merge #<n> @<sha7>` and `Hold`;
`cos decide --standing <id>...` and `cos queue --serve`'s Merge when verified button (shown only for a PR on the list) give the same standing approval,
which `ledger decide --standing --sha <40-hex head> --pr <url> --base <branch>` records through the same human check as every decision,
refusing a repo off the list (`not_listed`).
While it lives,
`cos queue` lists the PR last as `merging when verified: waits on <why>` (or `not judged at <sha7> yet`),
and `cos board` shows the same as its next: what `cos merge-verified` last noted it waits on at that head (`standing-waits:<seq>@<sha7>: <why>` on the task, written only when it changes, never by `--dry-run`).
It takes no approve there and the chief never asks it; a reject of yours of that same item or its merge ends it, the chief's held= at its head withdraws it, and its repo leaving the list pauses it until the repo is listed again, when it resumes, re-verified at its head.
New `cos merge-verified [--auto] [--dry-run]`,
which `cos serve` runs each minute on the orchestrator unless `cos machine --write --auto-merge off` (machine.json's `auto_merge`, `COS_AUTO_MERGE`),
merges such a PR at its head H' once it is ready and MERGEABLE,
its after= PR has merged,
its check log and `cos evidence` (its independent review included) pass at H',
and H' keeps the approval at the approved head H: each commit since H on H''s first-parent line a merge of the base commit Restate read with H',
and each such merge git's merge of its parents and nothing more: each path `git merge-tree` merges cleanly as it merges it,
with no path more or fewer,
and each it conflicts on a text file of one regular mode in the merge-base,
both parents and the merge,
holding both parents' line edits from that merge-base,
which may not overlap (edits to adjacent lines, which git calls a conflict, are both applied),
so a merge that resolves a conflict beside the PR's change by keeping both keeps it,
and one that resolves a conflict any other way,
edits any path or moves a line does not;
it reads the task,
the approval (its repo still listed) and the PR on GitHub again right before it merges (a PR with no checks ready there as Restate reads it) and waits on any change but another base,
open review threads or changes requested,
which end the approval,
fetches into `refs/cos/verify/<n>/` (never the lead's `FETCH_HEAD` or `origin/*`),
and refuses unless you run it (`--auto`, from `cos serve`, skips only the terminal check);
it tells the lead and you, naming both heads and the method.
The task naming another PR,
the PR another base,
a commit of the lead's own,
a merge of anything but the base,
a merge that is not git's merge of its parents,
no check field,
failing evidence or check,
held=,
open review threads,
changes requested or a closed PR ends the approval: it asks you why,
then ends it (a failed ask ends nothing, so the next run asks again),
and the PR is back in `cos queue`.
`cos merge-verified --covers <H> <H'> [--base <ref>]` runs that rule from git alone in the current repo and prints `keep:` or `void:` with why, writing nothing but merge-tree's objects;
`cos evidence` now takes a reviewer's answer at an earlier head by the same rule, so a merge of the base that resolves a conflict beside the change keeps the review too, and fails as `could not judge` when git fails judging it, which `cos merge-verified` waits on.
A PR held by its after= field is now in `cos queue`, offering Merge when verified (on the list) and Hold but no merge now, and an after= ends once that task's PR reads merged rather than once cos closes the task.
