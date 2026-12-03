`tests/test_standing.py`: `cos merge-verified` (`cos/bin/standing.py`) on real git repos (a bare origin whose PR heads live at `refs/pull/<n>/head` as on GitHub, a clone that moves main, and each task's worktree),
a real ledger,
a stub admin `/query` holding each PR's `last`,
stub `gh` (its GraphQL read of a PR, the merge's recheck, from `live/<n>`, failing on a marker file, and of a page of a PR's comments from `codex/<n>`, the page after cursor c from `codex/<n>.<c>`, else none; its merge failing while `merge-fails` exists, printing it),
a stub `ledger` that fails `ask`,
the history read `show <task> --json`,
or `cos evidence`'s `show --json <task>`,
on a marker file,
`rex-agents` and `reason-network`,
and `tests/fixtures/bin/ps` first on `PATH`.
A standing approval at head H merging at a later head H' that only merges main (`--match-head-commit H'`, the say `standing-merged:<seq>:`, the lead's and the human's notices naming both heads and the method, nothing more on the next run);
a merge whose resolution stays in the conflicted paths merging and naming each with its lines changed from the PR's side;
an evil merge (a path with no conflict changed) lapsing, and one that moves a submodule with no conflict lapsing with `diff.ignoreSubmodules=all` in the lead's config;
a merge of anything but the base lapsing: of a merge commit never in main whose own conflict resolution stays in its conflicted path, or the PR merged into main's tip (its first parent main's);
a commit of the lead's own lapsing, even inside a series of merges of main;
the task naming another PR than the one approved, or Restate's read another base, lapsing;
in one sweep, a merge that also changes a path that differs from the one that conflicts only by a CR lapsing, and a merge that resolves a conflict in a path that is not UTF-8 merging and naming it, both made with plumbing (paths compared as bytes);
a lapse asking the human under `standing-lapsed:<seq>`, then noting `standing-lapsed:<seq>:` on the task, leaving no live approval and writing nothing on the next run, a new standing approval at the new head live again;
a lapse whose ask fails ending nothing, with its stderr line and a wait's, the next run asking, then ending the approval;
the human's reject of another of the task's items leaving the approval live, a later reject of the approved item ending it, a standing approval after it live;
evidence not yet at H' waiting and failing there lapsing;
`cos evidence` unable to read the open task ("no open task") waiting, with one stderr line, nothing lapsed, its wait noted without `cos evidence`'s own words;
a check log not yet written at H' waiting, a failed one lapsing, a passing one merging;
a task with no check field lapsing, and a check log holding bytes that are not UTF-8 read to its footer, the next task judged too;
open review threads, changes requested, a closed PR and the chief's held= at H' lapsing;
CONFLICTING, UNKNOWN, checks pending and a stale read waiting, the stale one naming when it was read;
what a wait waits on noted once (`standing-waits:<seq>@<sha7>: <why>`) until it changes, by bare and `--auto` runs alike and never by `--dry-run`, a failed fetch noted as `git fetch failed` while each run prints git's own words, a stale read noted once over two runs, and no wait asking anyone;
a head past the last read waiting, and a failed fetch waiting with one stderr line;
the PR's head and base fetched into `refs/cos/verify/<n>/`, the lead's `FETCH_HEAD` and `origin/main` left as they were;
a base fetched from origin that is not the tip GitHub reads now of its branch (the lead's origin a copy whose main holds the lead's own commit too) waiting, not merging;
a PR after another merging once that one merged, though its read names main from before that merge (GitHub's `baseRefOid` moves only when the PR is updated);
that tip unread waiting, with one stderr line and nothing merged, when `gh` fails or GitHub reads the PR with no base branch, its wait noted without `gh`'s own words, then merging;
a merge waiting, with one stderr line and nothing merged, when held= or a reject is written while `cos evidence` reads, or GitHub reads another head, then merging once GitHub reads it as judged;
that GitHub read lapsing the approval on another base, an open thread or changes requested;
that GitHub read waiting, with one stderr line and nothing merged, when its answer holds `errors` (the review threads unread, the rest ready) or `gh` fails, then merging once it reads whole;
a PR with no checks that Restate reads ready (its `no_checks_since` past the grace) merging, GitHub read with none too;
an after= PR waiting until its first PR reads merged, then merging;
`--auto` printing only what it did, two failed merges with different `gh` errors waiting with no merge recorded, noted once (`not merged: the merge failed`) while each run prints `gh`'s own words;
a `standing` field set by `ledger set` and a plain approve approving nothing;
a refusal with an agent marker (`LEDGER_AS`, `CLAUDECODE`, `COS_ROLE`) or with restate-server unreachable, nothing merged;
and a refusal with no terminal, or with `claude` above it, `--auto` too, while `--auto` with no terminal (as `cos serve` runs it) runs, and `--dry-run` runs for anyone: no terminal, `claude` above it, or `LEDGER_AS` set.
A repo's grant (`ledger decide --standing-repo`) covering a PR whose own standing approval lapsed: merging at H' when the newest Codex review state comment of Codex's names H' clean (an older one with findings ignored),
its note `standing-merged:<seq>:#<PR number>:`,
the lead's item keyed `standing-merged:<seq>:#<PR number>:lead` and the human's `standing-merged:<seq>:#<PR number>` saying "on your standing approval for o/r",
nothing more on the next run,
and the task's next PR under the same grant judged afresh and merged,
its notices keyed by that PR;
Merge every's two records (the PR's standing approval, then the grant): the PR merging on its own approval, which that merge ends, and the task's next PR then merging on the grant;
the Codex comment GitHub updated last deciding over one made later but updated earlier,
a page of 100 comments with none of Codex's read on to the next,
every page read so a newer comment of Codex's on the next page with unresolved findings at the same head waits,
and a next page that answers with `errors` waiting;
waiting, with one stderr line, when `gh` fails or GitHub's answer holds `errors`, though it holds a clean review state;
waiting, nothing merged, when Codex's review state read again right before the merge holds findings, and when the human's reject at H' is written while `cos evidence` reads, the next run waiting on it too;
waiting, with one stderr line, when the task's history cannot be read (`ledger show` failing) though its own standing approval and the grant are both live, and when it cannot be read again right before the merge, that wait noted;
merging when Codex reviewed an earlier head and H' only cleanly merges main into it, and waiting, telling the lead, once a merge of main resolves a conflict (in the conflicted path alone), while a standing approval at the head Codex reviewed merges that same head and names the conflict it resolved;
waiting when the lead committed since the head Codex reviewed,
whether that review completed,
failed or is in progress,
telling the lead once per head (`codex-unreviewed:<task>:#<PR number>:<sha7>`, `@codex review`) even after its item is answered,
the dry run telling no one,
and telling it again at the next head when no comment of Codex's holds a review state (one a person wrote holds none),
and again for the task's next PR at the same head;
waiting, never lapsing, on open threads, changes requested, CONFLICTING, unresolved findings, a review in progress, a failed check log, failing evidence, held= at H', not ready, an after= PR not merged, and GitHub's last read showing open threads;
what would lapse a standing approval asking the human once (`standing-waits:<seq>:#<PR number>@<sha7>`), then noted, a plain wait noted alone, a second run writing nothing, and the same objection read again right before the merge noted again with its ask still open, so not repeated;
at one head, open threads alternating with Codex's review in progress over three cycles, the human answering each ask, each change noted and the human asked once, task-less so the answer reaches the chief, the ask marked on the task;
a live standing approval of its own winning over the grant (a lead commit lapses it),
the human's withdrawal written while `cos evidence` reads holding the merge back,
`cos decide --standing-repo` granting and `--off` withdrawing,
and a grant for another repo,
or one recorded under another ledger's id,
covering nothing;
and `cos decide --standing-repo` refused inside an agent.
`cos merge-verified --covers` from a lead's shell (agent markers, no terminal, restate-server unreachable, no ledger): exit 0 and no output for C itself and for a clean merge of main (C as 7 characters, H' as `HEAD`, the base as a ref or an oid);
exit 1 and one stderr line for the evil merge (a path with no conflict changed), a resolution in the conflicted path alone, a commit of the lead's own (also one a replace ref in the lead's repo dresses as a clean merge of main) and a C the repo does not hold;
exit 2 for a base or head git cannot read, no worktree, or three arguments.
