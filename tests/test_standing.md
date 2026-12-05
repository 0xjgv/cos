`tests/test_standing.py`: `cos merge-verified` (`cos/bin/standing.py`) on real git repos (a bare origin whose PR heads live at `refs/pull/<n>/head` as on GitHub, a clone that moves main, and each task's worktree),
GitHub's own repo of o/r and x/r that origin under `COS_GITHUB_URL`,
which the merger fetches from,
a real ledger,
a stub admin `/query` holding each PR's `last`,
a `machine.json` beside the ledgers whose `merge_repos` lists o/r,
each task's claude lead's consult of a gpt reviewer answered at its head in the teammate log under `COS_STATE` (its independent review),
stub `gh` (its GraphQL read of a PR,
the merge's recheck and its read after the merge,
from `live/<n>`,
a repo that allows squash merges unless a test says otherwise,
its base branch's tip origin's main when read,
`MERGED` once `merged-<n>` exists,
failing on a marker file,
after running the shell in `on-graphql` once;
a page of review threads after cursor `c` from `pages/<c>`, failing when there is none;
`cos evidence`'s read of the PR's head, from `heads/<n>`, and base, from `bases/<n>` if it exists, else origin's main;
its merge failing while `merge-fails` exists, printing it, else making `merged-<n>`, unless `merge-queues` exists, as a merge queue takes it, and failing every GraphQL read after it while `merge-unreads` exists),
a stub `ledger` that fails `ask`,
the history read `show <task> --json`,
or `cos evidence`'s `show --json <task>`,
on a marker file,
runs the shell in `on-show` once on `cos evidence`'s,
and the shell in `after-board` once after a `board` read,
`rex-agents` and `reason-network`,
and `tests/fixtures/bin/ps` first on `PATH`.
A standing approval at head H merging at a later head H' that only merges main (`--match-head-commit H'`, the say `standing-merged:<seq>:`, the lead's and the human's notices naming both heads and the method, nothing more on the next run);
a merge of main that resolves a conflict beside the PR's change, keeping both sides, merging, and one whose resolution rewrites the PR's own change, a line main changed too, lapsing (`landing <H'> on main: a.txt conflicts where both sides change the same lines`);
an evil merge (a path with no conflict changed) lapsing (`landing <H'> on main: b.txt is not as git merges <H> with main`), and one that moves a submodule with no conflict lapsing with `diff.ignoreSubmodules=all` in the lead's config;
a merge of anything but the base lapsing: of a merge commit never in main whose own conflict resolution stays in its conflicted path, or the PR merged into main's tip (its first parent main's);
a commit of the lead's own lapsing, even inside a series of merges of main;
the task naming another PR than the one approved, or Restate's read another base, lapsing;
in one sweep,
both made with plumbing,
a merge that also changes a path that differs from the PR's only by a CR lapsing,
naming it as git quotes it,
and a merge of main into a PR whose change is to a path that is not UTF-8 merging,
its review at the earlier head judged by `cos evidence` in the merger's own repo,
where GitHub's base commit is,
though the worktree lacks it;
a lapse noting `standing-lapsed:<seq>:` on the task, then asking the human under `standing-lapsed:<seq>`, then noting `standing-told:<seq>:`, leaving no live approval and writing nothing on the next run, a new standing approval at the new head live again;
the human's reject of another of the task's items leaving the approval live, a later reject of the approved item ending it, a standing approval after it live;
evidence not yet at H' waiting and failing there lapsing, a review waiver the lead set itself too;
`cos evidence` unable to read the open task ("no open task") waiting, with one stderr line, nothing lapsed, its wait noted without `cos evidence`'s own words (`cos evidence could not read the PR, the task or the repo`);
a gpt reviewer's answer to the claude lead at its first head keeping an approval at a clean merge of main, and, once git fails walking from that head (a `git` first on `PATH` failing that `rev-list`), `cos evidence` failing as `could not judge` on `--covers`' git failure, which waits as that does;
no `cos verify` record at H' yet (`not verified at <H'> yet: no record`; every record the tests write sits beside the marker a run makes first) or a run there in progress (`... yet: running`) waiting, a failed record lapsing on its first why (`failed` when that is empty), a passing one merging;
a task with no check field lapsing, and a record holding bytes that are not UTF-8 read as no record, which waits, the next task judged too;
open review threads, changes requested, a closed PR and the chief's held= at H' lapsing;
CONFLICTING, UNKNOWN, checks pending and a stale read waiting, the stale one naming when it was read;
what a wait waits on noted once (`standing-waits:<seq>@<sha7>: <why>`) until it changes,
by bare and `--auto` runs alike and never by `--dry-run`,
a failed fetch from GitHub noted as `git fetch failed` while each run prints git's own words,
a stale read noted once over two runs,
and no wait asking anyone;
a head past the last read waiting, and a failed fetch from GitHub waiting with one stderr line;
the base GitHub's main, not what the lead's origin serves: a lead whose origin is a copy whose main holds its own commit too lapsing on that commit;
a PR after another merging once that one merged, though its read names main from before that merge (GitHub's `baseRefOid` moves only when the PR is updated);
a merge waiting, with one stderr line and nothing merged, when held= or a reject is written while `cos evidence` reads, or GitHub reads another head, then merging once GitHub reads it as judged;
that GitHub read lapsing the approval on another base, an open thread or changes requested;
that GitHub read waiting, with one stderr line and nothing merged, when its answer holds `errors` (the review threads unread, the rest ready) or `gh` fails, then merging once it reads whole;
a PR with no checks that Restate reads ready (its `no_checks_since` past the grace) merging, GitHub read with none too;
an after= PR waiting until its first PR reads merged, then merging;
`--auto` printing only what it did, two failed merges with different `gh` errors waiting with no merge recorded, noted once (`not merged: the merge failed`) while each run prints `gh`'s own words;
a merge GitHub's merge queue takes (`gh pr merge` exiting 0, GitHub still reading the PR open) lapsing at once (`GitHub queued #1 to merge at <sha7>; watch it or dequeue it`),
its note written before the human's ask,
nothing waited on,
the next run submitting nothing,
and `cos queue` listing the PR with that why;
a PR GitHub reads in its merge queue (`isInMergeQueue`) or with auto-merge on (`autoMergeRequest`) right before the merge lapsing the same way, unmerged;
a merge GitHub cannot be read after lapsing at once too, saying so (`gh pr merge took #1 at <sha7>, and GitHub could not be read after it; watch it or dequeue it`), its note first, the next run submitting nothing;
a review the chief waived,
with no reviewer's answer,
lapsing on `cos evidence --strict`'s exit (`independent review: none at <sha7>, and --strict takes no waiver (...)`),
though `cos evidence`'s output holds a line like a reviewer's answer (the lead's brief-check Agent call names a subagent type that holds one),
and a reviewer's answer beside the waiver merging;
a check field changed while `cos evidence` reads waiting on the ledger's read right before the merge (`its task changed since it was judged`), unmerged, and the next run, judging with the new field, lapsing (`not verified at <sha7>: for another command`);
H's passing record copied to where `cos verify` writes H''s lapsing (`not verified at <H'>: for another head`);
101 review threads, the first 100 resolved on the PR's read: the next page (asked for by its `endCursor`) unreadable waiting, its thread 101 open lapsing, and resolved merging;
GitHub's last read waiting when it reads main's tip at another commit than the one judged, then merging once it reads that one;
that read naming the PR in another repo (a moved one), Corgea's or another listed one, lapsing;
a ledger linked into the state root from elsewhere judged by the root's merge list (none), not the one beside its target (o/r): nothing judged or merged, found under the root or named by `LEDGER_DIR`, the link;
a `* merge=union` line in the lead's `.git/info/attributes`, or one naming a merge driver of the lead's config, leaving a conflict on the PR's own line a conflict, so a merge that keeps both lines or the PR's alone lapses;
a system attributes file that picks the union driver leaving that conflict a conflict too: git reads that file at a path fixed when it was built (`git var GIT_ATTR_SYSTEM`), which no test can write, so a `git` first on `PATH` reads a stand-in unless `GIT_ATTR_NOSYSTEM` is 1, as git does;
a `standing` field set by `ledger set` and a plain approve approving nothing;
a refusal with an agent marker (`LEDGER_AS`, `CLAUDECODE`, `COS_ROLE`) or with restate-server unreachable, nothing merged;
and a refusal with no terminal, or with `claude` above it, `--auto` too, while `--auto` with no terminal (as `cos serve` runs it) runs, and `--dry-run` runs for anyone: no terminal, `claude` above it, or `LEDGER_AS` set.
A task whose history cannot be read waiting, with one stderr line, and, unreadable again right before the merge, waiting with that noted.
A PR whose repo is off the merge list (no list, another repo, an entry that is no <owner>/<repo>) neither judged, noted nor merged;
the same PR in another owner's listed repo judged, and in a Corgea repo (owner or name corgea, `juangaitanv/corgea` and `Corgea/fusion` among them) never, listed in any case.
`cos merge-verified --covers <H> <H'>` from a lead's shell (agent markers, no terminal, restate-server unreachable, no ledger),
in the repo it runs in: `keep:` and exit 0 for H itself,
a clean merge of main (H as 7 characters, H' as `HEAD`, the base as a ref or an oid) and a merge that resolves a conflict beside the PR's change keeping both;
`void:` and exit 1 for the evil merge,
a merge that rewrites the PR's change to resolve a conflict,
a commit of the lead's own (also once the PR merged into main, and one a replace ref in the lead's repo dresses as a clean merge of main),
a merge that moves the line the PR inserts past the base's (`landing <H'> on m2: f is not as git merges <H> with m2`) and an H the repo does not hold;
exit 2 and one stderr line for a base or head git cannot read, no repo, or one argument.
`--covers` on commits made with plumbing in main's repo, `--base` the base's commit: a merge of the base keeps the approval only as git's merge of H with it.
Where git merges cleanly it keeps git's tree alone: a line the base adds inside an `if` the PR wraps in another,
moved one `fi` lower,
voids (`run.sh is not as git merges <H> with m`),
as does `a b a` for git's `b a a` (fork `a`, PR `a a`, base `b a`),
and a path git merges cleanly changed,
added or dropped.
Where git conflicts on edits to adjacent lines, both applied keep it and any other resolution voids (`f is not both sides' changes applied to their merge-base`);
edits to one line by both, or insertions by both at one place, void however resolved (`f conflicts where both sides change the same lines`);
a conflicted path whose mode one side or the merge changes,
or that both add,
voids (`f conflicts and is not a regular file of one mode in the merge-base, both sides and what lands`),
one holding a NUL byte in its first 8000 voids as git reports it (`f is in a conflict git reports as CONFLICT (binary)`),
and one holding one past them,
which git merges as text,
voids by the line rule (`f conflicts and is not text`),
H and the base with two merge-bases void (`f conflicts and <H> and m have 2 merge-bases`),
a line the PR leaves with no newline at its end and one the base adds after it,
run together,
void (`f conflicts where a line with no newline at its end would run into the next`),
and a merge git conflicts on in no one file (the base splits a directory evenly while the PR adds to it; exit 1, no conflicted path),
though its tree is git's own,
voids (`d is in a conflict git reports as CONFLICT(directory rename unclear split)`),
and so does that split beside a text conflict in another file resolved keeping both sides (git names that file alone conflicted).
What lands judged,
not each merge: H turns `colour` red to blue and adds a note,
the base turns it blue,
then red again,
and H' merges each base commit in turn as git does,
landing red where git's merge of H with the base is blue: `--covers` voids it (`landing <H'> on m: colour is not as git merges <H> with m`),
and so does the merger against GitHub's main.
The merger fetching the PR's head and main from GitHub into `<state root>/.verify/o/r.git` (no `hooks`), merging though the lead's origin is gone, its `reference-transaction` hook never run and its refs as they were.
A PR URL with a query, a fragment holding a second PR's URL, or a trailing slash never judged, listed or merged.
The ledger read last, right before the merge, after GitHub's: a reject, or an evidence field changed to another passing file, written during GitHub's read waits (`its standing approval changed since it was judged`, `its task changed since it was judged`), unmerged.
The task's fields and history read in one `ledger show` after its board: a held= written between that board read and it waits (`its task changed since it was judged`), unmerged, and the next run lapses on it.
`cos evidence --strict` run in that last read: the lead's model changed to its reviewer's family, or its evidence file come to fail a criterion, during GitHub's read lapses (`cos evidence fails at <sha7>: cos-evidence: a: ...`), unmerged.
`cos evidence --strict` given the base tip the merger fetched: a review at H, kept against GitHub's older base commit B1 (`bases/1`) but not against main's tip B2, which turns the change back, lapses (`independent review: none at <H'>`).
`cos evidence --strict` judging the head judged: GitHub's head moved with evidence,
a `cos verify` record and review there while it reads waits (`cos evidence read another head or PR than the one judged: cos-evidence: a: head: GitHub reads <J>, not <H>`),
and the record at H rewritten for another head during GitHub's read lapses (`not verified at <H>: for another head`).
The record at H read passing right before the merge,
then,
as `cos evidence --strict` reads it,
gone or under a run at H (a background `sleep` holding the marker's `flock`): its verify line alone failing waits (`not verified at <H> yet: no record`, `... yet: running`),
never lapsing,
and once the run lets go it merges.
A lapse whose ask fails: its note written, stdout saying the human is not told yet, the thread resolving merging nothing, the next run asking (`told the human: ...`) and noting `standing-told:<seq>:`, and the run after writing nothing.
A base whose branch merges through GitHub's merge queue (`mergeQueue`) lapsing unsubmitted, `--dry-run` saying the same.
A repo that allows no squash merge (`squashMergeAllowed` false),
its default `MERGE` or `REBASE`,
lapsing unsubmitted (`the repo allows no squash merge, and cos merges by squash alone, never by a merge commit; merge it yourself`, `never by rebase`),
`--dry-run` saying the same,
and one that allows it merging with `--squash` though its default is `MERGE`.
`--dry-run` reading the review thread page the merge reads, an open thread there lapsing, noting nothing.
Review thread pages whose cursor does not advance waiting (`GitHub's review thread pages do not advance`), the page asked once, and the next PR merged in the same sweep.
Ten more pages of resolved review threads, each advancing, and an eleventh after them lapsing unsubmitted (`more review threads than cos reads; check them yourself`).
An after= that names no task waiting (`after ghost, which names no task`), `cos queue` showing it as merging; then, with a task by that name open, `whose PR has not merged`; and once it is done, merging.
An after= naming no task holding a ready PR from a merge now: `cos queue` gives it after `ghost`, and `cos decide <id> approve` refuses (`waits for ghost's PR to merge (after=)`); after=- waits as a name no task has (`after -, which names no task`).
A reject of the PR's stalled row ending its approval;
and a lapsed PR with no PR read in Restate listed by `cos queue` as a stalled row, with its URL and why;
its history unread too, it stays listed as stalled (`its history could not be read: <url>`), and so with a PR read (`its history could not be read: #1 PR 1 (...)`).
A lapse whose ask failed asked again with no PR read in Restate, and with Restate down (`cos merge-verified` exiting 1, `restate unreachable, nothing merged`), when `cos queue` lists the lapsed PR as stalled too.
A PR's decisions keyed by its URL as GitHub matches it: a stalled reject naming `O/R` ending the approval of `o/r`'s PR; a reject of PR 2 hiding its ready row, and the task's PR 3 at that same head listed.
`--covers` against a committed `merge` attribute: none, or one on a path the merge leaves alone, keeps; `f merge=union` in the fork or added by the PR, or `* binary`, voids (`f: a committed merge attribute changes git's merge; merge it yourself`), and the merger lapses on it.
`--covers` on a landing tree whose files are each as git merges them but which holds an empty subtree more voids (`its tree is not as git merges <H> with m, though every file is`), while git's own tree keeps.
`--covers` where the merge-base, H and the base each hold an empty directory and git conflicts on adjacent edits in `f`: the resolution that keeps the directory, as git's merge does, keeps, and the one that drops it voids (`its tree is not as git merges <H> with m, though every file is`).
The task's `mode` or `lead_conversation` changed while `cos evidence --strict` reads GitHub, right before the merge, waits (`its task changed since it was judged`), unmerged.
Restate reading the PR ready and GitHub,
right before the merge,
reading it UNKNOWN at the head and base judged,
with evidence failing a criterion: a lapse (`cos evidence fails at <sha7>: cos-evidence: a: fails: ...`),
not a wait,
so the next run,
the criterion fixed and GitHub ready,
merges nothing.
A lapsed approval of PR 1 whose ask failed, then a reject of PR 2 on the task: PR 1 stays in `cos queue` with why, though decided at that head before; and once the task names PR 2, the next run asks the human about PR 1's approval, naming PR 1.
Restate reading the PR open and ready and GitHub, right before the merge, reading it closed, or merged, at the same head and base: a lapse (`its PR was closed`, `its PR was merged`), so the next run, the PR reopened, merges nothing.
`--covers` on a conflicted file 200 directories down, under a recursion limit of 150 (a `sitecustomize.py` on `PYTHONPATH`), keeps: each tree over it is written again in a loop, not by recursion.
An error judging one task (a `git` first on `PATH` answering its fetched head and base with one line) waits that task alone, on one stderr line naming the error, noted as `an error in cos merge-verified (ValueError)`; the next task merges in the same sweep, and the run exits 1.
Evidence at a 6-character SHA of the head lapses (`cos evidence fails at <sha7>: cos-evidence: a: sha: evidence at <sha6>, ...`), so evidence at the whole head after it merges nothing.
A PR whose head adds an empty directory lapses (`an empty directory may not survive the squash; merge it yourself`), unmerged.
