#!/usr/bin/env bash
set -euo pipefail
unset LEDGER_DIR LEDGER_AS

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
[ "$1 $2" = "api graphql" ] && [ -e "$STUB/pr-state" ] &&
  jq -nc --arg s "$(cat "$STUB/pr-state")" '{data: {p0: {pullRequest: {state: $s, headRefOid: "a1"}}}}'
SH
cat >"$tmp/bin/rex-agents" <<'SH'
#!/bin/sh
if [ "$1 $2" = "status --all" ]; then
  [ -e "$STUB/status-down" ] && exit 1
  jq -Rn '{workers: [inputs | split(" ") | {name: .[0], owner: .[1]}]}' "$STUB/panes"; exit
fi
echo "rex-agents $*" >>"$STUB/log"
me=$(printf '%s' "${CODEX_THREAD_ID:+codex:$CODEX_THREAD_ID}${CLAUDE_CODE_SESSION_ID:+claude-code:$CLAUDE_CODE_SESSION_ID}${ANTIGRAVITY_CONVERSATION_ID:+antigravity:$ANTIGRAVITY_CONVERSATION_ID}" |
  shasum -a 256 | cut -c 1-16)
[ ! -e "$STUB/cleanup-down" ] || exit 1
[ -e "$STUB/pane-sticks" ] || { grep -v " $me\$" "$STUB/panes" >"$STUB/panes.new"; mv "$STUB/panes.new" "$STUB/panes"; }
# The pane closes, and the lead in it dies.
[ ! -e "$STUB/pane-pid" ] || { kill -KILL "$(cat "$STUB/pane-pid")"; rm "$STUB/pane-pid"; }
exit 0
SH
cat >"$tmp/bin/lead-stub" <<'SH'
#!/bin/sh
# A lead's tree: a child outside the lead's folder, which waits on a grandchild; each writes its pid.
sh -c 'cd "$STUB"; echo $$ >"$STUB/child.new"; mv "$STUB/child.new" "$STUB/child"; sleep 300 & echo $! >"$STUB/grandchild.new"
  mv "$STUB/grandchild.new" "$STUB/grandchild"; wait' &
wait
SH
cat >"$tmp/bin/wt-impl" <<'SH'
#!/bin/sh
echo "wt-impl $* in $PWD" >>"$STUB/log"
[ ! -e "$STUB/wt-down" ]
SH
cat >"$tmp/bin/ps" <<'SH'
#!/bin/sh
# The real ps, but for a full listing: it fails while $STUB/ps-down exists, and while $STUB/ps-reused names a pid,
# each after the first shows that pid with another start.
PATH=${PATH#"$STUB/bin:"}
case " $* " in *" -A "*lstart=*) ;; *) exec ps "$@" ;; esac
[ ! -e "$STUB/ps-down" ] || exit 1
pid=$(cat "$STUB/ps-reused" 2>/dev/null) || exec ps "$@"
[ -e "$STUB/ps-listed" ] || { touch "$STUB/ps-listed"; exec ps "$@"; }
ps "$@" | awk -v p="$pid" '$1 != p'
printf '%s 1 S Thu Jan  1 00:00:00 1970 sleep 300\n' "$pid"
SH
chmod +x "$tmp/bin/"*
export PATH="$tmp/bin:$PATH" STUB="$tmp" XDG_STATE_HOME="$tmp/state" HOME="$tmp/home"
unset CLAUDE_CONFIG_DIR COS_LEAD_CONFIG  # Claude Code's registries, <config>/sessions/<pid>.json, are the test's own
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
  got=$("$root/bin/close.py" a 2>&1 >/dev/null) || status=$?
  [[ $status -eq 1 ]] || fail "$1: exited $status"
  [[ $got == "$2" ]] || fail "$1: stderr '$got', want '$2'"
  [[ ! -e $tmp/log ]] || fail "$1: ran $(cat "$tmp/log")"
}
closes() {
  local got status=0
  rm -f "$tmp/log"
  got=$("$root/bin/close.py" a) || status=$?
  [[ $status -eq 0 ]] || fail "$1: exited $status"
  [[ $got == "$2" ]] || fail "$1: got '$got', want '$2'"
  [[ $(cat "$tmp/log") == "$3" ]] || fail "$1: ran '$(cat "$tmp/log")', want '$3'"
}

