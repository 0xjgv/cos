#!/usr/bin/env bash
# Covers: what cos-heartbeat handles without waking the chief and the alert it
# raises when that fails (resuming a gone lead, chasing a silent one unless its
# pane reports it working or waiting on a prompt, alerting waiting: from the
# pane's Rex program_status and showing it on the board, closing a
# task whose PR ended, waking a lead with a WAKE work packet when its PR's
# actionable flags change, once per (sha, flags, threads), telling the human a
# quiet PR waits on review, telling the human once per head sha that a PR is
# ready to merge, held behind the task named in its after field), the reminder
# it sends the human for a stale inbox item, staying silent while healthy and
# when a ledger, Rex or gh call fails, the handled-line skip, the loop exiting
# on its first alert, the --board groups read from the snapshot, and
# --board --all: a section per ledger, no gh call or write.
set -euo pipefail
# A chief's shell exports these; no test may inherit them (make test leaks them on purpose).
unset COS_CHIEF_TOKEN LEDGER_DIR LEDGER_AS

root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/cos-heartbeat-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
trap 'rm -rf "$tmp"' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

# Stubs serve fixtures from $tmp: board.json (or $LEDGER_DIR/board.json),
# inbox.json, workers.json and pr-<number> (the PR's GraphQL answer). A missing
# fixture makes that call fail.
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
# workers.json lists the live workers with their rex-agents owner hash (the
# workers helper hashes the launching conversation). rex-agents status --all
# serves them, then promotes workers.json.1, .2 for the next reads.
# rex-agents resume logs the lead to $tmp/resumed and its task text to
# $tmp/resume-task; resume-down makes it fail.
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
# gh serves pr-<number>, and log-<job> as the failed log of Actions job <job>.
# api graphql answers one alias p<i> per PR asked (-f o<i>=<owner>, -F n<i>=<number>)
# and logs the call to $tmp/graphql-calls; a PR with no fixture answers null and
# fails the call, as GitHub does, with the other PRs' data on stdout. A branch's
# open PRs (-f h<i>=<branch>) are served from branch-<branch> (a pr fixture), else
# none; the viewer (alias v) is "me".
# With $tmp/token-<owner>, gh auth token --user <owner> prints it and that
# owner's PRs read only with it as GH_TOKEN. A POST is logged to $tmp/posted;
# post-down makes it fail. gh-down makes every call fail and
# logs it to $tmp/gh-called. With $tmp/gh-hold, the next graphql call takes it,
# reads its PRs, then waits until $tmp/gh-held is gone before it answers.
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
# reason-network logs each send to $tmp/notified, each who to $tmp/who-calls,
# and at each send heartbeat-sent.json's keys (none when absent) to
# $tmp/sent-seen; reason-down makes it fail, send-down only its sends, ring-down
# only its sends to a session (not the human's --notify pop-ups); with
# $tmp/kill-at-send holding n, its n-th send SIGKILLs the heartbeat. Each lead
# has a session on this machine, b an offline one and a newer live one; c-2 is
# another lead's, named like c. who marks is_me the sessions of the conversation in
# CLAUDE_CODE_SESSION_ID (lead x's is conv-x), as Reason does, and logs "who"
# for a plain read, "who <conversation>" for one conversation's. status logs
# "<conversation> <doing>" to $tmp/status-calls; status-down makes it fail.
# who-more.json (an array of sessions) adds sessions or sets fields (repo,
# branch, doing) on those with its address; who-down fails a plain who.
cat >"$tmp/bin/reason-network" <<SH
#!/bin/sh
STUB=\${STUB:-$tmp}
SH
cat >>"$tmp/bin/reason-network" <<'SH'
[ -e "$STUB/reason-down" ] && exit 1
# conv-who-down fails a read as one conversation, as a flaky Reason would.
[ -e "$STUB/conv-who-down" ] && [ "$1" = who ] && [ -n "${CLAUDE_CODE_SESSION_ID:-}" ] && exit 1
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
# rex block call program_status serves $tmp/status-<block>.json (the state the
# pane's agent reported), else no record, and logs the block to $tmp/rex-calls;
# status-down makes it fail; status-slow makes it hang for 30 s first.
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
# `cos close` logs the task to $tmp/closed; close-down makes it refuse.
# cos evidence <task> logs to $tmp/evidence-calls and passes, or fails with
# $tmp/evidence-<task>'s lines on stderr.
cat >"$tmp/bin/cos" <<'SH'
#!/bin/sh
if [ "$1" = evidence ]; then
  echo "$2" >>"$STUB/evidence-calls"
  [ -e "$STUB/evidence-$2" ] || { echo "ok $2: 1 criteria pass at stub"; exit 0; }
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
# A chief's shell exports its ledger, task id and (before 0.3) its chief token:
# none of them may reach the heartbeat under test.
unset COS_SILENT_MIN COS_HUMAN_WAIT_MIN COS_HUNG_MIN COS_STALLED_MIN COS_CHIEF_TOKEN LEDGER_AS

# ago <minutes>: an ISO timestamp that many minutes back.
ago() { jq -nr "now - $1 * 60 | todate"; }
# task <id> <state> <minutes since update> [pr number]: on branch feat-<id>.
task() {
  jq -nc --arg id "$1" --arg s "$2" --arg u "$(ago "$3")" --arg pr "${4-}" \
    '{id: $id, title: $id, state: $s, lead: $id, created: $u, updated: $u, asks: 0,
      fields: ({branch: "feat-\($id)", owner: "claude-code:chief-1"}
        + if $pr == "" then {} else {pr: "https://github.com/o/r/pull/\($pr)"} end)}'
}
# solo <id> <pr number> <owner>: a cos watch task, lead fix, in /w.
solo() {
  task "$1" review 5 "$2" | jq -c --arg o "$3" '.lead = "fix" | .fields += {kind: "solo", owner: $o, cwd: "/w"}'
}
board() { jq -s '{tasks: ., inbox: {}, head: 1}' >"$tmp/board.json"; }
owner_hint="no owner field, or its lead's pane is another conversation's or not one: ledger show it"
# hash <owner>: rex-agents' owner hash of a conversation.
hash() { printf '%s' "$1" | shasum -a 256 | cut -c 1-16; }
# workers <name>[@<conversation>]...: the live worker panes, launched by
# claude-code:chief-1 unless named. Each of chief-1's workers has a rex-agents
# record naming its own conversation, conv-<name>.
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
# pr <number> <state> [key=value...]: the PR's GraphQL answer. Keys: sha,
# base (the base branch's sha), mergeable, review, ci (the check rollup; none: no checks),
# failed (a failed check, Actions job <number>), threads (unresolved count,
# t0..t<n-1> on a.py opened by <by>), quiet (minutes since its last GitHub
# activity), pushed (minutes since the head commit), reply (the login that
# last commented in each thread; the PR's author is me), reviews (login:STATE[:sha]
# latest reviews, sha 0000000old by default; all but COMMENTED are also the
# latest opinionated ones), approved (users whose latest opinionated review is
# APPROVED), requested (pending reviewers, comma-separated; team:<slug> for a
# team), comments and rbodies (PR conversation comments and review bodies,
# login:minutes ago:id[:state], comma-separated; a review's state defaults to
# COMMENTED; [bot] logins are bots; an id starting "empty" has no body), head (the
# head branch), merger (who merged it, merged minutes ago, login:minutes). Defaults: an open, mergeable, green PR titled
# "PR <number>" on feat into main, awaiting review, active 5 minutes ago,
# committed 3 hours ago.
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
# item <n> <status> <minutes open>
item() { jq -nc --argjson n "$1" --arg st "$2" --arg at "$(ago "$3")" \
  '{n: $n, task: null, from: "driver", to: "human", text: "Merge?", options: ["merge", "hold"],
    at: $at, status: $st, answer: null, by: null, seen: false}'; }
inbox() { jq -s . >"$tmp/inbox.json"; }

# beats <label> <expected line> [args]: one cycle must print exactly that.
beats() {
  local label=$1 want=$2 got status=0; shift 2
  got=$("$root/bin/cos-heartbeat" --once "$@") || status=$?
  [[ $status -eq 0 ]] || fail "$label: exited $status"
  [[ $got == "$want" ]] || fail "$label: got '$got', want '$want'"
}

