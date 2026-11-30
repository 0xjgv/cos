#!/usr/bin/env bash
set -euo pipefail
unset LEDGER_DIR LEDGER_AS
# A lead running this file directly must not reach its own Herdr core; `make test` sets the same.
unset COS_HC_NAME COS_HC_LAUNCH COS_HC_MACHINE HC_TERMINAL_ID HC_SESSION
export HC_SOCKET=/nonexistent/cos-test/hc.sock

root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/cos-close-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
pids=()  # background processes a failed run must not leave behind
trap 'kill -KILL "${pids[@]-}" 2>/dev/null || true; rm -rf "$tmp"' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

mkdir -p "$tmp/bin"
cat >"$tmp/bin/ledger" <<'SH'
#!/bin/sh
case "$1" in
  show) cat "$STUB/task.json" 2>/dev/null ||
    { echo '{"error": "unknown_task"}'; exit 1; } ;;
  set) shift; echo "ledger set $*" >>"$STUB/log" ;;
  *) exit 2 ;;
esac
SH
cat >"$tmp/bin/gh" <<'SH'
#!/bin/sh
if [ "$1 $2" = "auth token" ]; then
  [ "$3 $4" = "--user o" ] && [ -e "$STUB/owner-login" ] && echo owner-tok
  exit
fi
[ -e "$STUB/owner-only" ] && [ "${GH_TOKEN:-}" != owner-tok ] && exit 1
[ "$1 $2" = "pr view" ] && [ -e "$STUB/pr-state" ] && cat "$STUB/pr-state"
SH
cat >"$tmp/bin/rex-agents" <<'SH'
#!/bin/sh
if [ "$1 $2" = "status --all" ]; then
  [ -e "$STUB/status-down" ] && exit 1
  jq -Rn '{workers: [inputs | split(" ") | {name: .[0], owner: .[1]}]}' "$STUB/panes"; exit
fi
echo "rex-agents $*" >>"$STUB/log"
me=$(printf '%s' "${CODEX_THREAD_ID:+codex:$CODEX_THREAD_ID}${CLAUDE_CODE_SESSION_ID:+claude-code:$CLAUDE_CODE_SESSION_ID}" |
  shasum -a 256 | cut -c 1-16)
[ ! -e "$STUB/cleanup-down" ] || exit 1
[ -e "$STUB/pane-sticks" ] || { grep -v " $me\$" "$STUB/panes" >"$STUB/panes.new"; mv "$STUB/panes.new" "$STUB/panes"; }
exit 0
SH
cat >"$tmp/bin/wt-impl" <<'SH'
#!/bin/sh
echo "wt-impl $* in $PWD" >>"$STUB/log"
[ ! -e "$STUB/wt-down" ]
SH
chmod +x "$tmp/bin/"*
export PATH="$tmp/bin:$PATH" STUB="$tmp" XDG_STATE_HOME="$tmp/state"
hash() { printf '%s' "$1" | shasum -a 256 | cut -c 1-16; }
echo "lead-a $(hash claude-code:chief-1)" >"$tmp/panes"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
unset GIT_DIR GIT_WORK_TREE CLAUDE_CODE_SESSION_ID CODEX_THREAD_ID CLAUDECODE

repo="$tmp/my repo"
wt="$repo/.worktrees/feat a"
git init -q -b main "$repo"
git -C "$repo" -c user.name=t -c user.email=t@t commit -q --allow-empty -m init
git -C "$repo" worktree add -q -b feat-a "$wt"

