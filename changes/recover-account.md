`cos start --recover <lead> --account <name>|default` moves a lead to another Claude account,
for a lead whose account hit its usage cap: it relaunches the lead there as a new conversation from its brief,
ledger and worktree,
never a resume,
since Claude Code stamps a conversation with the account that started it.
A clean exit of the old conversation is no refusal for a move, and the task records the new `account=` only once the relaunch is launched, so a failed launch keeps the old one and a rerun is safe.
An `--account` naming the task's own folder, by its name or through a link, is a plain `--recover`; an unknown account and a live worker are refused before any change, the live worker naming `rex-agents cleanup --name <lead>`, and so is a Codex lead whose profile resolves.
The chief's brief rule now closes a capped lead's pane and relaunches it on an account with quota left, waiting for the reset only when none has.
