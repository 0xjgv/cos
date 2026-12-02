#!/usr/bin/env bash
# Start both legs at about the same time and record when each cos start returned.
set -uo pipefail
D=$(cd "$(dirname "$0")" && pwd)
. "$D/env.sh"
L=$OUT/launch
mkdir -p "$L"
{ date -u +%Y-%m-%dT%H:%M:%SZ; pgrep -fl restate-server; pgrep -fl 'cos durable serve'; } >"$L/pgrep-before-launch.txt" 2>&1
for leg in a b; do
  ( bash "$D/start.sh" "$leg" >"$L/start-$leg.txt" 2>&1; echo "exit=$? returned=$(date -u +%Y-%m-%dT%H:%M:%SZ)" >>"$L/start-$leg.txt" ) &
done
wait
cat "$L/start-a.txt" "$L/start-b.txt" | grep -E '^(cos-start|exit=)'
cp "$S"/start-pilot-*.real.at "$L/" 2>/dev/null
ledger board
