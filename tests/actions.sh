#!/usr/bin/env bash
set -euo pipefail
unset COS_CHIEF_TOKEN LEDGER_DIR LEDGER_AS CLAUDE_CONFIG_DIR

root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/actions-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
trap 'chmod -R u+w "$tmp" 2>/dev/null; rm -rf "$tmp"' EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

mkdir -p "$tmp/bin" "$tmp/src"
cat >"$tmp/bin/claude" <<'SH'
#!/bin/bash
printf '%s\n' "$@" >>"$STUB/log"
exit 0
SH
printf '#!/bin/sh\nexit 1\n' >"$tmp/bin/gh"
printf '#!/bin/sh\n' >"$tmp/bin/osascript"
chmod +x "$tmp/bin/"*
export PATH="$tmp/bin:$PATH" STUB="$tmp" COS_STATE="$tmp/cos" HOME="$tmp/home" COS_SRC="$tmp/src"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
cursor="$COS_STATE/distill/last" day=$(date +%Y-%m-%d)
counts="$COS_STATE/distill/$day.actions.md" report="$COS_STATE/distill/$day.md"
mkdir -p "$COS_STATE/distill" "$COS_STATE/cos-x" "$COS_STATE/cos-y"

d() { python3 -c 'import datetime,sys; print((datetime.datetime.utcnow() - datetime.timedelta(days=int(sys.argv[1]))).strftime("%Y-%m-%d"))' "$1"; }
D20=$(d 20) D12=$(d 12) D8=$(d 8) D5=$(d 5)

task() {
  local f="$COS_STATE/$1/events.jsonl"
  jq -nc --arg t "$2" --arg at "$3" '{v: 3, kind: "new", task: $t, title: $t, at: $at}' >>"$f"
  [[ -z ${4:-} ]] || jq -nc --arg t "$2" --arg at "$4" '{v: 3, kind: "set", task: $t, fields: {state: "done"}, at: $at}' >>"$f"
}
wake() {
  jq -nc --arg l "$1" --arg id "$2" --arg t "$3" --arg at "$4" --arg c "$5" --argjson n "$6" --arg sha "$7" \
    --arg f "$8" --arg via "${9:-lead}" '{v: 1, kind: "wake", id: $id, at: $at, task: $t, lead: $t, owner: "claude-code:o",
    conv: (if $c == "null" then null else $c end), via: $via, pr: "https://github.com/o/r/pull/\($n)", number: $n,
    sha: $sha, flags: ($f | split(",")), failed: ["test"], threads: 0}' >>"$COS_STATE/$1/wakes.jsonl"
}
T() { mkdir -p "$HOME/.claude/projects/-w-$1"; out="$HOME/.claude/projects/-w-$1/$1.jsonl"; }
msg() { printf '<reason-message from="x/terminal" agent="cli" id="%s">\n%s\nfailed: test https://github.com/o/r/actions/runs/1/job/2\ndo: fix the failed checks; push once, then end your turn.\n</reason-message>\nFrom x, typed in a terminal.' "$1" "$2"; }
prompt() { jq -nc --arg ts "$1" --arg k "$2" --arg c "$3" '{parentUuid: null, isSidechain: false, type: "user",
  message: {role: "user", content: (if $k == "peer" then "Another Claude session sent a message:\n" + $c else $c end)},
  origin: {kind: $k}, isMeta: ($k == "peer"), version: "2.1.330", timestamp: $ts}' >>"$out"; }
queued() { jq -nc --arg ts "$1" --arg c "$2" '{isSidechain: false, type: "attachment", version: "2.1.330", timestamp: $ts,
  attachment: {type: "queued_command", prompt: $c, commandMode: "prompt", origin: {kind: "peer", from: "unknown"}, timestamp: $ts, isMeta: true}}' >>"$out"; }