pr=https://github.com/o/r/pull/1
task review
echo OPEN >"$tmp/pr-state"
refuses "PR open" "cos-close: a: PR $pr is OPEN"
rm "$tmp/pr-state"
refuses "gh fails" "cos-close: a: change: no read of $pr"
echo MERGED >"$tmp/pr-state"
# A compare key is no PR, though its branch spells PR 1's URL, which reads merged.
compare="https://github.com/o/r/compare/main...x/github.com/o/r/pull/1#cos-x/a"
task review ".fields.pr = \"$compare\""
refuses "compare key" "cos-close: a: change: $compare is a compare key; nothing reads one yet"
task review
touch "$wt/notes.txt"
refuses "untracked file" "cos-close: a: worktree $wt has uncommitted changes, the human's to keep or drop: ledger ask - \"<question naming a>\" --to human --option \"<your pick, keep or drop>: <desc>\" --option \"<the other>: <desc>\""
rm "$wt/notes.txt"
task review 'del(.fields.worktree)'
refuses "no worktree field" "cos-close: a: needs fields pr, branch and worktree"
task review '.id = "7"'
refuses "another record" "cos-close: a: no such task"
rm "$tmp/task.json"
refuses "unknown task" "cos-close: a: no such task"
[[ $("$root/bin/close.py" 2>&1 || true) == "cos-close: usage: cos close <task>" ]] || fail "usage"

task review
touch "$tmp/cleanup-down"
rm -f "$tmp/log"
"$root/bin/close.py" a 2>/dev/null && fail "cleanup fails: exited 0"
[[ $(cat "$tmp/log") == "rex-agents cleanup --name lead-a" ]] || fail "cleanup fails: ran '$(cat "$tmp/log")'"
rm "$tmp/cleanup-down"
touch "$tmp/wt-down"
rm -f "$tmp/log"
"$root/bin/close.py" a 2>/dev/null && fail "wt-impl fails: exited 0"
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
sid=s$$  # this run's session ids: cos close matches a scratchpad on every process of the machine
# Claude Code's registry entry for the process $1: its session $2, cwd $3 and startedAt $4 (ms, now by default).
registry() {
  mkdir -p "$HOME/.claude/sessions"
  jq -n --argjson pid "$1" --arg s "$2" --arg cwd "$3" --argjson at "${4:-$(date +%s)000}" \
    '{pid: $pid, sessionId: $s, cwd: $cwd, startedAt: $at}' >"$HOME/.claude/sessions/$1.json"
}
# A lead running in $3 (default $tmp), with a child and a grandchild outside it, whose registry entry names the
# session $1 and the cwd $2.
start_lead() {
  local n=0
  rm -f "$tmp/child" "$tmp/grandchild"
  (cd "${3:-$tmp}" && exec lead-stub) </dev/null >/dev/null 2>&1 & lead=$!
  pids+=("$lead")
  until [[ -s $tmp/child && -s $tmp/grandchild ]]; do
    ((n++ < 100)) || fail "lead-stub $lead started no child and grandchild"
    sleep 0.05
  done
  child=$(cat "$tmp/child") grandchild=$(cat "$tmp/grandchild")
  pids+=("$child" "$grandchild")
  disown -a
  registry "$lead" "$1" "$2"
}
task review ".fields.lead_conversation = \"claude-code:$sid-1\""
start_lead "$sid-1" "$wt" "$wt"
echo "$lead" >"$tmp/pane-pid"
closes "lead's tree" "closed a: $pr MERGED, state=done, stopped processes: 2" "rex-agents cleanup --name lead-a
wt-impl rm feat-a in $repo
ledger set a state=done"
! alive "$child" || fail "lead's tree: its child $child, orphaned when its pane closed, still runs"
! alive "$grandchild" || fail "lead's tree: its grandchild $grandchild still runs"
touch "$tmp/owner-only"
task review
refuses "owner not logged in" "cos-close: a: change: no read of $pr"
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
err=$("$root/bin/close.py" a 2>&1 >/dev/null) && fail "pane sticks: exited 0"
[[ $err == "cos-close: a: worker lead-a is still open after cleanup; its worktree stays" ]] || fail "pane sticks: '$err'"
[[ $(cat "$tmp/log") == "rex-agents cleanup --name lead-a" ]] || fail "pane sticks: ran '$(cat "$tmp/log")'"
rm "$tmp/pane-sticks"

