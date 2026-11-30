New leads run in Herdr terminals (`hc`, tested with 0.1.22), each with a Rex viewer of the same name; `COS_RUNNER=rex-agents` starts one with rex-agents instead.
Herdr launches a lead, reports whether it is live, shows it and resumes it.
It carries no message: every WAKE and every lead report still goes over Reason Network, and nothing in cos types into a terminal.
A Herdr session's subscription records its core, terminal and launch beside its machine's Reason person, and the host on that machine checks the terminal on its own core before it sends the packet over Reason or resumes a gone lead there.
Closing a Rex viewer leaves the terminal running.
`cos install-launchd` now installs `com.0xjgv.herdr-core`, which runs each machine's Herdr core in the foreground (`hc serve`) at the socket cos connects to, with the installing shell's `PATH` and none of its other variables.
No cos command starts a core, so `cos start` fails until that job runs one, with a line that names `cos install-launchd`.
Run `cos install-launchd` on every machine after the update; on a machine with no screen login it prints the commands an admin runs once.
Stop a core that an `hc` command started earlier (`hc server stop`, once its terminals are closed), because it holds the socket the job serves.
`cos install-launchd` exits 1 on a machine with no `hc` on PATH, and so does the refresh every `cos update` runs.
Use `cos close --drop <task>` to stop a lead before its task has a recorded PR.
Upgrade the orchestrator first: an older endpoint discards the Herdr fields, and `cos watch` in a Herdr terminal then exits 1 and says so.
A host older than this release still answers a Herdr request, by Reason alone: it ignores the Herdr fields and sends the packet to the conversation's live Reason session.
It resumes a gone Claude Code lead with `claude --resume` in the Rex session `cos-sessions`, not in Herdr, and fails a gone Codex lead.
Install this build on each machine that runs leads, so a gone lead resumes in a Herdr terminal from its own ledger.
Subscriptions and rex-agents tasks from before this release keep their delivery and lifecycle paths.
Before reverting to a release without Herdr, close every Herdr lead with this build: an older cos reads only rex-agents panes, so it shows a Herdr lead as gone and can neither resume nor stop its terminal.
`cos board --all` shows each Herdr lead as a row of its ledger, with `worker=gone (no Herdr terminal)` once its terminal has ended.
To list a ledger's, run `LEDGER_DIR=<ledger> ledger board --json | jq -r '.tasks[] | select(.fields.runner == "hc") | .id'`.
Close each on the machine that runs it: `cos close <task>` once its PR has merged or closed, `cos close --drop <task>` when it has no PR.
Then remove the core's job, which an older cos does not know.
With a screen login, run `launchctl bootout gui/$(id -u)/com.0xjgv.herdr-core` and delete `~/Library/LaunchAgents/com.0xjgv.herdr-core.plist`.
Without one, as an admin, run `sudo launchctl bootout system/com.0xjgv.herdr-core` and `sudo rm /Library/LaunchDaemons/com.0xjgv.herdr-core.plist`.
To stop starting Herdr leads without a revert, set `COS_RUNNER=rex-agents`.
