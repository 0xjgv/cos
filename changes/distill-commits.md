`cos distill` commits the edits its session leaves in each listed `distill-*` worktree, with the manifest title as subject, before it pushes and opens the PR, since Claude Code refuses the session every git command after `cd` into a worktree.
On 2026-12-02 that refusal left three prepared branches uncommitted and the notice said `no changes`.
It refuses a branch holding a path with a part named like a secret (`.env*`, `*.pem`, `*.key`, `id_*`, `*credentials*`, `*secret*`, `.npmrc`, `.netrc`) or a file over 1 MB, and commits and pushes nothing of it.
A failed commit, like a failed push, fails the run and keeps the cursor, and its notice names each branch and why.
The session's allowlist drops `git add` and `git commit` and gains `git -C <repo> show` for both repos, which the prompt now uses to read an earlier distill commit.
When it opens none of the branches the session listed, the notice reads `distill prepared N, opened 0:` with each branch's refusal, and edits left in one of the day's `distill-*` worktrees that the session never listed count as prepared.
