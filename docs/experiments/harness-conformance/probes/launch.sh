# Row 1, Launch: what cos start would hand rex-agents for each harness, and what rex-agents and profiles.py accept.
# cos start runs with --dry-run against a scratch ledger and a stub rex-agents (help copied from the real one, status
# empty), so nothing launches. rex-agents' own model check runs for real: it refuses before it reaches Rex.
source "$(dirname "$0")/stubs.sh"

run "rex-agents launch --help (real)" "$real_rex" launch --help
run "rex-agents launch, a Gemini model (real; refuses before Rex)" "$real_rex" launch --name probe-agy --model gemini-3-pro --task hi
run "rex-agents launch, an agy-ish model name (real)" "$real_rex" launch --name probe-agy --model agy --task hi
run "profiles.py resolve --harness agy:gemini-3-pro" python3 "$repo/cos/bin/profiles.py" resolve --harness agy:gemini-3-pro
run "profiles.py resolve --harness antigravity:gemini-3-pro" python3 "$repo/cos/bin/profiles.py" resolve --harness antigravity:gemini-3-pro
run "profiles.py resolve --harness codex:gpt-6.2-sol:high" python3 "$repo/cos/bin/profiles.py" resolve --harness codex:gpt-6.2-sol:high
run "profiles.py resolve (default)" python3 "$repo/cos/bin/profiles.py" resolve
run "cos start --dry-run, Claude (default harness)" plain probe-claude --branch probe-claude --title "Probe Claude"
run "cos start --dry-run, Codex" plain probe-codex --branch probe-codex --title "Probe Codex" --harness codex:gpt-6.2-sol:high --why probe
run "cos start --dry-run, agy" plain probe-agy --branch probe-agy --title "Probe agy" --harness agy:gemini-3-pro --why probe
run "cos start --dry-run, poteto-sol profile, real HOME (reads the Codex plugin list and this session's Reason address)" sol probe-sol --branch probe-sol --title "Probe sol" --profile poteto-sol
rm -rf "$SCRATCH"
