`tests/test_overlap.py`: `cos overlap` (`cos/bin/overlap.py`'s `overlaps()`, the lookup `cos start` refuses on),
run through `cos` on the real ledger over a temp state root,
against a real repo with an origin whose HEAD names `main`,
its branches and worktrees,
and local `main` run ahead of `origin/main`.
One query names each source: a task whose brief declares a file, commits it and holds it uncommitted lists all three; a task's committed files under a directory given; a task's modified and untracked worktree files.
Another repo's task, a done and a dropped task, a task that shares nothing, an unmerged branch with no worktree, a worktree no task names on a branch `main` holds, with an uncommitted file, and the main checkout on `main` print nothing.
A directory a brief declares covers a file given under it, a path that exists nowhere matches as text, and neither `docsx` nor `lib2/x.py` shares with `docs` or `lib/`; no hit exits 0.
A worktree in the middle of merging `main`, with a clean file and a conflict, reports neither of `main`'s files as uncommitted, though `git status` there lists them, and still names the conflicted file its own branch committed.
A worktree on an unmerged branch no task names prints as `other:`, and alone exits 0.
The ledger comes from the repo, run from a folder of a worktree with no `LEDGER_DIR` or from elsewhere with `--repo` and `LEDGER_DIR` naming another ledger.
`--brief` takes the brief's `files:` paths, read as `cos start` reads them, and leaves out the task whose brief is that file, named by a relative path.
No paths, both `--brief` and paths, a bad path (a line each), a brief with no `files:` line, a missing brief, a folder outside git, a repo no ledger's chief works in (naming `cos overlap`, not `cos flag`) and a ledger whose board cannot be read exit 2 with the reason.
Queries leave the state root's files, every worktree's status, the refs and the worktree list as they were.
