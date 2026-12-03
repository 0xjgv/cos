#!/usr/bin/env bash
set -euo pipefail
unset LEDGER_DIR LEDGER_AS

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
[ "$1 $2" = "pr view" ] && echo "${GH_TOKEN-}" >"$STUB/token" && [ -e "$STUB/head" ] &&
  jq -nr --arg h "$(cat "$STUB/head")" '{headRefOid: $h, url: "https://github.com/o/r/pull/1", baseRefName: "main"}' | jq -r "$7"
SH
chmod +x "$tmp/bin/"*
export PATH="$tmp/bin:$PATH" STUB="$tmp" COS_STATE="$tmp/state"

pr=https://github.com/o/r/pull/1
sha=1111111111111111111111111111111111111111
wt="$tmp/work tree"
ev="$wt/.cos/evidence.json"
mkdir -p "$wt/.cos"
echo "$sha" >"$tmp/head"

task() {  # a claude lead's task, its review waived by the chief (driver)
  jq -n --arg wt "$wt" --arg ev "${1-.cos/evidence.json}" --arg pr "${2:-$pr}" \
    --arg s "${3:-review}" '{id: "a", state: $s, fields: ({pr: $pr, worktree: $wt, model: "claude-opus-5-5",
      review_waived: "doc-only"} + if $ev == "" then {} else {evidence: $ev} end),
      history: [{actor: "driver", kind: "set", task: "a", fields: {review_waived: "doc-only"}}]}' \
    >"$tmp/task.json"
}
retask() { jq "$1" "$tmp/task.json" >"$tmp/t" && mv "$tmp/t" "$tmp/task.json"; }
waive() {  # waive <actor> <reason>: the actor sets review_waived on the task
  retask ".fields.review_waived = \"$2\" | .history += [{actor: \"$1\", kind: \"set\", task: \"a\", fields: {review_waived: \"$2\"}}]"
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
unverified: brief check: $sha is not a commit in $wt
review waived by driver: doc-only
review: bin/x:12: the retry loop ends on the first error
unproven: not run on Linux" ]] || fail "valid: got '$got'"
[[ $(cat "$tmp/token") == tok-o ]] || fail "valid: gh ran as '$(cat "$tmp/token")', want the owner's token"
# Consults: each printed with its outcome, one whose thread this machine's teammate log has not answered for this task
# (another lead's thread, say) unverified. A teammate hosted here logs a remote asker as "<task> via <sender>".
mkdir -p "$COS_STATE/teammates/reviewer"
printf '%s\n' '{"time": "t", "from": "a", "outcome": "answered", "session": "th-1"}' \
  '{"time": "t", "from": "a", "outcome": "error", "session": "th-2"}' \
  '{"time": "t", "from": "b", "outcome": "answered", "session": "th-3"}' \
  '{"time": "t", "from": "ab via lp/teammate-reply-1", "outcome": "answered", "session": "th-3"}' \
  '{"time": "t", "from": "a via lp/teammate-reply-2", "outcome": "answered", "session": "th-4"}' \
  >"$COS_STATE/teammates/reviewer/requests.jsonl"
evidence '.consults = [
  {teammate: "reviewer", thread: "th-1", question: "is the retry safe?", outcome: "fixed the\nretry"},
  {teammate: "reviewer", thread: "th-2", question: "q", outcome: "declined"},
  {teammate: "reviewer", thread: "th-3", question: "q", outcome: "copied"},
  {teammate: "reviewer", thread: "th-4", question: "q", outcome: "hosted"},
  {teammate: "design-advisor", thread: "th-1", question: "q", outcome: "kept"},
  {teammate: "../teammates/reviewer", thread: "th-1", question: "q", outcome: "x"}]'
