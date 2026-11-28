#!/usr/bin/env bash
set -euo pipefail
unset COS_CHIEF_TOKEN LEDGER LEDGER_DIR LEDGER_AS CLAUDE_CODE_SESSION_ID REX_SESSION REX_BLOCK REX_AGENTS_RECORD \
  CLAUDE_CONFIG_DIR

root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/cos-claim-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
ingress=
trap '[[ -z $ingress ]] || { kill "$ingress"; wait "$ingress"; } 2>/dev/null || true; rm -rf "$tmp"' EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

cat >"$tmp/ingress.py" <<'PY'
import http.server, json, os, sys, time
class Ingress(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("content-length") or 0))
        if os.path.exists(sys.argv[1] + ".hang") and self.path.startswith(open(sys.argv[1] + ".hang").read()):
            time.sleep(3)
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
  python3 "$tmp/ingress.py" "$1" >"$1.port" &
  ingress=$!
  for _ in {1..50}; do [[ -s $1.port ]] && break; sleep 0.1; done
  export COS_RESTATE_INGRESS=http://127.0.0.1:$(cat "$1.port") COS_RESTATE_ADMIN=http://127.0.0.1:$(cat "$1.port")
}
serve "$tmp/ingress.log"
# reason-network who as the session: its own address here, me/<session id>; who.down fails the read.
mkdir -p "$tmp/bin"
cat >"$tmp/bin/reason-network" <<SH
#!/bin/sh
echo "\$CLAUDE_CODE_SESSION_ID \$*" >>"$tmp/who.log"
[ "\$1 \$2" = "who --json" ] || exit 2
[ -e "$tmp/who.down" ] && exit 1
printf '{"person": "me", "sessions": [{"is_me": true, "status": "online", "address": "me/%s", "since": 1}]}' "\$CLAUDE_CODE_SESSION_ID"
SH
chmod +x "$tmp/bin/reason-network"
export REASON_NETWORK=$tmp/bin/reason-network
export COS_STATE=$tmp/state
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
# Requests but each push's Owner.remember, which remembered checks.
sent() { grep -v '"/restate/send/Owner/' "$tmp/ingress.log" 2>/dev/null | grep -c . || true; }
subs() { grep -v '"/restate/send/Owner/' "$tmp/ingress.log"; }
# The session's Owner.remember after its push: its address, Rex pane and recipe (worktree as cwd, this machine).
remembered() {
  local label=$1 conv=$2
  grep '"/restate/send/Owner/' "$tmp/ingress.log" | tail -n 1 | jq -e --arg c "claude-code:$conv" --arg s "$conv" \
    --arg wt "$tmp/wt" '.path == "/restate/send/Owner/" + ($c | @uri) + "/remember" and .body == {address: ("me/" + $s),
      recipe: {name: null, launcher: null, harness: "claude-code", cwd: $wt, config_dir: null, recorded: null,
               machine: {reason: "box", rex: "https://box.ts.net"}}}' >/dev/null ||
    fail "$label: remembered $(grep '/Owner/' "$tmp/ingress.log" | tail -n 1)"
}
none() { [[ $(sent) == "$2" ]] || fail "$1: sent $(cat "$tmp/ingress.log")"; }
subscribed() {
  local label=$1 conv=$2 dst=${3:-$branch} n=$4 extra=${5:-'{address: ("me/" + $s)}'}
  [[ $(sent) == "$n" ]] || fail "$label: $(sent) requests, want $n: $(cat "$tmp/ingress.log" 2>/dev/null)"
  subs | tail -n 1 | jq -e --arg c "claude-code:$conv" --arg s "$conv" --arg b "$dst" --arg wt "$tmp/wt" \
    --arg sha "$(git -C "$tmp/wt" rev-parse "$dst")" \
    '(.body.sub.push.at | type) == "number"
     and .path == "/restate/send/Branch/" + ("o/r " + $b | @uri) + "/subscribe"
     and .idem == "sub:o/r:\($b):\($c):\($sha):\(.body.sub.push.at)"
     and .body == {sub: ({conv: $c, worktree: $wt, via: "push", push: {sha: $sha, at: .body.sub.push.at}}
                         + '"$extra"')}' >/dev/null ||
    fail "$label: sent $(subs | tail -n 1)"
}

mkdir -p "$COS_STATE"
echo '{"reason": "box", "rex": "https://box.ts.net"}' >"$COS_STATE/machine.json"
hook "cd, then push, from another cwd" s-1 "$tmp/elsewhere" "echo canary-7f3 && cd '$tmp/wt' && git push origin $branch"
subscribed "cd, then push, from another cwd" s-1 "$branch" 1
remembered "cd, then push, from another cwd" s-1
! grep -rq canary-7f3 "$tmp/state" "$tmp/ingress.log" || fail "the command text was stored or sent"