task() {
  jq -n --arg s "$1" --arg wt "$wt" "{id: \"a\", state: \$s, lead: \"lead-a\",
    fields: {branch: \"feat-a\", worktree: \$wt, pr: \"https://github.com/o/r/pull/1\",
    owner: \"claude-code:chief-1\"}} | ${2:-.}" \
    >"$tmp/task.json"
}

refuses() {
  local got status=0
  rm -f "$tmp/log"
  got=$("$root/bin/cos-close" "${@:3}" a 2>&1 >/dev/null) || status=$?
  [[ $status -eq 1 ]] || fail "$1: exited $status"
  [[ $got == "$2" ]] || fail "$1: stderr '$got', want '$2'"
  [[ ! -e $tmp/log ]] || fail "$1: ran $(cat "$tmp/log")"
}
closes() {
  local got status=0
  rm -f "$tmp/log"
  got=$("$root/bin/cos-close" "${@:4}" a) || status=$?
  [[ $status -eq 0 ]] || fail "$1: exited $status"
  [[ $got == "$2" ]] || fail "$1: got '$got', want '$2'"
  [[ $(cat "$tmp/log") == "$3" ]] || fail "$1: ran '$(cat "$tmp/log")', want '$3'"
}

pr=https://github.com/o/r/pull/1
task review
echo OPEN >"$tmp/pr-state"
refuses "PR open" "cos-close: a: PR $pr is OPEN"
rm "$tmp/pr-state"
refuses "gh fails" "cos-close: a: gh pr view $pr failed"
echo MERGED >"$tmp/pr-state"
touch "$wt/notes.txt"
refuses "untracked file" "cos-close: a: worktree $wt has uncommitted changes"
rm "$wt/notes.txt"
task review 'del(.fields.worktree)'
refuses "no worktree field" "cos-close: a: needs fields pr, branch and worktree"
task done
refuses "done task" "cos-close: a: no open task"
task dropped
refuses "dropped task" "cos-close: a: no open task"
task review '.id = "7"'
refuses "another record" "cos-close: a: no open task"
rm "$tmp/task.json"
refuses "unknown task" "cos-close: a: no open task"
[[ $("$root/bin/cos-close" 2>&1 || true) == "cos-close: usage: cos close [--drop] <task>" ]] || fail "usage"

task review
touch "$tmp/cleanup-down"
rm -f "$tmp/log"
"$root/bin/cos-close" a 2>/dev/null && fail "cleanup fails: exited 0"
[[ $(cat "$tmp/log") == "rex-agents cleanup --name lead-a" ]] || fail "cleanup fails: ran '$(cat "$tmp/log")'"
rm "$tmp/cleanup-down"
touch "$tmp/wt-down"
rm -f "$tmp/log"
"$root/bin/cos-close" a 2>/dev/null && fail "wt-impl fails: exited 0"
grep -q '^ledger' "$tmp/log" && fail "wt-impl fails: reached the ledger"
rm "$tmp/wt-down"

closes "merged" "closed a: $pr MERGED, state=done" "rex-agents cleanup --name lead-a
wt-impl rm feat-a in $repo
ledger set a state=done"
echo CLOSED >"$tmp/pr-state"
closes "closed" "closed a: $pr CLOSED, state=dropped" "rex-agents cleanup --name lead-a
wt-impl rm feat-a in $repo
ledger set a state=dropped"
echo MERGED >"$tmp/pr-state"
task blocked
closes "blocked, merged" "closed a: $pr MERGED, state=done" "rex-agents cleanup --name lead-a
wt-impl rm feat-a in $repo
ledger set a state=done"
task review
mkdir -p "$wt/sub"
(cd "$wt/sub" && exec sleep 300) & inside=$!
(cd "$wt" && trap '' TERM && exec sleep 300) & stubborn=$!
(cd "$tmp" && exec sleep 300) & outside=$!
pids+=("$inside" "$stubborn" "$outside")
disown -a  # no "Terminated" job notices in the output
alive() { local s; s=$(ps -o stat= -p "$1") && [[ $s != Z* ]]; }
caller=$(cd "$wt/sub" && closes "processes" "closed a: $pr MERGED, state=done, stopped processes: 2" "rex-agents cleanup --name lead-a
wt-impl rm feat-a in $repo
ledger set a state=done" && echo survived)
[[ $caller == survived ]] || fail "processes: killed the shell running close"
! alive "$inside" || fail "processes: $inside in the worktree still runs"
! alive "$stubborn" || fail "processes: $stubborn ignoring TERM still runs"
alive "$outside" || fail "processes: $outside outside the worktree was killed"
kill "$outside"
touch "$tmp/owner-only"
task review
refuses "owner not logged in" "cos-close: a: gh pr view $pr failed"
GH_TOKEN=owner-tok closes "inherited token" "closed a: $pr MERGED, state=done" "rex-agents cleanup --name lead-a
wt-impl rm feat-a in $repo
ledger set a state=done"
touch "$tmp/owner-login"
closes "owner's token" "closed a: $pr MERGED, state=done" "rex-agents cleanup --name lead-a
wt-impl rm feat-a in $repo
ledger set a state=done"
rm "$tmp/owner-only" "$tmp/owner-login"
task review '.fields.worktree += " gone"'
closes "worktree gone" "closed a: $pr MERGED, state=done" "rex-agents cleanup --name lead-a
ledger set a state=done"
task review '.fields.owner = "codex:thread-1"'
echo "lead-a $(hash codex:thread-1)" >"$tmp/panes"
CLAUDE_CODE_SESSION_ID=heartbeat CLAUDECODE=1 closes "codex owner" "closed a: $pr MERGED, state=done" "rex-agents cleanup --name lead-a
wt-impl rm feat-a in $repo
ledger set a state=done"
[[ ! -s $tmp/panes ]] || fail "codex owner: pane left: $(cat "$tmp/panes")"
task review 'del(.fields.owner)'
refuses "no owner" "cos-close: a: no owner field; record the conversation that launched lead-a: ledger set a owner=claude-code:<id>"
task review '.fields.owner = "chief-1"'
refuses "bad owner" "cos-close: a: no owner field; record the conversation that launched lead-a: ledger set a owner=claude-code:<id>"
task review '.fields.owner = "claude-code:bad id"'
refuses "owner id with a space" "cos-close: a: no owner field; record the conversation that launched lead-a: ledger set a owner=claude-code:<id>"
task review
echo "lead-a $(hash claude-code:other)" >"$tmp/panes"
refuses "other owner's pane" "cos-close: a: a live worker lead-a belongs to another conversation ($(hash claude-code:other)), not claude-code:chief-1"
printf 'lead-a %s\nlead-a %s\n' "$(hash claude-code:chief-1)" "$(hash claude-code:chief-1)" >"$tmp/panes"
refuses "two panes of the owner" "cos-close: a: claude-code:chief-1 has more than one live worker named lead-a"
touch "$tmp/status-down"
refuses "status down" "cos-close: a: rex-agents status --all failed"
rm "$tmp/status-down"
echo "lead-a $(hash claude-code:chief-1)" >"$tmp/panes"
touch "$tmp/pane-sticks"
rm -f "$tmp/log"
err=$("$root/bin/cos-close" a 2>&1 >/dev/null) && fail "pane sticks: exited 0"
[[ $err == "cos-close: a: worker lead-a is still open after cleanup; its worktree stays" ]] || fail "pane sticks: '$err'"
[[ $(cat "$tmp/log") == "rex-agents cleanup --name lead-a" ]] || fail "pane sticks: ran '$(cat "$tmp/log")'"
rm "$tmp/pane-sticks"

refuses "drop with recorded PR" "cos-close: a: has recorded PR $pr; close it on GitHub and run cos close a" --drop
task active 'del(.fields.pr)'
refuses "normal close needs PR" "cos-close: a: needs fields pr, branch and worktree"
touch "$wt/notes.txt"
refuses "drop with changes" "cos-close: a: worktree $wt has uncommitted changes" --drop
rm "$wt/notes.txt"
task active 'del(.fields.pr) | .fields.branch = "other-branch"'
refuses "drop with mismatched branch" "cos-close: a: $wt is not the linked worktree for other-branch" --drop
task active 'del(.fields.pr)'
closes "drop before opening a PR" "closed a: no PR, state=dropped" "rex-agents cleanup --name lead-a
wt-impl rm feat-a in $repo
ledger set a --if pr= --if branch=feat-a --if worktree=$wt state=dropped" --drop
echo "cos-close: ok"
