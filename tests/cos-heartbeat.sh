#!/usr/bin/env bash
# Covers: what cos-heartbeat handles without waking the chief and the alert it
# raises when that fails (resuming a gone lead, chasing a silent one, closing a
# task whose PR ended, re-sending a stalled PR's events or telling the human it
# waits on review, telling the human once per head sha that a PR is ready to
# merge, held behind the task named in its after field), sending no routine
# PR events (the lead watches its own PR), the reminder it
# sends the human for a stale inbox item, staying silent while healthy and when
# a ledger, Rex or gh call fails, the handled-line skip, the loop exiting
# on its first alert, and the --board lines.
set -euo pipefail

root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/cos-heartbeat-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
trap 'rm -rf "$tmp"' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

# Stubs serve fixtures from $tmp: board.json, inbox.json, workers.json and
# pr-<number> (the PR's GraphQL answer). A missing fixture makes that call fail.
mkdir -p "$tmp/bin"
cat >"$tmp/bin/ledger" <<'SH'
#!/bin/sh
case "$1" in
  board)
    case " $* " in
      *' --all '*) cat "$STUB/board.json" ;;
      *) jq '.tasks |= map(select(.state != "done" and .state != "dropped"))' "$STUB/board.json" ;;
    esac ;;
  inbox) cat "$STUB/inbox.json" ;;
  *) exit 2 ;;
esac
SH
# workers.json lists the worker panes, each launched by the chief session
# named in its owner field ($CLAUDE_CODE_SESSION_ID by default). rex serves
# them as one session's pane labels, beside a session that closes mid-read,
# then promotes workers.json.1, .2 for the next reads. rex-agents resume logs
# the lead to $tmp/resumed; resume-down makes it fail.
cat >"$tmp/bin/rex" <<'SH'
#!/bin/sh
[ "$1" = --autostart=false ] && shift
case "$1 $2" in
  "ls --json") [ -e "$STUB/workers.json" ] &&
    echo '{"sessions": [{"session_id": "s0", "label": "x"}, {"session_id": "s1", "label": "cos-x"}]}' ;;
  "block ls")
    [ "$4" = s0 ] && { echo 'Error: session target "s0" not found' >&2; exit 3; }
    [ "$4" = s1 ] && jq -e '{blocks: ([{label: "shell"}] + [.workers[]
      | {label: "rex-agents:\(.owner // env.CLAUDE_CODE_SESSION_ID):\(.name)", block_id: .block}])}' "$STUB/workers.json" ||
      exit 1
    [ -e "$STUB/workers.json.1" ] && mv "$STUB/workers.json.1" "$STUB/workers.json"
    [ -e "$STUB/workers.json.2" ] && mv "$STUB/workers.json.2" "$STUB/workers.json.1"
    exit 0 ;;
  *) exit 1 ;;
esac
SH
cat >"$tmp/bin/rex-agents" <<'SH'
#!/bin/sh
if [ "$1 $2" = "resume --name" ] && [ "$4" = --task ] && [ -n "$5" ]; then
  [ -e "$STUB/resume-down" ] && exit 1
  echo "$3" >>"$STUB/resumed"; exit 0
