# LIVE (spends tokens): one `codex exec` turn under `timeout 90`, given the config a Codex lead gets from
# rex-agents launch (developer_instructions for the terms, shell_environment_policy.set for cos's variables) and the
# hooks cos start passes it (-c hooks.<Event>=..., --dangerously-bypass-hook-trust), each hook a logger here.
# Measures: the terms reach the model; the tool shell sees LEDGER_AS, COS_ROLE and CODEX_THREAD_ID; which hooks fire.
source "$(dirname "$0")/env.sh"
work=$SCRATCH/work
mkdir -p "$work"
git init -q "$work"
cat >"$SCRATCH/bin/hooklog" <<SH
#!/bin/sh
{ printf '%s ' "\$(date +%s)"; cat; echo; } >>"$SCRATCH/hooks.log"
SH
chmod +x "$SCRATCH/bin/hooklog"
hook="[{matcher=\"*\",hooks=[{type=\"command\",command=\"$SCRATCH/bin/hooklog\",timeout=10}]}]"
cfg=()
for e in SessionStart PreToolUse PostToolUse Stop SessionEnd; do cfg+=(-c "hooks.$e=$hook"); done
terms='You are a probe. The canary word is MARMALADE-17. When asked for the canary word, give it exactly.'
prompt='Run this shell command once: echo "conv=$CODEX_THREAD_ID as=$LEDGER_AS role=$COS_ROLE". Then reply with its output and the canary word from your instructions, nothing else.'
banner "codex exec, developer_instructions + lead env + cos's hook events, timeout 90" \
  "timeout 90 codex exec -m gpt-6-luna -c model_reasoning_effort=\"low\" -c developer_instructions=<terms> -c shell_environment_policy.set.LEDGER_AS=probe-codex -c shell_environment_policy.set.COS_ROLE=lead -c hooks.<Event>=<logger> --dangerously-bypass-hook-trust --skip-git-repo-check -C work <prompt>"
start=$(date +%s)
timeout 90 codex exec -m gpt-6-luna -c 'model_reasoning_effort="low"' -c "developer_instructions=\"$terms\"" \
  -c 'shell_environment_policy.set.LEDGER_AS="probe-codex"' -c 'shell_environment_policy.set.COS_ROLE="lead"' \
  "${cfg[@]}" --dangerously-bypass-hook-trust --skip-git-repo-check -C "$work" "$prompt" </dev/null 2>&1 | tail -n 25
printf '[exit %s, %ss]\n' "${PIPESTATUS[0]}" "$(( $(date +%s) - start ))"
banner "hooks that fired (event name, session id, tool command)" "python3 (hooks.log)"
python3 - "$SCRATCH/hooks.log" <<'PY'
import json, sys
try:
    lines = open(sys.argv[1]).read().splitlines()
except FileNotFoundError:
    lines = []
for line in lines:
    if not line.strip():
        continue
    at, _, body = line.partition(" ")
    d = json.loads(body)
    print(at, d.get("hook_event_name"), d.get("session_id"), (d.get("tool_input") or {}).get("command", ""))
print(f"{sum(1 for l in lines if l.strip())} hook runs")
PY
rm -rf "$SCRATCH"
