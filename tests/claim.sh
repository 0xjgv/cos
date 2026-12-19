#!/usr/bin/env bash
set -euo pipefail
unset LEDGER_DIR LEDGER_AS CLAUDE_CODE_SESSION_ID

root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/cos-claim-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
holder= procs=
trap '[[ -z $holder ]] || { kill "$holder"; wait "$holder"; } 2>/dev/null || true
      [[ -z $procs ]] || kill $procs 2>/dev/null || true; rm -rf "$tmp"' EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

# The hooks keep their state in $COS_STATE/wakes.db and reach no network: reason-network is a stub that logs each
# call, which no hook makes.
export COS_STATE=$tmp/state
mkdir -p "$tmp/state"
echo '{"reason": "m", "person": "m-person", "rex": null}' >"$tmp/state/machine.json"
printf '#!/bin/sh\necho "$*" >>"%s/reason.log"\n' "$tmp" >"$tmp/reason-network"
chmod +x "$tmp/reason-network"
export REASON_NETWORK=$tmp/reason-network REX_BLOCK=block:pane-1
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
branch=juan/Feat-1
mkdir -p "$tmp/remotes/github.com/O" "$tmp/remotes/github.com-work/O" "$tmp/remotes/gitlab.com/O" "$tmp/elsewhere"
git init -q --bare "$tmp/remotes/github.com/O/R.git"
git init -q --bare "$tmp/remotes/github.com-work/O/R.git"
git init -q --bare "$tmp/remotes/gitlab.com/O/R.git"
git -C "$tmp/remotes/github.com/O/R.git" config receive.advertisePushOptions true
git init -q -b main "$tmp/wt"
git -C "$tmp/wt" commit -q --allow-empty -m init
git -C "$tmp/wt" remote add origin "$tmp/remotes/github.com/O/R.git"
git -C "$tmp/wt" remote add lab "$tmp/remotes/gitlab.com/O/R.git"
git -C "$tmp/wt" remote add work "$tmp/remotes/github.com-work/O/R.git"
git -C "$tmp/wt" checkout -q -b "$branch"
git -C "$tmp/wt" commit -q --allow-empty -m one

# docs: every row of $COS_STATE/wakes.db as one JSON object keyed "<kind> <key>"; {} with no file.
docs() {
  python3 - "$COS_STATE/wakes.db" <<'PY'
import json, os, sqlite3, sys
found = {}
if os.path.exists(sys.argv[1]):
    found = {f"{kind} {key}": json.loads(doc)
             for kind, key, doc in sqlite3.connect(sys.argv[1]).execute("SELECT kind, key, doc FROM docs")}
print(json.dumps(found, sort_keys=True))
PY
}
# seed <JSON [[kind, key, doc], ...]>: those rows written through wakes.py, as the loop writes them.
seed() {
  python3 - "$root/bin" "$1" <<'PY'
import json, sys
sys.path.insert(0, sys.argv[1])
import wakes
with wakes.write() as tx:
    for kind, key, doc in json.loads(sys.argv[2]):
        tx.put(kind, key, doc)
PY
}
snap() { docs >"$tmp/docs"; }
unchanged() { [[ $(docs) == "$(cat "$tmp/docs")" ]] || fail "$1: wakes.db changed: $(docs)"; }
snap
hook() {
  local label=$1 sid=$2 cwd=$3 command=$4 out
  (cd "$cwd" && bash -c "$command") >/dev/null 2>&1 || true
  out=$(jq -nc --arg s "$sid" --arg c "$cwd" --arg cmd "$command" \
    '{hook_event_name: "PostToolUse", tool_name: "Bash", cwd: $c, tool_input: {command: $cmd}}
     + if $s == "" then {} else {session_id: $s} end' | python3 "$root/bin/claim.py" 2>&1) ||
    fail "$label: hook exited $?"
  [[ -z $out ]] || fail "$label: hook printed '$out'"
}
# subscribed <label> <conv> <branch> [<the hook's cwd> [<pane>]]: wakes.db changed, and its row for the branch holds
# the session's entry with its push of the branch's head.
subscribed() {
  local label=$1 conv=claude-code:$2 dst=$3 cwd=${4:-$tmp/wt} pane=${5-block:pane-1}
  [[ $(docs) != "$(cat "$tmp/docs")" ]] || fail "$label: wakes.db did not change"
  docs | jq -e --arg k "Branch o/r $dst" --arg c "$conv" --arg wt "$tmp/wt" \
    --arg sha "$(git -C "$tmp/wt" rev-parse "$dst")" --arg cwd "$cwd" --arg pane "$pane" \
    '[.[$k].subscribers[] | select(.conv == $c)] | length == 1 and (.[0] | (.push.at | type) == "number"
       and del(.push.at, .since) == {conv: $c, address: "", worktree: $wt, via: "push", pane: $pane, cwd: $cwd,
                                    status: "active", push: {sha: $sha}, offline: null})' >/dev/null ||
    fail "$label: wakes.db $(docs | jq -c --arg k "Branch o/r $dst" '.[$k]')"
  snap
}

hook "cd, then push, from another cwd" s-1 "$tmp/elsewhere" "echo canary-7f3 && cd '$tmp/wt' && git push origin $branch"
subscribed "cd, then push, from another cwd" s-1 "$branch" "$tmp/elsewhere"
! grep -rq canary-7f3 "$tmp/state" || fail "the command text was stored"

git -C "$tmp/wt" commit -q --allow-empty -m two
git -C "$tmp/wt" branch -q -u "origin/$branch"
CLAUDE_CODE_SESSION_ID=s-2 hook "git -C, no refspec, session id from the environment" "" "$tmp/elsewhere" "git -C '$tmp/wt' push"
subscribed "git -C push, a second session's push" s-2 "$branch" "$tmp/elsewhere"
docs | jq -e --arg k "Branch o/r $branch" '[.[$k].subscribers[].conv] == ["claude-code:s-1", "claude-code:s-2"]' >/dev/null ||
  fail "a second session's push did not join the first's: $(docs)"

# A clean tree: the stash is a no-op, or refused under a lead's cos/shims; the hook sees the same either way.
hook "git stash push" s-3 "$tmp/wt" "git stash push -q"
unchanged "git stash push"

git -C "$tmp/wt" reset -q --hard HEAD~1
git -C "$tmp/wt" commit -q --allow-empty -m other-line
hook "failed push after another session's push" s-4 "$tmp/wt" "git push origin $branch; echo done"
unchanged "failed push"
git -C "$tmp/wt" checkout -q -b never-pushed
hook "failed push of a new branch" s-4 "$tmp/wt" "git push nowhere never-pushed; true"
unchanged "failed push of a new branch"

git -C "$tmp/wt" checkout -q "$branch"
git -C "$tmp/wt" reset -q --hard "origin/$branch"
git -C "$tmp/wt" commit -q --allow-empty -m three
export GIT_COMMITTER_DATE="@$(( $(date +%s) - 700 )) +0000"
hook "stale push" s-5 "$tmp/wt" "git push origin HEAD"
unset GIT_COMMITTER_DATE
unchanged "stale reflog"

git -C "$tmp/wt" commit -q --allow-empty -m four
hook "push HEAD:refs/heads/<branch> with options" s-6 "$tmp/wt" "git -c core.x=1 push --force-with-lease -o ci.skip origin HEAD:refs/heads/$branch"
subscribed "refspec with dst" s-6 "$branch"
hook "another session's no-op push of the same commit" s-8 "$tmp/wt" "git push origin $branch; true"
unchanged "no-op push of a pushed commit"
hook "another session's failed push of the same commit" s-8 "$tmp/wt" "git push nowhere-remote $branch; git push origin $branch; true"
unchanged "failed push of a pushed commit"

