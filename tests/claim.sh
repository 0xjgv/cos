#!/usr/bin/env bash
set -euo pipefail
unset LEDGER_DIR LEDGER_AS CLAUDE_CODE_SESSION_ID

root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/cos-claim-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
ingress= procs=
trap '[[ -z $ingress ]] || { kill "$ingress"; wait "$ingress"; } 2>/dev/null || true
      [[ -z $procs ]] || kill $procs 2>/dev/null || true; rm -rf "$tmp"' EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

# The stub exits when its stdin, a FIFO this shell holds open as fd 9, closes: when this test dies, by SIGKILL too.
cat >"$tmp/ingress.py" <<'PY'
import http.server, json, os, sys, threading, time
threading.Thread(target=lambda: (sys.stdin.read(), os._exit(0)), daemon=True).start()
class Ingress(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("content-length") or 0))
        if os.path.exists(sys.argv[1] + ".hang") and self.path.startswith(open(sys.argv[1] + ".hang").read()):
            time.sleep(30)
        if os.path.exists(sys.argv[1] + ".trickle") and self.path.startswith(open(sys.argv[1] + ".trickle").read()):
            # The reply a part at a time, each 4 s after the last: no one socket read waits the hook's 5 s.
            for part in (b"HTTP/1.1 200 OK\r\n", b"content-type: application/json\r\n", b"content-length: 2\r\n\r\n", b"{}"):
                time.sleep(4)
                self.wfile.write(part)
                self.wfile.flush()
            return
        with open(sys.argv[1], "a") as log:
            log.write(json.dumps({"path": self.path, "idem": self.headers.get("idempotency-key"),
                                  "body": json.loads(body or b"null")}) + "\n")
        down = os.path.exists(sys.argv[1] + ".down")
        replies = json.load(open(sys.argv[1] + ".replies")) if os.path.exists(sys.argv[1] + ".replies") else {}
        self.send_response(500 if down else 202)
        self.end_headers()
        self.wfile.write(json.dumps({"message": "down"} if down else
                                    replies.get(self.path, {"status": "Accepted"})).encode())
    def log_message(self, *args):
        pass
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Ingress)
print(server.server_port, flush=True)
server.serve_forever()
PY
serve() {
  rm -f "$tmp/hold" && mkfifo "$tmp/hold"
  exec 9<>"$tmp/hold"
  python3 "$tmp/ingress.py" "$1" >"$1.port" <"$tmp/hold" 9>&- &
  ingress=$!
  for _ in {1..50}; do [[ -s $1.port ]] && break; sleep 0.1; done
  export COS_RESTATE_INGRESS=http://127.0.0.1:$(cat "$1.port") COS_RESTATE_ADMIN=http://127.0.0.1:$(cat "$1.port")
}
serve "$tmp/ingress.log"
export COS_STATE=$tmp/state
# The session's machine, from machine.json (a later case reads reason-network who instead), and its pane.
mkdir -p "$tmp/state"
echo '{"reason": "m", "person": "m-person", "rex": null, "orchestrator": "boss"}' >"$tmp/state/machine.json"
printf '#!/bin/sh\necho "$*" >>"%s/reason.log"\necho '"'"'{"person": "who-person", "sessions": []}'"'"'\n' "$tmp" >"$tmp/reason-network"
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

