`tests/test_standing.py`: `cos merge-verified` (`cos/bin/standing.py`) on real git repos (a bare origin whose PR heads live at `refs/pull/<n>/head` as on GitHub, a clone that moves main, and each task's worktree),
a real ledger,
a stub admin `/query` holding each PR's `last`,
a `machine.json` beside the ledgers whose `merge_repos` lists o/r,
each task's claude lead's consult of a gpt reviewer answered at its head in the teammate log under `COS_STATE` (its independent review),
stub `gh` (its GraphQL read of a PR, the merge's recheck and its read after the merge, from `live/<n>`, `MERGED` once `merged-<n>` exists, failing on a marker file;
`cos evidence`'s read of the PR's head, from `heads/<n>`, and base, from `bases/<n>` if it exists;
its merge failing while `merge-fails` exists, printing it, else making `merged-<n>`, unless `merge-queues` exists, as a merge queue takes it),
a stub `ledger` that fails `ask`,
the history read `show <task> --json`,
or `cos evidence`'s `show --json <task>`,
on a marker file,
`rex-agents` and `reason-network`,
and `tests/fixtures/bin/ps` first on `PATH`.
A standing approval at head H merging at a later head H' that only merges main (`--match-head-commit H'`, the say `standing-merged:<seq>:`, the lead's and the human's notices naming both heads and the method, nothing more on the next run);
a merge of main that resolves a conflict beside the PR's change, keeping both sides, merging, and one whose resolution rewrites the PR's own change, a line main changed too, lapsing (`merge <C>: a.txt conflicts where both parents change the same lines`);
an evil merge (a path with no conflict changed) lapsing (`merge <C>: b.txt is not git's merge of its parents`), and one that moves a submodule with no conflict lapsing with `diff.ignoreSubmodules=all` in the lead's config;
a merge of anything but the base lapsing: of a merge commit never in main whose own conflict resolution stays in its conflicted path, or the PR merged into main's tip (its first parent main's);
a commit of the lead's own lapsing, even inside a series of merges of main;
the task naming another PR than the one approved, or Restate's read another base, lapsing;
in one sweep, both made with plumbing, a merge that also changes a path that differs from the PR's only by a CR lapsing, naming it as git quotes it, and a merge of main into a PR whose change is to a path that is not UTF-8 merging;
a lapse asking the human under `standing-lapsed:<seq>`, then noting `standing-lapsed:<seq>:` on the task, leaving no live approval and writing nothing on the next run, a new standing approval at the new head live again;
a lapse whose ask fails ending nothing, with its stderr line and a wait's, the next run asking, then ending the approval;
the human's reject of another of the task's items leaving the approval live, a later reject of the approved item ending it, a standing approval after it live;
evidence not yet at H' waiting and failing there lapsing, a review waiver the lead set itself too;
`cos evidence` unable to read the open task ("no open task") waiting, with one stderr line, nothing lapsed, its wait noted without `cos evidence`'s own words (`cos evidence could not read the PR, the task or the repo`);
a gpt reviewer's answer to the claude lead at the approved head keeping the approval through a clean merge of main, and, once GitHub's base commit is one the worktree lacks, `cos evidence` failing as `could not judge` on `--covers`' git failure, which waits as that does;
a check log not yet written at H' waiting, a failed one lapsing, a passing one merging;
a task with no check field lapsing, and a check log holding bytes that are not UTF-8 read to its footer, the next task judged too;
open review threads, changes requested, a closed PR and the chief's held= at H' lapsing;
CONFLICTING, UNKNOWN, checks pending and a stale read waiting, the stale one naming when it was read;
what a wait waits on noted once (`standing-waits:<seq>@<sha7>: <why>`) until it changes, by bare and `--auto` runs alike and never by `--dry-run`, a failed fetch noted as `git fetch failed` while each run prints git's own words, a stale read noted once over two runs, and no wait asking anyone;
a head past the last read waiting, and a failed fetch waiting with one stderr line;
the PR's head and base fetched into `refs/cos/verify/<n>/`, the lead's `FETCH_HEAD` and `origin/main` left as they were;
the base the commit Restate read with the head, not what the lead's origin serves: a lead whose origin is a copy whose main holds its own commit too lapsing on that commit;
a read with no base commit, or one the fetch did not bring, waiting, then merging;
a PR after another merging once that one merged, though its read names main from before that merge (GitHub's `baseRefOid` moves only when the PR is updated);
a merge waiting, with one stderr line and nothing merged, when held= or a reject is written while `cos evidence` reads, or GitHub reads another head, then merging once GitHub reads it as judged;
that GitHub read lapsing the approval on another base, an open thread or changes requested;
that GitHub read waiting, with one stderr line and nothing merged, when its answer holds `errors` (the review threads unread, the rest ready) or `gh` fails, then merging once it reads whole;
a PR with no checks that Restate reads ready (its `no_checks_since` past the grace) merging, GitHub read with none too;
an after= PR waiting until its first PR reads merged, then merging;
`--auto` printing only what it did, two failed merges with different `gh` errors waiting with no merge recorded, noted once (`not merged: the merge failed`) while each run prints `gh`'s own words;
a merge GitHub's merge queue takes (`gh pr merge` exiting 0, GitHub still reading the PR open) waiting, noted once as `queued to merge`, never merged again while GitHub reads it open, then recorded (`standing-merged:<seq>:`, `(merge queue)`) once GitHub and Restate read it merged;
a review the chief waived, with no reviewer's answer, lapsing (`cos evidence passes at <sha7> on a waiver (...), not an independent review`), and a reviewer's answer beside the waiver merging;
a check log at H' whose `# sha:` header names H lapsing on `cos evidence`'s `is for another head`;
GitHub's last read waiting when more review threads follow its page (`hasNextPage`, which it asks for), or when it reads the base at another commit than the one judged, then merging once it reads that one;
that read naming the PR in another repo (a moved one), Corgea's or another listed one, lapsing;
a ledger linked into the state root from elsewhere judged by the root's merge list (none), not the one beside its target (o/r): nothing judged or merged;
a `* merge=union` line in the lead's `.git/info/attributes`, or one naming a merge driver of the lead's config, leaving a conflict on the PR's own line a conflict, so a merge that keeps both lines or the PR's alone lapses;
a `standing` field set by `ledger set` and a plain approve approving nothing;
a refusal with an agent marker (`LEDGER_AS`, `CLAUDECODE`, `COS_ROLE`) or with restate-server unreachable, nothing merged;
and a refusal with no terminal, or with `claude` above it, `--auto` too, while `--auto` with no terminal (as `cos serve` runs it) runs, and `--dry-run` runs for anyone: no terminal, `claude` above it, or `LEDGER_AS` set.
A task whose history cannot be read waiting, with one stderr line, and, unreadable again right before the merge, waiting with that noted.
A PR whose repo is off the merge list (no list, another repo, an entry that is no <owner>/<repo>) neither judged, noted nor merged; the same PR in another owner's listed repo judged, and in a Corgea repo never, listed in any case.
`cos merge-verified --covers <H> <H'>` from a lead's shell (agent markers, no terminal, restate-server unreachable, no ledger),
in the repo it runs in: `keep:` and exit 0 for H itself,
a clean merge of main (H as 7 characters, H' as `HEAD`, the base as a ref or an oid) and a merge that resolves a conflict beside the PR's change keeping both;
`void:` and exit 1 for the evil merge,
a merge that rewrites the PR's change to resolve a conflict,
a commit of the lead's own (also once the PR merged into main, and one a replace ref in the lead's repo dresses as a clean merge of main),
a merge that moves the line the PR inserts past the base's (`merge <C>: f is not git's merge of its parents`) and an H the repo does not hold;
exit 2 and one stderr line for a base or head git cannot read, no repo, or one argument.
`--covers` on commits made with plumbing in main's repo, `--base` the base's commit: a merge of the base keeps the approval only as git's merge of its parents.
Where git merges cleanly it keeps git's tree alone: a line the base adds inside an `if` the PR wraps in another,
moved one `fi` lower,
voids (`run.sh is not git's merge of its parents`),
as does `a b a` for git's `b a a` (fork `a`, PR `a a`, base `b a`),
and a path git merges cleanly changed,
added or dropped.
Where git conflicts on edits to adjacent lines, both applied keep it and any other resolution voids (`f is not both parents' changes applied to their merge-base`);
edits to one line by both, or insertions by both at one place, void however resolved (`f conflicts where both parents change the same lines`);
a conflicted path whose mode one side or the merge changes,
or that both add,
voids (`f conflicts and is not a regular file of one mode in the merge-base, both parents and the merge`),
one holding a NUL byte voids (`f conflicts and is not text`),
parents with two merge-bases void (`f conflicts and its parents have 2 merge-bases`),
a line the PR leaves with no newline at its end and one the base adds after it,
run together,
void (`f conflicts where a line with no newline at its end would run into the next`),
and a merge git conflicts on in no one file (the base splits a directory evenly while the PR adds to it; exit 1, no conflicted path),
though its tree is git's own,
voids (`git's merge of its parents conflicts in no one file`).
