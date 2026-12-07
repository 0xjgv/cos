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

mkdir -p "$tmp/bin" "$tmp/tasks" "$tmp/checker" "$tmp/nohead" "$tmp/fault"
cat >"$tmp/bin/ledger" <<'SH'
#!/bin/sh
# ledger show --json <task> prints STUB/tasks/<task>.json, and gives no answer for a task named hang. While
# STUB/ledger-reads exists it reads a line of its stdin first, and while STUB/ledger-down exists it fails as a ledger
# it cannot read.
[ "${1-} ${2-}" = "show --json" ] || exit 2
[ -e "$STUB/ledger-reads" ] && read -r _
[ -e "$STUB/ledger-down" ] && { echo "ledger: malformed line 3" >&2; exit 1; }
[ "$3" != hang ] || exec sleep 90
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
cat >"$tmp/checker/python3" <<'SH'
#!/bin/sh
# A checker that reads a line of its stdin while STUB/gh-stdin exists, prints a line on stderr and STUB/says on
# stdout, then exits STUB/says-exit's status, or kills itself with signal 9 when that is kill.
[ ! -e "$STUB/gh-stdin" ] || read -r _ || :
echo "Traceback (most recent call last):" >&2
cat "$STUB/says"
st=$(cat "$STUB/says-exit")
[ "$st" != kill ] || kill -9 $$
exit "$st"
SH
cat >"$tmp/nohead/git" <<SH
#!/bin/sh
# git rev-parse --verify -q HEAD prints STUB/head-says and succeeds; the rest runs git.
[ "\$*" != "rev-parse --verify -q HEAD" ] || { cat "\$STUB/head-says"; exit 0; }
exec "$(command -v git)" "\$@"
SH
cat >"$tmp/fault/sitecustomize.py" <<'PY'
# A lock call that fails, as on a file system without locks.
import errno
import fcntl


def flock(fd, op):
    raise OSError(errno.ENOLCK, "No locks available")


fcntl.flock = flock
PY
chmod +x "$tmp/bin/"* "$tmp/checker/python3" "$tmp/nohead/git"
lead_path="$root/shims:$tmp/bin:$PATH"

git init -q -b main "$tmp/repo"
git -C "$tmp/repo" -c user.name=t -c user.email=t@t commit -q --allow-empty -m init
git -C "$tmp/repo" worktree add -q -b feat "$tmp/wt"
git -C "$tmp/wt" -c user.name=t -c user.email=t@t commit -q --allow-empty -m feat
head=$(git -C "$tmp/wt" rev-parse HEAD)
wt_git=$(git -C "$tmp/wt" rev-parse --absolute-git-dir)
mkdir "$tmp/wt/sub"
git clone -q --bare "$tmp/repo" "$tmp/bare.git"
git init -q "$tmp/unborn"
ln -s "$tmp/wt" "$tmp/link"

# task <worktree> [<state> [<kind> [<lead>]]]: lead-a's task as ledger show --json gives one cos start made (ledger new
# --lead lead-a -- lead-a, then ledger set with its fields), with a check field; a <lead> of - is none.
task() {
  jq -n --arg repo "$tmp/repo" --arg wt "$1" --arg state "${2-active}" --arg kind "${3-}" --arg lead "${4-lead-a}" '
    {id: "lead-a", title: "Lead a", state: $state, lead: (if $lead == "-" then null else $lead end),
     fields: ({repo: $repo, branch: "feat", worktree: $wt, check: "make test"} + if $kind == "" then {} else {kind: $kind} end),
     created: "2026-12-01T00:00:00Z", updated: "2026-12-01T00:00:00Z", history: []}' >"$tmp/tasks/lead-a.json"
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
  [[ $status -eq 1 && -z $out && $err == "gh pr "*": HEAD ${head:0:7} is not ready"*"not verified at ${head:0:7}: no record"*"Run cos verify at HEAD"* ]] ||
    fail "${*:2} in ${1#"$tmp"/}: exited $status: $out$err"
}
# passed <dir> <command...>: gh ran with the arguments given, and nothing reached stderr.
passed() {
  run "$@"
  local args=("${@:2}")
  while [[ ${args[0]} != gh ]]; do args=("${args[@]:1}"); done
  [[ $status -eq 0 && $out == "${args[*]} as "* && -z $err ]] || fail "${*:2} in ${1#"$tmp"/}: exited $status: $out$err"
}
# opened <cause> <dir> <command...>: gh pr create ran, and stderr is the one line that says it was not checked, for a
# cause that matches the pattern given.
opened() {
  local cause=$1
  shift
  run "$@"
  [[ $status -eq 0 && $out == "gh pr create as none" && $err == "cos: gh pr create not checked for readiness: "$cause &&
    $err != *$'\n'* ]] || fail "${*:2} in ${1#"$tmp"/}: exited $status: $out$err"
}

