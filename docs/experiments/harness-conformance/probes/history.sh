#!/usr/bin/env bash
# Read-only history probe: earlier cos leads and chiefs on Codex, poteto-sol or Antigravity (agy).
# Reads ~/.local/state/cos ledgers, ~/.codex/sessions and agy's conversation_summaries.db (read-only, immutable).
# Usage: bash history.sh > ../history.txt
set -uo pipefail
here=$(dirname "$(realpath "$0")")

echo "# history probe run at $(date -u +%FT%TZ) on $(hostname -s)"
python3 "$here/history.py"
