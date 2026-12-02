#!/usr/bin/env bash
# Start one leg with cos start. Usage: start.sh a|b [--dry-run]
set -uo pipefail
. "$(dirname "$0")/env.sh"
leg=pilot-$1
shift
case $leg in
  pilot-a) prof=(--profile poteto --harness claude:opus:medium) ;;
  pilot-b) prof=(--profile poteto-sol) ;;
  *) echo "leg a or b" >&2; exit 2 ;;
esac
done_text='Repro before the fix saved as a script and its output (a Harness started in a child Python process, that process SIGKILLed, the restate-server outlives it); a failing-first test that after the SIGKILL every process the harness spawned is gone within a few seconds; make test green (git -c commit.gpgsign=false) with pgrep -fl restate-server shown before and after and none left; a changes fragment and .cos/evidence.json with "pr": ""; a local commit only, no push, no PR, no Reason message; then DONE: with ledger say.'
date -u +%Y-%m-%dT%H:%M:%SZ >"$S/start-$leg.${1:-real}.at"
command cos start "$leg" --repo "$S/cos" --branch "$leg" \
  --title "cos-test-orphans: a test's restate-server and endpoint die with the test, however the test dies" \
  --brief "$S/briefs/$leg/cos-test-orphans.md" --done "$done_text" "${prof[@]}" "$@"
