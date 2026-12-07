When a lead's PR merges or closes,
its end notice goes as `reason-network send --fyi`,
which starts no model turn,
and the lead sends the chief nothing: `cos/agents/lead.md` no longer asks for `DONE: PR <url> merged` (or `closed`),
and the chief learns the PR ended from `cos board --delta` at its next wake.
The `Owner` puts `fyi: <the PR>` on each end notice's deliver request, and the host adds `--fyi` only when the session leads an open task on that PR there, found as its close request finds it; a `cos watch` session and every other subscriber still get a waking send.
Auto-close is unchanged: an FYI that Reason accepted is a delivered notice, so `cos close` runs 15 minutes later as before.
A lead that is mid-turn when its PR ends keeps working until that close, and `cos close` still refuses a dirty worktree and files an item for the chief.
A host from the previous release ignores `fyi` and sends every end notice as a waking message, as before.
