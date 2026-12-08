#!/usr/bin/env bash
# The gh shim's hold on a lead's gh pr create and gh pr ready, run as a lead runs gh: cos/shims first on PATH, then a
# stub ledger and a fake gh.
set -euo pipefail
# Git reads only the fixture's repositories: none of the caller's git variables, no global or system config and no
# template. No python writes bytecode where a caller's PYTHONPYCACHEPREFIX names: one that reads these variables
# writes none, and the check, run with -I, reads neither.
for v in $(compgen -e); do [[ $v != GIT_* ]] || unset "$v"; done
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_TEMPLATE_DIR= PYTHONDONTWRITEBYTECODE=1
unset COS_STATE XDG_STATE_HOME GH_REPO GH_TOKEN GITHUB_TOKEN COS_GH PYTHONPATH PYTHONPYCACHEPREFIX COS_HUNG_MIN
PATH=$(printf '%s\n' "$PATH" | tr : '\n' | grep -v '/cos/shims$' | paste -sd : -)
root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
fail() { echo "gh-hold: $*" >&2; exit 1; }
cd "$tmp"
export HOME="$tmp/home" STUB="$tmp" PROBE=$'a probe\non two lines' REAL_GIT
REAL_GIT=$(command -v git)

mkdir -p "$tmp/bin" "$tmp/tasks" "$tmp/checker" "$tmp/nohead" "$tmp/fault" "$tmp/normal"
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
# gh auth token --user o prints o's token. Anything else prints what ran and as whom, writes to STUB/gh-env the name
# of each variable it got and the values of those the test set, prints its stdin while STUB/gh-stdin exists, and exits
# STUB/gh-exit's status (0).
if [ "${1-} ${2-}" = "auth token" ]; then [ "${3-} ${4-}" != "--user o" ] || echo owner-tok; exit 0; fi
echo "gh${1+ }$* as ${GH_TOKEN:-none}"
awk 'BEGIN { for (k in ENVIRON) print k }' | sort >"$STUB/gh-env"
printf '%s\n' "LEDGER_AS=${LEDGER_AS-}" "PATH=$PATH" "HOME=$HOME" "PROBE=${PROBE-}" >>"$STUB/gh-env"
[ ! -e "$STUB/gh-stdin" ] || cat
exit "$(cat "$STUB/gh-exit" 2>/dev/null || echo 0)"
SH
cat >"$tmp/checker/python3" <<'SH'
#!/bin/sh
# A python3 that stands in for the checker: it notes that it ran, reads a line of its stdin while STUB/gh-stdin
# exists, prints a line on stdout and one on stderr, then exits STUB/says-exit's status, or kills itself with
# signal 9 when that is kill.
touch "$STUB/checked"
[ ! -e "$STUB/gh-stdin" ] || read -r _ || :
echo "a line"
echo "Traceback (most recent call last):" >&2
st=$(cat "$STUB/says-exit")
[ "$st" != kill ] || kill -9 $$
exit "$st"
SH
cat >"$tmp/nohead/git" <<'SH'
#!/bin/sh
# git rev-parse --verify -q HEAD prints STUB/head-says and succeeds, or, while STUB/head-err exists, prints that on
# stderr and fails, or, while STUB/head-hang exists, writes the process id that ran it to STUB/head-waiting and gives
# no answer; the rest runs git.
if [ "$*" = "rev-parse --verify -q HEAD" ]; then
  [ ! -e "$STUB/head-hang" ] || { echo "$PPID" >"$STUB/head-wait"; mv "$STUB/head-wait" "$STUB/head-waiting"; exec sleep 30; }
  [ ! -e "$STUB/head-err" ] || { cat "$STUB/head-err" >&2; exit 128; }
  cat "$STUB/head-says"; exit 0
fi
exec "$REAL_GIT" "$@"
SH
cat >"$tmp/normal/git" <<'SH'
#!/bin/sh
# A git that takes an empty GIT_DIR, GIT_WORK_TREE or GIT_COMMON_DIR as unset, as a dispatcher may.
[ -n "${GIT_DIR-}" ] || unset GIT_DIR
[ -n "${GIT_WORK_TREE-}" ] || unset GIT_WORK_TREE
[ -n "${GIT_COMMON_DIR-}" ] || unset GIT_COMMON_DIR
exec "$REAL_GIT" "$@"
SH
# Code python runs as it starts only when PYTHONPATH or site reaches it: each file leaves its name in STUB/ran, then
# fails.
for name in sitecustomize json; do
  printf 'import os\nwith open(os.path.join(os.environ["STUB"], "ran"), "a") as f:\n    f.write("%s\\n")\nraise SystemExit(5)\n' \
    "$name" >"$tmp/fault/$name.py"
