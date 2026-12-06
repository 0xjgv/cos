# Rows 7 and 8, Restart/revive and Resume: whether each harness's lead can be reopened on its own conversation.
# Calls the shared helpers on scratch state (no ledger, no rex-agents record, no Rex call), then the tests that cover
# a lead's hand-run revive and PR-wake resume, with stubs. A failed check exits the probe non-zero.
source "$(dirname "$0")/env.sh"
set -o pipefail
rc=0
banner "identities.record_conversation: the rex-agents record kinds cos reads" "python3"
python3 - "$repo/cos/bin" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import identities
for kind in ("claude", "codex", "antigravity", "agy"):
    print(kind, "->", identities.record_conversation({"kind": kind, "id": "abc-123"}))
PY
banner "deliver.resume: a gone session with no rex-agents record, per harness (scratch state root)" "python3"
python3 - "$repo/cos/bin" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import deliver
for conv in ("codex:abc-123", "antigravity:abc-123"):
    print(conv, "->", deliver.resume(conv, "/tmp", "probe packet"))
PY
banner "cos revive: run by hand only; nothing revives a lead on a timer" "cos revive --auto"
out=$(cos revive --auto 2>&1); code=$?
printf '%s\n[exit %s]\n' "$out" "$code"
[ "$code" = 2 ] && [ "$out" = "usage: cos revive [--all] [--dry-run]" ] || { echo "FAIL: cos revive --auto was not refused"; rc=1; }
banner "restart.py: restart-stale reads Claude Code's session registry only" "grep"
grep -n '"conv": f"claude-code' "$repo/cos/bin/restart.py"
banner "rex-agents resume: Codex reopens with codex resume <id>" "grep"
grep -n '"resume"\] if resume\|tail = \[resume\]' /Users/juan/Code/rex-agents/rex_agents/core.py
run "rex-agents resume --help (real)" /Users/juan/.local/bin/rex-agents resume --help
banner "cos start --recover: a recorded gpt-* model relaunches as codex; anything else as claude" "grep"
grep -n 'harness=claude:\$model\|harness=codex:\$model' "$repo/cos/bin/cos-start"
banner "tests: hand-run revive and PR-wake resume, Claude Code and Codex" "python3.13 -m unittest ..."
(cd "$repo" && python3.13 -m unittest -v \
  tests.test_revive.ByHand.test_a_lead_that_last_ran_before_the_boot_is_told_the_machine_restarted \
  tests.test_deliver.Deliver.test_a_gone_lead_resumes_with_rex_agents_as_its_owner \
  tests.test_deliver.Deliver.test_a_lead_known_only_by_its_rex_agents_record_is_closed_claude_or_codex 2>&1 | tail -n 6) || rc=1
rm -rf "$SCRATCH"
exit "$rc"