# In its task's worktree, at a head with no cos verify record, gh pr create (draft too), gh pr new and a bare
# gh pr ready are held, from a subdirectory too, on each route the shim takes to gh, and under a caller's exported
# SHELLOPTS (read where /bin/sh is bash, as on macOS).
task "$tmp/wt"
held "$tmp/wt" gh pr create
held "$tmp/wt/sub" gh pr create --draft --title x
held "$tmp/wt" gh pr new
held "$tmp/wt" gh pr ready
[[ $err == "gh pr ready: "* ]] || fail "gh pr ready's refusal does not name it: $err"
held "$tmp/wt" env SHELLOPTS=nounset gh pr create
held "$tmp/wt" env SHELLOPTS=errexit gh pr create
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
# Under a caller's exported SHELLOPTS a bare gh, gh version and gh auth status reach gh.
for opts in nounset errexit; do
  for args in "" version "auth status"; do
    read -ra argv_ <<<"$args"
    passed "$tmp/wt" env SHELLOPTS=$opts gh ${argv_[@]+"${argv_[@]}"}
  done
done

# Out of scope gh runs and nothing is printed: no LEDGER_AS, a name the ledger does not know, a ledger that fails, a
# task whose lead is another or none or whose id is another, a task done, dropped, in a state the ledger does not have
# or in none, a request that carries a check and a worktree, a relative worktree run from the folder it names, a bare
# repository recorded as the worktree and run in, another checkout of the repo, and the task's worktree run with the
# GIT_DIR and GIT_WORK_TREE of that other checkout, which gh would act on.
passed "$tmp/wt" env LEDGER_AS= gh pr create
passed "$tmp/wt" env LEDGER_AS=lead-b gh pr create
touch "$tmp/ledger-down"
passed "$tmp/wt" gh pr create
rm "$tmp/ledger-down"
task "$tmp/wt" active "" lead-b
passed "$tmp/wt" gh pr create
task "$tmp/wt" active "" -
passed "$tmp/wt" gh pr create
task "$tmp/wt"
jq '.id = "lead-b"' "$tmp/tasks/lead-a.json" >"$tmp/other-id.json"
mv "$tmp/other-id.json" "$tmp/tasks/lead-a.json"
passed "$tmp/wt" gh pr create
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
# GIT_DIR, GIT_WORK_TREE or GIT_COMMON_DIR set can point gh at another repository than the cwd's root, so gh runs
# unheld: from the task worktree with another checkout's, with another checkout's GIT_DIR alone (git then takes the
# cwd as the root), and from another checkout with the task worktree's.
passed "$tmp/wt" env GIT_DIR="$tmp/repo/.git" GIT_WORK_TREE="$tmp/repo" gh pr create
passed "$tmp/wt" env GIT_DIR="$tmp/repo/.git" gh pr create
passed "$tmp/wt" env GIT_COMMON_DIR="$tmp/repo/.git" gh pr create
passed "$tmp/repo" env GIT_DIR="$wt_git" GIT_WORK_TREE="$tmp/wt" gh pr create
# A worktree recorded through a symlink names the same folder.
task "$tmp/link"
held "$tmp/wt" gh pr create
# A cos setting that does not parse is the hold's concern only once it checks a head: with no LEDGER_AS, help asked
# for and out of scope, gh runs and nothing is printed.
task "$tmp/wt"
passed "$tmp/wt" env LEDGER_AS= COS_HUNG_MIN=x gh pr create --help
passed "$tmp/wt" env COS_HUNG_MIN=x gh pr create --help
passed "$tmp/repo" env COS_HUNG_MIN=x gh pr create

# A task with a brief is held until a brief check at the head reads clean: the refusal names each gate that fails and
# what to run for it, with a character from a record that does not print shown escaped.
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

# At a ready head gh runs as the caller ran it, under a caller's exported SHELLOPTS too: its stdin left to gh (a ledger
# that reads its stdin gets none of it), and the values gh pr view gets of the variables this test set.
mkdir -p "$tmp/wt/.cos/brief-check"
printf '# sha: %s\n## Rules\n(none)\n## Writers\n(none)\n## Deleting paths\n(none)\n' "$head" \
  >"$tmp/wt/.cos/brief-check/$head.md"
