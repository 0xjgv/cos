`cos board --delta` is a chief's wake read: it prints the header lines and needs the human in full, then only the rows that are new or changed since this conversation's last `--delta` read, then one line naming the tasks and requests no longer open and one counting those it left out.
It keeps that conversation's cursor in `<ledger>/board-cursor/<hash>.json`, its one write; a conversation's first read prints the whole board, and plain `cos board` still writes nothing.
`cos board` now heads the PRs that ended in the last 24 hours `merged or closed in the last 24h:`, not `since last look (24h):`, since the window is fixed.
A Claude Code chief gets a `PreCompact` hook: `cos claim-hook` prints instructions that keep the compaction summary to ids and the human's corrections and drop briefs, terms and listings, and end with the chief reading plain `cos board` and `ledger inbox`.
A chief running now gets the hook only after `cos restart-me` (or an exit and `cos chief`).
