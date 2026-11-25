#!/usr/bin/env bash
set -euo pipefail
unset COS_CHIEF_TOKEN LEDGER_DIR LEDGER_AS

root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/cos-heartbeat-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
trap 'rm -rf "$tmp"' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

mkdir -p "$tmp/bin"
cat >"$tmp/bin/ledger" <<'SH'
#!/bin/sh
f=$LEDGER_DIR/board.json; [ -e "$f" ] || f=$STUB/board.json
case "$1" in
  board)
    case " $* " in
      *' --all '*) cat "$f" ;;
      *) jq '.tasks |= map(select(.state != "done" and .state != "dropped"))' "$f" ;;
    esac ;;
  inbox) cat "$STUB/inbox.json" ;;
  ask)
    [ -e "$STUB/ask-down" ] && exit 1
    n=$(( $(cat "$STUB/asked" 2>/dev/null | grep -c .) + 10 ))
    echo "$*" >>"$STUB/asked"; printf '{"seq": %s}\n' "$n" ;;
  answer) echo "$*" >>"$STUB/answered"
    [ -e "$STUB/answer-taken" ] && { echo "ledger: #$2 is answered: done by chief" >&2; exit 1; }
    exit 0 ;;
  set)
    # set <task> [--if key=value]... key=value...: as the real ledger does, refuse unless every
    # condition holds, else apply the pairs to board.json. on-set.jq edits the board first, as the
    # lead would between the heartbeat's read and its set; set-down makes the call fail.
    echo "$*" >>"$STUB/set"
    [ -e "$STUB/set-down" ] && exit 1
    [ -e "$STUB/on-set.jq" ] && { jq -f "$STUB/on-set.jq" "$f" >"$f.next"; mv "$f.next" "$f"; }
    shift; t=$1; shift; edit=.; cond=true
    while [ $# -gt 0 ]; do
      case $1 in
        --as) shift ;;
        --if) k=${2%%=*}; v=$(jq -nc --arg v "${2#*=}" '$v'); shift
          cond="$cond and ((if \"$k\" == \"state\" or \"$k\" == \"lead\" then .[\"$k\"] else .fields[\"$k\"] end) // \"\") == $v" ;;
        *=*) k=${1%%=*}; v=$(jq -nc --arg v "${1#*=}" '$v')
          case $k in
            state|lead) edit="$edit | .$k = $v" ;;
            *) edit="$edit | if $v == \"\" then del(.fields[\"$k\"]) else .fields[\"$k\"] = $v end" ;;
          esac ;;
      esac
      shift
    done
    jq -e --arg t "$t" ".tasks[] | select(.id == \$t) | $cond" "$f" >/dev/null || exit 1
    jq --arg t "$t" ".tasks |= map(if .id == \$t then ($edit) | .updated = (now | todate) else . end)" "$f" >"$f.next"
    mv "$f.next" "$f" ;;
  say) [ -e "$STUB/say-down" ] && exit 1; echo "$*" >>"$STUB/said" ;;
  # show <task> --json: the task's history from history-<task>.json (none: no events); show-down fails it.
  show) [ -e "$STUB/show-down" ] && exit 1; echo "$2" >>"$STUB/shown"
    jq -n --slurpfile h "$STUB/history-$2.json" '{history: $h[0]}' 2>/dev/null || echo '{"history": []}' ;;
  *) exit 2 ;;
esac
SH
cat >"$tmp/bin/rex-agents" <<'SH'
#!/bin/sh
if [ "$1 $2" = "status --all" ]; then
  jq -e '{workers: [.workers[] | {name, owner, session: "s1", block}]}' "$STUB/workers.json" || exit 1
  [ -e "$STUB/workers.json.1" ] && mv "$STUB/workers.json.1" "$STUB/workers.json"
  [ -e "$STUB/workers.json.2" ] && mv "$STUB/workers.json.2" "$STUB/workers.json.1"
  exit 0
fi
if [ "$1 $2" = "resume --name" ] && [ "$4" = --task ] && [ -n "$5" ]; then
  [ -e "$STUB/resume-down" ] && exit 1
  # Only the conversation that launched a worker may resume it.
  [ "${CLAUDE_CODE_SESSION_ID:-}" = "$(cat "$STUB/launched-by" 2>/dev/null || echo chief-1)" ] || exit 1
  echo "$3" >>"$STUB/resumed"; printf '%s\n' "$5" >>"$STUB/resume-task"; exit 0
fi
exit 1
SH
cat >"$tmp/bin/gh" <<'SH'
#!/bin/sh
[ -e "$STUB/gh-down" ] && { echo "$*" >>"$STUB/gh-called"; exit 1; }
if [ "$1 $2 $3" = "auth token --user" ]; then cat "$STUB/token-$4" 2>/dev/null; exit; fi
if [ "$1 $2 $4 $6" = "run view --job --log-failed" ]; then cat "$STUB/log-$5"; exit; fi
if [ "$1 $2 $3" = "api -X POST" ]; then [ -e "$STUB/post-down" ] && exit 1; echo "$*" >>"$STUB/posted"; exit 0; fi
[ "$1 $2" = "api graphql" ] || exit 1
printf '%s\n' "$*" | head -1 >>"$STUB/graphql-calls"
# batch-down fails every call that asks for more than one PR, with no output.
[ -e "$STUB/batch-down" ] && case " $* " in *" n1="*) exit 1 ;; esac
data='{}' status=0
for a; do
  case $a in
    o[0-9]*=*) o=${a#*=}; [ ! -e "$STUB/token-$o" ] || [ "${GH_TOKEN-}" = "$(cat "$STUB/token-$o")" ] || exit 1 ;;
    n[0-9]*=*) i=${a%%=*}; i=p${i#n}; f=$STUB/pr-${a#*=}
      if [ -e "$f" ]; then data=$(jq -c --arg i "$i" --argjson d "$data" '$d + {($i): .data.repository}' "$f")
      else data=$(jq -nc --arg i "$i" --argjson d "$data" '$d + {($i): null}'); status=1; fi ;;
    h[0-9]*=*) i=${a%%=*}; i=p${i#h}; f=$STUB/branch-${a#*=}
      if [ -e "$f" ]; then data=$(jq -c --arg i "$i" --argjson d "$data" '$d + {($i): {pullRequests: {nodes: [.data.repository.pullRequest]}}}' "$f")
      else data=$(jq -nc --arg i "$i" --argjson d "$data" '$d + {($i): {pullRequests: {nodes: []}}}'); fi ;;
  esac
done
data=$(printf '%s' "$data" | jq -c '. + {v: {login: "me"}}')
if mv "$STUB/gh-hold" "$STUB/gh-held" 2>/dev/null; then
  while [ -e "$STUB/gh-held" ]; do sleep 0.1; done
fi
printf '{"data": %s}\n' "$data"
exit $status
SH
cat >"$tmp/bin/reason-network" <<SH
#!/bin/sh
STUB=\${STUB:-$tmp}
SH
cat >>"$tmp/bin/reason-network" <<'SH'
[ -e "$STUB/reason-down" ] && exit 1
# conv-who-down fails a read as one conversation, as a flaky Reason would.
[ -e "$STUB/conv-who-down" ] && [ "$1" = who ] && [ -n "${CLAUDE_CODE_SESSION_ID:-}" ] && exit 1
[ "$1" = who ] && [ -e "$STUB/who-down-${CLAUDE_CODE_SESSION_ID:-}" ] && exit 1
case "$1" in
  who) echo "who${CLAUDE_CODE_SESSION_ID:+ $CLAUDE_CODE_SESSION_ID}" | sed 's/ chief-1$//' >>"$STUB/who-calls"
    [ -e "$STUB/who-down" ] && [ "${CLAUDE_CODE_SESSION_ID:-chief-1}" = chief-1 ] && exit 1
    echo '{"person": "me", "machine": "m",
    "sessions": [{"address": "you/x", "name": "a", "conv": "conv-z", "machine": "n", "status": "idle", "since": 9},
    {"address": "me/cos-x", "name": "cos-x", "conv": "chief-1", "machine": "m", "status": "busy", "since": 1},
    {"address": "me/a", "name": "a", "conv": "conv-a", "machine": "m", "status": "idle", "since": 1},
    {"address": "me/b", "name": "b", "conv": "conv-b", "machine": "m", "status": "offline", "since": 1},
    {"address": "me/b-2", "name": "b-2", "conv": "conv-b", "machine": "m", "status": "live", "since": 2},
    {"address": "me/c", "name": "c", "conv": "conv-c", "machine": "m", "status": "idle", "since": 1},
    {"address": "me/c-2", "name": "c-2", "conv": "conv-c-2", "machine": "m", "status": "idle", "since": 5},
    {"address": "me/fix", "name": "fix", "conv": "conv-s", "machine": "m", "status": "idle", "since": 1}]}' |
      jq --arg me "${CLAUDE_CODE_SESSION_ID:-}" --slurpfile more "$(ls "$STUB/who-more.json" 2>/dev/null || echo /dev/null)" \
        '.sessions |= (reduce ($more[0] // [])[] as $m (.; if any(.[]; .address == $m.address)
           then map(if .address == $m.address then . + $m else . end) else . + [$m] end)
         | map(.is_me = (.conv == $me) | del(.conv)))' ;;
  send)
    [ -e "$STUB/send-down" ] && exit 1
    [ -e "$STUB/send-down-$(echo "$2" | tr / _)" ] && exit 1
    [ -e "$STUB/ring-down" ] && [ "$2" != --notify ] && exit 1
    shift; echo "$*" >>"$STUB/notified"
    { jq -c keys "$LEDGER_DIR/heartbeat-sent.json" 2>/dev/null || echo none; } >>"$STUB/sent-seen"
    if [ -e "$STUB/kill-at-send" ] && [ "$(grep -c . "$STUB/sent-seen")" = "$(cat "$STUB/kill-at-send")" ]; then
      kill -9 "$PPID"
    fi
    if [ -e "$STUB/on-send.jq" ]; then
      jq -f "$STUB/on-send.jq" "$STUB/board.json" >"$STUB/board.next"
      mv "$STUB/board.next" "$STUB/board.json"
    fi ;;
  status) shift; echo "${CLAUDE_CODE_SESSION_ID:-} $*" >>"$STUB/status-calls"
    [ ! -e "$STUB/status-down" ] ;;
  *) exit 2 ;;
esac
SH
cat >"$tmp/bin/rex" <<'SH'
#!/bin/sh
[ "$1" = --autostart=false ] || exit 2
shift
[ "$1 $2 $3 $5 $7" = "block call -s -b program_status" ] || exit 2
# The pane must be a listed worker's block, in that worker's session (s1).
[ "$4" = s1 ] && jq -e --arg b "$6" 'any(.workers[]; .block == $b)' "$STUB/workers.json" >/dev/null || exit 2
echo "$6" >>"$STUB/rex-calls"
[ -e "$STUB/status-down" ] && exit 1
[ -e "$STUB/status-slow" ] && sleep 30
cat "$STUB/status-$6.json" 2>/dev/null || echo '{"records": []}'
SH
cat >"$tmp/bin/cos" <<'SH'
#!/bin/sh
if [ "$1" = evidence ]; then
  echo "$2" >>"$STUB/evidence-calls"
  [ -e "$STUB/evidence-$2" ] || { echo "ok $2: 1 criteria pass at stub"; cat "$STUB/evidence-ok-$2" 2>/dev/null; exit 0; }
  cat "$STUB/evidence-$2" >&2; exit 1
fi
[ "$1" = close ] || exit 2
[ -e "$STUB/close-down" ] && { echo "cos-close: $2: refused" >&2; exit 1; }
echo "$2" >>"$STUB/closed"; echo "closed $2: stub"
SH
chmod +x "$tmp/bin/"*
export PATH="$tmp/bin:$PATH" STUB="$tmp" COS_HEARTBEAT_INTERVAL=0
export REASON_NETWORK="$tmp/bin/reason-network" LEDGER_DIR="$tmp/state/cos-x"
export CLAUDE_CODE_SESSION_ID=chief-1 XDG_STATE_HOME="$tmp/xdg"
unset COS_SILENT_MIN COS_HUMAN_WAIT_MIN COS_HUNG_MIN COS_STALLED_MIN COS_CHIEF_TOKEN LEDGER_AS

