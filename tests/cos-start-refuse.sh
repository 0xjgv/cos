#!/usr/bin/env bash
. "$(dirname "$0")/cos-start.bash"

for bad in bad_name Upper -dash; do
  refuses "bad name $bad" "cos-start: lead name must be 1-64 lowercase letters, digits and hyphens: '$bad'" "$bad" "${ok_args[@]}"
done
refuses "the chief's name" "cos-start: lead name driver is the chief's ledger name: pick another" driver "${ok_args[@]}"
printf '%s\n' '{"id":"req-7","state":"todo","lead":null,"fields":{"kind":"request","from":"human","text":"T"}}' >"$tmp/tasks/req-7.json"
refuses "a request" "cos-start: req-7 is a request: start a task for it, then ledger set <task> request=req-7" req-7 "${ok_args[@]}"
rm "$tmp/tasks/req-7.json"
touch "$tmp/ledger-down"
refuses "ledger down" "cos-start: ledger show a failed" a "${ok_args[@]}"
rm "$tmp/ledger-down"
refuses "no brief" "cos-start: no brief file: $tmp/nope.md" a --repo "$repo" --branch feat-a --title T --brief "$tmp/nope.md" --done D
# A brief out of the spec's shape refuses before any change, under --dry-run too: a line per problem, then the template.
template='A brief holds these four sections, spelled so, in any order among any others:
## Goal
<the outcome, in a line or more>
## Done criteria
- <criterion> proof: <the command, test or capture that shows it met>
## Open choices
- <choice> default: <what the lead builds on> decides: <lead, chief or human>
(or `(none)` alone when there is no open choice)
## Scope
<the branch, base and worktree; what is the lead'"'"'s and what is not>
files: <each repo-relative file or directory the lead changes, split by spaces or commas; indented lines go on>'
goal="Ship it." done_ok="- It works. proof: a test." none="(none)"
# spec_refuses <label> <problem lines>, the brief on stdin.
spec_refuses() {
  local label=$1 problems=$2 dry
  cat >"$tmp/brief s.md"
  for dry in "" --dry-run; do
    refuses "$label${dry:+, dry run}" "$(sed "s#^#$tmp/brief s.md: #" <<<"$problems")
$template" s --repo "$repo" --branch feat-s --title T --brief "$tmp/brief s.md" --done D ${dry:+"$dry"}
  done
}
brief_of - "$done_ok" "$none" "$scope" | spec_refuses "no goal" 'no "## Goal" heading'
brief_of "$goal" - "$none" "$scope" | spec_refuses "no done criteria" 'no "## Done criteria" heading'
brief_of "$goal" "$done_ok" - "$scope" | spec_refuses "no open choices" 'no "## Open choices" heading'
brief_of "$goal" "$done_ok" "$none" - | spec_refuses "no scope" 'no "## Scope" heading'
brief_of - "$done_ok" "$none" - | spec_refuses "no goal, no scope" 'no "## Goal" heading
no "## Scope" heading'
{ brief_of "$goal" - "$none" "$scope"; printf '## Done when\n%s\n' "$done_ok"; } |
  spec_refuses "done when" 'no "## Done criteria" heading ("## Done when" is not it)'
brief_of "" "$done_ok" "$none" "$scope" | spec_refuses "empty goal" '"## Goal" is empty'
brief_of "$goal" "$done_ok" "$none" "" | spec_refuses "empty scope" '"## Scope" is empty'
brief_of "$goal" "It works." "$none" "$scope" | spec_refuses "no done item" '"## Done criteria" lists no item ("- " or "<n>. ")'
brief_of "$goal" "$done_ok"$'\n2. It is fast.' "$none" "$scope" |
  spec_refuses "done item without proof" 'done criterion 2 has no "proof:" text: It is fast.'
brief_of "$goal" "$done_ok" "- Where it lives. decides: lead" "$scope" |
  spec_refuses "choice without default" 'open choice 1 has no "default:" text: Where it lives. decides: lead'
brief_of "$goal" "$done_ok" "- Where it lives. default: cos/bin. decides: me" "$scope" |
  spec_refuses "choice without a decider" 'open choice 1 has no "decides:" lead, chief or human: Where it lives. default: cos/bin. decides: me'
for deciders in "lead|chief|human" "lead/human"; do
  brief_of "$goal" "$done_ok" "- Where it lives. default: cos/bin. decides: $deciders" "$scope" |
    spec_refuses "choice deciding $deciders" "open choice 1 has no \"decides:\" lead, chief or human: Where it lives. default: cos/bin. decides: $deciders"
done
brief_of "$goal" "$done_ok" $'(none)\n- Where it lives. default: cos/bin. decides: lead' "$scope" |
  spec_refuses "(none) beside a choice" '"## Open choices" holds (none) beside choices: write (none) alone, or the choices alone'
brief_of "$goal" "- It works. proof:  " "$none" "$scope" |
  spec_refuses "blank proof" 'done criterion 1 has no "proof:" text: It works. proof:  '
brief_of "$goal" "$done_ok" "- Where it lives. default:  decides: lead" "$scope" |
  spec_refuses "blank default" 'open choice 1 has no "default:" text: Where it lives. default:  decides: lead'
brief_of "$goal" "- proof: make test" "$none" "$scope" |
  spec_refuses "proof without a criterion" 'done criterion 1 names no criterion before "proof:": proof: make test'
brief_of "$goal" "$done_ok" "- default: 3 decides: lead" "$scope" |
  spec_refuses "default without a choice" 'open choice 1 names no choice before "default:" and "decides:": default: 3 decides: lead'
# The Scope's files: line, the paths cos start compares with open tasks' files, is part of the shape: missing, empty,
# indented, capitalized, inside a fenced block, or naming a path that is absolute, the repo itself or climbs out of
# it, or a glob or placeholder, which matches no file.
for files in "" $'\nfiles:' $'\nfiles: , ``' $'\n  files: a.md' $'\nFiles: a.md' $'\n```\nfiles: a.md\n```'; do
  brief_of "$goal" "$done_ok" "$none" "This repo.$files" | spec_refuses "files line '$files'" '"## Scope" has no "files:" line'
done
brief_of "$goal" "$done_ok" "$none" $'This repo.\nfiles: ok.md, /etc/hosts ../up\n  a/../b . `./`' |
  spec_refuses "bad paths" '"files:" names /etc/hosts, not a path inside the repo
