# Row 9, Account: which account a lead runs on. cos start --dry-run (stubs.sh) with COS_LEAD_CONFIG and CODEX_HOME set to
# scratch paths, showing the --env each lead gets; rex-agents' own CLAUDE_CONFIG_DIR inheritance; agy's config root.
# Nothing logs in and no credential is read.
source "$(dirname "$0")/stubs.sh"
only_env() { grep -o -- '--env [A-Z_]*=[^ ]*' | grep -v -e PATH= -e LEDGER_DIR=; }
banner "Claude lead, COS_LEAD_CONFIG=<scratch>/claude-lead" "plain ... | grep --env"
COS_LEAD_CONFIG=$SCRATCH/claude-lead plain probe-claude --branch probe-claude --title "Probe Claude" 2>&1 | only_env
banner "Codex lead, COS_LEAD_CONFIG and CODEX_HOME=<scratch>/codex-lead" "plain ... --harness codex:... | grep --env"
COS_LEAD_CONFIG=$SCRATCH/claude-lead CODEX_HOME=$SCRATCH/codex-lead plain probe-codex --branch probe-codex --title "Probe Codex" \
  --harness codex:gpt-6.2-sol:high --why probe 2>&1 | only_env
banner "Codex lead, no CODEX_HOME" "plain ... --harness codex:... | grep --env"
plain probe-codex2 --branch probe-codex2 --title "Probe Codex" --harness codex:gpt-6.2-sol:high --why probe 2>&1 | only_env
banner "cos start's account lines" "grep -n 'COS_LEAD_CONFIG\|CODEX_HOME' cos/bin/cos-start"
grep -n 'COS_LEAD_CONFIG\|CODEX_HOME' "$repo/cos/bin/cos-start"
banner "rex-agents: a Claude worker inherits the driver's CLAUDE_CONFIG_DIR; Codex gets only what --env names" "grep"
grep -n 'CLAUDE_CONFIG_DIR' /Users/juan/Code/rex-agents/rex_agents/core.py
banner "agy: account and config root (help only; no usage call)" "agy --help | grep -i -e project -e remote; ls ~/.gemini (names only)"
agy --help 2>&1 | grep -i -e 'project' -e 'remote-agent' -e 'usage'
ls "$real_home/.gemini" 2>&1
banner "cos: any agy account variable?" "grep -rn GEMINI cos/"
grep -rn 'GEMINI_\|ANTIGRAVITY_HOME\|antigravity-cli' "$repo/cos" --include='*.py' --include='cos-*' | head
rm -rf "$SCRATCH"
