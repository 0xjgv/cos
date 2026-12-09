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
# The PR read first runs the shell in on-view, if any, once: something written while GitHub is read.
[ "$1 $2" = "api graphql" ] && [ -e "$STUB/on-view" ] && { sh "$STUB/on-view"; rm "$STUB/on-view"; }
[ "$1 $2" = "api graphql" ] && echo "${GH_TOKEN-}" >"$STUB/token" && [ -e "$STUB/head" ] &&
  jq -nc --arg h "$(cat "$STUB/head")" --arg b "$(cat "$STUB/base")" '{data: {p0: {pullRequest:
    {state: "OPEN", headRefOid: $h, url: "https://github.com/o/r/pull/1", baseRefOid: $b}}}}'
SH
chmod +x "$tmp/bin/"*
export PATH="$tmp/bin:$PATH" STUB="$tmp" COS_STATE="$tmp/state"

pr=https://github.com/o/r/pull/1
sha=1111111111111111111111111111111111111111
wt="$tmp/work tree"
ev="$wt/.cos/evidence.json"
mkdir -p "$wt/.cos"
echo "$sha" >"$tmp/head"
echo 3333333333333333333333333333333333333333 >"$tmp/base"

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
unverified: rules: a has no brief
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
unverified: rules: a has no brief
review: bin/x:12: the retry loop ends on the first error
unproven: not run on Linux" ]] || fail "consults: got '$got'"
evidence '.consults = []'
[[ $("$root/bin/cos-evidence" a) != *consult* ]] || fail "no consults: printed a consult line"
for bad in '{}' '[1]' '[{teammate: "reviewer", thread: "th-1", question: "q"}]' \
  '[{teammate: "reviewer", thread: 1, question: "q", outcome: "o"}]' null; do
  evidence ".consults = $bad"
  refuses "consults $bad" "cos-evidence: a: consults: needs a list of {teammate, thread, question, outcome}, each a string: the teammates the lead asked"
done

