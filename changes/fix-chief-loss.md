A dead chief no longer strands its leads.
A lead now sends its DONE, FAILED and QUESTION with `cos tell "<message>"`, which files the inbox item and rings the ledger's live chief at its current Reason address, so a chief that came back under a new address still hears it.
`cos tell`, `cos flag` and `cos decide`'s answer to a task-less ask no longer count a send Reason only queued, for a chief gone offline, as reaching it.
`cos chief` resumes the last chief's conversation, on the Claude account it ran on, once it has exited, after a clean `/exit` as after a crash, a kill or a closed pane, and `cos chief --fresh` starts a new one; an agy chief still starts anew.
`cos revive --auto` reopens a dead Claude Code chief in a new Rex session once a lead wrote to it after it died, with revive's backoff, 3 tries an hour and one pop-up, behind `cos machine --write --auto-chief-revive on|off` (on by default); it never joins a chief that came back.
The line `cos failover` types for a chief now carries its first prompt in `COS_CHIEF_PROMPT`, which `chief.json` never records, so no later reopen replays it.
Leads launched before this update keep the old terms until their next start.
A chief on the default account records no Claude config in `chief.json`,
and its reopen lines set no `CLAUDE_CONFIG_DIR`,
even from a record that holds `~/.claude`: Claude Code given `CLAUDE_CONFIG_DIR=~/.claude` keeps its state in `~/.claude/.claude.json` and loses the user's MCP servers,
Reason among them.
