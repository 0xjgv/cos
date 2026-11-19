#!/usr/bin/env bash
# Covers: cos-start refusing bad input before any change; --dry-run printing
# the commands a fresh start runs and running none; a full start (task, one
# worktree, fields, lead terms with the chief's address, launch in the chief's
# session); a failed launch reported on the task, then a rerun that finishes
# with one task, one worktree and one worker; a rerun with a live worker doing
# nothing; refusing a started task with no worker; COS_LEAD_CONFIG; and
# --recover: refusals, the brief it writes, a failed launch rerun once, and a
# PR read with its owner's gh token; --code-mode on a fresh start, a rerun and
# --recover.
set -euo pipefail

root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/cos-start-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
trap 'rm -rf "$tmp"' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

# Stubs log every call that changes something to $tmp/log. ledger keeps one
# file per task under $tmp/tasks, and ledger-down makes show fail; rex-agents lists the names in $tmp/workers,
# and launch-down makes its launch fail; resume reopens a worker only while $tmp/resumable exists. A task
# kept as <id>.json is shown whole, and set and say update it.
mkdir -p "$tmp/bin" "$tmp/tasks" "$tmp/home/.reason/bin"
cat >"$tmp/bin/ledger" <<'SH'
#!/bin/sh
case "$1" in
  new) [ "$2 $4" = "--lead --" ] || exit 2
       [ -e "$STUB/tasks/$5" ] && { echo "ledger: Task $5 exists." >&2; exit 1; }
       echo todo >"$STUB/tasks/$5" ;;
  show) [ -e "$STUB/ledger-down" ] && exit 1
        [ -e "$STUB/tasks/$3.json" ] && { cat "$STUB/tasks/$3.json"; exit 0; }
        [ -e "$STUB/tasks/$3" ] || { echo '{"error": "unknown_task"}' >&2; exit 1; }
        printf '{"state":"%s"}\n' "$(cat "$STUB/tasks/$3")"; exit 0 ;;
esac
echo "ledger $*" >>"$STUB/log"
f="$STUB/tasks/$2.json"
[ -e "$f" ] || exit 0
case "$1" in
  set) shift 2
       for kv in "$@"; do
         jq --arg k "${kv%%=*}" --arg v "${kv#*=}" '.fields[$k] = $v' "$f" >"$f.new" && mv "$f.new" "$f"
       done ;;
  say) jq --arg t "$3" '.history += [{kind: "say", seq: 99, at: "T", actor: "driver", text: $t}]' "$f" >"$f.new" &&
         mv "$f.new" "$f" ;;
esac
SH
cat >"$tmp/bin/wt-impl" <<'SH'
#!/bin/sh
echo "wt-impl $* in $PWD" >>"$STUB/log"
wt="$PWD/.worktrees/$1"
[ -d "$wt" ] || git worktree add -q -b "$1" "$wt" >&2 || exit 1
echo "$wt"
SH
cat >"$tmp/bin/rex-agents" <<'SH'
#!/bin/sh
if [ "$1" = status ]; then
  jq -Rn '{workers: [inputs | {name: .}]}' "$STUB/workers"; exit
fi
echo "rex-agents $*" >>"$STUB/log"
if [ "$1" = resume ]; then
  [ -e "$STUB/resumable" ] || { echo "rex-agents: No record for worker $3 at /x/$3.json; yours: none" >&2; exit 1; }
  echo "$3" >>"$STUB/workers"; exit 0
fi
[ -e "$STUB/launch-down" ] && { echo "rex-agents: error: Rex is down" >&2; exit 1; }
while [ $# -gt 0 ]; do [ "$1" = --name ] && echo "$2" >>"$STUB/workers"; shift; done
echo '{"name": "x"}'
SH
# gh: with $tmp/owner-only, only the owner o's token (owner-tok) reads a PR;
# `gh auth token --user o` prints it while $tmp/owner-login exists.
cat >"$tmp/bin/gh" <<'SH'
#!/bin/sh
if [ "$1 $2" = "auth token" ]; then
  [ "$3 $4" = "--user o" ] && [ -e "$STUB/owner-login" ] && echo owner-tok
  exit
fi
if [ -e "$STUB/owner-only" ] && [ "${GH_TOKEN:-}" != owner-tok ]; then
  echo "GraphQL: Could not resolve to a Repository" >&2; exit 1
fi
[ "$1 $2" = "pr view" ] && echo OPEN
SH
cat >"$tmp/home/.reason/bin/reason-network" <<'SH'
#!/bin/sh
[ "$1 $2" = "who --json" ] && echo '{"sessions": [{"address": "me/other"},
  {"address": "me/cos-chief-home", "is_me": true}]}'