noise() { jq -nc --arg ts "$1" --arg c "$2" '{type: "queue-operation", operation: "enqueue", timestamp: $ts, content: $c},
  {type: "api-request-blob", message: {role: "user", content: [{type: "text", text: $c}]}}' >>"$out"; }
tool() { jq -nc --arg ts "$1" --arg n "$2" --argjson i "$3" '{isSidechain: false, type: "assistant", timestamp: $ts,
  message: {role: "assistant", content: [{type: "thinking", thinking: ""}, {type: "tool_use", id: "toolu_1", name: $n, input: $i}]}}' >>"$out"; }
bash_() { tool "$1" Bash "$(jq -nc --arg c "$2" --argjson bg "${3:-false}" '{command: $c, description: "x", run_in_background: $bg}')"; }
result() { jq -nc --arg ts "$1" --arg o "$2" --arg s "${3:-}" '{isSidechain: false, type: "user", timestamp: $ts,
  message: {role: "user", content: [{tool_use_id: "toolu_1", type: "tool_result", content: $o, is_error: ($s != "")}]},
  toolUseResult: (if $s != "" then "Error: " + $o else {stdout: $o, stderr: "", interrupted: false} end)}' >>"$out"; }
sidechain() { jq -nc --arg ts "$1" '{isSidechain: true, type: "assistant", timestamp: $ts,
  message: {role: "assistant", content: [{type: "tool_use", id: "toolu_s", name: "Bash", input: {command: "git rebase main"}}]}}' >>"$out"; }

H1="WAKE ci-failed · PR #1 @ 1111111"
task cos-x t1 "${D20}T09:00:00Z" "${D12}T12:00:00Z"
wake cos-x w-x1 t1 "${D12}T10:00:00Z" claude-code:c1 1 1111111aaaa ci-failed
T c1
prompt "${D12}T09:00:00.100Z" human "Implement CANARY_BRIEF"
noise "${D12}T10:00:00.050Z" "$(msg 01RX1 "$H1")"
bash_ "${D12}T10:00:05.250Z" "git rebase origin/main  # decoy CANARY_DECOY"
result "${D12}T10:05:00.000Z" "rebased CANARY_OUTPUT"
queued "${D12}T10:00:00.040Z" "$(msg 01RX1 "$H1")"
bash_ "${D12}T10:05:01.5Z" "make test >.cos/make-test.log 2>&1" true
result "${D12}T10:05:01.700Z" "Command running in background with ID: b1"
bash_ "${D12}T10:05:02.000Z" "python3 - <<'EOF'
print('CANARY_HEREDOC')
git push && make lint
EOF"
result "${D12}T10:05:02.200Z" "boom CANARY_OUTPUT" string
bash_ "${D12}T10:05:03.000Z" "echo \"git rebase main && pytest CANARY_QUOTED\"; out=\$(make lint CANARY_SUBST); (make lint CANARY_SUB)"
bash_ "${D12}T10:05:04.000Z" "cd /w/CANARY_PATH && FOO=1 timeout 60 git merge origin/main"
tool "${D12}T10:05:05.000Z" Edit '{"file_path":"/w/CANARY_PATH/a.py","old_string":"CANARY_EDIT","new_string":"b"}'
tool "${D12}T10:05:06.000Z" Read '{"file_path":"/w/CANARY_PATH/a.py"}'
sidechain "${D12}T10:05:06.500Z"
bash_ "${D12}T10:05:07.000Z" 'ledger say "$LEDGER_AS" "CANARY_SAY"'
prompt "${D12}T10:06:00.000Z" task-notification "<task-notification>
<task-id>b1</task-id>
<status>completed</status>
</task-notification>"
prompt "${D12}T10:06:30.000Z" peer "$(msg 01RX9 "cos: no ledger event from you for 30 minutes.")"
bash_ "${D12}T10:07:00.000Z" "git push -q"
prompt "${D12}T10:10:00.000Z" human "now do CANARY_NEXT"
bash_ "${D12}T10:10:05.000Z" "git rebase main"
printf '{"type":"assistant","message":{"content":[{"type":"tool_use","name":"Bash","input":{"command":"git rebase' >>"$out"

echo "${D20}T00:00:00Z" >"$cursor"
"$root/bin/distill.py" >"$tmp/run1" 2>&1 || fail "run 1 failed: $(cat "$tmp/run1")"
row() { jq -c --arg w "$2" 'select(.wake == $w)' "$COS_STATE/$1/actions.jsonl" | tail -1; }
jq -e '.v == 1 and .status == "labelled" and .end == "prompt" and .task == "t1" and .ledger == "cos-x"
  and .labels == ["make:test", "edit:python-heredoc", "other", "git:merge", "edit:tool", "bookkeeping", "git:push"]
  and .counts["make:test"] == 1 and .claude_code == "2.1.330" and .flags == ["ci-failed"] and .via == "lead"' \
  <<<"$(row cos-x w-x1)" >/dev/null || fail "t1's row: $(row cos-x w-x1)"
grep -qx 'Repeated fixes: .*\.actions\.md' "$tmp/log" || fail "the prompt names the counts file: $(cat "$tmp/log")"
grep -qxF -- "- none" "$counts" || fail "run 1: nothing repeats yet: $(cat "$counts")"

task cos-x t2 "${D20}T09:00:00Z" "${D5}T12:00:00Z"
wake cos-x w-x2a t2 "${D8}T10:00:00Z" claude-code:c2 2 2222222aaaa ci-failed
wake cos-x w-x2b t2 "${D8}T11:00:00Z" claude-code:c2 2 2333333aaaa ci-failed
T c2
prompt "${D8}T10:00:00.000Z" peer "$(msg 01RX2 "WAKE ci-failed · PR #2 @ 2222222")"
bash_ "${D8}T10:01:00.000Z" "make test 2>&1 | tail -3"
prompt "${D8}T11:00:00.000Z" peer "$(msg 01RX3 "WAKE ci-failed · PR #2 @ 2333333")"
bash_ "${D8}T11:01:00.000Z" "make test"
prompt "${D8}T11:30:00.000Z" human "thanks"
task cos-x t4 "${D20}T09:00:00Z" "${D5}T12:00:00Z"
wake cos-x w-x4 t4 "${D8}T10:00:00Z" claude-code:c4 4 4444444aaaa conflict
T c4
prompt "${D8}T10:00:00.000Z" peer "$(msg 01RX4 "WAKE conflict · PR #4 @ 4444444")"
bash_ "${D8}T10:01:00.000Z" "git merge origin/main"
prompt "${D8}T10:30:00.000Z" human "ok"
task cos-x t6 "${D20}T09:00:00Z" "${D5}T12:00:00Z"
wake cos-x w-x6 t6 "${D8}T10:00:00Z" null 6 6666666aaaa ci-failed
task cos-x t7 "${D20}T09:00:00Z" "${D5}T12:00:00Z"
wake cos-x w-x7 t7 "${D8}T10:00:00Z" codex:c7 7 7777777aaaa ci-failed
task cos-y t1 "${D20}T09:00:00Z" "${D5}T12:00:00Z"
wake cos-y w-y1 t1 "${D5}T10:00:00Z" claude-code:c5 11 1212121aaaa ci-failed resume
T c5
prompt "${D5}T10:00:00.000Z" human "$(msg 01RY1 "WAKE ci-failed · PR #11 @ 1212121")"
bash_ "${D5}T10:01:00.000Z" "timeout 300 make test"
bash_ "${D5}T12:00:01.500Z" "git rebase main"
task cos-y t3 "${D20}T09:00:00Z" "${D5}T12:00:00Z"
wake cos-y w-y3 t3 "${D5}T10:00:00Z" claude-code:c6 13 1313131aaaa ci-failed
T c6
prompt "${D5}T10:00:00.000Z" peer "$(msg 01RY3 "WAKE ci-failed · PR #13 @ 1313131")"
prompt "${D5}T10:00:30.000Z" peer "$(msg 01RY4 "WAKE review-threads · PR #14 @ 1414141")"
bash_ "${D5}T10:01:00.000Z" "make test"
prompt "${D5}T10:30:00.000Z" human "ok"
task cos-y t14 "${D20}T09:00:00Z" "${D5}T12:00:00Z"
wake cos-y w-y14 t14 "${D5}T10:00:30Z" claude-code:c6 14 1414141aaaa review-threads
task cos-y t8 "${D20}T09:00:00Z" "${D5}T12:00:00Z"
wake cos-y w-y8 t8 "${D5}T10:00:00Z" claude-code:c8 18 1818181aaaa ci-failed
task cos-y t9 "${D20}T09:00:00Z" "${D5}T12:00:00Z"
wake cos-y w-y9 t9 "${D5}T10:00:00Z" claude-code:c9 19 1919191aaaa review-threads
T c9
prompt "${D5}T10:00:00.000Z" human "something else"
task cos-y t10 "${D20}T09:00:00Z"
wake cos-y w-y10 t10 "${D5}T10:00:00Z" claude-code:c10 20 2020202aaaa ci-failed
T c10
prompt "${D5}T10:00:00.000Z" peer "$(msg 01RY10 "WAKE ci-failed · PR #20 @ 2020202")"
bash_ "${D5}T10:01:00.000Z" "make test"
task cos-y t11 "${D20}T09:00:00Z" "${D5}T12:00:00Z"
wake cos-y w-y11 t11 "${D5}T10:00:00Z" claude-code:c11 21 2121212aaaa ci-failed ask
task cos-y t12 "${D20}T09:00:00Z" "${D5}T12:00:00Z"
wake cos-y w-y12 t12 "${D5}T10:00:00Z" claude-code:c12 22 2222222bbbb review-threads
T c12
prompt "${D5}T10:00:00.000Z" peer "$(msg 01RY12 "WAKE review-threads · PR #22 @ 2222222")"
tool "${D5}T10:00:10.000Z" Grep '{"pattern":"CANARY_GREP"}'
prompt "${D5}T10:30:00.000Z" human "ok"
H13="WAKE conflict · PR #3 @ 1313131"
task cos-x t13 "${D20}T09:00:00Z" "${D5}T12:00:00Z"
wake cos-x w-x13r t13 "${D8}T09:00:00Z" claude-code:c13 3 1313131aaaa conflict release
wake cos-x w-x13a t13 "${D8}T10:00:00Z" claude-code:c13 3 1313131aaaa conflict
wake cos-x w-x13b t13 "${D8}T11:00:00Z" claude-code:c13 3 1313131aaaa conflict
T c13
# The retired cos-heartbeat: prefix, as an older transcript holds it, still marks a notice.
prompt "${D8}T09:00:00.000Z" peer "$(msg 01RX13R "cos-heartbeat: dependency t0 is done; cos-heartbeat set you active and cleared wait_for.")"
queued "${D8}T10:00:00.000Z" "$(msg 01RX13A "$H13")"
prompt "${D8}T10:00:01.000Z" peer "$(msg 01RX13A "$H13")"
bash_ "${D8}T10:01:00.000Z" "git merge origin/main"
prompt "${D8}T11:00:00.000Z" peer "$(msg 01RX13B "$H13")"
bash_ "${D8}T11:01:00.000Z" "make -C sub test; timeout -s KILL 60 npm --prefix x test"
bash_ "${D8}T11:02:00.000Z" "cat <<\\EOF
make test CANARY_BS
EOF
echo \"a <<EOF\"
make lint"
prompt "${D8}T11:30:00.000Z" human "ok"
mkdir -p "$COS_STATE/cos-z"; : >"$COS_STATE/cos-z/events.jsonl"
jq -nc --arg at "$(d 100)T10:00:00Z" '{v: 1, wake: "w-z1", at: $at, ledger: "cos-z", task: "t1", flags: ["ci-failed"],
  status: "labelled", end: "prompt", labels: ["make:test"], counts: {"make:test": 1}}' >"$COS_STATE/cos-z/actions.jsonl"
