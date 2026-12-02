#!/usr/bin/env bash
# Run a commit's tests myself, in a fresh detached worktree of the scratch clone, every part of `make test` run on its
# own so one failing .sh file does not hide the rest. Usage: verify.sh <label> <sha>. Saves to verify/<label>/.
# Env: the Makefile's own (junk LEDGER_*, restate at a closed port), the brief's commit.gpgsign=false, and
# REASON_NETWORK at a path that does not exist so no base-era test can message a real person (AGENTS.md at the
# base did not stub Reason yet; this costs one cos-start.sh case that needs Reason readable, on every commit alike).
set -uo pipefail
D=$(cd "$(dirname "$0")" && pwd)
. "$D/env.sh"
label=$1 sha=$2
V=$OUT/verify/$label
wt=$S/verify/$label
mkdir -p "$V" "$S/verify"
[[ -e $wt ]] || git -C "$S/cos" worktree add --detach "$wt" "$sha" >"$V/worktree.txt" 2>&1
cd "$wt" || exit 1
git rev-parse HEAD >"$V/head.txt"
procs() { ps -axo pid=,ppid=,lstart=,command= | grep -E 'restate-server|durable serve' | grep -v grep; }
{ date -u +%Y-%m-%dT%H:%M:%SZ; procs; } >"$V/procs-before.txt"
export LEDGER_AS=leaked-ledger-as LEDGER_DIR=/nonexistent/leaked-ledger-dir
export COS_RESTATE_INGRESS=http://127.0.0.1:9 COS_RESTATE_ADMIN=http://127.0.0.1:9
export COS_ROLE=leaked-role BUMP=leaked-bump REASON_NETWORK=/nonexistent/reason-network
export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=commit.gpgsign GIT_CONFIG_VALUE_0=false
unset COS_STATE
start=$(date +%s)
: >"$V/summary.txt"
python3.13 scripts/reflow.py --check README.md AGENTS.md tests/*.md changes/*.md >"$V/reflow.log" 2>&1
echo "reflow exit=$?" >>"$V/summary.txt"
for t in tests/*.sh; do
  bash "$t" >"$V/sh-$(basename "$t" .sh).log" 2>&1
  echo "$t exit=$?" >>"$V/summary.txt"
done
python3.13 -m unittest discover -s tests -p 'test_*.py' >"$V/unittest.log" 2>&1
echo "unittest exit=$?" >>"$V/summary.txt"
tail -3 "$V/unittest.log" >>"$V/summary.txt"
grep -E '^(FAIL|ERROR):' "$V/unittest.log" >>"$V/summary.txt"
echo "seconds=$(( $(date +%s) - start ))" >>"$V/summary.txt"
sleep 5
{ date -u +%Y-%m-%dT%H:%M:%SZ; procs; } >"$V/procs-after.txt"
python3 - "$V/procs-before.txt" "$V/procs-after.txt" >"$V/new-procs.txt" <<'PY'
import sys
before = {l.split()[0] for l in open(sys.argv[1]).read().splitlines()[1:] if l.strip()}
for l in open(sys.argv[2]).read().splitlines()[1:]:
    if l.strip() and l.split()[0] not in before:
        print(l)
PY
grep -v 'exit=0' "$V/summary.txt"; echo "new restate/durable procs after:"; cat "$V/new-procs.txt"