pass >"$records/$head.json"
passed "$tmp/wt" gh pr create
passed "$tmp/wt" gh pr ready
passed "$tmp/wt" env SHELLOPTS=nounset gh pr create
passed "$tmp/wt" env SHELLOPTS=errexit gh pr create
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

# A check that cannot finish once the call is in scope runs gh and says why in one line: git gives no HEAD (a worktree
# with no commit, an answer that is empty or a short id), a lock call fails inside the readiness check, or a cos
# setting does not parse.
rm "$records/$head.json"
task "$tmp/unborn"
opened "git gave no HEAD" "$tmp/unborn" gh pr create
task "$tmp/wt"
for answer in "" "${head:0:7}"; do
  printf '%s\n' "$answer" >"$tmp/head-says"
  opened "git gave no HEAD" "$tmp/wt" env PATH="$root/shims:$tmp/nohead:$tmp/bin:$PATH" gh pr create
done
opened "*No locks available" "$tmp/wt" env PYTHONPATH="$tmp/fault" gh pr create
opened "invalid literal for int* with base 10: 'x'" "$tmp/wt" env COS_HUNG_MIN=x gh pr create

# The shim runs the checker only with LEDGER_AS set, gives it none of gh's stdin, never shows its stderr, and takes a
# refusal only as its stdout says it after scope, `held` then its lines, with exit 3. ok, or anything before scope
# (nothing, a held, a crash, exit 3), runs gh with nothing printed; error <cause> runs gh and names the cause; scope
# then no verdict, or a held without exit 3, runs gh and names the exit status or signal.
lead_path="$root/shims:$tmp/checker:$tmp/bin:$PATH"
# says <exit> <line...>: the checker prints those lines, then exits so.
says() {
  : >"$tmp/says"
  [[ $# -lt 2 ]] || printf '%s\n' "${@:2}" >"$tmp/says"
  echo "$1" >"$tmp/says-exit"
}
says 3
passed "$tmp/wt" gh pr create
says 1
passed "$tmp/wt" gh pr create
passed "$tmp/wt" env SHELLOPTS=errexit gh pr create
says 3 held "x: refused"
passed "$tmp/wt" gh pr create
says 0 scope ok
passed "$tmp/wt" gh pr create
touch "$tmp/gh-stdin"
run "$tmp/wt" gh pr create -F - <<<"the body"
[[ $status -eq 0 && $out == $'gh pr create -F - as none\nthe body' && -z $err ]] ||
  fail "gh pr create -F - past a checker that reads stdin: exited $status: $out$err"
rm "$tmp/gh-stdin"
says 3 scope held "x: refused" "  y"
run "$tmp/wt" gh pr create
[[ $status -eq 1 && -z $out && $err == $'x: refused\n  y' ]] || fail "a held verdict: exited $status: $out$err"
passed "$tmp/wt" env LEDGER_AS= gh pr create
says 0 scope "error the ledger is gone"
opened "the ledger is gone" "$tmp/wt" gh pr create
says 3 scope
opened "the check exited 3 without a verdict" "$tmp/wt" gh pr create
says 1 scope held "x: refused"
opened "the check exited 1 without a verdict" "$tmp/wt" gh pr create
says 1 scope
opened "the check exited 1 without a verdict" "$tmp/wt" gh pr create
opened "the check exited 1 without a verdict" "$tmp/wt" env SHELLOPTS=errexit gh pr create
says kill scope
opened "the check was killed by signal 9" "$tmp/wt" gh pr create
lead_path="$root/shims:$tmp/bin:$PATH"

# The whole check answers within 30 s, the two cases at once here, each within 60 s: a ledger that gives no answer,
# before scope, runs gh with nothing printed, and a FIFO at the head's cos verify marker, after scope, runs gh with one
# line.
rm "$records/$head.running"
mkfifo "$records/$head.running"
SECONDS=0
(cd "$tmp/wt" && LEDGER_AS=lead-a PATH="$lead_path" gh pr create >"$tmp/fifo-out" 2>"$tmp/fifo-err") &
fifo=$!
passed "$tmp/wt" env LEDGER_AS=hang gh pr create
wait "$fifo" || fail "gh pr create at a FIFO marker exited $?: $(cat "$tmp/fifo-out" "$tmp/fifo-err")"
[[ $(cat "$tmp/fifo-out") == "gh pr create as none" &&
  $(cat "$tmp/fifo-err") == "cos: gh pr create not checked for readiness: gave no answer in 30 s" ]] ||
  fail "gh pr create at a FIFO marker: $(cat "$tmp/fifo-out" "$tmp/fifo-err")"
(( SECONDS < 60 )) || fail "the hold took ${SECONDS}s"

echo "gh-hold: ok"