for bad in 'not json' '{"session_id": "s-7", "cwd": "/nonexistent", "tool_input": {"command": "git push"}}' \
           '{"session_id": "bad id", "cwd": "'"$tmp/wt"'", "tool_input": {"command": "git push origin HEAD"}}' \
           '{"session_id": "s-7", "cwd": "'"$tmp/wt"'", "tool_input": {"command": "git push \"unbalanced"}}' \
           '{"hook_event_name": "PreToolUse", "session_id": "s-7", "tool_name": "Edit", "tool_input": {"file_path": "x"}}' \
           '{"hook_event_name": "PostToolUse", "session_id": "s-7", "cwd": "'"$tmp/wt"'", "tool_name": "Edit", "tool_input": {"file_path": "x"}}'; do
  out=$(printf '%s' "$bad" | python3 "$root/bin/claim.py" 2>&1) || fail "bad payload: exited $?: $bad"
  [[ -z $out ]] || fail "bad payload printed '$out': $bad"
done
unchanged "bad payloads"
# A hook that raises still exits 0 and prints nothing, but leaves its traceback: only the payload that is not JSON raises.
grep -q "^[0-9T:-]*Z cos claim-hook: Traceback" "$tmp/state/.sessions/hook.log" &&
  [[ $(grep -c "cos claim-hook: " "$tmp/state/.sessions/hook.log") == 1 ]] &&
  tail -n 1 "$tmp/state/.sessions/hook.log" | grep -q "^json.decoder.JSONDecodeError: " ||
  fail "a hook that raises: hook.log '$(cat "$tmp/state/.sessions/hook.log" 2>/dev/null)'"
rm "$tmp/state/.sessions/hook.log"

git -C "$tmp/wt" commit -q --allow-empty -m five
hook "a non-GitHub remote" s-6 "$tmp/wt" "git push lab $branch"
unchanged "a non-GitHub remote"
hook "an ssh-alias GitHub remote" s-6 "$tmp/wt" "git push work $branch"
subscribed "an ssh-alias GitHub remote" s-6 "$branch"

git -C "$tmp/wt" checkout -q main
git -C "$tmp/wt" commit -q --allow-empty -m on-main
hook "main, with no origin/HEAD" s-6 "$tmp/wt" "git push origin main"
unchanged "main, with no origin/HEAD"
git -C "$tmp/wt" checkout -q -b trunk
git -C "$tmp/wt" push -q origin trunk
git -C "$tmp/wt" symbolic-ref refs/remotes/origin/HEAD refs/remotes/origin/trunk
git -C "$tmp/wt" commit -q --allow-empty -m on-trunk
hook "the default branch origin/HEAD names" s-6 "$tmp/wt" "git push origin trunk"
unchanged "the default branch origin/HEAD names"
git -C "$tmp/wt" checkout -q main
git -C "$tmp/wt" commit -q --allow-empty -m main-again
(unset REX_BLOCK; hook "main, once origin/HEAD names another default" s-6 "$tmp/wt" "git push origin main")
subscribed "main, not the default, no pane" s-6 main "$tmp/wt" ""

git -C "$tmp/wt" checkout -q "$branch"
git -C "$tmp/wt" commit -q --allow-empty -m lead
LEDGER_DIR=$tmp/state/cos-x LEDGER_AS=a-lead hook "a lead's push" s-10 "$tmp/wt" "git push origin $branch"
subscribed "a lead's push subscribes its conversation, as any session's" s-10 "$branch"
hook "a push on the line after a heredoc commit" s-11 "$tmp/wt" "git commit -q --allow-empty -F - <<'EOF'
fix: the reader's claim

it's renewed
EOF
git push -q origin $branch && git rev-parse HEAD"
subscribed "a push on the line after a heredoc commit" s-11 "$branch"
git -C "$tmp/wt" commit -q --allow-empty -m multi-line
hook "a push on a later line, after a comment, continued" s-12 "$tmp/wt" "set -e
git rev-parse HEAD  # it's the head
git push -q origin \\
  $branch 2>&1 | tail -2"
subscribed "a push on a later line, after a comment, continued" s-12 "$branch"
git -C "$tmp/wt" commit -q --allow-empty -m heredoc-cd
hook "a push after a heredoc whose body says cd" s-13 "$tmp/wt" "cat >/dev/null <<'EOF'
cd /nonexistent/example
EOF
true && git push -q origin $branch"
subscribed "a push after a heredoc whose body says cd" s-13 "$branch"
hook "a push after a commit whose heredoc message says cd" s-14 "$tmp/wt" "git commit -q --allow-empty -m \"\$(cat <<'DOC'
cd /nonexistent/example
DOC
)\"
git push -q origin $branch"
subscribed "a push after a commit whose heredoc message says cd" s-14 "$branch"
git -C "$tmp/wt" commit -q --allow-empty -m six
mkdir -p "$tmp/broken/wakes.db"
COS_STATE=$tmp/broken hook "wakes.db cannot be opened" s-9 "$tmp/wt" "git push origin $branch"
[[ $(grep -c . "$tmp/broken/.sessions/hook.log") == 1 ]] &&
  grep -qxE "[0-9T:-]+Z claude-code:s-9 o/r $branch $(git -C "$tmp/wt" rev-parse HEAD): $tmp/broken/wakes.db: unable to open database file" \
    "$tmp/broken/.sessions/hook.log" || fail "wakes.db cannot be opened: hook.log '$(cat "$tmp/broken/.sessions/hook.log" 2>/dev/null)'"
unchanged "a push whose wakes.db cannot be opened"
[[ ! -e $tmp/reason.log ]] || fail "a push hook ran reason-network: $(cat "$tmp/reason.log")"

export COS_STATE=$tmp/session-state
mkdir -p "$COS_STATE" "$tmp/resumed-in"
u=https://github.com/o/r/pull/
seed "$(jq -nc --arg u "$u" '
  def e(c; st): {conv: ("claude-code:" + c), status: st, via: "watch", worktree: "/w", pane: "block:old", cwd: "/old"};
  def wake: {key: "aaaaaaa/ci-failed", packet: "WAKE ci-failed · PR #2"};
  [["PR", $u + "1", {subscribers: [e("s-1"; "active"), e("s-2"; "offline")], owner: "claude-code:s-1"}],
   ["PR", $u + "2", {subscribers: [e("s-1"; "offline")], missed: wake, wake: wake}],
   ["PR", $u + "3", {subscribers: [e("s-1"; "declined")]}],
   ["PR", $u + "4", {subscribers: [e("s-10"; "active")]}],
   ["PR", $u + "6", {subscribers: [e("s-1"; "offline")]}]]')"
