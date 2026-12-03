`tests/test_standing.py`: `cos merge-verified` (`cos/bin/standing.py`) on real git repos (a bare origin whose PR heads live at `refs/pull/<n>/head` as on GitHub, a clone that moves main, and each task's worktree),
a real ledger,
a stub admin `/query` holding each PR's `last`,
stub `gh` (its GraphQL read of a PR, the merge's recheck, from `live/<n>`),
`rex-agents` and `reason-network`,
and `tests/fixtures/bin/ps` first on `PATH`.
A standing approval at head H merging at a later head H' that only merges main (`--match-head-commit H'`, the say `standing-merged:<seq>:`, the lead's and the human's notices naming both heads and the method, nothing more on the next run);
a merge whose resolution stays in the conflicted paths merging and naming each with its lines changed from the PR's side;
an evil merge (a path with no conflict changed) lapsing, and one that moves a submodule with no conflict lapsing with `diff.ignoreSubmodules=all` in the lead's config;
a merge of anything but the base lapsing: of a merge commit never in main whose own conflict resolution stays in its conflicted path, or the PR merged into main's tip (its first parent main's);
a commit of the lead's own lapsing, even inside a series of merges of main;
the task naming another PR than the one approved, or Restate's read another base, lapsing;
in one sweep, a merge that also changes a path that differs from the one that conflicts only by a CR lapsing, and a merge that resolves a conflict in a path that is not UTF-8 merging and naming it, both made with plumbing (paths compared as bytes);
a lapse noting `standing-lapsed:<seq>:` on the task, then asking the human once under `standing-lapsed:<seq>`, and leaving no live approval, a new standing approval at the new head live again;
a lapse whose ask fails still ending the approval, with one stderr line;
the human's reject of another of the task's items leaving the approval live, a later reject of the approved item ending it, a standing approval after it live;
evidence not yet at H' waiting and failing there lapsing;
a check log not yet written at H' waiting, a failed one lapsing, a passing one merging;
a task with no check field lapsing, and a check log holding bytes that are not UTF-8 read to its footer, the next task judged too;
open review threads, changes requested, a closed PR and the chief's held= at H' lapsing;
CONFLICTING, UNKNOWN, checks pending and a stale read waiting;
a head past the last read waiting, and a failed fetch waiting with one stderr line;
the PR's head and base fetched into `refs/cos/verify/<n>/`, the lead's `FETCH_HEAD` and `origin/main` left as they were;
a merge waiting, with one stderr line and nothing merged, when held= or a reject is written while `cos evidence` reads, or GitHub reads another head, then merging once GitHub reads it as judged;
that GitHub read lapsing the approval on another base, an open thread or changes requested;
a PR with no checks that Restate reads ready (its `no_checks_since` past the grace) merging, GitHub read with none too;
an after= PR waiting until its first PR reads merged, then merging;
`--auto` printing only what it did, a failed merge waiting with nothing recorded;
a `standing` field set by `ledger set` and a plain approve approving nothing;
a refusal with an agent marker (`LEDGER_AS`, `CLAUDECODE`, `COS_ROLE`) or with restate-server unreachable, nothing merged;
and a refusal with no terminal, bare or `--dry-run`, or with `claude` above it, `--auto` too, while `--auto` with no terminal (as `cos serve` runs it) runs.
