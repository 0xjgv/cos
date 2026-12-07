`cos restart-me --fresh "<handoff>"` lets a chief leave a long conversation at a milestone: the restart pass exits it and runs `cos chief --fresh` in its pane, with its own flags, Claude config and directory, so its next conversation starts small.
The new conversation's first prompt names the old conversation, its transcript (to search with grep for an id, never to read whole) and the handoff.
It is refused, with exit 2 and nothing written, with no handoff, in a session whose `COS_ROLE` is not `chief`, and on Codex or agy; it skips the "nothing a restart reloads has changed" refusal.
The pass counts it done only once the pane's Claude Code runs the new conversation `chief.json` records; anything else after `/exit` pops you up with the line to run by hand, which carries `--fresh` and the handoff.
While another live process holds the chief's ledger, which `cos chief --fresh` refuses, the pass types nothing, leaves the chief running and pops you up naming that process.
The request file gains one key, `"fresh": true`: a restart pass from an earlier cos ignores it and resumes the old conversation with the handoff as a plain note, so update `cos serve` on the chief's machine before a chief uses `--fresh`.
`cos/agents/cos.md` tells the chief to use it after a release or a merged batch; plain `cos restart-me` stays the way to load new code, hooks or terms.
