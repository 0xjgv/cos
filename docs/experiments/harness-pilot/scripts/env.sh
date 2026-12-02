# Sourced by every pilot script: a caller with no agent identity, no chief, and only scratch state.
S=/private/tmp/claude-503/-Users-juan-Code-cos--worktrees-feat-harness-pick/33c181cb-fc2f-4b65-8a8b-b756766c5d9f/scratchpad/pilot
OUT=/Users/juan/Code/cos/.worktrees/feat/harness-pick/docs/experiments/harness-pilot
unset CLAUDECODE CLAUDE_PID CLAUDE_EFFORT CLAUDE_CODE_ENTRYPOINT CLAUDE_CODE_EXECPATH CLAUDE_CODE_SESSION_ID \
  CLAUDE_CODE_BRIDGE_SESSION_ID CLAUDE_CODE_SESSION_ATTENDED CLAUDE_CODE_MESSAGING_SOCKET CLAUDE_CODE_MESSAGING_TOKEN \
  CLAUDE_CODE_CHILD_SESSION CLAUDE_CODE_CHILD_NOTES_DIR CODEX_THREAD_ID ANTIGRAVITY_CONVERSATION_ID \
  REASON_NETWORK_AGENT REASON_NETWORK_SESSION REX_AGENTS_RECORD REX_BLOCK \
  COS_ROLE COS_PROFILE COS_DEFAULT_PROFILE COS_QUEUE_MAX
export LEDGER_DIR=$S/state/cos-harness-pilot LEDGER_AS=driver
export COS_STATE=$S/state COS_RESTATE_INGRESS=http://127.0.0.1:9 COS_RESTATE_ADMIN=http://127.0.0.1:9
export REASON_NETWORK=$S/no-reason-network
export PATH=$S/bin:$PATH
