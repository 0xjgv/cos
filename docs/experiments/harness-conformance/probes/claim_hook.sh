# Row 3, Claim hook: the harness contract's hook cases, run over all three harnesses (Claude Code, Codex, agy) with
# make test's junk environment, plus the cos start cases that pass a lead its hooks. No session runs: stub CLIs, the
# payloads each harness really sent (tests/fixtures/hooks/<kind>/), and a stub restate ingress per test.
here=$(cd "$(dirname "$0")" && pwd -P)
repo=$(cd "$here/../../../.." && pwd -P)
cd "$repo" || exit 1
export LEDGER_AS=leaked-ledger-as LEDGER_DIR=/nonexistent/leaked-ledger-dir COS_ROLE=leaked-cos-role BUMP=leaked-bump
export COS_RESTATE_INGRESS=http://127.0.0.1:9 COS_RESTATE_ADMIN=http://127.0.0.1:9
export REASON_NETWORK=/nonexistent/leaked-reason-network
t=tests.test_harness_contract.Contract
printf '===== harness contract, hook cases (each a subTest per harness)\n'
python3.13 -m unittest -v \
  $t.test_every_harness_denies_a_merge_in_its_own_reply_shape \
  $t.test_every_harness_refuses_a_stop_that_owes_a_wake_in_its_own_reply_shape \
  $t.test_a_push_subscribes_the_conversation_of_its_harness \
  $t.test_session_end_marks_a_clean_exit_by_its_harness_rule \
  $t.test_each_event_run_twice_at_once_acts_once 2>&1
printf '[exit %s]\n' "$?"
printf '\n===== fixtures: the events each harness sent\n'
for d in tests/fixtures/hooks/*/; do printf '%s: %s\n' "$(basename "$d")" "$(cd "$d" && ls | sed 's/\.json$//' | paste -sd ' ' -)"; done
printf '\n===== the hooks cos start passes a lead (cos/bin/cos-start launch_steps)\n'
grep -n 'for e in SessionStart\|claim-hook --harness' cos/bin/cos-start
printf '\n===== tests/cos-start-profiles.sh under %s (its Codex lead hook cases, lines 70-94, among them)\n' "$(bash --version | head -n 1)"
printf '(set -euo pipefail: a failed case prints FAIL and exits 1; bash 3.2 parses the file as it runs, so a line it\n cannot parse stops the run there, after every earlier case passed)\n'
bash tests/cos-start-profiles.sh >"${TMPDIR:-/tmp}/cos-start.out" 2>&1
rc=$?
cat "${TMPDIR:-/tmp}/cos-start.out"
printf '[exit %s]\n' "$rc"
