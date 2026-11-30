New leads run in Herdr terminals (`hc`, tested with 0.1.22), each with a Rex viewer of the same name; `COS_RUNNER=rex-agents` starts one with rex-agents instead.
Herdr launches a lead, reports whether it is live, shows it and resumes it.
It carries no message: every WAKE and every lead report still goes over Reason Network, and nothing in cos types into a terminal.
A Herdr session's subscription records its core, terminal and launch beside its machine's Reason person, and the host on that machine checks the terminal on its own core before it sends the packet over Reason or resumes a gone lead there.
Closing a Rex viewer leaves the terminal running.
Use `cos close --drop <task>` to stop a lead before its task has a recorded PR.
Upgrade the orchestrator first: an older endpoint discards the Herdr fields, and `cos watch` in a Herdr terminal then exits 1 and says so.
A host older than this release still answers a Herdr request, by Reason alone: it ignores the Herdr fields and sends the packet to the conversation's live Reason session.
It resumes a gone Claude Code lead with `claude --resume` in the Rex session `cos-sessions`, not in Herdr, and fails a gone Codex lead.
Install this build on each machine that runs leads, so a gone lead resumes in a Herdr terminal from its own ledger.
Subscriptions and rex-agents tasks from before this release keep their delivery and lifecycle paths.