printf '{"v":1,"wake":"w-x2a","status":"CANARY_TORN' >>"$COS_STATE/cos-x/actions.jsonl"

snap() { (cd "$COS_STATE" && find . -type f ! -path "./distill/$day.jsonl" -exec shasum {} + | sort); }
echo "${D8}T00:00:00Z" >"$cursor"
was=$(snap)
dry=$("$root/bin/distill.py" --dry-run) || fail "dry run failed: $dry"
[[ $(snap) == "$was" ]] || fail "dry run changed a file: $(diff <(echo "$was") <(snap))"
grep -qF -- "- ci-failed: make:test on 3 tasks" <<<"$dry" || fail "dry run prints the counts: $dry"

"$root/bin/distill.py" >"$tmp/run2" 2>&1 || fail "run 2 failed: $(cat "$tmp/run2")"
[[ $(cat "$cursor") != "${D8}T00:00:00Z" ]] || fail "run 2 kept the cursor"
jq -e . "$COS_STATE/cos-x/actions.jsonl" >/dev/null || fail "torn tail: a line does not parse: $(cat "$COS_STATE/cos-x/actions.jsonl")"
[[ $(grep -c '"wake": "w-x1"' "$COS_STATE/cos-x/actions.jsonl") == 1 ]] || fail "t1's row written once"
status() { jq -r .status <<<"$(row "$1" "$2")"; }
for want in cos-x/w-x2a/labelled cos-x/w-x2b/labelled cos-x/w-x4/labelled cos-x/w-x6/no-conv cos-x/w-x7/unsupported \
  cos-y/w-y1/labelled cos-y/w-y3/two-prs cos-y/w-y8/no-transcript cos-y/w-y9/unreceived cos-y/w-y11/excluded-via \
  cos-y/w-y12/empty cos-x/w-x13r/excluded-via cos-y/w-y14/two-prs; do
  IFS=/ read -r l w s <<<"$want"
  [[ $(status "$l" "$w") == "$s" ]] || fail "status of $w: $(row "$l" "$w")"
