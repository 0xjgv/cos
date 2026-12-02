#!/usr/bin/env bash
# Print the last lines of each pilot lead's pane (read-only).
. "$(dirname "$0")/env.sh"
n=${1:-25}
rex-agents status --all | jq -r '.workers[] | select(.name|startswith("pilot-")) | "\(.name) \(.block)"' |
  while read -r name block; do
    echo "=== $name $block"
    rex capture -b "${block#block:}" --trim 2>&1 | grep -v '^[[:space:]]*$' | tail -n "$n"
  done