"files:" names ../up, not a path inside the repo
"files:" names a/../b, not a path inside the repo
"files:" names ., not a path inside the repo
"files:" names ./, not a path inside the repo'
brief_of "$goal" "$done_ok" "$none" $'This repo.\nfiles: ok.md src/*.py <path> a?b' |
  spec_refuses "patterns" '"files:" names src/*.py, a glob or placeholder that matches no file: list each path
"files:" names <path>, a glob or placeholder that matches no file: list each path
"files:" names a?b, a glob or placeholder that matches no file: list each path'
# A repairs: line names the merged PR the work repairs: a PR URL as GitHub writes one, never an issue, a compare key,
# PR 0, a URL with more after it or nothing; a brief holds one at most, and a value that does not print is escaped.
for url in https://github.com/o/r/issues/3 "https://github.com/o/r/compare/main...feat#led/t" https://github.com/o/r/pull/0 \
  "https://github.com/o/r/pull/3 extra" ""; do
  brief_of "$goal" "$done_ok" "$none" "$scope"$'\n'"repairs: $url" |
    spec_refuses "repairs '$url'" "\"repairs:\" names ${url:-nothing}, not a PR URL: https://github.com/<owner>/<repo>/pull/<n>"
done
brief_of "$goal" "$done_ok" "$none" "$scope"$'\nrepairs: https://github.com/o/r/pull/4\nrepairs: x\e[2J' |
  spec_refuses "two repairs lines" '"repairs:" names "x\u001b[2J", not a PR URL: https://github.com/<owner>/<repo>/pull/<n>
"## Scope" holds 2 "repairs:" lines: keep the one PR the work repairs'
# A review: line asks for an independent review, so it says why, and it stands in ## Scope outside a fenced block; an
# indented one is none. A nested fence that ends ## Scope early for the reader hides none.
review='"review:" needs a printable reason beside it, in "## Scope", unfenced: indent an example'
brief_of "$goal"$'\nreview: a merge gate' "$done_ok" "$none" "$scope" | spec_refuses "a review line in another section" "$review"
brief_of "$goal" "$done_ok" "$none" "$scope"$'\n````\n```\n# Example\n```\n````\nreview: a merge gate' |
  spec_refuses "a review line after a nested fence" "$review"
brief_of "$goal" "$done_ok" "$none" "$scope"$'\nreview:  ' |
  spec_refuses "a review line with no reason" "$review"
brief_of "$goal" "$done_ok" "$none" "$scope"$'\nreview: x\e[2J' | spec_refuses "a review line with an escape" "$review"
brief_of "$goal" "$done_ok" "$none" "$scope"$'\n```\nreview: a merge gate\n```' |
  spec_refuses "a fenced review line" "$review"
[[ $(wc -l <<<"$template") -le 12 ]] || fail "the template is over 12 lines"
[[ -z $(ls "$tmp/tasks") && $(worktrees) == 1 && ! -e "$tmp/brief s.terms.md" ]] || fail "spec refusals changed state"
# In the shape: a heading inside a fenced block, which is no section, numbered items, a proof on a continuation line,
# a proof and a default of punctuation alone, a fenced block whose lines are no items and one that holds a proof,
# choices with a default and a decider, one followed by a full stop, and a files: line of backticked, ./-led and
# /-ended paths split by commas and spaces, continued on lines indented by a tab or spaces, the same path twice, a
# path that exists nowhere and a route named in brackets, after a fenced block whose files: line is no list.
brief_of $'Ship it, as this log shows:\n```\n## Done criteria\n```' $'1. It works.\n   proof: a test.\n2. It is fast. proof: a timing.\n3. It is empty. proof: []\n4. It lists. proof: this output:\n```\n- First entry\n1. Second\n```\n5. It runs. proof:\n```\nmake test\n```' \
  $'- Where it lives. default: cos/bin. decides: lead\n- Its name.\n  default: spec. decides: human\n- Its args. default: [] decides: chief.' \
  $'This repo.\n```\nfiles: /etc/hosts\n```\nfiles: `cos/bin/`, ./README.md,docs\n\tnew/file.py app/[id]/page.tsx\n  cos/bin/spec.py docs/\nNot a path: this line ends the list.' >"$tmp/brief s.md"
"$root/bin/cos-start" s --repo "$repo" --branch feat-s --title T --brief "$tmp/brief s.md" --done D --dry-run >"$tmp/out" 2>"$tmp/err" ||
  fail "a brief in the shape: $(cat "$tmp/err")"
grep -qE 'repairs=|needs_review=' "$tmp/out" && fail "a brief with no repairs: or review: line recorded one: $(cat "$tmp/out")"
grep -q '^ledger set s .* done_items=5 ' "$tmp/out" || fail "done_items: not recorded: $(cat "$tmp/out")"
# A repairs: line outside a fenced block, after one inside it, goes on the task as repairs=, backticks dropped.
{ cat "$tmp/brief s.md"; printf '%s\n' '```' 'repairs: https://github.com/o/r/pull/1' '  review:' '```' 'repairs: `https://github.com/o/r/pull/7`' 'review: a merge gate'; } >"$tmp/brief r.md"
"$root/bin/cos-start" s --repo "$repo" --branch feat-s --title T --brief "$tmp/brief r.md" --done D --dry-run >"$tmp/out" 2>"$tmp/err" ||
  fail "a brief with a repairs: line: $(cat "$tmp/err")"
grep -q '^ledger set s .* repairs=https://github.com/o/r/pull/7 ' "$tmp/out" || fail "repairs: not recorded: $(cat "$tmp/out")"
grep -qF ' needs_review=a\ merge\ gate ' "$tmp/out" || fail "review: not recorded: $(cat "$tmp/out")"
rm "$tmp/brief s.md" "$tmp/brief r.md" "$tmp/out"
for bad in list rm done prune; do
  refuses "branch $bad" "cos-start: branch name is a wt-impl subcommand: $bad" a --repo "$repo" --branch "$bad" --title T --brief "$tmp/brief a.md" --done D
