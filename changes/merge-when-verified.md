You can approve a ready PR once, to merge when verified, and cos merges it later at a newer head that only merges its base, with no further question.
Only a PR whose repo is on this machine's merge list takes one: new `cos machine --write --merge-repos <owner>/<repo>,...` (machine.json's `merge_repos` in the state root a ledger is found under, which a ledger linked there from elsewhere takes too; `off` empties it) writes the list,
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
its check log and `cos evidence` pass at H',
on a reviewer's answer (its independent review, which `cos evidence --strict` passes only on such an answer, by its exit alone),
never on the chief's `review_waived` alone,
and H' keeps the approval at the approved head H: each commit since H on H''s first-parent line a merge of the base commit Restate read with H',
and each such merge git's merge of its parents and nothing more: each path `git merge-tree` merges cleanly as it merges it,
with no path more or fewer,
and each it conflicts on a text file of one regular mode in the merge-base,
both parents and the merge,
holding both parents' line edits from that merge-base,
which may not overlap (edits to adjacent lines, which git calls a conflict, are both applied, unless a line left with no newline at its end would run into the next),
and no conflict of another kind beside them,
by the messages merge-tree reports (a directory renamed to more than one place, a file one side deleted),
so a merge that resolves a conflict beside the PR's change by keeping both keeps it,
and one that resolves a conflict any other way,
edits any path or moves a line does not,
all judged in a bare repo of its own whose objects are the lead's,
reading no system,
global or lead config,
no system attributes file and no `info/attributes`;
it reads the task,
the approval (its repo still listed),
its check log and the PR on GitHub again right before it merges (a PR with no checks ready there as Restate reads it, its review threads read page by page) and waits on any change but another base,
an open review thread on any page or changes requested,
which end the approval,
as GitHub naming the PR in another repo (a moved one),
its merge queue or auto-merge holding the PR,
or a check log of another command than the task's check field then does,
and waits on a base commit other than the one judged or a page of review threads it cannot read;
it fetches into `refs/cos/verify/<n>/` (never the lead's `FETCH_HEAD` or `origin/*`), and refuses unless you run it (`--auto`, from `cos serve`, skips only the terminal check);
once GitHub reads the PR merged at H' it tells the lead and you, naming both heads and the method;
a merge GitHub took but has not made (a merge queue's) ends the approval at once, its note written first, telling you `GitHub queued #<n> to merge at <sha7>; watch it or dequeue it`, and the PR stays in `cos queue`: no run waits on it or submits it again.
The task naming another PR,
GitHub naming it in another repo,
the PR another base,
a commit of the lead's own,
a merge of anything but the base,
a merge that is not git's merge of its parents,
no check field,
a check log of another command than that field,
failing evidence or check,
evidence that passes on a waiver alone,
held=,
open review threads,
changes requested or a closed PR ends the approval: it asks you why,
then ends it (a failed ask ends nothing, so the next run asks again),
and the PR is back in `cos queue`,
ready or not,
with `approval lapsed: <why>` under its row until you decide it after the lapse.
`ledger decide` takes that decision even at a head you decided before the approval, refusing a second one there as before.
A PR whose task's history cannot be read is listed as a stalled PR that says so, never hidden.
`cos merge-verified --covers <H> <H'> [--base <ref>]` runs that rule from git alone in the current repo and prints `keep:` or `void:` with why, writing nothing in that repo;
`cos evidence` now takes a reviewer's answer at an earlier head by the same rule, so a merge of the base that resolves a conflict beside the change keeps the review too, and fails as `could not judge` when git fails judging it, which `cos merge-verified` waits on;
it also refuses a check log whose `# sha:` header names another head, and its new `--strict`, which `cos merge-verified` runs, takes no waiver.
A PR held by its after= field is now in `cos queue`, offering Merge when verified (on the list) and Hold but no merge now (off the list, the chief leaves it out of its questions), and an after= ends once that task's PR reads merged rather than once cos closes the task.
