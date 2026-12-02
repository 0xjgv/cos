# Row 5, Reason DONE/FAILED/QUESTION: whether each harness's session gets the reason-network MCP server (send_message)
# from the user's own config, which a lead inherits (cos start passes no MCP config). Read-only listings: nothing is
# sent. The agy live run in agy_print.sh shows Reason registering that session; see agy-print.txt.
source "$(dirname "$0")/env.sh"
cd "$SCRATCH" || exit 1
run "claude mcp list" timeout 60 claude mcp list
run "codex mcp list" timeout 60 codex mcp list
run "agy mcp list" timeout 60 agy mcp list
banner "the lead terms' Reason duty" "grep -n send_message cos/agents/lead.md"
grep -n 'send_message' "$repo/cos/agents/lead.md"
banner "the harness prefaces on Reason tools" "grep -n -i reason cos/agents/harness/*.md"
grep -n -i 'reason' "$repo"/cos/agents/harness/*.md
banner "rex-agents: the ask_user tool name per harness" "grep -n ASK_USER rex_agents/core.py"
grep -n '^ASK_USER' /Users/juan/Code/rex-agents/rex_agents/core.py
rm -rf "$SCRATCH"