done
[[ -z $(row cos-y w-y10) ]] || fail "an open window has no row: $(row cos-y w-y10)"
[[ $(row cos-x w-x2a | jq -c '[.end, .labels]') == '["next-wake",["make:test","other"]]' ]] || fail "w-x2a: $(row cos-x w-x2a)"
[[ $(row cos-y w-y1 | jq -c '[.end, .labels]') == '["close",["make:test"]]' ]] || fail "w-y1: $(row cos-y w-y1)"
[[ $(row cos-x w-x13a | jq -c '[.end, .labels]') == '["next-wake",["git:merge"]]' ]] || fail "w-x13a: $(row cos-x w-x13a)"
[[ $(row cos-x w-x13b | jq -c '[.end, .labels]') == '["prompt",["make:test","test:run","other","other","lint:run"]]' ]] ||
  fail "w-x13b: $(row cos-x w-x13b)"
[[ ! -s $COS_STATE/cos-z/actions.jsonl ]] || fail "an expired row is pruned: $(cat "$COS_STATE/cos-z/actions.jsonl")"
grep -h '"labels"' "$COS_STATE"/cos-?/actions.jsonl | jq -e 'select(.labels | index("git:rebase"))' >/dev/null &&
  fail "a decoy, sidechain or post-close rebase was attributed"
