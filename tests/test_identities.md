`tests/test_identities.py`: the harness table in `cos/bin/identities.py`.
Each harness (`claude-code`, `codex`, `antigravity`) names a conversation `<kind>:<id>`, and other kinds or ids with a space or colon do not parse;
the calling conversation is Codex's thread, else Claude Code's session, else Antigravity's conversation, else empty;
acting as an `antigravity` conversation sets `ANTIGRAVITY_CONVERSATION_ID` and Reason's `REASON_NETWORK_AGENT` and `REASON_NETWORK_SESSION`, and drops every other harness's id and `CLAUDECODE`;
acting as Claude Code or Codex drops an inherited Antigravity identity;
and `identities.py env <owner>` prints the arguments `env` takes to act as that owner (exit 2 for a malformed one), as `cos start` and `cos close` use them.