# Healthy: live leads, recent events, open PR, a fresh merge question, and
# ended tasks whose PRs ended too.
healthy() {
  { task a active 5 1; task b review 50 2; task c blocked 90; task d done 99 3; task e dropped 99 4; } | board
  workers a b c other
  { item 3 open 10; item 4 answered 120; } | inbox
  pr 1 OPEN; pr 2 OPEN; pr 3 MERGED; pr 4 CLOSED
  rm -f "$tmp/notified" "$tmp/send-down" "$tmp/ring-down" "$LEDGER_DIR/heartbeat-sent.json" "$LEDGER_DIR/wakes.jsonl" "$tmp/bells" "$tmp/asked" "$tmp/answered"
  rm -f "$tmp/resumed" "$tmp/resume-task" "$tmp/resume-down" "$tmp/closed" "$tmp/close-down"
  rm -f "$tmp"/status-*.json "$tmp/status-down" "$tmp/status-slow" "$tmp/rex-calls"
  rm -f "$tmp/who-more.json" "$tmp/who-down" "$tmp"/branch-* "$tmp"/history-*.json "$tmp/shown" "$tmp/show-down" "$tmp/state/.sessions"/*
  rm -f "$tmp/on-send.jq" "$tmp/on-set.jq" "$tmp/set-down" "$tmp/set" "$tmp/posted" "$tmp/post-down" "$tmp/gh-down" "$tmp/batch-down" "$tmp/gh-called" "$LEDGER_DIR/pr-state.json"
}
# log <file> <label> <want>: the stub log holds exactly want; then clear it.
log() { [[ $(cat "$tmp/$1" 2>/dev/null) == "$3" ]] || fail "$2: $1 '$(cat "$tmp/$1" 2>/dev/null)', want '$3'"; rm -f "$tmp/$1"; }
# Bells for alerts (no chief is live here, so the human's pop-up) go to $tmp/bells.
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
# Each cycle sets every live lead's Reason status to its task and state, as the
# lead's own conversation; a gone lead and a solo session get none. A failed set
# raises no alert and is set again next cycle.
healthy
rm -f "$tmp/status-calls"
beats "status: live leads" ""
log status-calls "status: live leads" "conv-a cos a (active): a
conv-b cos b (review): b
conv-c cos c (blocked): c"
workers a c
{ task a active 5 1; task b todo 50; task s review 5 | jq -c '.fields += {kind: "solo", owner: "claude-code:conv-s"}'; } | board
touch "$tmp/status-down"
beats "status: failed set, gone lead, solo session" "" 2>"$tmp/err"
grep -q "^cos-heartbeat: a: reason-network status failed" "$tmp/err" || fail "status: failed set: stderr '$(cat "$tmp/err")'"
log status-calls "status: failed set, gone lead, solo session" "conv-a cos a (active): a"
rm "$tmp/status-down"
beats "status: set again" ""
log status-calls "status: set again" "conv-a cos a (active): a"

# A chief token leaked from a chief's shell does not stop the heartbeat: it
# belongs to the ledger, not to a chief.
healthy
COS_CHIEF_TOKEN=leaked beats "chief token in the environment" ""
healthy
beats "healthy" ""

# A gone lead is resumed once; the chief wakes if it is still gone next cycle,
# or if resume fails. The mark clears once the lead is back.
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
# A pane counts only for the conversation the task records as its owner: a
# pane with the lead's name from another conversation is not resumed, woken or
# read as live; the chief is told.
healthy
workers a@chief-0 b@chief-0 c other
beats "leads' names on another conversation's panes" "ops: owner:a owner:b"
resumed "leads' names on another conversation's panes" ""
bells "leads' names on another conversation's panes" "--notify me cos-x no chief is live: ops: owner:a owner:b; ledger inbox #10 #11"
[[ $(cat "$tmp/asked") == "ask - owner:a: ${owner_hint} --to driver --as heartbeat --json --key alert:owner:a#1
ask - owner:b: ${owner_hint} --to driver --as heartbeat --json --key alert:owner:b#1" ]] || fail "owner alerts: asked '$(cat "$tmp/asked")'"
# A task with no owner field is never resumed by name; neither is it closed.
{ task a active 5 1 | jq -c 'del(.fields.owner)'; task b review 50 2; } | board
workers b
beats "an alert still open is not delivered again" ""
rm "$LEDGER_DIR/heartbeat-sent.json"
beats "no owner field" "ops: owner:a"
resumed "no owner field" ""
# Resuming runs as the conversation that launched the lead, not the heartbeat's.
healthy
workers a c
CLAUDE_CODE_SESSION_ID=heartbeat-own beats "resumed as its owner" ""
resumed "resumed as its owner" "b"

# A silent lead gets one chase; the chief wakes if it is still silent three
# cycles later, or if the chase cannot be sent. Its ledger say clears it.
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

# pane <lead> <state> [minutes since its report] [kind] [msg] [app] [child minutes]:
# the root record of the lead's pane (Rex's program_status, as its agent reported it)
# and one child record, of the root's age unless given, in $tmp/status-p-<lead>.json.
# No kind or msg: no such key.
pane() {
  jq -nc --arg s "$2" --arg at "$(ago "${3:-0}")" --arg k "${4-}" --arg m "${5-}" --arg app "${6:-claude-code}" \
    --arg sub "$(ago "${7:-${3:-0}}")" \
    '{records: [{state: $s, app: $app, effective_app: $app, updated_at: $at}
        + (if $k == "" then {} else {kind: $k} end) + (if $m == "" then {} else {msg: $m} end),
      {id: "sub", state: "working", app: $app, updated_at: $sub}]}' >"$tmp/status-p-$1.json"
}
# A lead whose pane waits on a prompt raises waiting:<lead> under decision: on the
# first cycle that reads it, and is not chased. Its item and bell name the lead,
# never the prompt's text.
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
# The kind is never read: a question from a Codex pane, or a prompt with no kind, waits the same.
healthy
pane a blocked 0 question "Ship it? (Yes · No)" codex
beats "waiting: kind=question" "decision: waiting:a"
healthy
pane a blocked 0 "" "approve Bash: touch probe2.txt"
beats "waiting: no kind" "decision: waiting:a"
# Once the pane no longer waits, the alert clears: its item is answered, no bell rings.
healthy
pane a blocked 0 permission "approve Bash: touch probe2.txt"
beats "waiting: answered clears, raised" "decision: waiting:a"
rm -f "$tmp/bells" "$tmp/notified"
pane a working
beats "waiting: answered clears" ""
log answered "waiting: answered clears" "answer 10 cleared --as heartbeat"
bells "waiting: answered clears" ""
# Only a task's lead's own pane is read, once a cycle: never a pane that is no
# task's lead, nor the lead's name on another conversation's pane.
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
# chase_mark: the chase count heartbeat-sent.json holds for task a ("" when none).
chase_mark() { jq -r '."chase:a" // ""' "$LEDGER_DIR/heartbeat-sent.json" 2>/dev/null || true; }
# A lead whose pane reports working is not chased, however long since its last
# ledger event: the chase is for a lead that stopped.
healthy
{ task a active 91 1; task b review 50 2; } | board
pane a working 1
beats "working: silent 91 minutes, not chased" ""
sent "working: silent 91 minutes, not chased" ""
[[ $(chase_mark) == "" ]] || fail "working: silent 91 minutes, not chased: chase:a '$(chase_mark)'"
# A working pane with no report (root or child) for COS_HUNG_MIN is chased as before:
# a record's stamp does not track progress, so a lead that quiet gets the ordinary
# nudge, with no alert of its own.
healthy
{ task a active 91 1; task b review 50 2; } | board
pane a working 31
beats "working past COS_HUNG_MIN: chased as before" ""
sent "working past COS_HUNG_MIN: chased as before" "$chase"
# The clock is the newest record, root or child: a subagent still reporting is work.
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
# Rex trims trailing zeros from a stamp's fraction (12:29:11.28277+01:00): it still reads.
healthy
{ task a active 91 1; task b review 50 2; } | board
jq -nc '{records: [{state: "working", app: "claude-code",
  updated_at: (now - 60 + 3600 | strftime("%Y-%m-%dT%H:%M:%S.28277+01:00"))}]}' >"$tmp/status-p-a.json"
beats "working: trimmed fraction, not chased" ""
sent "working: trimmed fraction, not chased" ""
# A prompt left for hours still waits on the human, and is never chased.
healthy
{ task a active 91 1; task b review 50 2; } | board
pane a blocked 120 permission "approve Bash: touch probe2.txt"
beats "waiting: a long prompt still waits" "decision: waiting:a"
sent "waiting: a long prompt still waits" ""
# A pane that finished its turn, sits idle or errored is chased as today.
for st in done idle error; do
  healthy
  { task a active 91 1; task b review 50 2; } | board
  pane a "$st" 1
  beats "idle: chased as today, $st" ""
  sent "idle: chased as today, $st" "$chase"
done
# A pane whose state cannot be read is chased as today, with no alert.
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
# A state that is not text (malformed data) is unknown too, not bad data.
healthy
{ task a active 91 1; task b review 50 2; } | board
jq -nc --arg at "$(ago 1)" '{records: [{state: ["working"], updated_at: $at}]}' >"$tmp/status-p-a.json"
beats "unknown: state not text" ""
sent "unknown: state not text" "$chase"
# A chase already sent is held while the lead works: its count neither grows nor
# clears, and counts on once the pane stops.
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
# The app is never read: a Codex pane at work is not chased either.
healthy
{ task a active 91 1; task b review 50 2; } | board
pane a working 1 "" "" codex
beats "codex: classed the same" ""
sent "codex: classed the same" ""
# A failed pane read observes nothing: a held waiting:<lead> stands as it is, with no
# cleared answer, no new item and no new bell, and the next good read finds it held.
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
# A blind lead (two panes with its name) observes nothing either: waiting:a stands
# beside owner:a, and once the lead is found again only owner:a clears.
healthy
pane a blocked 0 permission "approve Bash: touch probe2.txt"
beats "held: blind cycle keeps waiting:a, raised" "decision: waiting:a"
workers a a b c other
beats "held: blind cycle keeps waiting:a" "decision: waiting:a ops: owner:a"
log answered "held: blind cycle keeps waiting:a" ""
workers a b c other
beats "held: blind cycle keeps waiting:a, found again" ""
log answered "held: blind cycle keeps waiting:a, found again" "answer 11 cleared --as heartbeat"
# A reply that is not Rex's record shape (a record that is not an object, or has no
# state, no stamp that parses or an id that is not text) observes nothing either:
# the alert stands.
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
# A read that hangs is cut off and observes nothing: the cycle goes on, the alert stands.
healthy
pane a blocked 0 permission "approve Bash: touch probe2.txt"
beats "held: hung read keeps waiting:a, raised" "decision: waiting:a"
echo '{"records": []}' >"$tmp/status-p-a.json"
touch "$tmp/status-slow"
beats "held: hung read keeps waiting:a" ""
log answered "held: hung read keeps waiting:a" ""
rm "$tmp/status-slow"
# A read that succeeds observes the pane, even with no root record (the prompt is
# gone): the held alert clears.
healthy
pane a blocked 0 permission "approve Bash: touch probe2.txt"
beats "held: no root record clears, raised" "decision: waiting:a"
echo '{"records": []}' >"$tmp/status-p-a.json"
beats "held: no root record clears" ""
log answered "held: no root record clears" "answer 10 cleared --as heartbeat"
# A pane that is gone is observed too: the held alert clears and the lead is resumed.
healthy
{ task a active 5 1; task b review 50 2; } | board
pane a blocked 0 permission "approve Bash: touch probe2.txt"
beats "held: pane gone clears, raised" "decision: waiting:a"
workers b
beats "held: pane gone clears" ""
log answered "held: pane gone clears" "answer 10 cleared --as heartbeat"
resumed "held: pane gone clears" "a"

# A task whose PR ended is closed by cos-close and the human told in one pop-up,
# its lead in one line before; the chief wakes only when cos-close refuses.
ended_b="me/b-2 cos-heartbeat: b https://github.com/o/r/pull/2 merged; nothing more comes for it. Carry on with what waited on it, if anything."
popped_b="--notify me cos-x b merged: https://github.com/o/r/pull/2; closed b: stub"
healthy
pr 2 MERGED
beats "PR merged: closed" ""
closed "PR merged: closed" "b"
notified "PR merged: closed" "$ended_b
$popped_b"
# A repo whose owner has a logged-in gh account is read with its token.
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
# The chief hears an ended PR too: one inbox item, on no task, keyed by the PR,
# opened before the close. A failed ask falls back to the human's pop-up; only
# when that fails too is the close held to the next cycle. A refused close
# never opens a second item.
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
# With a chief live (cos chief-address: its chief.lock held with the record's
# token), the item also rings it over Reason; a failed ring falls back to the
# human's pop-up, once. When both fail the close is held and retried without a
# second item.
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
# A failed ask with the chief live: the ring stands for the item, no pop-up.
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

# An open PR that is not ready, has nothing for its lead and has had no GitHub
# activity for COS_STALLED_MIN: the human is told once it waits on review. The
# chief wakes only when that send fails. Work for the lead is a wake, never
# a stall.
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
# The lead was woken and recorded no lesson: it is asked for them once the PR is ready.
nudge='me/b-2 cos-heartbeat: your PR is ready to merge and your task has no lesson: line, though it was woken. Record one per correction you took (a review thread, a red CI run, an overruled assumption, a blocked command) now: ledger say "$LEDGER_AS" "lesson: <what was wrong> -> <what was right>; <link or file:line>". The merge closes you.'
notified "a ready PR is not stalled" "$ready
$nudge"
pr 2 MERGED quiet=121
beats "a merged PR is not stalled" ""
closed "a merged PR is not stalled" "b"

healthy
{ item 3 open 61; item 4 answered 120; } | inbox
# A stale ask is the human's to answer: the heartbeat reminds them and the
# chief sleeps on. The reminder is sent once, also across a re-arm.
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

# A ready PR is the human's to merge on GitHub: they are told once per head
# sha, and the chief wakes only when that fails. A task with after=<task> is
# held until that task is done.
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
# No checks on the head yet (a fresh push before CI registers) is not green:
# ready only once the head has had no checks for two minutes (NO_CHECKS_S).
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
# The ready notice waits on cos evidence passing at the head: checked once per head
# and evidence file, a failure a decision: alert with its lines and one wake for the lead.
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
# A stale file at a new head: checked again, held, the lead told again.
task a review 5 1 | jq -c --arg w "$tmp/wt-a" '.fields += {worktree: $w, evidence: ".cos/evidence.json"}' | board
echo "{}" >"$tmp/wt-a/.cos/evidence.json"
pr 1 OPEN review=APPROVED sha=2222222bbbb
echo "cos-evidence: a: stale: evidence at 1111111, PR head 2222222bbbb" >"$tmp/evidence-a"
beats "evidence: stale sha, held" ""
sent "evidence: stale sha, held" "$(ev_wake 2222222 "a: stale: evidence at 1111111, PR head 2222222bbbb")"
log evidence-calls "evidence: checked at the new head" "a"
beats "evidence: stale, next cycle" ""
log evidence-calls "evidence: stale, not checked again" ""
# An unreadable PR is no verdict: held, the alert kept, asked again next cycle. A failing
# criterion whose command reads the PR is a verdict.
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
# The lead rewrites the file at the same head: checked again, passes, ready, alert cleared.
rm "$tmp/evidence-a"
touch -t 203001010000 "$tmp/wt-a/.cos/evidence.json"
beats "evidence: passes" ""
notified "evidence: passes, ready" "--notify me cos-x a: #1 PR 1 https://github.com/o/r/pull/1 is ready to merge (review APPROVED, checks green)"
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
# The heartbeat is the one poller: it wakes the lead when the actionable flags
# for its PR's head sha change to something non-empty, once per (sha, flags,
# open threads), with the work in one message.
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
# test failed on the last head too: a ci round 2.
[[ $(sed -n '1,4p;$p' "$tmp/notified") == "me/b-2 WAKE conflict+ci-failed · PR #2 @ 2222222
round 2: the same checks failed on your last head too; reproduce the failure locally before the next push
conflict: feat conflicts with main @ 9c1d2e4
failed: test https://github.com/o/r/actions/runs/9/job/2
do: merge main in and resolve the conflicts; fix the failed checks; push once, then end your turn." ]] ||
  fail "conflict and red: notified '$(cat "$tmp/notified")'"
rm "$tmp/notified"
# Same head, still conflicting, but the base moved: the lead merged the old base
# and the new one conflicts again, so it is woken again; the same base is not.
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
# A gone lead is resumed with the packet itself, once.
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
# A failed log read still wakes the lead, without the tail.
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
# c's session is c, not the newer c-2 (another lead's name).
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

# A WAKE still the PR's state COS_WAKE_STALE_MIN (120) minutes after its delivery,
# by wall time however few cycles ran, raises one ops: unresolved:<task>@<sha7> for
# the chief, its item naming the flags and the age. It stays one alert while the
# wake's key holds or the PR cannot be read; a push or the PR ending clears it.
# woken_back <pr url> <minutes>: the PR's last wake was delivered that much earlier.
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

# A ci-failed WAKE delivered to the lead on a new head whose failed checks share a
# name with the last counted round's is the next ci round: from round 2 the packet
# says so, and round 3 and each further red head raise one ops: ci-rounds:<task>@<sha7>.
# Waking never stops. Pending CI holds the count; a green read, another failing
# check or a new owner starts over; other flags never count; a failed send counts nothing.
# round_mark: task b's ci round and head ("" when none).
round_mark() {
  jq -r '."ci-rounds:b" // "" | if . == "" then "" else fromjson | "\(.round) \(.sha[:7])" end' "$LEDGER_DIR/heartbeat-sent.json"
}
# wake_head <label> <want>: the first two lines of the one message sent, then clear it.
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
# A red rollup with no named failed check ("checks failed") is never the same check.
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

# Each delivered wake that changes the PR's wake mark leaves one line in the
# ledger's wakes.jsonl: the task, its recipient, the delivery path, the head,
# the flags, the failed check names and the open thread count.
# wakes <label> <jq filter>: the log, read as a list of lines, passes the filter.
wakes() {
  jq -se "$2" "$LEDGER_DIR/wakes.jsonl" >/dev/null 2>&1 ||
    fail "$1: wakes.jsonl '$(cat "$LEDGER_DIR/wakes.jsonl" 2>/dev/null)'"
}
u=https://github.com/o/r/pull/2
# open_mark <label> <id>: PR 2's wake-open mark names the wake id and its epoch ("" for none).
open_mark() {
  [[ $(jq -r --arg k "$u:wake-open" '.[$k] | if . == "" then . else capture("^(?<id>[0-9a-f]{12}) [0-9]+$").id end' \
    "$LEDGER_DIR/heartbeat-sent.json") == "$2" ]] ||
    fail "$1: marks '$(cat "$LEDGER_DIR/heartbeat-sent.json")'"
}
# back_wake <pr url> <seconds>: the PR's open wake was delivered seconds earlier
# (its woken-at mark and the time in its wake-open mark).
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
solo s 1 claude-code:conv-gone | board
workers
pr 1 OPEN failed=test
beats "wake log: gone solo session" ""
rm -f "$tmp/notified" "$tmp/asked"
wakes "wake log: gone solo session, via ask" 'length == 1 and (.[0] | .via == "ask" and .task == "s"
  and .lead == "fix" and .owner == "claude-code:conv-gone" and .conv == "claude-code:conv-gone")'
# A log that cannot be written costs one stderr line, never the wake or its marks.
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
# A torn last line (a crash mid-append) is cut before the next line is appended.
healthy
printf '{"v":1,"kind":"wake","id":"old","at":"%s"}\n{"v":1,"kind":"wa' "$(ago 60)" >"$LEDGER_DIR/wakes.jsonl"
pr 2 OPEN failed=test
beats "wake log: torn tail" ""
rm "$tmp/notified"
wakes "wake log: torn tail repaired" 'length == 2 and .[0].id == "old" and .[1].task == "b"'
# The first good read whose head, flag set or PR state differs from what a wake
# was sent for writes the wake's one outcome line; so does the next wake for the PR.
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
# A crash after the outcome's append, before its mark's save: the next cycle finds
# the outcome on disk, writes no second one and clears the mark.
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
# An outcome torn at EOF (a crash mid-append) is not on disk: the next cycle cuts it,
# writes the whole line, and only then clears the mark.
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
# An outcome line missing a field or of the wrong type (pushed a string here) is no
# outcome: the next cycle writes a complete one.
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
# Two --once --all runs overlap on ledger y: race_ledger seeds it; overlap <label>
# <pr args> holds A's PR read, sets PR 2 to the args, runs B to its end, then lets A go on.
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
# A reads the PR green; B reads it red and wakes the lead. B's wake changed y's marks
# after A's read, so A reads the PR again under y's lease: no outcome, no second
# wake. The next run's read writes the outcome.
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
# A's held read has work on the old head (an open thread); B reads the new head red and
# wakes. A reads again under the lease: no wake for the old head, no outcome from it.
healthy
race_ledger
pr 2 OPEN threads=1
overlap "wake log: overlapping runs, old head with work" OPEN sha=2222222bbbb failed=test
[[ $(grep -c WAKE "$tmp/notified") == 1 && $(grep -c '^me/b-2 WAKE ci-failed · PR #2 @ 2222222' "$tmp/notified") == 1 ]] ||
  fail "wake log: overlapping runs, old head with work: sent '$(cat "$tmp/notified")'"
rm "$tmp/notified"
LEDGER_DIR=$race/y wakes "wake log: overlapping runs, nothing from the old head" 'length == 1
  and all(.[]; .sha == "2222222bbbb")'
# Both heads red: A's held read has the old head failing, B wakes on the new head.
# A must not wake on the old head, nor close B's wake with it.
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
# A cycle whose read of the PR failed observed nothing.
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
# A merge read in the wake's own second still writes the outcome. Both cycles run on
# one frozen clock (a sitecustomize on PYTHONPATH sets time.time), so after_s is 0.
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
# Flags that change and remain: the old wake's outcome, then the new wake, in one cycle.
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
# A wake on the same head and flags (another thread) closes the one before, naming
# it: the new wake's line first, so next never names a wake missing from the log.
pr 2 OPEN failed=test threads=2
beats "wake log: another thread" ""
rm "$tmp/notified"
wakes "wake log: next wake closes the last" 'length == 5 and .[4].wake == .[2].id and .[4].next == .[3].id
  and (.[4] | .kind == "outcome" and .pushed == false and .cleared == [] and .still == ["ci-failed", "review-threads"])
  and .[3].kind == "wake" and .[3].threads == 2'
open_mark "wake log: next wake closes the last" "$(jq -sr '.[3].id' "$LEDGER_DIR/wakes.jsonl")"
# A watch taken over: the new owner's wake closes the old owner's.
healthy
solo s 1 claude-code:conv-s | board
workers
pr 1 OPEN failed=test
beats "wake log: solo, live" ""
rm "$tmp/notified"
solo s 1 claude-code:conv-a | board
beats "wake log: solo, taken over" ""
rm "$tmp/notified"
wakes "wake log: a new owner gets its own line" 'length == 3 and .[2].kind == "outcome" and .[2].wake == .[0].id
  and .[2].next == .[1].id and .[2].still == ["ci-failed"]
  and (.[1] | .kind == "wake" and .owner == "claude-code:conv-a" and .conv == "claude-code:conv-a" and .via == "lead")'
# The log keeps 90 days and at most 20,000 lines, rewritten whole by a rename.
healthy
{ jq -nc --arg at "$(ago $((91 * 1440)))" '{v: 1, kind: "wake", id: ("old" + (range(2) | tostring)), at: $at}'
  jq -nc --arg at "$(ago 1440)" '{v: 1, kind: "wake", id: "recent", at: $at}'; } >"$LEDGER_DIR/wakes.jsonl"
beats "wake log: old lines" ""
wakes "wake log: lines older than 90 days pruned" 'length == 1 and .[0].id == "recent"'
[[ -z $(find "$LEDGER_DIR" -name '.wakes.*') ]] || fail "wake log: lines older than 90 days pruned: $(ls -a "$LEDGER_DIR")"
# The inode catches a rewrite to the same bytes, which cksum alone would not.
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
# A cycle that died between an append and its prune: the next cycle prunes even
# when it appends nothing.
healthy
jq -nc --arg at "$(ago 60)" 'range(1; 20002) | {v: 1, kind: "wake", id: "seed-\(.)", at: $at}' >"$LEDGER_DIR/wakes.jsonl"
beats "wake log: over the cap, a quiet cycle" ""
wakes "wake log: over the cap, a quiet cycle prunes" 'length == 20000 and .[0].id == "seed-2" and .[-1].id == "seed-20001"'
# A PR conversation comment or a review body from someone but the PR's author
# wakes the lead once, until the lead answers (a comment of its own) or pushes.
# A bot's conversation comment (coverage, CI) never wakes; a bot's review does.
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
# Ready means nothing is left for the lead: an unanswered comment holds the
# ready notice back; an approval's body and an answered comment do not.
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

# A reviewer whose latest review commented or requested changes on an older
# head is re-requested once per (sha, reviewer) when every thread they opened
# is resolved and no request is pending for them.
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

# --board --live reads every open PR into the snapshot and prints the board
# from it: its age, then one line per open task in its group. Plain --board
# prints the same from the snapshot with no gh call. Neither sends nor marks.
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
# Read from a plain shell: a lead on its owner's pane reads live, a lead with no
# pane gone, and a PR whose owner has a logged-in gh account reads with its token.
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
# After a cycle, a woken lead shows when it was woken and whether it pushed
# since, and what the heartbeat closed shows as ended.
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
# The worker column is each live lead's activity state, read from its pane and
# stored nowhere. A lead waiting on a prompt sits under needs the human, its
# prompt on one line at the end of its row; a pane it cannot read prints as before.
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
# Pane text is one line on the board: terminal escape sequences (CSI, 7- and 8-bit,
# colon parameters included; OSC ended by BEL or ESC \) and other control
# characters are dropped, whitespace runs become one space, and it is cut to 200.
healthy_board="needs the human:
  a feat-a active [#1 PR 1]($url/1) ci=SUCCESS review=REVIEW_REQUIRED threads=0 worker=live (rex pane) next: waiting on review (head 3h old)
  b feat-b review [#2 PR 2]($url/2) ci=SUCCESS review=REVIEW_REQUIRED threads=0 worker=live (rex pane) next: waiting on review (head 3h old)"
xs=$(printf 'x%.0s' {1..300})
healthy
pane c blocked 0 question "$(printf 'Ship it? \033 now\n\t\033[31m\033[38:2::255:0:0m\302\2331;31m\033]0;title\007\033]2;t2\033\\')$xs"
board_is "board, prompt is one line" "$healthy_board
  c feat-c blocked no PR worker=waiting_input next: human answers prompt: Ship it? now ${xs:0:187}"
# An OSC in 8-bit form (U+009D ... U+009C) goes too, and one with no terminator
# runs to the end of the text.
healthy
pane c blocked 0 permission "$(printf 'dev\302\2350;title\302\234\033]0;unterminated')"
board_is "board, unterminated OSC" "$healthy_board
  c feat-c blocked no PR worker=waiting_input next: human answers prompt: dev"
healthy
pane c blocked 0
board_is "board, empty msg" "$healthy_board
  c feat-c blocked no PR worker=waiting_input next: human answers prompt: -"
# Once the prompt is answered the row is back where it was, with no prompt.
pane c working 0
board_is "board, prompt answered" "$healthy_board
leads working:
  c feat-c blocked no PR worker=working next: lead working"
# A pane read that fails prints the row as before.
pane c blocked 0 permission "approve Bash: touch probe2.txt"
touch "$tmp/status-down"
board_is "board, failed pane read" "$healthy_board
leads working:
  c feat-c blocked no PR worker=live (rex pane) next: lead working"
rm "$tmp/status-down"
# Two open tasks with one lead share its pane: one board reads it once.
healthy
{ task a active 5 1; task a2 active 5 | jq -c '.lead = "a"'; } | board
pane a blocked 0 permission "approve Bash: touch probe2.txt"
"$root/bin/cos-heartbeat" --board --live >/dev/null || fail "board, shared pane: exited $?"
log rex-calls "board, shared pane read once" "p-a"
rm -f "$tmp"/status-*.json

# --board --all prints a section per ledger (a directory with events.jsonl)
# beside $LEDGER_DIR, else under $XDG_STATE_HOME/cos: its name, then its board
# from its snapshot, with no gh call and no write. A ledger with no snapshot or
# no open task prints one line. --all --live refreshes every ledger first.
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
# A ledger whose read fails prints its error; the rest still print; it exits 1.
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

# A known dependency parks the lead, even when its PR is red or its worker
# has ended. after remains only a merge-order constraint.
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

# A released wait is cleared by the heartbeat, under the ledger's condition
# (still blocked on that dependency), then the lead hears it once. A failed send
# parks the lead again, so the release retries.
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
# The lead is active now: no redelivery, no chase, no alert, however many cycles pass.
for i in 1 2 3 4; do beats "release: quiet cycle $i" ""; done
sent "release: do not redeliver" ""
[[ ! -e $tmp/set ]] || fail "release: set again '$(cat "$tmp/set")'"

# A failed set (ledger down) sends nothing; the release retries when it works.
waiting
jq '.tasks[1].state = "done"' "$tmp/board.json" >"$tmp/board.next"
mv "$tmp/board.next" "$tmp/board.json"
touch "$tmp/set-down"
beats "release: set fails" ""
sent "release: set fails" ""
rm "$tmp/set-down"
beats "release: set works again" ""
sent "release: set works again" "$release"
# A release to a lead whose wake mark is a bare key from before recipients were
# recorded is the same wake: no second line.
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
# A release on the open wake's key writes no line and does not restart its clock:
# the outcome's after_s counts from the wake.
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

# Empty-string acknowledgements must keep the PR column in both consumers.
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

# An absent, cancelled or cyclic dependency is a decision, never permission
# to resume. Independent work and PR cleanup continue.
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

# The lead may record a new dependency between the heartbeat's read of the
# board and its set. The condition fails: the new wait stands and nothing is
# sent, to a live lead or a gone one.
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

# One cycle reads every open PR of one owner in one GraphQL call, reads
# `reason-network who` once for its pop-ups and once per lead it sends to, and saves
# heartbeat-sent.json right after each send, so a SIGKILL repeats none.
healthy
{ task a active 91 1; task b review 50 2; task c review 5 3; } | board
workers a b c
pr 1 OPEN failed=test; pr 2 OPEN review=APPROVED; pr 3 OPEN quiet=121
# A session on a branch no ledger tracks: its branch is read in the same call.
echo '[{"address": "me/u", "name": "u", "machine": "m", "status": "idle", "since": 1, "repo": "o/r", "branch": "side"}]' >"$tmp/who-more.json"
rm -f "$tmp/graphql-calls" "$tmp/who-calls" "$tmp/sent-seen"
beats "one cycle, several sends" ""
[[ $(grep -c . "$tmp/graphql-calls") == 1 && $(cat "$tmp/graphql-calls") == "api graphql -f o0=o -f r0=r -F n0=1 -f o1=o -f r1=r -F n1=2 -f o2=o -f r2=r -F n2=3 -f o3=o -f r3=r -f h3=side -f query="* ]] ||
  fail "one cycle: graphql calls '$(cat "$tmp/graphql-calls")'"
# One plain who for every pop-up, one per lead conversation for its sends.
[[ $(grep -c . "$tmp/notified") -ge 4 && $(sort "$tmp/who-calls") == "who
who conv-a" ]] ||
  fail "one cycle: who read $(grep -c . "$tmp/who-calls") times for sends '$(cat "$tmp/notified")'"
[[ $(sed -n 1p "$tmp/sent-seen") == none && $(sed -n 2p "$tmp/sent-seen") == *'"chase:a"'* &&
   $(sed -n 4p "$tmp/sent-seen") == *"$url/2:ready"* ]] || fail "one cycle: marks not saved per send: $(cat "$tmp/sent-seen")"
jq -e --arg u "$url" '[(("chase:a"), "\($u)/1:wake", "\($u)/1:woken-at", "\($u)/2:ready", "\($u)/3:stalled") as $k | has($k)] | all' \
  "$LEDGER_DIR/heartbeat-sent.json" >/dev/null || fail "one cycle: marks $(cat "$LEDGER_DIR/heartbeat-sent.json")"
rm -f "$tmp/notified"
# SIGKILL at the second send: the first send's mark is on disk, so the next
# cycle does not repeat it.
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
# Bad data in one task or inbox item skips only it, with bad-data:<id>.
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
# A batch call that fails whole is retried one PR per call.
healthy
pr 2 MERGED
touch "$tmp/batch-down"
rm -f "$tmp/graphql-calls"
beats "batch fails whole: each PR read alone" ""
rm "$tmp/batch-down"
closed "batch fails whole: each PR read alone" "b"
[[ $(grep -c . "$tmp/graphql-calls") == 3 ]] || fail "batch fails whole: calls '$(cat "$tmp/graphql-calls")'"
rm -f "$tmp/notified"
# A gone lead outside active, review and blocked is neither resumed nor sent its wake.
healthy
{ task f todo 5 5; } | board
workers a
pr 5 OPEN failed=test
beats "gone lead in todo: no wake, no alert" ""
sent "gone lead in todo: nothing sent" ""
resumed "gone lead in todo: not resumed" ""

# Failed calls are not empty data: nothing fires, even though every lead
# would read as gone.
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
# A Rex read that succeeds with no workers (rex-agents on another Rex server) is
# not every lead ending at once: when two or more of the leads it would resume
# are gone and they are over half of them, none is resumed and each gets a
# vanished:<task> alert. A PR that ended is still closed. Once Rex lists the
# leads again the alerts clear, and a lead gone alone is resumed.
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

# The handled line stays quiet while it persists; a new alert fires the whole set.
healthy
{ task a active 100 1; task b review 50 2; } | board
touch "$tmp/send-down" "$tmp/resume-down"
beats "handled" "" "silent:a"
workers a
beats "new alert beside a handled one" "ops: no-worker:b silent:a" "silent:a"
beats "both handled" "" "ops: no-worker:b silent:a"

# Without --once it never exits on an alert: it delivers each one once, as an
# inbox item for the chief and a bell (a pop-up here: no chief is live), and
# polls on. A handled alert that clears is delivered when it comes back: c's
# lead is gone (handled), back, then gone again.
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

# An alert that clears answers its item; when it comes back it is a new item.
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
# A failed ask is retried next cycle without a second bell, under the same key: the
# ledger dedupes by alert and occurrence.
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
# A bell that fails rings again next cycle, without a second item.
healthy
{ task a active 5 1; } | board
workers
touch "$tmp/resume-down" "$tmp/send-down"
beats "bell fails" "ops: no-worker:a"
rm "$tmp/send-down"
beats "bell retried" ""
bells "bell retried" "--notify me cos-x no chief is live: ops: no-worker:a; ledger inbox #10"
[[ $(grep -c . "$tmp/asked") == 1 ]] || fail "bell retried: asked '$(cat "$tmp/asked")'"
# An item someone else answered (the chief, once it acted) still clears its alert,
# so the alert is delivered again when it comes back.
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
# A task with no owner keeps its PR's other work: the human still hears a PR is ready.
healthy
{ task a active 5 1 | jq -c 'del(.fields.owner)'; } | board
workers
pr 1 OPEN review=APPROVED
beats "no owner, ready PR" "ops: owner:a"
notified "no owner, ready PR" "--notify me cos-x a: #1 PR 1 https://github.com/o/r/pull/1 is ready to merge (review APPROVED, checks green)"
resumed "no owner, ready PR: not resumed" ""
# A solo task (cos watch) is live while its conversation's Reason session is:
# its wake goes there. Gone, it cannot be reopened: the wake waits in the
# ledger for it and the human gets the line that reopens it, Claude or Codex.
healthy
solo s 1 claude-code:conv-s | board
workers
pr 1 OPEN failed=test
beats "solo, live: woken" ""
[[ $(head -1 "$tmp/notified") == "me/fix WAKE ci-failed · PR #1 @ 1111111" ]] || fail "solo live: notified '$(cat "$tmp/notified")'"
rm "$tmp/notified"
resumed "solo, live: not resumed by rex-agents" ""
beats "solo, same watch: woken once" ""
sent "solo, same watch: woken once" ""
# Another session takes the watch over (cos watch --take): it gets the
# outstanding work once, though the head, flags and threads did not change.
solo s 1 claude-code:conv-a | board
beats "solo, taken over: the new owner is woken" ""
[[ $(head -1 "$tmp/notified") == "me/a WAKE ci-failed · PR #1 @ 1111111" ]] || fail "solo takeover: notified '$(cat "$tmp/notified")'"
rm "$tmp/notified"
beats "solo, taken over: once" ""
sent "solo, taken over: once" ""
healthy
solo s 1 claude-code:conv-gone | board
workers
pr 1 OPEN failed=test
beats "solo, gone" ""
resumed "solo, gone: not resumed by rex-agents" ""
[[ $(head -1 "$tmp/asked") == "ask s WAKE ci-failed · PR #1 @ 1111111" ]] || fail "solo gone: asked '$(cat "$tmp/asked")'"
[[ $(tail -1 "$tmp/asked") =~ " --to fix --as heartbeat --json --key wake:s:"[0-9a-f]{12}$ ]] || fail "solo gone: asked '$(cat "$tmp/asked")'"
notified "solo, gone: the human gets the resume line" "--notify me cos-x s: fix is gone and its PR https://github.com/o/r/pull/1 waits on it. Reopen it with: cd /w && claude --resume conv-gone; it reads #10 with: LEDGER_DIR=$LEDGER_DIR ledger inbox --as fix"
beats "solo, still gone" "ops: no-worker:s"
healthy
solo s 1 codex:thread-9 | board
workers
beats "solo codex, gone" ""
[[ $(cat "$tmp/notified") == *"Reopen it with: cd /w && codex resume thread-9;"* ]] || fail "solo codex: '$(cat "$tmp/notified")'"
# Nothing to fix: the wake says the session ended while it watched, not that a pane was reopened.
[[ $(cat "$tmp/asked") == 'ask s cos-heartbeat: your session ended while it watched https://github.com/o/r/pull/1. Check your worktree and the PR (cos pr https://github.com/o/r/pull/1), then carry on; cos unwatch https://github.com/o/r/pull/1 stops the watch. --to fix --as heartbeat --json'* ]] || fail "solo codex: asked '$(cat "$tmp/asked")'"
rm "$tmp/notified"
# A watch taken over (cos watch --take) by a session that is gone too: the new
# owner gets its own wake and resume line, not the old owner's suppression.
solo s 1 claude-code:conv-new | board
rm -f "$tmp/asked" "$tmp/notified"
beats "solo, taken over while gone: the new owner's resume" ""
[[ $(tail -1 "$tmp/asked") =~ " --to fix --as heartbeat --json --key wake:s:"[0-9a-f]{12}$ ]] || fail "solo takeover gone: asked '$(cat "$tmp/asked" 2>/dev/null)'"
[[ $(cat "$tmp/notified") == *"claude --resume conv-new;"* ]] || fail "solo takeover gone: notified '$(cat "$tmp/notified" 2>/dev/null)'"
rm -f "$tmp/notified"
# A directory with spaces is quoted, so the resume line runs as pasted.
healthy
solo s 1 claude-code:conv-gone | jq -c '.fields.cwd = "/w x"' | board
workers
pr 1 OPEN failed=test
beats "solo, cwd with spaces" ""
[[ $(cat "$tmp/notified") == *"Reopen it with: cd '/w x' && claude --resume conv-gone;"* ]] || fail "solo cwd quoted: '$(cat "$tmp/notified")'"
rm -f "$tmp/notified"
healthy
solo s 1 claude-code:conv-s | board
pr 1 MERGED
rm -f "$tmp/set"
beats "solo, merged" ""
closed "solo, merged: no cos close" ""
[[ $(cat "$tmp/set") == "set s state=done" ]] || fail "solo merged: set '$(cat "$tmp/set" 2>/dev/null)'"
notified "solo, merged" "me/fix cos-heartbeat: https://github.com/o/r/pull/1 merged; its watch is closed. Carry on with what waited on it, if anything.
--notify me cos-x s merged: https://github.com/o/r/pull/1; closed s: https://github.com/o/r/pull/1 MERGED, state=done"
# Closed unmerged with its session gone: nothing to send to, the human hears.
healthy
solo s 1 claude-code:conv-gone | board
pr 1 CLOSED
rm -f "$tmp/set"
beats "solo, closed, gone" ""
[[ $(cat "$tmp/set") == "set s state=dropped" ]] || fail "solo closed gone: set '$(cat "$tmp/set" 2>/dev/null)'"
notified "solo, closed, gone: only the human" "--notify me cos-x s closed: https://github.com/o/r/pull/1; closed s: https://github.com/o/r/pull/1 CLOSED, state=dropped"
# A failed Reason read leaves the watch open, so the session hears next cycle.
healthy
solo s 1 claude-code:conv-s | board
pr 1 MERGED
rm -f "$tmp/set"
touch "$tmp/conv-who-down"
beats "solo, merged, Reason read fails" ""
rm "$tmp/conv-who-down"
[[ ! -e $tmp/set && ! -e $tmp/notified ]] || fail "solo merged read fails: set '$(cat "$tmp/set" 2>/dev/null)', notified '$(cat "$tmp/notified" 2>/dev/null)'"
beats "solo, merged, Reason back" ""
[[ $(cat "$tmp/set") == "set s state=done" ]] || fail "solo merged read back: set '$(cat "$tmp/set" 2>/dev/null)'"
[[ $(head -1 "$tmp/notified") == "me/fix cos-heartbeat: https://github.com/o/r/pull/1 merged;"* ]] || fail "solo merged read back: notified '$(cat "$tmp/notified")'"
rm -f "$tmp/notified"
# A failed Reason read for a solo task's conversation is not "gone".
healthy
solo s 1 claude-code:conv-s | board
workers
pr 1 OPEN failed=test
touch "$tmp/conv-who-down"
beats "solo, Reason read fails" ""
rm "$tmp/conv-who-down"
[[ ! -e $tmp/asked && ! -e $tmp/notified ]] || fail "solo read fails: asked '$(cat "$tmp/asked" 2>/dev/null)', notified '$(cat "$tmp/notified" 2>/dev/null)'"
# A chief that holds the ledger's chief.lock is live though its address is
# unknown: its mailbox is read, so a lead's item is not popped up, and the bell says so.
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
# A ready PR the human was told about is recorded for the chief too: a ledger
# say on its task, and a doorbell line when a chief is live (cos chief-address:
# its chief.lock held with the record's token, its session live on Reason).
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
# A PR held by after= whose hold clears and that merges before a ready notice
# is closed and listed on the board as merged, though no notice went out.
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
# --once --all: one cycle over every ledger with open work, every open PR in one
# GraphQL call per owner, each ledger under its own lease: a ledger whose lease
# another heartbeat holds is skipped, the rest act.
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
# w has no open task but an open inbox item: it gets its cycle too.
[[ $got == *"== w"* && $got == *"== x"* && $got == *"== y"* && $got != *"== z"* ]] || fail "once --all: ledgers '$got'"
# The launchd log has no timestamps of its own: each ledger's header carries the cycle's UTC time.
iso='[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z'
grep -qE "^== x $iso\$" <<<"$got" || fail "once --all: header has no time '$got'"
notified "once --all: each ledger acts" "--notify me x a: #1 PR 1 https://github.com/o/r/pull/1 is ready to merge (review APPROVED, checks green)
--notify me y b: #2 PR 2 https://github.com/o/r/pull/2 is ready to merge (review APPROVED, checks green)"
# A second run repeats nothing: what each ledger sent persists in its own heartbeat-sent.json.
( unset LEDGER_DIR; COS_STATE=$all "$root/bin/cos-heartbeat" --once --all >/dev/null 2>&1 ) || fail "once --all again: exited $?"
notified "once --all again: nothing repeated" ""
# y's lease is held by another heartbeat: y is skipped, x still acts.
rm "$all/x/heartbeat-sent.json" "$all/y/heartbeat-sent.json"
python3 -c 'import fcntl, sys, time
f = open(sys.argv[1], "a"); fcntl.flock(f, fcntl.LOCK_EX); print("held", flush=True); time.sleep(30)' "$all/y/heartbeat.lock" >"$tmp/held" &
holder=$!
for _ in {1..50}; do [[ -s $tmp/held ]] && break; sleep 0.1; done
( unset LEDGER_DIR; COS_STATE=$all "$root/bin/cos-heartbeat" --once --all >/dev/null 2>"$tmp/err" ) || fail "once --all, held: exited $?"
kill "$holder"; wait "$holder" 2>/dev/null || true
grep -qE "^cos-heartbeat: $iso $all/y: another heartbeat holds it; skipped\$" "$tmp/err" || fail "once --all, held: stderr '$(cat "$tmp/err")'"
notified "once --all, held: only x acts" "--notify me x a: #1 PR 1 https://github.com/o/r/pull/1 is ready to merge (review APPROVED, checks green)"
# With no chief live, a lead's message left for the chief pops up for the human
# once it has waited COS_HUMAN_WAIT_MIN; the heartbeat's own items do not.
healthy
{ item 3 open 10; jq -nc --arg at "$(ago 61)" '{n: 5, task: null, from: "lead-x", to: "driver",
  text: "lead-x: QUESTION: which base?", at: $at, status: "open"}';
  jq -nc --arg at "$(ago 61)" '{n: 6, task: "a", from: "heartbeat", to: "driver", text: "no-worker:a", at: $at, status: "open"}'; } | inbox
beats "lead's ask waits, no chief" ""
bells "lead's ask waits, no chief" "--notify me cos-x no chief is live: #5 from lead-x waits: lead-x: QUESTION: which base?"
beats "popped up once" ""
bells "popped up once" ""
# With a chief live, the same item is a Reason line to the chief, once, marked
# driver-wait like the pop-up; the human hears nothing. A live chief with no
# address (it holds chief.lock only) gets the human's pop-up instead.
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
# A ready notice's ledger say that fails is retried next cycle, once; the human
# is not told twice.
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
# A notice from before the chief's marks existed owes nothing: no say on upgrade.
rm -f "$tmp/said"
jq 'with_entries(select(.key | endswith(":ready-said") or endswith(":ready-told") | not))' \
  "$LEDGER_DIR/heartbeat-sent.json" >"$tmp/sent.next" && mv "$tmp/sent.next" "$LEDGER_DIR/heartbeat-sent.json"
beats "ready, marked before upgrade" ""
[[ ! -e $tmp/said ]] || fail "ready, upgrade: said '$(cat "$tmp/said")'"
# A PR alert stays open while its PR cannot be read; a lead alert does not wait on GitHub.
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
# A wake mark from before recipients were recorded counts as sent.
healthy
{ task b review 5 2; } | board
pr 2 OPEN failed=test
beats "woken" ""
rm "$tmp/notified"
jq 'with_entries(if .key | endswith(":wake") then .value |= sub("@.*$"; "") else . end)' \
  "$LEDGER_DIR/heartbeat-sent.json" >"$tmp/sent.next" && mv "$tmp/sent.next" "$LEDGER_DIR/heartbeat-sent.json"
beats "old bare wake mark: not woken again" ""
notified "old bare wake mark: not woken again" ""
# A due reminder (ledger remind) goes once to its task's live lead, marked remind:#<n>; one
# not yet due waits. A gone lead's due reminder rides its resume text. A failed send leaves
# the mark off, alerts, and retries.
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
# A solo session already given its resume line: a reminder that comes due later is
# left in its inbox, and the human hears, instead of waiting for the session to return.
healthy
solo s 1 claude-code:conv-gone | board
workers
pr 1 OPEN
beats "solo gone, resumed" ""
rm -f "$tmp/asked" "$tmp/notified"
solo s 1 claude-code:conv-gone | jq -c --arg d "$(due -1)" '.reminders = [{n: 11, due: $d, text: "rerun the e2e"}]' | board
beats "solo gone, reminder due after the resume" "ops: no-worker:s"
[[ $(cat "$tmp/asked" 2>/dev/null) == *"#11: rerun the e2e"*"--to fix --as heartbeat --json --key wake:s:"* ]] ||
  fail "solo reminder after resume: asked '$(cat "$tmp/asked" 2>/dev/null)'"
[[ $(cat "$tmp/notified" 2>/dev/null) == *"Reopen it with: cd /w && claude --resume conv-gone;"* ]] ||
  fail "solo reminder after resume: notified '$(cat "$tmp/notified" 2>/dev/null)'"
jq -e 'has("remind:#11")' "$LEDGER_DIR/heartbeat-sent.json" >/dev/null || fail "solo reminder after resume: not marked"
rm -f "$tmp/asked" "$tmp/notified"
beats "solo gone, reminder once" ""
[[ ! -s $tmp/asked ]] || fail "solo reminder once: asked '$(cat "$tmp/asked")'"
# Sessions on a PR's branch (who's repo and branch, this machine, not offline) get
# what a lead gets. A branch no ledger tracks is read by its tree URL in the
# cycle's GraphQL call, its open PR watched; each session there but a cos lead
# gets each WAKE once per key, logged in <state>/.sessions/wakes.jsonl. A session
# on another branch, repo or machine gets nothing.
swakes="$tmp/state/.sessions/wakes.jsonl"
# lines <label> <want>: the sends (one line per message, by its address) are exactly want.
lines() { split_bells; [[ $(grep -E '^(me|you)/|^--notify' "$tmp/notified" 2>/dev/null | cut -d' ' -f1-6) == "$2" ]] ||
  fail "$1: sent '$(cat "$tmp/notified" 2>/dev/null)', want '$2'"; rm -f "$tmp/notified"; }
healthy
echo '[{"address": "me/u", "name": "u", "machine": "m", "status": "idle", "since": 1, "repo": "o/r", "branch": "side"},
  {"address": "me/v", "name": "v", "machine": "m", "status": "idle", "since": 1, "repo": "o/r", "branch": "elsewhere"},
  {"address": "me/w", "name": "w", "machine": "m", "status": "idle", "since": 1, "repo": "o/q", "branch": "side"},
  {"address": "me/l", "name": "l", "machine": "m", "status": "idle", "since": 1, "repo": "o/r", "branch": "side", "doing": "cos l (active): l"},
  {"address": "you/u", "name": "u", "machine": "n", "status": "idle", "since": 1, "repo": "o/r", "branch": "side"},
  {"address": "me/off", "name": "off", "machine": "m", "status": "offline", "since": 1, "repo": "o/r", "branch": "side"}]' >"$tmp/who-more.json"
pr 5 OPEN head=side failed=test; cp "$tmp/pr-5" "$tmp/branch-side"
beats "untracked branch: its session woken" ""
lines "untracked branch: its session woken" "me/u WAKE ci-failed · PR #5"
jq -se 'length == 1 and (.[0] | .via == "session" and .to == "me/u" and .task == "o/r#5" and .pr == "https://github.com/o/r/pull/5")' \
  "$swakes" >/dev/null || fail "untracked branch: wake log '$(cat "$swakes")'"
beats "untracked branch: once per key" ""
lines "untracked branch: once per key" ""
pr 5 OPEN head=side failed=test threads=1; cp "$tmp/pr-5" "$tmp/branch-side"
beats "untracked branch: a new key wakes again" ""
lines "untracked branch: a new key wakes again" "me/u WAKE ci-failed+review-threads · PR #5"
jq -se 'length == 3 and .[1].kind == "outcome" and .[2].via == "session"' "$swakes" >/dev/null ||
  fail "untracked branch: wake log after a new key '$(cat "$swakes")'"
# A failed who read changes nothing: no send, no session mark, no alert, and an
# ended PR's close waits for a good read (the close ends the task, so nothing
# would tell its sessions later); the next good read does it all.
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
me/u WAKE ci-failed+review-threads · PR #5"
closed "who back" "b"
# Reason down for good never stalls a close: after 3 held cycles only the lead
# hears (by its conversation) and the close goes on.
healthy
pr 2 MERGED
touch "$tmp/who-down"
for i in 1 2 3; do beats "who down, held $i" ""; closed "who down, held $i" ""; done
beats "who down, held no longer" ""
closed "who down, held no longer" "b"
lines "who down, held no longer" "me/b-2 cos-heartbeat: b https://github.com/o/r/pull/2 merged; nothing"
rm "$tmp/who-down"
healthy
echo '[{"address": "me/u", "name": "u", "machine": "m", "status": "idle", "since": 1, "repo": "o/r", "branch": "side"}]' >"$tmp/who-more.json"
pr 5 OPEN head=side; cp "$tmp/pr-5" "$tmp/branch-side"
beats "untracked branch: watched again" ""
# The untracked PR merges: its session hears once, the human gets one pop-up. A
# failed send to the session keeps the watch, so it is told next cycle.
pr 5 MERGED head=side; rm "$tmp/branch-side"
touch "$tmp/ring-down"
beats "untracked PR merged, session send fails" ""
lines "untracked PR merged, session send fails" "--notify me cos o/r#5 merged: https://github.com/o/r/pull/5"
rm "$tmp/ring-down"
beats "untracked PR merged" ""
lines "untracked PR merged" "me/u cos-heartbeat: o/r#5 https://github.com/o/r/pull/5 merged; nothing"
beats "untracked PR merged: told once" ""
lines "untracked PR merged: told once" ""
jq -e 'keys | map(select(contains("pull/5"))) == []' "$tmp/state/.sessions/heartbeat-sent.json" >/dev/null ||
  fail "untracked PR merged: marks kept '$(cat "$tmp/state/.sessions/heartbeat-sent.json")'"
# The human merged it themselves moments ago: no pop-up; long ago, or someone else: one.
for m in me:3 me:30 other:3; do
  healthy
  echo '[{"address": "me/u", "name": "u", "machine": "m", "status": "idle", "since": 1, "repo": "o/r", "branch": "side"}]' >"$tmp/who-more.json"
  pr 5 OPEN head=side; cp "$tmp/pr-5" "$tmp/branch-side"
  beats "merged by $m: watched" ""
  pr 5 MERGED head=side merger=$m; rm "$tmp/branch-side"
  beats "merged by $m" ""
  want="me/u cos-heartbeat: o/r#5 https://github.com/o/r/pull/5 merged; nothing"
  [[ $m == me:3 ]] || want+=$'\n'"--notify me cos o/r#5 merged: https://github.com/o/r/pull/5"
  lines "merged by $m" "$want"
done

# A tracked task's branch: its lead gets one packet, not two; another session
# there (a reviewer, a session started by hand) gets its own, logged in the
# ledger's wakes.jsonl as via session; the chief's session none.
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
beats "branch sessions: lead once, reviewer once" ""
lines "branch sessions: lead once, reviewer once" "me/b-2 WAKE ci-failed · PR #2
me/r WAKE ci-failed · PR #2"
jq -se 'map(.via) == ["lead", "session"] and .[1].to == "me/r" and .[1].task == "b"' "$LEDGER_DIR/wakes.jsonl" >/dev/null ||
  fail "branch sessions: wake log '$(cat "$LEDGER_DIR/wakes.jsonl")'"
beats "branch sessions: once per key" ""
lines "branch sessions: once per key" ""
# Only the lead's own WAKE counts a ci round: the reviewer's packet neither counts
# one nor carries the round line.
[[ $(round_mark) == "1 1111111" ]] || fail "branch sessions: one ci round for two packets: mark '$(round_mark)'"
pr 2 OPEN head=feat-b sha=2222222bbbb failed=test
beats "branch sessions: the same check on a new head" ""
split_bells
[[ $(grep -c '^round 2: ' "$tmp/notified") == 1 && $(sed -n 2p "$tmp/notified") == "round 2: $again" ]] ||
  fail "branch sessions: round line for the lead only: notified '$(cat "$tmp/notified")'"
grep -q '^me/r WAKE ci-failed · PR #2 @ 2222222$' "$tmp/notified" || fail "branch sessions: reviewer woken: '$(cat "$tmp/notified")'"
rm "$tmp/notified"
[[ $(round_mark) == "2 2222222" ]] || fail "branch sessions: fan-out counts no round: mark '$(round_mark)'"
jq 'del(."ci-rounds:b")' "$LEDGER_DIR/heartbeat-sent.json" >"$tmp/sent.next" && mv "$tmp/sent.next" "$LEDGER_DIR/heartbeat-sent.json"
# A live lead whose conversation cannot be read: no session on its branch is
# woken, since its own might be one of them.
pr 2 OPEN head=feat-b failed=test threads=1
mv "$tmp/xdg/rex-agents/workers/$(hash claude-code:chief-1)/b.json" "$tmp/b.json"
beats "branch sessions: lead's conversation unknown" "ops: no-worker:b"
lines "branch sessions: lead's conversation unknown" "me/cos-x cos-heartbeat cos-x: ops: no-worker:b (ledger"
mv "$tmp/b.json" "$tmp/xdg/rex-agents/workers/$(hash claude-code:chief-1)/b.json"
beats "branch sessions: lead's conversation back" ""
lines "branch sessions: lead's conversation back" "me/b-2 WAKE ci-failed+review-threads · PR #2
me/r WAKE ci-failed+review-threads · PR #2"
# Merged: the lead and the reviewer hear once each, the human gets one pop-up,
# the chief its ring.
pr 2 MERGED head=feat-b
beats "branch sessions: merged" ""
lines "branch sessions: merged" "me/b-2 cos-heartbeat: b https://github.com/o/r/pull/2 merged; nothing
me/r cos-heartbeat: b https://github.com/o/r/pull/2 merged; nothing
me/cos-x cos-heartbeat cos-x: ended:b https://github.com/o/r/pull/2 merged
--notify me cos-x b merged: https://github.com/o/r/pull/2;"
beats "branch sessions: merged, told once" ""
lines "branch sessions: merged, told once" ""
# Its lead's pane gone, with the chief live: the sessions still on the branch
# hear and the lead closes (an unknown lead address once crashed the sort).
rm -f "$LEDGER_DIR/heartbeat-sent.json" "$tmp/closed"
workers a c
beats "branch sessions: merged, lead gone" ""
lines "branch sessions: merged, lead gone" "me/b-2 cos-heartbeat: b https://github.com/o/r/pull/2 merged; nothing
me/r cos-heartbeat: b https://github.com/o/r/pull/2 merged; nothing
me/cos-x cos-heartbeat cos-x: ended:b https://github.com/o/r/pull/2 merged
--notify me cos-x b merged: https://github.com/o/r/pull/2;"
closed "branch sessions: merged, lead gone" "b"
kill "$holder"; wait "$holder" 2>/dev/null || true
rm -f "$LEDGER_DIR/chief-address.json" "$tmp/held"
# A refused close: its lead hears the PR ended and, once, why the close is held.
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
# The human's one pop-up comes with the close that succeeds.
beats "close succeeds: the human told" ""
lines "close succeeds: the human told" "--notify me cos-x b closed: https://github.com/o/r/pull/2;"

# Lessons before merge: a lead woken on its PR with no lesson: line is asked once
# per head when the PR turns ready; never with a lesson, never unwoken.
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

# cos pace: --once --all skips a paced ledger, with one stderr line and no PR read, until
# last_full + every_s; a moved head (any ledger event, an ask included) or a due reminder
# with no remind:#<n> mark runs it at once. A full cycle records last_full and head; one
# that left an alert records no last_full, so the next run is full too. An expired or
# unreadable pace file is removed and the ledger runs; an unpaced ledger is untouched.
healthy
all=$tmp/paced
mkdir -p "$all/p" "$all/u"
for l in p u; do : >"$all/$l/events.jsonl"; done
task a active 5 1 | jq -s '{tasks: ., inbox: {}, head: 5}' >"$all/p/board.json"
task b review 5 2 | jq -s '{tasks: ., inbox: {}, head: 3}' >"$all/u/board.json"
workers a b
pr 1 OPEN; pr 2 OPEN
now=$(date +%s)
# pace_file <last_full> [until] [head]: p's pace, every 10m.
pace_file() { jq -nc --argjson l "$1" --argjson u "${2:-$((now + 3600))}" --argjson h "${3:-5}" \
  '{every_s: 600, until: $u, last_full: $l, head: $h}' >"$all/p/heartbeat-pace.json"; }
# beat_all <label>: one --once --all run over $all; its stderr in $tmp/err.
beat_all() { rm -f "$tmp/graphql-calls"
  ( unset LEDGER_DIR; COS_STATE=$all "$root/bin/cos-heartbeat" --once --all >/dev/null 2>"$tmp/err" ) || fail "$1: exited $?"; }
hhmm() { jq -nr --argjson t "$1" '$t | strflocaltime("%H:%M")'; }
# calls <label> <want>: the GraphQL calls' PR numbers, one line per call.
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
# With nothing open elsewhere, a paced ledger that is not due makes no gh call at all.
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
# A cycle that left an alert (here owner:a, no owner field) records no last_full: the next run is full too.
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
# An alert kept through a failed PR read (stalled:a, not in this cycle's findings) is not clean either.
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
# A last_full ahead of the clock (a clock stepped back) runs it.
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
# The board shows the pace first, read-only; an expired file is left for the heartbeat.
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

# An unknown option is a usage error, not a handled line for a loop that never ends.
status=0
"$root/bin/cos-heartbeat" --ensure 2>"$tmp/err" || status=$?
[[ $status == 2 && $(cat "$tmp/err") == "cos heartbeat: unknown option --ensure;"* ]] ||
  fail "unknown option: exited $status, '$(cat "$tmp/err")'"
echo "cos-heartbeat: ok"