done
python3 -m venv --without-pip "$tmp/venv"
cp "$tmp/fault/sitecustomize.py" "$tmp"/venv/lib/python3*/site-packages/
chmod +x "$tmp/bin/"* "$tmp/checker/python3" "$tmp/nohead/git" "$tmp/normal/git"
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
# Another checkout whose core.worktree names the task's worktree: git there finds that worktree as its root, but its
# own HEAD.
git clone -q "$tmp/repo" "$tmp/aimed"
git -C "$tmp/aimed" config core.worktree "$tmp/wt"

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
# gh pr ready are held, from a subdirectory too, on each route the shim takes to gh, under a caller's exported
# SHELLOPTS (read where /bin/sh is bash, as on macOS), and with a sitecustomize and a json module on PYTHONPATH, or a
# venv's python3 whose site-packages holds a sitecustomize, none of which runs.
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
held "$tmp/wt" env PYTHONPATH="$tmp/fault" gh pr create
held "$tmp/wt" env PATH="$root/shims:$tmp/venv/bin:$tmp/bin:$PATH" gh pr create
[[ ! -e $tmp/ran ]] || fail "the check ran what PYTHONPATH or site reached: $(cat "$tmp/ran")"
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
# repository recorded as the worktree and run in, another checkout of the repo, another checkout whose core.worktree
# names the task's worktree, and the task's worktree run with the GIT_DIR and GIT_WORK_TREE of that other checkout,
# which gh would act on.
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
passed "$tmp/aimed" gh pr create
passed "$tmp/aimed" gh pr ready
# GIT_DIR, GIT_WORK_TREE or GIT_COMMON_DIR set can point gh at another repository than the cwd's root, so gh runs
# unheld: from the task worktree with another checkout's, with another checkout's GIT_DIR alone (git then takes the
# cwd as the root), and from another checkout with the task worktree's. Set empty, each passes too, as GH_REPO does,
# under a git that takes an empty one as unset.
passed "$tmp/wt" env GIT_DIR="$tmp/repo/.git" GIT_WORK_TREE="$tmp/repo" gh pr create
passed "$tmp/wt" env GIT_DIR="$tmp/repo/.git" gh pr create
passed "$tmp/wt" env GIT_COMMON_DIR="$tmp/repo/.git" gh pr create
passed "$tmp/repo" env GIT_DIR="$wt_git" GIT_WORK_TREE="$tmp/wt" gh pr create
for v in GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GH_REPO; do
  passed "$tmp/wt" env PATH="$root/shims:$tmp/normal:$tmp/bin:$PATH" "$v=" gh pr ready
done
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

# At a ready head gh runs as the caller ran it, on each route the shim takes to gh and under a caller's exported
# SHELLOPTS too: its stdin left to gh (a ledger that reads its stdin gets none of it), and the environment gh pr view
# gets.
mkdir -p "$tmp/wt/.cos/brief-check"
printf '# sha: %s\n## Rules\n(none)\n## Writers\n(none)\n## Deleting paths\n(none)\n' "$head" \
  >"$tmp/wt/.cos/brief-check/$head.md"
pass >"$records/$head.json"
passed "$tmp/wt" gh pr create
passed "$tmp/wt" gh pr ready
passed "$tmp/wt" env SHELLOPTS=nounset gh pr create
passed "$tmp/wt" env SHELLOPTS=errexit gh pr create
passed "$tmp/wt" env GH_TOKEN=mine gh pr create
[[ $out == *" as mine" ]] || fail "gh pr create under a caller's GH_TOKEN: $out"
git -C "$tmp/wt" remote add origin git@github.com:o/r.git
passed "$tmp/wt" gh pr create
[[ $out == *" as owner-tok" ]] || fail "gh pr create at a ready head: not run as origin's owner: $out"
git -C "$tmp/wt" remote remove origin
touch "$tmp/ledger-reads" "$tmp/gh-stdin"
run "$tmp/wt" gh pr create -F - <<<"the body"
[[ $status -eq 0 && $out == $'gh pr create -F - as none\nthe body' && -z $err ]] ||
  fail "gh pr create -F -: exited $status: $out$err"
rm "$tmp/ledger-reads" "$tmp/gh-stdin"
run "$tmp/wt" gh pr view 1
mv "$tmp/gh-env" "$tmp/view-env"
run "$tmp/wt" gh pr create
cmp -s "$tmp/gh-env" "$tmp/view-env" || fail "gh pr create got another environment than gh pr view: $(diff "$tmp/view-env" "$tmp/gh-env")"
grep -qxF "PROBE=a probe" "$tmp/gh-env" || fail "gh got no PROBE: $(cat "$tmp/gh-env")"

# A check that cannot finish once the call is in scope runs gh and says why in one line: git gives no HEAD (a worktree
# with no commit, an answer that is empty or a short id, or a failure, named by git's last line on stderr, escaped),
# or a cos setting does not parse.
rm "$records/$head.json"
task "$tmp/unborn"
opened "git gave no HEAD" "$tmp/unborn" gh pr create
task "$tmp/wt"
for answer in "" "${head:0:7}"; do
  printf '%s\n' "$answer" >"$tmp/head-says"
  opened "git gave no HEAD" "$tmp/wt" env PATH="$root/shims:$tmp/nohead:$tmp/bin:$PATH" gh pr create