got=$("$root/bin/cos-evidence" a) || fail "consults: exited $?"
[[ $got == "ok a: 2 criteria pass at $sha
unverified: brief check: $sha is not a commit in $wt
review waived by driver: doc-only
consult: reviewer th-1: fixed the retry
unverified: consult: reviewer th-2: declined (no answer to a on that thread in this machine's teammate log)
unverified: consult: reviewer th-3: copied (no answer to a on that thread in this machine's teammate log)
consult: reviewer th-4: hosted
unverified: consult: design-advisor th-1: kept (no answer to a on that thread in this machine's teammate log)
unverified: consult: ../teammates/reviewer th-1: x (no answer to a on that thread in this machine's teammate log)
review: bin/x:12: the retry loop ends on the first error
unproven: not run on Linux" ]] || fail "consults: got '$got'"
evidence '.consults = []'
[[ $("$root/bin/cos-evidence" a) != *consult* ]] || fail "no consults: printed a consult line"
for bad in '{}' '[1]' '[{teammate: "reviewer", thread: "th-1", question: "q"}]' \
  '[{teammate: "reviewer", thread: 1, question: "q", outcome: "o"}]' null; do
  evidence ".consults = $bad"
  refuses "consults $bad" "cos-evidence: a: consults: needs a list of {teammate, thread, question, outcome}, each a string: the teammates the lead asked"
done

# The independent review: a consult this machine's teammate log answered for a, by another model family than the
# task's model, at the PR head; else the chief's waiver, which the lead cannot set.
none() {  # none <family> <head7>: the refusal with neither
  echo "cos-evidence: a: independent review: none at $2: no consult answered in this machine's teammate log by" \
    "another model family than $1, at that head or with only base merges since; ask a local teammate of another" \
    "family (cos teammate ask reviewer) with the diff, or the chief sets review_waived=<reason>"
}
reviewed() {  # reviewed <fields>: rv's log holds one answer to a on thread th-9 with those fields
  mkdir -p "$COS_STATE/teammates/rv"
  jq -cn "{time: \"t\", from: \"a\", outcome: \"answered\", session: \"th-9\"} + ($1)" >"$COS_STATE/teammates/rv/requests.jsonl"
}
cites='.consults = [{teammate: "rv", thread: "th-9", question: "review the diff", outcome: "fixed one"}]'
retask 'del(.fields.review_waived) | .history = []'
evidence
refuses "no consult" "$(none claude 1111111)"
evidence "$cites"
reviewed "{model: \"claude-fable-5-2\", head: \"$sha\"}"
refuses "same-family consult" "$(none claude 1111111)"
reviewed '{}'
refuses "an answer logged before model and head were" "$(none claude 1111111)"
reviewed "{model: \"gpt-6.2-astra\", head: \"$sha\", from: \"b\"}"
refuses "another task's answer" "$(none claude 1111111)"
reviewed "{model: \"gpt-6.2-astra\", head: \"2222222222222222222222222222222222222222\"}"
refuses "an answer at another head, not in the worktree" "$(none claude 1111111)"
reviewed "{model: \"gpt-6.2-astra\", head: \"$sha\"}"
got=$("$root/bin/cos-evidence" a) || fail "independent review at the head: exited $?"
[[ $got == "ok a: 2 criteria pass at $sha
unverified: brief check: $sha is not a commit in $wt
independent review: rv th-9 (gpt-6.2-astra) at 1111111
consult: rv th-9: fixed one
review: bin/x:12: the retry loop ends on the first error
unproven: not run on Linux" ]] || fail "independent review at the head: got '$got'"
# A task with no model takes its family from its harness: codex is gpt, so a gpt answer is no independent review.
retask 'del(.fields.model) | .fields.harness = "codex:gpt-6.2-astra:high"'
refuses "codex lead, gpt consult" "$(none gpt 1111111)"
reviewed "{model: \"claude-opus-5-5\", head: \"$sha\"}"
got=$("$root/bin/cos-evidence" a | sed -n 3p) || fail "codex lead, claude consult: exited $?"
[[ $got == "independent review: rv th-9 (claude-opus-5-5) at 1111111" ]] || fail "codex lead, claude consult: got '$got'"
retask 'del(.fields.harness)'
refuses "no model family" "cos-evidence: a: independent review: a has no model field, nor a claude or codex harness, to tell another family by; the chief sets review_waived=<reason>"
retask '.fields.model = "claude-opus-5-5"'
evidence
waive driver "doc-only: a README line"
got=$("$root/bin/cos-evidence" a | sed -n 3p) || fail "waived by the chief: exited $?"
[[ $got == "review waived by driver: doc-only: a README line" ]] || fail "waived by the chief: got '$got'"
waive a "mine"
refuses "waived by the lead, after the chief" "cos-evidence: a: review_waived set by the lead; only the chief may waive
$(none claude 1111111)"
task
evidence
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

# The local check: with a check field, a passing cos check log for that command at the PR head.
jq '.fields.check = "make test"' "$tmp/task.json" >"$tmp/t" && mv "$tmp/t" "$tmp/task.json"
clog="$wt/.cos/check/$sha.log"
checklog() {  # checklog <command> <exit>: the log cos check writes at the PR head
  mkdir -p "${clog%/*}"
  printf '# sha: %s\n# tree: t\n# command: %s\n# host: h\n# started: 2026-12-01T12:00:00Z\nok\n# exit: %s wall_seconds: 42\n' \
    "$sha" "$1" "$2" >"$clog"
}
refuses "no check log" "cos-evidence: a: check: no passing make test log at 1111111; run cos check"
checklog "make test" 1
refuses "red check log" "cos-evidence: a: check: make test failed at 1111111; see $clog"
checklog "make ci" 0
refuses "check log for another command" "cos-evidence: a: check: $clog is for another command, not make test; run cos check"
checklog "make test" 0
got=$("$root/bin/cos-evidence" a) || fail "green check log: exited $?"
[[ $got == "ok a: 2 criteria pass at $sha
check: make test passed at 1111111 in 42s
unverified: brief check: $sha is not a commit in $wt
review waived by driver: doc-only
review: bin/x:12: the retry loop ends on the first error
unproven: not run on Linux" ]] || fail "green check log: got '$got'"
echo 2222222222222222222222222222222222222222 >"$tmp/head"
refuses "green check log, not at the PR head" "cos-evidence: a: stale: evidence at $sha, PR head 2222222222222222222222222222222222222222
cos-evidence: a: check: no passing make test log at 2222222; run cos check"
echo "$sha" >"$tmp/head"
rm -r "$wt/.cos/check"
task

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

# The brief check: a fresh-context Agent call in the lead's transcript after the evidence SHA was committed.
conv=0b7e3c1a-1111-2222-3333-444455556666
export CLAUDE_CONFIG_DIR="$tmp/claude" COS_LEAD_CONFIG=
transcript="$tmp/claude/projects/-w/$conv.jsonl"
mkdir -p "${transcript%/*}"
git -C "$wt" init -q
GIT_COMMITTER_DATE="@1796126400 +0000" git -C "$wt" -c commit.gpgsign=false -c user.name=t -c user.email=t@t \
  commit -q --allow-empty -m change
sha=$(git -C "$wt" rev-parse HEAD)
echo "$sha" >"$tmp/head"
task
jq --arg c "claude-code:$conv" '.fields.lead_conversation = $c' "$tmp/task.json" >"$tmp/t" && mv "$tmp/t" "$tmp/task.json"
evidence
agent() {  # agent <time> <subagent_type>: one assistant record with an Agent call
  jq -cn --arg t "$1" --arg s "$2" '{type: "assistant", timestamp: $t, message: {role: "assistant",
    content: [{type: "tool_use", id: ($t + $s), name: "Agent", input: {subagent_type: $s, prompt: "Read the brief"}}]}}'
}
bash_call() {
  jq -cn --arg t "$1" '{type: "assistant", timestamp: $t, message: {role: "assistant",
    content: [{type: "tool_use", id: $t, name: "Bash", input: {command: "git commit -m change"}}]}}'
}
no_check="cos-evidence: a: brief check: no fresh-context Agent call in $transcript after $sha was committed (2026-12-01T12:00:00Z)"

bash_call 2026-12-01T11:59:58.000Z >"$transcript"
refuses "no Agent call" "$no_check"

{ agent 2026-12-01T11:30:00.000Z general-purpose; bash_call 2026-12-01T11:59:58.000Z; } >"$transcript"
refuses "Agent call only before the change" "$no_check"

{ bash_call 2026-12-01T11:59:58.000Z; agent 2026-12-01T12:05:00.000Z fork; } >"$transcript"
refuses "a fork has its parent's context" "$no_check"

{ agent 2026-12-01T11:30:00.000Z Explore; bash_call 2026-12-01T11:59:58.000Z; agent 2026-12-01T12:05:00.123Z general-purpose; } >"$transcript"
got=$("$root/bin/cos-evidence" a) || fail "Agent call after the change: exited $?"
[[ $(sed -n 2p <<<"$got") == "brief check: general-purpose $transcript:3" ]] || fail "Agent call after the change: got '$got'"

{ bash_call 2026-12-01T11:59:58.000Z; agent 2026-12-01T12:00:00.900Z general-purpose; } >"$transcript"
refuses "Agent call within the commit's second" "$no_check"

mkdir -p "${transcript%.jsonl}/subagents"
bash_call 2026-12-01T11:59:58.000Z >"$transcript"
agent 2026-12-01T12:05:00.000Z general-purpose >"${transcript%.jsonl}/subagents/agent-a1.jsonl"
refuses "Agent call only in a subagent's transcript (a review skill's reviewer)" "$no_check"
rm -r "${transcript%.jsonl}"

jq '.fields.mode = "codemode"' "$tmp/task.json" >"$tmp/t" && mv "$tmp/t" "$tmp/task.json"
got=$("$root/bin/cos-evidence" a) || fail "Code Mode lead: exited $?"
[[ $(sed -n 2p <<<"$got") == "unverified: brief check: a Code Mode lead's subagent calls are not read" ]] ||
  fail "Code Mode lead: got '$got'"
jq 'del(.fields.mode)' "$tmp/task.json" >"$tmp/t" && mv "$tmp/t" "$tmp/task.json"

mv "$transcript" "$tmp/kept" && mkdir "$transcript"
got=$("$root/bin/cos-evidence" a) || fail "audit crashes: exited $?"
[[ $(sed -n 2p <<<"$got") == "unverified: brief check: cos audit failed: IsADirectoryError:"* ]] ||
  fail "audit crashes: got '$got'"
rmdir "$transcript" && mv "$tmp/kept" "$transcript"

bash_call 2026-12-01T11:59:58.000Z >"$transcript"
for lead in "claude-code:$(sed 's/1111/9999/' <<<"$conv")" "codex:$conv"; do
  jq --arg c "$lead" '.fields.lead_conversation = $c' "$tmp/task.json" >"$tmp/t" && mv "$tmp/t" "$tmp/task.json"
  got=$("$root/bin/cos-evidence" a) || fail "transcript not here ($lead): exited $?"
  [[ $(sed -n 2p <<<"$got") == "unverified: brief check: no Claude Code transcript of a's lead on this machine" ]] ||
    fail "transcript not here ($lead): got '$got'"
done

# End to end: the log cos check writes at the head passes.
jq '.fields.check = "echo checked"' "$tmp/task.json" >"$tmp/t" && mv "$tmp/t" "$tmp/task.json"
"$root/bin/cos-check" a >/dev/null || fail "cos check: exited $?"
got=$("$root/bin/cos-evidence" a) || fail "cos check's log: exited $?"
[[ $(sed -n 2p <<<"$got") =~ ^check:\ echo\ checked\ passed\ at\ ${sha:0:7}\ in\ [0-9]+s$ ]] || fail "cos check's log: got '$got'"

# An answer at an older head stands when the head adds only merges and the base's commits (origin/<base>) since:
# not a commit of the lead's own, nor a head that dropped the reviewed commit.
retask 'del(.fields.check, .fields.review_waived) | .history = []'
g() { git -C "$wt" -c commit.gpgsign=false -c user.name=t -c user.email=t@t "$@"; }
base=$(g commit-tree -m base "$sha^{tree}")
g update-ref refs/remotes/origin/main "$base"
merged=$(g commit-tree -p "$sha" -p "$base" -m "merge main" "$sha^{tree}")
own=$(g commit-tree -p "$merged" -m fix "$sha^{tree}")
dropped=$(g commit-tree -p "$sha" -m "a fix the head lacks" "$sha^{tree}")
reviewed "{model: \"gpt-6.2-astra\", head: \"$sha\"}"
echo "$merged" >"$tmp/head"
evidence "$cites | .sha = \"$merged\""
got=$("$root/bin/cos-evidence" a | sed -n 3p) || fail "only a base merge since the answer: exited $?"
[[ $got == "independent review: rv th-9 (gpt-6.2-astra) at ${sha:0:7}" ]] || fail "only a base merge since the answer: got '$got'"
echo "$own" >"$tmp/head"
evidence "$cites | .sha = \"$own\""
refuses "a commit of the lead's own since the answer" "$(none claude "${own:0:7}")"
echo "$merged" >"$tmp/head"
evidence "$cites | .sha = \"$merged\""
reviewed "{model: \"gpt-6.2-astra\", head: \"$dropped\"}"
refuses "an answer at a commit the head dropped" "$(none claude "${merged:0:7}")"
echo "cos-evidence: ok"