# A done or dropped task: what is left of its lead stops, nothing else runs and its state stays.
ends() {
  local got status=0
  rm -f "$tmp/log"
  got=$("$root/bin/close.py" a) || status=$?
  [[ $status -eq 0 ]] || fail "$1: exited $status"
  [[ $got == "$2" ]] || fail "$1: got '$got', want '$2'"
  [[ ! -e $tmp/log ]] || fail "$1: ran $(cat "$tmp/log")"
}
# A process its parent left (PPID 1) whose command line is $1.
orphan() {
  ( (exec -a "$1" sleep 300) </dev/null >/dev/null 2>&1 & echo $! >"$tmp/orphan" )
  orphan=$(cat "$tmp/orphan")
  pids+=("$orphan")
  [[ $(ps -o ppid= -p "$orphan" | tr -d ' ') == 1 ]] || fail "orphan $orphan has a parent"
}
task done ".fields.lead_conversation = \"claude-code:$sid-2\" | .fields.worktree += \" gone\""
start_lead "$sid-2" /elsewhere
ends "done, its lead runs" "a is already done; stopped processes: 3"
for p in "$lead" "$child" "$grandchild"; do ! alive "$p" || fail "done, its lead runs: $p still runs"; done
task dropped '.fields.worktree += " gone"'
start_lead "$sid-4" "$wt gone2"
spared=("$lead" "$child" "$grandchild")
start_lead "$sid-3" "$wt gone/sub"
ends "dropped, a lead in its removed worktree" "a is already dropped; stopped processes: 3"
for p in "$lead" "$child" "$grandchild"; do ! alive "$p" || fail "removed worktree: $p still runs"; done
for p in "${spared[@]}"; do alive "$p" || fail "removed worktree: $p of a lead in another folder was stopped"; done
kill "${spared[@]}"
uid=$(id -u)
task done ".fields.lead_conversation = \"claude-code:$sid-5\" | del(.fields.worktree)"
orphan "/private/tmp/claude-$uid/proj/$sid-50/scratchpad/api"
other=$orphan
registry "$other" "$sid-5" / 1000  # a reused pid: the entry is older than the process
orphan "/private/tmp/claude-$uid/proj x/$sid-5/scratchpad/thumper-api --port 8080"
ends "done, a server from its scratchpad runs" "a is already done; stopped processes: 1"
! alive "$orphan" || fail "scratchpad: $orphan still runs"
alive "$other" || fail "scratchpad: $other, another session's and a reused pid, was stopped"
ends "done, nothing left" "a is already done; no process of its lead runs"
kill "$other"
task done ".fields.lead_conversation = \"claude-code:$sid-6\""
caller=$(bash -c 'printf "{\"pid\": %s, \"sessionId\": \"%s\", \"startedAt\": %s000}" $$ "$2" "$(date +%s)" \
  >"$HOME/.claude/sessions/$$.json" && "$1" a && echo survived' _ "$root/bin/close.py" "$sid-6")