hook() {
  local label=$1 sid=$2 cwd=$3 command=$4 out
  (cd "$cwd" && bash -c "$command") >/dev/null 2>&1 || true
  out=$(jq -nc --arg s "$sid" --arg c "$cwd" --arg cmd "$command" \
    '{hook_event_name: "PostToolUse", tool_name: "Bash", cwd: $c, tool_input: {command: $cmd}}
     + if $s == "" then {} else {session_id: $s} end' | python3 "$root/bin/claim.py" 2>&1) ||
    fail "$label: hook exited $?"
  [[ -z $out ]] || fail "$label: hook printed '$out'"
}
sent() { grep -c . "$tmp/ingress.log" 2>/dev/null || true; }
none() { [[ $(sent) == "$2" ]] || fail "$1: sent $(cat "$tmp/ingress.log")"; }
# subscribed <label> <conv> <branch> <requests so far> [<the hook's cwd> [<person> [<pane>]]]
subscribed() {
  local label=$1 conv=$2 dst=${3:-$branch} n=$4 cwd=${5:-$tmp/wt} person=${6:-m-person} pane=${7-block:pane-1}
  [[ $(sent) == "$n" ]] || fail "$label: $(sent) requests, want $n: $(cat "$tmp/ingress.log" 2>/dev/null)"
  tail -n 1 "$tmp/ingress.log" | jq -e --arg c "claude-code:$conv" --arg b "$dst" --arg wt "$tmp/wt" \
    --arg sha "$(git -C "$tmp/wt" rev-parse "$dst")" --arg cwd "$cwd" --arg person "$person" --arg pane "$pane" \
    '(.body.sub.push.at | type) == "number"
     and .path == "/restate/send/Branch/" + ("o/r " + $b | @uri) + "/subscribe"
     and .idem == "sub:o/r:\($b):\($c):\($sha):\(.body.sub.push.at)"
     and .body == {sub: {conv: $c, worktree: $wt, via: "push", push: {sha: $sha, at: .body.sub.push.at},
                         person: $person, pane: $pane, cwd: $cwd}}' >/dev/null ||
    fail "$label: sent $(tail -n 1 "$tmp/ingress.log")"
}

hook "cd, then push, from another cwd" s-1 "$tmp/elsewhere" "echo canary-7f3 && cd '$tmp/wt' && git push origin $branch"
subscribed "cd, then push, from another cwd" s-1 "$branch" 1 "$tmp/elsewhere"
! grep -rq canary-7f3 "$tmp/state" "$tmp/ingress.log" || fail "the command text was stored or sent"

git -C "$tmp/wt" commit -q --allow-empty -m two
git -C "$tmp/wt" branch -q -u "origin/$branch"
CLAUDE_CODE_SESSION_ID=s-2 hook "git -C, no refspec, session id from the environment" "" "$tmp/elsewhere" "git -C '$tmp/wt' push"
subscribed "git -C push, a second session's push" s-2 "$branch" 2 "$tmp/elsewhere"
[[ ! -e $tmp/reason.log ]] || fail "machine.json names the person, yet reason-network ran: $(cat "$tmp/reason.log")"

# A clean tree: the stash is a no-op, or refused under a lead's cos/shims; the hook sees the same either way.
hook "git stash push" s-3 "$tmp/wt" "git stash push -q"
none "git stash push" 2

git -C "$tmp/wt" reset -q --hard HEAD~1
git -C "$tmp/wt" commit -q --allow-empty -m other-line
hook "failed push after another session's push" s-4 "$tmp/wt" "git push origin $branch; echo done"
none "failed push" 2
git -C "$tmp/wt" checkout -q -b never-pushed
hook "failed push of a new branch" s-4 "$tmp/wt" "git push nowhere never-pushed; true"
none "failed push of a new branch" 2

git -C "$tmp/wt" checkout -q "$branch"
git -C "$tmp/wt" reset -q --hard "origin/$branch"
git -C "$tmp/wt" commit -q --allow-empty -m three
export GIT_COMMITTER_DATE="@$(( $(date +%s) - 700 )) +0000"
hook "stale push" s-5 "$tmp/wt" "git push origin HEAD"
unset GIT_COMMITTER_DATE
none "stale reflog" 2

git -C "$tmp/wt" commit -q --allow-empty -m four
hook "push HEAD:refs/heads/<branch> with options" s-6 "$tmp/wt" "git -c core.x=1 push --force-with-lease -o ci.skip origin HEAD:refs/heads/$branch"
subscribed "refspec with dst" s-6 "$branch" 3
hook "another session's no-op push of the same commit" s-8 "$tmp/wt" "git push origin $branch; true"
none "no-op push of a pushed commit" 3
hook "another session's failed push of the same commit" s-8 "$tmp/wt" "git push nowhere-remote $branch; git push origin $branch; true"
none "failed push of a pushed commit" 3

for bad in 'not json' '{"session_id": "s-7", "cwd": "/nonexistent", "tool_input": {"command": "git push"}}' \
           '{"session_id": "bad id", "cwd": "'"$tmp/wt"'", "tool_input": {"command": "git push origin HEAD"}}' \
           '{"session_id": "s-7", "cwd": "'"$tmp/wt"'", "tool_input": {"command": "git push \"unbalanced"}}' \
           '{"hook_event_name": "PreToolUse", "session_id": "s-7", "tool_name": "Edit", "tool_input": {"file_path": "x"}}' \
           '{"hook_event_name": "PostToolUse", "session_id": "s-7", "cwd": "'"$tmp/wt"'", "tool_name": "Edit", "tool_input": {"file_path": "x"}}'; do
  out=$(printf '%s' "$bad" | python3 "$root/bin/claim.py" 2>&1) || fail "bad payload: exited $?: $bad"
  [[ -z $out ]] || fail "bad payload printed '$out': $bad"
done
none "bad payloads" 3
# A hook that raises still exits 0 and prints nothing, but leaves its traceback: only the payload that is not JSON raises.
grep -q "^[0-9T:-]*Z cos claim-hook: Traceback" "$tmp/state/.sessions/hook.log" &&
  [[ $(grep -c "cos claim-hook: " "$tmp/state/.sessions/hook.log") == 1 ]] &&
  tail -n 1 "$tmp/state/.sessions/hook.log" | grep -q "^json.decoder.JSONDecodeError: " ||
  fail "a hook that raises: hook.log '$(cat "$tmp/state/.sessions/hook.log" 2>/dev/null)'"
rm "$tmp/state/.sessions/hook.log"

git -C "$tmp/wt" commit -q --allow-empty -m five
hook "a non-GitHub remote" s-6 "$tmp/wt" "git push lab $branch"
none "a non-GitHub remote" 3
hook "an ssh-alias GitHub remote" s-6 "$tmp/wt" "git push work $branch"
subscribed "an ssh-alias GitHub remote" s-6 "$branch" 4

git -C "$tmp/wt" checkout -q main
git -C "$tmp/wt" commit -q --allow-empty -m on-main
hook "main, with no origin/HEAD" s-6 "$tmp/wt" "git push origin main"
none "main, with no origin/HEAD" 4
git -C "$tmp/wt" checkout -q -b trunk
git -C "$tmp/wt" push -q origin trunk
git -C "$tmp/wt" symbolic-ref refs/remotes/origin/HEAD refs/remotes/origin/trunk
git -C "$tmp/wt" commit -q --allow-empty -m on-trunk
hook "the default branch origin/HEAD names" s-6 "$tmp/wt" "git push origin trunk"
none "the default branch origin/HEAD names" 4
git -C "$tmp/wt" checkout -q main
git -C "$tmp/wt" commit -q --allow-empty -m main-again
echo '{"reason": "m", "rex": null, "orchestrator": "boss"}' >"$tmp/state/machine.json"
(unset REX_BLOCK; hook "main, once origin/HEAD names another default" s-6 "$tmp/wt" "git push origin main")
subscribed "main, not the default; the person from reason-network who, no pane" s-6 main 5 "$tmp/wt" who-person ""
echo '{"reason": "m", "person": "m-person", "rex": null, "orchestrator": "boss"}' >"$tmp/state/machine.json"

git -C "$tmp/wt" checkout -q "$branch"
git -C "$tmp/wt" commit -q --allow-empty -m lead
LEDGER_DIR=$tmp/state/cos-x LEDGER_AS=a-lead hook "a lead's push" s-10 "$tmp/wt" "git push origin $branch"
subscribed "a lead's push subscribes its conversation, as any session's" s-10 "$branch" 6
hook "a push on the line after a heredoc commit" s-11 "$tmp/wt" "git commit -q --allow-empty -F - <<'EOF'
fix: the reader's claim

it's renewed
EOF
git push -q origin $branch && git rev-parse HEAD"
subscribed "a push on the line after a heredoc commit" s-11 "$branch" 7
git -C "$tmp/wt" commit -q --allow-empty -m multi-line
hook "a push on a later line, after a comment, continued" s-12 "$tmp/wt" "set -e
git rev-parse HEAD  # it's the head
git push -q origin \\
  $branch 2>&1 | tail -2"
subscribed "a push on a later line, after a comment, continued" s-12 "$branch" 8
git -C "$tmp/wt" commit -q --allow-empty -m heredoc-cd
hook "a push after a heredoc whose body says cd" s-13 "$tmp/wt" "cat >/dev/null <<'EOF'
cd /nonexistent/example
EOF
true && git push -q origin $branch"
subscribed "a push after a heredoc whose body says cd" s-13 "$branch" 9
hook "a push after a commit whose heredoc message says cd" s-14 "$tmp/wt" "git commit -q --allow-empty -m \"\$(cat <<'DOC'
cd /nonexistent/example
DOC
)\"
git push -q origin $branch"
subscribed "a push after a commit whose heredoc message says cd" s-14 "$branch" 10
git -C "$tmp/wt" commit -q --allow-empty -m six
touch "$tmp/ingress.log.down"
hook "restate-server refuses" s-9 "$tmp/wt" "git push origin $branch"
subscribed "restate-server refuses: sent" s-9 "$branch" 11
[[ $(grep -c . "$tmp/state/.sessions/hook.log") == 1 ]] &&
  grep -qE "^[0-9T:-]+Z claude-code:s-9 o/r $branch $(git -C "$tmp/wt" rev-parse HEAD): POST $COS_RESTATE_INGRESS/restate/send/Branch/o%2Fr%20juan%2FFeat-1/subscribe: HTTP 500: \{\"message\": \"down\"\}$" \
    "$tmp/state/.sessions/hook.log" || fail "restate-server refuses: hook.log '$(cat "$tmp/state/.sessions/hook.log" 2>/dev/null)'"
