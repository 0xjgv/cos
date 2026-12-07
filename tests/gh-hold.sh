#!/usr/bin/env bash
# The gh shim's hold on a lead's gh pr create and gh pr ready, run as a lead runs gh: cos/shims first on PATH, then a
# stub ledger and a fake gh.
set -euo pipefail
# Git reads only the fixture's repositories: none of the caller's git variables, no global or system config and no
# template.
for v in $(compgen -e); do [[ $v != GIT_* ]] || unset "$v"; done
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_TEMPLATE_DIR=
unset COS_STATE XDG_STATE_HOME GH_REPO GH_TOKEN GITHUB_TOKEN COS_GH PYTHONPATH COS_HUNG_MIN
PATH=$(printf '%s\n' "$PATH" | tr : '\n' | grep -v '/cos/shims$' | paste -sd : -)
root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
fail() { echo "gh-hold: $*" >&2; exit 1; }
cd "$tmp"
export HOME="$tmp/home" STUB="$tmp" PROBE=$'a probe\non two lines'

mkdir -p "$tmp/bin" "$tmp/tasks" "$tmp/crash" "$tmp/fault"
cat >"$tmp/bin/ledger" <<'SH'
#!/bin/sh
# ledger show --json <task> prints STUB/tasks/<task>.json. While STUB/ledger-reads exists it reads a line of its stdin
# first; while STUB/ledger-down exists it fails as a ledger it cannot read, and while STUB/ledger-hangs exists it
# gives no answer.
[ "$1 $2" = "show --json" ] || exit 2
[ -e "$STUB/ledger-reads" ] && read -r _
[ -e "$STUB/ledger-down" ] && { echo "ledger: malformed line 3" >&2; exit 1; }
[ -e "$STUB/ledger-hangs" ] && exec sleep 90
[ -e "$STUB/tasks/$3.json" ] || { echo '{"error": "unknown_task", "message": "Unknown task"}' >&2; exit 1; }
cat "$STUB/tasks/$3.json"
SH
cat >"$tmp/bin/gh" <<'SH'
#!/bin/sh
# gh auth token --user o prints o's token. Anything else prints what ran and as whom, writes the values of variables
# the test set to STUB/gh-env, prints its stdin while STUB/gh-stdin exists, and exits STUB/gh-exit's status (0).
if [ "${1-} ${2-}" = "auth token" ]; then [ "${3-} ${4-}" != "--user o" ] || echo owner-tok; exit 0; fi
echo "gh${1+ }$* as ${GH_TOKEN:-none}"
printf '%s\n' "LEDGER_AS=${LEDGER_AS-}" "PATH=$PATH" "HOME=$HOME" "PROBE=${PROBE-}" >"$STUB/gh-env"
[ ! -e "$STUB/gh-stdin" ] || cat
exit "$(cat "$STUB/gh-exit" 2>/dev/null || echo 0)"
SH
cat >"$tmp/crash/python3" <<'SH'
#!/bin/sh
echo "python3: crashed" >&2
exit 1
SH
cat >"$tmp/fault/sitecustomize.py" <<'PY'
# A lock call that fails, as on a file system without locks.
import errno
import fcntl


def flock(fd, op):
    raise OSError(errno.ENOLCK, "No locks available")


fcntl.flock = flock
PY
chmod +x "$tmp/bin/"* "$tmp/crash/python3"
lead_path="$root/shims:$tmp/bin:$PATH"

git init -q -b main "$tmp/repo"
git -C "$tmp/repo" -c user.name=t -c user.email=t@t commit -q --allow-empty -m init
git -C "$tmp/repo" worktree add -q -b feat "$tmp/wt"
git -C "$tmp/wt" -c user.name=t -c user.email=t@t commit -q --allow-empty -m feat
head=$(git -C "$tmp/wt" rev-parse HEAD)
mkdir "$tmp/wt/sub"
git clone -q --bare "$tmp/repo" "$tmp/bare.git"
git init -q "$tmp/unborn"
ln -s "$tmp/wt" "$tmp/link"