SH
chmod +x "$tmp/bin/"* "$tmp/home/.reason/bin/reason-network"
: >"$tmp/workers"
export PATH="$tmp/bin:$PATH" STUB="$tmp" HOME="$tmp/home" LEDGER_DIR="$tmp/state/cos-chief"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
unset GIT_DIR GIT_WORK_TREE COS_LEAD_CONFIG CLAUDE_CODE_SESSION_ID COS_CHIEF_TOKEN

repo="$tmp/my repo"
git init -q -b main "$repo"
git -C "$repo" -c user.name=t -c user.email=t@t commit -q --allow-empty -m init
printf 'Do the thing.\n' >"$tmp/brief a.md"
printf 'Do the other thing.\n' >"$tmp/brief b.md"
# cos start records the cos version as the task's sha.
sha=cos-$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$root/__init__.py")
[[ $sha =~ ^cos-[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "no cos version: $sha"

# start <lead> [args]: cos-start with lead <lead> on branch feat-<lead>.
start() {
  local lead=$1; shift
  "$root/bin/cos-start" "$lead" --repo "$repo" --branch "feat-$lead" --title "Lead $lead" \
    --brief "$tmp/brief $lead.md" --done "PR green, 0 threads" "$@"
}
# refuses <label> <stderr> <cos-start args>: exit 1 with that stderr, no change.
refuses() {
  local label=$1 want=$2 got status=0; shift 2
  rm -f "$tmp/log"
  got=$("$root/bin/cos-start" "$@" 2>&1 >/dev/null) || status=$?
  [[ $status -eq 1 ]] || fail "$label: exited $status"
  [[ $got == "$want" ]] || fail "$label: stderr '$got', want '$want'"
  [[ ! -e $tmp/log ]] || fail "$label: ran $(cat "$tmp/log")"
}
worktrees() { git -C "$repo" worktree list | wc -l | tr -d ' '; }

ok_args=(--repo "$repo" --branch feat-a --title T --brief "$tmp/brief a.md" --done D)
for bad in bad_name Upper -dash; do
  refuses "bad name $bad" "cos-start: lead name must be 1-64 lowercase letters, digits and hyphens: '$bad'" "$bad" "${ok_args[@]}"
done
touch "$tmp/ledger-down"
refuses "ledger down" "cos-start: ledger show a failed" a "${ok_args[@]}"
rm "$tmp/ledger-down"
refuses "no brief" "cos-start: no brief file: $tmp/nope.md" a --repo "$repo" --branch feat-a --title T --brief "$tmp/nope.md" --done D
for bad in list rm done prune; do
  refuses "branch $bad" "cos-start: branch name is a wt-impl subcommand: $bad" a --repo "$repo" --branch "$bad" --title T --brief "$tmp/brief a.md" --done D
done
refuses "not a repo" "cos-start: not a git repo: $tmp/home" a --repo "$tmp/home" --branch feat-a --title T --brief "$tmp/brief a.md" --done D
usage=$("$root/bin/cos-start" --help) || fail "--help: exited $?"
[[ $usage == "usage: cos-start <lead> --repo "* ]] || fail "--help: got '$usage'"
[[ $("$root/bin/cos-start" -h) == "$usage" ]] || fail "-h: not the usage"
status=0
got=$("$root/bin/cos-start" 2>&1) || status=$?
[[ $status -eq 2 && $got == "$usage" ]] || fail "no args: exited $status with '$got'"
refuses "missing done" "cos-start: $usage" a --repo "$repo" --branch feat-a --title T --brief "$tmp/brief a.md"
LEDGER_DIR="" refuses "no ledger" "cos-start: LEDGER_DIR is not set" a "${ok_args[@]}"
[[ -z $(ls "$tmp/tasks") && $(worktrees) == 1 ]] || fail "refusals changed state"

# A failed launch is reported on the task, which stays todo.
touch "$tmp/launch-down"
rm -f "$tmp/log"
status=0
err=$(start a 2>&1 >/dev/null) || status=$?
[[ $status -eq 1 ]] || fail "launch down: exited $status"
[[ $err == "cos-start: launch failed: rex-agents: error: Rex is down"* ]] || fail "launch down: stderr '$err'"
[[ $err == *"cos-start: command: rex-agents launch "* ]] || fail "launch down: no command in '$err'"
[[ $err == *"cos-start: rerun: $root/bin/cos-start a --repo "* ]] || fail "launch down: no rerun in '$err'"
err=$(COS_INVOKED_AS="cos start" start a 2>&1 >/dev/null) && fail "launch down via cos start: exited 0"
[[ $err == *"cos-start: rerun: cos start a --repo "* ]] || fail "launch down via cos start: no rerun in '$err'"
grep -qxF 'ledger say a start failed: launch: rex-agents: error: Rex is down' "$tmp/log" ||
  fail "launch down: not on the task: $(cat "$tmp/log")"
[[ $(cat "$tmp/tasks/a") == todo ]] || fail "launch down: task is $(cat "$tmp/tasks/a")"

# The rerun skips the task and the terms, reuses the worktree and launches once.
rm "$tmp/launch-down" "$tmp/log"
out=$(start a) || fail "rerun: exited $?"
wt="$repo/.worktrees/feat-a"
[[ $(tail -n 1 <<<"$out") == "cos-start: started a in $wt" ]] || fail "rerun: got '$out'"
[[ $(cat "$tmp/log") == "wt-impl feat-a in $repo
ledger set a repo=$repo branch=feat-a worktree=$wt brief=$tmp/brief a.md done=PR green, 0 threads sha=$sha
rex-agents launch --new-session cos-chief --name a --cwd $wt --model claude-opus-5-5 --effort medium --permission-mode bypassPermissions --task-file $tmp/brief a.md --env LEDGER_DIR=$LEDGER_DIR --env LEDGER_AS=a --disallowed-tools Artifact Workflow ScheduleWakeup AskUserQuestion SendFeedback" ]] ||
  fail "rerun: ran '$(cat "$tmp/log")'"
[[ $(worktrees) == 2 && $(cat "$tmp/workers") == a && $(ls "$tmp/tasks") == a ]] ||
  fail "rerun: $(worktrees) worktrees, workers '$(cat "$tmp/workers")', tasks '$(ls "$tmp/tasks")'"
[[ $(grep -c 'the Reason address `me/cos-chief-home`' "$tmp/brief a.md") == 1 ]] ||
  fail "rerun: terms appended $(grep -c 'Reason address' "$tmp/brief a.md") times"
grep -q CHIEF "$tmp/brief a.md" && fail "rerun: CHIEF left in the brief"
head -1 "$tmp/brief a.md" | grep -qxF 'Do the thing.' || fail "rerun: brief lost its text"
# The start records the chief's address for `cos chief-address`.
[[ $(jq -c '[.session_id, .address]' "$LEDGER_DIR/chief-address.json") == '[null,"me/cos-chief-home"]' ]] ||
  fail "start: chief address $(cat "$LEDGER_DIR/chief-address.json")"

# A live worker ends the run; a started task with no worker is refused.
rm -f "$tmp/log"
[[ $(start a) == "cos-start: a already has a live worker" ]] || fail "live worker: wrong output"
[[ ! -e $tmp/log ]] || fail "live worker: ran $(cat "$tmp/log")"
: >"$tmp/workers"
echo active >"$tmp/tasks/a"
refuses "no worker" "cos-start: task a is active with no live worker: rex-agents resume --name a" a "${ok_args[@]}"

# --dry-run prints exactly what a fresh start runs, and runs nothing.
export COS_LEAD_CONFIG="$tmp/work config"
rm -f "$tmp/log"
dry=$(start b --session cos-x --dry-run) || fail "dry run: exited $?"
[[ ! -e $tmp/log && ! -e $tmp/tasks/b && $(worktrees) == 2 ]] || fail "dry run: changed state"
cmp -s "$tmp/brief b.md" <(printf 'Do the other thing.\n') || fail "dry run: changed the brief"
out=$(CLAUDE_CODE_SESSION_ID=sid-b COS_CHIEF_TOKEN=tok-b start b --session cos-x) || fail "start b: exited $?"
[[ $(jq -c '[.session_id, .token]' "$LEDGER_DIR/chief-address.json") == '["sid-b","tok-b"]' ]] ||
  fail "start b: chief session and lease token not recorded"
[[ $dry == "$(sed '$d' <<<"$out")" ]] || fail "dry run printed
$dry
but the start ran
$out"
[[ $(grep -c '^' <<<"$dry") == 6 ]] || fail "dry run: want 6 commands, got $dry"
grep -qF -- "--new-session cos-x --name b " "$tmp/log" || fail "--session: $(cat "$tmp/log")"
grep -qF -- "--env CLAUDE_CONFIG_DIR=$tmp/work config --disallowed-tools" "$tmp/log" ||
  fail "COS_LEAD_CONFIG: $(cat "$tmp/log")"

# --code-mode records mode=codemode, launches with the Code Mode variable and
# appends the code-mode terms once, through a failed launch and its rerun.
unset COS_LEAD_CONFIG
addendum="$tmp/addendum.md"
sed 's#CHIEF#me/cos-chief-home#g' "$root/agents/lead-codemode.md" >"$addendum"
codemode_heading=$(head -n 1 "$addendum")
# ends_with_addendum <brief>: the brief ends with the code-mode terms, once.
ends_with_addendum() {
  [[ $(grep -cxF -- "$codemode_heading" "$1") == 1 ]] && cmp -s <(tail -n "$(grep -c '^' "$addendum")" "$1") "$addendum"
}
grep -qxF -- "$codemode_heading" "$tmp/brief a.md" "$tmp/brief b.md" && fail "default start appended the code-mode terms"
grep -q 'mode=' "$tmp/log" && fail "default start set a mode: $(cat "$tmp/log")"
grep -q CLAUDE_CODE_EXPERIMENTAL_CODE_MODE "$tmp/log" && fail "default start set Code Mode"
printf 'Try code mode.\n' >"$tmp/brief c.md"
rm -f "$tmp/log"
dry=$(start c --code-mode --dry-run) || fail "code mode dry run: exited $?"
[[ ! -e $tmp/log && ! -e $tmp/tasks/c ]] || fail "code mode dry run: changed state"
touch "$tmp/launch-down"
out=$(start c --code-mode 2>/dev/null) && fail "code mode launch down: exited 0"
[[ $out == "$dry" ]] || fail "code mode dry run printed
$dry
but the start ran
$out"
rm "$tmp/launch-down"
start c --code-mode >/dev/null || fail "code mode rerun: exited $?"
grep -qxF "ledger set c repo=$repo branch=feat-c worktree=$repo/.worktrees/feat-c brief=$tmp/brief c.md done=PR green, 0 threads sha=$sha mode=codemode" "$tmp/log" ||
  fail "code mode: no mode field: $(cat "$tmp/log")"
[[ $(grep -c -- "--env LEDGER_AS=c --env CLAUDE_CODE_EXPERIMENTAL_CODE_MODE=1 --disallowed-tools" "$tmp/log") == 2 ]] ||
  fail "code mode: launch $(cat "$tmp/log")"
ends_with_addendum "$tmp/brief c.md" || fail "code mode: brief $(cat "$tmp/brief c.md")"
[[ $(grep -c 'the Reason address `me/cos-chief-home`' "$tmp/brief c.md") == 1 ]] || fail "code mode: lead terms not once"

# --recover: task r lost its conversation. Its worktree has a pushed commit, an
# unpushed one and an uncommitted file; its brief carries an older chief's terms.
unset COS_LEAD_CONFIG
gitc() { git -C "$rwt" -c user.name=t -c user.email=t@t "$@"; }
rwt="$repo/.worktrees/feat-r"
git init -q --bare "$tmp/origin.git"
git -C "$repo" worktree add -q -b feat-r "$rwt"
gitc commit -q --allow-empty -m pushed
gitc remote add origin "$tmp/origin.git"
gitc push -q -u origin feat-r 2>/dev/null
gitc commit -q --allow-empty -m 'unpushed work'
echo wip >"$rwt/wip.txt"
rbrief="$tmp/brief r.md"
{ printf 'Ship r.\n\n'; sed 's#CHIEF#me/old-chief#g' "$root/agents/lead.md"; } >"$rbrief"
jq -n --arg b "$rbrief" --arg w "$rwt" '{id: "r", state: "review", fields: {brief: $b, worktree: $w,
  branch: "feat-r", pr: "https://github.com/o/r/pull/7", done: "PR green, 0 threads"}, history: [
  {kind: "say", seq: 3, at: "T1", actor: "r", text: "lesson: x was wrong -> y; f.py:3"},
  {kind: "set", seq: 4, at: "T2", actor: "r", fields: {state: "review"}},
  {kind: "say", seq: 5, at: "T3", actor: "driver", text: "decision: keep z\nnot w"}]}' >"$tmp/tasks/r.json"
cp "$tmp/tasks/r.json" "$tmp/r.before"
recover() { "$root/bin/cos-start" --recover r "$@"; }
new1="$rbrief.recover-1.md"

jq '.state = "dropped"' "$tmp/r.before" >"$tmp/tasks/r.json"
refuses "recover dropped" "cos-start: task r is dropped: nothing to recover" --recover r
cp "$tmp/r.before" "$tmp/tasks/r.json"
echo r >"$tmp/workers"
refuses "recover live" "cos-start: r has a live worker: recovery is for a lost conversation" --recover r
: >"$tmp/workers"

touch "$tmp/resumable"
rm -f "$tmp/log"
out=$(recover) || fail "recover resumable: exited $?"
[[ $(tail -n 1 <<<"$out") == "cos-start: rex-agents resume reopened r: nothing to recover" ]] ||
  fail "recover resumable: got '$out'"
[[ $(cut -d ' ' -f 1-4 "$tmp/log") == "rex-agents resume --name r" && ! -e $new1 ]] ||
  fail "recover resumable: ran $(cat "$tmp/log")"
rm "$tmp/resumable"
: >"$tmp/workers"

rm -f "$tmp/log"
dry=$(recover --dry-run) || fail "recover dry run: exited $?"
[[ ! -e $tmp/log && ! -e $new1 ]] || fail "recover dry run: changed state"
cmp -s "$tmp/r.before" "$tmp/tasks/r.json" || fail "recover dry run: changed the task"
# A private repo only its owner's logged-in account reads.
touch "$tmp/owner-only"
grep -qF 'pull/7 (state unknown: GraphQL: Could not resolve to a Repository)' <<<"$(recover --dry-run)" ||
  fail "recover, owner not logged in: no unknown state"
touch "$tmp/owner-login"
grep -qF 'pull/7 (OPEN)' <<<"$(recover --dry-run)" || fail "recover: PR not read with the owner's token"
rm "$tmp/owner-only" "$tmp/owner-login"

# A failed launch leaves the brief and its record; the rerun reuses both.
touch "$tmp/launch-down"
status=0
out=$(recover 2>"$tmp/err") || status=$?
[[ $status -eq 1 && $(head -1 "$tmp/err") == "cos-start: launch failed: rex-agents: error: Rex is down" ]] ||
  fail "recover launch down: exited $status, stderr $(cat "$tmp/err")"
[[ $out == "$(head -n "$(grep -c '^' <<<"$out")" <<<"$dry")" ]] || fail "recover dry run printed
$dry
but the recovery ran
$out"
grep -qxF "ledger say r recover failed: launch: rex-agents: error: Rex is down" "$tmp/log" ||
  fail "recover launch down: not on the task: $(cat "$tmp/log")"
[[ -f $new1 ]] || fail "recover: no brief $new1"
for want in 'Ship r.' 'PR green, 0 threads' "$(git -C "$rwt" rev-parse HEAD)" \
  'https://github.com/o/r/pull/7 (OPEN)' 'unpushed work' '?? wip.txt' \
  '- #3 T1 r: lesson: x was wrong -> y; f.py:3' '- #5 T3 driver: decision: keep z' '  not w'; do
  grep -qF -- "$want" "$new1" || fail "recover brief lacks '$want':
$(cat "$new1")"
done
grep -q 'me/old-chief' "$new1" && fail "recover brief kept the old terms"
grep -B1 '^## Terms' "$new1" | head -1 | grep -qx '' || fail "recover brief: no blank line before the terms"
[[ $(grep -c 'the Reason address `me/cos-chief-home`' "$new1") == 1 ]] || fail "recover brief: terms not appended once"
[[ $(sed -n '/^- Unpushed/,/^- Uncommitted/p' "$new1" | grep -c '^[0-9a-f]\{7,\} ') == 1 ]] ||
  fail "recover brief: want one unpushed commit in $(cat "$new1")"

rm "$tmp/launch-down" "$tmp/log"
out=$(recover) || fail "recover rerun: exited $?"
[[ $(tail -n 1 <<<"$out") == "cos-start: recovered r in $rwt from $new1" ]] || fail "recover rerun: got '$out'"
[[ ! -e $rbrief.recover-2.md ]] || fail "recover rerun: wrote a second brief"
[[ $(grep -c '^## Terms' "$new1") == 1 ]] || fail "recover rerun: terms appended $(grep -c '^## Terms' "$new1") times"
[[ $(grep -c '^rex-agents launch ' "$tmp/log") == 1 ]] || fail "recover rerun: launches $(cat "$tmp/log")"
grep -qF -- "--name r --cwd $rwt --model claude-opus-5-5 --effort medium --permission-mode bypassPermissions --task-file $new1 --env LEDGER_DIR=$LEDGER_DIR --env LEDGER_AS=r --disallowed-tools" "$tmp/log" ||
  fail "recover rerun: launch $(cat "$tmp/log")"
[[ $(jq -r .fields.brief "$tmp/tasks/r.json") == "$new1" ]] || fail "recover: brief field not set"
[[ $(tail -n 1 "$tmp/log") == "ledger say r recovered: $new1" ]] || fail "recover: no recovered line: $(cat "$tmp/log")"
[[ $(git -C "$repo" worktree list | grep -c feat-r) == 1 ]] || fail "recover: made a worktree"

# A later loss recovers again, from the first brief, into the next file.
: >"$tmp/workers"
recover >/dev/null || fail "second recover: exited $?"
[[ $(jq -r .fields.brief "$tmp/tasks/r.json") == "$rbrief.recover-2.md" ]] || fail "second recover: brief field"
[[ $(grep -c '^## Where you are' "$rbrief.recover-2.md") == 1 ]] || fail "second recover: nested the first"
grep -qF -- "- #99 T driver: recovered: $new1" "$rbrief.recover-2.md" || fail "second recover: lacks the first recovery"
# --recover takes the mode from the task, and refuses --code-mode.
jq '.fields.mode = "codemode"' "$tmp/tasks/r.json" >"$tmp/r.cm" && mv "$tmp/r.cm" "$tmp/tasks/r.json"
refuses "recover --code-mode" "cos-start: $usage" --recover r --code-mode
: >"$tmp/workers"
rm -f "$tmp/log"
recover >/dev/null || fail "code mode recover: exited $?"
new3="$rbrief.recover-3.md"
grep -qF -- "--task-file $new3 --env LEDGER_DIR=$LEDGER_DIR --env LEDGER_AS=r --env CLAUDE_CODE_EXPERIMENTAL_CODE_MODE=1 --disallowed-tools" "$tmp/log" ||
  fail "code mode recover: launch $(cat "$tmp/log")"
[[ $(grep -c '^## Terms' "$new3") == 1 ]] || fail "code mode recover: terms not once"
ends_with_addendum "$new3" || fail "code mode recover: brief $(cat "$new3")"
echo "cos-start: ok"