line="actions: eligible 11, attributed 8, labelled 7, empty 1, unreceived 1, no-transcript 1, unsupported 1, open 1, excluded 5"
grep -qxF "$line" "$counts" || fail "coverage line: $(cat "$counts")"
grep -qxF -- "- ci-failed: make:test on 3 tasks; on 1 of 4 attributed wakes without ci-failed" "$counts" ||
  fail "make:test on exactly 3 tasks: $(cat "$counts")"
[[ $(grep -c '^- ' "$counts") == 1 ]] || fail "only make:test repeats: $(cat "$counts")"

out=$("$root/bin/retro" --since "${D8}T00:00:00Z" 2>/dev/null)
jq -se 'map(select(.ledger == "cos-x" and .task == "t2")) | .[0].wakes | map(.id) == ["w-x2a", "w-x2b"]
  and .[0].actions == {labels: ["make:test", "other"], status: "labelled", end: "next-wake"}' <<<"$out" >/dev/null ||
  fail "retro attaches actions: $out"

for f in "$COS_STATE"/cos-?/actions.jsonl "$counts" "$report" "$tmp/log" "$COS_STATE/distill/$day.jsonl"; do
  ! grep -q CANARY "$f" || fail "canary text in $f: $(grep -o 'CANARY_[A-Z]*' "$f" | sort -u | tr '\n' ' ')"