done
printf 'my notes\n' >"$tmp/brief a.terms.md"
refuses "foreign terms file" "cos-start: $tmp/brief a.terms.md exists without the lead terms: move it" a "${ok_args[@]}"
rm "$tmp/brief a.terms.md"
refuses "not a repo" "cos-start: not a git repo: $tmp/home" a --repo "$tmp/home" --branch feat-a --title T --brief "$tmp/brief a.md" --done D
usage=$("$root/bin/cos-start" --help) || fail "--help: exited $?"
[[ $usage == "usage: cos start <lead> --repo "* ]] || fail "--help: got '$usage'"
[[ $("$root/bin/cos-start" -h) == "$usage" ]] || fail "-h: not the usage"
status=0
got=$("$root/bin/cos-start" 2>&1) || status=$?
[[ $status -eq 2 && $got == "$usage" ]] || fail "no args: exited $status with '$got'"
refuses "missing done" "cos-start: $usage" a --repo "$repo" --branch feat-a --title T --brief "$tmp/brief a.md"
LEDGER_DIR="" refuses "no ledger" "cos-start: LEDGER_DIR is not set" a "${ok_args[@]}"
gone="cos-start: --profile is gone: every lead is the poteto lead; for lean work that needs no PR, use your harness's native subagents"
refuses "--profile" "$gone" a "${ok_args[@]}" --profile tester
refuses "--profile, no name" "$gone" a "${ok_args[@]}" --profile
refuses "--recover --profile" "$gone" --recover a --profile lead
printf '%s\n' '{"id":"job","state":"todo","lead":"alice","fields":{},"history":[]}' >"$tmp/tasks/job.json"
another="cos-start: task job names lead alice: cos start never replaces a task's lead; clear it first (ledger set job lead=) to start job on it"
refuses "another lead" "$another" job "${ok_args[@]}"
refuses "another lead, --recover" "$another" --recover job
rm "$tmp/tasks/job.json"
[[ -z $(ls "$tmp/tasks") && $(worktrees) == 1 ]] || fail "refusals changed state"

seed_ledgers

# Two stalled PRs, as wakes.db holds their last reads.
jq -n 'def url: "https://github.com/o/r/pull/\(.)";
  {tasks: [range(1; 3) as $n | {id: "w\($n)", lead: "w\($n)", state: "review", fields: {pr: ($n | url)}}], leads: 2}' \
  >"$tmp/board"
jq -n 'def url: "https://github.com/o/r/pull/\(.)";
  [range(1; 3) as $n | ["PR", ($n | url), {last: {state: "OPEN", number: $n, title: "PR \($n)", url: ($n | url),
  sha: ("\($n)" * 40), review: "REVIEW_REQUIRED", ready: false, flags: [], updated_at: "2026-01-01T00:00:00Z",
  checks: {rollup: "SUCCESS", pass: 1, failed: [], pending: []}, read_at: "2026-01-01T00:00:00Z"}}]]' |
  python3 -c 'import json, sys; sys.path.insert(0, sys.argv[1]); import wakes
with wakes.write() as tx:
    for row in json.load(sys.stdin):
        tx.put(*row)' "$root/bin"
# held [COS_LOAD_MAX=<cap>] <the start's args>: its refusal at COS_QUEUE_MAX=2, the rerun line keeping each cap set.
held() { local s pre=(); [[ $1 != COS_LOAD_MAX=* ]] || { pre=("$1"); shift; }
  s=$(printf '%q ' COS_QUEUE_MAX=2 ${pre[@]+"${pre[@]}"} "$root/bin/cos-start" "$@")
  printf '%s\n%s' "cos-start: 2 PRs wait on the human (COS_QUEUE_MAX=2): https://github.com/o/r/pull/1 https://github.com/o/r/pull/2" \
    "cos-start: hold a as a promise that fires when one merges or closes, and rerun its line then: ledger request --promise --when 'queue<2' -- 'held: ${s% }'"; }
COS_QUEUE_MAX=2 refuses "queue full" "$(held a "${ok_args[@]}")" a "${ok_args[@]}"
COS_QUEUE_MAX=2 refuses "queue full, dry run" "$(held a "${ok_args[@]}" --dry-run)" a "${ok_args[@]}" --dry-run
# A load cap set for the start stays on the queue hold's rerun line too, so the rerun is held against it.
COS_QUEUE_MAX=2 COS_LOAD_MAX=1 refuses "queue full, a load cap set" "$(held COS_LOAD_MAX=1 a "${ok_args[@]}")" \
  a "${ok_args[@]}"
# The promise it prints is one shell line whose text is the rerun line, a quote in an argument included.
got=$(COS_QUEUE_MAX=2 "$root/bin/cos-start" a --repo "$repo" --branch feat-a --title "Ana's fix" --brief "$tmp/brief a.md" --done D 2>&1) &&
  fail "queue full, a quote: started"