# task <worktree> [<state> [<kind>]]: lead-a's task, as ledger show --json gives it, with a check field.
task() {
  jq -n --arg wt "$1" --arg state "${2-active}" --arg kind "${3-}" \
    '{id: "lead-a", state: $state, fields: ({check: "make test", worktree: $wt} + if $kind == "" then {} else {kind: $kind} end)}' \
    >"$tmp/tasks/lead-a.json"
}
# run <dir> <command...>: the command run in dir as lead-a runs it; its status, out and err.
run() {
  local dir=$1
  shift
  status=0
  out=$(cd "$dir" && LEDGER_AS=lead-a PATH="$lead_path" "$@" 2>"$tmp/err") || status=$?
  err=$(cat "$tmp/err")
}
# held <dir> <command...>: refused, gh never run, naming the head's missing record and cos verify.
held() {
  run "$@"
  [[ $status -eq 1 && -z $out && $err == *"not verified at ${head:0:7}: no record"*"Run cos verify"* ]] ||
    fail "${*:2} in ${1#"$tmp"/}: exited $status: $out$err"
}
# passed <dir> <command...>: gh ran with the arguments given, and nothing reached stderr.
passed() {
  run "$@"
  local args=("${@:2}")
  while [[ ${args[0]} != gh ]]; do args=("${args[@]:1}"); done
  [[ $status -eq 0 && $out == "${args[*]} as "* && -z $err ]] || fail "${*:2} in ${1#"$tmp"/}: exited $status: $out$err"
}
# opened <cause> <dir> <command...>: gh ran, and stderr is one line that names cause.
opened() {
  local cause=$1
  shift
  run "$@"
  [[ $status -eq 0 && $out == "gh pr create as none" && $err == *"$cause"* && $err != *$'\n'* ]] ||
    fail "${*:2} in ${1#"$tmp"/}: exited $status: $out$err"
}

# In its task's worktree, at a head with no cos verify record, gh pr create (draft too), gh pr new and a bare
# gh pr ready are held, from a subdirectory too, on each route the shim takes to gh.
task "$tmp/wt"
held "$tmp/wt" gh pr create
held "$tmp/wt/sub" gh pr create --draft --title x
held "$tmp/wt" gh pr new
held "$tmp/wt" gh pr ready
[[ $err == "gh pr ready: "* ]] || fail "gh pr ready's refusal does not name it: $err"
held "$tmp/wt" env GH_TOKEN=mine gh pr create
held "$tmp/wt" env GITHUB_TOKEN=mine gh pr create
git -C "$tmp/wt" remote add origin git@github.com:o/r.git
held "$tmp/wt" gh pr create

# What the hold cannot place on the cwd's HEAD, and every other gh command, runs gh as before: here as origin's owner,
# with gh's own exit status.
for args in "pr create -R o/r" "pr create --repo=o/r" "pr create -Ro/r" "pr create -dR o/r" "pr create -H feat" \
  "pr create --head feat" "pr create --head=feat" "pr create --dry-run" "pr create --help" "pr ready 12" \
  "pr ready https://github.com/o/r/pull/12" "pr ready feat" "pr ready --undo" "pr view 1" "pr edit 1 --title x" \
  "api repos/o/r" "pr merge 1"; do
  read -ra argv_ <<<"$args"
  passed "$tmp/wt" gh "${argv_[@]}"
  [[ $out == *" as owner-tok" ]] || fail "gh $args: not run as origin's owner: $out"
done
passed "$tmp/wt" env GH_REPO=o/r gh pr create
echo 4 >"$tmp/gh-exit"
for args in "pr view 1" "pr create -R o/r"; do
  read -ra argv_ <<<"$args"
  run "$tmp/wt" gh "${argv_[@]}"
  [[ $status -eq 4 ]] || fail "gh $args: exited $status, not gh's 4: $out$err"
done
rm "$tmp/gh-exit"
git -C "$tmp/wt" remote remove origin

# Out of scope gh runs and nothing is printed: no LEDGER_AS, a name the ledger does not know, a task done, dropped, in
# a state the ledger does not have or in none, a request that carries a check and a worktree, a relative worktree run
# from the folder it names, a bare repository recorded as the worktree and run in, and another checkout of the repo.
passed "$tmp/wt" env LEDGER_AS= gh pr create
passed "$tmp/wt" env LEDGER_AS=lead-b gh pr create
for state in done dropped paused; do
  task "$tmp/wt" "$state"
  passed "$tmp/wt" gh pr create
