#!/usr/bin/env bash
# Block (no model turns) until any named file exists and is non-empty, or 570 s pass. Usage: block.sh <file>...
end=$(( $(date +%s) + 570 ))
while (( $(date +%s) < end )); do
  for f in "$@"; do
    [[ -s $f ]] && { echo "ready: $f"; exit 0; }
  done
  sleep 10
done
echo "still waiting"