[[ $caller == "a is already done; no process of its lead runs
survived" ]] || fail "the caller: got '$caller'"
task dropped 'del(.fields.worktree)'
ends "dropped, nothing recorded" "a is already dropped; no process of its lead runs"
touch "$tmp/ps-down"
refuses "ps fails" "cos-close: a: ps or lsof could not list processes"
rm "$tmp/ps-down"
(cd "$repo" && exec sleep 300) </dev/null >/dev/null 2>&1 & checkout=$!
pids+=("$checkout")
disown -a
registry "$checkout" "$sid-7" "$repo"
task done ".fields.worktree = \"$repo\""
ends "done, its worktree the main checkout" "a is already done; no process of its lead runs"
alive "$checkout" || fail "main checkout: $checkout working in it was stopped"
kill "$checkout"
# A done task's worktree that is still there can hold a later task's lead or a human's editor: neither is its lead's.
task done ".fields.lead_conversation = \"claude-code:$sid-8\""
(cd "$wt" && exec sleep 300) </dev/null >/dev/null 2>&1 & editor=$!
pids+=("$editor")
disown -a
start_lead "$sid-9" "$wt" "$wt"
ends "done, its worktree there" "a is already done; no process of its lead runs"
for p in "$editor" "$lead" "$child" "$grandchild"; do alive "$p" || fail "worktree there: $p was stopped"; done
kill "$editor" "$lead" "$child" "$grandchild"
# A pid in the snapshot cos close read before the pane closed gets a signal only while it is that process: one the
# system gave to another process since has another start.
(exec sleep 300) </dev/null >/dev/null 2>&1 & other=$!
pids+=("$other")
disown -a
got=$(python3 -c 'import sys; sys.path[0] = sys.argv[1]
import restart
sys.exit(restart.close("stop", "", "", sys.argv[2]))' "$root/bin" "{\"$other\": \"Thu Jan  1 00:00:00 1970\"}") ||
  fail "reused pid: exited $?"
[[ $got == 0 ]] || fail "reused pid: printed '$got'"
alive "$other" || fail "reused pid: $other, not the process the snapshot read, was stopped"
# Its pid reused between the read that finds it and the signal: ps, read again just before, shows another start.
echo "$other" >"$tmp/ps-reused"
got=$(python3 -c 'import sys; sys.path[0] = sys.argv[1]
import identities, json, restart
pid = int(sys.argv[2])
sys.exit(restart.close("stop", "", "", json.dumps({pid: identities.lstart(pid)})))' "$root/bin" "$other") ||
  fail "pid reused before the signal: exited $?"
rm "$tmp/ps-reused" "$tmp/ps-listed"
alive "$other" || fail "pid reused before the signal: $other, now another process, was stopped"
kill "$other"
# A refusal stops nothing: a process working in the task's worktree still runs.
task review
(cd "$wt" && exec sleep 300) </dev/null >/dev/null 2>&1 & busy=$!
pids+=("$busy")
disown -a
touch "$wt/notes.txt"
refuses "dirty, a process in it" "cos-close: a: worktree $wt has uncommitted changes, the human's to keep or drop: ledger ask - \"<question naming a>\" --to human --option \"<your pick, keep or drop>: <desc>\" --option \"<the other>: <desc>\""
alive "$busy" || fail "dirty, a process in it: $busy was stopped"
rm "$wt/notes.txt"
echo OPEN >"$tmp/pr-state"
refuses "open, a process in it" "cos-close: a: PR $pr is OPEN"
alive "$busy" || fail "open, a process in it: $busy was stopped"
echo MERGED >"$tmp/pr-state"
kill "$busy"
# A failed cleanup or worktree removal names the command.
touch "$tmp/cleanup-down"
err=$("$root/bin/close.py" a 2>&1 >/dev/null) && fail "cleanup fails: exited 0"
[[ $err == "cos-close: a: rex-agents cleanup --name lead-a failed" ]] || fail "cleanup fails: '$err'"
rm "$tmp/cleanup-down"
touch "$tmp/wt-down"
err=$("$root/bin/close.py" a 2>&1 >/dev/null) && fail "wt-impl fails: exited 0"
[[ $err == "cos-close: a: wt-impl rm feat-a failed" ]] || fail "wt-impl fails: '$err'"
rm "$tmp/wt-down"
echo "cos-close: ok"
