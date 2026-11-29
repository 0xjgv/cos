New leads run in Herdr terminals with matching Rex viewer names.
Restate delivers their PR events through the registered Herdr core and checks the terminal and conversation identity before sending.
Closing a Rex viewer leaves the terminal running.
Use `cos directory` to look up a lead and `cos tell` to message it.
A chief started with `cos chief --hc` receives direct replies.
Use `cos close --drop <task>` to stop a lead before its task has a recorded PR.
Start a core on the orchestrator and each lead host, and connect remote cores to the orchestrator with `hc machine add`.
Upgrade the orchestrator before starting Herdr leads on another machine because older endpoints discard the Herdr fields.
Existing Reason subscriptions and rex-agents tasks keep their recorded delivery and lifecycle paths.
Install the same cos build on remote lead hosts so an incoming WAKE can resume a departed lead from its own ledger.
Herdr 0.1.22 checks the terminal state when it sends, but cannot check its conversation label at that instant.
If you switch conversations in the same terminal while a send waits for draft input to clear, the new conversation can receive the earlier conversation's packet.