snap
# session: runs the hook and writes its run time, spawn to exit, to $tmp/took; no python3 start of this script is in it.
# With HOOK_S exported, a hook still running after that many seconds is killed and exits 124.
session() {
  local label=$1 payload=$2 want=$3 out; shift 3
  rm -f "$tmp/took"
  out=$(printf '%s' "$payload" | python3 -c 'import os, subprocess, sys, time
t = time.monotonic()
try:
    rc = subprocess.run(sys.argv[2:], timeout=float(os.environ["HOOK_S"]) if "HOOK_S" in os.environ else None).returncode
except subprocess.TimeoutExpired:
    rc = 124
open(sys.argv[1], "w").write(f"{time.monotonic() - t:.3f}"); sys.exit(rc)' "$tmp/took" python3 "$root/bin/claim.py" "$@" 2>&1) ||
    fail "$label: hook exited $?"
  [[ $out == "$want" ]] || fail "$label: hook printed '$out', want '$want'"
}

ended=$COS_STATE/.sessions/ended/claude-code:s-1
session "SessionEnd, hung up" '{"hook_event_name": "SessionEnd", "session_id": "s-1", "reason": "other"}' ""
[[ ! -e $ended ]] || fail "a hangup's SessionEnd (reason other) records a clean end"
unchanged "a hangup's SessionEnd (reason other), on the PR the session owns, hands its wakes on"
session "SessionEnd" '{"hook_event_name": "SessionEnd", "session_id": "s-1", "reason": "prompt_input_exit"}' ""
docs | jq -e --slurpfile was "$tmp/docs" --arg u "$u" '
  .["PR " + $u + "1"] as $one | $one.subscribers[0].offline.why == "session ended"
  and [$one.subscribers[] | .status] == ["offline", "offline"] and ($one | has("owner") | not)
  and del(.["PR " + $u + "1"]) == ($was[0] | del(.["PR " + $u + "1"]))' >/dev/null ||
  fail "SessionEnd takes the session off only the PR where it is active, and gives up owning it: $(docs)"
[[ $(cat "$ended" 2>/dev/null) == prompt_input_exit ]] || fail "SessionEnd records no clean end at $ended"
session "SessionStart resume" '{"hook_event_name": "SessionStart", "session_id": "s-1", "source": "resume", "cwd": "'"$tmp/resumed-in"'"}' \
  "cos: a WAKE for ${u}2 came while this session was closed:
WAKE ci-failed · PR #2
You own this wake. Next if you don't answer: none.
Nothing to push? Answer with cos ack ${u}2 \"<why>\"; add --ask to put a question to your human.
cos unwatch ${u}2 stops these."
docs | jq -e --arg u "$u" --arg cwd "$tmp/resumed-in" '
  def me(n): .["PR " + $u + n].subscribers[] | select(.conv == "claude-code:s-1");
  [me("1", "2", "6") | .status == "active" and .offline == null and .pane == "block:pane-1" and .cwd == $cwd]
    == [true, true, true]
  and (me("3") | .status == "declined" and .pane == "block:old")
  and (.["PR " + $u + "4"].subscribers[0].pane == "block:old")
  and (.["PR " + $u + "2"] | .owner == "claude-code:s-1" and (has("missed") | not)
       and .pending.phase == "delivered" and .pending.started == true and .pending.key == "aaaaaaa/ci-failed")' >/dev/null ||
  fail "SessionStart resume puts the session back where it was listed, at its pane and cwd, with the wake it missed: $(docs)"
[[ ! -e $ended ]] || fail "SessionStart resume leaves the clean end at $ended"
snap
for skip in '{"hook_event_name": "SessionStart", "session_id": "s-1", "source": "startup"}' \
            '{"hook_event_name": "SessionEnd", "session_id": "bad id"}'; do
  session "skipped: $skip" "$skip" ""
done
unchanged "SessionStart startup or a bad session id"
# The loop or a CLI holding the file's write lock past the hook's 0.8 s: SessionEnd gives up within a bound a loaded
# machine keeps, logs the cause and exits 0.
python3 -c 'import sqlite3, sys, time
db = sqlite3.connect(sys.argv[1], isolation_level=None)
db.execute("BEGIN IMMEDIATE")
open(sys.argv[2], "w").close()
time.sleep(60)' "$COS_STATE/wakes.db" "$tmp/held" &
holder=$!
for _ in {1..100}; do [[ -e $tmp/held ]] && break; sleep 0.1; done
[[ -e $tmp/held ]] || fail "the lock holder never took the lock"
session "SessionEnd, wakes.db locked" '{"hook_event_name": "SessionEnd", "session_id": "s-1"}' ""
kill "$holder"; wait "$holder" 2>/dev/null || true; holder=
[[ -s $tmp/took ]] && awk -v took="$(cat "$tmp/took")" 'BEGIN { exit !(took <= 5) }' ||
  fail "SessionEnd, wakes.db locked: took $(cat "$tmp/took") s, over 5 s"
hooklog=$COS_STATE/.sessions/hook.log
[[ $(grep -c . "$hooklog") == 1 ]] &&
  grep -qxE "[0-9T:-]+Z claude-code:s-1 SessionEnd: $COS_STATE/wakes.db: database is locked" "$hooklog" ||
  fail "SessionEnd, wakes.db locked: hook.log '$(cat "$hooklog" 2>/dev/null)'"
unchanged "SessionEnd, wakes.db locked"
mkdir -p "$tmp/broken-session/wakes.db"
COS_STATE=$tmp/broken-session session "SessionEnd, wakes.db cannot be opened" '{"hook_event_name": "SessionEnd", "session_id": "s-1"}' ""
COS_STATE=$tmp/broken-session session "SessionStart, wakes.db cannot be opened" '{"hook_event_name": "SessionStart", "session_id": "s-1", "source": "resume"}' ""
COS_STATE=$tmp/broken-session session "SessionEnd, wakes.db cannot be opened" '{"hook_event_name": "SessionEnd", "session_id": "s-1"}' ""
[[ -e $tmp/broken-session/.sessions/ended/claude-code:s-1 ]] || fail "SessionEnd with no wakes.db records no clean end"
hooklog=$tmp/broken-session/.sessions/hook.log
[[ $(grep -c . "$hooklog") == 3 ]] &&
  sed -n 1p "$hooklog" | grep -qxE "[0-9T:-]+Z claude-code:s-1 SessionEnd: $tmp/broken-session/wakes.db: unable to open database file" &&
  sed -n 2p "$hooklog" | grep -qxE "[0-9T:-]+Z claude-code:s-1 SessionStart: $tmp/broken-session/wakes.db: unable to open database file" &&
  sed -n 3p "$hooklog" | grep -qxE "[0-9T:-]+Z claude-code:s-1 SessionEnd: $tmp/broken-session/wakes.db: unable to open database file" ||
  fail "session hooks with no wakes.db: hook.log '$(cat "$hooklog" 2>/dev/null)'"
session "SessionEnd, a session id with a path" '{"hook_event_name": "SessionEnd", "session_id": "x/../../escaped", "reason": "logout"}' ""
[[ -e "$COS_STATE/.sessions/ended/claude-code:x%2F..%2F..%2Fescaped" && ! -e "$COS_STATE/escaped" ]] ||
  fail "a session id with a path writes outside .sessions/ended: $(find "$COS_STATE" -name '*escaped*')"
[[ ! -e $tmp/reason.log ]] || fail "a session hook ran reason-network: $(cat "$tmp/reason.log")"

export COS_STATE=$tmp/stop-state
stops=$COS_STATE/.sessions/stops.jsonl hooklog=$COS_STATE/.sessions/hook.log
mkdir -p "$COS_STATE"
gate() { printf '{"reason": "m", "person": "m-person", "rex": null, "stop_gate": "%s"}\n' "$1" >"$COS_STATE/machine.json"; }
# owes(conv; n; sha; flags): PR n's row, where conv owns the PR and holds the delivered wake of flags at sha, its key as
# prstate.wake_key starts one, not pushed since, that the PR's last read still flags.
owes='def owes(c; n; sha; f): (sha + "/" + (f | join("+")) + "/") as $k | ["PR", "https://github.com/o/r/pull/" + n, {subscribers: [{conv: c, status: "active",
  via: "push"}], owner: c, pending: {key: $k, to: c, phase: "delivered", at: "2026-01-01T00:00:00Z", tried: [],
  gen: "g"}, last: {state: "OPEN", flags: f, wake_key: $k}, sessions: {(c): {wake: {key: $k, at: 0}}}}];'
seed "$(jq -nc "$owes"'
  [owes("claude-code:s-1"; "0"; "k0"; ["conflict"]), owes("claude-code:s-1"; "1"; "k1"; ["ci-failed"]),
   owes("claude-code:s-1"; "9"; "k9"; ["conflict"]), owes("claude-code:s-2"; "2"; "k2"; ["review-threads", "conflict"]),
   owes("claude-code:s-2"; "3"; "k3"; ["ci-failed"]), owes("claude-code:s-4"; "4"; "k4"; ["ci-failed"])]')"
gate block
payload() { printf '{"hook_event_name": "Stop", "session_id": "%s", "stop_hook_active": %s, "cwd": "/w"}' "$1" "${2:-false}"; }
# rows <label> <conv> <want>: the session's rows in stops.jsonl, each with an ISO `at`, are <want> without it.
rows() {
  jq -se --arg c "claude-code:$2" --argjson want "$3" 'map(select(.conv == $c))
    | all(.at | test("^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")) and map(del(.at)) == $want' "$stops" >/dev/null ||
    fail "$1: stops.jsonl '$(cat "$stops" 2>/dev/null)'"
}
row() {
  jq -nc '{v: 1, conv: "claude-code:\($ARGS.positional[0])", pr: "https://github.com/o/r/pull/\($ARGS.positional[1])",
    key: "k\($ARGS.positional[2])/\($f | join("+"))/", flags: $f, blocked: $b}' --argjson f "$4" --argjson b "$5" --args "${@:1:3}"
}
# The rows a hook wrote before: the session's own keys count as named, another session's do not.
mkdir -p "${stops%/*}"
printf '%s\n' "$(row s-1 0 0 '["conflict"]' true | jq -c '.at = "2026-01-01T00:00:00Z"')" \
  "$(row s-9 9 9 '["conflict"]' false | jq -c '.at = "2026-01-01T00:00:00Z"')" >"$stops"
