# Row 6, cos evidence's brief check: which transcript formats `cos audit --agent-after` (cos/bin/audit.py) reads.
# Runs it on a synthetic Claude Code transcript with an Agent call, a real Codex rollout that holds a spawn_agent call,
# and the agy transcript of the agy_print.sh run, all read-only. Then the lookup by conversation (actions.transcript)
# for each harness's id, and tests/cos-evidence.sh, whose cases include a Codex lead's "unverified" line.
source "$(dirname "$0")/env.sh"
codex_rollout=${CODEX_ROLLOUT:-$HOME/.codex/sessions/2026/12/02/rollout-2026-12-02T11-54-23-01a23664-28d9-7433-a660-e8051accfcea.jsonl}
agy_transcript=${AGY_TRANSCRIPT:-$HOME/.gemini/antigravity-cli/brain/292ccf1c-5a39-48fe-96bc-1c0b3de1cc23/.system_generated/logs/transcript_full.jsonl}
claude=$SCRATCH/claude.jsonl
cat >"$claude" <<'JSONL'
{"type":"assistant","timestamp":"2026-12-02T11:00:00Z","message":{"content":[{"type":"tool_use","id":"t1","name":"Agent","input":{"subagent_type":"general-purpose","prompt":"brief check"}}]}}
JSONL
run "audit --agent-after 0, Claude Code transcript (synthetic)" python3 "$repo/cos/bin/audit.py" --agent-after 0 "$claude"
run "audit --agent-after 0, Codex rollout (real, read-only)" python3 "$repo/cos/bin/audit.py" --agent-after 0 "$codex_rollout"
run "audit --agent-after 0, agy transcript_full.jsonl (real, read-only)" python3 "$repo/cos/bin/audit.py" --agent-after 0 "$agy_transcript"
banner "what the Codex rollout holds for a subagent: spawn_agent function_call records (argument keys only)" "python3"
python3 - "$codex_rollout" <<'PY'
import json, sys
for line in open(sys.argv[1]):
    d = json.loads(line)
    p = d.get("payload") or {}
    if d.get("type") == "session_meta":
        print("session_meta id", p.get("id"))
    if p.get("type") == "function_call" and p.get("name") == "spawn_agent":
        a = json.loads(p.get("arguments") or "{}")
        print(d.get("timestamp"), "response_item function_call spawn_agent, argument keys", sorted(a),
              "agent_type", a.get("agent_type"), "fork_turns", a.get("fork_turns"))
PY
banner "what the agy transcript holds: step types, tool call names" "python3"
python3 - "$agy_transcript" <<'PY'
import json, sys
for line in open(sys.argv[1]):
    d = json.loads(line)
    print(d.get("step_index"), d.get("created_at"), d.get("source"), d.get("type"),
          [c.get("name") for c in d.get("tool_calls") or []])
PY
banner "actions.transcript(conv): the lookup cos evidence uses, per harness (Claude Code: the probing session's own id)" "python3"
python3 - "$repo/cos/bin" "${CLAUDE_CODE_SESSION_ID:-00000000-0000-0000-0000-000000000000}" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import actions
for conv in ("claude-code:" + sys.argv[2], "codex:01a23664-28d9-7433-a660-e8051accfcea",
             "antigravity:292ccf1c-5a39-48fe-96bc-1c0b3de1cc23"):
    print(conv, "->", actions.transcript(conv), "| CONV pattern:", actions.CONV.pattern)
PY
banner "tests/cos-evidence.sh" "bash tests/cos-evidence.sh"
(cd "$repo" && bash tests/cos-evidence.sh >"$SCRATCH/ev.out" 2>&1; echo "[exit $?]" >>"$SCRATCH/ev.out")
cat "$SCRATCH/ev.out"
banner "the Codex case in tests/cos-evidence.sh" "grep -n -i codex tests/cos-evidence.sh"
grep -n -i 'codex' "$repo/tests/cos-evidence.sh"
rm -rf "$SCRATCH"