rm "$tmp/ingress.log.down"
kill "$ingress"; wait "$ingress" 2>/dev/null || true; ingress=
git -C "$tmp/wt" commit -q --allow-empty -m seven
hook "restate-server down" s-9 "$tmp/wt" "git push origin $branch"
[[ $(grep -c . "$tmp/state/.sessions/hook.log") == 2 ]] &&
  tail -n 1 "$tmp/state/.sessions/hook.log" | grep -q "claude-code:s-9 o/r $branch .*: POST $COS_RESTATE_INGRESS/restate/send/" ||
  fail "restate-server down: hook.log '$(cat "$tmp/state/.sessions/hook.log")'"

log=$tmp/session.log
export COS_STATE=$tmp/session-state
mkdir -p "$COS_STATE" "$tmp/resumed-in"
echo '{"reason": "m", "person": "m-person", "rex": null, "orchestrator": "boss"}' >"$COS_STATE/machine.json"
jq -n --arg u https://github.com/o/r/pull/ '
  def row(n; subs): {service_key: ($u + n), value_utf8: (subs | tojson)};
  def call(n): "/restate/call/PR/" + ($u + n | @uri) + "/session";
  {"/query": {rows: [row("1"; [{conv: "claude-code:s-1", status: "active"}, {conv: "claude-code:s-2", status: "offline"}]),
                     row("2"; [{conv: "claude-code:s-1", status: "offline"}]),
                     row("3"; [{conv: "claude-code:s-1", status: "declined"}]),
                     row("4"; [{conv: "claude-code:s-10", status: "active"}]),
                     {service_key: ($u + "5"), value_utf8: "not json"},
                     row("6"; [{conv: "claude-code:s-1", status: "offline"}]),
                     row("7"; [{owner: "cos-x/t", conv: "claude-code:s-1", status: "active"}]),
                     row("8"; [{owner: "cos-x/t", conv: "claude-code:s-1", status: "offline"}])]},
   (call("2")): {changed: true, packet: "WAKE ci-failed · PR #2\nYou own this wake."},
   (call("6")): {changed: true, packet: null},
   (call("8")): {changed: true, packet: null}}' >"$log.replies"