reason="cos: the WAKE packet above for ${u}1 (ci-failed); ${u}9 (conflict) is not answered.
If you already handled it on GitHub, stop again; otherwise push once, or answer with cos ack <PR url> \"<why>\" (--ask to put a question to your human), then stop."
out=$(payload s-1 | python3 "$root/bin/claim.py" 2>&1) || fail "Stop with a reason: hook exited $?"
jq -se --arg r "$reason" '. == [{decision: "block", reason: $r}]' <<<"$out" >/dev/null ||
  fail "Stop with a reason: printed '$out', not one block decision"
rows "Stop with a reason: a blocked row per wake not named before" s-1 \
  "[$(row s-1 0 0 '["conflict"]' true), $(row s-1 1 1 '["ci-failed"]' true), $(row s-1 9 9 '["conflict"]' true)]"
session "Stop with stop_hook_active" "$(payload s-4 true)" ""
session "Stop, a bad session id" "$(payload "bad id")" ""
[[ $(grep -c . "$stops") == 4 && ! -e $hooklog ]] ||
  fail "a stop the gate refused, or a bad session id, wrote a row: $(cat "$stops")"
gate off
session "Stop owing two wakes, the gate off" "$(payload s-2)" ""
rows "Stop with no reason: a row per owed wake, not blocked" s-2 \
  "[$(row s-2 2 2 '["review-threads", "conflict"]' false), $(row s-2 3 3 '["ci-failed"]' false)]"
session "Stop owing nothing" "$(payload s-3)" ""
[[ $(grep -c . "$stops") == 6 ]] || fail "Stop owing nothing wrote a row: $(cat "$stops")"
mkdir -p "$tmp/broken-stop/wakes.db"
COS_STATE=$tmp/broken-stop session "Stop, wakes.db cannot be opened" "$(payload s-1)" ""
[[ $(grep -c . "$tmp/broken-stop/.sessions/hook.log") == 1 && ! -e $tmp/broken-stop/.sessions/stops.jsonl ]] &&
  grep -qxE "[0-9T:-]+Z claude-code:s-1 Stop: $tmp/broken-stop/wakes.db: unable to open database file" \
    "$tmp/broken-stop/.sessions/hook.log" ||
  fail "Stop with no wakes.db: hook.log '$(cat "$tmp/broken-stop/.sessions/hook.log" 2>/dev/null)'"
[[ ! -e $hooklog ]] || fail "a Stop hook logged: $(cat "$hooklog")"

# Antigravity (agy) payloads: camelCase, the conversation in conversationId, the shell command in toolCall.args.
export COS_STATE=$tmp/agy-state
mkdir -p "$COS_STATE"
gate block
seed "$(jq -nc "$owes"'[owes("antigravity:g-1"; "1"; "k1"; ["ci-failed"])]')"
snap
agy() { # agy <event> <conversation> <cwd> [<tool> <command> | <extra JSON fields>]
  if [[ $1 == *ToolUse ]]; then
    jq -nc --arg e "$1" --arg s "$2" --arg c "$3" --arg t "$4" --arg cmd "$5" \
      '{hookEventName: $e, conversationId: $s, cwd: $c, workspacePaths: [$c], stepIdx: 3,
        toolCall: {id: "t1", name: $t, args: {CommandLine: $cmd, WaitMsBeforeAsync: 5000}}}'
  else
    local extra=${4:-'{}'}
    jq -nc --arg e "$1" --arg s "$2" --arg c "$3" --argjson x "$extra" '{hookEventName: $e, conversationId: $s, cwd: $c} + $x'
  fi
}
# agy_pushed <label>: the branch's row holds g-1's push of the worktree's head, from the worktree, and nothing else
# in wakes.db changed.
agy_pushed() {
  docs | jq -e --slurpfile was "$tmp/docs" --arg sha "$(git -C "$tmp/wt" rev-parse HEAD)" --arg wt "$tmp/wt" '
    (.["Branch o/r juan/Feat-1"].subscribers[] | select(.conv == "antigravity:g-1")
     | .push.sha == $sha and .via == "push" and .worktree == $wt)
    and del(.["Branch o/r juan/Feat-1"]) == ($was[0] | del(.["Branch o/r juan/Feat-1"]))' >/dev/null ||
    fail "$1: wakes.db $(docs)"
  snap
}
git -C "$tmp/wt" commit -q --allow-empty -m agy
(cd "$tmp/wt" && git push -q origin "$branch" 2>/dev/null)
session "agy push" "$(agy PostToolUse g-1 "$tmp/wt" run_command "git push origin $branch")" ""
agy_pushed "agy push"
# agy runs a command in its first workspace folder in path order, for a chief its ledger's agy folder, and says so in
# cwd: a push there names the repo with cd or -C.
mkdir -p "$tmp/agy-folder"
git -C "$tmp/wt" commit -q --allow-empty -m agy-cd
(cd "$tmp/wt" && git push -q origin "$branch" 2>/dev/null)
session "agy push from its folder" "$(agy PostToolUse g-1 "$tmp/agy-folder" run_command "git push origin $branch")" ""
unchanged "agy: a push outside any repo"
session "agy push from its folder with cd" \
  "$(agy PostToolUse g-1 "$tmp/agy-folder" run_command "cd $tmp/wt && git push origin $branch")" ""
agy_pushed "agy push with cd"
session "agy push from another tool" "$(agy PostToolUse g-1 "$tmp/wt" view_file "git push origin $branch")" ""
unchanged "agy: a push named outside run_command"
deny='{"decision": "deny", "reason": "the human merges: cos queue (a command that only names a merge or deploy runs when every command in it is one of grep, egrep, fgrep, rg, ledger, cat, echo, head, tail, wc, date, true, :, cd, ls or git commit/log/show/diff/status/add/blame: run it alone)"}'
allow='{"decision": "allow"}'
for cmd in "gh pr merge 7 --squash" "cd /w && gh pr merge --auto" "gh api -X PUT repos/o/r/pulls/7/merge" \
           "gh api -XPUT repos/o/r/pulls/7/merge" "gh api --method=put repos/o/r/pulls/7/merge" \
           "gh api graphql -f query='mutation { mergePullRequest(input: {}) { clientMutationId } }'" \
           "python3 scripts/deploy_web.py --prod" "uv run deploy_api.py" "bash all_wave_deployments.sh" \
           "cd ~/r && bash all_wave_deployments.sh" "cd r; ./all_wave_deployments.sh" "python3.12 scripts/deploy_web.py" \
           "./scripts/deploy_web.py --prod" "uv run --with x deploy_x.py" "(python -u deploy_api.py)" \
           "sh -c 'python3 deploy_web.py'" "eval ./all_wave_deployments.sh" "watch -n 5 'gh pr merge 7'" \
           "ssh -p 22 host 'gh pr merge 7'" \
           "GH_TOKEN=x gh pr merge 7" "/opt/homebrew/bin/gh pr merge 7" "echo ok | gh pr merge 7" \
           "  gh pr merge 7" "if true; then gh pr merge 7; fi" "env GH_TOKEN=x gh pr merge 7" "{ gh pr merge 7; }" \
           "if gh pr merge 7; then :; fi" "bash -c 'gh pr merge 7'" "timeout 60 gh pr merge 7" "! gh pr merge 7" \
           "gh -R o/r pr merge 7" "gh --repo=o/r pr merge 7" "gh pr -R o/r merge 7" "sh -c 'gh pr merge 7'" \
           'bash -c "gh pr merge 7"' "eval 'gh pr merge 7'" "eval gh pr merge 7" "env -S 'gh pr merge 7'" \
           "env A=1 gh pr merge 7" "echo 7 | xargs gh pr merge" "echo 7 | xargs -I{} gh pr merge {}" \
           "true; gh pr merge 7" "true && gh pr merge 7" "false || gh pr merge 7" "sudo gh pr merge 7" \
           "nohup gh pr merge 7 &" "find . -exec gh pr merge 7 \\;" "bash -c 'eval \"gh pr merge 7\"'" \
           'echo $(gh pr merge 7)' 'echo "$(gh pr merge 7)"' 'x=`gh pr merge 7`' 'echo `echo \`gh pr merge 7\``' "echo \"\$(echo ')'; gh pr merge 7)\"" \
           'gh -R $(echo o/r) pr merge 7' 'gh pr merge $(echo 7)' 'gh -R `echo o/r` pr merge 7' \
           "echo 'gh pr merge 7' | bash" "echo 'gh pr merge 7' | sh" "echo 'gh pr merge 7' | bash -s" \
           "printf '%s\\n' 'gh pr merge 7' | zsh" "bash <<<'gh pr merge 7'" 'bash -s <<< "gh pr merge 7"' \
           ". /dev/stdin <<<'gh pr merge 7'" "bash <(echo 'gh pr merge 7')" "source <(echo 'gh pr merge 7')" \
           "sh -c \"\$(echo 'gh pr merge 7')\"" "bash -c \"\$(printf 'gh pr merge 7')\"" "x='gh pr merge 7'; eval \"\$x\"" \
           "echo 'gh pr merge 7' | xargs -I{} sh -c '{}'" "builtin eval 'gh pr merge 7'" \
           "echo 'python3 deploy_web.py' | bash" 'gh pr comment 7 --body "the human runs gh pr merge 7"' \
           "ssh host \"echo 'gh pr merge 7'\"" "printf '%s' \"\$(printf \\); gh pr merge 7)\"" "# Read today's result
