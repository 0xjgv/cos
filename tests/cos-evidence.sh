#!/usr/bin/env bash
set -euo pipefail
unset COS_CHIEF_TOKEN LEDGER_DIR LEDGER_AS

root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/cos-evidence-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
trap 'rm -rf "$tmp"' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

mkdir -p "$tmp/bin"
cat >"$tmp/bin/ledger" <<'SH'
#!/bin/sh
[ "$1 $2" = "show --json" ] && jq -e --arg t "$3" 'select(.id == $t)' "$STUB/task.json" 2>/dev/null && exit
echo '{"error": "unknown_task"}'; exit 1
SH
cat >"$tmp/bin/gh" <<'SH'
#!/bin/sh
[ "$1 $2 $3 $4" = "auth token --user o" ] && echo tok-o && exit
[ "$1 $2" = "pr view" ] && echo "${GH_TOKEN-}" >"$STUB/token" && [ -e "$STUB/head" ] && echo "$(cat "$STUB/head") https://github.com/o/r/pull/1"
SH
chmod +x "$tmp/bin/"*
export PATH="$tmp/bin:$PATH" STUB="$tmp"

pr=https://github.com/o/r/pull/1
sha=1111111111111111111111111111111111111111
wt="$tmp/work tree"
ev="$wt/.cos/evidence.json"
mkdir -p "$wt/.cos"
echo "$sha" >"$tmp/head"

task() {
  jq -n --arg wt "$wt" --arg ev "${1-.cos/evidence.json}" --arg pr "${2:-$pr}" \
    --arg s "${3:-review}" '{id: "a", state: $s, fields: ({pr: $pr, worktree: $wt} + if $ev == "" then {} else {evidence: $ev} end)}' \
    >"$tmp/task.json"
}
evidence() {
  jq -n --arg pr "$pr" --arg sha "$sha" "{pr: \$pr, sha: \$sha,
    criteria: [
      {criterion: \"suite passes\", command: \"bash test/x.sh\", exit_code: 0, output_tail: \"x: ok\", pass: true},
      {criterion: \"syntax\", command: \"bash -n bin/x\", exit_code: 0, output_tail: \"\", pass: true}],
    review: [{where: \"bin/x:12\", why: \"the retry loop\\nends on the first error\"}],
    assumptions: [\"none\"], open_risks: [\"not run on Linux\"]} | ${1:-.}" >"$ev"
}
refuses() {
  local out err status=0
  out=$("$root/bin/cos-evidence" a 2>"$tmp/err") || status=$?
  err=$(cat "$tmp/err")
  [[ $status -eq 1 ]] || fail "$1: exited $status"
  [[ -z $out ]] || fail "$1: stdout '$out'"
  [[ $err == "$2" ]] || fail "$1: stderr '$err', want '$2'"
}

task
evidence
got=$("$root/bin/cos-evidence" a) || fail "valid: exited $?"
[[ $got == "ok a: 2 criteria pass at $sha
review: bin/x:12: the retry loop ends on the first error
unproven: not run on Linux" ]] || fail "valid: got '$got'"
[[ $(cat "$tmp/token") == tok-o ]] || fail "valid: gh ran as '$(cat "$tmp/token")', want the owner's token"
task "$ev"
got=$("$root/bin/cos-evidence" a | sed -n 1p) || fail "absolute path: exited $?"
[[ $got == "ok a: 2 criteria pass at $sha" ]] || fail "absolute path: got '$got'"
task
evidence '.sha = "1111111"'
got=$("$root/bin/cos-evidence" a | sed -n 1p) || fail "short sha: exited $?"
[[ $got == "ok a: 2 criteria pass at 1111111" ]] || fail "short sha: got '$got'"
evidence '.sha = "111111"'
refuses "too short sha" "cos-evidence: a: stale: evidence at 111111, PR head $sha"
task .cos/evidence.json 1
evidence '.pr = "1"'
"$root/bin/cos-evidence" a >/dev/null || fail "PR as number: exited $?"
evidence
"$root/bin/cos-evidence" a >/dev/null || fail "ledger PR number, evidence PR url: exited $?"
task
evidence

echo 2222222222222222222222222222222222222222 >"$tmp/head"
refuses "stale sha" "cos-evidence: a: stale: evidence at $sha, PR head 2222222222222222222222222222222222222222"
echo "$sha" >"$tmp/head"

evidence '.review = []'
refuses "no review" "cos-evidence: a: review: needs 1 to 3 {where: <file:line>, why: <what to check there>}, the places a reviewer should read first"
evidence 'del(.review)'
refuses "review missing" "cos-evidence: a: review: needs 1 to 3 {where: <file:line>, why: <what to check there>}, the places a reviewer should read first"
evidence '.review = [range(4) | {where: "a:1", why: "b"}]'
refuses "four review places" "cos-evidence: a: review: needs 1 to 3 {where: <file:line>, why: <what to check there>}, the places a reviewer should read first"
evidence '.review[0].why = ""'
refuses "review with no why" "cos-evidence: a: review: needs 1 to 3 {where: <file:line>, why: <what to check there>}, the places a reviewer should read first"
evidence

evidence '.criteria[1] += {exit_code: 1, pass: false}'
refuses "failing criterion" "cos-evidence: a: fails: syntax (exit 1): bash -n bin/x"

echo 2222222222222222222222222222222222222222 >"$tmp/head"
refuses "stale and failing" "cos-evidence: a: stale: evidence at $sha, PR head 2222222222222222222222222222222222222222
cos-evidence: a: fails: syntax (exit 1): bash -n bin/x"
echo "$sha" >"$tmp/head"

rm "$ev"
refuses "missing file" "cos-evidence: a: no evidence file $ev"

printf '{"pr": ' >"$ev"
refuses "malformed JSON" "cos-evidence: a: $ev is not one JSON object"
evidence
cat "$ev" "$ev" >"$tmp/two" && mv "$tmp/two" "$ev"
refuses "two objects" "cos-evidence: a: $ev is not one JSON object"

evidence 'del(.criteria[0].output_tail)'
refuses "schema gap" "cos-evidence: a: $ev lacks pr, sha, criteria[{criterion, command, exit_code, output_tail, pass}], assumptions or open_risks"
evidence '.criteria = []'
refuses "no criteria" "cos-evidence: a: $ev lacks pr, sha, criteria[{criterion, command, exit_code, output_tail, pass}], assumptions or open_risks"

evidence '.pr = "https://github.com/o/r/pull/2"'
refuses "other PR" "cos-evidence: a: evidence is for https://github.com/o/r/pull/2, task PR is $pr"

evidence
rm "$tmp/head"
refuses "gh fails" "cos-evidence: a: gh pr view $pr failed"
echo "$sha" >"$tmp/head"

task ""
refuses "no evidence field" "cos-evidence: a: needs fields pr, worktree and evidence"
task "" "" done
refuses "done task" "cos-evidence: a: no open task"
rm "$tmp/task.json"
refuses "unknown task" "cos-evidence: a: no open task"
[[ $("$root/bin/cos-evidence" 2>&1 || true) == "cos-evidence: usage: cos evidence <task>" ]] || fail "usage"
echo "cos-evidence: ok"