done
task "$tmp/wt"
jq 'del(.state)' "$tmp/tasks/lead-a.json" >"$tmp/stateless.json"
mv "$tmp/stateless.json" "$tmp/tasks/lead-a.json"
passed "$tmp/wt" gh pr create
task "$tmp/wt" active request
passed "$tmp/wt" gh pr create
task .
passed "$tmp/wt" gh pr create
task "$tmp/bare.git"
passed "$tmp/bare.git" gh pr create
task "$tmp/wt"
passed "$tmp/repo" gh pr create
# A worktree recorded through a symlink names the same folder.
task "$tmp/link"
held "$tmp/wt" gh pr create

# A task with a brief is held until a brief check at the head reads clean: the refusal names each gate that fails and
# what to run for it, with a character from a record that does not print shown escaped.
task "$tmp/wt"
jq --arg b "$tmp/brief.md" '.fields.brief = $b' "$tmp/tasks/lead-a.json" >"$tmp/briefed.json"
records="$HOME/.local/state/cos/verify"
mkdir -p "$records"
touch "$records/$head.running"
pass() { jq -n --arg s "$head" '{sha: $s, command: "make test", verdict: "pass", exit: 0, why: [], units: null}'; }
pass >"$records/$head.json"
cp "$tmp/briefed.json" "$tmp/tasks/lead-a.json"
run "$tmp/wt" gh pr create
[[ $status -eq 1 && -z $out && $err == *"rules not checked at ${head:0:7}: .cos/brief-check/$head.md is missing"* &&
  $err == *"Run the brief check (step 3 of your terms)"* && $err != *"not verified"* ]] ||
  fail "gh pr create with no brief check: exited $status: $out$err"
jq -n --arg s "$head" --arg why $'x\n\e[2J؜' \
  '{sha: $s, command: "make test", verdict: "fail", exit: 1, why: [$why], units: null}' >"$records/$head.json"
run "$tmp/wt" gh pr create
[[ $status -eq 1 && $err == *"not verified at ${head:0:7}: x\\n\\x1b[2J\\u061c"* && $err == *"rules not checked"* &&
  $err == *"Run cos verify and the brief check (step 3 of your terms)"* && $err != *$'\e'* ]] ||
  fail "gh pr create at a failed record: exited $status: $out$err"

# At a ready head gh runs as the caller ran it: its stdin left to gh (a ledger that reads its stdin gets none of it),
# and the values gh pr view gets of the variables this test set.
mkdir -p "$tmp/wt/.cos/brief-check"
printf '# sha: %s\n## Rules\n(none)\n## Writers\n(none)\n## Deleting paths\n(none)\n' "$head" \
  >"$tmp/wt/.cos/brief-check/$head.md"
pass >"$records/$head.json"
passed "$tmp/wt" gh pr create
passed "$tmp/wt" gh pr ready
touch "$tmp/ledger-reads" "$tmp/gh-stdin"
run "$tmp/wt" gh pr create -F - <<<"the body"
[[ $status -eq 0 && $out == $'gh pr create -F - as none\nthe body' && -z $err ]] ||
  fail "gh pr create -F -: exited $status: $out$err"
rm "$tmp/ledger-reads" "$tmp/gh-stdin"
run "$tmp/wt" gh pr view 1
mv "$tmp/gh-env" "$tmp/view-env"
run "$tmp/wt" gh pr create
cmp -s "$tmp/gh-env" "$tmp/view-env" || fail "gh pr create got other values than gh pr view: $(cat "$tmp/gh-env")"
grep -qxF "PROBE=a probe" "$tmp/gh-env" || fail "gh got no PROBE: $(cat "$tmp/gh-env")"

# A hold that cannot judge lets gh run and says why in one line: the ledger fails, HEAD cannot be read, a lock call
# fails inside the readiness check, or python3 crashes.
rm "$records/$head.json"
touch "$tmp/ledger-down"
opened "ledger show lead-a failed: ledger: malformed line 3" "$tmp/wt" gh pr create
rm "$tmp/ledger-down"
touch "$tmp/ledger-hangs"
SECONDS=0
opened "timed out after 30 seconds" "$tmp/wt" gh pr create
(( SECONDS < 60 )) || fail "gh pr create waited ${SECONDS}s on a ledger that gives no answer"
rm "$tmp/ledger-hangs"
task "$tmp/unborn"
opened "HEAD" "$tmp/unborn" gh pr create
task "$tmp/wt"
opened "No locks available" "$tmp/wt" env PYTHONPATH="$tmp/fault" gh pr create
lead_path="$root/shims:$tmp/crash:$tmp/bin:$PATH"
opened "python3: crashed" "$tmp/wt" gh pr create

echo "gh-hold: ok"