ago() { jq -nr "now - $1 * 60 | todate"; }
task() {
  jq -nc --arg id "$1" --arg s "$2" --arg u "$(ago "$3")" --arg pr "${4-}" \
    '{id: $id, title: $id, state: $s, lead: $id, created: $u, updated: $u, asks: 0,
      fields: ({branch: "feat-\($id)", owner: "claude-code:chief-1"}
        + if $pr == "" then {} else {pr: "https://github.com/o/r/pull/\($pr)"} end)}'
}
board() { jq -s '{tasks: ., inbox: {}, head: 1}' >"$tmp/board.json"; }
owner_hint="no owner field, or its lead's pane is another conversation's or not one: ledger show it"
hash() { printf '%s' "$1" | shasum -a 256 | cut -c 1-16; }
workers() {
  local w n c rows=()
  for w in "$@"; do
    n=${w%%@*} c=chief-1; [[ $w == *@* ]] && c=${w#*@}
    rows+=("$n" "$(hash "claude-code:$c")")
  done
  jq -n --args '{workers: [$ARGS.positional as $a | range(0; $a | length; 2) | {name: $a[.], owner: $a[. + 1], block: "p-\($a[.])"}]}' \
    ${rows[@]+"${rows[@]}"} >"$tmp/workers.json"
}
mkdir -p "$tmp/xdg/rex-agents/workers/$(hash claude-code:chief-1)"
for n in a b c other; do
  echo "{\"kind\": \"claude\", \"id\": \"conv-$n\"}" >"$tmp/xdg/rex-agents/workers/$(hash claude-code:chief-1)/$n.json"
done
pr() {
  local n=$1 s=$2; shift 2
  jq -n --arg s "$s" '($ARGS.positional | map(split("=") | {(.[0]): .[1]}) | add // {}) as $o
    | {data: {repository: {pullRequest: {state: $s, number: ($n | tonumber), title: "PR \($n)",
        url: "https://github.com/o/r/pull/\($n)", headRefName: ($o.head // "feat"), baseRefName: "main",
        headRepository: {nameWithOwner: "o/r"},
        mergedBy: (if $o.merger then {login: ($o.merger | split(":")[0])} else null end),
        mergedAt: (if $o.merger then now - ($o.merger | split(":")[1] | tonumber) * 60 | todate else null end),
        headRefOid: ($o.sha // "1111111aaaa"), baseRefOid: ($o.base // "9c1d2e4bbbb"),
        updatedAt: (now - ($o.quiet // "5" | tonumber) * 60 | todate),
        mergeable: ($o.mergeable // "MERGEABLE"), reviewDecision: (if $o.review == "null" then null else $o.review // "REVIEW_REQUIRED" end),
        author: {login: "me"},
        reviewRequests: {nodes: [($o.requested // "rev" | split(",")[] | select(. != "")
          | {requestedReviewer: (if startswith("team:") then {__typename: "Team", slug: .[5:]} else {__typename: "User", login: .} end)})]},
        latestReviews: {nodes: [($o.reviews // "" | split(",")[] | select(. != "") | split(":")
          | {author: {__typename: "User", login: .[0]}, state: .[1], commit: {oid: (.[2] // "0000000old")}})]},
        latestOpinionatedReviews: {nodes: ([($o.reviews // "" | split(",")[] | select(. != "") | split(":")
          | select(.[1] != "COMMENTED") | {author: {login: .[0]}, state: .[1], commit: {oid: (.[2] // "0000000old")}})]
          + [($o.approved // "" | split(",")[] | select(. != "") | {author: {login: .}, state: "APPROVED"})])},
        reviewThreads: {nodes: ([range($o.threads // "0" | tonumber) | {id: "t\(.)", isResolved: false,
          path: "a.py", line: (. + 1), comments: {nodes: [{author: {login: ($o.by // "rev")}, body: "fix \(.)\nmore",
          url: "https://github.com/o/r/pull/\($n)#t\(.)"}]},
          replies: {nodes: ([{id: "c\(.)", author: {login: ($o.by // "rev")}, body: "fix \(.)\nmore"}]
            + if $o.reply then [{id: "r\(.)-\($o.reply)", author: {login: $o.reply}, body: "answer"}] else [] end)}}]
          + [{id: "done", isResolved: true}])},
        comments: {nodes: [($o.comments // "" | split(",")[] | select(. != "") | split(":")
          | {id: .[2], author: {__typename: (if .[0] | endswith("[bot]") then "Bot" else "User" end), login: .[0]},
             body: "note \(.[2])\nmore", url: "https://github.com/o/r/pull/\($n)#issuecomment-\(.[2])",
             createdAt: (now - (.[1] | tonumber) * 60 | todate)})]},
        reviews: {nodes: [($o.rbodies // "" | split(",")[] | select(. != "") | split(":")
          | {id: .[2], author: {__typename: (if .[0] | endswith("[bot]") then "Bot" else "User" end), login: .[0]},
             state: (.[3] // "COMMENTED"), body: (if .[2] | startswith("empty") then "" else "summary \(.[2])\nmore" end),
             url: "https://github.com/o/r/pull/\($n)#pullrequestreview-\(.[2])",
             submittedAt: (now - (.[1] | tonumber) * 60 | todate)})]},
        commits: {nodes: [{commit: {committedDate: (now - ($o.pushed // "180" | tonumber) * 60 | todate),
          statusCheckRollup: (if $o.ci == "none" then null else {
          state: ($o.ci // if $o.failed then "FAILURE" else "SUCCESS" end),
          contexts: {nodes: ([{name: "lint", conclusion: "SUCCESS"}]
            + if $o.failed then [{name: $o.failed, conclusion: "FAILURE",
                detailsUrl: "https://github.com/o/r/actions/runs/9/job/\($n)"}] else [] end)}} end)}}]}}}}}' \
    --arg n "$n" --args "$@" >"$tmp/pr-$n"
}
item() { jq -nc --argjson n "$1" --arg st "$2" --arg at "$(ago "$3")" \
  '{n: $n, task: null, from: "driver", to: "human", text: "Merge?", options: ["merge", "hold"],
    at: $at, status: $st, answer: null, by: null, seen: false}'; }
inbox() { jq -s . >"$tmp/inbox.json"; }

beats() {
  local label=$1 want=$2 got status=0; shift 2
  got=$("$root/bin/cos-heartbeat" --once "$@") || status=$?
  [[ $status -eq 0 ]] || fail "$label: exited $status"
  [[ $got == "$want" ]] || fail "$label: got '$got', want '$want'"
}

healthy() {
  { task a active 5 1; task b review 50 2; task c blocked 90; task d done 99 3; task e dropped 99 4; } | board
  workers a b c other
  { item 3 open 10; item 4 answered 120; } | inbox
  pr 1 OPEN; pr 2 OPEN; pr 3 MERGED; pr 4 CLOSED
  rm -f "$tmp/notified" "$tmp/send-down" "$tmp"/send-down-* "$tmp/ring-down" "$LEDGER_DIR/heartbeat-sent.json" "$LEDGER_DIR/wakes.jsonl" "$tmp/bells" "$tmp/asked" "$tmp/answered"
  rm -f "$tmp/resumed" "$tmp/resume-task" "$tmp/resume-down" "$tmp/closed" "$tmp/close-down"
  rm -f "$tmp"/status-*.json "$tmp/status-down" "$tmp/status-slow" "$tmp/rex-calls"
  rm -f "$tmp/who-more.json" "$tmp/who-down" "$tmp"/branch-* "$tmp"/history-*.json "$tmp/shown" "$tmp/show-down"
  rm -rf "$tmp/state/.sessions"/*
  rm -f "$tmp/on-send.jq" "$tmp/on-set.jq" "$tmp/set-down" "$tmp/set" "$tmp/posted" "$tmp/post-down" "$tmp/gh-down" "$tmp/batch-down" "$tmp/gh-called" "$LEDGER_DIR/pr-state.json"
}
log() { [[ $(cat "$tmp/$1" 2>/dev/null) == "$3" ]] || fail "$2: $1 '$(cat "$tmp/$1" 2>/dev/null)', want '$3'"; rm -f "$tmp/$1"; }
split_bells() {
  [[ -e $tmp/notified ]] || return 0
  grep -F 'no chief is live: ' "$tmp/notified" >>"$tmp/bells" || true
  grep -vF 'no chief is live: ' "$tmp/notified" >"$tmp/notified.rest" || true
  mv "$tmp/notified.rest" "$tmp/notified"; [[ -s $tmp/notified ]] || rm "$tmp/notified"
}
notified() { split_bells; log notified "$@"; }
sent() { split_bells; log notified "$@"; }
bells() { split_bells; log bells "$@"; }
resumed() { log resumed "$@"; }
closed() { log closed "$@"; }
healthy
rm -f "$tmp/status-calls"
beats "status: live leads" ""
log status-calls "status: live leads" "conv-a cos a (active): a
conv-b cos b (review): b
conv-c cos c (blocked): c"
workers a c
{ task a active 5 1; task b todo 50; } | board
touch "$tmp/status-down"
beats "status: failed set, gone lead" "" 2>"$tmp/err"
grep -q "^cos-heartbeat: a: reason-network status failed" "$tmp/err" || fail "status: failed set: stderr '$(cat "$tmp/err")'"
log status-calls "status: failed set, gone lead" "conv-a cos a (active): a"
rm "$tmp/status-down"
beats "status: set again" ""
log status-calls "status: set again" "conv-a cos a (active): a"

healthy
COS_CHIEF_TOKEN=leaked beats "chief token in the environment" ""
healthy
beats "healthy" ""

workers a c other
beats "review lead gone: resumed" ""
resumed "review lead gone: resumed" "b"
beats "still gone next cycle" "ops: no-worker:b"
resumed "still gone next cycle" ""
workers a b c other
beats "lead back" ""
workers a c other
beats "gone again: resumed again" ""
resumed "gone again: resumed again" "b"
workers a b
touch "$tmp/resume-down"
beats "blocked lead gone, resume fails" "ops: no-worker:c"
healthy
workers a@chief-0 b@chief-0 c other
beats "leads' names on another conversation's panes" "ops: owner:a owner:b"
resumed "leads' names on another conversation's panes" ""
bells "leads' names on another conversation's panes" "--notify me cos-x no chief is live: ops: owner:a owner:b; ledger inbox #10 #11"
[[ $(cat "$tmp/asked") == "ask - owner:a: ${owner_hint} --to driver --as heartbeat --json --key alert:owner:a#1
ask - owner:b: ${owner_hint} --to driver --as heartbeat --json --key alert:owner:b#1" ]] || fail "owner alerts: asked '$(cat "$tmp/asked")'"
{ task a active 5 1 | jq -c 'del(.fields.owner)'; task b review 50 2; } | board
workers b
beats "an alert still open is not delivered again" ""
rm "$LEDGER_DIR/heartbeat-sent.json"
beats "no owner field" "ops: owner:a"
resumed "no owner field" ""
healthy
workers a c
CLAUDE_CODE_SESSION_ID=heartbeat-own beats "resumed as its owner" ""
resumed "resumed as its owner" "b"

chase="me/a cos-heartbeat: no ledger event from you for 90 minutes. Record where you are with ledger say \"\$LEDGER_AS\" \"<status>\"; do not answer this message."
healthy
{ task a active 91 1; task b review 50 2; } | board
beats "active and silent: chased" ""
sent "active and silent: chased" "$chase"
beats "silent 1 cycle after the chase" ""
beats "silent 2 cycles after the chase" ""
beats "silent 3 cycles after the chase" "ops: silent:a"
sent "silent 3 cycles after the chase" ""
{ task a active 5 1; task b review 50 2; } | board
beats "lead answered" ""
{ task a active 91 1; task b review 50 2; } | board
beats "silent again: chased again" ""
sent "silent again: chased again" "$chase"
COS_SILENT_MIN=120 beats "silence under COS_SILENT_MIN" ""
rm "$LEDGER_DIR/heartbeat-sent.json"
touch "$tmp/send-down"
beats "chase fails" "ops: silent:a"
rm "$tmp/send-down"
workers b
beats "a gone lead is resumed, not chased" ""
resumed "a gone lead is resumed, not chased" "a"
sent "a gone lead is resumed, not chased" ""

pane() {
  jq -nc --arg s "$2" --arg at "$(ago "${3:-0}")" --arg k "${4-}" --arg m "${5-}" --arg app "${6:-claude-code}" \
    --arg sub "$(ago "${7:-${3:-0}}")" \
    '{records: [{state: $s, app: $app, effective_app: $app, updated_at: $at}
        + (if $k == "" then {} else {kind: $k} end) + (if $m == "" then {} else {msg: $m} end),
      {id: "sub", state: "working", app: $app, updated_at: $sub}]}' >"$tmp/status-p-$1.json"
}
waiting_hint="its pane waits on a prompt: tell the human, do not answer it; cos board shows the prompt"
healthy
{ task a active 91 1; task b review 50 2; } | board
pane a blocked 0 permission "approve Bash: touch probe2.txt"
beats "waiting: alerted in one cycle" "decision: waiting:a"
! grep -rF "touch probe2.txt" "$tmp/asked" "$tmp/notified" "$LEDGER_DIR/heartbeat-sent.json" 2>/dev/null ||
  fail "waiting: alerted in one cycle: the prompt's text left the pane"
sent "waiting: alerted in one cycle" ""
log asked "waiting: alerted in one cycle" "ask - waiting:a: $waiting_hint --to driver --as heartbeat --json --key alert:waiting:a#1"
bells "waiting: alerted in one cycle" "--notify me cos-x no chief is live: decision: waiting:a; ledger inbox #10"
beats "waiting: alerted in one cycle, next cycle" ""
log asked "waiting: alerted in one cycle, next cycle" ""
sent "waiting: alerted in one cycle, next cycle" ""
healthy
pane a blocked 0 question "Ship it? (Yes · No)" codex
beats "waiting: kind=question" "decision: waiting:a"
healthy
pane a blocked 0 "" "approve Bash: touch probe2.txt"
beats "waiting: no kind" "decision: waiting:a"
healthy
pane a blocked 0 permission "approve Bash: touch probe2.txt"
beats "waiting: answered clears, raised" "decision: waiting:a"
rm -f "$tmp/bells" "$tmp/notified"
pane a working
beats "waiting: answered clears" ""
log answered "waiting: answered clears" "answer 10 cleared --as heartbeat"
bells "waiting: answered clears" ""
healthy
pane other blocked 0 permission "approve Bash: touch probe2.txt"
beats "waiting: only lead panes are read" ""
log rex-calls "waiting: only lead panes are read" "p-a
p-b
p-c"
workers a@chief-0 b c other
beats "waiting: only lead panes are read, another's pane" "ops: owner:a"
log rex-calls "waiting: only lead panes are read, another's pane" "p-b
p-c"
chase_mark() { jq -r '."chase:a" // ""' "$LEDGER_DIR/heartbeat-sent.json" 2>/dev/null || true; }
healthy
{ task a active 91 1; task b review 50 2; } | board
pane a working 1
beats "working: silent 91 minutes, not chased" ""
sent "working: silent 91 minutes, not chased" ""
[[ $(chase_mark) == "" ]] || fail "working: silent 91 minutes, not chased: chase:a '$(chase_mark)'"
healthy
{ task a active 91 1; task b review 50 2; } | board
pane a working 31
beats "working past COS_HUNG_MIN: chased as before" ""
sent "working past COS_HUNG_MIN: chased as before" "$chase"
healthy
{ task a active 91 1; task b review 50 2; } | board
pane a working 40 "" "" "" 2
beats "working: stale root, fresh child, not chased" ""
sent "working: stale root, fresh child, not chased" ""
healthy
{ task a active 91 1; task b review 50 2; } | board
pane a working 31
COS_HUNG_MIN=60 beats "working: under COS_HUNG_MIN, not chased" ""
sent "working: under COS_HUNG_MIN, not chased" ""
healthy
{ task a active 91 1; task b review 50 2; } | board
jq -nc '{records: [{state: "working", app: "claude-code",
  updated_at: (now - 60 + 3600 | strftime("%Y-%m-%dT%H:%M:%S.28277+01:00"))}]}' >"$tmp/status-p-a.json"
beats "working: trimmed fraction, not chased" ""
sent "working: trimmed fraction, not chased" ""
healthy
{ task a active 91 1; task b review 50 2; } | board
pane a blocked 120 permission "approve Bash: touch probe2.txt"
beats "waiting: a long prompt still waits" "decision: waiting:a"
sent "waiting: a long prompt still waits" ""
for st in done idle error; do
  healthy
  { task a active 91 1; task b review 50 2; } | board
  pane a "$st" 1
  beats "idle: chased as today, $st" ""
  sent "idle: chased as today, $st" "$chase"
done
healthy
{ task a active 91 1; task b review 50 2; } | board
pane a working 1
touch "$tmp/status-down"
beats "unknown: failed pane read, chased as today" ""
sent "unknown: failed pane read, chased as today" "$chase"
healthy
{ task a active 91 1; task b review 50 2; } | board
pane a napping 1
beats "unknown: state not known" ""
sent "unknown: state not known" "$chase"
healthy
{ task a active 91 1; task b review 50 2; } | board
jq -nc --arg at "$(ago 1)" '{records: [{state: ["working"], updated_at: $at}]}' >"$tmp/status-p-a.json"
beats "unknown: state not text" ""
sent "unknown: state not text" "$chase"
healthy
{ task a active 91 1; task b review 50 2; } | board
pane a done 1
beats "chase held while working, chased" ""
sent "chase held while working, chased" "$chase"
pane a working 1
for i in 1 2 3 4 5; do beats "chase held while working, cycle $i" ""; done
sent "chase held while working" ""
[[ $(chase_mark) == 1 ]] || fail "chase held while working: chase:a '$(chase_mark)', want '1'"
pane a done 1
beats "chase held while working, done 1" ""
beats "chase held while working, done 2" ""
beats "chase held while working, done 3" "ops: silent:a"
sent "chase held while working, done 3" ""
healthy
{ task a active 91 1; task b review 50 2; } | board
pane a working 1 "" "" codex
beats "codex: classed the same" ""
sent "codex: classed the same" ""
healthy
pane a blocked 0 permission "approve Bash: touch probe2.txt"
beats "held: failed pane read keeps waiting:a, raised" "decision: waiting:a"
bells "held: failed pane read keeps waiting:a, raised" "--notify me cos-x no chief is live: decision: waiting:a; ledger inbox #10"
touch "$tmp/status-down"
beats "held: failed pane read keeps waiting:a" ""
log answered "held: failed pane read keeps waiting:a" ""
bells "held: failed pane read keeps waiting:a" ""
rm "$tmp/status-down"
beats "held: failed pane read keeps waiting:a, read back" ""
[[ $(grep -c . "$tmp/asked") == 1 ]] || fail "held: failed pane read keeps waiting:a, read back: asked '$(cat "$tmp/asked")'"
bells "held: failed pane read keeps waiting:a, read back" ""
healthy
pane a blocked 0 permission "approve Bash: touch probe2.txt"
beats "held: blind cycle keeps waiting:a, raised" "decision: waiting:a"
workers a a b c other
beats "held: blind cycle keeps waiting:a" "decision: waiting:a ops: owner:a"
log answered "held: blind cycle keeps waiting:a" ""
workers a b c other
beats "held: blind cycle keeps waiting:a, found again" ""
log answered "held: blind cycle keeps waiting:a, found again" "answer 11 cleared --as heartbeat"
healthy
pane a blocked 0 permission "approve Bash: touch probe2.txt"
beats "held: malformed reply keeps waiting:a, raised" "decision: waiting:a"
echo '{"records": [null]}' >"$tmp/status-p-a.json"
beats "held: malformed reply keeps waiting:a" ""
log answered "held: malformed reply keeps waiting:a" ""
healthy
pane a blocked 0 permission "approve Bash: touch probe2.txt"
beats "held: no stamp keeps waiting:a, raised" "decision: waiting:a"
echo '{"records": [{"state": "working"}]}' >"$tmp/status-p-a.json"
beats "held: no stamp keeps waiting:a" ""
log answered "held: no stamp keeps waiting:a" ""
healthy
pane a blocked 0 permission "approve Bash: touch probe2.txt"
beats "held: id not text keeps waiting:a, raised" "decision: waiting:a"
jq -nc --arg at "$(ago 0)" '{records: [{id: 1, state: "blocked", updated_at: $at}]}' >"$tmp/status-p-a.json"
beats "held: id not text keeps waiting:a" ""
log answered "held: id not text keeps waiting:a" ""
healthy
pane a blocked 0 permission "approve Bash: touch probe2.txt"
beats "held: hung read keeps waiting:a, raised" "decision: waiting:a"
echo '{"records": []}' >"$tmp/status-p-a.json"
touch "$tmp/status-slow"
beats "held: hung read keeps waiting:a" ""
log answered "held: hung read keeps waiting:a" ""
rm "$tmp/status-slow"
healthy
pane a blocked 0 permission "approve Bash: touch probe2.txt"
beats "held: no root record clears, raised" "decision: waiting:a"
echo '{"records": []}' >"$tmp/status-p-a.json"
beats "held: no root record clears" ""
log answered "held: no root record clears" "answer 10 cleared --as heartbeat"
healthy
{ task a active 5 1; task b review 50 2; } | board
pane a blocked 0 permission "approve Bash: touch probe2.txt"
beats "held: pane gone clears, raised" "decision: waiting:a"
workers b
beats "held: pane gone clears" ""
log answered "held: pane gone clears" "answer 10 cleared --as heartbeat"
resumed "held: pane gone clears" "a"

ended_b="me/b-2 cos-heartbeat: b https://github.com/o/r/pull/2 merged; nothing more comes for it. Carry on with what waited on it, if anything."
popped_b="--notify me cos-x b merged: https://github.com/o/r/pull/2; closed b: stub"
healthy
pr 2 MERGED
beats "PR merged: closed" ""
closed "PR merged: closed" "b"
notified "PR merged: closed" "$ended_b
$popped_b"
healthy
pr 2 MERGED
echo tok-o >"$tmp/token-o"
beats "owner-account PR read with its token" ""
closed "owner-account PR read with its token" "b"
rm "$tmp/token-o" "$tmp/notified"
pr 1 CLOSED
workers c
beats "two PRs ended, leads gone: closed, not resumed" ""
closed "two PRs ended, leads gone: closed, not resumed" "a
b"
resumed "two PRs ended, leads gone: closed, not resumed" ""
rm "$tmp/notified"
touch "$tmp/close-down"
beats "close refused" "ops: close-failed:a close-failed:b"
notified "close refused" ""
healthy
pr 2 MERGED; pr 1 CLOSED
beats "ended: the chief's item" ""
log asked "ended: the chief's item" "ask - ended:a: https://github.com/o/r/pull/1 closed; the heartbeat closes its lead. Record its lessons, start what waited on it, then answer this item. --to driver --as heartbeat --json --key https://github.com/o/r/pull/1:ended
ask - ended:b: https://github.com/o/r/pull/2 merged; the heartbeat closes its lead. Record its lessons, start what waited on it, then answer this item. --to driver --as heartbeat --json --key https://github.com/o/r/pull/2:ended"
closed "ended: the chief's item" "a
b"
healthy
pr 2 MERGED
touch "$tmp/ask-down" "$tmp/send-down"
beats "ended, ask and pop-up fail: not closed" ""
closed "ended, ask and pop-up fail: not closed" ""
[[ ! -e $tmp/notified ]] || fail "ended, ask and pop-up fail: notified '$(cat "$tmp/notified")'"
rm "$tmp/send-down"
beats "ended, ask fails: the human told, closed" ""
closed "ended, ask fails: the human told, closed" "b"
notified "ended, ask fails: the human told, closed" "$ended_b
--notify me cos-x the chief was not rung: ended:b https://github.com/o/r/pull/2 merged; its ledger inbox item failed
$popped_b"
rm "$tmp/ask-down"
beats "ended, ask back: no item, no second pop-up" ""
[[ ! -e $tmp/asked ]] || fail "ended, ask back: asked '$(cat "$tmp/asked")'"
notified "ended, ask back: no item, no second pop-up" ""
rm "$tmp/closed"
healthy
pr 2 MERGED
touch "$tmp/close-down"
beats "ended, close refused" "ops: close-failed:b"
beats "ended, close refused again" ""
[[ $(grep -c 'pull/2:ended$' "$tmp/asked") == 1 ]] || fail "ended, close refused: asked '$(cat "$tmp/asked")'"
rm "$tmp/close-down"
healthy
pr 2 MERGED
echo '{"session_id": "chief-1", "token": "tk", "address": "me/cos-x", "recorded_at": "2026-01-01T00:00:00Z"}' \
  >"$LEDGER_DIR/chief-address.json"
python3 -c 'import fcntl, json, sys, time
f = open(sys.argv[1], "a+"); fcntl.flock(f, fcntl.LOCK_EX); f.seek(0); f.truncate(); json.dump({"token": "tk"}, f); f.flush()
print("held", flush=True); time.sleep(60)' "$LEDGER_DIR/chief.lock" >"$tmp/held" &
holder=$!
for _ in {1..50}; do [[ -s $tmp/held ]] && break; sleep 0.1; done
touch "$tmp/ring-down"
beats "ended, ring fails: the human told, closed" ""
closed "ended, ring fails: the human told, closed" "b"
notified "ended, ring fails: the human told, closed" "--notify me cos-x the chief was not rung: ended:b https://github.com/o/r/pull/2 merged (ledger inbox #10)
$popped_b"
beats "ended, ring fails, next cycle: no second pop-up" ""
notified "ended, ring fails, next cycle: no second pop-up" ""
healthy
pr 2 MERGED
touch "$tmp/send-down"
beats "ended, ring and pop-up fail: not closed" ""
closed "ended, ring and pop-up fail: not closed" ""
beats "ended, ring and pop-up fail again: not closed" ""
closed "ended, ring and pop-up fail again: not closed" ""
rm "$tmp/send-down"
beats "ended, ring back: rung and closed" ""
[[ $(grep -c . "$tmp/asked") == 1 ]] || fail "ended, ring back: asked '$(cat "$tmp/asked")'"
closed "ended, ring back: rung and closed" "b"
notified "ended, ring back: rung and closed" "$ended_b
me/cos-x cos-heartbeat cos-x: ended:b https://github.com/o/r/pull/2 merged (ledger inbox #10)
$popped_b"
healthy
pr 2 MERGED
touch "$tmp/ask-down"
beats "ended, ask fails, chief rung: closed" ""
rm "$tmp/ask-down"
closed "ended, ask fails, chief rung: closed" "b"
notified "ended, ask fails, chief rung: closed" "$ended_b
me/cos-x cos-heartbeat cos-x: ended:b https://github.com/o/r/pull/2 merged; its ledger inbox item failed
$popped_b"
kill "$holder"; wait "$holder" 2>/dev/null || true
rm -f "$LEDGER_DIR/chief-address.json" "$tmp/held"

healthy
pr 2 OPEN quiet=121
beats "PR quiet, awaiting review: human told" ""
notified "PR quiet, awaiting review: human told" "--notify me cos-x PR https://github.com/o/r/pull/2 has had no GitHub activity for 120 minutes: checks SUCCESS, review REVIEW_REQUIRED"
beats "told once per sha" ""
notified "told once per sha" ""
rm "$LEDGER_DIR/heartbeat-sent.json"
COS_STALLED_MIN=180 beats "quiet under COS_STALLED_MIN" ""
notified "quiet under COS_STALLED_MIN" ""
touch "$tmp/send-down"
beats "telling the human fails" "ops: stalled:b"
rm "$tmp/send-down"
pr 2 OPEN quiet=121 failed=test
beats "quiet with work for the lead: a wake, not a stall" ""
[[ $(head -1 "$tmp/notified") == "me/b-2 WAKE ci-failed · PR #2 @ 1111111" ]] ||
  fail "quiet with work for the lead: notified '$(cat "$tmp/notified")'"
rm "$tmp/notified"
beats "woken once per sha and flags" ""
sent "woken once per sha and flags" ""
pr 2 OPEN quiet=121 review=APPROVED
beats "a ready PR is not stalled" ""
ready="--notify me cos-x b: #2 PR 2 https://github.com/o/r/pull/2 is ready to merge (review APPROVED, checks green)"
nudge='me/b-2 cos-heartbeat: your PR is ready to merge and your task has no lesson: line, though it was woken. Record one per correction you took (a review thread, a red CI run, an overruled assumption, a blocked command) now: ledger say "$LEDGER_AS" "lesson: <what was wrong> -> <what was right>; <link or file:line>". The merge closes you.'
notified "a ready PR is not stalled" "$ready
$nudge"
pr 2 MERGED quiet=121
beats "a merged PR is not stalled" ""
closed "a merged PR is not stalled" "b"

healthy
{ item 3 open 61; item 4 answered 120; } | inbox
COS_HUMAN_WAIT_MIN=90 beats "wait under COS_HUMAN_WAIT_MIN" ""
notified "wait under COS_HUMAN_WAIT_MIN" ""
beats "human waiting" ""
notified "human waiting" "--notify me cos-x #3 waits on you: Merge?"
beats "reminded ask, re-armed" "" "decision: human-wait:#3"
notified "reminded ask, re-armed" ""
touch "$tmp/close-down"
pr 2 MERGED
beats "reminded ask rides the next line" "decision: human-wait:#3 ops: close-failed:b"
notified "reminded ask rides the next line" "$ended_b
me/b-2 cos-heartbeat: cos close b refused: cos-close: b: refused. Fix what it names; the heartbeat runs it again each cycle."
rm "$tmp/close-down"
pr 2 OPEN
rm "$LEDGER_DIR/heartbeat-sent.json"
touch "$tmp/reason-down"
beats "no reminder possible: wake the chief" "decision: human-wait:#3"
rm "$tmp/reason-down"
rm "$LEDGER_DIR/heartbeat-sent.json"
"$root/bin/cos-heartbeat" >"$tmp/out" &
pid=$!
sleep 1
kill "$pid" 2>/dev/null || fail "reminder loop: exited with '$(cat "$tmp/out")'"
wait "$pid" 2>/dev/null || true
notified "reminder loop" "--notify me cos-x #3 waits on you: Merge?"

ready="--notify me cos-x a: #1 PR 1 https://github.com/o/r/pull/1 is ready to merge"
healthy
pr 1 OPEN review=APPROVED
beats "approved, green, mergeable" ""
notified "approved, green, mergeable" "$ready (review APPROVED, checks green)"
beats "ready, told once per sha" ""
notified "ready, told once per sha" ""
pr 1 OPEN review=null sha=2222222bbbb
beats "no review required, green, mergeable, new push" ""
notified "no review required, green, mergeable, new push" "$ready (review NONE, checks green)"
pr 1 OPEN review=APPROVED sha=4444444dddd ci=none
beats "approved, no checks yet: not ready" ""
notified "approved, no checks yet: not ready" ""
beats "no checks, under a minute: still not ready" ""
notified "no checks, under a minute: still not ready" ""
age_no_checks() { jq --arg at "$(ago 3)" '.prs.a.no_checks_since = $at' "$LEDGER_DIR/pr-state.json" >"$tmp/snap" &&
  mv "$tmp/snap" "$LEDGER_DIR/pr-state.json"; }
age_no_checks
pr 1 OPEN review=APPROVED sha=5555555eeee ci=none
beats "no checks on a new push: the wait starts over" ""
notified "no checks on a new push: the wait starts over" ""
age_no_checks
beats "no checks for 3 minutes: ready" ""
notified "no checks for 3 minutes: ready" "$ready (review APPROVED, no checks)"
pr 1 OPEN review=APPROVED sha=3333333cccc
touch "$tmp/send-down"
beats "telling the human fails" "decision: pr-ready:a"
rm "$tmp/send-down"
{ task a active 5 1; task b review 50 2 | jq -c '.fields.after = "a"'; } | board
pr 1 OPEN
pr 2 OPEN review=APPROVED
beats "held behind an open task" ""
notified "held behind an open task" ""
{ task a done 5 1; task b review 50 2 | jq -c '.fields.after = "a"'; } | board
beats "the task it waits on is done" ""
notified "the task it waits on is done" "--notify me cos-x b: #2 PR 2 https://github.com/o/r/pull/2 is ready to merge (review APPROVED, checks green)"
healthy
rm -f "$tmp/evidence-calls"
mkdir -p "$tmp/wt-a/.cos"
task a review 5 1 | jq -c --arg w "$tmp/wt-a" '.fields += {worktree: $w}' | board
pr 1 OPEN review=APPROVED
echo "cos-evidence: a: needs fields pr, worktree and evidence" >"$tmp/evidence-a"
ev_hint="its PR is ready but cos evidence fails at the head, so the human was not told; the lead has the failing lines: check it fixes them (cos evidence <lead>), or tell the human"
ev_wake() { printf '%s\n' "me/a cos-heartbeat: PR #1 @ $1 is ready to merge, but cos evidence fails, so the human is not told:" "$2" \
  'do: fix .cos/evidence.json at the PR head until cos evidence "$LEDGER_AS" passes; the ready notice goes out then.'; }
beats "evidence: no evidence field, held" "decision: evidence:a"
sent "evidence: no evidence field, held" "$(ev_wake 1111111 "a: needs fields pr, worktree and evidence")"
log asked "evidence: no evidence field, one alert" "ask - evidence:a: PR #1 is ready but cos evidence fails at 1111111: a: needs fields pr, worktree and evidence; $ev_hint --to driver --as heartbeat --json --key alert:evidence:a#1"
bells "evidence: no evidence field, rung" "--notify me cos-x no chief is live: decision: evidence:a; ledger inbox #10"
beats "evidence: held next cycle" ""
sent "evidence: held next cycle, the lead told once" ""
log evidence-calls "evidence: one check per head" "a"
[[ $("$root/bin/cos-heartbeat" --board | grep -c 'human merges, evidence ✗') == 1 ]] || fail "evidence: board: $("$root/bin/cos-heartbeat" --board)"
task a review 5 1 | jq -c --arg w "$tmp/wt-a" '.fields += {worktree: $w, evidence: ".cos/evidence.json"}' | board
echo "{}" >"$tmp/wt-a/.cos/evidence.json"
pr 1 OPEN review=APPROVED sha=2222222bbbb
echo "cos-evidence: a: stale: evidence at 1111111, PR head 2222222bbbb" >"$tmp/evidence-a"
beats "evidence: stale sha, held" ""
sent "evidence: stale sha, held" "$(ev_wake 2222222 "a: stale: evidence at 1111111, PR head 2222222bbbb")"
log evidence-calls "evidence: checked at the new head" "a"
beats "evidence: stale, next cycle" ""
log evidence-calls "evidence: stale, not checked again" ""
pr 1 OPEN review=APPROVED sha=3333333cccc
echo "cos-evidence: a: gh pr view https://github.com/o/r/pull/1 failed" >"$tmp/evidence-a"
beats "evidence: gh failed, no verdict" ""
sent "evidence: gh failed, lead not told" ""
log answered "evidence: gh failed, alert kept" ""
beats "evidence: gh failed, next cycle" ""
log evidence-calls "evidence: gh failed, asked again" "a
a"
echo "cos-evidence: a: fails: mergeable (exit 1): gh pr view 1 --json mergeable" >"$tmp/evidence-a"
beats "evidence: a criterion reading the PR fails" ""
sent "evidence: a criterion reading the PR fails, lead told" "$(ev_wake 3333333 "a: fails: mergeable (exit 1): gh pr view 1 --json mergeable")"
beats "evidence: that verdict kept" ""
log evidence-calls "evidence: that verdict, one check" "a"
rm "$tmp/evidence-a"
printf '%s\n' "review: bin/x:12: the retry loop" "unproven: not run on Linux" "noise: dropped" >"$tmp/evidence-ok-a"
touch -t 203001010000 "$tmp/wt-a/.cos/evidence.json"
beats "evidence: passes" ""
notified "evidence: passes, ready with what to review" "--notify me cos-x a: #1 PR 1 https://github.com/o/r/pull/1 is ready to merge (review APPROVED, checks green); review bin/x:12: the retry loop; unproven: not run on Linux"
rm "$tmp/evidence-ok-a"
log answered "evidence: passes, alert cleared" "answer 10 cleared --as heartbeat"
log evidence-calls "evidence: rewritten file checked again" "a"
beats "evidence: passed, next cycle" ""
log evidence-calls "evidence: passed, not checked again" ""
rm -rf "$tmp/wt-a"
healthy
pr 1 OPEN review=CHANGES_REQUESTED
beats "changes requested is not ready" ""
rm -f "$tmp/notified" "$LEDGER_DIR/heartbeat-sent.json"
pr 1 OPEN review=APPROVED ci=PENDING
beats "approved, checks pending" ""
pr 1 OPEN review=APPROVED threads=1
beats "approved, thread open" ""
sent "approved, thread open: a wake, not a ready notice" "me/a WAKE review-threads · PR #1 @ 1111111
thread: a.py:1 rev: fix 0 https://github.com/o/r/pull/1#t0
do: reply to and resolve each thread; push once, then end your turn."
healthy
for i in $(seq 1 20); do printf 'tests\trun\t2026-11-19T10:00:%02d.0000000Z log line %s\n' "$i" "$i"; done >"$tmp/log-2"
pr 2 OPEN failed=test
beats "CI turns red: one wake" ""
sent "CI turns red: one wake" "me/b-2 WAKE ci-failed · PR #2 @ 1111111
failed: test https://github.com/o/r/actions/runs/9/job/2
$(for i in $(seq 6 20); do echo "  log line $i"; done)
do: fix the failed checks; push once, then end your turn."
beats "same sha and flags: no second wake" ""
sent "same sha and flags: no second wake" ""
pr 2 OPEN failed=test threads=1
beats "a thread opens on the same sha: wake" ""
[[ $(sed -n '1p;$p' "$tmp/notified") == "me/b-2 WAKE ci-failed+review-threads · PR #2 @ 1111111
do: fix the failed checks; reply to and resolve each thread; push once, then end your turn." ]] ||
  fail "a thread opens on the same sha: notified '$(cat "$tmp/notified")'"
grep -qxF "thread: a.py:1 rev: fix 0 https://github.com/o/r/pull/2#t0" "$tmp/notified" ||
  fail "a thread opens on the same sha: no thread line"
rm "$tmp/notified"
pr 2 OPEN failed=test threads=2
beats "another thread on the same sha: wake" ""
[[ $(grep -c '^thread: ' "$tmp/notified") == 2 ]] || fail "another thread: notified '$(cat "$tmp/notified")'"
rm "$tmp/notified"
pr 2 OPEN failed=test threads=2
beats "same threads again: no wake" ""
sent "same threads again: no wake" ""
pr 2 OPEN failed=test threads=2 reply=me
beats "the lead replies in a thread: no wake" ""
sent "the lead replies in a thread: no wake" ""
pr 2 OPEN failed=test threads=2 reply=rev
beats "the reviewer answers in a thread: wake" ""
grep -qxF "thread: a.py:1 rev: fix 0 https://github.com/o/r/pull/2#t0 · latest rev: answer" "$tmp/notified" ||
  fail "the reviewer answers in a thread: notified '$(cat "$tmp/notified")'"
rm "$tmp/notified"
pr 2 OPEN sha=2222222bbbb mergeable=CONFLICTING failed=test
beats "conflict and red: one combined wake" ""
[[ $(sed -n '1,4p;$p' "$tmp/notified") == "me/b-2 WAKE conflict+ci-failed · PR #2 @ 2222222
round 2: the same checks failed on your last head too; reproduce the failure locally before the next push
conflict: feat conflicts with main @ 9c1d2e4
failed: test https://github.com/o/r/actions/runs/9/job/2
do: merge main in and resolve the conflicts; fix the failed checks; push once, then end your turn." ]] ||
  fail "conflict and red: notified '$(cat "$tmp/notified")'"
rm "$tmp/notified"
pr 2 OPEN sha=2222222bbbb mergeable=CONFLICTING failed=test
beats "same conflict, same base: no wake" ""
sent "same conflict, same base: no wake" ""
pr 2 OPEN sha=2222222bbbb mergeable=CONFLICTING failed=test base=8c09e47ffff
beats "conflict again after the base moved: wake" ""
[[ $(sed -n '1p;3p' "$tmp/notified") == "me/b-2 WAKE conflict+ci-failed · PR #2 @ 2222222
conflict: feat conflicts with main @ 8c09e47" ]] || fail "base moved, conflict: notified '$(cat "$tmp/notified")'"
rm "$tmp/notified"
pr 2 OPEN sha=3333333cccc
beats "green, waiting on review: no wake" ""
sent "green, waiting on review: no wake" ""
pr 2 OPEN sha=3333333cccc base=8888888eeee
beats "base moved without conflict: no wake" ""
sent "base moved without conflict: no wake" ""
pr 2 OPEN sha=3333333cccc ci=PENDING
beats "checks running: no wake" ""
sent "checks running: no wake" ""
pr 2 OPEN sha=3333333cccc review=CHANGES_REQUESTED
beats "changes requested: wake" ""
sent "changes requested: wake" "me/b-2 WAKE changes-requested · PR #2 @ 3333333
review: CHANGES_REQUESTED
do: address the requested changes; push once, then end your turn."
pr 2 OPEN sha=3333333cccc
beats "fixed: no wake" ""
pr 2 OPEN sha=3333333cccc review=CHANGES_REQUESTED
beats "the same flags come back on the same sha: no second wake" ""
sent "the same flags come back on the same sha: no second wake" ""
workers a c other
pr 2 OPEN sha=5555555eeee failed=test
beats "lead gone: resumed with the packet" ""
resumed "lead gone: resumed with the packet" "b"
log resume-task "lead gone: resume task is the packet" "WAKE ci-failed · PR #2 @ 5555555
failed: test https://github.com/o/r/actions/runs/9/job/2
$(for i in $(seq 6 20); do echo "  log line $i"; done)
do: fix the failed checks; push once, then end your turn."
sent "lead gone: nothing sent" ""
beats "lead still gone: chief, no second resume" "ops: no-worker:b"
resumed "lead still gone: no second resume" ""
workers a b c other
beats "lead back: already woken for this sha" ""
sent "lead back: already woken for this sha" ""
pr 2 MERGED sha=5555555eeee failed=test
beats "merged: close path unchanged" ""
closed "merged: close path unchanged" "b"
notified "merged: close path unchanged" "$ended_b
$popped_b"
healthy
rm "$tmp/log-2"
pr 2 OPEN failed=test
beats "no log tail: wake without it" ""
sent "no log tail: wake without it" "me/b-2 WAKE ci-failed · PR #2 @ 1111111
failed: test https://github.com/o/r/actions/runs/9/job/2
do: fix the failed checks; push once, then end your turn."
pr 2 OPEN quiet=121 sha=7777777aaaa ci=PENDING
beats "checks never settle, nothing open: human told" ""
notified "checks never settle, nothing open: human told" "--notify me cos-x PR https://github.com/o/r/pull/2 has had no GitHub activity for 120 minutes: checks PENDING, review REVIEW_REQUIRED"
{ task c review 5 6; } | board
workers c
pr 6 OPEN failed=test
beats "lead named like another" ""
[[ $(head -1 "$tmp/notified") == "me/c WAKE ci-failed · PR #6 @ 1111111" ]] ||
  fail "lead named like another: notified '$(cat "$tmp/notified")'"
rm "$tmp/notified"
healthy
pr 1 OPEN failed=test
touch "$tmp/send-down"
beats "send fails: wake the chief" "ops: no-worker:a"
rm "$tmp/send-down"
beats "send fails: retried next cycle" ""
[[ $(head -1 "$tmp/notified") == "me/a WAKE ci-failed · PR #1 @ 1111111" ]] ||
  fail "send fails: retried next cycle: notified '$(cat "$tmp/notified")'"
rm "$tmp/notified"
{ task a done 5 1; task f review 5 5; } | board
workers f
pr 5 OPEN failed=test
beats "lead with no session: wake the chief" "ops: no-worker:f"

woken_back() {
  jq --arg w "$1:woken-at" --argjson d "$(( $2 * 60 ))" '.[$w] |= (tonumber - $d | tostring)' \
    "$LEDGER_DIR/heartbeat-sent.json" >"$tmp/sent.next" && mv "$tmp/sent.next" "$LEDGER_DIR/heartbeat-sent.json"
}
u2=https://github.com/o/r/pull/2
unresolved_hint="a WAKE it was sent is still its PR's state: read the PR (cos pr <lead>) and ledger show <lead>, then re-brief it, take it over or tell the human"
healthy
pr 2 OPEN failed=test
beats "unresolved: the wake" ""
rm "$tmp/notified"
woken_back "$u2" 119
beats "unresolved: not before the stale time" ""
woken_back "$u2" 1
COS_WAKE_STALE_MIN=180 beats "unresolved: under COS_WAKE_STALE_MIN" ""
beats "unresolved: after the stale time" "ops: unresolved:b@1111111"
[[ $(cat "$tmp/asked") == "ask - unresolved:b@1111111: WAKE ci-failed · PR #2 delivered 2h ago; $unresolved_hint --to driver --as heartbeat --json --key alert:unresolved:b@1111111#1" ]] ||
  fail "unresolved: after the stale time: asked '$(cat "$tmp/asked")'"
bells "unresolved: after the stale time" "--notify me cos-x no chief is live: ops: unresolved:b@1111111; ledger inbox #10"
beats "unresolved: once per wake key" ""
sent "unresolved: once per wake key" ""
[[ $(grep -c . "$tmp/asked") == 1 ]] || fail "unresolved: once per wake key: asked '$(cat "$tmp/asked")'"
{ task a active 5 1; task b blocked 50 2 | jq -c '.fields.wait_for = "a"'; task c blocked 90; } | board
beats "unresolved: a lead waiting on a dependency keeps it" ""
[[ ! -e $tmp/answered && $(grep -c . "$tmp/asked") == 1 ]] ||
  fail "unresolved: a waiting lead keeps it: answered '$(cat "$tmp/answered" 2>/dev/null)', asked '$(cat "$tmp/asked")'"
{ task a active 5 1; task b review 50 2; task c blocked 90; } | board
mv "$tmp/pr-2" "$tmp/pr-2.kept"
beats "unresolved: a failed read keeps it" "" 2>/dev/null
[[ ! -e $tmp/answered ]] || fail "unresolved: a failed read keeps it: answered '$(cat "$tmp/answered")'"
mv "$tmp/pr-2.kept" "$tmp/pr-2"
pr 2 OPEN sha=2222222bbbb failed=test
beats "unresolved: a push clears it" ""
log answered "unresolved: a push clears it" "answer 10 cleared --as heartbeat"
split_bells
[[ $(head -1 "$tmp/notified") == "me/b-2 WAKE ci-failed · PR #2 @ 2222222" ]] ||
  fail "unresolved: a push wakes the lead: notified '$(cat "$tmp/notified")'"
rm "$tmp/notified"
woken_back "$u2" 300
beats "unresolved: one paced cycle hours after the wake" "ops: unresolved:b@2222222"
grep -qF "ask - unresolved:b@2222222: WAKE ci-failed · PR #2 delivered 5h ago; " "$tmp/asked" ||
  fail "unresolved: one paced cycle: asked '$(cat "$tmp/asked")'"
pr 2 MERGED sha=2222222bbbb failed=test
beats "unresolved: the PR ending clears it" ""
log answered "unresolved: the PR ending clears it" "answer 11 cleared --as heartbeat"
closed "unresolved: the PR ending clears it" "b"

round_mark() {
  jq -r '."ci-rounds:b" // "" | if . == "" then "" else fromjson | "\(.round) \(.sha[:7])" end' "$LEDGER_DIR/heartbeat-sent.json"
}
wake_head() {
  split_bells
  [[ $(sed -n 1,2p "$tmp/notified" 2>/dev/null) == "$2" && $(grep -c '^me/' "$tmp/notified") == 1 ]] ||
    fail "$1: notified '$(cat "$tmp/notified" 2>/dev/null)'"
  rm "$tmp/notified"
}
again="the same checks failed on your last head too; reproduce the failure locally before the next push"
rounds_hint="the same CI check failed on 3 or more of its heads in a row: read the PR (cos pr <lead>) and ledger show <lead>, then re-brief it, take it over or tell the human"
healthy
rm -f "$tmp/log-2"
pr 2 OPEN failed=test
beats "ci rounds: first red head" ""
wake_head "ci rounds: first red head, no round line" "me/b-2 WAKE ci-failed · PR #2 @ 1111111
failed: test https://github.com/o/r/actions/runs/9/job/2"
[[ $(round_mark) == "1 1111111" ]] || fail "ci rounds: first red head: mark '$(round_mark)'"
pr 2 OPEN sha=2222222bbbb ci=PENDING
beats "ci rounds: pending on a new head" ""
pr 2 OPEN sha=2222222bbbb mergeable=CONFLICTING ci=PENDING
beats "ci rounds: a conflict wake" ""
wake_head "ci rounds: a conflict wake" "me/b-2 WAKE conflict · PR #2 @ 2222222
conflict: feat conflicts with main @ 9c1d2e4"
[[ $(round_mark) == "1 1111111" ]] || fail "ci rounds: pending and a conflict count nothing: mark '$(round_mark)'"
pr 2 OPEN sha=2222222bbbb failed=test
touch "$tmp/send-down"
beats "ci rounds: a failed send" "ops: no-worker:b"
rm "$tmp/send-down"
[[ $(round_mark) == "1 1111111" ]] || fail "ci rounds: a failed send counts nothing: mark '$(round_mark)'"
beats "ci rounds: the same check on a new head" ""
wake_head "ci rounds: round 2 in the packet" "me/b-2 WAKE ci-failed · PR #2 @ 2222222
round 2: $again"
pr 2 OPEN sha=2222222bbbb failed=test threads=1
beats "ci rounds: a thread on the same head" ""
wake_head "ci rounds: the same head keeps its round" "me/b-2 WAKE ci-failed+review-threads · PR #2 @ 2222222
round 2: $again"
[[ $(round_mark) == "2 2222222" ]] || fail "ci rounds: the same head keeps its round: mark '$(round_mark)'"
rm -f "$tmp/asked" "$tmp/answered" "$tmp/bells"
pr 2 OPEN sha=3333333cccc failed=test
beats "ci rounds: round 3 tells the chief" "ops: ci-rounds:b@3333333"
wake_head "ci rounds: round 3 in the packet" "me/b-2 WAKE ci-failed · PR #2 @ 3333333
round 3: $again; the chief has been told"
[[ $(cat "$tmp/asked") == "ask - ci-rounds:b@3333333: round 3: test failed again on PR #2 @ 3333333; $rounds_hint --to driver --as heartbeat --json --key alert:ci-rounds:b@3333333#1" ]] ||
  fail "ci rounds: round 3 tells the chief: asked '$(cat "$tmp/asked")'"
beats "ci rounds: told once per head" ""
sent "ci rounds: told once per head" ""
pr 2 OPEN sha=4444444dddd failed=test
beats "ci rounds: each further red head tells the chief" "ops: ci-rounds:b@4444444"
wake_head "ci rounds: waking goes on" "me/b-2 WAKE ci-failed · PR #2 @ 4444444
round 4: $again; the chief has been told"
log answered "ci rounds: the last head's alert cleared" "answer 10 cleared --as heartbeat"
got=$("$root/bin/cos-heartbeat" --board | grep '^  b ')
[[ $got == *"next: lead fixing ci-failed, lead woken "*" ago, no push since, ci round 4, chief told: ci-rounds" ]] ||
  fail "ci rounds: board: got '$got'"
pr 2 OPEN sha=5555555eeee failed=build
beats "ci rounds: another failing check starts over" ""
wake_head "ci rounds: another failing check, no round line" "me/b-2 WAKE ci-failed · PR #2 @ 5555555
failed: build https://github.com/o/r/actions/runs/9/job/2"
[[ $(round_mark) == "1 5555555" ]] || fail "ci rounds: another failing check: mark '$(round_mark)'"
log answered "ci rounds: round 1 clears the alert" "answer 11 cleared --as heartbeat"
pr 2 OPEN sha=6666666ffff failed=build
beats "ci rounds: round 2 again" ""
wake_head "ci rounds: round 2 again" "me/b-2 WAKE ci-failed · PR #2 @ 6666666
round 2: $again"
pr 2 OPEN sha=6666666ffff
beats "ci rounds: green" ""
[[ $(round_mark) == "" ]] || fail "ci rounds: green starts over: mark '$(round_mark)'"
pr 2 OPEN sha=7777777aaaa failed=build
beats "ci rounds: red after green" ""
wake_head "ci rounds: red after green is round 1" "me/b-2 WAKE ci-failed · PR #2 @ 7777777
failed: build https://github.com/o/r/actions/runs/9/job/2"
jq '."ci-rounds:b" |= (fromjson | .owner = "claude-code:chief-0" | tojson)' "$LEDGER_DIR/heartbeat-sent.json" >"$tmp/sent.next" &&
  mv "$tmp/sent.next" "$LEDGER_DIR/heartbeat-sent.json"
pr 2 OPEN sha=8888888bbbb failed=build
beats "ci rounds: a new owner" ""
wake_head "ci rounds: a new owner starts over" "me/b-2 WAKE ci-failed · PR #2 @ 8888888
failed: build https://github.com/o/r/actions/runs/9/job/2"
[[ $(round_mark) == "1 8888888" ]] || fail "ci rounds: a new owner: mark '$(round_mark)'"
pr 2 OPEN sha=9999999cccc ci=FAILURE
beats "ci rounds: an unnamed failure" ""
wake_head "ci rounds: an unnamed failure" "me/b-2 WAKE ci-failed · PR #2 @ 9999999
failed: checks failed"
pr 2 OPEN sha=aaaaaaa1111 ci=FAILURE
beats "ci rounds: another unnamed failure" ""
wake_head "ci rounds: unnamed failures start over" "me/b-2 WAKE ci-failed · PR #2 @ aaaaaaa
failed: checks failed"
[[ $(round_mark) == "1 aaaaaaa" ]] || fail "ci rounds: unnamed failures: mark '$(round_mark)'"
pr 2 MERGED sha=aaaaaaa1111 ci=FAILURE
beats "ci rounds: the PR ends" ""
[[ $(round_mark) == "" ]] || fail "ci rounds: the PR ending drops the mark: '$(round_mark)'"

wakes() {
  jq -se "$2" "$LEDGER_DIR/wakes.jsonl" >/dev/null 2>&1 ||
    fail "$1: wakes.jsonl '$(cat "$LEDGER_DIR/wakes.jsonl" 2>/dev/null)'"
}
u=https://github.com/o/r/pull/2
open_mark() {
  [[ $(jq -r --arg k "$u:wake-open" '.[$k] | if . == "" then . else capture("^(?<id>[0-9a-f]{12}) [0-9]+$").id end' \
    "$LEDGER_DIR/heartbeat-sent.json") == "$2" ]] ||
    fail "$1: marks '$(cat "$LEDGER_DIR/heartbeat-sent.json")'"
}
back_wake() {
  jq --arg w "$1:woken-at" --arg o "$1:wake-open" --argjson d "$2" '.[$w] |= (tonumber - $d | tostring)
    | .[$o] |= (split(" ") | "\(.[0]) \(.[1] | tonumber - $d)")' \
    "$LEDGER_DIR/heartbeat-sent.json" >"$tmp/sent.next" && mv "$tmp/sent.next" "$LEDGER_DIR/heartbeat-sent.json"
}
healthy
pr 2 OPEN failed=test
beats "wake log: one line per delivered wake" ""
rm "$tmp/notified"
wakes "wake log: one line per delivered wake" 'length == 1 and (.[0] |
  keys == ["at", "conv", "failed", "flags", "id", "kind", "lead", "number", "owner", "pr", "sha", "task", "threads", "v", "via"]
  and .v == 1 and .kind == "wake" and (.id | test("^[0-9a-f]{12}$"))
  and (.at | test("^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$"))
  and .task == "b" and .lead == "b" and .owner == "claude-code:chief-1" and .conv == "claude-code:conv-b"
  and .via == "lead" and .pr == "https://github.com/o/r/pull/2" and .number == 2 and .sha == "1111111aaaa"
  and .flags == ["ci-failed"] and .failed == ["test"] and .threads == 0)'
open_mark "wake log: wake-open mark" "$(jq -r .id "$LEDGER_DIR/wakes.jsonl")"
beats "wake log: same key, no second line" ""
sent "wake log: same key, no second line" ""
wakes "wake log: same key, no second line" 'length == 1'
healthy
pr 2 OPEN failed=test
touch "$tmp/send-down"
beats "wake log: failed send" "ops: no-worker:b"
[[ ! -e $LEDGER_DIR/wakes.jsonl ]] || fail "wake log: failed send, no line: $(cat "$LEDGER_DIR/wakes.jsonl")"
rm "$tmp/send-down"
beats "wake log: failed send, then sent" ""
rm "$tmp/notified"
wakes "wake log: failed send, no line" 'length == 1 and .[0].via == "lead"'
healthy
workers a c other
pr 2 OPEN failed=test
beats "wake log: gone lead" ""
resumed "wake log: gone lead resumed" "b"
rm -f "$tmp/resume-task"
wakes "wake log: gone lead, via resume, its conversation from the worker record" 'length == 1 and (.[0] | .via == "resume" and .conv == "claude-code:conv-b" and .task == "b")'
healthy
mkdir "$LEDGER_DIR/wakes.jsonl"
pr 2 OPEN failed=test
got=$("$root/bin/cos-heartbeat" --once 2>"$tmp/err") || fail "wake log: unwritable log, the wake stands: exited $?"
[[ -z $got && $(grep -c '^me/b-2 WAKE ci-failed' "$tmp/notified") == 1 ]] ||
  fail "wake log: unwritable log, the wake stands: got '$got', notified '$(cat "$tmp/notified")'"
grep -q "^cos-heartbeat: cannot write $LEDGER_DIR/wakes.jsonl" "$tmp/err" && [[ $(grep -c wakes.jsonl "$tmp/err") == 1 ]] ||
  fail "wake log: unwritable log, the wake stands: stderr '$(cat "$tmp/err")'"
rm "$tmp/notified"
jq -e '(."https://github.com/o/r/pull/2:wake" | startswith("1111111aaaa/ci-failed/")) and ."https://github.com/o/r/pull/2:wake-open" == ""' \
  "$LEDGER_DIR/heartbeat-sent.json" >/dev/null || fail "wake log: unwritable log, the wake stands: marks '$(cat "$LEDGER_DIR/heartbeat-sent.json")'"
beats "wake log: unwritable log, no second wake" ""
sent "wake log: unwritable log, no second wake" ""
rmdir "$LEDGER_DIR/wakes.jsonl"
healthy
printf '{"v":1,"kind":"wake","id":"old","at":"%s"}\n{"v":1,"kind":"wa' "$(ago 60)" >"$LEDGER_DIR/wakes.jsonl"
pr 2 OPEN failed=test
beats "wake log: torn tail" ""
rm "$tmp/notified"
wakes "wake log: torn tail repaired" 'length == 2 and .[0].id == "old" and .[1].task == "b"'
healthy
pr 2 OPEN failed=test
beats "wake log: outcome, the wake" ""
rm "$tmp/notified"
back_wake "$u" 1200
pr 2 OPEN sha=2222222bbbb
beats "wake log: the flag clears" ""
sent "wake log: the flag clears, no wake" ""
wakes "wake log: outcome when the flag clears" 'length == 2 and .[0].kind == "wake" and .[1].wake == .[0].id and (.[1] |
  keys == ["after_s", "at", "cleared", "kind", "pushed", "sha", "state", "still", "v", "wake"]
  and .v == 1 and .kind == "outcome" and (.at | test("^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$"))
  and .after_s >= 1200 and .after_s < 1260 and .state == "OPEN" and .sha == "2222222bbbb"
  and .pushed == true and .cleared == ["ci-failed"] and .still == [])'
open_mark "wake log: outcome when the flag clears" ""
beats "wake log: one outcome per wake" ""
wakes "wake log: one outcome per wake" 'length == 2'
healthy
pr 2 OPEN failed=test
beats "wake log: crash after the outcome, the wake" ""
rm "$tmp/notified"
back_wake "$u" 1200
cp "$LEDGER_DIR/heartbeat-sent.json" "$tmp/sent.before"
pr 2 OPEN sha=2222222bbbb
beats "wake log: crash after the outcome, the outcome" ""
mv "$tmp/sent.before" "$LEDGER_DIR/heartbeat-sent.json"
back_wake "$u" 300
pr 2 OPEN sha=3333333cccc
beats "wake log: crash after the outcome, the next read" ""
wakes "wake log: crash after the outcome, one outcome" 'length == 2 and (.[1] | .kind == "outcome"
  and .sha == "2222222bbbb" and .after_s >= 1200 and .after_s < 1260)'
open_mark "wake log: crash after the outcome, mark cleared" ""
healthy
pr 2 OPEN failed=test
beats "wake log: torn outcome, the wake" ""
rm "$tmp/notified"
printf '{"v":1,"kind":"outcome","wake":"%s","at":"%s","after_s":1,"state":"OPEN","sha":"2222222bbbb","pushed":true,"cleared":["ci-failed"],"still":[]}' \
  "$(jq -r .id "$LEDGER_DIR/wakes.jsonl")" "$(ago 0)" >>"$LEDGER_DIR/wakes.jsonl"
pr 2 OPEN sha=2222222bbbb
beats "wake log: torn outcome" ""
[[ -z $(tail -c1 "$LEDGER_DIR/wakes.jsonl") ]] || fail "wake log: torn outcome, written whole: '$(cat "$LEDGER_DIR/wakes.jsonl")'"
wakes "wake log: torn outcome, one outcome" 'length == 2 and .[1].wake == .[0].id and (.[1] | .kind == "outcome"
  and .sha == "2222222bbbb" and .pushed and .cleared == ["ci-failed"])'
open_mark "wake log: torn outcome, mark cleared" ""
healthy
pr 2 OPEN failed=test
beats "wake log: incomplete outcome, the wake" ""
rm "$tmp/notified"
printf '{"v":1,"kind":"outcome","wake":"%s","at":"%s","after_s":1,"state":"OPEN","sha":"2222222bbbb","pushed":"true","cleared":["ci-failed"],"still":[]}\n' \
  "$(jq -r .id "$LEDGER_DIR/wakes.jsonl")" "$(ago 0)" >>"$LEDGER_DIR/wakes.jsonl"
pr 2 OPEN sha=2222222bbbb
beats "wake log: incomplete outcome" ""
wakes "wake log: incomplete outcome, a complete one follows" 'length == 3 and .[2].wake == .[0].id
  and (.[2] | .kind == "outcome" and .pushed == true and .cleared == ["ci-failed"] and .still == [])'
open_mark "wake log: incomplete outcome, mark cleared" ""
race=$tmp/race
race_ledger() {
  rm -rf "$race"; mkdir -p "$race/y"
  : >"$race/y/events.jsonl"
  { task b review 5 2; } | jq -s '{tasks: ., inbox: {}}' >"$race/y/board.json"
}
overlap() {
  local label=$1 racer; shift
  touch "$tmp/gh-hold"
  ( unset LEDGER_DIR; COS_STATE=$race "$root/bin/cos-heartbeat" --once --all >"$tmp/race-a" 2>&1 ) &
  racer=$!
  for _ in {1..300}; do [[ -e $tmp/gh-held ]] && break; sleep 0.1; done
  [[ -e $tmp/gh-held ]] || fail "$label: A read nothing: $(cat "$tmp/race-a")"
  pr 2 "$@"
  ( unset LEDGER_DIR; COS_STATE=$race "$root/bin/cos-heartbeat" --once --all >/dev/null 2>&1 ) ||
    fail "$label, B: exited $?"
  rm "$tmp/gh-held"
  wait "$racer" || fail "$label, A: exited $?: $(cat "$tmp/race-a")"
}
healthy
race_ledger
pr 2 OPEN
rm -f "$tmp/graphql-calls"
overlap "wake log: overlapping runs" OPEN sha=2222222bbbb failed=test
[[ $(grep -c . "$tmp/graphql-calls") == 3 ]] || fail "wake log: overlapping runs, A reads again: calls '$(cat "$tmp/graphql-calls")'"
[[ $(grep -c '^me/b-2 WAKE ci-failed' "$tmp/notified") == 1 ]] || fail "wake log: overlapping runs: sent '$(cat "$tmp/notified")'"
rm "$tmp/notified"
LEDGER_DIR=$race/y wakes "wake log: overlapping runs, no outcome from the stale read" 'length == 1
  and (.[0] | .kind == "wake" and .sha == "2222222bbbb")'
LEDGER_DIR=$race/y open_mark "wake log: overlapping runs, the wake stays open" "$(jq -r .id "$race/y/wakes.jsonl")"
LEDGER_DIR=$race/y back_wake "$u" 600
pr 2 OPEN sha=3333333cccc
( unset LEDGER_DIR; COS_STATE=$race "$root/bin/cos-heartbeat" --once --all >/dev/null 2>&1 ) ||
  fail "wake log: overlapping runs, a fresh read: exited $?"
LEDGER_DIR=$race/y wakes "wake log: overlapping runs, a fresh read writes the outcome" 'length == 2 and .[1].wake == .[0].id
  and (.[1] | .kind == "outcome" and .sha == "3333333cccc" and .pushed and .cleared == ["ci-failed"]
  and .after_s >= 600 and .after_s < 660)'
healthy
race_ledger
pr 2 OPEN threads=1
overlap "wake log: overlapping runs, old head with work" OPEN sha=2222222bbbb failed=test
[[ $(grep -c WAKE "$tmp/notified") == 1 && $(grep -c '^me/b-2 WAKE ci-failed · PR #2 @ 2222222' "$tmp/notified") == 1 ]] ||
  fail "wake log: overlapping runs, old head with work: sent '$(cat "$tmp/notified")'"
rm "$tmp/notified"
LEDGER_DIR=$race/y wakes "wake log: overlapping runs, nothing from the old head" 'length == 1
  and all(.[]; .sha == "2222222bbbb")'
healthy
race_ledger
pr 2 OPEN failed=test
overlap "wake log: overlapping runs, both heads red" OPEN sha=2222222bbbb failed=test
[[ $(grep -c WAKE "$tmp/notified") == 1 && $(grep -c '^me/b-2 WAKE ci-failed · PR #2 @ 2222222' "$tmp/notified") == 1 ]] ||
  fail "wake log: overlapping runs, both heads red: sent '$(cat "$tmp/notified")'"
rm "$tmp/notified"
LEDGER_DIR=$race/y wakes "wake log: overlapping runs, both heads red, nothing from the old head" 'length == 1
  and all(.[]; .sha == "2222222bbbb")'
rm -rf "$race" "$tmp/race-a"
healthy
pr 2 OPEN failed=test
beats "wake log: read failed, the wake" ""
rm "$tmp/notified"
rm "$tmp/pr-2"
beats "wake log: PR read failed" ""
wakes "wake log: PR read failed, no outcome" 'length == 1'
pr 2 OPEN sha=2222222bbbb
beats "wake log: PR read again" ""
wakes "wake log: PR read failed, no outcome" 'length == 2 and .[1].kind == "outcome" and .[1].pushed == true'
mkdir -p "$tmp/clock"
cat >"$tmp/clock/sitecustomize.py" <<'PY'
import os
import time
if os.environ.get("COS_TEST_NOW"):
    time.time = lambda now=float(os.environ["COS_TEST_NOW"]): now
PY
now=$(python3 -c 'import time; print(int(time.time()) + 0.9)')
healthy
pr 2 OPEN failed=test
PYTHONPATH=$tmp/clock COS_TEST_NOW=$now beats "wake log: merge, the wake" ""
rm "$tmp/notified"
pr 2 MERGED
PYTHONPATH=$tmp/clock COS_TEST_NOW=$now beats "wake log: merged" ""
closed "wake log: outcome on merge, the task closes" "b"
rm -f "$tmp/notified"
wakes "wake log: outcome on merge" 'length == 2 and (.[1] | .kind == "outcome" and .state == "MERGED"
  and .after_s == 0 and .pushed == false and .cleared == ["ci-failed"] and .still == [])'
healthy
pr 2 OPEN failed=test
beats "wake log: flag set changes, the wake" ""
rm "$tmp/notified"
pr 2 OPEN failed=test threads=1
beats "wake log: a thread opens" ""
rm "$tmp/notified"
wakes "wake log: flag set changes: outcome, then a new wake" 'length == 3 and .[1].wake == .[0].id and (.[1] |
  .kind == "outcome" and .pushed == false and .cleared == [] and .still == ["ci-failed"] and (has("next") | not))
  and (.[2] | .kind == "wake" and .flags == ["ci-failed", "review-threads"] and .threads == 1)'
pr 2 OPEN failed=test threads=2
beats "wake log: another thread" ""
rm "$tmp/notified"
wakes "wake log: next wake closes the last" 'length == 5 and .[4].wake == .[2].id and .[4].next == .[3].id
  and (.[4] | .kind == "outcome" and .pushed == false and .cleared == [] and .still == ["ci-failed", "review-threads"])
  and .[3].kind == "wake" and .[3].threads == 2'
open_mark "wake log: next wake closes the last" "$(jq -sr '.[3].id' "$LEDGER_DIR/wakes.jsonl")"
healthy
{ jq -nc --arg at "$(ago $((91 * 1440)))" '{v: 1, kind: "wake", id: ("old" + (range(2) | tostring)), at: $at}'
  jq -nc --arg at "$(ago 1440)" '{v: 1, kind: "wake", id: "recent", at: $at}'; } >"$LEDGER_DIR/wakes.jsonl"
beats "wake log: old lines" ""
wakes "wake log: lines older than 90 days pruned" 'length == 1 and .[0].id == "recent"'
[[ -z $(find "$LEDGER_DIR" -name '.wakes.*') ]] || fail "wake log: lines older than 90 days pruned: $(ls -a "$LEDGER_DIR")"
before="$(ls -i "$LEDGER_DIR/wakes.jsonl") $(cksum <"$LEDGER_DIR/wakes.jsonl")"
beats "wake log: fresh log" ""
[[ "$(ls -i "$LEDGER_DIR/wakes.jsonl") $(cksum <"$LEDGER_DIR/wakes.jsonl")" == "$before" ]] ||
  fail "wake log: fresh log left alone: $before, now $(ls -i "$LEDGER_DIR/wakes.jsonl") $(cksum <"$LEDGER_DIR/wakes.jsonl")"
healthy
jq -nc --arg at "$(ago 60)" 'range(1; 20002) | {v: 1, kind: "wake", id: "seed-\(.)", at: $at}' >"$LEDGER_DIR/wakes.jsonl"
pr 2 OPEN failed=test
beats "wake log: one wake past the cap" ""
rm "$tmp/notified"
wakes "wake log: capped at 20,000 lines" 'length == 20000 and .[0].id == "seed-3" and (.[-1] | .kind == "wake" and .task == "b")'
healthy
jq -nc --arg at "$(ago 60)" 'range(1; 20002) | {v: 1, kind: "wake", id: "seed-\(.)", at: $at}' >"$LEDGER_DIR/wakes.jsonl"
beats "wake log: over the cap, a quiet cycle" ""
wakes "wake log: over the cap, a quiet cycle prunes" 'length == 20000 and .[0].id == "seed-2" and .[-1].id == "seed-20001"'
healthy
pr 2 OPEN comments=bob:10:c1
beats "a comment on the PR: wake" ""
sent "a comment on the PR: wake" "me/b-2 WAKE pr-comments · PR #2 @ 1111111
comment: bob: note c1 https://github.com/o/r/pull/2#issuecomment-c1
do: answer each PR comment on the PR; push once, then end your turn."
beats "the same comment again: no second wake" ""
sent "the same comment again: no second wake" ""
pr 2 OPEN comments=bob:10:c1,carol:5:c2
beats "a newer comment: wake" ""
sent "a newer comment: wake" "me/b-2 WAKE pr-comments · PR #2 @ 1111111
comment: carol: note c2 https://github.com/o/r/pull/2#issuecomment-c2
do: answer each PR comment on the PR; push once, then end your turn."
pr 2 OPEN comments=bob:10:c1,carol:5:c2,me:2:c3
beats "the lead answers: no wake" ""
sent "the lead answers: no wake" ""
healthy
pr 2 OPEN comments=bob:10:c1 pushed=5
beats "the lead pushed after the comment: no wake" ""
sent "the lead pushed after the comment: no wake" ""
pr 2 OPEN comments=codecov[bot]:10:c1
beats "a bot's comment: no wake" ""
sent "a bot's comment: no wake" ""
pr 2 OPEN comments=bob:10:c1,codecov[bot]:5:c2
beats "a bot's comment after a person's: the person's wakes" ""
sent "a bot's comment after a person's: the person's wakes" "me/b-2 WAKE pr-comments · PR #2 @ 1111111
comment: bob: note c1 https://github.com/o/r/pull/2#issuecomment-c1
do: answer each PR comment on the PR; push once, then end your turn."
healthy
pr 2 OPEN rbodies=alice:10:r1
beats "a review body: wake" ""
sent "a review body: wake" "me/b-2 WAKE pr-comments · PR #2 @ 1111111
review: alice: summary r1 https://github.com/o/r/pull/2#pullrequestreview-r1
do: answer each PR comment on the PR; push once, then end your turn."
healthy
pr 2 OPEN rbodies=alice:10:empty1
beats "a review with no body: no wake" ""
sent "a review with no body: no wake" ""
pr 2 OPEN rbodies=bot[bot]:10:r1
beats "a bot's review body: wake" ""
grep -q "^review: bot\[bot\]: summary r1" "$tmp/notified" || fail "a bot's review body: notified '$(cat "$tmp/notified")'"
rm "$tmp/notified"
healthy
pr 2 OPEN failed=test comments=bob:10:c1
beats "a comment with red checks: one combined wake" ""
[[ $(sed -n '1p;$p' "$tmp/notified") == "me/b-2 WAKE ci-failed+pr-comments · PR #2 @ 1111111
do: fix the failed checks; answer each PR comment on the PR; push once, then end your turn." ]] ||
  fail "comment and red: notified '$(cat "$tmp/notified")'"
rm "$tmp/notified"
ready="--notify me cos-x b: #2 PR 2 https://github.com/o/r/pull/2 is ready to merge (review APPROVED, checks green)"
healthy
pr 2 OPEN review=APPROVED comments=bob:10:c1
beats "approved, a comment unanswered: a wake, not ready" ""
sent "approved, a comment unanswered: a wake, not ready" "me/b-2 WAKE pr-comments · PR #2 @ 1111111
comment: bob: note c1 https://github.com/o/r/pull/2#issuecomment-c1
do: answer each PR comment on the PR; push once, then end your turn."
pr 2 OPEN review=APPROVED comments=bob:10:c1,me:2:c3
beats "approved, the comment answered on the same head: ready" ""
notified "approved, the comment answered on the same head: ready" "$ready
$nudge"
healthy
pr 2 OPEN review=APPROVED rbodies=alice:10:r1:APPROVED
beats "approved with an LGTM body: ready, no wake" ""
notified "approved with an LGTM body: ready, no wake" "$ready"

posted() { log posted "$@"; }
healthy
pr 2 OPEN requested= reviews=alice:CHANGES_REQUESTED,carol:COMMENTED threads=1 by=alice
beats "alice's thread open: no re-request" ""
posted "alice's thread open: no re-request" "api -X POST repos/o/r/pulls/2/requested_reviewers -f reviewers[]=carol"
grep -q "^me/b-2 WAKE review-threads" "$tmp/notified" || fail "alice's thread open: no wake"
rm "$tmp/notified"
pr 2 OPEN requested= reviews=alice:CHANGES_REQUESTED,carol:COMMENTED
beats "push and threads resolved: re-requested" ""
posted "push and threads resolved: re-requested" "api -X POST repos/o/r/pulls/2/requested_reviewers -f reviewers[]=alice"
beats "re-requested once per sha" ""
posted "re-requested once per sha" ""
pr 2 OPEN requested=alice reviews=alice:CHANGES_REQUESTED sha=2222222bbbb
beats "already requested: not re-requested" ""
posted "already requested: not re-requested" ""
pr 2 OPEN requested= reviews=alice:APPROVED,bob:COMMENTED:2222222bbbb sha=2222222bbbb
beats "approved, or reviewed at this head: not re-requested" ""
posted "approved, or reviewed at this head: not re-requested" ""
pr 2 OPEN requested= reviews=erin:COMMENTED approved=erin sha=2222222bbbb
beats "approved, then replied in a thread: not re-requested" ""
posted "approved, then replied in a thread: not re-requested" ""
pr 2 OPEN requested=team:core reviews=bob:COMMENTED sha=2222222bbbb
beats "a team request pending: its member is still re-requested" ""
posted "a team request pending: its member is still re-requested" "api -X POST repos/o/r/pulls/2/requested_reviewers -f reviewers[]=bob"
pr 2 OPEN requested= reviews=alice:CHANGES_REQUESTED:2222222bbbb sha=2222222bbbb
beats "changes requested at this head: the lead's work, no re-request" ""
posted "changes requested at this head: no re-request" ""
[[ $(head -1 "$tmp/notified") == "me/b-2 WAKE changes-requested · PR #2 @ 2222222" ]] ||
  fail "changes requested at this head: notified '$(cat "$tmp/notified" 2>/dev/null)'"
rm "$tmp/notified"
pr 2 OPEN requested= reviews=alice:CHANGES_REQUESTED:2222222bbbb sha=3333333cccc
beats "pushed past requested changes: re-requested, no wake" ""
posted "pushed past requested changes: re-requested" "api -X POST repos/o/r/pulls/2/requested_reviewers -f reviewers[]=alice"
sent "pushed past requested changes: no wake" ""
pr 2 OPEN requested= reviews=alice:COMMENTED,dave:COMMENTED sha=4444444dddd
touch "$tmp/post-down"
beats "re-request fails: chief told" "ops: rerequest:b"
rm "$tmp/post-down"
beats "re-request retried" ""
posted "re-request retried" "api -X POST repos/o/r/pulls/2/requested_reviewers -f reviewers[]=alice -f reviewers[]=dave"
got=$("$root/bin/cos-heartbeat" --board | sed -n '/^since last look/,$p')
[[ $got == "since last look (24h):
  b [#2 PR 2](https://github.com/o/r/pull/2) re-requested review from alice, bob, carol, dave" ]] ||
  fail "board lists the re-requests: got '$got'"

board_is() {
  local got status=0 again
  got=$("$root/bin/cos-heartbeat" --board --live) || status=$?
  [[ $status -eq 0 ]] || fail "$1: exited $status"
  [[ $(head -1 <<<"$got") =~ ^snapshot:\ [0-9]+s\ old\ \(20[0-9-]+T[0-9:]+Z\)$ ]] || fail "$1: header '$(head -1 <<<"$got")'"
  [[ $(sed -n 2p <<<"$got") == "inbox: empty" ]] || fail "$1: inbox line '$(sed -n 2p <<<"$got")'"
  [[ $(sed 1,2d <<<"$got") == "$2" ]] || fail "$1: got '$(sed 1,2d <<<"$got")', want '$2'"
  touch "$tmp/gh-down"
  again=$("$root/bin/cos-heartbeat" --board) || fail "$1, from the snapshot: exited $?"
  rm "$tmp/gh-down"
  [[ ! -e $tmp/gh-called ]] || fail "$1, from the snapshot: called gh $(cat "$tmp/gh-called")"
  [[ $(sed 1,2d <<<"$again") == "$2" ]] || fail "$1, from the snapshot: got '$again'"
  [[ ! -e $tmp/notified && ! -e $LEDGER_DIR/heartbeat-sent.json ]] || fail "$1: sent or marked"
}
url=https://github.com/o/r/pull
healthy
"$root/bin/cos-heartbeat" --board --live >/dev/null || fail "board, schema: --live failed"
jq -e '.schema == 1 and (.checked_at | fromdateiso8601) > 0 and (.prs.a | .cycle and .flags and .wake_key and .task_url)' \
  "$LEDGER_DIR/pr-state.json" >/dev/null || fail "board, schema: $(cat "$LEDGER_DIR/pr-state.json")"
rm "$LEDGER_DIR/pr-state.json"
"$root/bin/cos-heartbeat" --board >"$tmp/out" || fail "board, no snapshot: exited $?"
[[ $(head -1 "$tmp/out") == "snapshot: none yet; run cos board --live, or keep cos heartbeat running" ]] ||
  fail "board, no snapshot: got '$(cat "$tmp/out")'"
board_is "board, healthy" "needs the human:
  a feat-a active [#1 PR 1]($url/1) ci=SUCCESS review=REVIEW_REQUIRED threads=0 worker=live (rex pane) next: waiting on review (head 3h old)
  b feat-b review [#2 PR 2]($url/2) ci=SUCCESS review=REVIEW_REQUIRED threads=0 worker=live (rex pane) next: waiting on review (head 3h old)
leads working:
  c feat-c blocked no PR worker=live (rex pane) next: lead working"
echo tok-o >"$tmp/token-o"
workers a other
( unset CLAUDE_CODE_SESSION_ID
  board_is "board, plain shell" "needs the human:
  a feat-a active [#1 PR 1]($url/1) ci=SUCCESS review=REVIEW_REQUIRED threads=0 worker=live (rex pane) next: waiting on review (head 3h old)
quiet:
  b feat-b review [#2 PR 2]($url/2) ci=SUCCESS review=REVIEW_REQUIRED threads=0 worker=gone (no rex pane) next: resume
  c feat-c blocked no PR worker=gone (no rex pane) next: resume" )
rm "$tmp/token-o"
pr 1 OPEN review=APPROVED threads=2
pr 2 OPEN ci=PENDING
{ task a active 5 1; task b review 50 2; task f review 5 5; task g review 5 6; task h review 5 7; task i active 5 8
  task j review 5 9 | jq -c '.fields.after = "g"'; } | board
pr 5 OPEN failed=test review=APPROVED
pr 6 OPEN review=null
pr 7 MERGED
pr 9 OPEN review=APPROVED
workers a b f g h j
board_is "board, next actions" "needs the human:
  g feat-g review [#6 PR 6]($url/6) ci=SUCCESS review=NONE threads=0 worker=live (rex pane) next: human merges
  j feat-j review [#9 PR 9]($url/9) ci=SUCCESS review=APPROVED threads=0 worker=live (rex pane) next: human merges after g
leads working:
  a feat-a active [#1 PR 1]($url/1) ci=SUCCESS review=APPROVED threads=2 worker=live (rex pane) next: lead fixing review-threads
  b feat-b review [#2 PR 2]($url/2) ci=PENDING review=REVIEW_REQUIRED threads=0 worker=live (rex pane) next: CI running
  f feat-f review [#5 PR 5]($url/5) ci=FAILURE review=APPROVED threads=0 worker=live (rex pane) next: lead fixing ci-failed
quiet:
  h feat-h review [#7 PR 7]($url/7) ci=SUCCESS review=REVIEW_REQUIRED threads=0 worker=live (rex pane) next: close
  i feat-i active $url/8 (gh read failed) worker=gone (no rex pane) next: resume"
rm -f "$LEDGER_DIR/pr-state.json"
{ task a active 5 1; task b review 50 2; } | board
pr 1 OPEN threads=1
pr 2 MERGED
workers a b
"$root/bin/cos-heartbeat" --once >/dev/null || fail "board after a cycle: heartbeat failed"
closed "board after a cycle: b closed" "b"
rm -f "$tmp/notified"
{ task a active 5 1; task b done 50 2; } | board
touch "$tmp/gh-down"
got=$("$root/bin/cos-heartbeat" --board | sed '1,2d; s/woken [0-9]*s ago/woken Ns ago/')
rm "$tmp/gh-down"
[[ $got == "leads working:
  a feat-a active [#1 PR 1]($url/1) ci=SUCCESS review=REVIEW_REQUIRED threads=1 worker=live (rex pane) next: lead fixing review-threads, lead woken Ns ago, no push since
since last look (24h):
  b [#2 PR 2]($url/2) merged" ]] || fail "board after a cycle: got '$got'"
pr 1 OPEN threads=1 sha=2222222bbbb
"$root/bin/cos-heartbeat" --board --live >/dev/null || fail "board, pushed: --live failed"
got=$("$root/bin/cos-heartbeat" --board | sed -n '4s/woken [0-9]*s ago/woken Ns ago/p')
[[ $got == *"next: lead fixing review-threads, lead woken Ns ago, pushed since" ]] || fail "board, pushed: got '$got'"
rm "$tmp/board.json"
"$root/bin/cos-heartbeat" --board >/dev/null 2>&1 && fail "board, failed ledger: exited 0"
healthy
{ task a active 5 1; task b review 50 2; task c blocked 90; task g review 5 6; task h active 5; task i active 5
  task j active 5; } | board
pr 6 OPEN review=null
workers a b c g h i j
pane a working 0
pane b done 0
pane c blocked 0 permission "approve Bash: touch probe2.txt"
pane g blocked 0 permission "approve Bash: touch probe2.txt"
pane h working 40
pane i error 0
board_is "board, activity" "needs the human:
  a feat-a active [#1 PR 1]($url/1) ci=SUCCESS review=REVIEW_REQUIRED threads=0 worker=working next: waiting on review (head 3h old)
  b feat-b review [#2 PR 2]($url/2) ci=SUCCESS review=REVIEW_REQUIRED threads=0 worker=idle next: waiting on review (head 3h old)
  c feat-c blocked no PR worker=waiting_input next: human answers prompt: approve Bash: touch probe2.txt
  g feat-g review [#6 PR 6]($url/6) ci=SUCCESS review=NONE threads=0 worker=waiting_input next: human merges prompt: approve Bash: touch probe2.txt
leads working:
  h feat-h active no PR worker=working (no Rex status update for 30+ min) next: lead working
  i feat-i active no PR worker=error next: lead working
  j feat-j active no PR worker=live (rex pane) next: lead working"
healthy_board="needs the human:
  a feat-a active [#1 PR 1]($url/1) ci=SUCCESS review=REVIEW_REQUIRED threads=0 worker=live (rex pane) next: waiting on review (head 3h old)
  b feat-b review [#2 PR 2]($url/2) ci=SUCCESS review=REVIEW_REQUIRED threads=0 worker=live (rex pane) next: waiting on review (head 3h old)"
xs=$(printf 'x%.0s' {1..300})
healthy
pane c blocked 0 question "$(printf 'Ship it? \033 now\n\t\033[31m\033[38:2::255:0:0m\302\2331;31m\033]0;title\007\033]2;t2\033\\')$xs"
board_is "board, prompt is one line" "$healthy_board
  c feat-c blocked no PR worker=waiting_input next: human answers prompt: Ship it? now ${xs:0:187}"
healthy
pane c blocked 0 permission "$(printf 'dev\302\2350;title\302\234\033]0;unterminated')"
board_is "board, unterminated OSC" "$healthy_board
  c feat-c blocked no PR worker=waiting_input next: human answers prompt: dev"
healthy
pane c blocked 0
board_is "board, empty msg" "$healthy_board
  c feat-c blocked no PR worker=waiting_input next: human answers prompt: -"
pane c working 0
board_is "board, prompt answered" "$healthy_board
leads working:
  c feat-c blocked no PR worker=working next: lead working"
pane c blocked 0 permission "approve Bash: touch probe2.txt"
touch "$tmp/status-down"
board_is "board, failed pane read" "$healthy_board
leads working:
  c feat-c blocked no PR worker=live (rex pane) next: lead working"
rm "$tmp/status-down"
healthy
{ task a active 5 1; task a2 active 5 | jq -c '.lead = "a"'; } | board
pane a blocked 0 permission "approve Bash: touch probe2.txt"
"$root/bin/cos-heartbeat" --board --live >/dev/null || fail "board, shared pane: exited $?"
log rex-calls "board, shared pane read once" "p-a"
rm -f "$tmp"/status-*.json

all=$tmp/xdg/cos
mkdir -p "$all"/{alpha,beta,delta,gamma,notes}
for l in alpha beta delta gamma; do : >"$all/$l/events.jsonl"; done
task a active 5 1 | jq -s '{tasks: ., inbox: {driver: 2, human: 1}, head: 1}' >"$all/alpha/board.json"
task b review 5 2 | jq -s '{tasks: ., inbox: {}, head: 1}' >"$all/beta/board.json"
task d done 5 4 | jq -s '{tasks: ., inbox: {human: 2}, head: 1}' >"$all/delta/board.json"
task c active 5 3 | jq -s '{tasks: ., inbox: {human: 1}, head: 1}' >"$all/gamma/board.json"
pr 1 OPEN; pr 2 OPEN; pr 3 OPEN
workers a b c
for l in alpha beta; do
  LEDGER_DIR=$all/$l "$root/bin/cos-heartbeat" --board --live >/dev/null || fail "board --all: $l --live failed"
done
need="needs the human:
  a feat-a active [#1 PR 1]($url/1) ci=SUCCESS review=REVIEW_REQUIRED threads=0 worker=live (rex pane) next: waiting on review (head 3h old)"
beta="needs the human:
  b feat-b review [#2 PR 2]($url/2) ci=SUCCESS review=REVIEW_REQUIRED threads=0 worker=live (rex pane) next: waiting on review (head 3h old)"
before=$(find "$all" -type f -exec cksum {} + | sort)
rm -f "$tmp/gh-called"; touch "$tmp/gh-down"
got=$(LEDGER_DIR=$all/beta "$root/bin/cos-heartbeat" --board --all | sed 's/^snapshot: [0-9]*s old .*/snapshot: S/') ||
  fail "board --all: exited $?"
rm "$tmp/gh-down"
[[ ! -e $tmp/gh-called ]] || fail "board --all: called gh $(cat "$tmp/gh-called")"
[[ $(find "$all" -type f -exec cksum {} + | sort) == "$before" ]] || fail "board --all: wrote a file"
[[ $got == "== alpha ($all/alpha)
snapshot: S
inbox: driver 2, human 1
$need

== beta ($all/beta)
snapshot: S
inbox: empty
$beta

== delta ($all/delta)
no open tasks
inbox: human 2

== gamma ($all/gamma)
no pr-state.json: its heartbeat is older than cos 0.2.0 or not running; cos board --all --live reads GitHub
inbox: human 1" ]] ||
  fail "board --all: got '$got'"
got=$(LEDGER_DIR=$all/alpha "$root/bin/cos-heartbeat" --board | sed -n 2p)
[[ $got == "inbox: driver 2, human 1" ]] || fail "board, inbox counts: got '$got'"
got=$( unset LEDGER_DIR; XDG_STATE_HOME=$tmp/xdg "$root/bin/cos-heartbeat" --board --all --live |
  sed 's/^snapshot: [0-9]*s old .*/snapshot: S/') || fail "board --all --live: exited $?"
for l in alpha beta delta gamma; do
  [[ -e $all/$l/pr-state.json ]] || fail "board --all --live: $l not refreshed"
done
[[ ! -e $all/notes/pr-state.json ]] || fail "board --all --live: wrote into a directory with no ledger"
[[ $got == *"== delta ($all/delta)
no open tasks
inbox: human 2

== gamma ($all/gamma)
snapshot: S
inbox: human 1
needs the human:
  c feat-c active [#3 PR 3]($url/3) ci=SUCCESS"* ]] || fail "board --all --live: got '$got'"
echo '{}' >"$all/beta/board.json"
status=0
got=$(LEDGER_DIR=$all/alpha "$root/bin/cos-heartbeat" --board --all 2>"$tmp/err") || status=$?
[[ $status -eq 1 && $(cat "$tmp/err") == "cos-heartbeat: ledger read failed" ]] ||
  fail "board --all, failed ledger: exited $status, stderr '$(cat "$tmp/err")'"
[[ $got == *"== beta ($all/beta)

== delta ($all/delta)
no open tasks"* && $got == *"  a feat-a active"* ]] || fail "board --all, failed ledger: got '$got'"
got=$(COS_STATE=$tmp/none LEDGER_DIR= "$root/bin/cos-heartbeat" --board --all)
[[ $got == "no ledgers under $tmp/none" ]] || fail "board --all, no ledgers: got '$got'"

waiting() {
  healthy
  { task a blocked 100 1 | jq -c '.fields.wait_for = "b"'; task b active 5 2; } | board
  pr 1 OPEN failed=test quiet=121
}
waiting
workers b
beats "waiting: do not resume" ""
resumed "waiting: do not resume" ""
sent "waiting: no stalled message" ""
workers a b
beats "waiting: no wake with a live lead" ""
sent "waiting: no wake with a live lead" ""
pr 1 OPEN review=APPROVED
beats "waiting: do not announce ready" ""
notified "waiting: do not announce ready" ""
rm -f "$LEDGER_DIR/heartbeat-sent.json"
board_is "board, waiting" "needs the human:
  b feat-b active [#2 PR 2]($url/2) ci=SUCCESS review=REVIEW_REQUIRED threads=0 worker=live (rex pane) next: waiting on review (head 3h old)
quiet:
  a feat-a blocked [#1 PR 1]($url/1) ci=SUCCESS review=APPROVED threads=0 worker=live (rex pane) next: waiting on b"

release='me/a cos-heartbeat: dependency b is done; cos-heartbeat set you active and cleared wait_for. Verify its result; if it does not unblock you, set state=blocked wait_for=b again.'
waiting
jq '.tasks[1].state = "done"' "$tmp/board.json" >"$tmp/board.next"
mv "$tmp/board.next" "$tmp/board.json"
rm -f "$tmp/set"
touch "$tmp/send-down"
beats "release: failed delivery retries" "ops: no-worker:a"
sent "release: failed delivery" ""
[[ $(cat "$tmp/set") == "set a --if wait_for=b --if state=blocked state=active wait_for= --as heartbeat
set a --if state=active --if wait_for= state=blocked wait_for=b --as heartbeat" ]] || fail "release: failed delivery set calls '$(cat "$tmp/set")'"
jq -e '.tasks[0] | .state == "blocked" and .fields.wait_for == "b"' "$tmp/board.json" >/dev/null || fail "failed delivery left the lead released"
rm -f "$tmp/set" "$tmp/send-down"
beats "release: delivered once" ""
sent "release: delivered" "$release"
wakes "wake log: release, via release" 'length == 1 and (.[0] | .via == "release" and .task == "a"
  and .conv == "claude-code:conv-a" and .flags == ["ci-failed"])'
jq -e '.tasks[0] | .state == "active" and (.fields | has("wait_for") | not)' "$tmp/board.json" >/dev/null || fail "release did not set the lead active and clear wait_for"
[[ $(cat "$tmp/set") == "set a --if wait_for=b --if state=blocked state=active wait_for= --as heartbeat" ]] || fail "release: set calls '$(cat "$tmp/set")'"
rm -f "$tmp/set"
for i in 1 2 3 4; do beats "release: quiet cycle $i" ""; done
sent "release: do not redeliver" ""
[[ ! -e $tmp/set ]] || fail "release: set again '$(cat "$tmp/set")'"

waiting
jq '.tasks[1].state = "done"' "$tmp/board.json" >"$tmp/board.next"
mv "$tmp/board.next" "$tmp/board.json"
touch "$tmp/set-down"
beats "release: set fails" ""
sent "release: set fails" ""
rm "$tmp/set-down"
beats "release: set works again" ""
sent "release: set works again" "$release"
waiting
jq '.tasks[0] |= (.state = "active" | del(.fields.wait_for) | .updated = (now | todate))' "$tmp/board.json" >"$tmp/board.next"
mv "$tmp/board.next" "$tmp/board.json"
beats "wake log: woken before the wait" ""
rm "$tmp/notified"
jq 'with_entries(if .key | endswith(":wake") then .value |= sub("@.*$"; "") else . end)' \
  "$LEDGER_DIR/heartbeat-sent.json" >"$tmp/sent.next" && mv "$tmp/sent.next" "$LEDGER_DIR/heartbeat-sent.json"
{ task a blocked 100 1 | jq -c '.fields.wait_for = "b"'; task b done 5 2; } | board
beats "wake log: release on an old bare mark" ""
sent "wake log: release on an old bare mark: delivered" "$release"
wakes "wake log: release on an old bare mark, no line" 'length == 1 and .[0].via == "lead"'
waiting
jq '.tasks[0] |= (.state = "active" | del(.fields.wait_for) | .updated = (now | todate))' "$tmp/board.json" >"$tmp/board.next"
mv "$tmp/board.next" "$tmp/board.json"
beats "wake log: woken, then released" ""
rm "$tmp/notified"
back_wake "$url/1" 1200
{ task a blocked 100 1 | jq -c '.fields.wait_for = "b"'; task b done 5 2; } | board
beats "wake log: released on the open wake's key" ""
sent "wake log: released on the open wake's key: delivered" "$release"
pr 1 OPEN sha=2222222bbbb quiet=121
beats "wake log: released, then the flag clears" ""
wakes "wake log: after_s counts from the wake, not the release" 'length == 2 and .[0].via == "lead"
  and (.[1] | .kind == "outcome" and .cleared == ["ci-failed"] and .after_s >= 1200 and .after_s < 1260)'
rm -f "$tmp/set"

healthy
task a active 5 1 | jq -c '.fields.wait_for = ""' | board
board_is "board, empty wait" "needs the human:
  a feat-a active [#1 PR 1]($url/1) ci=SUCCESS review=REVIEW_REQUIRED threads=0 worker=live (rex pane) next: waiting on review (head 3h old)"
pr 1 MERGED
beats "empty wait: merged PR closes" ""
closed "empty wait: merged PR closes" "a"

waiting
workers b
jq '.tasks[1].state = "done"' "$tmp/board.json" >"$tmp/board.next"
mv "$tmp/board.next" "$tmp/board.json"
touch "$tmp/resume-down"
beats "release: resume failed" "ops: no-worker:a"
jq -e '.tasks[0].state == "blocked"' "$tmp/board.json" >/dev/null || fail "failed resume: task activated"
rm "$tmp/resume-down"
beats "release: resume succeeds" ""
resumed "release: resumed once" "a"
jq -e '.tasks[0] | .state == "active" and (.fields | has("wait_for") | not)' "$tmp/board.json" >/dev/null || fail "resume left the lead blocked"
beats "release: still gone is an error, not another resume" "ops: no-worker:a"
resumed "release: no duplicate resume" ""

for dependency in missing dropped self cycle; do
  waiting
  case $dependency in
    missing) change='.tasks[0].fields.wait_for = "missing"' ;;
    dropped) change='.tasks[1].state = "dropped"' ;;
    self) change='.tasks[0].fields.wait_for = "a"' ;;
    cycle) change='.tasks[1].state = "blocked" | .tasks[1].fields.wait_for = "a"' ;;
  esac
  jq "$change" "$tmp/board.json" >"$tmp/board.next"
  mv "$tmp/board.next" "$tmp/board.json"
  want='ops: dependency:a'; [[ $dependency != cycle ]] || want+=' dependency:b'
  beats "waiting: $dependency dependency" "$want"
  sent "waiting: $dependency sends nothing" ""
done
waiting
pr 1 MERGED
beats "waiting: merged PR still closes" ""
closed "waiting: merged PR still closes" "a"

for lead in live gone; do
  waiting
  [[ $lead == gone ]] && workers b
  jq '.tasks[1].state = "done"' "$tmp/board.json" >"$tmp/board.next"
  mv "$tmp/board.next" "$tmp/board.json"
  printf '%s\n' '.tasks[0].fields.wait_for = "new-fix"' >"$tmp/on-set.jq"
  beats "release: $lead lead records a new wait" ""
  rm "$tmp/on-set.jq"
  jq -e '.tasks[0] | .state == "blocked" and .fields.wait_for == "new-fix"' "$tmp/board.json" >/dev/null || fail "release overwrote the $lead leads new wait"
  sent "release: $lead lead's new wait sends nothing" ""
  resumed "release: $lead lead's new wait resumes nothing" ""
done

healthy
{ task a active 91 1; task b review 50 2; task c review 5 3; } | board
workers a b c
pr 1 OPEN failed=test; pr 2 OPEN review=APPROVED; pr 3 OPEN quiet=121
echo '[{"address": "me/u", "name": "u", "machine": "m", "status": "idle", "since": 1, "repo": "o/r", "branch": "side"}]' >"$tmp/who-more.json"
rm -f "$tmp/graphql-calls" "$tmp/who-calls" "$tmp/sent-seen"
beats "one cycle, several sends" ""
[[ $(grep -c . "$tmp/graphql-calls") == 1 && $(cat "$tmp/graphql-calls") == "api graphql -f o0=o -f r0=r -F n0=1 -f o1=o -f r1=r -F n1=2 -f o2=o -f r2=r -F n2=3 -f o3=o -f r3=r -f h3=side -f query="* ]] ||
  fail "one cycle: graphql calls '$(cat "$tmp/graphql-calls")'"
[[ $(grep -c . "$tmp/notified") -ge 4 && $(sort "$tmp/who-calls") == "who
who conv-a" ]] ||
  fail "one cycle: who read $(grep -c . "$tmp/who-calls") times for sends '$(cat "$tmp/notified")'"
[[ $(sed -n 1p "$tmp/sent-seen") == none && $(sed -n 2p "$tmp/sent-seen") == *'"chase:a"'* &&
   $(sed -n 4p "$tmp/sent-seen") == *"$url/2:ready"* ]] || fail "one cycle: marks not saved per send: $(cat "$tmp/sent-seen")"
jq -e --arg u "$url" '[(("chase:a"), "\($u)/1:wake", "\($u)/1:woken-at", "\($u)/2:ready", "\($u)/3:stalled") as $k | has($k)] | all' \
  "$LEDGER_DIR/heartbeat-sent.json" >/dev/null || fail "one cycle: marks $(cat "$LEDGER_DIR/heartbeat-sent.json")"
rm -f "$tmp/notified"
healthy
{ task a active 91 1; task b review 50 2; task c review 5 3; } | board
workers a b c
pr 1 OPEN failed=test; pr 2 OPEN review=APPROVED; pr 3 OPEN quiet=121
rm -f "$tmp/sent-seen"
echo 2 >"$tmp/kill-at-send"
"$root/bin/cos-heartbeat" --once >/dev/null 2>&1 && fail "killed cycle: exited 0"
rm "$tmp/kill-at-send"
jq -e 'has("chase:a")' "$LEDGER_DIR/heartbeat-sent.json" >/dev/null || fail "killed cycle: chase mark lost"
rm -f "$tmp/notified"
beats "after the kill: no second chase" ""
grep -q "no ledger event" "$tmp/notified" && fail "after the kill: chased again: $(cat "$tmp/notified")"
rm -f "$tmp/notified"
healthy
{ task b review 50 2; task x active 5 | jq -c '.updated = "garbage"'; } | board
{ item 3 open 10; item 7 open 70 | jq -c '.at = "junk"'; } | inbox
pr 2 MERGED
got=$("$root/bin/cos-heartbeat" --once 2>"$tmp/err") || fail "bad data: exited $?"
[[ $got == "ops: bad-data:#7 bad-data:x" ]] || fail "bad data: got '$got'"
closed "bad data: the merged PR still closes" "b"
grep -q "cos-heartbeat: x: skipped, bad data" "$tmp/err" || fail "bad data: stderr '$(cat "$tmp/err")'"
beats "bad data, handled" "" "ops: bad-data:#7 bad-data:x" 2>/dev/null
rm -f "$tmp/notified"
healthy
pr 2 MERGED
touch "$tmp/batch-down"
rm -f "$tmp/graphql-calls"
beats "batch fails whole: each PR read alone" ""
rm "$tmp/batch-down"
closed "batch fails whole: each PR read alone" "b"
[[ $(grep -c . "$tmp/graphql-calls") == 3 ]] || fail "batch fails whole: calls '$(cat "$tmp/graphql-calls")'"
rm -f "$tmp/notified"
healthy
{ task f todo 5 5; } | board
workers a
pr 5 OPEN failed=test
beats "gone lead in todo: no wake, no alert" ""
sent "gone lead in todo: nothing sent" ""
resumed "gone lead in todo: not resumed" ""

healthy
rm "$tmp/pr-2"
pr 1 MERGED
beats "failed gh skips only that PR" ""
closed "failed gh skips only that PR" "a"
rm "$tmp/pr-1"
beats "failed gh stays silent" ""
healthy
echo '{"data": {"repository": {"pullRequest": {"headRefOid": "x", "reviewThreads": {"nodes": [null]}}}}}' >"$tmp/pr-2"
pr 1 MERGED
beats "an odd PR skips only that PR" ""
closed "an odd PR skips only that PR" "a"
healthy
echo '{"error": "Rex unavailable"}' >"$tmp/workers.json"
beats "Rex without worker panes stays silent" ""
rm "$tmp/workers.json"
beats "failed Rex read stays silent" ""
healthy
workers
beats "every lead vanished at once: none resumed" "ops: vanished:a vanished:b vanished:c"
resumed "every lead vanished at once: none resumed" ""
bells "every lead vanished at once: one bell" "--notify me cos-x no chief is live: ops: vanished:a vanished:b vanished:c; ledger inbox #10 #11 #12"
beats "still vanished: not delivered again" ""
resumed "still vanished: not resumed" ""
workers a b
beats "listed again, one gone: resumed" ""
resumed "listed again, one gone: resumed" "c"
log answered "listed again: alerts cleared" "answer 10 cleared --as heartbeat
answer 11 cleared --as heartbeat
answer 12 cleared --as heartbeat"
healthy
pr 1 MERGED
workers
beats "vanished beside an ended PR: the PR closes" "ops: vanished:b vanished:c"
closed "vanished beside an ended PR: the PR closes" "a"
resumed "vanished beside an ended PR: none resumed" ""
rm -f "$tmp/notified"
healthy
rm "$tmp/board.json"
beats "failed ledger stays silent" ""

healthy
{ task a active 100 1; task b review 50 2; } | board
touch "$tmp/send-down" "$tmp/resume-down"
beats "handled" "" "silent:a"
workers a
beats "new alert beside a handled one" "ops: no-worker:b silent:a" "silent:a"
beats "both handled" "" "ops: no-worker:b silent:a"

healthy
touch "$tmp/resume-down"
workers a b
cp "$tmp/workers.json" "$tmp/gone"
workers a b c
mv "$tmp/workers.json" "$tmp/workers.json.1"
cp "$tmp/gone" "$tmp/workers.json.2"
mv "$tmp/gone" "$tmp/workers.json"
rm -f "$tmp/out"  # the --board output left in it would end the wait below before the loop truncates it
"$root/bin/cos-heartbeat" "ops: no-worker:c" >"$tmp/out" 2>"$tmp/loop-err" &
pid=$!
for _ in {1..300}; do [[ -s $tmp/out ]] && break; sleep 0.1; done  # up to 30 s on a loaded machine
sleep 0.5
kill -0 "$pid" 2>/dev/null || fail "loop: exited on an alert"
kill "$pid"; wait "$pid" 2>/dev/null || true
got=$(cat "$tmp/out")
[[ $got == "ops: no-worker:c" ]] || fail "loop: got '$got', stderr $(cat "$tmp/loop-err"), workers $(ls "$tmp"/workers.json*)"
[[ ! -e $tmp/workers.json.1 ]] || fail "loop: fired before the alert cleared and came back"
no_worker_hint="resume failed or its live pane has no Reason session: rex-agents resume --name <lead> to see why"
[[ $(cat "$tmp/asked") == "ask - no-worker:c: $no_worker_hint --to driver --as heartbeat --json --key alert:no-worker:c#1" ]] ||
  fail "loop: asked '$(cat "$tmp/asked")'"
bells "loop: one bell" "--notify me cos-x no chief is live: ops: no-worker:c; ledger inbox #10"

healthy
{ task a active 5 1; } | board
workers
touch "$tmp/resume-down"
beats "alert raised" "ops: no-worker:a"
beats "alert held: delivered once" ""
workers a
beats "alert cleared" ""
[[ $(cat "$tmp/answered") == "answer 10 cleared --as heartbeat" ]] || fail "cleared: answered '$(cat "$tmp/answered" 2>/dev/null)'"
workers
beats "alert back" "ops: no-worker:a"
[[ $(sed -n 2p "$tmp/asked") == "ask - no-worker:a: $no_worker_hint --to driver --as heartbeat --json --key alert:no-worker:a#2" ]] ||
  fail "back: asked '$(cat "$tmp/asked")'"
bells "raised and back: one bell each" "--notify me cos-x no chief is live: ops: no-worker:a; ledger inbox #10
--notify me cos-x no chief is live: ops: no-worker:a; ledger inbox #11"
healthy
{ task a active 5 1; } | board
workers
touch "$tmp/resume-down" "$tmp/ask-down"
beats "ask fails" "ops: no-worker:a"
bells "ask fails: the bell still rings" "--notify me cos-x no chief is live: ops: no-worker:a"
rm "$tmp/ask-down"
beats "ask retried" ""
[[ $(cat "$tmp/asked") == "ask - no-worker:a: $no_worker_hint --to driver --as heartbeat --json --key alert:no-worker:a#1" ]] ||
  fail "ask retried: asked '$(cat "$tmp/asked")'"
bells "ask retried: no second bell" ""
healthy
{ task a active 5 1; } | board
workers
touch "$tmp/resume-down" "$tmp/send-down"
beats "bell fails" "ops: no-worker:a"
rm "$tmp/send-down"
beats "bell retried" ""
bells "bell retried" "--notify me cos-x no chief is live: ops: no-worker:a; ledger inbox #10"
[[ $(grep -c . "$tmp/asked") == 1 ]] || fail "bell retried: asked '$(cat "$tmp/asked")'"
healthy
{ task a active 5 1; } | board
workers
touch "$tmp/resume-down"
beats "taken: raised" "ops: no-worker:a"
workers a
touch "$tmp/answer-taken"
beats "taken: cleared though answered" ""
rm "$tmp/answer-taken"
jq -e 'has("alert:no-worker:a") | not' "$LEDGER_DIR/heartbeat-sent.json" >/dev/null || fail "taken: alert still held"
workers
beats "taken: back, delivered again" "ops: no-worker:a"
healthy
{ task a active 5 1 | jq -c 'del(.fields.owner)'; } | board
workers
pr 1 OPEN review=APPROVED
beats "no owner, ready PR" "ops: owner:a"
notified "no owner, ready PR" "--notify me cos-x a: #1 PR 1 https://github.com/o/r/pull/1 is ready to merge (review APPROVED, checks green)"
resumed "no owner, ready PR: not resumed" ""
healthy
{ task a active 5 1; } | board
workers
touch "$tmp/resume-down"
jq -nc --arg at "$(ago 61)" '{n: 5, task: null, from: "lead-x", to: "driver", text: "lead-x: DONE: x", at: $at, status: "open"}' | inbox
mkdir -p "$LEDGER_DIR"
python3 -c 'import fcntl, sys, time
f = open(sys.argv[1], "a"); fcntl.flock(f, fcntl.LOCK_EX); print("held", flush=True); time.sleep(30)' "$LEDGER_DIR/chief.lock" >"$tmp/held" &
holder=$!
for _ in {1..50}; do [[ -s $tmp/held ]] && break; sleep 0.1; done
beats "chief holds the lease, no address" "ops: no-worker:a"
kill "$holder"; wait "$holder" 2>/dev/null || true
notified "chief holds the lease, no address" "--notify me cos-x the chief has no Reason address: ops: no-worker:a; ledger inbox #10
--notify me cos-x the chief has no Reason address: #5 from lead-x waits: lead-x: DONE: x"
healthy
{ task a active 5 1; } | board
pr 1 OPEN review=APPROVED
rm -f "$tmp/said"
beats "ready, no chief" ""
[[ $(cat "$tmp/said") == "say a ready: #1 @ 1111111" ]] || fail "ready: said '$(cat "$tmp/said" 2>/dev/null)'"
notified "ready, no chief: the human only" "--notify me cos-x a: #1 PR 1 https://github.com/o/r/pull/1 is ready to merge (review APPROVED, checks green)"
rm -f "$tmp/said" "$LEDGER_DIR/heartbeat-sent.json"
echo '{"session_id": "chief-1", "token": "tk", "address": "me/cos-x", "recorded_at": "2026-01-01T00:00:00Z"}' \
  >"$LEDGER_DIR/chief-address.json"
python3 -c 'import fcntl, json, sys, time
f = open(sys.argv[1], "a+"); fcntl.flock(f, fcntl.LOCK_EX); f.seek(0); f.truncate(); json.dump({"token": "tk"}, f); f.flush()
print("held", flush=True); time.sleep(30)' "$LEDGER_DIR/chief.lock" >"$tmp/held" &
holder=$!
for _ in {1..50}; do [[ -s $tmp/held ]] && break; sleep 0.1; done
beats "ready, chief live" ""
kill "$holder"; wait "$holder" 2>/dev/null || true
rm -f "$LEDGER_DIR/chief-address.json" "$tmp/held"
[[ $(cat "$tmp/said") == "say a ready: #1 @ 1111111" ]] || fail "ready, chief: said '$(cat "$tmp/said" 2>/dev/null)'"
notified "ready, chief live: the human and the chief" "--notify me cos-x a: #1 PR 1 https://github.com/o/r/pull/1 is ready to merge (review APPROVED, checks green)
me/cos-x cos-heartbeat cos-x: ready to merge, told the human: a #1 https://github.com/o/r/pull/1 @ 1111111"
healthy
{ task a active 5 1; task b review 50 2 | jq -c '.fields.after = "a"'; } | board
pr 2 OPEN review=APPROVED
beats "held" ""
notified "held: no notice" ""
{ task a done 5 1; task b review 50 2 | jq -c '.fields.after = "a"'; } | board
pr 2 MERGED review=APPROVED
beats "hold cleared and merged in one cycle" ""
closed "hold cleared and merged in one cycle" "b"
jq '.tasks[1].state = "done"' "$tmp/board.json" >"$tmp/board.next" && mv "$tmp/board.next" "$tmp/board.json"
got=$("$root/bin/cos-heartbeat" --board) || fail "board after an unseen merge: exited $?"
[[ $got == *"  b [#2 PR 2](https://github.com/o/r/pull/2) merged"* ]] || fail "board after an unseen merge: '$got'"
healthy
all=$tmp/once-all
mkdir -p "$all/x" "$all/y" "$all/z" "$all/w"
for l in x y z w; do : >"$all/$l/events.jsonl"; done
{ task a active 5 1; } | jq -s '{tasks: ., inbox: {}}' >"$all/x/board.json"
{ task b review 5 2; } | jq -s '{tasks: ., inbox: {}}' >"$all/y/board.json"
{ task c done 5 3; } | jq -s '{tasks: ., inbox: {}}' >"$all/z/board.json"
{ task d done 5 4; } | jq -s '{tasks: ., inbox: {driver: 1}}' >"$all/w/board.json"
workers a b
pr 1 OPEN review=APPROVED; pr 2 OPEN review=APPROVED
rm -f "$tmp/graphql-calls"
got=$( unset LEDGER_DIR; COS_STATE=$all "$root/bin/cos-heartbeat" --once --all 2>"$tmp/err") ||
  fail "once --all: exited $?, stderr $(cat "$tmp/err")"
[[ $(grep -c . "$tmp/graphql-calls") == 1 && $(cat "$tmp/graphql-calls") == *" -F n0=1 "*" -F n1=2 "* ]] ||
  fail "once --all: graphql calls '$(cat "$tmp/graphql-calls")'"
[[ -e $all/x/pr-state.json && -e $all/y/pr-state.json && ! -e $all/z/pr-state.json ]] ||
  fail "once --all: snapshots $(ls "$all"/*/pr-state.json)"
[[ $got == *"== w"* && $got == *"== x"* && $got == *"== y"* && $got != *"== z"* ]] || fail "once --all: ledgers '$got'"
iso='[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z'
grep -qE "^== x $iso\$" <<<"$got" || fail "once --all: header has no time '$got'"
notified "once --all: each ledger acts" "--notify me x a: #1 PR 1 https://github.com/o/r/pull/1 is ready to merge (review APPROVED, checks green)
--notify me y b: #2 PR 2 https://github.com/o/r/pull/2 is ready to merge (review APPROVED, checks green)"
( unset LEDGER_DIR; COS_STATE=$all "$root/bin/cos-heartbeat" --once --all >/dev/null 2>&1 ) || fail "once --all again: exited $?"
notified "once --all again: nothing repeated" ""
rm "$all/x/heartbeat-sent.json" "$all/y/heartbeat-sent.json"
python3 -c 'import fcntl, sys, time
f = open(sys.argv[1], "a"); fcntl.flock(f, fcntl.LOCK_EX); print("held", flush=True); time.sleep(30)' "$all/y/heartbeat.lock" >"$tmp/held" &
holder=$!
for _ in {1..50}; do [[ -s $tmp/held ]] && break; sleep 0.1; done
( unset LEDGER_DIR; COS_STATE=$all "$root/bin/cos-heartbeat" --once --all >/dev/null 2>"$tmp/err" ) || fail "once --all, held: exited $?"
kill "$holder"; wait "$holder" 2>/dev/null || true
grep -qE "^cos-heartbeat: $iso $all/y: another heartbeat holds it; skipped\$" "$tmp/err" || fail "once --all, held: stderr '$(cat "$tmp/err")'"
notified "once --all, held: only x acts" "--notify me x a: #1 PR 1 https://github.com/o/r/pull/1 is ready to merge (review APPROVED, checks green)"
healthy
{ item 3 open 10; jq -nc --arg at "$(ago 61)" '{n: 5, task: null, from: "lead-x", to: "driver",
  text: "lead-x: QUESTION: which base?", at: $at, status: "open"}';
  jq -nc --arg at "$(ago 61)" '{n: 6, task: "a", from: "heartbeat", to: "driver", text: "no-worker:a", at: $at, status: "open"}'; } | inbox
beats "lead's ask waits, no chief" ""
bells "lead's ask waits, no chief" "--notify me cos-x no chief is live: #5 from lead-x waits: lead-x: QUESTION: which base?"
beats "popped up once" ""
bells "popped up once" ""
hold_chief() {  # hold_chief [address]: chief.lock held as a live chief's, in the background
  rm -f "$LEDGER_DIR/chief-address.json" "$tmp/held"
  [[ -z ${1-} ]] || echo '{"session_id": "chief-1", "token": "tk", "address": "'"$1"'", "recorded_at": "2026-01-01T00:00:00Z"}' \
    >"$LEDGER_DIR/chief-address.json"
  python3 -c 'import fcntl, json, sys, time
f = open(sys.argv[1], "a+"); fcntl.flock(f, fcntl.LOCK_EX); f.seek(0); f.truncate(); json.dump({"token": "tk"}, f); f.flush()
print("held", flush=True); time.sleep(30)' "$LEDGER_DIR/chief.lock" >"$tmp/held" &
  holder=$!
  for _ in {1..50}; do [[ -s $tmp/held ]] && break; sleep 0.1; done
}
release_chief() { kill "$holder"; wait "$holder" 2>/dev/null || true; rm -f "$LEDGER_DIR/chief-address.json" "$tmp/held"; }
healthy
{ item 3 open 10; jq -nc --arg at "$(ago 61)" '{n: 5, task: null, from: "lead-x", to: "driver",
  text: "lead-x: QUESTION: which base?", at: $at, status: "open"}';
  jq -nc --arg at "$(ago 61)" '{n: 6, task: "a", from: "heartbeat", to: "driver", text: "no-worker:a", at: $at, status: "open"}'; } | inbox
rm -f "$LEDGER_DIR/heartbeat-sent.json"
hold_chief me/cos-x
beats "lead's ask waits, chief live" ""
beats "lead's ask waits, chief live, again" ""
release_chief
notified "lead's ask waits, chief live: one line to the chief" "me/cos-x cos-heartbeat $(basename "$LEDGER_DIR"): #5 from lead-x has waited 61m in your inbox: lead-x: QUESTION: which base?"
rm -f "$LEDGER_DIR/heartbeat-sent.json"
hold_chief
beats "lead's ask waits, chief live, no address" ""
release_chief
notified "lead's ask waits, chief live, no address: the human" "--notify me cos-x the chief has no Reason address: #5 from lead-x waits: lead-x: QUESTION: which base?"
healthy
{ task a active 5 1; } | board
pr 1 OPEN review=APPROVED
rm -f "$tmp/said"
touch "$tmp/say-down"
beats "ready, say fails" ""
[[ ! -e $tmp/said ]] || fail "ready, say fails: said '$(cat "$tmp/said")'"
rm "$tmp/say-down"
rm -f "$tmp/notified"
beats "ready, say retried" ""
beats "ready, said once" ""
[[ $(cat "$tmp/said") == "say a ready: #1 @ 1111111" ]] || fail "ready, say retried: said '$(cat "$tmp/said" 2>/dev/null)'"
notified "ready, the human told once" ""
rm -f "$tmp/said"
jq 'with_entries(select(.key | endswith(":ready-said") or endswith(":ready-told") | not))' \
  "$LEDGER_DIR/heartbeat-sent.json" >"$tmp/sent.next" && mv "$tmp/sent.next" "$LEDGER_DIR/heartbeat-sent.json"
beats "ready, marked before upgrade" ""
[[ ! -e $tmp/said ]] || fail "ready, upgrade: said '$(cat "$tmp/said")'"
healthy
{ task a active 5 1; } | board
workers a
pr 1 MERGED
touch "$tmp/close-down"
beats "close fails" "ops: close-failed:a"
touch "$tmp/gh-down"
rm -f "$tmp/answered"
beats "gh down: the close alert is kept" ""
[[ ! -e $tmp/answered ]] || fail "gh down: answered '$(cat "$tmp/answered")'"
rm "$tmp/gh-down" "$tmp/close-down"
beats "gh back: closed" ""
healthy
{ task b review 5 2; } | board
pr 2 OPEN failed=test
beats "woken" ""
rm "$tmp/notified"
jq 'with_entries(if .key | endswith(":wake") then .value |= sub("@.*$"; "") else . end)' \
  "$LEDGER_DIR/heartbeat-sent.json" >"$tmp/sent.next" && mv "$tmp/sent.next" "$LEDGER_DIR/heartbeat-sent.json"
beats "old bare wake mark: not woken again" ""
notified "old bare wake mark: not woken again" ""
due() { jq -nr "now + $1 * 60 | todate"; }
healthy
{ task a active 5 1 | jq -c --arg d "$(due -1)" --arg e "$(due 60)" \
    '.reminders = [{n: 7, due: $d, text: "check the deploy"}, {n: 8, due: $e, text: "later"}]'
  task b review 50 2; } | board
touch "$tmp/send-down"
beats "reminder due, send fails" "ops: no-worker:a"
jq -e 'has("remind:#7") | not' "$LEDGER_DIR/heartbeat-sent.json" >/dev/null || fail "reminder: marked a failed send"
rm "$tmp/send-down"
rm -f "$tmp/notified"
beats "reminder due: sent" ""
sent "reminder due: sent" "me/a cos-heartbeat: reminder #7: check the deploy"
jq -e 'has("remind:#7") and (has("remind:#8") | not)' "$LEDGER_DIR/heartbeat-sent.json" >/dev/null ||
  fail "reminder: marks $(cat "$LEDGER_DIR/heartbeat-sent.json")"
beats "reminder sent once" ""
sent "reminder sent once" ""
healthy
{ task a active 5 1; task b review 50 2 | jq -c --arg d "$(due -1)" \
    '.reminders = [{n: 9, due: $d, text: "look at the PR"}]'; } | board
workers a c other
beats "reminder for a gone lead" ""
[[ $(cat "$tmp/resume-task") == "Your pane ended"*"#9: look at the PR" ]] ||
  fail "reminder, gone lead: resume task '$(cat "$tmp/resume-task")'"
rm -f "$tmp/resume-task" "$tmp/resumed"
jq -e 'has("remind:#9")' "$LEDGER_DIR/heartbeat-sent.json" >/dev/null || fail "reminder, gone lead: not marked"
workers a b c other
beats "reminder for a gone lead, once" ""
sent "reminder for a gone lead, once" ""
swakes="$tmp/state/.sessions/wakes.jsonl"
lines() { split_bells; [[ $(grep -E '^(me|you)/|^--notify' "$tmp/notified" 2>/dev/null | cut -d' ' -f1-6) == "$2" ]] ||
  fail "$1: sent '$(cat "$tmp/notified" 2>/dev/null)', want '$2'"; rm -f "$tmp/notified"; }
# sub <conv> <address|""> [worktree] [status] [since]: one subscriber as the store keeps it.
sub() { jq -nc --arg c "$1" --arg a "$2" --arg w "${3:-/w/side}" --arg s "${4:-active}" --arg t "${5:-2026-11-23T13:38:00Z}" '{
  conv: $c, address: (if $a == "" then null else $a end), address_at: null, worktree: $w, via: "push", status: $s,
  since: $t, push: {sha: "1111111aaaa", at: 1795607607}}
  + if $s == "offline" then {offline: {at: $t, why: "gone"}} else {} end'; }
# subs_store branch <branch> <sub>... or subs_store pr <number> <sub>...: seeds subscriptions.json.
subs_store() {
  local kind=$1 where=$2; shift 2
  mkdir -p "$tmp/state/.sessions"
  jq -n --arg kind "$kind" --arg w "$where" '($ARGS.positional | map(fromjson)) as $s
    | {v: 1, migrated: {claims: "x"}, prs: {}, branches: {}}
    | if $kind == "branch" then .branches["o/r \($w)"] = {repo: "o/r", branch: $w, expires: "2099-01-01T00:00:00Z", subscribers: $s}
      else .prs["https://github.com/o/r/pull/\($w)"] = {repo: "o/r", head_repo: "o/r", branch: "side", number: ($w | tonumber),
        state: "OPEN", ended_at: null, owner: null, missed: null, subscribers: $s, decisions: []} end' \
    --args "$@" >"$tmp/state/.sessions/subscriptions.json"
}
store=$tmp/state/.sessions/subscriptions.json
pr5=https://github.com/o/r/pull/5
# in_store <label> <jq filter>: the filter holds for subscriptions.json, with prs[pr5] as `.p`.
in_store() { jq -e --arg u "$pr5" ".p = .prs[\$u] | $2" "$store" >/dev/null || fail "$1: store '$(cat "$store")'"; }
git init -q -b side "$tmp/wt-side"
git init -q -b other "$tmp/wt-other"
owner='{"address": "me/owner", "name": "owner", "conv": "conv-o", "machine": "m", "status": "idle", "since": 1, "repo": "o/root", "branch": "main", "cwd": "/root"}'
near() { jq -nc --arg a "$1" --arg c "$2" '{address: $a, name: $a, machine: "m", status: "idle", since: 1, repo: "o/r",
  branch: "side", cwd: $c} + ($ARGS.positional | map(split("=") | {(.[0]): .[1]}) | add // {})' --args "${@:3}"; }
who_more() { jq -s . >"$tmp/who-more.json"; }

healthy
echo "$owner" | who_more
subs_store branch side "$(sub claude-code:conv-o "")"
pr 5 OPEN head=side failed=test; cp "$tmp/pr-5" "$tmp/branch-side"
beats "claim, no session on its branch: the owner woken" ""
lines "claim, no session on its branch: the owner woken" "me/owner WAKE ci-failed · PR #5"
jq -e '.prs["https://github.com/o/r/pull/5"] | .state == "OPEN" and .branch == "side" and (.checked_at | length > 0)' \
  "$tmp/state/.sessions/pr-state.json" >/dev/null ||
  fail "claim: no snapshot for cos watches '$(cat "$tmp/state/.sessions/pr-state.json" 2>/dev/null)'"
touch "$tmp/gh-down"
beats "claim: a failed read keeps the snapshot" ""
rm "$tmp/gh-down"
jq -e '.prs["https://github.com/o/r/pull/5"] | .state == "OPEN" and .read_failed == true' \
  "$tmp/state/.sessions/pr-state.json" >/dev/null ||
  fail "claim: a failed read dropped the snapshot '$(cat "$tmp/state/.sessions/pr-state.json" 2>/dev/null)'"
jq '.prs["https://github.com/o/r/pull/9"] = {state: "OPEN", url: "https://github.com/o/r/pull/9"}' \
  "$tmp/state/.sessions/pr-state.json" >"$tmp/snap" && mv "$tmp/snap" "$tmp/state/.sessions/pr-state.json"
pr 5 MERGED head=side; rm "$tmp/branch-side"
beats "claim: merged, the snapshot read again" ""
jq -e '(.prs["https://github.com/o/r/pull/5"] | .state == "MERGED" and (.read_failed | not))
  and (.prs | has("https://github.com/o/r/pull/9") | not)' "$tmp/state/.sessions/pr-state.json" >/dev/null ||
  fail "claim: merged: snapshot '$(cat "$tmp/state/.sessions/pr-state.json" 2>/dev/null)'"

healthy
{ echo "$owner"; near me/u "$tmp/wt-side"; } | who_more
subs_store branch side "$(sub claude-code:conv-o "")"
pr 5 OPEN head=side failed=test; cp "$tmp/pr-5" "$tmp/branch-side"
beats "incident: the claim's owner, not the session in the worktree" ""
[[ $(tail -n 1 "$tmp/notified") == "cos unwatch https://github.com/o/r/pull/5 stops these." ]] ||
  fail "claim: the packet does not end with the unwatch line: '$(cat "$tmp/notified")'"
lines "incident: the claim's owner, not the session in the worktree" "me/owner WAKE ci-failed · PR #5"
jq -se 'length == 1 and (.[0] | .via == "sub" and .to == "me/owner" and .conv == "claude-code:conv-o"
  and .owner == "claude-code:conv-o" and .task == "o/r#5" and .pr == "https://github.com/o/r/pull/5")' "$swakes" >/dev/null ||
  fail "incident: wake log '$(cat "$swakes")'"
beats "claim: once per key" ""
lines "claim: once per key" ""
pr 5 OPEN head=side failed=test threads=1; cp "$tmp/pr-5" "$tmp/branch-side"
beats "claim: a new key wakes the owner again" ""
lines "claim: a new key wakes the owner again" "me/owner WAKE ci-failed+review-threads · PR #5"
pr 5 MERGED head=side; rm "$tmp/branch-side"
touch "$tmp/ring-down"
beats "claim: merged, the owner's line fails" ""
lines "claim: merged, the owner's line fails" "--notify me cos o/r#5 merged: https://github.com/o/r/pull/5"
in_store "claim: merged, the owner's line fails" '.p.ended_at == null'
rm "$tmp/ring-down"
beats "claim: merged" ""
lines "claim: merged" "me/owner cos-heartbeat: o/r#5 https://github.com/o/r/pull/5 merged; nothing"
in_store "claim: merged" '.p.ended_at != null and .p.state == "MERGED"'
jq -e 'keys | map(select(contains("pull/5"))) == []' "$tmp/state/.sessions/heartbeat-sent.json" >/dev/null ||
  fail "claim: merged: marks kept '$(cat "$tmp/state/.sessions/heartbeat-sent.json")'"
beats "claim: merged, told once" ""
lines "claim: merged, told once" ""

healthy
near me/u "$tmp/wt-side" | who_more
subs_store branch side "$(sub claude-code:conv-gone "" "/w/side x")"
pr 5 OPEN head=side failed=test; cp "$tmp/pr-5" "$tmp/branch-side"
beats "claim, owner gone" ""
grep -qxF -e "--notify me cos o/r#5 needs ci-failed and the session that pushed it is gone: https://github.com/o/r/pull/5. Reopen it with: cd '/w/side x' && claude --resume conv-gone" "$tmp/notified" ||
  fail "claim, owner gone: notified '$(cat "$tmp/notified" 2>/dev/null)'"
lines "claim, owner gone: no bystander" "--notify me cos o/r#5 needs ci-failed"
pr 5 OPEN head=side failed=test threads=1; cp "$tmp/pr-5" "$tmp/branch-side"
beats "claim, owner gone: once a head" ""
lines "claim, owner gone: once a head" ""
in_store "claim, owner gone" '.p.ended_at == null and .p.owner == null and .p.missed.key != null
  and .p.subscribers[0].status == "offline"'

healthy
echo "$owner" | who_more
subs_store branch side "$(sub claude-code:conv-o "")"
pr 5 OPEN head=side failed=test; cp "$tmp/pr-5" "$tmp/branch-side"
touch "$tmp/who-down-conv-o"
beats "claim, the owner's Reason read fails" ""
lines "claim, the owner's Reason read fails" ""
[[ ! -e $tmp/state/.sessions/heartbeat-sent.json && ! -e $swakes ]] ||
  fail "claim, the owner's Reason read fails: marks '$(cat "$tmp/state/.sessions/heartbeat-sent.json" 2>/dev/null)'"
rm "$tmp/who-down-conv-o"
beats "claim, the owner's Reason read back" ""
lines "claim, the owner's Reason read back" "me/owner WAKE ci-failed · PR #5"

healthy
{ echo "$owner"; near me/u "$tmp/wt-side"; } | who_more
subs_store branch side "$(sub claude-code:conv-o "" /w/side declined)"
pr 5 OPEN head=side failed=test; cp "$tmp/pr-5" "$tmp/branch-side"
rm -f "$tmp/who-calls"
beats "declined claim, owner live: nothing sent" ""
lines "declined claim, owner live: nothing sent" ""
[[ ! -e $swakes ]] || fail "declined claim: wake logged '$(cat "$swakes")'"
! grep -qx 'who conv-o' "$tmp/who-calls" || fail "declined claim: the owner's Reason address read"
jq -e 'has("watch:https://github.com/o/r/pull/5")' "$tmp/state/.sessions/heartbeat-sent.json" >/dev/null ||
  fail "declined claim: no watch mark '$(cat "$tmp/state/.sessions/heartbeat-sent.json" 2>/dev/null)'"
subs_store branch side "$(sub claude-code:conv-gone "" /w/side declined)"
pr 5 OPEN head=side failed=test threads=1; cp "$tmp/pr-5" "$tmp/branch-side"
beats "declined claim, owner gone: no pop-up" ""
lines "declined claim, owner gone: no pop-up" ""
pr 5 MERGED head=side; rm "$tmp/branch-side"
beats "declined claim: merged" ""
lines "declined claim: merged" ""
in_store "declined claim: merged" '.p.ended_at != null'
jq -e 'keys | map(select(contains("pull/5"))) == []' "$tmp/state/.sessions/heartbeat-sent.json" >/dev/null ||
  fail "declined claim: merged: marks kept '$(cat "$tmp/state/.sessions/heartbeat-sent.json")'"

healthy
{ near me/u "$tmp/wt-side"; near me/z "$tmp/wt-other"; near me/v "$tmp/wt-side" branch=elsewhere
  near me/w "$tmp/wt-side" repo=o/q; near me/l "$tmp/wt-side" "doing=cos l (active): l"
  near you/u "$tmp/wt-side" machine=n; near me/off "$tmp/wt-side" status=offline; } | who_more
pr 5 OPEN head=side failed=test; cp "$tmp/pr-5" "$tmp/branch-side"
beats "no claim: the session in its worktree offered it" ""
grep -qxF 'me/u cos-heartbeat: PR https://github.com/o/r/pull/5 has new review or CI activity and no owner. If it is yours, run `cos watch https://github.com/o/r/pull/5`; otherwise ignore this, you will not be asked again.' "$tmp/notified" ||
  fail "no claim: offered '$(cat "$tmp/notified" 2>/dev/null)'"
lines "no claim: one offer, no packet" "me/u cos-heartbeat: PR https://github.com/o/r/pull/5 has new"
[[ ! -e $swakes ]] || fail "no claim: wake logged '$(cat "$swakes")'"
pr 5 OPEN head=side failed=test threads=1; cp "$tmp/pr-5" "$tmp/branch-side"
beats "no claim, a later key: no second offer, no pop-up" ""
lines "no claim, a later key: no second offer, no pop-up" ""
pr 5 OPEN head=side failed=test threads=2; cp "$tmp/pr-5" "$tmp/branch-side"
beats "no claim, another key on the same head" ""
lines "no claim, another key on the same head" ""

healthy
echo "$owner" | who_more
subs_store branch side "$(sub claude-code:conv-o "")"
pr 5 OPEN head=side failed=test; cp "$tmp/pr-5" "$tmp/branch-side"
beats "who fails: the claim woken first" ""
lines "who fails: the claim woken first" "me/owner WAKE ci-failed · PR #5"
pr 2 MERGED
pr 5 OPEN head=side failed=test threads=2; cp "$tmp/pr-5" "$tmp/branch-side"
cp "$tmp/state/.sessions/heartbeat-sent.json" "$tmp/ssent"
touch "$tmp/who-down"
beats "who fails: nothing" ""
lines "who fails: nothing" ""
closed "who fails: nothing" ""
cmp -s "$tmp/ssent" "$tmp/state/.sessions/heartbeat-sent.json" || fail "who fails: marks changed"
rm "$tmp/who-down"
beats "who back" ""
lines "who back" "me/b-2 cos-heartbeat: b https://github.com/o/r/pull/2 merged; nothing
--notify me cos-x b merged: https://github.com/o/r/pull/2;
me/owner WAKE ci-failed+review-threads · PR #5"
closed "who back" "b"
healthy
pr 2 MERGED
touch "$tmp/who-down"
for i in 1 2 3; do beats "who down, held $i" ""; closed "who down, held $i" ""; done
beats "who down, held no longer" ""
closed "who down, held no longer" "b"
lines "who down, held no longer" "me/b-2 cos-heartbeat: b https://github.com/o/r/pull/2 merged; nothing"
rm "$tmp/who-down"
for m in me:3 me:30 other:3; do
  healthy
  echo "$owner" | who_more
  subs_store branch side "$(sub claude-code:conv-o "")"
  pr 5 OPEN head=side; cp "$tmp/pr-5" "$tmp/branch-side"
  beats "merged by $m: watched" ""
  pr 5 MERGED head=side merger=$m; rm "$tmp/branch-side"
  beats "merged by $m" ""
  want="me/owner cos-heartbeat: o/r#5 https://github.com/o/r/pull/5 merged; nothing"
  [[ $m == me:3 ]] || want+=$'\n'"--notify me cos o/r#5 merged: https://github.com/o/r/pull/5"
  lines "merged by $m" "$want"
done
second='{"address": "me/second", "name": "second", "conv": "conv-p", "machine": "m", "status": "idle", "since": 1, "repo": "o/root", "branch": "main", "cwd": "/root"}'
back_one='{"address": "me/g1", "name": "g1", "conv": "conv-g1", "machine": "m", "status": "idle", "since": 1, "repo": "o/root", "branch": "main", "cwd": "/root"}'
two_live() {
  healthy
  { echo "$owner"; echo "$second"; } | who_more
  subs_store pr 5 "$(sub claude-code:conv-o me/owner)" "$(sub claude-code:conv-p me/second)"
  pr 5 OPEN head=side failed=test
}

two_live
beats "two live subscribers" ""
grep -qxF "You own this wake. Next if you don't answer: me/second." "$tmp/notified" ||
  fail "two live subscribers: the packet names no fallback: '$(cat "$tmp/notified" 2>/dev/null)'"
lines "two live subscribers: one send, to the first" "me/owner WAKE ci-failed · PR #5"
in_store "two live subscribers" '.p.owner == "claude-code:conv-o" and (.p.subscribers | map(.status) == ["active", "active"])'
jq -se 'length == 1 and (.[0] | .via == "sub" and .to == "me/owner" and .owner == "claude-code:conv-o")' "$swakes" >/dev/null ||
  fail "two live subscribers: wake log '$(cat "$swakes")'"
beats "two live subscribers: later cycle, same head" ""
lines "two live subscribers: later cycle, same head" ""
pr 5 OPEN head=side failed=test threads=1
beats "two live subscribers: a new key, the owner is sticky" ""
lines "two live subscribers: a new key, the owner is sticky" "me/owner WAKE ci-failed+review-threads · PR #5"

two_live
touch "$tmp/send-down-me_owner"
beats "owner's send fails" ""
lines "owner's send fails: the second gets it in the same cycle" "me/second WAKE ci-failed · PR #5"
in_store "owner's send fails" '.p.owner == "claude-code:conv-p" and (.p.subscribers | map(.conv) == ["claude-code:conv-o", "claude-code:conv-p"])
  and .p.subscribers[0].status == "offline" and .p.subscribers[0].offline.why == "send failed" and .p.subscribers[1].status == "active"'
rm "$tmp/send-down-me_owner"
pr 5 OPEN head=side failed=test threads=1
beats "old owner back live: set active, the new owner keeps the wake" ""
lines "old owner back live: set active, the new owner keeps the wake" "me/second WAKE ci-failed+review-threads · PR #5"
in_store "old owner back live" '.p.owner == "claude-code:conv-p" and (.p.subscribers | map(.status) == ["active", "active"])'
jq -se 'map(select(.kind == "wake") | .to) == ["me/second", "me/second"]' "$swakes" >/dev/null || fail "old owner back live: wake log '$(cat "$swakes")'"

two_live
cp "$store" "$tmp/store.before"
touch "$tmp/who-down" "$tmp/send-down-me_owner"
beats "who down: nothing" ""
lines "who down: nothing sent" ""
cmp -s "$tmp/store.before" "$store" || fail "who down: the store changed: '$(cat "$store")'"
[[ ! -e $tmp/state/.sessions/heartbeat-sent.json && ! -e $swakes ]] || fail "who down: marks or wakes written"
rm "$tmp/who-down" "$tmp/send-down-me_owner"

healthy
echo "$owner" | who_more
subs_store pr 5 "$(sub claude-code:conv-g1 "" /w/a active 2026-11-23T13:00:00Z)" "$(sub claude-code:conv-g2 "" /w/b active 2026-11-23T14:00:00Z)"
pr 5 OPEN head=side failed=test
beats "all gone" ""
grep -qxF -e "--notify me cos o/r#5 needs ci-failed and the sessions that pushed it are gone: https://github.com/o/r/pull/5. Reopen one with: cd /w/b && claude --resume conv-g2; or cd /w/a && claude --resume conv-g1" "$tmp/notified" ||
  fail "all gone: notified '$(cat "$tmp/notified" 2>/dev/null)'"
lines "all gone: one pop-up, no packet" "--notify me cos o/r#5 needs ci-failed"
in_store "all gone" '.p.owner == null and (.p.missed.packet | startswith("WAKE ci-failed")) and (.p.subscribers | map(.status) == ["offline", "offline"])
  and (.p.subscribers | map(.offline.why) == ["gone", "gone"])'
pr 5 OPEN head=side failed=test threads=1
beats "all gone: once a head" ""
lines "all gone: once a head" ""
in_store "all gone, a later key" '.p.missed.packet | startswith("WAKE ci-failed+review-threads")'
# The hook replayed the missed packet to a resumed g1 (as cos claim-hook does on SessionStart): that is its delivery.
cp "$store" "$tmp/store-before-replay"
jq --arg u "$pr5" '.prs[$u] |= (.replayed = {key: .missed.key, conv: "claude-code:conv-g1", address: "me/g1"}
  | .owner = "claude-code:conv-g1" | .missed = null | .subscribers[0].status = "active")' "$store" >"$tmp/s" && mv "$tmp/s" "$store"
{ echo "$owner"; echo "$back_one"; } | who_more
beats "replayed by the hook: not sent again" ""
lines "replayed by the hook: not sent again" ""
in_store "replayed by the hook" '.p.replayed == null and .p.owner == "claude-code:conv-g1"'
jq -se 'map(select(.kind == "wake" and .to == "me/g1" and .via == "sub")) | length == 1' "$swakes" >/dev/null ||
  fail "replayed by the hook: not logged as delivered: $(cat "$swakes")"
mv "$tmp/store-before-replay" "$store"
{ echo "$owner"; echo "$back_one"; } | who_more
pr 5 OPEN head=side
beats "one back: it gets the missed packet" ""
lines "one back: it gets the missed packet" "me/g1 WAKE ci-failed+review-threads · PR #5"
in_store "one back" '.p.owner == "claude-code:conv-g1" and .p.missed == null and (.p.subscribers | map(.status) == ["active", "offline"])
  and .p.subscribers[0].address == "me/g1"'
beats "one back: delivered once" ""
lines "one back: delivered once" ""

two_live
subs_store pr 5 "$(sub claude-code:conv-o me/owner)" "$(sub claude-code:conv-p me/second)" "$(sub claude-code:conv-q "" /w/q offline)"
pr 5 MERGED head=side
beats "merged, three subscribers" ""
lines "merged, three subscribers: each active one told, one pop-up" "me/owner cos-heartbeat: o/r#5 https://github.com/o/r/pull/5 merged; nothing
me/second cos-heartbeat: o/r#5 https://github.com/o/r/pull/5 merged; nothing
--notify me cos o/r#5 merged: https://github.com/o/r/pull/5"
in_store "merged, three subscribers" '.p.ended_at != null and .p.state == "MERGED" and .p.owner == null'
beats "merged, three subscribers: told once" ""
lines "merged, three subscribers: told once" ""

sent_file=$tmp/state/.sessions/heartbeat-sent.json
# swoken_back <pr> <minutes>: the PR's WAKE went out that many minutes earlier.
swoken_back() {
  jq --arg w "$1:woken-at" --argjson d "$(( $2 * 60 ))" '.[$w] |= (tonumber - $d | tostring)' \
    "$sent_file" >"$tmp/sent.next" && mv "$tmp/sent.next" "$sent_file"
}
one_live() {
  healthy
  echo "$owner" | who_more
  subs_store pr 5 "$(sub claude-code:conv-o me/owner)"
}

# CI rounds count per PR and owner; round 3 is a pop-up, once a head; green starts over.
one_live
pr 5 OPEN head=side failed=test
beats "subscribed ci rounds: first red head" ""
! grep -q '^round ' "$tmp/notified" || fail "subscribed ci rounds: round line on round 1: '$(cat "$tmp/notified")'"
lines "subscribed ci rounds: first red head" "me/owner WAKE ci-failed · PR #5"
jq -e '."ci-rounds:https://github.com/o/r/pull/5" | fromjson | .round == 1 and .owner == "claude-code:conv-o"' "$sent_file" >/dev/null ||
  fail "subscribed ci rounds: round 1 mark '$(cat "$sent_file")'"
pr 5 OPEN head=side sha=2222222bbbb failed=test
beats "subscribed ci rounds: the same check on a new head" ""
grep -qxF "round 2: $again" "$tmp/notified" || fail "subscribed ci rounds: round 2 line: '$(cat "$tmp/notified")'"
lines "subscribed ci rounds: round 2, no pop-up" "me/owner WAKE ci-failed · PR #5"
pr 5 OPEN head=side sha=3333333cccc failed=test
beats "subscribed ci rounds: round 3" ""
grep -qxF "round 3: $again; the chief has been told" "$tmp/notified" || fail "subscribed ci rounds: round 3 line: '$(cat "$tmp/notified")'"
grep -qxF -e "--notify me cos o/r#5 CI round 3: test failed again at 3333333: $pr5. Read the PR (cos pr $pr5), then re-brief its owner, take it over or tell the human." "$tmp/notified" ||
  fail "subscribed ci rounds: round 3 pop-up: '$(cat "$tmp/notified")'"
lines "subscribed ci rounds: round 3, packet then pop-up" "me/owner WAKE ci-failed · PR #5
--notify me cos o/r#5 CI round"
beats "subscribed ci rounds: round 3, once" ""
lines "subscribed ci rounds: round 3, once" ""
pr 5 OPEN head=side sha=4444444dddd failed=test
beats "subscribed ci rounds: round 4" ""
lines "subscribed ci rounds: round 4, a pop-up for the new head" "me/owner WAKE ci-failed · PR #5
--notify me cos o/r#5 CI round"
pr 5 OPEN head=side sha=4444444dddd
beats "subscribed ci rounds: green" ""
jq -e '(."ci-rounds:https://github.com/o/r/pull/5" // "") == ""' "$sent_file" >/dev/null ||
  fail "subscribed ci rounds: green kept the mark '$(cat "$sent_file")'"
pr 5 OPEN head=side sha=5555555eeee failed=test
beats "subscribed ci rounds: red after green" ""
! grep -q '^round ' "$tmp/notified" || fail "subscribed ci rounds: red after green is round 1: '$(cat "$tmp/notified")'"
lines "subscribed ci rounds: red after green" "me/owner WAKE ci-failed · PR #5"
# A new owner starts over (rounds 1 and 2 above were the same owner, so 6666666 and 7777777 are rounds 2 and 3).
subs_store pr 5 "$(sub claude-code:conv-o me/owner)" "$(sub claude-code:conv-p me/second)"
jq '.prs[$u].owner = "claude-code:conv-o"' --arg u "$pr5" "$store" >"$tmp/store.next" && mv "$tmp/store.next" "$store"
pr 5 OPEN head=side sha=6666666ffff failed=test
beats "subscribed ci rounds: owner a, round 2" ""
rm -f "$tmp/notified"
pr 5 OPEN head=side sha=7777777aaaa failed=test
beats "subscribed ci rounds: owner a, round 3" ""
rm -f "$tmp/notified"
echo "$second" | who_more
pr 5 OPEN head=side sha=8888888bbbb failed=test
beats "subscribed ci rounds: owner a is gone, b takes over" ""
jq -e '."ci-rounds:https://github.com/o/r/pull/5" | fromjson | .round == 1 and .owner == "claude-code:conv-p"' "$sent_file" >/dev/null ||
  fail "subscribed ci rounds: a new owner starts at round 1: '$(cat "$sent_file")'"

# A delivered WAKE whose flags stand after STALE_S: one pop-up a head.
one_live
pr 5 OPEN head=side failed=test
beats "subscribed unresolved: the wake" ""
lines "subscribed unresolved: the wake" "me/owner WAKE ci-failed · PR #5"
swoken_back "$pr5" 119
beats "subscribed unresolved: not before the stale time" ""
lines "subscribed unresolved: not before the stale time" ""
swoken_back "$pr5" 2
beats "subscribed unresolved: after the stale time" ""
grep -qxF -e "--notify me cos o/r#5 still needs ci-failed: its WAKE went out 2h ago and nothing changed: $pr5. Read the PR (cos pr $pr5), then re-brief its owner, take it over or tell the human." "$tmp/notified" ||
  fail "subscribed unresolved: text '$(cat "$tmp/notified" 2>/dev/null)'"
lines "subscribed unresolved: after the stale time" "--notify me cos o/r#5 still needs"
beats "subscribed unresolved: once a head" ""
lines "subscribed unresolved: once a head" ""
pr 5 OPEN head=side sha=2222222bbbb failed=test
beats "subscribed unresolved: a push is a new wake" ""
lines "subscribed unresolved: a push is a new wake" "me/owner WAKE ci-failed · PR #5"
swoken_back "$pr5" 130
beats "subscribed unresolved: the new head, later" ""
lines "subscribed unresolved: the new head, later" "--notify me cos o/r#5 still needs"

# Ready to merge: one pop-up a head, no evidence check.
one_live
pr 5 OPEN head=side review=APPROVED
beats "subscribed ready" ""
notified "subscribed ready" "--notify me cos o/r#5 PR 5 is ready to merge (review APPROVED, checks green): $pr5"
beats "subscribed ready: once a head" ""
lines "subscribed ready: once a head" ""
pr 5 OPEN head=side review=APPROVED sha=2222222bbbb
beats "subscribed ready: a new head" ""
lines "subscribed ready: a new head" "--notify me cos o/r#5 PR 5"
# A head with no checks is ready once it has stayed unchecked a while, as for a ledger task.
pr 5 OPEN head=side review=APPROVED sha=3333333cccc ci=none
beats "subscribed, no checks yet: not ready" ""
lines "subscribed, no checks yet: not ready" ""
jq --arg u "$pr5" --arg at "$(ago 3)" '.prs[$u].no_checks_since = $at' "$tmp/state/.sessions/pr-state.json" >"$tmp/snap" &&
  mv "$tmp/snap" "$tmp/state/.sessions/pr-state.json"
beats "subscribed, no checks for 3 minutes: ready" ""
notified "subscribed, no checks for 3 minutes: ready" "--notify me cos o/r#5 PR 5 is ready to merge (review APPROVED, no checks): $pr5"

# A subscriber offline for a failed send is not called gone; one that ended says so.
one_live
touch "$tmp/send-down-me_owner"
pr 5 OPEN head=side failed=test
beats "send failed, the only subscriber" ""
grep -qxF -e "--notify me cos o/r#5 needs ci-failed and its session did not take the send: $pr5. Reopen it with: cd /w/side && claude --resume conv-o" "$tmp/notified" ||
  fail "send failed, the only subscriber: notified '$(cat "$tmp/notified" 2>/dev/null)'"
rm "$tmp/notified" "$tmp/send-down-me_owner"
healthy
echo "$owner" | who_more
subs_store pr 5 "$(sub claude-code:conv-e "" /w/e offline | jq -c '.offline.why = "session ended"')"
pr 5 OPEN head=side failed=test
beats "session ended, the only subscriber" ""
grep -qxF -e "--notify me cos o/r#5 needs ci-failed and its session ended: $pr5. Reopen it with: cd /w/e && claude --resume conv-e" "$tmp/notified" ||
  fail "session ended, the only subscriber: notified '$(cat "$tmp/notified" 2>/dev/null)'"

# A closed PR that opens again: the ended entry is read until it is pruned, and reopens with its subscribers.
two_live
jq '.prs[$u].owner = "claude-code:conv-p"' --arg u "$pr5" "$store" >"$tmp/store.next" && mv "$tmp/store.next" "$store"
pr 5 CLOSED head=side
beats "reopen: closed" ""
lines "reopen: closed, each active one told" "me/owner cos-heartbeat: o/r#5 https://github.com/o/r/pull/5 closed; nothing
me/second cos-heartbeat: o/r#5 https://github.com/o/r/pull/5 closed; nothing
--notify me cos o/r#5 closed: https://github.com/o/r/pull/5"
in_store "reopen: closed" '.p.ended_at != null and .p.state == "CLOSED"'
beats "reopen: closed, read again, silent" ""
lines "reopen: closed, read again, silent" ""
pr 5 OPEN head=side failed=test
beats "reopen: open again" ""
lines "reopen: open again, woken" "me/owner WAKE ci-failed · PR #5"
in_store "reopen: open again" '.p.ended_at == null and .p.state == "OPEN" and .p.owner == "claude-code:conv-o"
  and (.p.subscribers | map(.conv) == ["claude-code:conv-o", "claude-code:conv-p"])'
jq -se 'map(select(.kind == "reopen" and .url == $u)) | length == 1' --arg u "$pr5" "$tmp/state/.sessions/subscriptions.jsonl" >/dev/null ||
  fail "reopen: event log '$(cat "$tmp/state/.sessions/subscriptions.jsonl")'"
pr 5 MERGED head=side
beats "reopen: merged after" ""
lines "reopen: merged after, told again" "me/owner cos-heartbeat: o/r#5 https://github.com/o/r/pull/5 merged; nothing
me/second cos-heartbeat: o/r#5 https://github.com/o/r/pull/5 merged; nothing
--notify me cos o/r#5 merged: https://github.com/o/r/pull/5"

# Solo watches: the old solo ledger is imported once, then never read.
old_solo() {
  mkdir -p "$tmp/state/solo"; touch "$tmp/state/solo/events.jsonl"
  { task s review 5 "$1" | jq -c --arg o "$2" '.lead = "fix" | .fields += {kind: "solo", owner: $o, cwd: "/w"}'
    [[ $# -lt 4 ]] || task t review 5 "$3" | jq -c --arg o "$4" '.lead = "fix2" | .fields += {kind: "solo", owner: $o, cwd: "/w"}'; } |
    jq -s '{tasks: ., inbox: {}, head: 1}' >"$tmp/state/solo/board.json"
}
healthy
echo "$owner" | who_more
old_solo 5 claude-code:conv-o
mkdir -p "$tmp/state/lg"; touch "$tmp/state/lg/events.jsonl"
got=$(unset LEDGER_DIR; COS_STATE=$tmp/state PYTHONPATH=$root/bin python3 -c 'import heartbeat; print(heartbeat.ledgers()[1])')
[[ $got == *"/lg"* && $got != *solo* ]] || fail "solo import: ledgers() lists the solo ledger, even before the import: $got"
rm -rf "$tmp/state/lg"
echo 'not json' >"$tmp/state/solo/board.json"
pr 5 OPEN head=side failed=test
beats "solo import: the ledger cannot be read" "" 2>"$tmp/err"
grep -q 'ledger read failed; its watches are imported next cycle' "$tmp/err" || fail "solo import: stderr '$(cat "$tmp/err")'"
lines "solo import: the ledger cannot be read, nothing sent" ""
jq -e '.migrated | has("solo") | not' "$store" >/dev/null || fail "solo import: marked migrated by a failed read '$(cat "$store")'"
old_solo 5 claude-code:conv-o
beats "solo import: read again" ""
lines "solo import: its owner is woken" "me/owner WAKE ci-failed · PR #5"
in_store "solo import" '.migrated.solo != null and .p.subscribers[0].conv == "claude-code:conv-o" and .p.subscribers[0].via == "watch"
  and .p.subscribers[0].worktree == "/w" and .p.owner == "claude-code:conv-o"'
jq -se 'map(select(.kind == "migrate" and .source == "solo" and .count == 1)) | length == 1' "$tmp/state/.sessions/subscriptions.jsonl" >/dev/null ||
  fail "solo import: event log '$(cat "$tmp/state/.sessions/subscriptions.jsonl")'"
old_solo 5 claude-code:conv-o 6 claude-code:conv-p
pr 6 OPEN head=other failed=test
beats "solo import: a second run is a no-op" ""
lines "solo import: a second run is a no-op" ""
jq -e '.prs | has("https://github.com/o/r/pull/6") | not' "$store" >/dev/null || fail "solo import: imported twice '$(cat "$store")'"
rm -rf "$tmp/state/solo"

healthy
echo "$owner" | who_more
mkdir -p "$tmp/state/.sessions"
printf '{"v": 1, "prs": {' >"$store"
cp "$store" "$tmp/store.before"
pr 5 OPEN head=side failed=test
beats "corrupt store" ""
[[ $(grep -c '^--notify me cos subscriptions: .*subscriptions.json' "$tmp/notified") == 1 ]] ||
  fail "corrupt store: notified '$(cat "$tmp/notified" 2>/dev/null)'"
rm "$tmp/notified"
beats "corrupt store, once" ""
lines "corrupt store, once" ""
cmp -s "$tmp/store.before" "$store" || fail "corrupt store: the file changed: '$(cat "$store")'"
[[ ! -e $swakes ]] || fail "corrupt store: wake logged"

healthy
near me/u-inbox "$tmp/wt-side" agent=cli tier=turn | who_more
pr 5 OPEN head=side failed=test; cp "$tmp/pr-5" "$tmp/branch-side"
rm -f "$tmp/graphql-calls"
beats "no claim, a mailbox in its worktree: not read or offered" ""
lines "no claim, a mailbox in its worktree: not read or offered" ""
! grep -qE ' -f h[0-9]+=side ' "$tmp/graphql-calls" ||
  fail "no claim, a mailbox in its worktree: branch read: '$(cat "$tmp/graphql-calls")'"

healthy
echo '[{"address": "me/b-2", "repo": "o/r", "branch": "feat-b"}, {"address": "me/cos-x", "repo": "o/r", "branch": "feat-b"},
  {"address": "me/r", "name": "r", "machine": "m", "status": "idle", "since": 1, "repo": "o/r", "branch": "feat-b"}]' >"$tmp/who-more.json"
echo '{"session_id": "chief-1", "token": "tk", "address": "me/cos-x", "recorded_at": "2026-01-01T00:00:00Z"}' \
  >"$LEDGER_DIR/chief-address.json"
python3 -c 'import fcntl, json, sys, time
f = open(sys.argv[1], "a+"); fcntl.flock(f, fcntl.LOCK_EX); f.seek(0); f.truncate(); json.dump({"token": "tk"}, f); f.flush()
print("held", flush=True); time.sleep(60)' "$LEDGER_DIR/chief.lock" >"$tmp/held" &
holder=$!
for _ in {1..50}; do [[ -s $tmp/held ]] && break; sleep 0.1; done
pr 2 OPEN head=feat-b failed=test
beats "branch sessions: the lead alone" ""
! grep -q 'cos unwatch' "$tmp/notified" || fail "branch sessions: the lead's packet names unwatch: '$(cat "$tmp/notified")'"
lines "branch sessions: the lead alone" "me/b-2 WAKE ci-failed · PR #2"
jq -se 'map(.via) == ["lead"]' "$LEDGER_DIR/wakes.jsonl" >/dev/null ||
  fail "branch sessions: wake log '$(cat "$LEDGER_DIR/wakes.jsonl")'"
beats "branch sessions: once per key" ""
lines "branch sessions: once per key" ""
[[ $(round_mark) == "1 1111111" ]] || fail "branch sessions: one ci round for two packets: mark '$(round_mark)'"
pr 2 OPEN head=feat-b sha=2222222bbbb failed=test
beats "branch sessions: the same check on a new head" ""
split_bells
[[ $(grep -c '^round 2: ' "$tmp/notified") == 1 && $(sed -n 2p "$tmp/notified") == "round 2: $again" ]] ||
  fail "branch sessions: round line for the lead only: notified '$(cat "$tmp/notified")'"
! grep -q '^me/r ' "$tmp/notified" || fail "branch sessions: reviewer woken: '$(cat "$tmp/notified")'"
rm "$tmp/notified"
[[ $(round_mark) == "2 2222222" ]] || fail "branch sessions: one round a head: mark '$(round_mark)'"
jq 'del(."ci-rounds:b")' "$LEDGER_DIR/heartbeat-sent.json" >"$tmp/sent.next" && mv "$tmp/sent.next" "$LEDGER_DIR/heartbeat-sent.json"
pr 2 OPEN head=feat-b failed=test threads=1
mv "$tmp/xdg/rex-agents/workers/$(hash claude-code:chief-1)/b.json" "$tmp/b.json"
beats "branch sessions: lead's conversation unknown" "ops: no-worker:b"
lines "branch sessions: lead's conversation unknown" "me/cos-x cos-heartbeat cos-x: ops: no-worker:b (ledger"
mv "$tmp/b.json" "$tmp/xdg/rex-agents/workers/$(hash claude-code:chief-1)/b.json"
beats "branch sessions: lead's conversation back" ""
lines "branch sessions: lead's conversation back" "me/b-2 WAKE ci-failed+review-threads · PR #2"
subs_store branch feat-b "$(sub claude-code:conv-r me/r)"
pr 2 MERGED head=feat-b
beats "branch sessions: merged" ""
lines "branch sessions: merged" "me/b-2 cos-heartbeat: b https://github.com/o/r/pull/2 merged; nothing
me/cos-x cos-heartbeat cos-x: ended:b https://github.com/o/r/pull/2 merged
--notify me cos-x b merged: https://github.com/o/r/pull/2;"
beats "branch sessions: merged, told once" ""
lines "branch sessions: merged, told once" ""
rm -f "$LEDGER_DIR/heartbeat-sent.json" "$tmp/closed"
workers a c
beats "branch sessions: merged, lead gone" ""
lines "branch sessions: merged, lead gone" "me/cos-x cos-heartbeat cos-x: ended:b https://github.com/o/r/pull/2 merged
--notify me cos-x b merged: https://github.com/o/r/pull/2;"
closed "branch sessions: merged, lead gone" "b"
kill "$holder"; wait "$holder" 2>/dev/null || true
rm -f "$LEDGER_DIR/chief-address.json" "$tmp/held"
healthy
echo '[{"address": "me/b-2", "repo": "o/r", "branch": "feat-b"}]' >"$tmp/who-more.json"
pr 2 CLOSED head=feat-b
touch "$tmp/close-down"
beats "close refused: the lead told" "ops: close-failed:b"
lines "close refused: the lead told" "me/b-2 cos-heartbeat: b https://github.com/o/r/pull/2 closed; nothing
me/b-2 cos-heartbeat: cos close b refused:"
beats "close refused again: nothing new" ""
lines "close refused again: nothing new" ""
rm "$tmp/close-down"
beats "close succeeds: the human told" ""
lines "close succeeds: the human told" "--notify me cos-x b closed: https://github.com/o/r/pull/2;"

healthy
pr 2 OPEN failed=test
beats "lessons: woken" ""
rm -f "$tmp/notified"
pr 2 OPEN review=APPROVED
beats "lessons: ready, none recorded" ""
lines "lessons: ready, none recorded" "--notify me cos-x b: #2 PR
me/b-2 cos-heartbeat: your PR is ready"
beats "lessons: once per head" ""
lines "lessons: once per head" ""
pr 2 OPEN review=APPROVED sha=2222222bbbb
beats "lessons: a new head asks again" ""
lines "lessons: a new head asks again" "--notify me cos-x b: #2 PR
me/b-2 cos-heartbeat: your PR is ready"
echo '[{"kind": "say", "text": "lesson: x -> y"}]' >"$tmp/history-b.json"
pr 2 OPEN review=APPROVED sha=3333333cccc
beats "lessons: recorded, not asked" ""
lines "lessons: recorded, not asked" "--notify me cos-x b: #2 PR"
healthy
pr 2 OPEN review=APPROVED
beats "lessons: never woken, not asked" ""
lines "lessons: never woken, not asked" "--notify me cos-x b: #2 PR"
[[ ! -e $tmp/shown ]] || fail "lessons: never woken: ledger read '$(cat "$tmp/shown")'"

healthy
all=$tmp/paced
mkdir -p "$all/p" "$all/u"
for l in p u; do : >"$all/$l/events.jsonl"; done
task a active 5 1 | jq -s '{tasks: ., inbox: {}, head: 5}' >"$all/p/board.json"
task b review 5 2 | jq -s '{tasks: ., inbox: {}, head: 3}' >"$all/u/board.json"
workers a b
pr 1 OPEN; pr 2 OPEN
now=$(date +%s)
pace_file() { jq -nc --argjson l "$1" --argjson u "${2:-$((now + 3600))}" --argjson h "${3:-5}" \
  '{every_s: 600, until: $u, last_full: $l, head: $h}' >"$all/p/heartbeat-pace.json"; }
beat_all() { rm -f "$tmp/graphql-calls"
  ( unset LEDGER_DIR; COS_STATE=$all "$root/bin/cos-heartbeat" --once --all >/dev/null 2>"$tmp/err" ) || fail "$1: exited $?"; }
hhmm() { jq -nr --argjson t "$1" '$t | strflocaltime("%H:%M")'; }
calls() { local got; got=$(sed -E 's/.*-F n0=([0-9]+)( .*-F n1=([0-9]+))?.*/\1 \3/; s/ $//' "$tmp/graphql-calls" 2>/dev/null)
  [[ $got == "$2" ]] || fail "$1: graphql calls '$got', want '$2'"; }
pace_file null "" null  # as cos pace writes it
beat_all "pace, first run"
calls "pace, no full cycle yet: both ledgers in one call" "1 2"
jq -e --argjson n "$now" '.last_full >= $n and .head == 5 and .every_s == 600' "$all/p/heartbeat-pace.json" >/dev/null ||
  fail "pace, first run: not recorded '$(cat "$all/p/heartbeat-pace.json")'"
[[ ! -e $all/u/heartbeat-pace.json && ! -e $all/u/heartbeat-pace.lock ]] || fail "pace: wrote into the unpaced ledger: $(ls "$all/u")"
last=$(jq .last_full "$all/p/heartbeat-pace.json")
beat_all "pace, not due"
calls "pace, not due: one call, for the unpaced ledger only" "2"
grep -qE "^cos-heartbeat: $iso $all/p: paced: next $(hhmm $((last + 600)))\$" "$tmp/err" || fail "pace, not due: stderr '$(cat "$tmp/err")'"
[[ $(jq .last_full "$all/p/heartbeat-pace.json") == "$last" ]] || fail "pace, not due: last_full moved"
task b done 5 2 | jq -s '{tasks: ., inbox: {}, head: 3}' >"$all/u/board.json"
beat_all "pace, alone"
[[ ! -e $tmp/graphql-calls ]] || fail "pace, alone: graphql calls '$(cat "$tmp/graphql-calls")'"
task b review 5 2 | jq -s '{tasks: ., inbox: {}, head: 3}' >"$all/u/board.json"
pace_file $((now - 601))
beat_all "pace, due"
calls "pace, due" "1 2"
pace_file "$now"
jq '.head = 6' "$all/p/board.json" >"$tmp/b" && mv "$tmp/b" "$all/p/board.json"
beat_all "pace, new ledger event"
calls "pace, new ledger event runs it at once" "1 2"
jq -e '.head == 6' "$all/p/heartbeat-pace.json" >/dev/null || fail "pace, new event: head not recorded"
pace_file "$now" "" 6
jq '.head = 7 | .inbox = {driver: 1}' "$all/p/board.json" >"$tmp/b" && mv "$tmp/b" "$all/p/board.json"
beat_all "pace, new inbox item"
calls "pace, a new inbox item (an ask event) runs it at once" "1 2"
pace_file $((now - 120)) "" 7
jq --arg d "$(due -1)" '.tasks[0].reminders = [{n: 12, due: $d, text: "check"}]' "$all/p/board.json" >"$tmp/b" && mv "$tmp/b" "$all/p/board.json"
beat_all "pace, reminder due"
calls "pace, a reminder come due runs it at once" "1 2"
beat_all "pace, reminder already sent"
calls "pace, a reminder sent (marked remind:#12) does not" "2"
jq 'del(."remind:#12")' "$all/p/heartbeat-sent.json" >"$tmp/s" && mv "$tmp/s" "$all/p/heartbeat-sent.json"
beat_all "pace, reminder unsent"
calls "pace, a due reminder with no mark runs it, however old" "1 2"
jq 'del(.tasks[0].reminders)' "$all/p/board.json" >"$tmp/b" && mv "$tmp/b" "$all/p/board.json"
pace_file "$now" "" 7
jq 'del(.tasks[0].fields.owner) | .head = 8' "$all/p/board.json" >"$tmp/b" && mv "$tmp/b" "$all/p/board.json"
beat_all "pace, alert"
calls "pace, alert: the event runs it" "1 2"
jq -e '.last_full == null and .head == 8' "$all/p/heartbeat-pace.json" >/dev/null || fail "pace, alert: recorded '$(cat "$all/p/heartbeat-pace.json")'"
beat_all "pace, alert again"
calls "pace, the run after an alert is full" "1 2"
task a active 5 1 | jq -s '{tasks: ., inbox: {}, head: 8}' >"$all/p/board.json"
beat_all "pace, alert cleared"
calls "pace, alert cleared" "1 2"
beat_all "pace, paced again"
calls "pace, paced again once a cycle is clean" "2"
jq '.head = 9' "$all/p/board.json" >"$tmp/b" && mv "$tmp/b" "$all/p/board.json"
jq '. + {"alert:stalled:a": "12", "rang:stalled:a": 1}' "$all/p/heartbeat-sent.json" >"$tmp/s" && mv "$tmp/s" "$all/p/heartbeat-sent.json"
mv "$tmp/pr-1" "$tmp/pr-1.kept"
beat_all "pace, alert kept through a failed read"
mv "$tmp/pr-1.kept" "$tmp/pr-1"
jq -e '.last_full == null and .head == 9' "$all/p/heartbeat-pace.json" >/dev/null ||
  fail "pace, alert kept through a failed read: recorded '$(cat "$all/p/heartbeat-pace.json")'"
jq -e 'has("alert:stalled:a")' "$all/p/heartbeat-sent.json" >/dev/null || fail "pace, kept alert: not kept"
jq 'del(."alert:stalled:a", ."rang:stalled:a")' "$all/p/heartbeat-sent.json" >"$tmp/s" && mv "$tmp/s" "$all/p/heartbeat-sent.json"
beat_all "pace, after the kept alert"
calls "pace, the run after a kept alert is full" "1 2"
pace_file $((now + 1800)) "" 9
beat_all "pace, last_full ahead"
calls "pace, last_full ahead runs it" "1 2"
pace_file "$now" $((now - 1)) 7
beat_all "pace, expired"
calls "pace, expired runs it" "1 2"
[[ ! -e $all/p/heartbeat-pace.json ]] || fail "pace, expired: file kept"
grep -qE "^cos-heartbeat: $iso $all/p: pace expired; removed, full cycles\$" "$tmp/err" || fail "pace, expired: stderr '$(cat "$tmp/err")'"
for bad in 'not json' '{"every_s": 600.0, "until": '$((now + 60))', "last_full": null, "head": null}' '{"every_s": 60, "until": 1, "last_full": null, "head": null}' "{\"every_s\": 600, \"until\": $((now + 86400)), \"last_full\": $now, \"head\": 7}"; do
  echo "$bad" >"$all/p/heartbeat-pace.json"
  beat_all "pace, unreadable"
  calls "pace, unreadable runs it: $bad" "1 2"
  [[ ! -e $all/p/heartbeat-pace.json ]] || fail "pace, unreadable: file kept: $bad"
  grep -qE "^cos-heartbeat: $iso $all/p: pace unreadable \(.*\); removed, full cycles\$" "$tmp/err" ||
    fail "pace, unreadable: stderr '$(cat "$tmp/err")'"
done
pace_file "$now" $((now + 3600)) 7
got=$(LEDGER_DIR=$all/p "$root/bin/cos-heartbeat" --board | head -1)
[[ $got == "paced: every 10m until $(hhmm $((now + 3600))) (next $(hhmm $((now + 600))))" ]] || fail "pace, board: got '$got'"
got=$(LEDGER_DIR=$all/p "$root/bin/cos-heartbeat" --board --all)
[[ $got == "== p ($all/p)
paced: every 10m until $(hhmm $((now + 3600))) (next $(hhmm $((now + 600))))
snapshot: "*"== u ($all/u)
snapshot: "* ]] || fail "pace, board --all: got '$got'"
pace_file "$now" $((now - 1)) 7
got=$(LEDGER_DIR=$all/p "$root/bin/cos-heartbeat" --board | head -1)
[[ $got == snapshot:* && -e $all/p/heartbeat-pace.json ]] || fail "pace, board, expired: got '$got'"
rm "$all/p/heartbeat-pace.json"

# The root hub: a tracked PR's merge fast-forwards its repo's clean root on the default branch, and
# resumes and wakes rerun wt-impl so the lead's worktree gets the root's updated include files.
cat >"$tmp/bin/wt-impl" <<'SH'
#!/bin/sh
# As wt-impl reruns: fast-forward the worktree to origin/<branch>, then copy the root's untracked
# files .worktreeinclude matches when missing or older; WT_IMPL_REAL runs the real one instead.
echo "$(pwd -P) $*" >>"$STUB/wt-calls"
[ -n "${WT_IMPL_REAL:-}" ] && exec "$WT_IMPL_REAL" "$@"
[ -e "$STUB/wt-down" ] && { echo "wt: fetch failed" >&2; exit 1; }
wt=$(git worktree list --porcelain | awk -v b="branch refs/heads/$1" '/^worktree /{p = substr($0, 10)} $0 == b {print p}')
git -C "$wt" merge --ff-only --quiet "origin/$1" 2>/dev/null
git ls-files --others --ignored --exclude-from=.worktreeinclude | while IFS= read -r f; do
  [ -e "$wt/$f" ] && [ ! "$f" -nt "$wt/$f" ] && continue
  cp "$f" "$wt/$f"
done
echo "$wt"
SH
chmod +x "$tmp/bin/wt-impl"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
hub=$tmp/hub
hub() {  # a root on main tracking a bare origin, teammates/t served from it, and lead b's worktree on feat-b
  rm -rf "${hub:?}" "$tmp/wt-calls" "$tmp/wt-down"; mkdir -p "$hub"
  git init -q -b main "$hub/root"
  mkdir -p "$hub/root/teammates/t"; echo role-1 >"$hub/root/teammates/t/PROFILE.md"
  printf '.env\n.secret\n' >"$hub/root/.gitignore"; cp "$hub/root/.gitignore" "$hub/root/.worktreeinclude"
  git -C "$hub/root" add .gitignore .worktreeinclude teammates; git -C "$hub/root" commit -q -m one
  git clone -q --bare "$hub/root" "$hub/origin.git"
  git -C "$hub/root" remote add origin "$hub/origin.git"; git -C "$hub/root" fetch -q origin
  git -C "$hub/root" branch -q -u origin/main; git -C "$hub/root" remote set-head origin main
  echo notes >"$hub/root/notes.md"
  git -C "$hub/root" worktree add -q -b feat-b "$hub/wt-b" origin/main
  echo work >"$hub/wt-b/a.txt"; git -C "$hub/wt-b" add a.txt; git -C "$hub/wt-b" commit -q -m a
  git -C "$hub/wt-b" push -q -u origin feat-b 2>/dev/null
  git clone -q "$hub/origin.git" "$hub/other"
}
merged_upstream() {  # another PR merged on origin: teammate t's new role
  echo role-2 >"$hub/other/teammates/t/PROFILE.md"; git -C "$hub/other" commit -q -am two
  git -C "$hub/other" push -q origin main 2>/dev/null
}
snap_root() {  # the root's bytes: every file outside .git, its HEAD, branch and refs
  (cd "$hub/root" && find . -path ./.git -prune -o -type f -print | sort | xargs shasum
   git symbolic-ref -q HEAD; git rev-parse HEAD; git for-each-ref --format='%(refname) %(objectname)' refs/heads)
}
hub_board() {  # task b, PR 2, with its repo, worktree and branch; task a open on PR 1
  { task a active 5 1; task b review 50 2 | jq -c --arg r "$hub/root" --arg w "$hub/wt-b" \
      '.fields += {repo: $r, worktree: $w, branch: "feat-b"}'; } | board
}
asked_b() {  # asked_b <label> <root note or empty>
  log asked "$1" "ask - ended:b: https://github.com/o/r/pull/2 merged; the heartbeat closes its lead. ${2:+$2; fast-forward it yourself once that is settled. }Record its lessons, start what waited on it, then answer this item. --to driver --as heartbeat --json --key https://github.com/o/r/pull/2:ended"
}

healthy; hub; merged_upstream; hub_board; pr 2 MERGED
beats "root: merge fast-forwards a clean root" ""
[[ $(git -C "$hub/root" rev-parse HEAD) == $(git -C "$hub/origin.git" rev-parse main) ]] || fail "root: clean root not fast-forwarded"
[[ $(cat "$hub/root/teammates/t/PROFILE.md") == role-2 ]] || fail "root: teammate still serves the old role"
[[ $(cat "$hub/root/notes.md") == notes ]] || fail "root: untracked notes.md lost"
asked_b "root: clean root, no note" ""
closed "root: clean root, lead closed" "b"
beats "root: next cycle" ""
[[ ! -e $tmp/asked ]] || fail "root: next cycle asked '$(cat "$tmp/asked")'"
rm -f "$tmp/notified"

refused() {  # refused <label> <note>: the root's bytes unchanged, one item with the note, the lead closed
  local before; before=$(snap_root)
  beats "$1" ""
  [[ $(snap_root) == "$before" ]] || fail "$1: root changed"
  asked_b "$1" "$2"
  closed "$1" "b"
  beats "$1, next cycle" ""
  [[ ! -e $tmp/asked && $(snap_root) == "$before" ]] || fail "$1, next cycle: asked again or root changed"
  rm -f "$tmp/notified" "$tmp/closed"
}
healthy; hub; merged_upstream; hub_board; pr 2 MERGED
echo dirty >>"$hub/root/teammates/t/PROFILE.md"
refused "root: dirty" "root $hub/root left alone: it has tracked changes"
healthy; hub; merged_upstream; hub_board; pr 2 MERGED
git -C "$hub/root" switch -q -c side
refused "root: another branch" "root $hub/root left alone: on side, not main"
healthy; hub; merged_upstream; hub_board; pr 2 MERGED
echo local >"$hub/root/local.txt"; git -C "$hub/root" add local.txt; git -C "$hub/root" commit -q -m local
git -C "$hub/root" fetch -q origin
refused "root: diverged" "root $hub/root left alone: main has diverged from origin/main"
healthy; hub; merged_upstream; hub_board; pr 2 MERGED
git -C "$hub/root" remote set-url origin "$hub/gone.git"
before=$(snap_root)
beats "root: fetch fails" ""
[[ $(snap_root) == "$before" ]] || fail "root: fetch fails: root changed"
grep -q "^ask - ended:b: https://github.com/o/r/pull/2 merged; the heartbeat closes its lead. root $hub/root left alone: git fetch origin main failed: .*; fast-forward it yourself once that is settled. Record" "$tmp/asked" ||
  fail "root: fetch fails: asked '$(cat "$tmp/asked")'"
rm "$tmp/asked"; closed "root: fetch fails" "b"; rm -f "$tmp/notified"
# Another git process in the root (a second heartbeat's merge) holds its index lock.
healthy; hub; merged_upstream; hub_board; pr 2 MERGED
touch "$hub/root/.git/index.lock"
before=$(snap_root)
beats "root: index locked" ""
[[ $(snap_root) == "$before" ]] || fail "root: index locked: root changed"
grep -qF "root $hub/root left alone: git merge --ff-only failed: " "$tmp/asked" || fail "root: index locked: asked '$(cat "$tmp/asked")'"
rm "$tmp/asked" "$hub/root/.git/index.lock"; closed "root: index locked" "b"; rm -f "$tmp/notified"
# origin starts tracking .env, which the root keeps as an ignored local file: the merge must not overwrite it.
healthy; hub; merged_upstream; hub_board; pr 2 MERGED
echo local-secret >"$hub/root/.env"
echo upstream >"$hub/other/.env"; git -C "$hub/other" add -f .env; git -C "$hub/other" commit -q -m env
git -C "$hub/other" push -q origin main 2>/dev/null
before=$(snap_root)
beats "root: ignored file collides" ""
[[ $(snap_root) == "$before" ]] || fail "root: ignored file collides: root changed, .env is '$(cat "$hub/root/.env")'"
grep -qF "root $hub/root left alone: git merge --ff-only failed: " "$tmp/asked" || fail "root: ignored file collides: asked '$(cat "$tmp/asked")'"
rm "$tmp/asked"; closed "root: ignored file collides" "b"; rm -f "$tmp/notified"
healthy; hub; merged_upstream; hub_board; pr 2 CLOSED
before=$(snap_root)
beats "root: closed PR leaves the root" ""
[[ $(snap_root) == "$before" ]] || fail "root: closed PR: root changed"
rm -f "$tmp/asked" "$tmp/closed" "$tmp/notified"
healthy; hub; merged_upstream; hub_board; pr 2 MERGED
touch "$tmp/ask-down"
git -C "$hub/root" switch -q -c side
beats "root: refused, item fails: the note rides the fallback line" ""
grep -qF "the chief was not rung: ended:b https://github.com/o/r/pull/2 merged; its ledger inbox item failed; root $hub/root left alone: on side, not main" "$tmp/notified" ||
  fail "root: item fails: notified '$(cat "$tmp/notified")'"
rm -f "$tmp/ask-down" "$tmp/notified" "$tmp/closed"

# Include refresh. stale: the root's .env newer than the worktree's; newer: the worktree's .secret edited after the root's.
includes() {
  echo root-new >"$hub/root/.env"; echo wt-old >"$hub/wt-b/.env"; touch -t 202601010000 "$hub/wt-b/.env"
  echo root-old >"$hub/root/.secret"; touch -t 202601010000 "$hub/root/.secret"; echo wt-new >"$hub/wt-b/.secret"
}
refreshed() {  # refreshed <label>: wt-impl ran from the root for feat-b, the stale copy replaced, the newer kept
  log wt-calls "$1" "$hub/root feat-b"
  [[ $(cat "$hub/wt-b/.env") == root-new ]] || fail "$1: stale copy kept"
  [[ $(cat "$hub/wt-b/.secret") == wt-new ]] || fail "$1: newer copy replaced"
}
untouched() {  # untouched <label>: no wt-impl call, the stale copy left
  [[ ! -e $tmp/wt-calls ]] || fail "$1: wt-impl ran: $(cat "$tmp/wt-calls")"
  [[ $(cat "$hub/wt-b/.env") == wt-old ]] || fail "$1: copy changed"
}
healthy; hub; hub_board; includes; workers a c
echo edit >>"$hub/wt-b/a.txt"; echo new >"$hub/wt-b/b.txt"
beats "refresh: resume" ""
resumed "refresh: resume" "b"
refreshed "refresh: resume"
[[ $(cat "$hub/wt-b/a.txt") == "work
edit" && $(cat "$hub/wt-b/b.txt") == new ]] || fail "refresh: resume: lead's edit changed"
healthy; hub; hub_board; includes; workers a c
touch "$tmp/wt-down"
beats "refresh: resume, wt-impl fails" "" 2>"$tmp/err"
resumed "refresh: resume, wt-impl fails: still resumed" "b"
grep -q "^cos-heartbeat: b: wt-impl feat-b failed in $hub/root: wt: fetch failed" "$tmp/err" || fail "refresh: wt-impl fails: stderr '$(cat "$tmp/err")'"
rm -f "$tmp/wt-calls" "$tmp/wt-down"
healthy; hub; hub_board; includes; rm -rf "${hub:?}/root"; workers a c
beats "refresh: resume, root gone" ""
resumed "refresh: resume, root gone: still resumed" "b"
rm -f "$tmp/wt-calls"
wake_b() { pr 2 OPEN failed=build sha=2222222bbbb; }
healthy; hub; hub_board; includes; wake_b
beats "refresh: live wake, clean and at origin" ""
grep -q "^me/b-2 WAKE ci-failed" "$tmp/notified" || fail "refresh: live wake: notified '$(cat "$tmp/notified")'"
rm "$tmp/notified"
refreshed "refresh: live wake, clean and at origin"
healthy; hub; hub_board; includes; wake_b
echo edit >>"$hub/wt-b/a.txt"
beats "refresh: live wake, uncommitted edit" ""
grep -q "^me/b-2 WAKE ci-failed" "$tmp/notified" || fail "refresh: live wake, dirty: not woken"
rm "$tmp/notified"
untouched "refresh: live wake, uncommitted edit"
healthy; hub; hub_board; includes; wake_b
echo more >"$hub/wt-b/a.txt"; git -C "$hub/wt-b" commit -q -am unpushed
beats "refresh: live wake, HEAD ahead of origin" ""
grep -q "^me/b-2 WAKE ci-failed" "$tmp/notified" || fail "refresh: live wake, ahead: not woken"
rm "$tmp/notified"
untouched "refresh: live wake, HEAD ahead of origin"
healthy; hub; hub_board; includes; wake_b
git -C "$hub/other" fetch -q origin; git -C "$hub/other" switch -q feat-b
echo up >"$hub/other/up.txt"; git -C "$hub/other" add up.txt; git -C "$hub/other" commit -q -m up
git -C "$hub/other" push -q origin feat-b 2>/dev/null
git -C "$hub/wt-b" fetch -q origin
beats "refresh: live wake, origin ahead" ""
rm -f "$tmp/notified"
untouched "refresh: live wake, origin ahead"
[[ ! -e $hub/wt-b/up.txt ]] || fail "refresh: live wake, origin ahead: worktree moved"

status=0
"$root/bin/cos-heartbeat" --ensure 2>"$tmp/err" || status=$?
[[ $status == 2 && $(cat "$tmp/err") == "cos heartbeat: unknown option --ensure;"* ]] ||
  fail "unknown option: exited $status, '$(cat "$tmp/err")'"
echo "cos-heartbeat: ok"