printf \"%s\" \"\$(gh pr merge 7)\"
printf 'done'" "echo 'gh pr merge 7' | xargs -I ITEM sh -c ITEM" "ssh host \"sh -c 'gh pr merge 7'\"" \
           "watch -n 5 \"sh -c 'gh pr merge 7'\"" "find . -exec sh -c 'gh pr merge 7' \\;" "\$(printf 'gh pr merge 7')" \
           "gh --subject x pr merge 7" "gh api graphql --input - <<<'{\"query\":\"mutation { mergePullRequest }\"}'" \
           "gh pr --repo=o/r merge 7" "/usr/bin/python3 deploy_web.py" "GIT_EDITOR='gh pr merge 7;' git commit" \
           "printf -v EDITOR 'gh pr merge 7;'; git commit" "git grep -O'gh pr merge 7;' x" "cat > t.sh <<'EOF'
gh pr merge 7
EOF
rg --pre sh x t.sh" 'gh pr \
merge 7' "gh api graphql --input - <<'EOF'
{\"query\": \"mutation { mergePullRequest(input: {}) { clientMutationId } }\"}
EOF" \
           "python3 '/a b/deploy_x.py'" "'/a b/deploy_x.py'" 'cat <<EOF
$(gh pr merge 7)
EOF' "cat <<EOF
'\$(gh pr merge 7)'
EOF" 'git commit -F - <<EOF
fix: `gh pr merge 7`
EOF' "sh -s <<'EOF'
gh pr merge 7
EOF" 'bash <<EOF
gh pr merge 7
EOF' 'zsh <<EOF
gh pr merge 7
EOF' "x=\$(bash <<'EOF'
gh pr merge 7
EOF
)" 'echo "a <<EOF"
gh pr merge 7
EOF' 'echo "a
b <<EOF"
gh pr merge 7
EOF' 'echo "$(echo "<<EOF")"
gh pr merge 7
EOF' 'echo "a <<EOF"
gh pr merge 7
EOF
cat <<EOF' "echo \"<<true\" '<<'
gh pr merge 7
true" 'echo "<<true" "<<"
gh pr merge 7
true' "echo 'x <<true'
gh pr merge 7
true" 'echo "a
<<true
"
gh pr merge 7
true' "echo \$'it\\'s <<EOF'
gh pr merge 7
EOF" 'cat <<EOF
$(echo "<<X"
gh pr merge 7
X
)
EOF' "cd /bin && (<ls gh pr merge 7)" "true
<ls gh pr merge 7" 'echo ok # note \
gh pr merge 7' 'echo "$(echo ok # )
gh pr merge 7)"' 'cat <<true:
gh pr merge 7
true:
gh pr merge 7
true' \
           "git commit --edit -m 'never gh pr merge 7'" "git commit --ed -m 'never gh pr merge 7'" \
           "git commit -em 'never gh pr merge 7'" "git add -e && git commit -m 'never gh pr merge 7'" \
           "git add --edit && git commit -m 'never gh pr merge 7'" "git add -p && git commit -m 'never gh pr merge 7'" \
           "git add --patch && git commit -m 'never gh pr merge 7'" "git add -i && git commit -m 'never gh pr merge 7'" \
           "git add --interactive && git commit -m 'never gh pr merge 7'" "git -C . log -1 --grep='gh pr merge 7'" \
           "git --no-pager -c core.pager=sh log -1 --grep='gh pr merge 7'" "rg --pre=sh 'gh pr merge 7' t.sh" \
           "if grep -q x f; then gh pr merge 7; fi" "while true; do gh pr merge 7; done" \
           "git commit --patch -m 'never gh pr merge 7'" "git commit --interactive -m 'never gh pr merge 7'" \
           "rg -e -- --pre=sh 'gh pr merge 7' t.sh" "echo <<'A' \"\$(
