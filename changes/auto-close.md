When a lead's PR merges or closes,
cos closes the lead itself: an ack delay (`COS_ACK_MIN`, 15 minutes) after the lead was told (its end notice delivered, or its session gone),
`PR.report`'s delayed `Owner.reap` asks the `cos-actions` host on the lead's machine to run `cos close` on the open ledger task whose `pr` is that PR and whose lead is that session,
so its pane,
processes and worktree go and the task reads `done` (`dropped` for a closed PR) with no chief live.
A `cos watch` session leads no task and closes nothing, and a task a chief already closed is left alone.
A refused close (a dirty worktree, say) leaves the task and asks its driver once, `--key auto-close:<task>`, naming why.
The chief's prompt runs `cos close` by hand only after such a refusal; the lead's prompt says cos closes it 15 minutes after its end notice.
The close request is new to the deliver protocol: a host on an earlier build answers it `failed` (bad request, no `cwd`) and closes nothing, so update each machine after the orchestrator, as before.
