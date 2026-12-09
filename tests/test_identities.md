`tests/test_identities.py`: the harness table in `cos/bin/identities.py`.
Each harness (`claude-code`, `codex`, `antigravity`) names a conversation `<kind>:<id>`, and other kinds or ids with a space or colon do not parse;
the calling conversation is Codex's thread, else Claude Code's session, else Antigravity's conversation, else empty;
acting as an `antigravity` conversation sets `ANTIGRAVITY_CONVERSATION_ID` and Reason's `REASON_NETWORK_AGENT` and `REASON_NETWORK_SESSION`, and drops every other harness's id and `CLAUDECODE`;
acting as Claude Code or Codex drops an inherited Antigravity identity;
and `identities.py env <owner>` prints the arguments `env` takes to act as that owner (exit 2 for a malformed one), as `cos start` uses them.
`Worker`: `task_worker` gives the conversation,
profile and permission mode rex-agents records for a task's worker when the worker was launched with `LEDGER_AS` the task and `LEDGER_DIR` its ledger's folder,
spelled as the caller spells it or through a link,
and,
on a disk that folds case (skipped elsewhere),
in another case;
none for a record launched for another ledger, another task, another directory or a ledger that is gone, and `same` calls a folder that is gone no folder.
The record's `cwd` still matches the task's `worktree` by its resolved spelling alone, which no case here varies.