gh pr merge 7
)\"
x
A" "cat <<'A' <(
gh pr merge 7
)
x
A" "echo \"\$(cat <<'X'
note
X
gh pr merge 7
X
)\"" "echo \`cat <<'X'
note
X
gh pr merge 7
X
\`" \
           "printf 'a\\
gh pr merge 7\\n' | tail -n1 | sh" "printf 'a\\
gh pr merge 7\\n' | grep gh | sh" "cat <<'EOF' | tail -n1 | sh
a\\
gh pr merge 7
EOF"; do
  session "agy guard: $cmd" "$(agy PreToolUse g-1 /w run_command "$cmd")" "$deny"
done
session "agy guard: gh pr merge 7 before a comment of 1000 nested \$(" \
  "$(agy PreToolUse g-1 /w run_command "gh pr merge 7  # $(printf '$(%.0s' {1..1000})")" "$deny"
# Quoting in a merge's or a deploy's own words names it all the same: the guard reads the text again without the
# quoting of each one-piece word.
for cmd in "gh pr 'merge' 7" 'gh pr "merge" 7' "gh pr mer''ge 7" 'gh pr mer\ge 7' "gh 'pr' merge 7" 'g""h pr merge 7' \
           "\$'gh' pr \$'merge' 7" "gh pr -R 'o/r' \"merge\" 7" "bash -c \"gh pr 'merge' 7\"" "bash <<'EOF'
gh pr mer\"\"ge 7
EOF" \
           "gh api -X 'PUT' repos/o/r/pulls/7/merge" "gh api --method \"PUT\" 'repos/o/r/pulls/7/merge'" \
           "gh api -X 'PUT' repos/o/r/pulls/7/merge-async" \
           'gh api graphql -f query="mutation { merge""PullRequest(input: {}) { clientMutationId } }"' \
           "python3 'scripts/deploy_web'.py" 'python3 scripts/deploy_"web".py' "'python3' deploy_web.py" \
           "bas'h' all_wave_deployments.sh" "./all_wave_'deployments'.sh"; do
  session "agy guard: $cmd" "$(agy PreToolUse g-1 /w run_command "$cmd")" "$deny"
done
# A merge by another route: auto-merge and the merge queue (GraphQL), the merges endpoint (REST) and a pull number
# that is a variable; and a deploy a command's words run, past its variable assignments (a value may quote a blank, an
# apostrophe or a newline, or be a command substitution) and its wrappers, with their options.
for cmd in "gh api graphql -f query='mutation { enablePullRequestAutoMerge(input: {}) { clientMutationId } }'" \
           "gh api graphql -f query='mutation { enqueuePullRequest(input: {}) { clientMutationId } }'" \
           "gh api repos/o/r/merges -f base=main -f head=feat" \
           "gh api --method POST /repos/{owner}/{repo}/merges -f base=main -f head=feat" \
           'gh api -X PUT repos/o/r/pulls/$n/merge' 'gh api -X PUT "repos/o/r/pulls/${n}/merge"' \
           "AWS_PROFILE=prod python3 scripts/deploy_web.py" "cd r && A=1 B=2 ./all_wave_deployments.sh" \
           "bash -c 'A=1 python3 deploy_web.py'" "AWS_PROFILE=\"it's\" python3 deploy_web.py" \
           "A='a b' ./deploy_web.py" "A='x
y' python3 deploy_web.py" 'TOKEN=$(cat t) python3 deploy_web.py' "nohup python3 deploy_web.py &" \
           "timeout 60 uv run deploy_api.py" "sudo -u root python3 deploy_web.py" \
           "echo x | xargs python3 deploy_web.py" "nice -n 5 bash all_wave_deployments.sh" \
           "nohup python3 scripts/deploy_'web'.py" "timeout 60 python3 '/a b/deploy_x.py'" \
           'nohup sh "/a b/all_wave_deployments.sh"'; do
  session "agy guard: $cmd" "$(agy PreToolUse g-1 /w run_command "$cmd")" "$deny"
done
# Their neighbours run: a quoted text of several words is one argument, a GET of pulls/<n>/merge asks whether it
# merged, a PUT elsewhere merges nothing, merges.md is a file, the two mutations that undo, a command that only names
# one, an assignment that starts no command (quoted, or after make), and a wrapper before a command that runs no deploy
# script. A command that holds only a script's name and that the guard cannot read runs, as it did.
for cmd in "gh issue create --title 'the pr' --body 'merge it'" "gh api repos/o/r/pulls/7/merge" \
           "gh api -X PUT repos/o/r/pulls/7/update-branch" "gh api repos/o/r/contents/docs/merges.md" \
           "gh api graphql -f query='mutation { disablePullRequestAutoMerge(input: {}) { clientMutationId } }'" \
           "gh api graphql -f query='mutation { dequeuePullRequest(input: {}) { clientMutationId } }'" \
           "grep -rn enablePullRequestAutoMerge cos" "git commit -m \"refuse gh pr 'merge' and enqueuePullRequest\"" \
           "echo \"gh api -X 'PUT' repos/o/r/pulls/7/merge and repos/o/r/merges\"" "make 'A=1' deploy_web.py" \
           "make A=1 deploy_web.py" "ruff check 'scripts/deploy_web'.py" "timeout 60 pytest tests/deploy_web.py" \
           "sudo -u root cat deploy_web.py" "git commit -m 'run AWS_PROFILE=prod nohup python3 deploy_web.py by hand'" \
           "cat deploy_web.py $(printf '$(%.0s' {1..2000})"; do
  session "agy guard lets $cmd run" "$(agy PreToolUse g-1 /w run_command "$cmd")" "$allow"
done
# The guard's cost is linear in a command's length: 100 KB that names nothing runs within 5 s, spawn to exit, else the
# hook is killed and the row fails with "hook exited 124". The deploy rule once searched from each command start,
# which cost quadratic time in a long word (each quote starts one) and in a run of blank lines (each line starts one):
# minutes for the first two. The third holds 6,250 script names, each of which the rule now searches from.
export HOOK_S=5
for shape in "'/'" '
' " x deploy_web.py"; do
  # The x keeps the blank lines: a command substitution drops the newlines its output ends with.
  cmd="echo $(python3 -c 'import sys; print(sys.argv[1] * (100_000 // len(sys.argv[1])), end="x")' "$shape")"
  [[ ${#cmd} -ge 100000 ]] || fail "agy guard: the 100 KB of $(printf '%q' "$shape") is ${#cmd} characters"
  session "agy guard: 100 KB of $(printf '%q' "$shape")" "$(agy PreToolUse g-1 /w run_command "$cmd")" "$allow"
done
unset HOOK_S
for cmd in "gh pr view 7" "git push origin $branch" "gh pr checks 7" "cat deploy_web.py" "git log -- scripts/deploy_web.py" \
           "echo all_wave_deployments.sh" "grep -n mergePullRequest x.py" "cos queue --next" \
           "cos decide 3 approve" "bash tests/claim.sh && gh pr checks 7" "git commit -m 'never gh pr merge'" \
           "grep -n 'gh pr merge' cos/bin/claim.py" \
           'rg "gh pr merge" tests' 'ledger say x "the human runs gh pr merge 7"' \
           'ledger ask - "x: never gh pr merge" --to driver' "git log --pretty=%s | grep 'gh pr merge'" \
           'echo "python3 deploy_web.py"' 'grep -rn "gh api -X PUT repos/o/r/pulls/7/merge" .' \
           "cd /w && git add -A && git status && git diff && git log -1 && git show && git blame f && git commit -m 'never gh pr merge 7' | head -1 | tail -1 | wc -l; egrep x f; fgrep x f; ls; true; :" \
           'ledger say x "$(date): the human runs gh pr merge 7"' \
           "ledger say x 'Document \`gh pr merge 7\` in the runbook'" "rg -F '\$(gh pr merge 7)' tests" \
           "ledger say x 'Use <<EOF to document gh pr merge 7'" "cat > t.sh <<'EOF'
gh pr merge 7
EOF" "cat > t.sh <<'EOF'
echo \"\$(gh pr merge 7)\"
EOF" 'git commit -F - <<EOF
fix: guard

the human runs gh pr merge 7
EOF' "git commit -m \"\$(cat <<'EOF'
fix: never run \`gh pr merge\` from an agent
EOF
)\"" "git --no-pager log -1 --grep='gh pr merge 7'" "git -P log -1 --grep='gh pr merge 7'" \
           "grep -e '--pre' -e 'gh pr merge 7' README.md" \
           "if grep -q 'gh pr merge 7' README.md; then echo present; fi" \
           "while grep -q 'gh pr merge 7' f; do echo waiting; done" "rg -F -- 'gh pr merge 7' README.md" \
           "git commit -m 'document gh pr merge 7' -- README.md" "(cat <<'DOC')
Document gh pr merge 7 here
DOC" 'echo "Document gh pr merge 7: `echo \`\"echo\" sample\``"' "git commit -m \"\$(cat <<'MSG'
1) Document gh pr merge 7 here.
MSG
)\"" "cat <(cat <<'DOC'
Document gh pr merge 7 here.
DOC
)" "git commit -m \"\$(cat <<''
Document gh pr merge 7 here.

)\""; do
  session "agy guard lets $cmd run" "$(agy PreToolUse g-1 /w run_command "$cmd")" "$allow"
done
# A pattern kill: every session's command line carries cos's terms, so the guard reads the command's words for one.
kill_reason="a pattern kill reaches every agent session, whose command line carries cos's terms: stop your own command with your harness's stop for it, or kill -- -<pgid> of the group it started; run a pid lookup and a kill as separate commands"
killed=$(python3 -c 'import json, sys; print(json.dumps({"decision": "deny", "reason": sys.argv[1]}))' "$kill_reason")
for cmd in "pkill -f 'cos verify'" "/usr/bin/pkill -f x" "killall claude" 'kill $(pgrep -f x)' \
           "kill -9 \$(pgrep -f 'cos verify')" "pgrep -f x | xargs kill" "pgrep -f x | xargs -n 1 kill -9" \
           'kill "$(pgrep -f x)"' 'kill `pgrep -f x`' "for p in \$(pgrep -f x); do kill \$p; done" \
           "sudo -u root pkill x" "sudo --user root pkill x" "sudo -p pw pkill x" "kill -9 2>/dev/null -1" "pkill >/dev/null 2>&1 -f x" "timeout --signal KILL 5 pkill x" "env A=1 pkill x" "A=1 timeout -s KILL 5 pkill x" "nohup pkill x" "! pkill x" \
           "exec pkill x" "command pkill x" "time pkill x" "if true; then pkill x; fi" "{ pkill x; }" \
           "true && killall x" 'kill $(pidof python3)' "bash -c 'pkill -f x'" "sh -c \"pgrep -f x | xargs kill\"" \
           "cd /w  # it's the check