rerun=$(printf '%q ' COS_QUEUE_MAX=2 "$root/bin/cos-start" a --repo "$repo" --branch feat-a --title "Ana's fix" --brief "$tmp/brief a.md" --done D)
eval "set -- ${got##*then: }"
[[ $# -eq 7 && "$1 $2 $3 $4 $5 $6" == "ledger request --promise --when queue<2 --" && $7 == "held: ${rerun% }" ]] ||
  fail "queue full, a quote: the promise reads $# words: $*"
[[ -z $(ls "$tmp/tasks") && $(worktrees) == 1 ]] || fail "queue full: changed state"
COS_QUEUE_MAX=0 refuses "bad cap" "cos-start: COS_QUEUE_MAX must be a whole number from 1: '0'" a "${ok_args[@]}"
COS_QUEUE_MAX=3 "$root/bin/cos-start" a "${ok_args[@]}" --dry-run >/dev/null 2>"$tmp/err" || fail "under the cap: $(cat "$tmp/err")"
rm "$HOME/.local/state/cos/wakes.db" "$tmp/board"  # the machine state root: COS_STATE is unset here

# A start holds while COS_LEADS_MAX (5 by default) open tasks of this ledger have a lead, the board's leads, which the
# promise's leads<N reads too; the queue is empty and the load 0 here, so only this cap can hold it.
# led <task>...: the board with those tasks open, each led by a lead of its name, its own task a todo when it names a.
led() { jq -n '[$ARGS.positional[] | {id: ., lead: ., state: (if . == "a" then "todo" else "active" end), fields: {}}] |
  {tasks: ., leads: length}' --args "$@" >"$tmp/board.cos-chief"; }
# crowded <open> <cap> <N> <the open leads> [COS_*=<cap>...] [<an argument after a's>]: the hold of a's start.
# OTHERS=1: a's own task is open beside them, so the count names the others and the total.
crowded() { local open=$1 cap=$2 n=$3 leads=$4 s pre=() counted="$1 leads are open in this ledger"; shift 4
  [[ -z ${OTHERS-} ]] || counted="$open other leads are open in this ledger, $((open + 1)) with a's own task"
  while [[ ${1-} == COS_*=* ]]; do pre+=("$1"); shift; done
  s=$(printf '%q ' ${pre[@]+"${pre[@]}"} "$root/bin/cos-start" a "${ok_args[@]}" "$@")
  printf '%s\n%s' "cos-start: $counted (COS_LEADS_MAX=$cap): $leads" \
    "cos-start: hold a as a promise that fires when fewer than $n are open, and rerun its line then: ledger request --promise --when 'leads<$n' -- 'held: ${s% }'"; }
# passes <label> [<env>...]: a dry run of a gets past the leads cap and says nothing of it.
passes() { local label=$1; shift
  env "$@" "$root/bin/cos-start" a "${ok_args[@]}" --dry-run >/dev/null 2>"$tmp/err" || fail "$label: $(cat "$tmp/err")"
  ! grep -qe 'leads are open' -e 'open leads' "$tmp/err" || fail "$label: stderr $(cat "$tmp/err")"
}
wts=$(worktrees)
led l1 l2 l3 l4 l5
rm -f "$tmp/argv"
refuses "5 leads open" "$(crowded 5 5 5 'l1 l2 l3 l4 l5')" a "${ok_args[@]}"
refuses "5 leads open, dry run" "$(crowded 5 5 5 'l1 l2 l3 l4 l5' --dry-run)" a "${ok_args[@]}" --dry-run
[[ -z $(ls "$tmp/tasks") && $(worktrees) == "$wts" && ! -e $tmp/argv ]] || fail "5 leads open: changed state"
led l1 l2 l3 l4
passes "4 leads open"
COS_LEADS_MAX=4 refuses "4 leads open, a cap of 4" "$(crowded 4 4 4 'l1 l2 l3 l4' COS_LEADS_MAX=4)" a "${ok_args[@]}"
# Each cap set for the start stays on its rerun line, in the order the caps are checked.
COS_QUEUE_MAX=9 COS_LEADS_MAX=4 COS_LOAD_MAX=9 refuses "4 leads open, every cap set" \
  "$(crowded 4 4 4 'l1 l2 l3 l4' COS_QUEUE_MAX=9 COS_LEADS_MAX=4 COS_LOAD_MAX=9)" a "${ok_args[@]}"
passes "4 leads open, a cap of 5 set" COS_LEADS_MAX=5
for bad in 0 x 05 -1; do
  COS_LEADS_MAX=$bad refuses "bad leads cap $bad" "cos-start: COS_LEADS_MAX must be a whole number from 1: '$bad'" a "${ok_args[@]}"
done
# A rerun of a start that failed half way, its own todo task led by a among the 5, holds against the 4 others alone,
# and its promise's N counts a's task, so one ending lifts both.
echo todo >"$tmp/tasks/a"
led a l1 l2 l3 l4
passes "its own task among 5"
led a l1 l2 l3 l4 l5
refuses "its own task beside 5" "$(OTHERS=1 crowded 5 5 6 'l1 l2 l3 l4 l5')" a "${ok_args[@]}"
led a l1 l2 l3 l4 l5 l6
refuses "its own task beside 6" "$(OTHERS=1 crowded 6 5 6 'l1 l2 l3 l4 l5 l6')" a "${ok_args[@]}"
rm "$tmp/tasks/a"
# A count that cannot be read holds nothing and says why: the board fails, or prints no leads.
led l1 l2 l3 l4 l5
touch "$tmp/leads-down"
"$root/bin/cos-start" a "${ok_args[@]}" --dry-run >/dev/null 2>"$tmp/err" || fail "leads unread: $(cat "$tmp/err")"
[[ $(cat "$tmp/err") == '{"error": "corrupt", "message": "malformed line 3"}
cos-start: the open leads cannot be counted, so the cap of 5 open leads is not checked: ledger board exited 1' ]] ||
  fail "leads unread: stderr $(cat "$tmp/err")"
rm "$tmp/leads-down"
# A warning ledger prints on stderr beside a good board is not part of the board: the cap still holds.
touch "$tmp/leads-warn"
refuses "5 leads open, ledger warns" "$(printf '%s\n%s' 'warning: slow lock' "$(crowded 5 5 5 'l1 l2 l3 l4 l5' --dry-run)")" a "${ok_args[@]}" --dry-run
rm "$tmp/leads-warn"
jq 'del(.leads)' "$tmp/board.cos-chief" >"$tmp/board.new" && mv "$tmp/board.new" "$tmp/board.cos-chief"
"$root/bin/cos-start" a "${ok_args[@]}" --dry-run >/dev/null 2>"$tmp/err" || fail "no leads count: $(cat "$tmp/err")"
[[ $(cat "$tmp/err") == "cos-start: the open leads cannot be counted, so the cap of 5 open leads is not checked: ledger board printed no leads count" ]] ||
  fail "no leads count: stderr $(cat "$tmp/err")"
# The hold and the promise agree on one real ledger: its board refuses the start on leads<5, cos promises judges
# leads<5 not to hold, and one lead ending lets both pass.
real="$tmp/real/cos-chief"
mkdir "$tmp/real"
real_ledger() { PYTHONPATH="${root%/cos}" LEDGER_DIR="$real" LEDGER_AS=driver python3.13 -c 'import sys
from cos.ledger.cli import main; sys.exit(main())' "$@"; }
for n in 1 2 3 4 5; do
  real_ledger new --lead "l$n" -- "l$n" "Lead $n" >/dev/null
  real_ledger set "l$n" state=active >/dev/null
done
real_ledger request --promise --when 'leads<5' -- 'held: a request is no lead' >/dev/null
# judged <term>: what cos promises judges term on the board the stub ledger shows cos start.
judged() { python3 -c 'import json, sys; sys.path.insert(0, sys.argv[1]); import promises, when
print(" ".join(str(promises.judge(t, json.load(open(sys.argv[2])), None)[0]) for t in when.parse(sys.argv[3])))' \
  "$root/bin" "$tmp/board.cos-chief" "$1"; }
real_ledger board --json >"$tmp/board.cos-chief"
got=$("$root/bin/cos-start" a "${ok_args[@]}" --dry-run 2>&1 >/dev/null) && fail "real ledger at the cap: started"
[[ $got == "$(crowded 5 5 5 'l1 l2 l3 l4 l5' --dry-run)" ]] || fail "real ledger at the cap: stderr $got"
term=${got##*--when \'}
term=${term%%\'*}
[[ $(judged "$term") == False ]] || fail "real ledger at the cap: cos promises judges $term to hold"
real_ledger set l1 state=done >/dev/null
real_ledger board --json >"$tmp/board.cos-chief"
passes "real ledger, one lead ended"
[[ $(judged "$term") == True ]] || fail "real ledger, one lead ended: cos promises judges $term not to hold"
rm "$tmp/board.cos-chief"

# A start holds while the 1-minute load is at or over COS_LOAD_MAX (3 by default) a core, 12 on the stub's 4 cores,
# with the promise whose load<N trigger fires below it; a dry run previews it whatever the load.
# loaded <load> <cap> <N> [<the rerun line's prefix>]
loaded() { local s; s=$(printf '%q ' ${4:+"$4"} "$root/bin/cos-start" a "${ok_args[@]}")
  printf '%s\n%s' "cos-start: load $1 on 4 cores is at or over COS_LOAD_MAX=$2 a core ($3)" \
    "cos-start: hold a as a promise that fires when the load drops below $3, and rerun its line then: ledger request --promise --when 'load<$3' -- 'held: ${s% }'"; }
echo 12 >"$tmp/load"
refuses "load at the cap" "$(loaded 12.00 3 12)" a "${ok_args[@]}"
echo 60.56 >"$tmp/load"
# A cap set for the start stays on its rerun line, so the rerun holds against the cap the promise waited on.
COS_LOAD_MAX=2.5 refuses "load over a set cap" "$(loaded 60.56 2.5 10 COS_LOAD_MAX=2.5)" a "${ok_args[@]}"
# N is the cap times the cores exactly, and the hold compares the same N.
echo 3.0078125 >"$tmp/load"
COS_LOAD_MAX=.7515 refuses "load over a cap of 3 decimals" "$(loaded 3.01 .7515 3.006 COS_LOAD_MAX=.7515)" a "${ok_args[@]}"
echo 0.5 >"$tmp/load"
COS_LOAD_MAX=.001 refuses "a tiny cap" "$(loaded 0.50 .001 0.004 COS_LOAD_MAX=.001)" a "${ok_args[@]}"
echo 60.56 >"$tmp/load"
got=$("$root/bin/cos-start" a "${ok_args[@]}" 2>&1) && fail "load over the cap: started"
eval "set -- ${got##*then: }"
[[ $# -eq 7 && "$1 $2 $3 $4 $5 $6" == "ledger request --promise --when load<12 --" ]] ||
  fail "load over the cap: the promise reads $# words: $*"
for n in 12 3.006 0.004; do
  python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import when; when.parse(sys.argv[2])' \
    "$root/bin" "load<$n" || fail "load over the cap: when.py refuses load<$n"
done
[[ -z $(ls "$tmp/tasks") && $(worktrees) == 1 ]] || fail "load over the cap: changed state"
"$root/bin/cos-start" a "${ok_args[@]}" --dry-run >/dev/null 2>"$tmp/err" || fail "load over the cap, dry run: $(cat "$tmp/err")"
COS_LOAD_MAX=0 refuses "bad load cap" "cos-start: COS_LOAD_MAX must be a number above 0 with at most 6 digits before the point and 4 after, the 1-minute load per core: '0'" a "${ok_args[@]}"
COS_LOAD_MAX=3.00001 refuses "bad load cap, 5 decimals" "cos-start: COS_LOAD_MAX must be a number above 0 with at most 6 digits before the point and 4 after, the 1-minute load per core: '3.00001'" a "${ok_args[@]}"
COS_LOAD_MAX=x refuses "bad load cap, x" "cos-start: COS_LOAD_MAX must be a number above 0 with at most 6 digits before the point and 4 after, the 1-minute load per core: 'x'" a "${ok_args[@]}"
# Just under the cap, a start gets past the hold to the branch check below.
echo 11.99 >"$tmp/load"

# A branch is one lead's: an open task in any ledger of this repo (another chief's included) that holds it refuses
# the start, by name; an ended task, another repo's, and this task itself (a rerun) do not.
holds() { jq -n --arg id "$1" --arg s "$2" --arg r "$3" --arg b "$4" '{tasks: [{id: $id, lead: $id, state: $s, fields: {repo: $r, branch: $b}}]}'; }
holds b active "$repo" feat-a >"$tmp/board.cos-sibling"
refuses "branch held in another ledger" \
  "cos-start: branch feat-a of $repo is held by open task b in ledger $tmp/state/cos-sibling: two leads would share one worktree; pick another branch, or end b first" \
  a "${ok_args[@]}"
[[ -z $(ls "$tmp/tasks") && $(worktrees) == 1 ]] || fail "branch held: changed state"
touch "$tmp/board-down.cos-sibling"
rm "$tmp/board.cos-sibling"
refuses "a ledger unread" \
  "cos-start: a ledger's board cannot be read, so whether another task holds branch feat-a of $repo is unknown: $tmp/state/cos-sibling" \
  a "${ok_args[@]}"
rm "$tmp/board-down.cos-sibling"
for free in "b done $repo feat-a" "b active $tmp/elsewhere feat-a" "b active $repo feat-b"; do
  read -r id s r b <<<"$free"
  holds "$id" "$s" "$r" "$b" >"$tmp/board.cos-sibling"
  "$root/bin/cos-start" a "${ok_args[@]}" --dry-run >/dev/null 2>"$tmp/err" || fail "free branch ($free): $(cat "$tmp/err")"
done
# One repo by any path: a task that named the checkout holds the branch for a start from a folder in it.
mkdir "$repo/sub"
holds b active "$repo" feat-a >"$tmp/board.cos-sibling"
refuses "branch held, repo named by a folder in it" \
  "cos-start: branch feat-a of $repo/sub is held by open task b in ledger $tmp/state/cos-sibling: two leads would share one worktree; pick another branch, or end b first" \
  a --repo "$repo/sub" --branch feat-a --title T --brief "$tmp/brief a.md" --done D
rmdir "$repo/sub"
# A crash in the check is no holder.
echo '{"tasks": [1]}' >"$tmp/board.cos-sibling"
got=$("$root/bin/cos-start" a "${ok_args[@]}" --dry-run 2>&1 >/dev/null) && fail "a crashed check: started"
[[ $(tail -n 1 <<<"$got") == "cos-start: cannot check whether another task holds branch feat-a of $repo: effects.py holder failed" ]] ||
  fail "a crashed check: '$got'"
# The branch wt-impl resolves the name to must be free too.
holds b active "$repo" lin-1-thing >"$tmp/board.cos-sibling"
echo lin-1-thing >"$tmp/wt-branch"
spec 'Resolve the name.' >"$tmp/brief c.md"
got=$(start c 2>&1 >/dev/null) && fail "resolved branch held: started"
[[ $got == *"cos-start: branch lin-1-thing of $repo is held by open task b in ledger $tmp/state/cos-sibling"* ]] ||
  fail "resolved branch held: '$got'"
! grep -q '^ledger set c ' "$tmp/log" || fail "resolved branch held: recorded $(cat "$tmp/log")"
git -C "$repo" worktree remove "$repo/.worktrees/lin-1-thing"
git -C "$repo" branch -qD lin-1-thing
rm -f "$tmp/wt-branch" "$tmp/tasks/c" "$tmp/tasks/c.json" "$tmp/log" "$tmp/brief c.md"
rm "$tmp/board.cos-sibling"
holds a active "$repo" feat-a >"$tmp/board.cos-chief"
"$root/bin/cos-start" a "${ok_args[@]}" --dry-run >/dev/null 2>"$tmp/err" || fail "its own task holds the branch: $(cat "$tmp/err")"
rm "$tmp/board.cos-chief"

# An open task of the repo on this ledger that shares a path with the brief's files: line refuses the start before any
# change, under --dry-run too, with a line per task naming the shared paths and their sources, until the lead's
# --after or --beside, or its stored after= or beside=, names it. Another repo's task, an ended one and one that shares
# nothing print nothing; a worktree on a branch no task names prints as other and needs no answer
# (tests/test_overlap.py has each source and rule).
brief_of "$goal" "$done_ok" "$none" $'This repo.\nfiles: README.md src/' >"$tmp/brief o.md"
brief_of "$goal" "$done_ok" "$none" $'This repo.\nfiles: README.md' >"$tmp/brief ob.md"
brief_of "$goal" "$done_ok" "$none" $'This repo.\nfiles: lib/' >"$tmp/brief of.md"
git -C "$repo" worktree add -q -b feat-oc "$repo/.worktrees/feat-oc"
mkdir "$repo/.worktrees/feat-oc/src"
echo x >"$repo/.worktrees/feat-oc/src/x.py"
git -C "$repo" worktree add -q -b wip-o "$repo/.worktrees/wip-o"
echo r >"$repo/.worktrees/wip-o/README.md"
git -C "$repo/.worktrees/wip-o" add README.md
git -C "$repo/.worktrees/wip-o" -c user.name=t -c user.email=t@t commit -q -m wip
# overlapping [<{task: fields} as JSON>]: the board, each task's fields with those added, the lead's own task o among
# it when that names o.
overlapping() { jq -n --arg r "$repo" --arg t "$tmp" --argjson add "${1:-null}" '($add // {}) as $add | {tasks: ([
  {id: "ob", state: "active", fields: {repo: $r, brief: "\($t)/brief ob.md"}},
  {id: "oc", state: "review", fields: {repo: $r, branch: "feat-oc", worktree: "\($r)/.worktrees/feat-oc"}},
  {id: "od", state: "active", fields: {repo: "\($t)/other repo", brief: "\($t)/brief ob.md"}},
  {id: "oe", state: "done", fields: {repo: $r, brief: "\($t)/brief ob.md"}},
  {id: "of", state: "active", fields: {repo: $r, brief: "\($t)/brief of.md"}}]
  + if $add.o then [{id: "o", state: "todo", fields: {repo: $r}}] else [] end
  | map(.fields += ($add[.id] // {}))), leads: 0}' >"$tmp/board.cos-chief"; }
overlapping
o_args=(o --repo "$repo" --branch feat-o --title T --brief "$tmp/brief o.md" --done D)
hit_lines="ob: README.md (declared)
oc: src/x.py (uncommitted)
other: wip-o at $repo/.worktrees/wip-o: README.md (committed)"
# undecided <tasks>: the refusal naming them.
undecided() { printf '%s\n' "cos-start: o shares files with open tasks $1, which no --after or --beside names:" "$hit_lines" \
  "cos-start: answer each: --after <task> merges o after that task's PR (one task), --beside <task> runs it beside that task; then rerun"; }
refuses "overlap" "$(undecided "ob, oc")" "${o_args[@]}"
refuses "overlap, dry run" "$(undecided "ob, oc")" "${o_args[@]}" --dry-run
refuses "overlap, one answered" "$(undecided oc)" "${o_args[@]}" --after ob --dry-run
refuses "overlap, a stray name" \
  "cos-start: zz shares no file with o's brief: --after and --beside name only the open tasks it overlaps (ob, oc)
$hit_lines" "${o_args[@]}" --beside zz --dry-run
refuses "overlap, a task that shares nothing" \
  "cos-start: of shares no file with o's brief: --after and --beside name only the open tasks it overlaps (ob, oc)
$hit_lines" "${o_args[@]}" --after of --beside ob --beside oc --dry-run
refuses "overlap, both answers" "cos-start: --after and --beside both name ob: pick one" \
  "${o_args[@]}" --after ob --beside ob --dry-run
refuses "overlap, two afters" \
  "cos-start: --after takes one task, since after= holds one: order o after the task that merges last and --beside the rest" \
  "${o_args[@]}" --after ob --after oc --dry-run
for flag in --after --beside; do
  refuses "overlap, $flag not a task name" \
    "cos-start: $flag takes a task name, 1-63 lowercase letters, digits, - and _, starting with a letter or digit: 'O B'" \
    "${o_args[@]}" "$flag" 'O B' --dry-run
done
# A task name of the ledger's grammar, here one with _, gets past the flag's check to the overlap check.
refuses "overlap, a stray name with _" \
  "cos-start: o_b shares no file with o's brief: --after and --beside name only the open tasks it overlaps (ob, oc)
$hit_lines" "${o_args[@]}" --beside o_b --dry-run
refuses "--recover --after" "cos-start: $usage" --recover o --after ob
refuses "--recover --beside" "cos-start: $usage" --recover o --beside ob
# answered <label> <fields the start records> <answers the note names> <args>: a dry run passes, prints the hit lines
# under a note naming the answers, and records only the fields this run changes after the task's fields, as the
# fields step prints them (shell-quoted).
answered() {
  local label=$1 want="" note=$3 field
  for field in $2; do want+=" $(printf '%q' "$field")"; done
  shift 3
  "$root/bin/cos-start" "${o_args[@]}" "$@" --dry-run >"$tmp/out" 2>"$tmp/err" || fail "$label: $(cat "$tmp/err")"
  [[ $(grep '^ledger set o repo=' "$tmp/out") == *" parent=me/cos-chief-home$want" ]] ||
    fail "$label: recorded $(grep '^ledger set o repo=' "$tmp/out")"
  [[ $(cat "$tmp/err") == "cos-start: o shares files with open work and goes $note; an other: line needs no answer:
$hit_lines" ]] || fail "$label: stderr $(cat "$tmp/err")"
}
answered "after one, beside the other" "after=ob beside=oc" "after ob, beside oc" --after ob --beside oc
answered "beside both" "beside=ob,oc" "beside ob, beside oc" --beside ob --beside oc
# A flag naming an ended task is a stray name too.
refuses "overlap, a done task after" \
  "cos-start: oe shares no file with o's brief: --after and --beside name only the open tasks it overlaps (ob, oc)
$hit_lines" "${o_args[@]}" --after oe --beside ob --beside oc --dry-run
refuses "overlap, a done task beside" \
  "cos-start: oe shares no file with o's brief: --after and --beside name only the open tasks it overlaps (ob, oc)
$hit_lines" "${o_args[@]}" --beside oe --after ob --beside oc --dry-run
# A rerun keeps the answers the task records and writes only what changes; the newest answer wins.
overlapping '{"o": {"after": "ob"}}'
answered "rerun, after recorded" "beside=oc" "after ob, beside oc" --beside oc
overlapping '{"o": {"beside": "ob,oc"}}'
answered "rerun, beside recorded" "" "beside ob, beside oc"
answered "rerun, after moves out of beside" "after=ob beside=oc" "after ob, beside oc" --after ob
overlapping '{"o": {"beside": "oc"}}'
answered "rerun, beside added" "beside=oc,ob" "beside ob, beside oc" --beside ob
overlapping '{"o": {"after": "ob", "beside": "oc"}}'
answered "rerun, beside clears after" "after= beside=oc,ob" "beside ob, beside oc" --beside ob
# Another task's own after= or beside= naming the lead answers nothing for the lead; --beside does.
overlapping '{"ob": {"after": "o"}, "oc": {"beside": "x,o"}}'
refuses "overlap, their answers" "$(undecided "ob, oc")" "${o_args[@]}" --dry-run
answered "beside a task after the lead" "beside=ob,oc" "beside ob, beside oc" --beside ob --beside oc
# An after= chain from the lead's that comes back to the lead would have none of those PRs merge first: directly, or
# through a task that does not overlap.
# circle <chain> <ways out>: the refusal naming them.
circle() { printf '%s\n' "cos-start: after= would run in a circle, $1, so none of those PRs could merge first: $2" "$hit_lines"; }
refuses "overlap, after a task after the lead" \
  "$(circle "o after ob after o" "answer ob with --beside instead, or clear one after= on that circle: ledger set ob after=")" \
  "${o_args[@]}" --after ob --beside oc --dry-run
overlapping '{"ob": {"after": "of"}, "of": {"after": "o"}}'
of_circle="answer ob with --beside instead, or clear one after= on that circle: ledger set ob after= or ledger set of after="
refuses "overlap, after a chain back to the lead" "$(circle "o after ob after of after o" "$of_circle")" \
  "${o_args[@]}" --after ob --beside oc --dry-run
overlapping '{"o": {"after": "ob"}, "ob": {"after": "of"}, "of": {"after": "o"}}'
refuses "overlap, a stored after on a chain back to the lead" "$(circle "o after ob after of after o" "$of_circle")" \
  "${o_args[@]}" --beside oc --dry-run
# A stored after= of a task that shares nothing cannot be answered with --beside: the way out is the lead's own field.
overlapping '{"o": {"after": "of"}, "of": {"after": "o"}}'
refuses "overlap, a stored after of a task that shares nothing on a circle" \
  "$(circle "o after of after o" "clear one after= on that circle: ledger set o after= or ledger set of after=")" \
  "${o_args[@]}" --beside ob --beside oc --dry-run
# A loop the board holds that the lead's chain does not come back from, and a chain through an ended task, wait on
# nothing of the lead's.
overlapping '{"ob": {"after": "of"}, "of": {"after": "ob"}}'
answered "after a task on a loop without the lead" "after=ob beside=oc" "after ob, beside oc" --after ob --beside oc
overlapping '{"ob": {"after": "oe"}, "oe": {"after": "o"}}'
answered "after a chain through a done task" "after=ob beside=oc" "after ob, beside oc" --after ob --beside oc
# A stored beside= is read entry by entry, split on commas and newlines: prose decides nothing.
overlapping '{"o": {"beside": "waiting for ob"}}'
refuses "overlap, a stored beside of prose" "$(undecided "ob, oc")" "${o_args[@]}" --dry-run
# A beside= stored with a newline in it gives only its task names, so the fields step records one field a line.
overlapping '{"o": {"beside": "ob\nafter=evil"}}'
answered "rerun, beside stored with a newline" "beside=ob,oc" "beside ob, beside oc" --beside oc
overlapping
# The lead's own branch, checked out before its task records it (a rerun after a failed start), is no other.
"$root/bin/cos-start" w --repo "$repo" --branch wip-o --title T --brief "$tmp/brief o.md" --done D --beside ob \
  --beside oc --dry-run >/dev/null 2>"$tmp/err" || fail "own branch: $(cat "$tmp/err")"
[[ $(cat "$tmp/err") == "cos-start: w shares files with open work and goes beside ob, beside oc:
ob: README.md (declared)
oc: src/x.py (uncommitted)" ]] || fail "own branch: stderr $(cat "$tmp/err")"
# The lead's live worker, this conversation's, is the start already made: the check, which comes after, refuses
# nothing.
printf 'o %s\n' "$(printf '%s' claude-code:chief-conv | shasum -a 256 | cut -c 1-16)" >"$tmp/workers"
got=$("$root/bin/cos-start" "${o_args[@]}" --dry-run 2>&1) || fail "live worker: $got"
[[ $got == "cos-start: o already has a live worker" ]] || fail "live worker: '$got'"
"$root/bin/cos-start" "${o_args[@]}" --after ob --beside oc --dry-run >"$tmp/out" 2>"$tmp/err" ||
  fail "live worker, answers: $(cat "$tmp/err")"
[[ $(cat "$tmp/out") == "cos-start: o already has a live worker" ]] || fail "live worker, answers: stdout $(cat "$tmp/out")"
[[ $(cat "$tmp/err") == "cos-start: o already runs, so --after ob --beside oc went unrecorded: record the whole assignment with ledger set o after=<task> (or after= to clear it) beside=<every task it runs beside, comma-joined>" ]] ||
  fail "live worker, answers: stderr $(cat "$tmp/err")"
: >"$tmp/workers"
rm -f "$tmp/log"
"$root/bin/cos-start" "${o_args[@]}" --beside ob --beside oc >/dev/null 2>"$tmp/err" || fail "overlap answered: $(cat "$tmp/err")"
grep -q '^ledger set o repo=.* beside=ob,oc$' "$tmp/log" || fail "overlap answered: recorded $(cat "$tmp/log")"
# A task's worktree git cannot read refuses, naming the task, rather than counting as one that shares nothing.
git -C "$repo" worktree add -q -b feat-ou "$repo/.worktrees/feat-ou"
cp "$repo/.worktrees/feat-ou/.git" "$tmp/feat-ou.git"
echo "gitdir: $tmp/nowhere" >"$repo/.worktrees/feat-ou/.git"
overlapping "$(jq -nc --arg w "$repo/.worktrees/feat-ou" '{oc: {branch: "feat-ou", worktree: $w}}')"
rm -f "$tmp/log"
got=$("$root/bin/cos-start" p --repo "$repo" --branch feat-p --title T --brief "$tmp/brief o.md" --done D --dry-run 2>&1 >/dev/null) &&
  fail "worktree unread: started"
[[ $got == "cos-start: whether open work touches p's files is unknown: task oc: git "*" in $repo/.worktrees/feat-ou failed: "* ]] ||
  fail "worktree unread: '$got'"
[[ ! -e $tmp/log ]] || fail "worktree unread: ran $(cat "$tmp/log")"
touch "$tmp/board-down.cos-chief"
rm "$tmp/board.cos-chief"
refuses "board unread" \
  "cos-start: the board of $tmp/state/cos-chief cannot be read, so whether an open task touches p's files is unknown" \
  p --repo "$repo" --branch feat-p --title T --brief "$tmp/brief o.md" --done D --dry-run
rm "$tmp/board-down.cos-chief"
# A worktree no task names that git cannot read prints a warning and is left out.
brief_of "$goal" "$done_ok" "$none" $'This repo.\nfiles: unrelated.md' >"$tmp/brief u.md"
u_args=(u --repo "$repo" --branch feat-u --title T --brief "$tmp/brief u.md" --done D --dry-run)
echo '{"tasks": [], "leads": 0}' >"$tmp/board.cos-chief"
"$root/bin/cos-start" "${u_args[@]}" >/dev/null 2>"$tmp/err" || fail "other unread: $(cat "$tmp/err")"
[[ $(wc -l <"$tmp/err") -eq 1 && $(cat "$tmp/err") == "cos-start: cannot read worktree $repo/.worktrees/feat-ou (feat-ou): git rev-parse "* ]] ||
  fail "other unread: stderr $(cat "$tmp/err")"
cp "$tmp/feat-ou.git" "$repo/.worktrees/feat-ou/.git"
# What is no task of the repo never refuses: an open task whose repo= is a folder outside git (with a warning naming
# it), one whose repo= is missing or names no folder, a done task of that folder whose branch is a worktree's here, and
# a worktree on a branch with no history in common with main, holding a file.
mkdir "$tmp/plain dir"
# u_starts <label>: a dry run of u passes and prints nothing on stderr.
u_starts() {
  "$root/bin/cos-start" "${u_args[@]}" >/dev/null 2>"$tmp/err" || fail "$1: $(cat "$tmp/err")"
  [[ ! -s $tmp/err ]] || fail "$1: stderr $(cat "$tmp/err")"
}
jq -n --arg d "$tmp/plain dir" --arg t "$tmp" '{tasks: [{id: "og", state: "active", fields: {repo: $d, brief: "\($t)/brief ob.md"}},
  {id: "oi", state: "active", fields: {repo: "\($t)/nowhere", brief: "\($t)/brief ob.md"}},
  {id: "oj", state: "active", fields: {brief: "\($t)/brief ob.md"}}], leads: 0}' >"$tmp/board.cos-chief"
"$root/bin/cos-start" "${u_args[@]}" >/dev/null 2>"$tmp/err" || fail "an open task of a folder outside git: $(cat "$tmp/err")"
[[ $(wc -l <"$tmp/err") -eq 1 && $(cat "$tmp/err") == "cos-start: cannot read repo $tmp/plain dir of task og: git "* ]] ||
  fail "an open task of a folder outside git: stderr $(cat "$tmp/err")"
jq -n --arg d "$tmp/plain dir" '{tasks: [{id: "oh", state: "done", fields: {repo: $d, branch: "wip-o"}}], leads: 0}' >"$tmp/board.cos-chief"
u_starts "a done task of a folder outside git on a worktree's branch"
# As git worktree add --orphan would, on a git older than 2.42 too.
git -C "$repo" worktree add -q --detach "$repo/.worktrees/orphan"
git -C "$repo/.worktrees/orphan" checkout -q --orphan orphan
git -C "$repo/.worktrees/orphan" rm -rfq --ignore-unmatch .
echo o >"$repo/.worktrees/orphan/orphan.md"
git -C "$repo/.worktrees/orphan" add orphan.md
git -C "$repo/.worktrees/orphan" -c user.name=t -c user.email=t@t commit -q -m orphan
echo '{"tasks": [], "leads": 0}' >"$tmp/board.cos-chief"
u_starts "an orphan branch's worktree"
rm "$tmp/board.cos-chief"

echo "cos-start-refuse: ok"