serve "$log"
# session: runs the hook and writes its run time, spawn to exit, to $tmp/took; no python3 start of this script is in it.
session() {
  local label=$1 payload=$2 want=$3 out; shift 3
  rm -f "$tmp/took"
  out=$(printf '%s' "$payload" | python3 -c 'import subprocess, sys, time
t = time.monotonic(); rc = subprocess.run(sys.argv[2:]).returncode
open(sys.argv[1], "w").write(f"{time.monotonic() - t:.3f}"); sys.exit(rc)' "$tmp/took" python3 "$root/bin/claim.py" "$@" 2>&1) ||
    fail "$label: hook exited $?"
  [[ $out == "$want" ]] || fail "$label: hook printed '$out', want '$want'"
}
sql="SELECT service_key, value_utf8 FROM state WHERE service_name = 'PR' AND key = 'subscribers' AND strpos(value_utf8, '\"claude-code:s-1\"') > 0"
requests() {
  [[ $(grep -c . "$log" 2>/dev/null) == "$2" ]] || fail "$1: $(cat "$log" 2>/dev/null)"
  jq -se --arg sql "$sql" ".[0] == {path: \"/query\", idem: null, body: {query: \$sql}} and $3" "$log" >/dev/null ||
    fail "$1: sent $(cat "$log")"
}
call() { printf '{path: "/restate/%s/PR/%s/session", idem: null, body: {conv: "claude-code:s-1", live: %s%s}}' "$1" "$(jq -rn --arg k "https://github.com/o/r/pull/$2" '$k | @uri')" "$3" "${4:-}"; }
at=', person: "m-person", pane: "block:pane-1", cwd: "'"$tmp/resumed-in"'"'

session "SessionEnd" '{"hook_event_name": "SessionEnd", "session_id": "s-1", "reason": "prompt_input_exit"}' ""
requests "SessionEnd sends live false to each PR where the session (an earlier build's lead entry too) is active" 3 \
  ".[1] == $(call send 1 false) and .[2] == $(call send 7 false)"
ended=$COS_STATE/.sessions/ended/claude-code:s-1
[[ $(cat "$ended" 2>/dev/null) == prompt_input_exit ]] || fail "SessionEnd records no clean end at $ended"
rm "$ended"
: >"$log"
session "SessionEnd, hung up" '{"hook_event_name": "SessionEnd", "session_id": "s-1", "reason": "other"}' ""
[[ ! -e $ended ]] || fail "a hangup's SessionEnd (reason other) records a clean end"
[[ ! -s $log ]] || fail "a hangup's SessionEnd (reason other) hands its wakes on: sent $(cat "$log")"
session "SessionEnd" '{"hook_event_name": "SessionEnd", "session_id": "s-1", "reason": "prompt_input_exit"}' ""
: >"$log"
session "SessionStart resume" '{"hook_event_name": "SessionStart", "session_id": "s-1", "source": "resume", "cwd": "'"$tmp/resumed-in"'"}' \
  "cos: a WAKE for https://github.com/o/r/pull/2 came while this session was closed:
WAKE ci-failed · PR #2
You own this wake."
requests "SessionStart resume calls live true, with its machine, pane and cwd, on each PR where the session (an earlier build's lead entry too) is active or offline" 6 \
  ".[1] == $(call call 1 true "$at") and .[2] == $(call call 2 true "$at") and .[3] == $(call call 6 true "$at") and .[4] == $(call call 7 true "$at") and .[5] == $(call call 8 true "$at")"
[[ ! -e $ended ]] || fail "SessionStart resume leaves the clean end at $ended"
: >"$log"
for skip in '{"hook_event_name": "SessionStart", "session_id": "s-1", "source": "startup"}' \
            '{"hook_event_name": "SessionEnd", "session_id": "bad id"}'; do
  session "skipped: $skip" "$skip" ""
done
[[ ! -s $log ]] || fail "SessionStart startup or a bad session id sent $(cat "$log")"
# A hang lasts 30 s; the hook cuts it near 1 s. The bound proves the cut, not the budget: 5 s holds under a machine
# loaded by many leads' make test, where 1.3 s did not.
for hang in /query /restate/send/; do
  printf %s "$hang" >"$log.hang"
  # The send comes only after the /query answers inside the hook's 0.8 s; on a loaded machine that answer can miss it,
  # which ends the hook at the /query (also a cut, not this case's): run it again, at most 3 times.
  for _ in 1 2 3; do
    rm -f "$COS_STATE/.sessions/hook.log"
    session "SessionEnd, $hang hangs" '{"hook_event_name": "SessionEnd", "session_id": "s-1"}' ""
    [[ -s $tmp/took ]] && awk -v took="$(cat "$tmp/took")" 'BEGIN { exit !(took <= 5) }' ||
      fail "SessionEnd, $hang hangs: took $(cat "$tmp/took") s, over 5 s"
    [[ $hang == /query ]] || ! tail -n 1 "$COS_STATE/.sessions/hook.log" | grep -qE "SessionEnd: POST [^ ]*/query: (timeout|TimeoutError)\\('timed out'\\)$" || continue
    break
  done
  tail -n 1 "$COS_STATE/.sessions/hook.log" | grep -qE "^[0-9T:-]+Z claude-code:s-1 SessionEnd: POST [^ ]*$hang.*timed out" ||
    fail "SessionEnd, $hang hangs: hook.log '$(cat "$COS_STATE/.sessions/hook.log")'"
done
rm "$log.hang" "$COS_STATE/.sessions/hook.log"
touch "$log.down"
session "SessionEnd, admin refuses" '{"hook_event_name": "SessionEnd", "session_id": "s-1"}' ""
session "SessionStart, admin refuses" '{"hook_event_name": "SessionStart", "session_id": "s-1", "source": "resume"}' ""
rm "$log.down"
kill "$ingress"; wait "$ingress" 2>/dev/null || true; ingress=
session "SessionEnd, restate-server down" '{"hook_event_name": "SessionEnd", "session_id": "s-1"}' ""
[[ -e $ended ]] || fail "SessionEnd with restate-server down records no clean end"
hooklog=$COS_STATE/.sessions/hook.log
[[ $(grep -c . "$hooklog") == 3 ]] &&
  sed -n 1p "$hooklog" | grep -qE "^[0-9T:-]+Z claude-code:s-1 SessionEnd: POST $COS_RESTATE_ADMIN/query: HTTP 500: \{\"message\": \"down\"\}$" &&
  sed -n 2p "$hooklog" | grep -qE "^[0-9T:-]+Z claude-code:s-1 SessionStart: POST $COS_RESTATE_ADMIN/query: HTTP 500: " &&
  sed -n 3p "$hooklog" | grep -qE "^[0-9T:-]+Z claude-code:s-1 SessionEnd: POST $COS_RESTATE_ADMIN/query: " ||
  fail "session hooks with restate-server down: hook.log '$(cat "$hooklog" 2>/dev/null)'"
session "SessionEnd, a session id with a path" '{"hook_event_name": "SessionEnd", "session_id": "x/../../escaped", "reason": "logout"}' ""
[[ -e "$COS_STATE/.sessions/ended/claude-code:x%2F..%2F..%2Fescaped" && ! -e "$COS_STATE/escaped" ]] ||
  fail "a session id with a path writes outside .sessions/ended: $(find "$COS_STATE" -name '*escaped*')"

log=$tmp/stop.log
export COS_STATE=$tmp/stop-state
stops=$COS_STATE/.sessions/stops.jsonl hooklog=$COS_STATE/.sessions/hook.log
reason=$'cos: the WAKE packet above is not answered.\nIf you already handled it, stop again.'
jq -n --arg r "$reason" --arg u https://github.com/o/r/pull/ '
  def stop(s): "/restate/call/Owner/" + ("claude-code:" + s | @uri) + "/stop";
  {(stop("s-1")): {owed: [{pr: ($u + "1"), key: "k1", flags: ["ci-failed"]}], reason: $r},
   (stop("s-2")): {owed: [{pr: ($u + "1"), key: "k1", flags: ["ci-failed"]},
                          {pr: ($u + "2"), key: "k2", flags: ["review-threads", "conflict"]}], reason: null},
   (stop("s-3")): {owed: [], reason: null}}' >"$log.replies"
serve "$log"
payload() { printf '{"hook_event_name": "Stop", "session_id": "%s", "stop_hook_active": %s, "cwd": "/w"}' "$1" "${2:-false}"; }
# rows <label> <conv> <want>: the session's rows in stops.jsonl, each with an ISO `at`, are <want> without it.
rows() {
  jq -se --arg c "claude-code:$2" --argjson want "$3" 'map(select(.conv == $c))
    | all(.at | test("^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")) and map(del(.at)) == $want' "$stops" >/dev/null ||
    fail "$1: stops.jsonl '$(cat "$stops" 2>/dev/null)'"
}
row() { printf '{"v": 1, "conv": "claude-code:%s", "pr": "https://github.com/o/r/pull/%s", "key": "k%s", "flags": %s, "blocked": %s}' "$@"; }
# The rows a hook wrote before: the session's own keys go to Owner.stop as seen, another session's do not.
mkdir -p "${stops%/*}"
printf '%s\n' "$(row s-1 0 0 '["conflict"]' true | jq -c '.at = "2026-01-01T00:00:00Z"')" \
  "$(row s-9 9 9 '[]' false | jq -c '.at = "2026-01-01T00:00:00Z"')" >"$stops"
out=$(payload s-1 | python3 "$root/bin/claim.py" 2>&1) || fail "Stop with a reason: hook exited $?"
jq -se --arg r "$reason" '. == [{decision: "block", reason: $r}]' <<<"$out" >/dev/null ||
  fail "Stop with a reason: printed '$out', not one block decision"
rows "Stop with a reason: one blocked row" s-1 "[$(row s-1 0 0 '["conflict"]' true), $(row s-1 1 1 '["ci-failed"]' true)]"
[[ $(grep -c . "$log") == 1 ]] && jq -e '. == {path: "/restate/call/Owner/claude-code%3As-1/stop", idem: null, body: {seen: [{pr: "https://github.com/o/r/pull/0", key: "k0"}]}}' "$log" >/dev/null ||
  fail "Stop: sent $(cat "$log")"
session "Stop owing two wakes, no reason" "$(payload s-2)" ""
rows "Stop with no reason: a row per owed wake, not blocked" s-2 \
  "[$(row s-2 1 1 '["ci-failed"]' false), $(row s-2 2 2 '["review-threads", "conflict"]' false)]"
session "Stop owing nothing" "$(payload s-3)" ""
[[ $(grep -c . "$stops") == 5 ]] || fail "Stop owing nothing wrote a row: $(cat "$stops")"
: >"$log"
session "Stop with stop_hook_active" "$(payload s-1 true)" ""
session "Stop, a bad session id" "$(payload "bad id")" ""
[[ ! -s $log && $(grep -c . "$stops") == 5 && ! -e $hooklog ]] ||
  fail "a stop the gate refused, or a bad session id, sent $(cat "$log") or wrote a row"
printf %s /restate/call/ >"$log.hang"
session "Stop, restate-server hangs" "$(payload s-1)" ""
# The 30 s hang cut at the hook's 5 s budget, within a bound a loaded machine keeps.
[[ -s $tmp/took ]] && awk -v took="$(cat "$tmp/took")" 'BEGIN { exit !(took <= 10) }' ||
  fail "Stop, restate-server hangs: took $(cat "$tmp/took") s, over 10 s"
rm "$log.hang"
printf %s /restate/call/ >"$log.trickle"
session "Stop, restate-server trickles" "$(payload s-1)" ""
# 16 s of parts, each inside a socket read's 5 s: the budget bounds the whole call.
[[ -s $tmp/took ]] && awk -v took="$(cat "$tmp/took")" 'BEGIN { exit !(took <= 10) }' ||
  fail "Stop, restate-server trickles: took $(cat "$tmp/took") s, over 10 s"
rm "$log.trickle"
touch "$log.down"
session "Stop, restate-server refuses" "$(payload s-1)" ""
rm "$log.down"
kill "$ingress"; wait "$ingress" 2>/dev/null || true; ingress=
session "Stop, restate-server down" "$(payload s-1)" ""
[[ $(grep -c . "$hooklog") == 4 && $(grep -c . "$stops") == 5 ]] &&
  sed -n 1,2p "$hooklog" | grep -cE "^[0-9T:-]+Z claude-code:s-1 Stop: POST $COS_RESTATE_INGRESS/restate/call/Owner/claude-code%3As-1/stop: .*timed out" | grep -qx 2 &&
  sed -n 3p "$hooklog" | grep -qE "^[0-9T:-]+Z claude-code:s-1 Stop: POST [^ ]*/stop: HTTP 500: \{\"message\": \"down\"\}$" &&
  sed -n 4p "$hooklog" | grep -qE "^[0-9T:-]+Z claude-code:s-1 Stop: POST [^ ]*/stop: " ||
  fail "Stop with restate-server slow, refusing or down: hook.log '$(cat "$hooklog" 2>/dev/null)'"

# Antigravity (agy) payloads: camelCase, the conversation in conversationId, the shell command in toolCall.args.
log=$tmp/agy.log
export COS_STATE=$tmp/agy-state
mkdir -p "$COS_STATE"
echo '{"reason": "m", "person": "m-person", "rex": null, "orchestrator": "boss"}' >"$COS_STATE/machine.json"
jq -n --arg r "$reason" '{("/restate/call/Owner/" + ("antigravity:g-1" | @uri) + "/stop"):
  {owed: [{pr: "https://github.com/o/r/pull/1", key: "k1", flags: ["ci-failed"]}], reason: $r}}' >"$log.replies"
serve "$log"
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
git -C "$tmp/wt" commit -q --allow-empty -m agy
(cd "$tmp/wt" && git push -q origin "$branch" 2>/dev/null)
session "agy push" "$(agy PostToolUse g-1 "$tmp/wt" run_command "git push origin $branch")" ""
[[ $(grep -c . "$log") == 1 ]] && jq -e --arg sha "$(git -C "$tmp/wt" rev-parse HEAD)" \
  '.path == "/restate/send/Branch/o%2Fr%20juan%2FFeat-1/subscribe" and .body.sub.conv == "antigravity:g-1"
   and .body.sub.push.sha == $sha and .body.sub.via == "push"' "$log" >/dev/null || fail "agy push: sent $(cat "$log")"
: >"$log"
# agy runs a command in its first workspace folder in path order, for a chief its ledger's agy folder, and says so in
# cwd: a push there names the repo with cd or -C.
mkdir -p "$tmp/agy-folder"
git -C "$tmp/wt" commit -q --allow-empty -m agy-cd
(cd "$tmp/wt" && git push -q origin "$branch" 2>/dev/null)
: >"$log"
session "agy push from its folder" "$(agy PostToolUse g-1 "$tmp/agy-folder" run_command "git push origin $branch")" ""
[[ ! -s $log ]] || fail "agy: a push outside any repo sent $(cat "$log")"
session "agy push from its folder with cd" \
  "$(agy PostToolUse g-1 "$tmp/agy-folder" run_command "cd $tmp/wt && git push origin $branch")" ""
[[ $(grep -c . "$log") == 1 ]] && jq -e --arg sha "$(git -C "$tmp/wt" rev-parse HEAD)" \
  '.body.sub.push.sha == $sha and .body.sub.worktree == "'"$tmp/wt"'"' "$log" >/dev/null ||
  fail "agy push with cd: sent $(cat "$log")"
: >"$log"
session "agy push from another tool" "$(agy PostToolUse g-1 "$tmp/wt" view_file "git push origin $branch")" ""
[[ ! -s $log ]] || fail "agy: a push named outside run_command sent $(cat "$log")"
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
for cmd in "pkill -f 'cos check'" "/usr/bin/pkill -f x" "killall claude" 'kill $(pgrep -f x)' \
           "kill -9 \$(pgrep -f 'cos check')" "pgrep -f x | xargs kill" "pgrep -f x | xargs -n 1 kill -9" \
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
for cmd in "kill 1234" "kill -TERM 1234" "kill -- -5678" 'sleep 1 & kill $!' "pgrep -fl 'cos check'" \
           "kill -0 1234" "kill -1 1234" "ps -o pgid= -p 1" "command -v pkill" "command -V pkill" \
           "echo hi > /tmp/pkill" "bash script.sh -c 'pkill -f x'" "echo \$'don\\'t'
git commit -m 'never; pkill -f x'" \
           "git commit -m 'never pkill -f x'" "echo pkill" "grep -n pkill file" "rg killall" "cat >/dev/null <<'EOF'
pkill -f x
EOF" "git commit -m \"fix: guard

pkill -f 'cos check' killed every session (pkill or killall)\""; do
  session "agy guard lets $cmd run" "$(agy PreToolUse g-1 /w run_command "$cmd")" "$allow"
done
# End to end: a fake session whose command line carries the terms, and a fake cos check in its own process group,
# both matched by `pgrep -f 'cos check'` (read only: this test never pattern-kills). The guard denies the pkill, and
# the stop its reason names ends the check alone.
python3 -c 'import time; time.sleep(60)' --append-system-prompt "Run cos check before you push." &
fake=$!
python3 -c 'import os, time; os.setpgid(0, 0); time.sleep(60)' cos check &
check=$!
procs="$fake $check"
for _ in {1..50}; do [[ $(ps -o pgid= -p "$check" | tr -d ' ') == "$check" ]] && break; sleep 0.1; done
pgid=$(ps -o pgid= -p "$check" | tr -d ' ')
[[ $pgid == "$check" ]] || fail "the fake cos check never led its own process group: pgid '$pgid'"
matched=$(pgrep -f 'cos check' || true)
grep -qx "$fake" <<<"$matched" && grep -qx "$check" <<<"$matched" ||
  fail "pgrep -f 'cos check' does not match both the fake session and the fake check: $(pgrep -fl 'cos check')"
session "agy guard: pkill -f 'cos check' beside a session" \
  "$(agy PreToolUse g-1 /w run_command "pkill -f 'cos check'")" "$killed"
kill -- "-$pgid"
wait "$check" 2>/dev/null || true
! kill -0 "$check" 2>/dev/null || fail "kill -- -$pgid left the fake cos check running"
kill -0 "$fake" 2>/dev/null || fail "kill -- -$pgid killed the fake session"
kill "$fake"; wait "$fake" 2>/dev/null || true; procs=
session "agy guard: a payload with no tool call" '{"hookEventName": "PreToolUse", "conversationId": "g-1"}' "$allow"
[[ ! -s $log ]] || fail "agy guard sent $(cat "$log")"
session "agy Stop with a reason" \
  "$(agy Stop g-1 /w '{"terminationReason": "NO_TOOL_CALL", "continuationActive": false, "executionNum": 0}')" \
  "$(python3 -c 'import json, sys; print(json.dumps({"decision": "continue", "reason": sys.argv[1]}))' "$reason")"
[[ $(grep -c . "$log") == 1 ]] && jq -e '.path == "/restate/call/Owner/antigravity%3Ag-1/stop"' "$log" >/dev/null ||
  fail "agy Stop: sent $(cat "$log")"
: >"$log"
session "agy Stop it continues" "$(agy Stop g-1 /w '{"terminationReason": "NO_TOOL_CALL", "continuationActive": true}')" ""
session "agy Stop canceled by the human" "$(agy Stop g-1 /w '{"terminationReason": "USER_CANCELED", "continuationActive": false}')" ""
# agy 1.5.21 sends the stop after a refused one with continuationActive false; executionNum counts the refusals this
# turn and is 0 again at the next turn (measured), whose stop the gate asks about, as "agy Stop with a reason" does.
session "agy Stop after a refused one" \
  "$(agy Stop g-1 /w '{"terminationReason": "NO_TOOL_CALL", "continuationActive": false, "executionNum": 1}')" ""
[[ ! -s $log ]] || fail "agy Stop that continues, was canceled or was refused already sent $(cat "$log")"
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
[[ ! -s $log ]] || fail "agy SessionStart sent $(cat "$log")"
# A Claude Code chief's record follows its conversation too: a /clear starts a new one, which a crash then resumes.
mkdir -p "$tmp/claude-ledger"
jq -nc --argjson pid $$ '{procs: [{pid: $pid, start: "x"}], conv: "c-1", previous: null, pane: "block:c", session: "s",
                          cwd: "/w", config: null}' >"$tmp/claude-ledger/chief.json"