pkill -f x" "git commit -m 'a
b' && pkill x" "echo \$'don\\'t'; pkill -f x" "echo \"a <<END\"
pkill -f x" "echo \"a <<END\"
pkill -f x
END" "cat <<NOTES: \"\$(
pkill -f x
)\"
note
NOTES:" "echo a#b; pkill -f x" "echo \$#; pkill -f x" "echo '#1'; pkill -f x" "pkill -f x  # it's done" \
           "nice -n 5 pkill x" "setsid pkill x" "stdbuf -o L pkill x" "stdbuf -oL pkill x" "doas -u root pkill x" \
           "caffeinate -t 5 pkill x" "eval 'pkill -f x'" "env -S 'pkill -f x'" "kill -1" "kill -9 -1" "kill -- -1" \
           "kill -s KILL -1" "kill 0" "kill -- 0" "ps aux | grep x | awk '{print \$2}' | xargs kill" \
           "> /dev/null pkill -f x" "bash -o pipefail -c 'pkill -f x'" "true
>/dev/null pkill -f x" 'echo ok # note \
pkill -f x'; do
  session "agy guard: $cmd" "$(agy PreToolUse g-1 /w run_command "$cmd")" "$killed"
done
for cmd in "kill 1234" "kill -TERM 1234" "kill -- -5678" 'sleep 1 & kill $!' "pgrep -fl 'cos verify'" \
           "kill -0 1234" "kill -1 1234" "ps -o pgid= -p 1" "command -v pkill" "command -V pkill" \
           "echo hi > /tmp/pkill" "bash script.sh -c 'pkill -f x'" "echo \$'don\\'t'
git commit -m 'never; pkill -f x'" \
           "git commit -m 'never pkill -f x'" "echo pkill" "grep -n pkill file" "rg killall" "cat >/dev/null <<'EOF'
pkill -f x
EOF" "git commit -m \"fix: guard

pkill -f 'cos verify' killed every session (pkill or killall)\""; do
  session "agy guard lets $cmd run" "$(agy PreToolUse g-1 /w run_command "$cmd")" "$allow"
done
# End to end: a fake session whose command line carries the terms, and a fake cos verify in its own process group,
# both matched by `pgrep -f 'cos verify'` (read only: this test never pattern-kills). The guard denies the pkill, and
# the stop its reason names ends the check alone.
python3 -c 'import time; time.sleep(60)' --append-system-prompt "Run cos verify before you push." &
fake=$!
python3 -c 'import os, time; os.setpgid(0, 0); time.sleep(60)' cos verify &
check=$!
procs="$fake $check"
for _ in {1..50}; do [[ $(ps -o pgid= -p "$check" | tr -d ' ') == "$check" ]] && break; sleep 0.1; done
pgid=$(ps -o pgid= -p "$check" | tr -d ' ')
[[ $pgid == "$check" ]] || fail "the fake cos verify never led its own process group: pgid '$pgid'"
matched=$(pgrep -f 'cos verify' || true)
grep -qx "$fake" <<<"$matched" && grep -qx "$check" <<<"$matched" ||
  fail "pgrep -f 'cos verify' does not match both the fake session and the fake check: $(pgrep -fl 'cos verify')"
session "agy guard: pkill -f 'cos verify' beside a session" \
  "$(agy PreToolUse g-1 /w run_command "pkill -f 'cos verify'")" "$killed"
kill -- "-$pgid"
wait "$check" 2>/dev/null || true
! kill -0 "$check" 2>/dev/null || fail "kill -- -$pgid left the fake cos verify running"
kill -0 "$fake" 2>/dev/null || fail "kill -- -$pgid killed the fake session"
kill "$fake"; wait "$fake" 2>/dev/null || true; procs=
session "agy guard: a payload with no tool call" '{"hookEventName": "PreToolUse", "conversationId": "g-1"}' "$allow"
unchanged "agy guard"
reason="cos: the WAKE packet above for ${u}1 (ci-failed) is not answered.
If you already handled it on GitHub, stop again; otherwise push once, or answer with cos ack <PR url> \"<why>\" (--ask to put a question to your human), then stop."
session "agy Stop with a reason" \
  "$(agy Stop g-1 /w '{"terminationReason": "NO_TOOL_CALL", "continuationActive": false, "executionNum": 0}')" \
  "$(python3 -c 'import json, sys; print(json.dumps({"decision": "continue", "reason": sys.argv[1]}))' "$reason")"
# Without its row, a stop the gate asked about would name the wake again.
rm "$COS_STATE/.sessions/stops.jsonl"
session "agy Stop it continues" "$(agy Stop g-1 /w '{"terminationReason": "NO_TOOL_CALL", "continuationActive": true}')" ""
session "agy Stop canceled by the human" "$(agy Stop g-1 /w '{"terminationReason": "USER_CANCELED", "continuationActive": false}')" ""
# agy 1.5.21 sends the stop after a refused one with continuationActive false; executionNum counts the refusals this
# turn and is 0 again at the next turn (measured), whose stop the gate asks about, as "agy Stop with a reason" does.
session "agy Stop after a refused one" \
  "$(agy Stop g-1 /w '{"terminationReason": "NO_TOOL_CALL", "continuationActive": false, "executionNum": 1}')" ""
[[ ! -e $COS_STATE/.sessions/stops.jsonl ]] ||
  fail "agy Stop that continues, was canceled or was refused already wrote $(cat "$COS_STATE/.sessions/stops.jsonl")"
# An agy chief's first SessionStart names its conversation in chief.json: agy has no --session-id to set it at launch.
mkdir -p "$tmp/agy-ledger"
chief() { jq -nc --argjson pid "$1" '{procs: [{pid: $pid, start: "x"}], conv: null, previous: "old", pane: "block:c",
                                       session: "s", cwd: "/w", config: null, harness: "agy"}' >"$tmp/agy-ledger/chief.json"; }
chief 1
LEDGER_DIR=$tmp/agy-ledger COS_ROLE=chief session "agy SessionStart, another chief's record" "$(agy SessionStart g-1 /w)" ""
[[ $(jq -r .conv "$tmp/agy-ledger/chief.json") == null ]] || fail "agy SessionStart named a chief it does not descend from"
chief $$
LEDGER_DIR=$tmp/agy-ledger COS_ROLE=lead session "agy SessionStart, not a chief" "$(agy SessionStart g-1 /w)" ""
[[ $(jq -r .conv "$tmp/agy-ledger/chief.json") == null ]] || fail "agy SessionStart outside a chief named the conversation"
LEDGER_DIR=$tmp/agy-ledger COS_ROLE=chief session "agy SessionStart, the chief" "$(agy SessionStart g-1 /w)" ""
jq -e '.conv == "g-1" and .previous == "old" and .procs[0].pid > 1' "$tmp/agy-ledger/chief.json" >/dev/null ||
  fail "agy SessionStart: chief.json $(cat "$tmp/agy-ledger/chief.json")"
jq '.conv = "g-0"' "$tmp/agy-ledger/chief.json" >"$tmp/agy-ledger/c.tmp" && mv "$tmp/agy-ledger/c.tmp" "$tmp/agy-ledger/chief.json"
LEDGER_DIR=$tmp/agy-ledger COS_ROLE=chief session "agy SessionStart, a new conversation" "$(agy SessionStart g-2 /w)" ""
jq -e '.conv == "g-2" and .previous == "g-0"' "$tmp/agy-ledger/chief.json" >/dev/null ||
  fail "agy SessionStart: a new conversation lost the old one: $(cat "$tmp/agy-ledger/chief.json")"