fi
exit 1
SH
# gh serves pr-<number>. With $tmp/token-<owner>, gh auth token --user <owner>
# prints it and that owner's PRs read only with it as GH_TOKEN.
cat >"$tmp/bin/gh" <<'SH'
#!/bin/sh
if [ "$1 $2 $3" = "auth token --user" ]; then cat "$STUB/token-$4" 2>/dev/null; exit; fi
for a; do case $a in number=*) n=${a#number=} ;; owner=*) o=${a#owner=} ;; esac; done
[ ! -e "$STUB/token-$o" ] || [ "${GH_TOKEN-}" = "$(cat "$STUB/token-$o")" ] || exit 1
[ "$1 $2" = "api graphql" ] && cat "$STUB/pr-$n"
SH
# reason-network logs each send to $tmp/notified; reason-down makes it fail,
# send-down only its sends. Each lead has a session on this machine, b an
# offline one and a newer live one.
cat >"$tmp/bin/reason-network" <<'SH'
#!/bin/sh
[ -e "$STUB/reason-down" ] && exit 1
case "$1" in
  who) echo '{"sessions": [{"is_me": false, "address": "you/x", "name": "a", "machine": "n", "status": "idle", "since": 9},
    {"is_me": true, "address": "me/cos-x", "name": "cos-x", "machine": "m", "status": "busy", "since": 1},
    {"is_me": false, "address": "me/a", "name": "a", "machine": "m", "status": "idle", "since": 1},
    {"is_me": false, "address": "me/b", "name": "b", "machine": "m", "status": "offline", "since": 1},
    {"is_me": false, "address": "me/b-2", "name": "b-2", "machine": "m", "status": "live", "since": 2},
    {"is_me": false, "address": "me/c", "name": "c", "machine": "m", "status": "idle", "since": 1},
    {"is_me": false, "address": "me/c-2", "name": "c-2", "machine": "m", "status": "idle", "since": 5}]}' ;;
  send)
    [ -e "$STUB/send-down" ] && exit 1
    shift; echo "$*" >>"$STUB/notified"
    if [ -e "$STUB/on-send.jq" ]; then
      jq -f "$STUB/on-send.jq" "$STUB/board.json" >"$STUB/board.next"
      mv "$STUB/board.next" "$STUB/board.json"
    fi ;;
  *) exit 2 ;;
esac
SH
# `cos close` logs the task to $tmp/closed; close-down makes it refuse.
cat >"$tmp/bin/cos" <<'SH'
#!/bin/sh
[ "$1" = close ] || exit 2
[ -e "$STUB/close-down" ] && { echo "cos-close: $2: refused" >&2; exit 1; }
echo "$2" >>"$STUB/closed"; echo "closed $2: stub"
SH
chmod +x "$tmp/bin/"*
export PATH="$tmp/bin:$PATH" STUB="$tmp" COS_HEARTBEAT_INTERVAL=0
export REASON_NETWORK="$tmp/bin/reason-network" LEDGER_DIR="$tmp/state/cos-x"
export CLAUDE_CODE_SESSION_ID=chief-1
unset COS_SILENT_MIN COS_HUMAN_WAIT_MIN COS_STALLED_MIN

