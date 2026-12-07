`tests/test_overlap.py`: `cos overlap` (`cos/bin/overlap.py`'s `overlaps()`, the lookup `cos start` refuses on),
run through `cos` on the real ledger over a temp state root,
against a real repo with an origin whose HEAD names `main`,
its branches and worktrees (which `main`'s commits never take in),
and local `main` run ahead of `origin/main`;
the fixture's git and `cos` run with no `GIT_*` variable from the caller but the config ones the fixture sets;
its branch with no history in common with `main` is made as `git worktree add --orphan` would, which git before 2.42 lacks.
One query names each source: a task whose brief declares a file, commits it and holds it uncommitted lists all three; a task's committed files under a directory given; a task's modified and untracked worktree files; a task whose branch only origin holds, its commits.
Another repo's task (naming the branch of this repo's `wip` worktree, which stays `other:`),
a done and a dropped task,
a task that shares nothing,
a task whose worktree field names a checkout of another repo edited there,
a task whose worktree field names a folder of the main checkout that holds an edit,
a task whose worktree field names a checkout of another branch (which prints as that branch's `other:`),
a branch with no worktree,
a worktree whose folder is gone,
a worktree git marks prunable,
its folder still there (git in it reads the main checkout's edit),
and the main checkout on `main` print nothing.
A directory a brief declares covers a file given under it, a path that exists nowhere matches as text, and neither `docsx` nor `lib2/x.py` shares with `docs` or `lib/`; no hit exits 0.
A worktree in the middle of merging `main` reports none of `main`'s files it holds as merged (one changed and one deleted),
though `git status` there lists them,
and still names the conflicted file its own branch committed and is resolving,
its own edit to a file the merge brought in,
a file the merge brought in whose exec bit it staged,
and one whose content it staged before putting `main`'s bytes back on disk.
A merge that brings in files named `"quoted.md` and `:(bad)x.md`, which git would quote or read as pathspec magic, leaves a query of an unrelated path, and one of those two names, exiting 0 with nothing on stderr.
A file in a task's worktree only touched (its mtime changed, its content not) is no uncommitted file, and the query leaves that worktree's index as it was.
A worktree on a branch no task names prints as `other:`, whether the branch has commits `main` lacks or none and an uncommitted edit, and exits 1; on a branch with no history in common with `main`, every file of its tip prints as committed.
The ledger comes from the repo, run from a folder of a worktree with no `LEDGER_DIR`, or from elsewhere with `--repo` and `LEDGER_DIR` naming another ledger, or `GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE` and `GIT_CEILING_DIRECTORIES` naming another repo;
`GIT_CONFIG_COUNT` passing config that hides untracked files leaves a task's untracked file named;
every name `git rev-parse --local-env-vars` prints is in the list of variables dropped should that probe fail.
`--brief` takes the brief's `files:` paths, read as `cos start` reads them, and leaves out the task whose brief is that file, named by a relative path, or a `.recover-<n>.md` brief written from it.
An indented fenced block under a brief's `files:` line adds nothing.
No paths,
both `--brief` and paths,
a bad path (a line each),
a brief with no `files:` line,
a missing brief,
a folder outside git,
a repo no ledger's chief works in (naming `cos overlap`, not `cos flag`),
a ledger whose board cannot be read,
and a task whose worktree of the repo git cannot read (naming the task and the folder) exit 2 with the reason.
A worktree no task names that git cannot read prints a warning naming it and is left out, while the other lines still print.
A registered worktree whose folder now holds an independent repo gives nothing: a task's silently, one no task names with a warning naming it.
On a file system that does not tell case apart, a worktree registered as `peer` in a folder made as `Peer` is still read.
In a shallow clone, a task's branch that changed only `peer.py`, whose tip holds `README.md` and shares no visible merge base with `main`, leaves a query of `README.md` exiting 0 with a warning naming the branch.
A merge the lead commits after the read saw `MERGE_HEAD` and before it reads the index against it gives what the worktree holds after it: the lead's own unstaged edit alone.
Queries leave the state root's files, every worktree's status, the refs and the worktree list as they were.
