# Rows 7 and 8, Restart/revive and Resume: whether each harness's lead can be reopened on its own conversation.
# Calls the shared helpers on scratch state (no ledger, no rex-agents record, no Rex call), then the tests that cover
# a Codex lead's resume and revive, with stubs.
source "$(dirname "$0")/env.sh"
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
banner "revive.tracked: which leads cos revive --auto watches" "python3"
python3 - "$repo/cos/bin" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import revive
for conv in ("claude-code:abc-123", "codex:abc-123", "antigravity:abc-123"):
    print(conv, "->", revive.tracked(conv))
PY
banner "revive.py: why --auto skips Codex" "grep"
grep -n 'A Codex session records' -A2 "$repo/cos/bin/revive.py"
banner "restart.py: restart-stale reads Claude Code's session registry only" "grep"
grep -n '"conv": f"claude-code' "$repo/cos/bin/restart.py"
banner "rex-agents resume: Codex reopens with codex resume <id>" "grep"
grep -n '"resume"\] if resume\|tail = \[resume\]' /Users/juan/Code/rex-agents/rex_agents/core.py
run "rex-agents resume --help (real)" /Users/juan/.local/bin/rex-agents resume --help
banner "cos start --recover: a recorded gpt-* model relaunches as codex; anything else as claude" "grep"
grep -n 'harness=claude:\$model\|harness=codex:\$model' "$repo/cos/bin/cos-start"
banner "tests: Codex resume and revive cases" "python3.13 -m unittest ..."
(cd "$repo" && python3.13 -m unittest -v \
  tests.test_revive_auto.Tracked.test_only_a_claude_session_written_since_auto_first_ran_is_tracked \
  tests.test_deliver.Deliver.test_a_lead_known_only_by_its_rex_agents_record_is_closed_claude_or_codex 2>&1 | tail -n 6)
rm -rf "$SCRATCH"