git -C "$tmp/wt" commit -q --allow-empty -m two
git -C "$tmp/wt" branch -q -u "origin/$branch"
CLAUDE_CODE_SESSION_ID=s-2 hook "git -C, no refspec, session id from the environment" "" "$tmp/elsewhere" "git -C '$tmp/wt' push"
subscribed "git -C push, a second session's push" s-2 "$branch" 2

echo x >"$tmp/wt/f" && git -C "$tmp/wt" add f
hook "git stash push" s-3 "$tmp/wt" "git stash push -q"
none "git stash push" 2
git -C "$tmp/wt" stash pop -q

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
           '{"session_id": "s-7", "cwd": "'"$tmp/wt"'", "tool_input": {"command": "git push \"unbalanced"}}'; do
  out=$(printf '%s' "$bad" | python3 "$root/bin/claim.py" 2>&1) || fail "bad payload: exited $?: $bad"
  [[ -z $out ]] || fail "bad payload printed '$out': $bad"
done
none "bad payloads" 3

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
hook "main, once origin/HEAD names another default" s-6 "$tmp/wt" "git push origin main"
subscribed "main, not the default" s-6 main 5

git -C "$tmp/wt" checkout -q "$branch"
git -C "$tmp/wt" commit -q --allow-empty -m lead
LEDGER_DIR=$tmp/state/cos-x LEDGER_AS=a-lead hook "a task's push" s-10 "$tmp/wt" "git push origin $branch"
subscribed "a task's push names its task" s-10 "$branch" 6 \
  '{address: ("me/" + $s), task: {ledger: "cos-x", id: "a-lead"}}'
git -C "$tmp/wt" commit -q --allow-empty -m bad-lead
LEDGER_DIR=$tmp/state/cos-x LEDGER_AS="not a name" hook "a bad LEDGER_AS" s-10 "$tmp/wt" "git push origin $branch"
subscribed "a bad LEDGER_AS names no task" s-10 "$branch" 7
git -C "$tmp/wt" commit -q --allow-empty -m driver
LEDGER_DIR=$tmp/state/cos-x LEDGER_AS=driver hook "the chief's push" s-10 "$tmp/wt" "git push origin $branch"
subscribed "the chief's push names no task" s-10 "$branch" 8
git -C "$tmp/wt" commit -q --allow-empty -m by-name
LEDGER=cos-y LEDGER_DIR=$tmp/state/cos-x LEDGER_AS=a-lead hook "LEDGER names the ledger" s-10 "$tmp/wt" \
  "git push origin $branch"
subscribed "LEDGER names the task's ledger" s-10 "$branch" 9 '{address: ("me/" + $s), task: {ledger: "cos-y", id: "a-lead"}}'
git -C "$tmp/wt" commit -q --allow-empty -m no-reason
touch "$tmp/who.down"
hook "reason-network who fails" s-10 "$tmp/wt" "git push origin $branch"
rm "$tmp/who.down"
subscribed "a push whose address read fails sends no address" s-10 "$branch" 10 '{}'
[[ $(grep -c "^s-10 who --json$" "$tmp/who.log") == 5 ]] || fail "who is read once per push, as the session: $(cat "$tmp/who.log")"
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
jq -n --arg u https://github.com/o/r/pull/ '
  def row(n; subs): {service_key: ($u + n), value_utf8: (subs | tojson)};
  def call(n): "/restate/call/PR/" + ($u + n | @uri) + "/session";
  {"/query": {rows: [row("1"; [{conv: "claude-code:s-1", status: "active"}, {conv: "claude-code:s-2", status: "offline"}]),
                     row("2"; [{conv: "claude-code:s-1", status: "offline"}]),
                     row("3"; [{conv: "claude-code:s-1", status: "declined"}]),
                     row("4"; [{conv: "claude-code:s-10", status: "active"}]),
                     {service_key: ($u + "5"), value_utf8: "not json"},
                     row("6"; [{conv: "claude-code:s-1", status: "offline"}]),
                     row("7"; [{owner: "claude-code:s-1", conv: "claude-code:s-1", status: "active", pinned: true}]),
                     row("8"; [{owner: "claude-code:s-1", conv: "claude-code:s-1", status: "offline", pinned: true}])]},
   (call("2")): {changed: true, packet: "WAKE ci-failed · PR #2\nYou own this wake."},
   (call("6")): {changed: true, packet: null}}' >"$log.replies"
