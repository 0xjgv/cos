When a lead's PR merges or closes, cos closes the lead as soon as its turn is over, where it used to wait 15 minutes after the end notice.
Right after the notice, the lead's machine reads the lead's pane as `cos board` does: idle, waiting on a prompt or errored, or a lead that was gone at its notice and still is, closes at once.
Any other pane (working, hung, a state `cos board` does not know, or one that cannot be read), or a lead in no worker pane, in more than one, or whose recorded pane is not its worker's, answers `busy`, and the orchestrator asks again every 60 seconds;
15 minutes (`COS_ACK_MIN`) after the notice the close runs whatever the pane reads, as before.
A `busy` answer uses up none of a close's three tries.
A machine still on the previous release refuses the early request (`close_idle`) as a bad request, so its leads close 15 minutes after the notice, as before, until it runs this build.
A merge you approve in `cos queue`, `cos decide` or the asker is read at once, so its end notice and the close need not wait up to 5½ minutes for the poller's next read.
That read comes on every exit after a successful merge, after the decision is recorded (or its record failed) and any delivery of its reason to the lead was attempted; when that read or Restate fails, the merge stands and the poller reads the PR as before.
`cos close` still refuses a dirty worktree and files an item for the chief.