LEDGER_DIR=$tmp/claude-ledger COS_ROLE=chief session "claude SessionStart after /clear" \
  '{"hook_event_name": "SessionStart", "session_id": "c-2", "source": "clear", "cwd": "/w"}' ""
jq -e '.conv == "c-2" and .previous == "c-1"' "$tmp/claude-ledger/chief.json" >/dev/null ||
  fail "claude SessionStart after /clear: chief.json $(cat "$tmp/claude-ledger/chief.json")"
[[ ! -s $log ]] || fail "claude SessionStart after /clear sent $(cat "$log")"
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
mkdir -p "${cursor%/*}" && echo '{}' >"$cursor" && : >"$log"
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
[[ ! -s $log ]] || fail "PreCompact sent $(cat "$log")"
# The push hold, through the hook as cos start registers it (`cos claim-hook --harness <kind> || true`, run by sh -c
# with a `cos` on PATH): a lead's git push and gh pr create are denied unless the commit each sends has a passing
# cos verify record of the task's check and a clean brief check, as cos queue reads a ready PR.
export COS_STATE=$tmp/lead-state
mkdir -p "$tmp/bin" "$COS_STATE"
printf '#!/bin/sh\nPYTHONPATH=%q exec python3.13 -c "import sys; from cos import cli; sys.exit(cli.main())" "$@"\n' \
  "${root%/cos}" >"$tmp/bin/cos"
