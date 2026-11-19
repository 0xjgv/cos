#!/usr/bin/env bash
# Covers: cos-close refusing an open PR, a dirty worktree, an unknown task and
# missing fields with one stderr line and no action; closing a merged PR as done
# and a closed one as dropped (cleanup by name, wt-impl rm from the repo root,
# never -f); a blocked task stepping through active; a worktree already gone;
# stopping before the ledger when cleanup or wt-impl fails; reading the PR
# with its owner's gh token when that account is logged in; and cleanup run as
# the task's owner conversation, whichever conversation runs cos close.
set -euo pipefail

root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/cos-close-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
trap 'rm -rf "$tmp"' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

# Stubs serve $tmp/board.json and $tmp/pr-state, and log every action to
# $tmp/log. cleanup-down and wt-down make those actions fail.
mkdir -p "$tmp/bin"
cat >"$tmp/bin/ledger" <<'SH'
#!/bin/sh
case "$1" in
  board) cat "$STUB/board.json" ;;
  set) shift; echo "ledger set $*" >>"$STUB/log" ;;
  *) exit 2 ;;
esac
SH
# gh: with $tmp/owner-only, only the owner o's token (owner-tok) reads the PR;
# `gh auth token --user o` prints it while $tmp/owner-login exists.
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
echo "rex-agents $*" >>"$STUB/log"
[ -z "${CLAUDE_CODE_SESSION_ID:-}${CODEX_THREAD_ID:-}" ] ||
  echo "as ${CLAUDE_CODE_SESSION_ID:-} ${CODEX_THREAD_ID:-}" >>"$STUB/log"
[ ! -e "$STUB/cleanup-down" ]
SH
cat >"$tmp/bin/wt-impl" <<'SH'
#!/bin/sh
echo "wt-impl $* in $PWD" >>"$STUB/log"
[ ! -e "$STUB/wt-down" ]
SH
chmod +x "$tmp/bin/"*
export PATH="$tmp/bin:$PATH" STUB="$tmp"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
unset GIT_DIR GIT_WORK_TREE CLAUDE_CODE_SESSION_ID CODEX_THREAD_ID CLAUDECODE

repo="$tmp/my repo"
wt="$repo/.worktrees/feat a"
git init -q -b main "$repo"
git -C "$repo" -c user.name=t -c user.email=t@t commit -q --allow-empty -m init
git -C "$repo" worktree add -q -b feat-a "$wt"

# task <state> [extra jq on the task]: the board with task a on feat-a.
task() {
  jq -n --arg s "$1" --arg wt "$wt" "{tasks: [{id: \"a\", state: \$s, lead: \"lead-a\",
    fields: {branch: \"feat-a\", worktree: \$wt, pr: \"https://github.com/o/r/pull/1\"}} | ${2:-.}]}" \
    >"$tmp/board.json"
}

# refuses <label> <stderr>: exit 1, exactly that stderr line, nothing run.
refuses() {
  local got status=0
  rm -f "$tmp/log"
  got=$("$root/bin/cos-close" a 2>&1 >/dev/null) || status=$?
  [[ $status -eq 1 ]] || fail "$1: exited $status"
  [[ $got == "$2" ]] || fail "$1: stderr '$got', want '$2'"
  [[ ! -e $tmp/log ]] || fail "$1: ran $(cat "$tmp/log")"
}
# closes <label> <stdout> <log>: exit 0 with that line, having run exactly log.
closes() {
  local got status=0
  rm -f "$tmp/log"
  got=$("$root/bin/cos-close" a) || status=$?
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
jq '.tasks = []' "$tmp/board.json" >"$tmp/b" && mv "$tmp/b" "$tmp/board.json"
refuses "no open task" "cos-close: a: no open task"
[[ $("$root/bin/cos-close" 2>&1 || true) == "cos-close: usage: cos-close <task>" ]] || fail "usage"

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
ledger set a state=active
ledger set a state=done"
# A private repo only its owner's logged-in account reads: no login refuses,
# a login closes.
touch "$tmp/owner-only"
task review
refuses "owner not logged in" "cos-close: a: gh pr view $pr failed"
# With no login for the owner, an inherited GH_TOKEN still reads it.
GH_TOKEN=owner-tok closes "inherited token" "closed a: $pr MERGED, state=done" "rex-agents cleanup --name lead-a
wt-impl rm feat-a in $repo
ledger set a state=done"
touch "$tmp/owner-login"
closes "owner's token" "closed a: $pr MERGED, state=done" "rex-agents cleanup --name lead-a
wt-impl rm feat-a in $repo
ledger set a state=done"
rm "$tmp/owner-only" "$tmp/owner-login"
# A close that failed after wt-impl rm runs again without the worktree.
task review '.fields.worktree += " gone"'
closes "worktree gone" "closed a: $pr MERGED, state=done" "rex-agents cleanup --name lead-a
ledger set a state=done"
# Cleanup runs as the conversation that launched the lead, not the caller's.
task review '.fields.owner = "claude-code:chief-1"'
CLAUDE_CODE_SESSION_ID=heartbeat CODEX_THREAD_ID=x closes "claude owner" "closed a: $pr MERGED, state=done" "rex-agents cleanup --name lead-a
as chief-1 
wt-impl rm feat-a in $repo
ledger set a state=done"
task review '.fields.owner = "codex:thread-1"'
CLAUDE_CODE_SESSION_ID=heartbeat CLAUDECODE=1 closes "codex owner" "closed a: $pr MERGED, state=done" "rex-agents cleanup --name lead-a
as  thread-1
wt-impl rm feat-a in $repo
ledger set a state=done"
echo "cos-close: ok"
