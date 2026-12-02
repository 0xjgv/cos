#!/usr/bin/env bash
# Read-only history probe: earlier cos leads and chiefs on Codex, poteto-sol or Antigravity (agy).
# Reads ~/.local/state/cos ledgers, ~/.codex/sessions and agy's conversation_summaries.db (read-only, immutable).
# Runs `cos retro` and `cos cost`, both documented `[read]`, with Restate and Reason pointed at nothing.
# Usage: bash history.sh > ../history.txt
set -uo pipefail
here=$(dirname "$(realpath "$0")")
export COS_RESTATE_INGRESS=http://127.0.0.1:9 COS_RESTATE_ADMIN=http://127.0.0.1:9 REASON_NETWORK=/nonexistent
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

echo "# history probe run at $(date -u +%FT%TZ) on $(hostname -s)"
python3 "$here/history.py"

echo
echo "==== cos retro (closed tasks), summarized ===="
command cos retro >"$tmp/retro.jsonl" 2>"$tmp/retro.err"
echo "retro exit $?; stderr: $(head -c 400 "$tmp/retro.err")"
python3 - "$tmp/retro.jsonl" <<'PY'
import collections, json, sys
rs = [json.loads(l) for l in open(sys.argv[1]) if l.strip()]
print(f"closed tasks: {len(rs)}")
for k in ("harness", "profile", "permission", "outcome", "ledger"):
    print(k, dict(collections.Counter(str(r.get(k)) for r in rs)))
odd = [r for r in rs if not str(r.get("harness")).startswith(("claude:", "default")) or "sol" in str(r.get("profile"))]
print("non-Claude or poteto-sol closed tasks:", [(r["ledger"], r["task"], r["harness"], r["profile"]) for r in odd] or "none")
PY

echo
echo "==== cos cost --since 2026-11-20 ===="
command cos cost --since 2026-11-20 2>&1
echo "cost exit $?"