done
! grep -q CANARY <<<"$out" || fail "canary text in retro output"
grep -q '"edit:python-heredoc"' "$COS_STATE/cos-x/actions.jsonl" || fail "expected labels missing"

jq -c 'select(.id != "w-y1")' "$COS_STATE/cos-y/wakes.jsonl" >"$tmp/w" && mv "$tmp/w" "$COS_STATE/cos-y/wakes.jsonl"
jq -c 'select(.wake != "w-y1")' "$COS_STATE/cos-y/actions.jsonl" >"$tmp/a" && mv "$tmp/a" "$COS_STATE/cos-y/actions.jsonl"
echo "${D8}T00:00:00Z" >"$cursor"
"$root/bin/distill.py" >/dev/null 2>&1 || fail "run 3 failed"
grep -qxF -- "- none" "$counts" || fail "two tasks do not repeat: $(cat "$counts")"

task cos-x t5 "${D20}T09:00:00Z" "${D5}T12:00:00Z"
wake cos-x w-x5 t5 "${D5}T10:00:00Z" claude-code:c99 5 5555555aaaa ci-failed
chmod 444 "$COS_STATE/cos-x/actions.jsonl"
was=$(shasum "$COS_STATE/cos-x/actions.jsonl")
echo "${D8}T00:00:00Z" >"$cursor"; rm -f "$report"
"$root/bin/distill.py" >/dev/null 2>&1 || fail "a failed actions write failed the run"
[[ $(cat "$cursor") != "${D8}T00:00:00Z" && $(shasum "$COS_STATE/cos-x/actions.jsonl") == "$was" ]] ||
  fail "a failed actions write: cursor $(cat "$cursor")"
grep -qxF -- "- cos-x: 1 rows not written, PermissionError" "$report" || fail "a failed write's report line: $(cat "$report")"
chmod 644 "$COS_STATE/cos-x/actions.jsonl"
echo "${D8}T00:00:00Z" >"$cursor"
"$root/bin/distill.py" >/dev/null 2>&1 || fail "run 5 failed"
[[ $(status cos-x w-x5) == no-transcript ]] || fail "the row comes next run: $(row cos-x w-x5)"
mkdir -p "$tmp/leads/projects/-w"; out="$tmp/leads/projects/-w/c8.jsonl"
prompt "${D5}T10:00:00.000Z" peer "$(msg 01RY8 "WAKE ci-failed · PR #18 @ 1818181")"
bash_ "${D5}T10:01:00.000Z" "git merge origin/main"
prompt "${D5}T10:30:00.000Z" human "ok"
echo "${D8}T00:00:00Z" >"$cursor"
COS_LEAD_CONFIG="$tmp/leads" "$root/bin/distill.py" >/dev/null 2>&1 || fail "run 6 failed"
[[ $(row cos-y w-y8 | jq -c '[.status, .labels]') == '["labelled",["git:merge"]]' ]] || fail "w-y8 found later: $(row cos-y w-y8)"
echo "actions: ok"
