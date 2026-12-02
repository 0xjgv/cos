# LIVE (spends tokens): one `agy -p` turn under `timeout 60`, as a lead would get it from cos.
# Measures, in one run: print mode with a time limit; terms through a custom agent in an --add-dir folder (the way
# `cos chief --harness agy` delivers them, cos/chief.py agy_folder); which hooks a plugin in that folder gets in print
# mode, with their payloads; and what a tool shell inherits (the conversation id, a cos variable).
source "$(dirname "$0")/env.sh"
folder=$SCRATCH/agy
work=$SCRATCH/work
mkdir -p "$folder/.agents/agents" "$folder/.agents/plugins/probe-lead" "$work"
git init -q "$work"
cat >"$folder/.agents/agents/probe-lead.md" <<'MD'
---
name: probe-lead
description: A cos lead probe.
mainAgent: true
subagent: false
tools: [read_file, edit_file, write_file, run_command, manage_task, search_web]
---

You are a probe. The canary word is TANGERINE-42. When asked for the canary word, give it exactly.
MD
cat >"$SCRATCH/bin/hooklog" <<SH
#!/bin/sh
{ printf '%s ' "\$(date +%s)"; cat; echo; } >>"$SCRATCH/hooks.log"
SH
chmod +x "$SCRATCH/bin/hooklog"
hook="{\"command\": \"$SCRATCH/bin/hooklog\"}"
cat >"$folder/.agents/plugins/probe-lead/plugin.json" <<'JSON'
{"name": "probe-lead", "description": "probe hooks"}
JSON
cat >"$folder/.agents/plugins/probe-lead/hooks.json" <<JSON
{"probe": {"SessionStart": [$hook], "PreInvocation": [$hook], "PreToolUse": [{"matcher": "run_command", "hooks": [$hook]}],
 "PostToolUse": [{"matcher": "run_command", "hooks": [$hook]}], "Stop": [$hook], "SessionEnd": [$hook]}}
JSON
prompt='Run this shell command once: echo "conv=$ANTIGRAVITY_CONVERSATION_ID as=$LEDGER_AS role=$COS_ROLE". Then reply with its output and the canary word from your instructions, nothing else.'
banner "agy -p, custom agent from --add-dir, timeout 60" "cd work && LEDGER_AS=probe-agy COS_ROLE=lead timeout 60 agy -p <prompt> --add-dir <folder> --agent probe-lead --model gemini-4-neon-low --dangerously-skip-permissions --print-timeout 55s --output-format json"
cd "$work" || exit 1
start=$(date +%s)
LEDGER_AS=probe-agy COS_ROLE=lead timeout 60 agy -p "$prompt" --add-dir "$folder" --agent probe-lead --model gemini-4-neon-low \
  --dangerously-skip-permissions --print-timeout 55s --output-format json 2>&1
printf '[exit %s, %ss]\n' "$?" "$(( $(date +%s) - start ))"
banner "hooks the plugin got (event payloads, one per line)" "cat hooks.log"
cat "$SCRATCH/hooks.log" 2>&1 || echo "(no hook ran)"
rm -rf "$SCRATCH"