# ledger show --json: the task in task.json by its id, unknown_task for another, garbage while ledger.broken exists.
cat >"$tmp/bin/ledger" <<SH
#!/bin/sh
echo "\$*" >>"$tmp/ledger.log"
[ ! -e "$tmp/ledger.broken" ] || { echo 'Traceback'; exit 2; }
[ "\$1 \$2 \$3" = "show --json \$(jq -r .id "$tmp/task.json")" ] && exec cat "$tmp/task.json"
echo '{"error": "unknown_task", "message": "Unknown task: '"\$3"'"}' >&2
exit 1
SH
chmod +x "$tmp/bin/cos" "$tmp/bin/ledger"
git init -q -b main "$tmp/lead-wt"
git -C "$tmp/lead-wt" commit -q --allow-empty -m init
git -C "$tmp/lead-wt" checkout -q -b feat
git -C "$tmp/lead-wt" commit -q --allow-empty -m one
one=$(git -C "$tmp/lead-wt" rev-parse HEAD)
task() {  # task <fields as JSON>: h-lead's task, its worktree the repo
  jq -n --argjson f "$1" --arg wt "$tmp/lead-wt" '{id: "h-lead", state: "active", fields: ({worktree: $wt} + $f)}' \
    >"$tmp/task.json"
}
verified() {  # verified <sha>: cos verify's passing record of make test at sha, where judge reads it
  mkdir -p "$COS_STATE/verify"
  touch "$COS_STATE/verify/$1.running"  # the marker a run makes before its record
  jq -n --arg s "$1" '{sha: $s, command: "make test", verdict: "pass", exit: 0, why: [], units: null}' \
    >"$COS_STATE/verify/$1.json"
}
checked() {  # checked <sha>: a brief check at sha that reads clean
  mkdir -p "$tmp/lead-wt/.cos/brief-check"
  printf '# sha: %s\n## Rules\n(none)\n## Writers\n(none)\n## Deleting paths\n(none)\n' "$1" \
    >"$tmp/lead-wt/.cos/brief-check/$1.md"
}
pre() {  # pre <harness> <command> [<cwd>]: the hook's reply to a PreToolUse of command, in the lead's environment
  jq -nc --arg c "${3:-$tmp/lead-wt}" --arg cmd "$2" \
    '{hook_event_name: "PreToolUse", session_id: "h-1", tool_name: "Bash", cwd: $c, tool_input: {command: $cmd}}' |
    env PATH="$tmp/bin:$PATH" "${lead_env[@]}" sh -c "cos claim-hook --harness $1 || true" 2>&1
}
denies() {  # denies <label> <reason> <command> [<cwd>] [<harness>]
  local out
  out=$(pre "${5:-claude-code}" "$3" "${4:-}")
  jq -e --arg r "$2" '. == {hookSpecificOutput: {hookEventName: "PreToolUse", permissionDecision: "deny",
                                                 permissionDecisionReason: $r}}' <<<"$out" >/dev/null ||
    fail "$1: replied '$out', want the reason '$2'"
}
allows() {  # allows <label> <command> [<cwd>]
  local out
  out=$(pre claude-code "$2" "${3:-}")
  [[ -z $out ]] || fail "$1: replied '$out'"
}
unready() {  # unready <sha> <reasons>: the hold's reason
  printf "cos holds a lead's push and PR until the head is ready: %s. Clear each at %s (cos verify; the brief check, step 3 of your terms), then retry" \
    "$2" "${1:0:7}"
}
unnamed="cos holds a lead's push and PR to a commit it can name, and cannot name the one this sends: run \`git push origin HEAD\` or \`git push -u origin <branch>\`, and \`gh pr create\` with no --head or a local branch's, from the worktree"
lead_env=(LEDGER_DIR="$tmp/lead-ledger" LEDGER_AS=h-lead)
task '{"brief": "/briefs/h.md", "check": "make test"}'
both="not verified at ${one:0:7}: no record; rules not checked at ${one:0:7}: .cos/brief-check/$one.md is missing"
denies "a push of an unverified, unchecked head" "$(unready "$one" "$both")" "git push -u origin feat"
denies "gh pr create at that head" "$(unready "$one" "$both")" "gh pr create --fill"
denies "a push from another cwd, through cd" "$(unready "$one" "$both")" "cd '$tmp/lead-wt' && git push" "$tmp"
denies "a push under timeout" "$(unready "$one" "$both")" "timeout 60 git push origin HEAD"
denies "a push in bash -c" "$(unready "$one" "$both")" "bash -c 'git push origin HEAD'"
denies "a Codex lead's push" "$(unready "$one" "$both")" "git push origin HEAD" "" codex
verified "$one"
denies "a verified head with no brief check" \
  "$(unready "$one" "rules not checked at ${one:0:7}: .cos/brief-check/$one.md is missing")" "git push origin HEAD"
