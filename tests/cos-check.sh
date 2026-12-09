#!/usr/bin/env bash
set -euo pipefail
unset LEDGER_DIR LEDGER_AS

root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/cos-check-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
trap 'rm -rf "$tmp"' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

mkdir -p "$tmp/bin"
cat >"$tmp/bin/ledger" <<'SH'
#!/bin/sh
[ "$1 $2" = "show --json" ] && jq -e --arg t "$3" 'select(.id == $t)' "$STUB/task.json" 2>/dev/null && exit
echo '{"error": "unknown_task"}'; exit 1
SH
chmod +x "$tmp/bin/"*
export PATH="$tmp/bin:$PATH" STUB="$tmp"

# The worktree: one commit, and .cos/ not excluded, as before a lead writes its evidence.
wt="$tmp/work tree"
g() { git -C "$wt" -c commit.gpgsign=false -c user.name=t -c user.email=t@t "$@"; }
git init -q "$wt"
echo one >"$wt/file"
g add file
g commit -q -m one
sha=$(g rev-parse HEAD)
tree=$(g rev-parse 'HEAD^{tree}')
logs="$wt/.cos/check"
log="$logs/$sha.log"

task() {  # task <check>: task a in the worktree, with that check (none when empty)
  jq -n --arg wt "$wt" --arg c "$1" \
    '{id: "a", state: "active", fields: ({worktree: $wt} + if $c == "" then {} else {check: $c} end)}' >"$tmp/task.json"
}
run() {  # run [args]: sets out, err and status
  status=0
  out=$("$root/bin/check.py" "$@" 2>"$tmp/err") || status=$?
  err=$(cat "$tmp/err")
}
footer() { tail -n 1 "$log" | grep -Eqx "# exit: $1 wall_seconds: [0-9]+"; }
refuses() {  # refuses <label> <stderr> [args]: exit 1, that stderr, no log written
  local label=$1 want=$2; shift 2
  rm -rf "$wt/.cos"
  run "$@"
  [[ $status -eq 1 ]] || fail "$label: exited $status"
  [[ -z $out ]] || fail "$label: stdout '$out'"
  [[ $err == "$want" ]] || fail "$label: stderr '$err', want '$want'"
  [[ ! -e $logs ]] || fail "$label: wrote $(ls -A "$logs")"
}