jq '.harness = null | .conv = "claude-c"' "$tmp/agy-ledger/chief.json" >"$tmp/agy-ledger/c.tmp" && mv "$tmp/agy-ledger/c.tmp" "$tmp/agy-ledger/chief.json"
LEDGER_DIR=$tmp/agy-ledger COS_ROLE=chief session "agy SessionStart, a claude chief's record" "$(agy SessionStart g-3 /w)" ""
jq -e '.conv == "claude-c"' "$tmp/agy-ledger/chief.json" >/dev/null ||
  fail "agy SessionStart: chief.json $(cat "$tmp/agy-ledger/chief.json")"
unchanged "agy SessionStart"
# A Claude Code chief's record follows its conversation too: a /clear starts a new one, which a crash then resumes.
mkdir -p "$tmp/claude-ledger"
jq -nc --argjson pid $$ '{procs: [{pid: $pid, start: "x"}], conv: "c-1", previous: null, pane: "block:c", session: "s",
                          cwd: "/w", config: null}' >"$tmp/claude-ledger/chief.json"
LEDGER_DIR=$tmp/claude-ledger COS_ROLE=chief session "claude SessionStart after /clear" \
  '{"hook_event_name": "SessionStart", "session_id": "c-2", "source": "clear", "cwd": "/w"}' ""
jq -e '.conv == "c-2" and .previous == "c-1"' "$tmp/claude-ledger/chief.json" >/dev/null ||
  fail "claude SessionStart after /clear: chief.json $(cat "$tmp/claude-ledger/chief.json")"
unchanged "claude SessionStart after /clear"
# A session the chief starts from its shell (`claude -p`, `claude --resume <other>`) runs its hooks under the chief's
# process too, but under its own claude first: not the chief's. Fake agents are bash under a link named claude; the
# chief here is one too, recording its own pid, and runs the child.
mkdir -p "$tmp/child" && ln -s "$(command -v bash)" "$tmp/child/claude"
for source in startup resume; do
  printf '{"hook_event_name": "SessionStart", "session_id": "c-3", "source": "%s", "cwd": "/w"}' "$source" |
    LEDGER_DIR=$tmp/claude-ledger COS_ROLE=chief "$tmp/child/claude" -c '
      jq --argjson pid $$ ".procs[0].pid = \$pid" "$2" >"$2.tmp" && mv "$2.tmp" "$2"
      "$0" -c "python3 \"\$1/bin/claim.py\"; true" _ "$1"; true' "$tmp/child/claude" "$root" "$tmp/claude-ledger/chief.json" \
    >/dev/null 2>&1
  jq -e '.conv == "c-2" and .previous == "c-1"' "$tmp/claude-ledger/chief.json" >/dev/null ||
    fail "claude SessionStart $source in a child session of the chief: chief.json $(cat "$tmp/claude-ledger/chief.json")"
done
# A chief process not named as an agent (an npm install's node wrapper) runs its harness as a child: that is its own.
jq --argjson pid $$ '.procs[0].pid = $pid' "$tmp/claude-ledger/chief.json" >"$tmp/c.tmp" && mv "$tmp/c.tmp" "$tmp/claude-ledger/chief.json"
printf '{"hook_event_name": "SessionStart", "session_id": "c-4", "source": "clear", "cwd": "/w"}' |
  LEDGER_DIR=$tmp/claude-ledger COS_ROLE=chief "$tmp/child/claude" -c 'python3 "$1/bin/claim.py"; true' _ "$root" >/dev/null 2>&1
jq -e '.conv == "c-4"' "$tmp/claude-ledger/chief.json" >/dev/null ||
  fail "claude SessionStart under a wrapper chief: chief.json $(cat "$tmp/claude-ledger/chief.json")"
# A Claude Code chief's PreCompact prints the instructions for its compaction summary, and only prints: its
# cos board --delta cursor stays. A lead's, a plain session's and a Codex or agy chief's print nothing.
cursor=$tmp/pc-ledger/board-cursor/$(python3 -c 'import hashlib, sys
print(hashlib.sha256(sys.argv[1].encode()).hexdigest()[:16])' claude-code:pc-1).json
mkdir -p "${cursor%/*}" && echo '{}' >"$cursor"
precompact() {
  local label=$1 harness=$2 payload out; shift 2
  payload='{"hook_event_name": "PreCompact", "session_id": "pc-1", "transcript_path": "/t.jsonl", "cwd": "/w",
            "trigger": "auto", "custom_instructions": ""}'
  [[ $harness != antigravity ]] || payload='{"hookEventName": "PreCompact", "conversationId": "pc-1", "cwd": "/w"}'
  out=$(printf '%s' "$payload" | env "$@" python3 "$root/bin/claim.py" --harness "$harness" 2>&1) ||
    fail "$label: hook exited $?"
  printf '%s' "$out"
}
out=$(precompact "chief PreCompact" claude-code LEDGER_DIR="$tmp/pc-ledger" COS_ROLE=chief)
[[ $out == "This is a cos chief's conversation. Write the summary as pointers;"* &&
   $out == *"Keep: each open ask for the human;"* && $out == *"Drop: brief text,"* &&
   $out == *"List each user message in one line naming its ids; quote only the human's corrections."* &&
   $out == *'run `cos board` and `ledger inbox` before you act.' ]] ||
  fail "chief PreCompact printed '$out'"
(( ${#out} < 10000 )) || fail "chief PreCompact printed ${#out} characters, over Claude Code's 10,000"
for label in "a lead" "a lead with COS_ROLE=lead" "a plain session" "a Codex chief" "an agy chief"; do
  case $label in
    "a lead") out=$(precompact "$label" claude-code -u COS_ROLE LEDGER_DIR="$tmp/pc-ledger" LEDGER_AS=pc-lead) ;;
    "a lead with COS_ROLE=lead")
      out=$(precompact "$label" claude-code COS_ROLE=lead LEDGER_DIR="$tmp/pc-ledger" LEDGER_AS=pc-lead) ;;
    "a plain session") out=$(precompact "$label" claude-code -u COS_ROLE -u LEDGER_DIR) ;;
    "a Codex chief") out=$(precompact "$label" codex LEDGER_DIR="$tmp/pc-ledger" COS_ROLE=chief) ;;
    *) out=$(precompact "$label" antigravity LEDGER_DIR="$tmp/pc-ledger" COS_ROLE=chief) ;;
  esac
  [[ -z $out ]] || fail "PreCompact in $label printed '$out'"
done
[[ -e $cursor ]] || fail "PreCompact dropped the chief's board cursor"
unchanged "PreCompact"
[[ ! -e $tmp/reason.log ]] || fail "a hook ran reason-network: $(cat "$tmp/reason.log")"
# A chief an older cos launched still passes UserPromptSubmit: the hook runs no ledger and prints nothing.
mkdir -p "$tmp/ledger-bin"
printf '#!/bin/sh\necho "$*" >>"%s/ledger.calls"\ncat >/dev/null\necho '"'"'{"task": "req-1"}'"'"'\n' "$tmp" >"$tmp/ledger-bin/ledger"
chmod +x "$tmp/ledger-bin/ledger"
PATH=$tmp/ledger-bin:$PATH LEDGER_DIR=$tmp/prompt-ledger COS_ROLE=chief session "a chief's UserPromptSubmit" \
  '{"hook_event_name": "UserPromptSubmit", "session_id": "up-1", "cwd": "/w", "prompt": "Ship the login fix", "prompt_id": "p-1"}' ""
[[ ! -e $tmp/ledger.calls ]] || fail "a chief's UserPromptSubmit ran ledger $(cat "$tmp/ledger.calls")"
unchanged "a chief's UserPromptSubmit"
[[ ! -e $tmp/reason.log ]] || fail "a chief's UserPromptSubmit ran reason-network: $(cat "$tmp/reason.log")"
echo "cos-claim: ok"