done
printf 'error: bad line\nfatal: bad packed-refs \e[2J\n\n' >"$tmp/head-err"
opened 'fatal: bad packed-refs \\x1b\[2J' "$tmp/wt" env PATH="$root/shims:$tmp/nohead:$tmp/bin:$PATH" gh pr create
printf 'fatal: unexpected line: interrupted\xe2\x80\xa8suffix\n' >"$tmp/head-err"
opened 'fatal: unexpected line: interrupted\\u2028suffix' "$tmp/wt" env PATH="$root/shims:$tmp/nohead:$tmp/bin:$PATH" gh pr create
printf ' \n' >"$tmp/head-err"
opened "git gave no HEAD" "$tmp/wt" env PATH="$root/shims:$tmp/nohead:$tmp/bin:$PATH" gh pr create
rm "$tmp/head-err"
# SIGINT to the check alone, while git reads HEAD, says so in one line and runs gh. gh starts with SIGINT at its
# default, as at a terminal, since a test run in the background inherits it ignored.
touch "$tmp/head-hang"
(for _ in {1..100}; do [[ -s $tmp/head-waiting ]] && exec kill -INT "$(cat "$tmp/head-waiting")"; sleep 0.1; done) &
opened "interrupted" "$tmp/wt" env PATH="$root/shims:$tmp/nohead:$tmp/bin:$PATH" python3 -I -S -c \
  'import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); os.execvp("gh", sys.argv[1:])' gh pr create
wait "$!" || fail "the check got no SIGINT"
rm "$tmp/head-hang" "$tmp/head-waiting"
opened "invalid literal for int* with base 10: 'x'" "$tmp/wt" env COS_HUNG_MIN=x gh pr create

# The shim runs the check only with LEDGER_AS set and on no stdin, shows its stdout on stderr and never its stderr, and
# refuses gh on its exit 3 alone: exit 0, 1 or 2, or a kill (which a shell may report on a line of its own), runs gh.
lead_path="$root/shims:$tmp/checker:$tmp/bin:$PATH"
passed "$tmp/wt" env LEDGER_AS= gh pr create
[[ ! -e $tmp/checked ]] || fail "the check ran with no LEDGER_AS"
for opts in "" errexit; do
  echo 3 >"$tmp/says-exit"
  run "$tmp/wt" env SHELLOPTS=$opts gh pr create
  [[ $status -eq 1 && -z $out && $err == "a line" ]] || fail "a check's exit 3 under '$opts': exited $status: $out$err"
  for st in 0 1 2 kill; do
    echo "$st" >"$tmp/says-exit"
    run "$tmp/wt" env SHELLOPTS=$opts gh pr create
    [[ $status -eq 0 && $out == "gh pr create as none" && ($err == "a line" || $st == kill && $err == $'a line\n'*) ]] ||
      fail "a check's exit $st under '$opts': exited $status: $out$err"
  done
done
touch "$tmp/gh-stdin"
run "$tmp/wt" gh pr create -F - <<<"the body"
[[ $status -eq 0 && $out == $'gh pr create -F - as none\nthe body' ]] ||
  fail "gh pr create -F - past a check that reads stdin: exited $status: $out$err"
rm "$tmp/gh-stdin"
lead_path="$root/shims:$tmp/bin:$PATH"

# The whole check answers within 30 s, the two cases at once here, each within 60 s: a ledger that gives no answer,
# before scope, runs gh with nothing printed, and a FIFO at the head's cos verify marker, after scope, runs gh with one
# line. Past 60 s the test lets a reader of the FIFO through (opened for reading and writing, which never waits), so a
# check with no bound fails here instead of hanging.
rm "$records/$head.running"
mkfifo "$records/$head.running"
SECONDS=0
(cd "$tmp/wt" && LEDGER_AS=lead-a PATH="$lead_path" gh pr create >"$tmp/fifo-out" 2>"$tmp/fifo-err") &
fifo=$!
passed "$tmp/wt" env LEDGER_AS=hang gh pr create
while kill -0 "$fifo" 2>/dev/null && (( SECONDS < 60 )); do sleep 1; done
(( SECONDS < 60 )) || : 3<>"$records/$head.running"
wait "$fifo" || fail "gh pr create at a FIFO marker exited $?: $(cat "$tmp/fifo-out" "$tmp/fifo-err")"
[[ $(cat "$tmp/fifo-out") == "gh pr create as none" &&
  $(cat "$tmp/fifo-err") == "cos: gh pr create not checked for readiness: gave no answer in 30 s" ]] ||
  fail "gh pr create at a FIFO marker: $(cat "$tmp/fifo-out" "$tmp/fifo-err")"
(( SECONDS < 60 )) || fail "the hold took ${SECONDS}s"

echo "gh-hold: ok"