# ago <minutes>: an ISO timestamp that many minutes back.
ago() { jq -nr "now - $1 * 60 | todate"; }
# task <id> <state> <minutes since update> [pr number]: on branch feat-<id>.
task() {
  jq -nc --arg id "$1" --arg s "$2" --arg u "$(ago "$3")" --arg pr "${4-}" \
    '{id: $id, title: $id, state: $s, lead: $id, created: $u, updated: $u, asks: 0,
      fields: ({branch: "feat-\($id)"} + if $pr == "" then {} else {pr: "https://github.com/o/r/pull/\($pr)"} end)}'
}
board() { jq -s '{tasks: ., inbox: {}, head: 1}' >"$tmp/board.json"; }
# workers <name>[@<owner>]...: the live worker panes.
workers() { jq -n --args '{workers: [$ARGS.positional[] | split("@") as [$n, $o] | {name: $n, block: "b"} + if $o then {owner: $o} else {} end]}' "$@" >"$tmp/workers.json"; }
# pr <number> <state> [key=value...]: the PR's GraphQL answer. Keys: sha,
# mergeable, review, ci (the check rollup), failed (a failed check), threads
# (unresolved count), quiet (minutes since its last GitHub activity). Defaults:
# an open, mergeable, green PR titled "PR <number>" awaiting review, active 5
# minutes ago.
pr() {
  local n=$1 s=$2; shift 2
  jq -n --arg s "$s" '($ARGS.positional | map(split("=") | {(.[0]): .[1]}) | add // {}) as $o
    | {data: {repository: {pullRequest: {state: $s, number: ($n | tonumber), title: "PR \($n)",
        headRefOid: ($o.sha // "1111111aaaa"),
        updatedAt: (now - ($o.quiet // "5" | tonumber) * 60 | todate),
        mergeable: ($o.mergeable // "MERGEABLE"), reviewDecision: (if $o.review == "null" then null else $o.review // "REVIEW_REQUIRED" end),
        reviewThreads: {nodes: ([range($o.threads // "0" | tonumber) | {isResolved: false}] + [{isResolved: true}])},
        commits: {nodes: [{commit: {statusCheckRollup: {
          state: ($o.ci // if $o.failed then "FAILURE" else "SUCCESS" end),
          contexts: {nodes: ([{name: "lint", conclusion: "SUCCESS"}]
            + if $o.failed then [{name: $o.failed, conclusion: "FAILURE"}] else [] end)}}}}]}}}}}' \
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
  rm -f "$tmp/notified" "$tmp/send-down" "$LEDGER_DIR/heartbeat-sent.json"
  rm -f "$tmp/resumed" "$tmp/resume-down" "$tmp/closed" "$tmp/close-down"
  rm -f "$tmp/on-send.jq"
}
# log <file> <label> <want>: the stub log holds exactly want; then clear it.
log() { [[ $(cat "$tmp/$1" 2>/dev/null) == "$3" ]] || fail "$2: $1 '$(cat "$tmp/$1" 2>/dev/null)', want '$3'"; rm -f "$tmp/$1"; }
notified() { log notified "$@"; }
sent() { log notified "$@"; }
resumed() { log resumed "$@"; }
closed() { log closed "$@"; }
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
# A lead's pane counts whichever chief session launched it, so a restarted
# chief does not resume a live lead.
healthy
workers a@chief-0 b@chief-0 c other
beats "leads of another chief session: live, not resumed" ""
resumed "leads of another chief session: live, not resumed" ""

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

# A task whose PR ended is closed by cos-close and the human told in one line;
# the chief wakes only when cos-close refuses.
healthy
pr 2 MERGED
beats "PR merged: closed" ""
closed "PR merged: closed" "b"
notified "PR merged: closed" "--notify me cos-x closed b: stub"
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

# An open PR that is not ready and has had no GitHub activity for
# COS_STALLED_MIN: the lead's open events are re-sent once, else the human is
# told once it waits on review. The chief wakes only when that send fails.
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
pr 2 OPEN failed=test
beats "event: the lead's watcher has it" ""
sent "event: the lead's watcher has it" ""
pr 2 OPEN quiet=121 failed=test
beats "lead sat on the event: sent" ""
sent "lead sat on the event: sent" "me/b-2 PR https://github.com/o/r/pull/2 at 1111111: failed checks: test"
beats "sent once per sha" ""
sent "sent once per sha" ""
pr 2 OPEN quiet=121 review=APPROVED
beats "a ready PR is not stalled" ""
ready="--notify me cos-x b: #2 PR 2 https://github.com/o/r/pull/2 is ready to merge (review APPROVED, checks green)"
notified "a ready PR is not stalled" "$ready"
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
notified "reminded ask rides the next line" "--notify me cos-x #3 waits on you: Merge?"
rm "$tmp/close-down"
pr 2 OPEN
touch "$tmp/reason-down"
beats "no reminder possible: wake the chief" "decision: human-wait:#3"
rm "$tmp/reason-down"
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
pr 1 OPEN review=CHANGES_REQUESTED
beats "changes requested is not ready" ""
rm -f "$tmp/notified" "$LEDGER_DIR/heartbeat-sent.json"
pr 1 OPEN review=APPROVED ci=PENDING
beats "approved, checks pending" ""
pr 1 OPEN review=APPROVED threads=1
beats "approved, thread open" ""
sent "approved, thread open" ""
# The lead watches its own PR: no routine event reaches it from here. A PR
# quiet for COS_STALLED_MIN gets one message per sha naming everything open.
healthy
for event in failed=test mergeable=CONFLICTING review=CHANGES_REQUESTED threads=2; do
  pr 2 OPEN "$event"
  beats "no routine event: $event" ""
  sent "no routine event: $event" ""
done
pr 2 OPEN failed=test mergeable=CONFLICTING review=CHANGES_REQUESTED threads=2 sha=4444444dddd quiet=121
beats "quiet: one message names all" ""
all="me/b-2 PR https://github.com/o/r/pull/2 at 4444444: failed checks: test; conflicts with its base: merge the base branch in; a review requested changes"
sent "quiet: one message names all" "$all; 2 unresolved review threads"
pr 2 OPEN failed=test mergeable=CONFLICTING review=CHANGES_REQUESTED threads=3 sha=4444444dddd quiet=121
beats "quiet, same sha: sent once" ""
sent "quiet, same sha: sent once" ""
pr 2 OPEN sha=6666666ffff threads=1 ci=PENDING quiet=121
beats "checks never settle: stalled sends" ""
sent "checks never settle: stalled sends" "me/b-2 PR https://github.com/o/r/pull/2 at 6666666: 1 unresolved review threads"
pr 2 OPEN sha=7777777aaaa ci=PENDING quiet=121
beats "checks never settle, nothing open: human told" ""
notified "checks never settle, nothing open: human told" "--notify me cos-x PR https://github.com/o/r/pull/2 has had no GitHub activity for 120 minutes: checks PENDING, review REVIEW_REQUIRED"
healthy
workers b c other
pr 1 OPEN failed=test quiet=121
beats "check failed, lead gone: its resume covers it" ""
sent "check failed, lead gone: its resume covers it" ""
resumed "check failed, lead gone: its resume covers it" "a"
# c's session is c, not the newer c-2 (another lead's name).
{ task c review 5 6; } | board
workers c
pr 6 OPEN failed=test quiet=121
beats "lead named like another" ""
sent "lead named like another" "me/c PR https://github.com/o/r/pull/6 at 1111111: failed checks: test"
healthy
pr 1 OPEN failed=test quiet=121
touch "$tmp/send-down"
beats "send fails: wake the chief" "ops: no-worker:a"
{ task a done 5 1; task f review 5 5; } | board
workers f
pr 5 OPEN failed=test quiet=121
rm "$tmp/send-down"
beats "lead with no session: wake the chief" "ops: no-worker:f"

# --board prints one line per open task with its next action, and sends and
# marks nothing.
board_is() {
  local got status=0
  got=$("$root/bin/cos-heartbeat" --board) || status=$?
  [[ $status -eq 0 ]] || fail "$1: exited $status"
  [[ $got == "$2" ]] || fail "$1: got '$got', want '$2'"
  [[ ! -e $tmp/notified && ! -e $LEDGER_DIR/heartbeat-sent.json ]] || fail "$1: sent or marked"
}
url=https://github.com/o/r/pull
healthy
board_is "board, healthy" "a feat-a active [#1 PR 1]($url/1) ci=SUCCESS review=REVIEW_REQUIRED threads=0 worker=live (rex pane) next: waiting on review
b feat-b review [#2 PR 2]($url/2) ci=SUCCESS review=REVIEW_REQUIRED threads=0 worker=live (rex pane) next: waiting on review
c feat-c blocked no PR worker=live (rex pane) next: lead working"
# Read from a plain shell: another chief's leads read live, a lead with no
# pane gone, and a PR whose owner has a logged-in gh account reads with its token.
echo tok-o >"$tmp/token-o"
workers a@chief-0 other
( unset CLAUDE_CODE_SESSION_ID
  board_is "board, plain shell" "a feat-a active [#1 PR 1]($url/1) ci=SUCCESS review=REVIEW_REQUIRED threads=0 worker=live (rex pane) next: waiting on review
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
board_is "board, next actions" "a feat-a active [#1 PR 1]($url/1) ci=SUCCESS review=APPROVED threads=2 worker=live (rex pane) next: lead fixing
b feat-b review [#2 PR 2]($url/2) ci=PENDING review=REVIEW_REQUIRED threads=0 worker=live (rex pane) next: CI running
f feat-f review [#5 PR 5]($url/5) ci=FAILURE review=APPROVED threads=0 worker=live (rex pane) next: lead fixing
g feat-g review [#6 PR 6]($url/6) ci=SUCCESS review=NONE threads=0 worker=live (rex pane) next: human merges
h feat-h review [#7 PR 7]($url/7) ci=SUCCESS review=REVIEW_REQUIRED threads=0 worker=live (rex pane) next: close
i feat-i active $url/8 (gh read failed) worker=gone (no rex pane) next: resume
j feat-j review [#9 PR 9]($url/9) ci=SUCCESS review=APPROVED threads=0 worker=live (rex pane) next: human merges after g"
rm "$tmp/board.json"
"$root/bin/cos-heartbeat" --board >/dev/null 2>&1 && fail "board, failed ledger: exited 0"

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
board_is "board, waiting" "a feat-a blocked [#1 PR 1]($url/1) ci=SUCCESS review=APPROVED threads=0 worker=live (rex pane) next: waiting on b
b feat-b active [#2 PR 2]($url/2) ci=SUCCESS review=REVIEW_REQUIRED threads=0 worker=live (rex pane) next: waiting on review"

# Completion wakes once, without changing the owner's state. Progress notes
# do not cause redelivery; a missing acknowledgement eventually reaches chief.
release='me/a cos-heartbeat: dependency b is done. Recheck your current wait and its evidence. If still waiting on b, run ledger set "$LEDGER_AS" state=active wait_for=, then check your worktree/PR and re-arm pr-watch.'
waiting
jq '.tasks[1].state = "done"' "$tmp/board.json" >"$tmp/board.next"
mv "$tmp/board.next" "$tmp/board.json"
touch "$tmp/send-down"
beats "release: failed delivery retries" "ops: no-worker:a"
sent "release: failed delivery" ""
rm "$tmp/send-down"
beats "release: delivered once" ""
sent "release: delivered" "$release"
# The awakened lead may record a note before clearing its wait.
jq '.tasks[0].updated = (now | todate)' "$tmp/board.json" >"$tmp/board.next"
mv "$tmp/board.next" "$tmp/board.json"
beats "release: do not redeliver" ""
sent "release: do not redeliver" ""
beats "release: second acknowledgement wait" ""
beats "release: missing acknowledgement" "ops: dependency:a"
sent "release: no repeated wake while waiting for acknowledgement" ""
jq -e '.tasks[0] | .state == "blocked" and .fields.wait_for == "b"' "$tmp/board.json" >/dev/null || fail "heartbeat changed owners state"
# The owner verifies the result and clears its own wait.
jq '.tasks[0] |= (.state = "active" | del(.fields.wait_for) | .updated = (now | todate))' "$tmp/board.json" >"$tmp/board.next"
mv "$tmp/board.next" "$tmp/board.json"
beats "release: next cycle stays quiet" ""
sent "release: no duplicate stall message" ""

# Empty-string acknowledgements must keep the PR column in both consumers.
healthy
task a active 5 1 | jq -c '.fields.wait_for = ""' | board
board_is "board, empty wait" "a feat-a active [#1 PR 1]($url/1) ci=SUCCESS review=REVIEW_REQUIRED threads=0 worker=live (rex pane) next: waiting on review"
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
jq -e '.tasks[0].state == "blocked"' "$tmp/board.json" >/dev/null || fail "resume changed owners state"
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

# Delivery may wake the owner before the heartbeat returns. A new dependency
# recorded by that owner must survive the old dependency's release.
waiting
jq '.tasks[1].state = "done"' "$tmp/board.json" >"$tmp/board.next"
mv "$tmp/board.next" "$tmp/board.json"
printf '%s\n' '.tasks[0].fields.wait_for = "new-fix"' >"$tmp/on-send.jq"
beats "release: owner records a new wait" ""
jq -e '.tasks[0] | .state == "blocked" and .fields.wait_for == "new-fix"' "$tmp/board.json" >/dev/null || fail "release overwrote the owners new wait"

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
echo '{"error": "Rex unavailable"}' >"$tmp/workers.json"
beats "Rex without worker panes stays silent" ""
rm "$tmp/workers.json"
beats "failed Rex read stays silent" ""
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

# Without --once it polls until an alert appears. A handled alert that clears
# fires again when it comes back: c's lead is gone, back, then gone again.
healthy
touch "$tmp/resume-down"
workers a b
cp "$tmp/workers.json" "$tmp/gone"
workers a b c
mv "$tmp/workers.json" "$tmp/workers.json.1"
cp "$tmp/gone" "$tmp/workers.json.2"
mv "$tmp/gone" "$tmp/workers.json"
"$root/bin/cos-heartbeat" "no-worker:c" >"$tmp/out" &
pid=$!
for _ in {1..50}; do kill -0 "$pid" 2>/dev/null || break; sleep 0.1; done
if kill "$pid" 2>/dev/null; then fail "loop: still polling after 5s"; fi
got=$(cat "$tmp/out")
[[ $got == "ops: no-worker:c" ]] || fail "loop: got '$got'"
[[ ! -e $tmp/workers.json.1 ]] || fail "loop: fired before the alert cleared and came back"
echo "cos-heartbeat: ok"