# A pass: the header, the command's output and stderr from the worktree root, the footer.
task 'pwd; echo out; echo err >&2'
run a
[[ $status -eq 0 ]] || fail "pass: exited $status: $err"
[[ $out =~ ^exit\ 0\ at\ ${sha:0:7}\ in\ [0-9]+s:\ (.*)$ && ${BASH_REMATCH[1]} == "$log" ]] || fail "pass: stdout '$out'"
[[ $(sed -n 1,4p "$log") == "# sha: $sha
# tree: $tree
# command: pwd; echo out; echo err >&2
# host: $(uname -srm)" ]] || fail "pass: header $(cat "$log")"
sed -n 5p "$log" | grep -Eqx '# started: [0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z' ||
  fail "pass: started $(sed -n 5p "$log")"
[[ $(sed -n 6,8p "$log") == "$wt
out
err" ]] || fail "pass: output $(cat "$log")"
footer 0 || fail "pass: footer $(cat "$log")"
[[ $(wc -l <"$log") -eq 9 ]] || fail "pass: $(wc -l <"$log") lines"
[[ $(ls -A "$logs") == "$sha.log" ]] || fail "pass: left $(ls -A "$logs")"
# It excludes .cos/ from git itself, so the log neither dirties the tree nor lands in the lead's next commit.
grep -qxF .cos/ "$wt/.git/info/exclude" || fail "pass: .cos/ not excluded: $(cat "$wt/.git/info/exclude")"
[[ -z $(g status --porcelain) ]] || fail "pass: left the tree dirty: $(g status --porcelain)"

# LEDGER_AS names the task when none is given; the log it left does not make the worktree dirty.
status=0
out=$(LEDGER_AS=a "$root/bin/check.py" 2>&1) || status=$?
[[ $status -eq 0 && $out == "exit 0 at ${sha:0:7} in "*"s: $log" ]] || fail "LEDGER_AS: exited $status: '$out'"

# A failure: the check's own exit, a pipeline's too.
task 'echo bad; exit 3'
run a
[[ $status -eq 3 && $out == "exit 3 at ${sha:0:7} in "*"s: $log" ]] || fail "exit 3: exited $status: '$out'"
footer 3 || fail "exit 3: footer $(cat "$log")"
task 'false | cat'
run a
[[ $status -eq 1 ]] || fail "pipeline: exited $status"
footer 1 || fail "pipeline: footer $(cat "$log")"

# A check killed by a signal is a failure.
task 'kill -TERM $$'
run a
[[ $status -eq 143 ]] || fail "killed check: exited $status"
footer 143 || fail "killed check: footer $(cat "$log")"

# cos check killed mid-run leaves no log at the SHA and no temp file.
rm -rf "$wt/.cos" "$tmp/child"
task 'echo $$ >"$STUB/child"; exec sleep 30'
"$root/bin/check.py" a >/dev/null 2>&1 &
pid=$!
for _ in {1..50}; do [[ -s $tmp/child ]] && break; sleep 0.1; done
[[ -s $tmp/child ]] || fail "killed cos check: the check never started"
{ kill -TERM "$pid"; wait "$pid"; } 2>/dev/null || true
kill "$(cat "$tmp/child")" 2>/dev/null || true
[[ ! -e $log ]] || fail "killed cos check: wrote $(cat "$log")"
[[ -z $(ls -A "$logs") ]] || fail "killed cos check: left $(ls -A "$logs")"

# A check that changes the worktree: the log is kept, marked failed, and the exit is 1.
task 'echo edited >>file'
rm -rf "$wt/.cos"
run a
[[ $status -eq 1 ]] || fail "edits a file: exited $status"
[[ $err == "cos-check: a: the check left $wt dirty, so ${sha:0:7} is not what it checked" ]] || fail "edits a file: stderr '$err'"
footer 1 || fail "edits a file: footer $(cat "$log")"
g checkout -q -- file
task 'git -c commit.gpgsign=false -c user.name=t -c user.email=t@t commit -q --allow-empty -m moved'
run a
[[ $status -eq 1 ]] || fail "moves HEAD: exited $status"
[[ $err == "cos-check: a: the check moved HEAD from ${sha:0:7} to $(g rev-parse --short=7 HEAD)" ]] || fail "moves HEAD: stderr '$err'"
footer 1 || fail "moves HEAD: footer $(cat "$log")"
g reset -q --hard "$sha"
# A check that leaves the index unreadable: git status cannot say the tree is clean, so the log is marked failed too.
task 'echo ran; printf garbage >.git/index'
run a
[[ $status -eq 1 ]] || fail "breaks the index: exited $status"
[[ $err == "cos-check: a: git status failed in $wt after the check (fatal: "*"), so ${sha:0:7} may not be what it checked" ]] ||
  fail "breaks the index: stderr '$err'"
grep -qx "# failed: git status failed in $wt after the check (fatal: .*), so ${sha:0:7} may not be what it checked" "$log" ||
  fail "breaks the index: log $(cat "$log")"
footer 1 || fail "breaks the index: footer $(cat "$log")"
rm "$wt/.git/index" && g reset -q --hard "$sha"

# The check reads no input: cos check gives it /dev/null as stdin.
task 'if read -r line; then echo "read $line"; exit 5; fi'
run a <<<"input"
[[ $status -eq 0 ]] || fail "stdin: exited $status: $(cat "$log")"

# Refusals: no log written.
task 'echo ran'
echo two >"$wt/file"
refuses "dirty" "cos-check: a: $wt has uncommitted changes: commit first" a
g checkout -q -- file
touch "$wt/new"
refuses "untracked file" "cos-check: a: $wt has uncommitted changes: commit first" a
g config status.showUntrackedFiles no
refuses "untracked file, status.showUntrackedFiles=no" "cos-check: a: $wt has uncommitted changes: commit first" a
g config --unset status.showUntrackedFiles
rm "$wt/new"
# A worktree git status cannot read is not a clean one: its cause, then the refusal, and the check never runs.
task 'echo ran >"$STUB/ran"'
printf garbage >"$wt/.git/index"
rm -rf "$wt/.cos"
run a
[[ $status -eq 1 && -z $out ]] || fail "status unreadable: exited $status, stdout '$out'"
[[ $(sed -n 1p <<<"$err") == "fatal: "* && $(sed -n 2p <<<"$err") == "cos-check: a: git status failed in $wt, so the check did not run" &&
   $(wc -l <<<"$err") -eq 2 ]] || fail "status unreadable: stderr '$err'"
[[ ! -e $logs && ! -e $tmp/ran ]] || fail "status unreadable: the check ran or left a log: $(ls -A "$wt/.cos" "$tmp")"
rm "$wt/.git/index" && g reset -q --hard "$sha"
task 'echo ran'
task ''
refuses "no check field" "cos-check: a: no check field: cos start --check \"<cmd>\", or ledger set a check=<cmd>" a
jq -n '{id: "a", state: "active", fields: {check: "echo ran"}}' >"$tmp/task.json"
refuses "no worktree field" "cos-check: a: no worktree field" a
jq -n --arg wt "$tmp/gone" '{id: "a", state: "active", fields: {check: "echo ran", worktree: $wt}}' >"$tmp/task.json"
refuses "worktree gone" "cos-check: a: $tmp/gone is not a git worktree with a commit" a
# A refusal an OSError causes names it on the line before.
task 'echo ran'
rm -rf "$wt/.cos"
mkdir "$wt/.cos" && touch "$wt/.cos/check"
run a
[[ $status -eq 1 && -z $out ]] || fail "check dir a file: exited $status, stdout '$out'"
[[ $(sed -n 1p <<<"$err") == "[Errno 17] File exists: "* && $(sed -n 2p <<<"$err") == "cos-check: a: cannot create $logs" &&
   $(wc -l <<<"$err") -eq 2 ]] || fail "check dir a file: stderr '$err'"
task 'echo ran'
refuses "unknown task" "cos-check: b: no open task" b
jq '.state = "done"' "$tmp/task.json" >"$tmp/t" && mv "$tmp/t" "$tmp/task.json"
refuses "done task" "cos-check: a: no open task" a
task 'echo ran'
refuses "no task" "cos-check: usage: cos check [<task>]"
refuses "two tasks" "cos-check: usage: cos check [<task>]" a b
echo "cos-check: ok"