checked "$one"
allows "a push of a verified, checked head" "git push -u origin feat"
allows "a force push of it" "git push --force-with-lease origin +HEAD:refs/heads/feat"
allows "gh pr create at it, its body a heredoc" "gh pr create --title t --body \"\$(cat <<'EOF'
## Why
git push --all
EOF
)\""
allows "a push from another cwd, through git -C" "git -C '$tmp/lead-wt' push origin feat" "$tmp"
git -C "$tmp/lead-wt" branch -q ready
git -C "$tmp/lead-wt" commit -q --allow-empty -m two
two=$(git -C "$tmp/lead-wt" rev-parse HEAD)
both="not verified at ${two:0:7}: no record; rules not checked at ${two:0:7}: .cos/brief-check/$two.md is missing"
denies "a push once the head moved" "$(unready "$two" "$both")" "git push origin feat"
allows "a push of the ready commit, not HEAD" "git push origin ready:refs/heads/feat"
allows "gh pr create from the ready branch" "gh -R o/r pr create --head ready --fill"
denies "gh pr create from HEAD" "$(unready "$two" "$both")" "gh pr create -B main --fill"
denies "a ready push, then HEAD's" "$(unready "$two" "$both")" "git push origin ready && git push origin HEAD"
allows "a delete" "git push origin :old && git push -d origin older"
allows "a heredoc's body that names a push" "cat >notes.md <<'EOF'
git push origin HEAD
EOF"
for cmd in "git push --all origin" "git push --mirror" "git push origin --tags" "git push origin \$BRANCH" \
           "git push origin \"\$(git branch --show-current)\"" "cd \"\$WT\" && git push" "git push origin tag v1" \
           "gh pr create --head \"\$B\"" "gh pr create --head nowhere"; do
  denies "a push cos cannot name: $cmd" "$unnamed" "$cmd"
