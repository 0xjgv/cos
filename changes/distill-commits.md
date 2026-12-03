`cos distill` commits the edits its session leaves in each listed `distill-*` worktree, with the manifest title as subject, before it pushes and opens the PR, since Claude Code refuses the session every git command after `cd` into a worktree.
On 2026-12-02 that refusal left three prepared branches uncommitted and the notice said `no changes`.
A failed commit is a line in the report naming the log and leaves the edits in the worktree; it does not fail the run.
The session's allowlist drops `git add` and `git commit` and gains `git -C <repo> show` for both repos, which the prompt now uses to read an earlier distill commit.
When it opens none of the branches the session listed, the notice reads `distill prepared N, opened 0:` with each branch's refusal.
