`tests/test_covers.py`: `cos/bin/covers.py`, the rule `cos evidence` takes an independent review at an earlier head by, on real git repos (a bare origin whose PR head lives at `refs/pull/1/head` as on GitHub, a clone that moves main, and task a's worktree).
`covers.py <H> <H'>` from a lead's shell (agent markers, no terminal, restate-server unreachable, no ledger),
in the repo it runs in: `keep:` and exit 0 for H itself,
a clean merge of main (H as 7 characters, H' as `HEAD`, the base as a ref or an oid) and a merge that resolves a conflict beside the PR's change keeping both;
`void:` and exit 1 for the evil merge,
a merge that rewrites the PR's change to resolve a conflict,
a commit of the lead's own (also once the PR merged into main, and one a replace ref in the lead's repo dresses as a clean merge of main),
a merge that moves the line the PR inserts past the base's (`landing <H'> on m2: f is not as git merges <H> with m2`) and an H the repo does not hold;
exit 2 and one stderr line for a base or head git cannot read, no repo, or one argument.
`covers.py` on commits made with plumbing in main's repo, `--base` the base's commit: a merge of the base keeps the approval only as git's merge of H with it.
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
landing red where git's merge of H with the base is blue: `covers.py` voids it (`landing <H'> on m: colour is not as git merges <H> with m`).
`covers.py` against a committed `merge` attribute: none, or one on a path the merge leaves alone, keeps; `f merge=union` in the fork or added by the PR, or `* binary`, voids (`f: a committed merge attribute changes git's merge; merge it yourself`).
`covers.py` on a landing tree whose files are each as git merges them but which holds an empty subtree more voids (`its tree is not as git merges <H> with m, though every file is`), while git's own tree keeps.
`covers.py` where the merge-base, H and the base each hold an empty directory and git conflicts on adjacent edits in `f`: the resolution that keeps the directory, as git's merge does, keeps, and the one that drops it voids (`its tree is not as git merges <H> with m, though every file is`).
`covers.py` on a conflicted file 200 directories down, under a recursion limit of 150 (a `sitecustomize.py` on `PYTHONPATH`), keeps: each tree over it is written again in a loop, not by recursion.
In the lead's worktree,
against `origin/HEAD`: a `* merge=union` line in the lead's `.git/info/attributes`,
or one naming a merge driver of the lead's config,
leaves a conflict on the PR's own line a conflict,
so a merge that keeps both lines or the PR's alone voids (`a.txt conflicts where both sides change the same lines`);
a system attributes file that picks the union driver leaves that conflict a conflict too: git reads that file at a path fixed when it was built (`git var GIT_ATTR_SYSTEM`), which no test can write, so a `git` first on `PATH` reads a stand-in unless `GIT_ATTR_NOSYSTEM` is 1, as git does;
a merge of anything but the base voids (`merge <H'> merges something other than origin/HEAD`): of a merge commit never in main whose own conflict resolution stays in its conflicted path, or the PR merged into main's tip (its first parent main's);
and a merge that moves a submodule with no conflict voids with `diff.ignoreSubmodules=all` in the lead's config (`sub is not as git merges <H> with origin/HEAD`).
Paths compared as bytes, on plumbed commits: a merge that also changes a path that differs from the PR's only by a CR voids, naming it as git quotes it (`"p\r" is not as git merges <H> with m`), and a merge of the base into a PR whose change is to a path that is not UTF-8 keeps.
