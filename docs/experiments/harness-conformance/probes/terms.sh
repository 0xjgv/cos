# Row 2, Terms delivery: how the lead terms reach each harness's system or developer prompt. The contract's terms
# cases (stub CLIs), the lines in cos start and rex-agents that pick the form, and pointers to the two live runs
# (codex-exec.txt: developer_instructions canary; agy-print.txt: custom-agent canary).
here=$(cd "$(dirname "$0")" && pwd -P)
repo=$(cd "$here/../../../.." && pwd -P)
cd "$repo" || exit 1
export LEDGER_AS=leaked-ledger-as LEDGER_DIR=/nonexistent/leaked-ledger-dir COS_ROLE=leaked-cos-role BUMP=leaked-bump
export COS_RESTATE_INGRESS=http://127.0.0.1:9 COS_RESTATE_ADMIN=http://127.0.0.1:9
export REASON_NETWORK=/nonexistent/leaked-reason-network
t=tests.test_harness_contract.Contract
printf '===== harness contract, terms cases (chief launches; each a subTest per harness)\n'
python3.13 -m unittest -v $t.test_a_chief_gets_its_terms_and_preface_in_its_harness_form \
  $t.test_the_terms_name_no_harness_tool_and_each_harness_has_its_preface 2>&1
printf '[exit %s]\n' "$?"
printf '\n===== cos start: the lead preface is Claude Code unless the kind is codex\n'
grep -n 'preface' cos/bin/cos-start
printf '\n===== rex-agents: --append-system-prompt-file becomes --append-system-prompt= (Claude) or developer_instructions (Codex)\n'
grep -n 'append_system_prompt' /Users/juan/Code/rex-agents/rex_agents/core.py
printf '\n===== cos chief: an agy chief gets its terms as a custom agent (--add-dir, --agent)\n'
grep -n 'AGY_AGENT\b\|def agy_folder\|--agent' cos/chief.py | head
printf '\n===== live canaries\n'
grep -h 'MARMALADE-17$' docs/experiments/harness-conformance/codex-exec.txt | head -n 1 | sed 's/^/codex-exec.txt: /'
grep -o '"response":"[^"]*"' docs/experiments/harness-conformance/agy-print.txt | sed 's/^/agy-print.txt: /'