done
task '{"check": "make test"}'
denies "a verify-only task's unverified push" "$(unready "$two" "not verified at ${two:0:7}: no record")" \
  "git push origin HEAD"
verified "$two"
allows "a verify-only task's verified push, no brief check" "git push origin HEAD"
git -C "$tmp/lead-wt" commit -q --allow-empty -m three
task '{"pr": "https://github.com/o/r/pull/1"}'
for cmd in "git push origin HEAD" "git push --all origin"; do
  allows "a task with no brief and no check: $cmd" "$cmd"
done
echo '{"id": "driver", "fields": {}}' >"$tmp/task.json"
allows "LEDGER_AS naming no task, as a chief's" "git push origin HEAD"
task '{"brief": "/briefs/h.md", "check": "make test"}'
touch "$tmp/ledger.broken"
denies "a ledger it cannot read" "cos holds a lead's push and PR while it cannot read task h-lead (ledger show --json h-lead)" \
  "git push origin HEAD"
rm "$tmp/ledger.broken"
out=$(pre claude-code "git push origin HEAD \$($(printf '$(%.0s' {1..1000})")
jq -e '.hookSpecificOutput.permissionDecision == "deny" and (.hookSpecificOutput.permissionDecisionReason
       | startswith("cos holds a lead'"'"'s push and PR: cannot check this command (RecursionError: "))' \
  <<<"$out" >/dev/null || fail "a push the hold cannot read: replied '$out'"
: >"$tmp/ledger.log"
allows "a lead's command that sends nothing" "git status && ledger say h-lead 'holding push: rebasing'"
lead_env=(LEDGER_DIR="$tmp/lead-ledger")
allows "a session with no LEDGER_AS" "git push origin HEAD"
lead_env=(LEDGER_AS=h-lead)
allows "a session with no LEDGER_DIR" "git push origin HEAD"
[[ ! -s $tmp/ledger.log ]] || fail "the hold read the ledger with nothing to hold: $(cat "$tmp/ledger.log")"
kill "$ingress"; wait "$ingress" 2>/dev/null || true; ingress=
echo "cos-claim: ok"
