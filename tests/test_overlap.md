`tests/test_overlap.py`: `cos overlap` (`cos/bin/overlap.py`'s `overlaps()`, the lookup `cos start` refuses on),
run through `cos` on the real ledger over a temp state root,
against a real repo with an origin whose HEAD names `main`,
its branches and worktrees,
and local `main` run ahead of `origin/main`;
the fixture's own git runs with no `GIT_DIR`, `GIT_WORK_TREE` or `GIT_INDEX_FILE` from the caller.
One query names each source: a task whose brief declares a file, commits it and holds it uncommitted lists all three; a task's committed files under a directory given; a task's modified and untracked worktree files; a task whose branch only origin holds, its commits.
Another repo's task (naming the branch of this repo's `wip` worktree, which stays `other:`),
a done and a dropped task,
a task that shares nothing,
a task whose worktree field names a checkout of another repo edited there,
a branch with no worktree,
a worktree whose folder is gone,
and the main checkout on `main` print nothing.
A directory a brief declares covers a file given under it, a path that exists nowhere matches as text, and neither `docsx` nor `lib2/x.py` shares with `docs` or `lib/`; no hit exits 0.
A worktree in the middle of merging `main` reports none of `main`'s files it holds as merged, though `git status` there lists them, and still names the conflicted file its own branch committed and is resolving, and its own edit to a file the merge brought in.
A worktree on a branch no task names prints as `other:`, whether the branch has commits `main` lacks or none and an uncommitted edit, and exits 1.
The ledger comes from the repo, run from a folder of a worktree with no `LEDGER_DIR` or from elsewhere with `--repo` and `LEDGER_DIR` naming another ledger.
`--brief` takes the brief's `files:` paths, read as `cos start` reads them, and leaves out the task whose brief is that file, named by a relative path, or a `.recover-<n>.md` brief written from it.
No paths,
both `--brief` and paths,
a bad path (a line each),
a brief with no `files:` line,
a missing brief,
a folder outside git,
a repo no ledger's chief works in (naming `cos overlap`, not `cos flag`),
a ledger whose board cannot be read,
and a task whose worktree git cannot read (naming the task and the folder) exit 2 with the reason.
Queries leave the state root's files, every worktree's status, the refs and the worktree list as they were.
