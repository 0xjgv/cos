When a lead's PR merges or closes,
cos closes the lead itself: an ack delay (`COS_ACK_MIN`, 15 minutes) after the lead was told (its end notice delivered, or its session gone),
`PR.report`'s delayed `Owner.reap` asks the `cos-actions` host on the lead's machine to run `cos close` on the open ledger task whose `pr` is that PR and whose lead is that session,
so its pane,
processes and worktree go and the task reads `done` (`dropped` for a closed PR) with no chief live.
A `cos watch` session leads no task and closes nothing, and a task a chief already closed is left alone; one its lead set done or dropped with its worktree still there goes to the driver, and the lead's terms now forbid setting that state.
A lead that missed its end notice (a failed send, or gone then and back by the close), or whose rex-agents worker is not that session on this task, is not closed: its driver gets the item instead.
A lead that got no end notice and so no reap (a PR that ended before this build, a lead subscribed only to a branch whose PR no read saw open, a machine that never answered the notice) is the chief's: `cos board` keeps showing its task `next: close`.
A Codex lead subscribes with `cos watch <PR url>`, as its terms now say, since the push hook sees Claude Code sessions only.
A refused close (a dirty worktree, say) leaves the task and asks its driver once per end, `--key auto-close:<task>:<end>`, naming why.
A close the machine cannot answer goes again an ack delay later, three times in all, then pops up the human.
The chief's prompt runs `cos close` by hand only after such a refusal; the lead's prompt says cos closes it 15 minutes after its end notice.
The close request is new to the deliver protocol: a host on an earlier build answers it `failed` (bad request, no `cwd`) and closes nothing, which pops up the human, so update each machine after the orchestrator, as before.