serve "$log"
# session: runs the hook and writes its run time, spawn to exit, to $tmp/took; no python3 start of this script is in it.
session() {
  local label=$1 payload=$2 want=$3 out
  rm -f "$tmp/took"
  out=$(printf '%s' "$payload" | python3 -c 'import subprocess, sys, time
t = time.monotonic(); rc = subprocess.run(sys.argv[2:]).returncode
open(sys.argv[1], "w").write(f"{time.monotonic() - t:.3f}"); sys.exit(rc)' "$tmp/took" python3 "$root/bin/claim.py" 2>&1) ||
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

session "SessionEnd" '{"hook_event_name": "SessionEnd", "session_id": "s-1", "reason": "prompt_input_exit"}' ""
requests "SessionEnd sends live false to each PR where the session or its pinned entry is active" 3 \
  ".[1] == $(call send 1 false) and .[2] == $(call send 7 false)"
: >"$log"
session "SessionStart resume" '{"hook_event_name": "SessionStart", "session_id": "s-1", "source": "resume"}' \
  "cos: a WAKE for https://github.com/o/r/pull/2 came while this session was closed:
WAKE ci-failed · PR #2
You own this wake."
requests "SessionStart resume calls live true, with its own address, on each PR where its unpinned entry is offline" 3 \
  ".[1] == $(call call 2 true ', address: "me/s-1"') and .[2] == $(call call 6 true ', address: "me/s-1"')"
: >"$log"
for skip in '{"hook_event_name": "SessionStart", "session_id": "s-1", "source": "startup"}' \
            '{"hook_event_name": "SessionEnd", "session_id": "bad id"}'; do
  session "skipped: $skip" "$skip" ""
done
[[ ! -s $log ]] || fail "SessionStart startup or a bad session id sent $(cat "$log")"
# A task's session at its first start claims the task while it names no conversation, and remembers its address,
# pane and recipe (rex-agents' record but its env); a resumed one only remembers, so a conv cleared by hand stays so.
mkdir -p "$tmp/rec" "$COS_STATE"
cp "$tmp/state/machine.json" "$COS_STATE/"
echo '{"kind": "claude", "id": "s-9", "cwd": "/w/lead", "model": "opus", "tab": true, "env": ["TOKEN=canary-9e1"]}' \
  >"$tmp/rec/lead-1.json"
task_session() {
  LEDGER=cos-x LEDGER_AS=lead-1 REX_SESSION=session:a REX_BLOCK=block:b REX_AGENTS_RECORD=$tmp/rec/lead-1.json \
    CLAUDE_CONFIG_DIR=/cfg session "$1" "{\"hook_event_name\": \"SessionStart\", \"session_id\": \"s-9\", \"source\": \"$2\", \"cwd\": \"/w/lead\"}" ""
}
remember='{path: "/restate/send/Owner/claude-code%3As-9/remember", idem: null, body: {address: "me/s-9",
  pane: {session: "session:a", block: "block:b"}, recipe: {name: "lead-1", launcher: null, harness: "claude-code",
  cwd: "/w/lead", config_dir: "/cfg", recorded: {cwd: "/w/lead", model: "opus", tab: true},
  machine: {reason: "box", rex: "https://box.ts.net"}}}}'
task_session "SessionStart startup of a task's session" startup
[[ $(grep -c . "$log") == 2 ]] && jq -se ".[0] == {path: \"/restate/send/Ledger/cos-x/append\",
  idem: \"conv:cos-x/lead-1:claude-code:s-9\", body: {argv: [\"set\", \"lead-1\", \"--if\", \"conv=\",
  \"conv=claude-code:s-9\"], actor: \"lead-1\"}} and .[1] == $remember" "$log" >/dev/null ||
  fail "SessionStart startup of a task's session sent $(cat "$log")"
! grep -q canary-9e1 "$log" || fail "the worker's env was sent"
: >"$log"
task_session "SessionStart resume of a task's session" resume
jq -se ".[0] == $remember and (map(.path) | index(\"/restate/send/Ledger/cos-x/append\")) == null" "$log" >/dev/null ||
  fail "SessionStart resume of a task's session sent $(cat "$log")"
: >"$log"
for hang in /query /restate/send/; do
  printf %s "$hang" >"$log.hang"
  session "SessionEnd, $hang hangs" '{"hook_event_name": "SessionEnd", "session_id": "s-1"}' ""
  [[ -s $tmp/took ]] && awk -v took="$(cat "$tmp/took")" 'BEGIN { exit !(took <= 1.3) }' ||
    fail "SessionEnd, $hang hangs: took $(cat "$tmp/took") s, over 1.3 s"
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
hooklog=$COS_STATE/.sessions/hook.log
[[ $(grep -c . "$hooklog") == 3 ]] &&
  sed -n 1p "$hooklog" | grep -qE "^[0-9T:-]+Z claude-code:s-1 SessionEnd: POST $COS_RESTATE_ADMIN/query: HTTP 500: \{\"message\": \"down\"\}$" &&
  sed -n 2p "$hooklog" | grep -qE "^[0-9T:-]+Z claude-code:s-1 SessionStart: POST $COS_RESTATE_ADMIN/query: HTTP 500: " &&
  sed -n 3p "$hooklog" | grep -qE "^[0-9T:-]+Z claude-code:s-1 SessionEnd: POST $COS_RESTATE_ADMIN/query: " ||
  fail "session hooks with restate-server down: hook.log '$(cat "$hooklog" 2>/dev/null)'"
echo "cos-claim: ok"
