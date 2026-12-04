You can approve a ready PR once, to merge when verified, and cos merges it later at a newer head that only merges its base, with no further question.
Only a PR whose repo is on this machine's merge list takes one: new `cos machine --write --merge-repos <owner>/<repo>,...` (machine.json's `merge_repos` in the state root a ledger is found under, named as found, never through a link's target; `off` empties it) writes the list,
which is empty until you do and never admits a Corgea repo: a write that names one is refused with one line and writes nothing.
Only the human adds a repo to it, through the same human check as a decision; anyone may remove one or write `off`.
`cos machine` writes now hold a lock beside `machine.json` from their read to their replace, so a write never undoes another's.
The chief's question on a ready PR on the list offers `Merge when verified @<sha7>` beside `Merge #<n> @<sha7>` and `Hold`, its text showing the PR URL, base and whole head it approves;
`cos decide --standing <id>@<sha>...` (or `--sha <sha>` with one id, each the whole head, 40 hex digits) and `cos queue --serve`'s Merge when verified button (shown only for a PR on the list) give the same standing approval,
each recording nothing unless the PR,
base and head shown are still the item's,
which `ledger decide --standing --sha <40-hex head> --pr <url> --base <branch>` records through the same human check as every decision,
refusing a repo off the list (`not_listed`).
A task's PR URL is now exactly `https://github.com/<owner>/<repo>/pull/<n>`: `ledger set` and `ledger decide` refuse any other (`bad_pr`), and cos offers, judges and merges a PR by no other.
`ledger decide` keys a PR's decisions by its task and URL (its owner and repo in any case, as GitHub matches them), from its ready row or its stalled one, and takes one again at a head of a PR decided before cos merge-verified's lapse of that PR's approval, not before the approval itself.
While it lives,
`cos queue` lists the PR last as `merging when verified: waits on <why>` (or `not judged at <sha7> yet`),
and `cos board` shows the same as its next: what `cos merge-verified` last noted it waits on at that head (`standing-waits:<seq>@<sha7>: <why>` on the task, written only when it changes, never by `--dry-run`).
It takes no approve there and the chief never asks it;
a reject of yours of the PR, from its ready row or its stalled one, or its merge ends it, the chief's held= at its head withdraws it, and its repo leaving the list pauses it until the repo is listed again, when it resumes, re-verified at its head.
New `cos merge-verified [--auto] [--dry-run]`,
which `cos serve` runs each minute on the orchestrator unless `cos machine --write --auto-merge off` (machine.json's `auto_merge`, `COS_AUTO_MERGE`),
merges such a PR by squash at its head H' once it is ready and MERGEABLE,
its after= PR has merged (an after= that names no task, `-` among them, waits, as `cos queue` and the chief's question hold it),
its check log passes at H' (of the check field and of H'),
and `cos evidence --strict <H'> <url> <B>` passes,
run in the read right before the merge,
judging that head and PR alone,
on a reviewer's answer (its independent review),
one at an earlier head judged against B,
the base tip it fetched,
never on the chief's `review_waived` alone,
and H' keeps the approval at the approved head H: each commit since H on H''s first-parent line a merge of the base,
and what H' lands on its base branch's tip B (its own tree when it holds B, else git's merge of H' with B) git's merge of H with B and nothing more,
so the merges since H are judged by what they land together,
never one at a time.
That is no merge attribute committed in H,
B or what lands on a path the merge touches (GitHub's merge reads one, the verifier none),
each path `git merge-tree H B` merges cleanly as it merges it,
with no path more or fewer,
the whole tree git's merge with the conflicted paths as they land (not even an empty directory more or fewer),
and each it conflicts on a text file of one regular mode in the merge-base,
both sides and what lands,
holding both sides' line edits from that merge-base,
which may not overlap (edits to adjacent lines, which git calls a conflict, are both applied, unless a line left with no newline at its end would run into the next),
and no conflict of another kind beside them,
by the messages merge-tree reports (a directory renamed to more than one place, a file one side deleted),
so a merge that resolves a conflict beside the PR's change by keeping both keeps it,
and one that resolves a conflict any other way,
edits any path or moves a line does not.
It fetches the PR's head and base branch from GitHub's own repo,
never the lead's `origin`,
into a bare repo of its own (`<state root>/.verify/<owner>/<repo>.git`, no hooks, no system or global config),
and judges there,
reading no system,
global or lead config,
no system attributes file and no `info/attributes`;
the lead's repo is neither read nor written.
Right before it merges it reads GitHub (the PR open, ready and at H', its base's tip still B, no merge queue on its base, a squash merge allowed, its review threads resolved on every page, at most 11 pages),
the check log at H',
`cos evidence --strict`,
then the ledger last,
the task's fields and history from one read,
and waits on any change but another base,
an open review thread or changes requested,
more review thread pages than it reads,
GitHub naming the PR in another repo (a moved one),
a merge queue or auto-merge,
a repo with no squash merge,
a check log now failed or of another command or head,
or failing evidence,
which end the approval;
a base moved or retargeted between that read and the merge stays an open risk.
Once GitHub reads the PR at H' and B, the check log and the evidence are judged before GitHub's readiness, so their lapse wins over GitHub reading the PR not ready.
It merges by squash alone, which lands git's merge of H' with B as one commit: a repo that allows no squash merge ends the approval, telling you `the repo allows no squash merge, and cos merges by squash alone, never by a merge commit; merge it yourself` (or `never by rebase`).
It refuses unless you run it (`--auto`, from `cos serve`, skips only the terminal check);
once GitHub reads the PR merged at H' it tells the lead and you, naming both heads and the method;
a merge GitHub took but has not made (a merge queue's) ends the approval at once, telling you `GitHub queued #<n> to merge at <sha7>; watch it or dequeue it`, and the PR stays in `cos queue`: no run waits on it or submits it again.
The task naming another PR,
GitHub naming it in another repo,
the PR another base,
a commit of the lead's own,
a merge of anything but the base,
anything landing but git's merge of H with the base,
a committed merge attribute on a path the merge touches,
an empty directory anywhere in what lands (git's squash drops one, and whether GitHub's keeps it is unverified),
no check field,
a check log of another command or head,
failing evidence or check,
evidence that passes on a waiver alone,
held=,
open review threads,
changes requested,
more review threads than it reads,
a merge queue,
a repo with no squash merge or a PR closed,
or merged by another,
on Restate's read or GitHub's right before the merge ends the approval: it notes the lapse on the task first,
which ends it whatever fails next,
then asks you why,
naming the approved PR,
and a failed ask is asked again by the next run,
from the ledger alone,
though Restate holds no read of the PR or does not answer,
which merges nothing;
the PR is back in `cos queue`, ready or not, with `approval lapsed: <why>` under its row until you decide that PR after the lapse (a decision of another PR counting for nothing), though Restate holds no read of it or does not answer.
A PR whose task's history cannot be read is listed as a stalled PR that says so, with a read of it in Restate or none, never hidden.
A fault of `cos merge-verified`'s own judging one PR waits that PR alone, with one stderr line, and the sweep goes on to the next; the run exits 1.
`cos merge-verified --covers <H> <H'> [--base <ref>]` runs that rule from git alone in the current repo and prints `keep:` or `void:` with why, writing nothing in that repo;
`cos evidence` now takes a reviewer's answer at an earlier head by the same rule, so a merge of the base that resolves a conflict beside the change keeps the review too, and fails as `could not judge` when git fails judging it, which `cos merge-verified` waits on;
it also refuses a check log whose `# sha:` header names another head,
reads the evidence file once,
judging every field from that read,
and its new `--strict <head> <PR URL> <base>`,
which `cos merge-verified` runs,
takes no waiver,
fails on another head or PR or on evidence short of that whole head (of any length),
and judges an earlier head's review against the base commit it is given.
A PR held by its after= field is now in `cos queue`, offering Merge when verified (on the list) and Hold but no merge now (off the list, the chief leaves it out of its questions), and an after= ends once that task's PR reads merged rather than once cos closes the task.