# The independent review: a consult of a reviewer (a teammate named reviewer or reviewer-<x>) this machine's teammate
# log answered for a, by another model family than the task's, at the PR head; else the chief's waiver, which only
# driver, the ledger actor of the chief and the human, can set.
none() {  # none <family> <head7>: the refusal with neither
  echo "cos-evidence: a: independent review: none at $2: no reviewer (a teammate named reviewer or reviewer-<x>) of" \
    "another model family than $1 answered a consult in this machine's teammate log, at that head or at an earlier" \
    "one whose change it keeps through merges of the base alone; ask one here (cos teammate ask reviewer, or" \
    "reviewer-<x>) with the diff, or the chief sets review_waived=<reason>"
}
unjudged() {  # unjudged <case> <commit7> <git command>: refused with git's failure on the answer at that commit
  local status=0 want="cos-evidence: a: independent review: could not judge the answer at $2: covers.py"
  "$root/bin/cos-evidence" a >"$tmp/out" 2>"$tmp/err" || status=$?
  [[ $status -eq 1 && ! -s $tmp/out && $(wc -l <"$tmp/err") -eq 1 &&
    $(cat "$tmp/err") == "$want: git $3 failed: "* ]] || fail "$1: exited $status, stderr '$(cat "$tmp/err")'"
}
reviewed() {  # reviewed <fields> [<teammate>]: its log (reviewer's) holds one answer to a on thread th-9 with those fields
  local log="$COS_STATE/teammates/${2:-reviewer}/requests.jsonl"
  mkdir -p "${log%/*}"
  jq -cn "{time: \"t\", from: \"a\", outcome: \"answered\", session: \"th-9\"} + ($1)" >"$log"
}
cites='.consults = [{teammate: "reviewer", thread: "th-9", question: "review the diff", outcome: "fixed one"}]'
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
unjudged "an answer at another head, the worktree no repo yet" 2222222 rev-parse
reviewed "{model: \"auto\", head: \"$sha\"}"
refuses "an answer by a model of no known family" "$(none claude 1111111)"
# Only a reviewer's answer is a review: a design-advisor's, by another family at the head, is a consult and no more.
reviewed "{model: \"gpt-6.2-astra\", head: \"$sha\"}" design-advisor
evidence "${cites/reviewer/design-advisor}"
refuses "a design-advisor's answer" "$(none claude 1111111)"
evidence "$cites"
reviewed "{model: \"gpt-6.2-astra\", head: \"$sha\"}"
got=$("$root/bin/cos-evidence" a) || fail "independent review at the head: exited $?"
[[ $got == "ok a: 2 criteria pass at $sha
unverified: brief check: $sha is not a commit in $wt
independent review: reviewer th-9 (gpt-6.2-astra) at 1111111
consult: reviewer th-9: fixed one
unverified: rules: a has no brief
review: bin/x:12: the retry loop ends on the first error
unproven: not run on Linux" ]] || fail "independent review at the head: got '$got'"
# A record another ask is still writing (no newline, cut short) leaves the reviewer's earlier answers readable.
printf '{"time": "t", "from": "b", "outco' >>"$COS_STATE/teammates/reviewer/requests.jsonl"
got=$("$root/bin/cos-evidence" a | sed -n 3p) || fail "a torn last log record: exited $?"
[[ $got == "independent review: reviewer th-9 (gpt-6.2-astra) at 1111111" ]] || fail "a torn last log record: got '$got'"
# A model that names no family (an alias) takes its harness's: claude:opus is claude, so claude-opus-5-5 is no review.
retask '.fields.model = "opus" | .fields.harness = "claude:opus:high"'
reviewed "{model: \"claude-opus-5-5\", head: \"$sha\"}"
refuses "an opus lead, a claude-opus-5-5 answer" "$(none claude 1111111)"
# A task with no model takes its family from its harness: codex is gpt, so a gpt answer is no independent review.
retask 'del(.fields.model) | .fields.harness = "codex:gpt-6.2-astra:high"'
reviewed "{model: \"gpt-6.2-astra\", head: \"$sha\"}"
refuses "codex lead, gpt consult" "$(none gpt 1111111)"
reviewed "{model: \"claude-opus-5-5\", head: \"$sha\"}" reviewer-claude
evidence "${cites/reviewer/reviewer-claude}"
got=$("$root/bin/cos-evidence" a | sed -n 3p) || fail "codex lead, reviewer-claude consult: exited $?"
[[ $got == "independent review: reviewer-claude th-9 (claude-opus-5-5) at 1111111" ]] ||
  fail "codex lead, reviewer-claude consult: got '$got'"
evidence "$cites"
retask '.fields.harness = "agy:gemini-4-neon-xhigh"'
reviewed "{model: \"gemini-4-neon-xhigh\", head: \"$sha\"}"
refuses "agy lead on gemini, gemini consult" "$(none gemini 1111111)"
retask '.fields.harness = "agy:claude-opus-5-5:high"'
refuses "no model family" "cos-evidence: a: independent review: a's model and harness name no family (claude, gpt or gemini) to tell another by; the chief sets review_waived=<reason>"
retask '.fields.model = "claude-opus-5-5"'
evidence
waive driver "doc-only: a README line"
got=$("$root/bin/cos-evidence" a | sed -n 3p) || fail "waived by the chief: exited $?"
[[ $got == "review waived by driver: doc-only: a README line" ]] || fail "waived by the chief: got '$got'"
evidence "$cites"
reviewed "{model: \"gpt-6.2-astra\", head: \"$sha\"}"
# The evidence file is read once, before GitHub: one at another head whose criteria pass, put in its place while GitHub
# is read, lends it no field.
evidence "$cites | .sha = \"2222222222222222222222222222222222222222\""
mv "$ev" "$tmp/other.json"
evidence "$cites | .criteria[1] += {exit_code: 1, pass: false}"
printf 'cp %q %q\n' "$tmp/other.json" "$ev" >"$tmp/on-view"
status=0
"$root/bin/cos-evidence" a >"$tmp/out" 2>"$tmp/err" || status=$?
[[ $status -eq 1 && ! -s $tmp/out && $(cat "$tmp/err") == "cos-evidence: a: fails: syntax (exit 1): bash -n bin/x" &&
  ! -e $tmp/on-view ]] || fail "evidence replaced while GitHub is read: exited $status, stderr '$(cat "$tmp/err")'"
# Evidence at a 7-character SHA of the head passes.
evidence "$cites | .sha = \"${sha:0:7}\""
got=$("$root/bin/cos-evidence" a | sed -n 1p) || fail "evidence at a short SHA: exited $?"
[[ $got == "ok a: "*" criteria pass at ${sha:0:7}" ]] || fail "evidence at a short SHA: got '$got'"
evidence
waive a "mine"
refuses "waived by the lead, after the chief" "cos-evidence: a: review_waived set by a; only the chief (driver) may waive
$(none claude 1111111)"
# Any other actor is refused, one that names no task too (a lead under another name, say), and so is the chief's
# waiver with a blank reason.
waive ana "doc-only"
refuses "waived by an actor that names no task" "cos-evidence: a: review_waived set by ana; only the chief (driver) may waive
$(none claude 1111111)"
waive driver " "
refuses "a blank waiver" "cos-evidence: a: review_waived is blank; the chief waives with a reason
$(none claude 1111111)"
waive driver $'\n'
refuses "a waiver of one newline" "cos-evidence: a: review_waived is blank; the chief waives with a reason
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
# An old ledger's bare PR number names no PR: GitHub is never asked which repository's it is.
task .cos/evidence.json 1
refuses "ledger PR number" "cos-evidence: a: change: 1 is no change key"
task
evidence

# The local check: with a check field, cos verify's passing record for that command at the PR head.
jq '.fields.check = "make test"' "$tmp/task.json" >"$tmp/t" && mv "$tmp/t" "$tmp/task.json"
rec="$COS_STATE/verify/$sha.json"
record() {  # record <command> <verdict> [<sha>]: cos verify's record where it writes the PR head's, naming sha
  mkdir -p "${rec%/*}"
  touch "${rec%.json}.running"  # the marker a run makes before its record
  jq -n --arg s "${3:-$sha}" --arg c "$1" --arg v "$2" '{sha: $s, command: $c, verdict: $v,
    exit: (if $v == "pass" then 0 else 2 end),
    why: (if $v == "pass" then [] else ["not run or failed: a.sh"] end), units: null}' >"$rec"
}
refuses "no record" "cos-evidence: a: verify: no record; run cos verify"
record "make test" fail
refuses "failed record" "cos-evidence: a: verify: not run or failed: a.sh; run cos verify"
record "make ci" pass
refuses "record for another command" "cos-evidence: a: verify: for another command; run cos verify"
# A passing record of another head, copied to where cos verify writes this one's.
record "make test" pass 2222222222222222222222222222222222222222
refuses "record for another head" "cos-evidence: a: verify: for another head; run cos verify"
# A run at the head holds its marker's lock: this shell's fd 8, locked by a python that has exited.
exec 8>>"${rec%.json}.running"
python3 -c 'import fcntl; fcntl.flock(8, fcntl.LOCK_EX | fcntl.LOCK_NB)'
refuses "run in progress" "cos-evidence: a: verify: running; run cos verify"
exec 8>&-
record "make test" pass
got=$("$root/bin/cos-evidence" a) || fail "passing record: exited $?"
[[ $got == "ok a: 2 criteria pass at $sha
verify: make test passed at 1111111 ($rec)
unverified: brief check: $sha is not a commit in $wt
review waived by driver: doc-only
unverified: rules: a has no brief
review: bin/x:12: the retry loop ends on the first error
unproven: not run on Linux" ]] || fail "passing record: got '$got'"
echo 2222222222222222222222222222222222222222 >"$tmp/head"
refuses "passing record, not at the PR head" "cos-evidence: a: stale: evidence at $sha, PR head 2222222222222222222222222222222222222222
cos-evidence: a: verify: no record; run cos verify"
echo "$sha" >"$tmp/head"
rm -r "$COS_STATE/verify"
task

# The rules list: for a task with a brief, the brief check's file at the PR head names each rule the diff adds or
# changes, and the evidence carries each UNASKED one by its id.
bcf="$wt/.cos/brief-check/$sha.md" bcn=".cos/brief-check/$sha.md"
retask ".fields.brief = \"$tmp/brief a.md\""
briefcheck() {  # briefcheck <Rules line>...: the brief check's file at the PR head, with those lines under Rules
  mkdir -p "${bcf%/*}"
  printf '%s\n' "# sha: $sha" "" "## Rules" "$@" "" "## Writers" "- .fields.state: bin/x:9 now sets done" \
    "## Deleting paths" "(none)" >"$bcf"
}
rules() {  # rules <case>: the run passes, and its rules lines are the ones after the case
  got=$("$root/bin/cos-evidence" a) || fail "$1: exited $?"
  [[ $(grep -E '^(unverified: )?(rules|unasked): ' <<<"$got") == "$2" ]] || fail "$1: got '$got'"
}
briefcheck '- R1: a retry waits 2s | asked by: "retry a 503 | once"' "- R2: a 404 drops the row | UNASKED"
evidence
refuses "an UNASKED rule the evidence lacks" "cos-evidence: a: rules: the evidence's rules lack UNASKED R2: a 404 drops the row"
# Matched by id, never by text: an entry with R2's text under another id carries nothing.
evidence '.rules = [{id: "R1", rule: "a 404 drops the row", decision: "assumption"}]'
refuses "an UNASKED rule's text under another id" "cos-evidence: a: rules: the evidence's rules lack UNASKED R2: a 404 drops the row"
evidence '.rules = [{id: "R2", rule: "a 404 drops the row", decision: "assumption"}]'
got=$("$root/bin/cos-evidence" a) || fail "an UNASKED rule the evidence carries: exited $?"
[[ $got == "ok a: 2 criteria pass at $sha
unverified: brief check: $sha is not a commit in $wt
review waived by driver: doc-only
rules: 1 asked, 1 unasked
unasked: R2 (assumption): a 404 drops the row
review: bin/x:12: the retry loop ends on the first error
unproven: not run on Linux" ]] || fail "an UNASKED rule the evidence carries: got '$got'"
# Many rules read in linear time: 200 UNASKED rules, each carried, pass in seconds on macOS's bash 3.2.
mapfile_rows=() i=0
while (( i < 200 )); do i=$((i + 1)) mapfile_rows+=("- R$i: rule number $i of a long brief check | UNASKED"); done
briefcheck "${mapfile_rows[@]}"
evidence '.rules = [range(1; 201) | {id: "R\(.)", rule: "x", decision: "assumption"}]'
start=$SECONDS
got=$("$root/bin/cos-evidence" a) || fail "200 rules: exited $?"
grep -qx "rules: 0 asked, 200 unasked" <<<"$got" || fail "200 rules: got '$got'"
(( SECONDS - start < 20 )) || fail "200 rules: took $((SECONDS - start))s"
briefcheck "- R2: a 404 from the API drops the row | UNASKED" "- R3: an empty page ends the sync | UNASKED"
evidence '.rules = [{id: "R2", rule: "a 404 drops the row", decision: "asked #12"},
  {id: "R3", rule: "an empty page ends the sync", decision: "removed"}]'
# A rule removed from the diff is gone from the next brief check: one it still names is no removal.
refuses "a removed rule the brief check still names" "cos-evidence: a: rules: R3 is removed in the evidence, yet the brief \
check at 1111111 still names it UNASKED: an empty page ends the sync"
briefcheck "- R2: a 404 from the API drops the row | UNASKED"
rules "the brief check rewords R2, the evidence keeps its id" "rules: 0 asked, 1 unasked
unasked: R2 (asked #12): a 404 from the API drops the row"
# An UNASKED rule that deletes or overwrites stored data is marked so; the mark is no part of its text.
briefcheck "- R2: a 404 from the API drops the row | UNASKED, deletes data"
rules "a rule marked as deleting data" "rules: 0 asked, 1 unasked
unasked: R2 (asked #12): a 404 from the API drops the row"
for row in "- R2: a 404 drops the row | UNASKED, deletes" "- R2: a 404 drops the row | UNASKED,deletes data" \
  '- R2: a 404 drops the row | asked by: "retry a 503", deletes data'; do  # the mark ends an UNASKED line alone
  briefcheck "$row"
  refuses "a Rules line '$row'" "cos-evidence: a: rules: $bcn has a Rules line that is neither (none), \
- R<n>: <rule> | asked by: \"<line>\" nor - R<n>: <rule> | UNASKED[, deletes data]: $row"
done
briefcheck "(none)"
evidence
rules "no rule" "rules: 0 asked, 0 unasked"
# A second `## Rules` line, fenced or not, could hide a rule: the file holds one alone.
printf '%s\n' "# sha: $sha" "## Rules" "(none)" "## Writers" '```' "## Rules" "- R9: an example | UNASKED" '```' \
  "## Deleting paths" "(none)" >"$bcf"
refuses "a fenced example under Writers with its own ## Rules" "cos-evidence: a: rules: $bcn holds more than one ## Rules line"
printf '%s\n' "# sha: $sha" "## Rules" "(none)" "## Rules" "- R2: a 404 drops the row | UNASKED" "## Writers" "(none)" \
  "## Deleting paths" "(none)" >"$bcf"
refuses "a second ## Rules" "cos-evidence: a: rules: $bcn holds more than one ## Rules line
cos-evidence: a: rules: $bcn's heading after Rules is ## Rules, not ## Writers"
printf '%s\n' "# sha: $sha" "## Rules " "(none)" "## Rules" "- R2: a 404 drops the row | UNASKED" "## Writers" "(none)" \
  "## Deleting paths$(printf '\r')" "(none)" >"$bcf"
refuses "a second ## Rules, the first with a trailing blank" "cos-evidence: a: rules: $bcn holds more than one ## Rules line
cos-evidence: a: rules: $bcn's heading after Rules is ## Rules, not ## Writers"
nbsp=$(printf '\302\240')
for row in "- R2: a 404 drops the row | asked by: \"$nbsp\"" "- R2: $nbsp | UNASKED"; do  # a no-break space is no text
  briefcheck "$row"
  refuses "a Rules line whose text is a no-break space: $row" "cos-evidence: a: rules: $bcn has a Rules line that is \
neither (none), - R<n>: <rule> | asked by: \"<line>\" nor - R<n>: <rule> | UNASKED[, deletes data]: $row"
done
printf '%s\n' "# sha: $sha" "## Rules" "- R2: a 404 drops the row | asked by: \"$(printf '\001')\"" "## Writers" "(none)" \
  "## Deleting paths" "(none)" | tr '\001' '\000' >"$bcf"
refuses "a citation of a NUL alone" "cos-evidence: a: rules: $bcn has a Rules line that is neither (none), - R<n>: \
<rule> | asked by: \"<line>\" nor - R<n>: <rule> | UNASKED[, deletes data]: - R2: a 404 drops the row | asked by: \"\\x00\""
printf '%s\n' "# sha: $sha" "## Rules" "- R2: a 404$(printf '\001') drops the row | UNASKED" "## Writers" "(none)" \
  "## Deleting paths" "(none)" | tr '\001' '\000' >"$bcf"
refuses "a NUL inside rule text" "cos-evidence: a: rules: $bcn has a Rules line that is neither (none), - R<n>: \
<rule> | asked by: \"<line>\" nor - R<n>: <rule> | UNASKED[, deletes data]: - R2: a 404\\x00 drops the row | UNASKED"
esc=$(printf '\033[0m')
for row in "- R2: a 404 drops the row | asked by: \"$esc\"" "- R2: $esc | UNASKED"; do  # a terminal escape is no text
  briefcheck "$row"
  refuses "a terminal escape in a Rules line: $row" "cos-evidence: a: rules: $bcn has a Rules line that is neither \
(none), - R<n>: <rule> | asked by: \"<line>\" nor - R<n>: <rule> | UNASKED[, deletes data]: ${row//$'\033'/\\x1b}"
done
briefcheck "- R2: $(printf '\342\200\213') | UNASKED"
refuses "rule text of a zero-width space" "cos-evidence: a: rules: $bcn has a Rules line that is neither (none), \
- R<n>: <rule> | asked by: \"<line>\" nor - R<n>: <rule> | UNASKED[, deletes data]: - R2: $(printf '\342\200\213') | UNASKED"
printf '%s\n' "# sha: $sha" "## Rules" "(none)" "## Writers$(printf '\001')" "- R2: a 404 drops the row | UNASKED" \
  "## Writers" "(none)" "## Deleting paths" "(none)" | tr '\001' '\000' >"$bcf"
refuses "a NUL after a ## Writers that ends Rules" "cos-evidence: a: rules: $bcn's heading after Rules is ## Writers\\x00, \
not ## Writers"
printf '%s\n' "# sha: $sha" "## Rules" "- R2: a 404 drops the row | UNASKED" "## Writers" "(none)" \
  "## Deleting paths$nbsp" "(none)" >"$bcf"
evidence '.rules = [{id: "R2", rule: "x", decision: "assumption"}]'
(unset LC_ALL; LANG=en_US.UTF-8 refuses "a no-break space after ## Deleting paths, LANG set" \
  "cos-evidence: a: rules: $bcn lacks its ## Deleting paths line")
evidence
for lc in C en_US.UTF-8; do  # a no-break space is no blank to either reader, in any locale
  printf '%s\n' "# sha: $sha" "## Rules" "(none)" "## Rules$(printf '\302\240')" "- R2: a 404 drops the row | UNASKED" \
    "## Writers" "(none)" "## Deleting paths" "(none)" >"$bcf"
  LC_ALL=$lc refuses "a no-break space after a ## Rules ($lc)" "cos-evidence: a: rules: $bcn's heading after Rules is \
## Rules$(printf '\302\240'), not ## Writers"
done
briefcheck "(none)"
printf '%s\n' "## Writers" "- caf$(printf '\351').py:1 now x" >>"$bcf"
LC_ALL=C refuses "a byte that is no UTF-8, in the C locale" "cos-evidence: a: rules: $bcn is not UTF-8"
briefcheck "- R2: a 404 drops the row $(printf '\364\220\200\200') | UNASKED"
evidence '.rules = [{id: "R2", rule: "x", decision: "assumption"}]'
LC_ALL=C refuses "a code point past U+10FFFF" "cos-evidence: a: rules: $bcn is not UTF-8
cos-evidence: a: rules: $bcn has a Rules line that is neither (none), - R<n>: <rule> | asked by: \"<line>\" nor - R<n>: \
<rule> | UNASKED[, deletes data]: - R2: a 404 drops the row \\udcf4\\udc90\\udc80\\udc80 | UNASKED"
evidence
briefcheck $'- R2: a 404 drops the row | UNASKED \r'
evidence '.rules = [{id: "R2", rule: "a 404 drops the row", decision: "assumption"}]'
rules "trailing blanks and a CR" "rules: 0 asked, 1 unasked
unasked: R2 (assumption): a 404 drops the row"
evidence
rm "$bcf"
refuses "no brief check file" "cos-evidence: a: rules: $bcn is missing"
# A worktree that is gone holds no brief check; the evidence, kept outside it, is still read.
cp "$ev" "$tmp/evidence.json"
retask ".fields.worktree = \"$tmp/gone\" | .fields.evidence = \"$tmp/evidence.json\""
refuses "a worktree that is gone" "cos-evidence: a: rules: worktree $tmp/gone is gone"
retask ".fields.worktree = \"$wt\" | .fields.evidence = \".cos/evidence.json\""
briefcheck "(none)"
{ echo "# sha: 2222222222222222222222222222222222222222"; tail -n +2 "$bcf"; } >"$tmp/b" && mv "$tmp/b" "$bcf"
refuses "a brief check file for another head" "cos-evidence: a: rules: $bcn is for another head, not 1111111; rerun the brief check"
for header in "## Rules" "## Writers" "## Deleting paths"; do
  briefcheck "(none)"
  grep -vxF "$header" "$bcf" >"$tmp/b" && mv "$tmp/b" "$bcf"
  want="cos-evidence: a: rules: $bcn lacks its $header line"
  # With no Writers header, the Writers lines read as more Rules lines.
  [[ $header != "## Writers" ]] || want+="
cos-evidence: a: rules: $bcn has a Rules line that is neither (none), - R<n>: <rule> | asked by: \"<line>\" nor - R<n>: \
<rule> | UNASKED[, deletes data]: - .fields.state: bin/x:9 now sets done
cos-evidence: a: rules: $bcn's heading after Rules is ## Deleting paths, not ## Writers"
  refuses "a brief check file with no $header" "$want"
done
# A citation is a quoted line of the brief or ticket with something in it: an empty or blank quote, or none, is refused.
for line in "- R3 an empty page ends the sync | UNASKED" "- R3: an empty page ends the sync" "- R3: | UNASKED" \
  "- 3: an empty page ends the sync | UNASKED" "none" '- R1: a retry waits 2s | asked by: ""' \
  '- R1: a retry waits 2s | asked by: " "' "- R1: a retry waits 2s | asked by: intended"; do
  briefcheck "$line"
  refuses "a Rules line '$line'" "cos-evidence: a: rules: $bcn has a Rules line that is neither (none), \
- R<n>: <rule> | asked by: \"<line>\" nor - R<n>: <rule> | UNASKED[, deletes data]: $line"
done
briefcheck "- R1: a retry waits 2s | asked by:   "
refuses "a Rules line citing blanks" "cos-evidence: a: rules: $bcn has a Rules line that is neither (none), \
- R<n>: <rule> | asked by: \"<line>\" nor - R<n>: <rule> | UNASKED[, deletes data]: - R1: a retry waits 2s | asked by:"
briefcheck
refuses "a Rules section with no line" "cos-evidence: a: rules: $bcn's Rules hold neither (none) nor a rule line"
# One id names one rule: a second Rules line under it, or a second entry in the evidence, is refused.
briefcheck '- R1: a retry waits 2s | asked by: "retry a 503 | once"' "- R1: a 404 drops the row | UNASKED"
evidence '.rules = [{id: "R1", rule: "a 404 drops the row", decision: "assumption"}]'
refuses "an id on two Rules lines" "cos-evidence: a: rules: $bcn names R1 on more than one Rules line"
briefcheck "- R2: a 404 drops the row | UNASKED"
evidence '.rules = [{id: "R2", rule: "a 404 drops the row", decision: "assumption"},
  {id: "R2", rule: "a 404 drops the row", decision: "removed"}]'
refuses "an id in two of the evidence's rules" "cos-evidence: a: rules: the evidence's rules hold R2 more than once"
# A held task's rules list is checked for its shape.
briefcheck "(none)"
for bad in '{}' '[1]' '[{id: "R2", rule: "x"}]' '[{id: 2, rule: "x", decision: "assumption"}]' \
  '[{id: "R2", rule: "x", decision: "maybe"}]' '[{id: "R2", rule: "x", decision: "asked"}]' \
  '[{id: "R2", rule: "x", decision: "assumption\n"}]' '[{id: "", rule: "x", decision: "assumption"}]' \
  '[{id: "r2", rule: "x", decision: "assumption"}]' null; do
  evidence ".rules = $bad"
  refuses "rules $bad" "cos-evidence: a: rules: needs a list of {id, rule, decision}, each a string, its id R<n>, its \
decision asked <item>, assumption or removed"
done
# Rules after another heading, as behind a fenced example that holds a Rules of its own; a rule of blanks; (none)
# beside a rule; a removed id still cited.
printf '%s\n' "# sha: $sha" "## Writers" '```' "## Rules" "(none)" "## Writers" '```' "## Deleting paths" "(none)" \
  "## Rules" "- R2: a 404 drops the row | UNASKED" >"$bcf"
evidence
refuses "Rules after another heading" "cos-evidence: a: rules: $bcn holds more than one ## Rules line
cos-evidence: a: rules: $bcn's first heading is ## Writers, not ## Rules
cos-evidence: a: rules: $bcn's Rules hold neither (none) nor a rule line"
briefcheck "- R2:    | UNASKED"
refuses "a rule of blanks" "cos-evidence: a: rules: $bcn has a Rules line that is neither (none), - R<n>: <rule> | \
asked by: \"<line>\" nor - R<n>: <rule> | UNASKED[, deletes data]: - R2:    | UNASKED"
briefcheck "(none)" '- R1: a retry waits 2s | asked by: "retry a 503"'
refuses "(none) beside a rule" "cos-evidence: a: rules: $bcn's Rules hold (none) beside rule lines"
briefcheck '- R1: a retry waits 2s | asked by: "retry a 503"'
evidence '.rules = [{id: "R1", rule: "a retry waits 2s", decision: "removed"}]'
refuses "a removed id the brief check still cites" "cos-evidence: a: rules: R1 is removed in the evidence, yet the brief \
check at 1111111 still names it"
evidence
# A task with no brief is held to no brief check: no file is read, nor the evidence's rules, which may hold anything.
briefcheck "- R2: a 404 drops the row | UNASKED"
evidence '.rules = ["legacy note"]'
retask 'del(.fields.brief)'
rules "a task with no brief" "unverified: rules: a has no brief"
# A brief is a non-empty string, as cos queue reads it: a stored number is none.
retask '.fields.brief = 0'
rules "a brief stored as a number" "unverified: rules: a has no brief"
# The reader gets the brief as JSON, so one of a newline alone, which $(...) would strip to none, holds the task.
evidence
retask '.fields.brief = "\n"'
refuses "a brief of one newline" "cos-evidence: a: rules: the evidence's rules lack UNASKED R2: a 404 drops the row"
for arg in brief.md NaN Infinity -Infinity; do
  status=0
  python3 "$root/bin/briefcheck.py" "$arg" '"x"' "$sha" >/dev/null 2>&1 || status=$?
  [[ $status == 2 ]] || fail "a brief that is no JSON ($arg): exited $status, want 2"
done
# A worktree that ends in a newline is read whole, as cos queue reads it: never the sibling without the newline, which
# holds the head's brief check here (the evidence kept outside both).
jq --arg w "$wt"$'\n' --arg e "$ev" '.fields.worktree = $w | .fields.evidence = $e' "$tmp/task.json" >"$tmp/t" &&
  mv "$tmp/t" "$tmp/task.json"
refuses "a worktree ending in a newline" "cos-evidence: a: rules: worktree $wt\\x0a is gone"
# A jq that fails while it reads the worktree is no worktree: never the path its output names with a dot cut off.
# Its other calls run the jq after its own directory, which it takes off PATH (cos/shims/next-path.sh): the path
# `command -v jq` prints may be a shim that searches PATH again and finds this stub, forever.
mkdir "$tmp/badjq"
printf '%s\n' '#!/bin/sh' '[ "$1 $2" = "-j .fields.worktree | strings" ] && { printf "%s." "$WT_SEEN"; exit 5; }' \
  '. "$NEXT_PATH"' 'exec "$bin" "$@"' >"$tmp/badjq/jq"
chmod +x "$tmp/badjq/jq"
PATH="$tmp/badjq:$PATH" NEXT_PATH="$root/shims/next-path.sh" WT_SEEN="$wt" refuses "a jq that fails on the worktree" \
  "cos-evidence: a: its worktree could not be read"
# A worktree stored as no string is none, as cos queue reads it: never a directory named after it.
retask '.fields.worktree = 7'
out=$("$root/bin/cos-evidence" a 2>&1) && fail "a worktree stored as a number: passed"
[[ $out == "cos-evidence: a: needs fields pr, worktree and evidence" ]] || fail "a worktree stored as a number: '$out'"
rm -r "${bcf%/*}"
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
# Any spelling of the task PR's key names it, as the exact URL does: owner and repo in capitals, a trailing slash.
evidence
want=$("$root/bin/cos-evidence" a 2>&1; echo "exit $?")
for spelled in https://github.com/O/R/pull/1 https://github.com/o/r/pull/1/; do
  evidence ".pr = \"$spelled\""
  got=$("$root/bin/cos-evidence" a 2>&1; echo "exit $?")
  [[ $got == "$want" ]] || fail "evidence spelled $spelled: got '$got', want '$want'"
done

evidence
rm "$tmp/head"
refuses "gh fails" "cos-evidence: a: change: no read of $pr"
echo "$sha" >"$tmp/head"

task ""
refuses "no evidence field" "cos-evidence: a: needs fields pr, worktree and evidence"
task "" "" done
refuses "done task" "cos-evidence: a: no open task"
rm "$tmp/task.json"
refuses "unknown task" "cos-evidence: a: no open task"
for args in "" "a b" "--strict a" "--x a"; do
  # shellcheck disable=SC2086
  [[ $("$root/bin/cos-evidence" $args 2>&1 || true) == "cos-evidence: usage: cos evidence <task>" ]] ||
    fail "usage: '$args'"
done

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

# End to end: the record cos verify writes at the head passes; it fetches the base from origin, here for this alone.
jq '.fields.check = "echo checked"' "$tmp/task.json" >"$tmp/t" && mv "$tmp/t" "$tmp/task.json"
git init -q --bare "$tmp/origin.git"
git -C "$wt" push -q "$tmp/origin.git" HEAD:refs/heads/main
git -C "$wt" remote add origin "$tmp/origin.git"
"$root/bin/verify.py" a >/dev/null || fail "cos verify: exited $?"
git -C "$wt" remote remove origin
got=$("$root/bin/cos-evidence" a) || fail "cos verify's record: exited $?"
[[ $(sed -n 2p <<<"$got") == "verify: echo checked passed at ${sha:0:7} ($COS_STATE/verify/$sha.json)" ]] ||
  fail "cos verify's record: got '$got'"

# An answer at an older head stands when each commit since on the head's first-parent line is a merge of the PR's base
# commit (baseRefOid), or an ancestor of it, and git's merge of its parents (covers.py): a conflict
# beside the change, resolved keeping both, too; not a merge with an edit of its own (a space dropped too), one that
# commits its conflict, a merge of another branch (whatever the local origin/main holds), a commit of the lead's own
# under a base merge, a head that dropped the reviewed commit, an answer at the head's second parent, nor one at a
# commit the worktree lacks. A base commit the worktree lacks fails git: no verdict.
retask 'del(.fields.check, .fields.review_waived) | .history = []'
g() { git -C "$wt" -c commit.gpgsign=false -c user.name=t -c user.email=t@t "$@"; }
tree() {  # tree <f> <g>: a tree of the files f and g, holding those texts
  printf '100644 blob %s\tf\n100644 blob %s\tg\n' "$(printf '%s' "$1" | g hash-object -w --stdin)" \
    "$(printf '%s' "$2" | g hash-object -w --stdin)" | g mktree
}
at() {  # at <commit> <base>: the PR head and base commit, and the evidence at that head
  echo "$1" >"$tmp/head"
  echo "$2" >"$tmp/base"
  evidence "$cites | .sha = \"$1\""
}
passes() {  # passes <case> <head> <base>: the answer at $change is that head's independent review
  at "$2" "$3"
  got=$("$root/bin/cos-evidence" a | sed -n 3p) || fail "$1: exited $?"
  [[ $got == "independent review: reviewer th-9 (gpt-6.2-astra) at ${change:0:7}" ]] || fail "$1: got '$got'"
}
fork=$(g commit-tree -m fork "$(tree $'1\n2\n3\n4\n5\n' $'x\n')")
change=$(g commit-tree -p "$fork" -m change "$(tree $'1\nA B\n3\n4\n5\n' $'x\n')")
base=$(g commit-tree -p "$fork" -m "main moves" "$(tree $'1\n2\n3\n4\n5\n' $'y\n')")
merged=$(g commit-tree -p "$change" -p "$base" -m "merge main" "$(tree $'1\nA B\n3\n4\n5\n' $'y\n')")
next=$(g commit-tree -p "$base" -m "main edits two lines below the change" "$(tree $'1\n2\n3\nFOUR\n5\n' $'y\n')")
merged2=$(g commit-tree -p "$merged" -p "$next" -m "merge main" "$(tree $'1\nA B\n3\nFOUR\n5\n' $'y\n')")
evil=$(g commit-tree -p "$change" -p "$base" -m "merge main" "$(tree $'1\nA B\n3\n4\n5\n' $'y\nan edit\n')")
spaced=$(g commit-tree -p "$change" -p "$base" -m "merge main" "$(tree $'1\nAB\n3\n4\n5\n' $'y\n')")
clash=$(g commit-tree -p "$fork" -m "main edits the changed line" "$(tree $'1\nTWO\n3\n4\n5\n' $'x\n')")
marked=$(g commit-tree -p "$change" -p "$clash" -m "merge main" "$(g merge-tree --write-tree "$change" "$clash" | head -n 1)")
other=$(g commit-tree -p "$fork" -m "another branch" "$(tree $'1\n2\n3\n4\n5\n' $'z\n')")
mixed=$(g commit-tree -p "$change" -p "$other" -m "merge it" "$(tree $'1\nA B\n3\n4\n5\n' $'z\n')")
own=$(g commit-tree -p "$change" -m fix "$(tree $'1\nA B\nTHREE\n4\n5\n' $'x\n')")
buried=$(g commit-tree -p "$own" -p "$base" -m "merge main" "$(tree $'1\nA B\nTHREE\n4\n5\n' $'y\n')")
onbase=$(g commit-tree -p "$change" -m "main takes the change" "$(tree $'1\nA B\n3\n4\n5\n' $'x\n')")
second=$(g commit-tree -p "$fork" -p "$change" -m "merge it" "$(g merge-tree --write-tree "$fork" "$change" | head -n 1)")
dropped=$(g commit-tree -p "$change" -m "a fix the head lacks" "$(tree $'1\nA B\n3\n4\n5\n6\n' $'x\n')")
reviewed "{model: \"gpt-6.2-astra\", head: \"$change\"}"
passes "a base merge since the answer" "$merged" "$base"
passes "two base merges since, one of a base edit two lines below the change" "$merged2" "$next"
passes "a merge of an older base commit" "$merged" "$next"
below=$(g commit-tree -p "$fork" -m "main edits the line below the change" "$(tree $'1\n2\nTHREE\n4\n5\n' $'x\n')")
g merge-tree --write-tree "$change" "$below" >/dev/null && fail "main's edit below the change merges with no conflict"
resolved=$(g commit-tree -p "$change" -p "$below" -m "merge main" "$(tree $'1\nA B\nTHREE\n4\n5\n' $'x\n')")
passes "a base merge that resolves a conflict beside the change, keeping both" "$resolved" "$below"
at "$evil" "$base"
refuses "an edit inside the base merge since the answer" "$(none claude "${evil:0:7}")"
at "$spaced" "$base"
refuses "a space dropped inside the base merge since the answer" "$(none claude "${spaced:0:7}")"
at "$marked" "$clash"
refuses "a base merge that commits its conflict" "$(none claude "${marked:0:7}")"
g update-ref refs/remotes/origin/main "$other"
at "$mixed" "$base"
refuses "a merge of a branch the base lacks, which the local origin/main holds" "$(none claude "${mixed:0:7}")"
at "$own" "$base"
refuses "a commit of the lead's own since the answer" "$(none claude "${own:0:7}")"
at "$buried" "$base"
refuses "a commit of the lead's own under a base merge" "$(none claude "${buried:0:7}")"
at "$merged" 2222222222222222222222222222222222222222
unjudged "a base commit the worktree lacks" "${change:0:7}" rev-parse
at "$second" "$onbase"
refuses "an answer at the head's second parent, not on its first-parent line" "$(none claude "${second:0:7}")"
reviewed "{model: \"gpt-6.2-astra\", head: \"$dropped\"}"
at "$merged" "$base"
refuses "an answer at a commit the head dropped" "$(none claude "${merged:0:7}")"
reviewed "{model: \"gpt-6.2-astra\", head: \"2222222222222222222222222222222222222222\"}"
refuses "an answer at a commit the worktree lacks" "$(none claude "${merged:0:7}")"
# GitHub's base commit is the one the answer is judged against: a merge of main from before main's commit that edits the
# changed line is no merge of that commit.
reviewed "{model: \"gpt-6.2-astra\", head: \"$change\"}"
at "$merged" "$clash"
refuses "a base merge judged against a later base commit that edits the changed line" "$(none claude "${merged:0:7}")"
echo "cos-evidence: ok"
