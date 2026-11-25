#!/usr/bin/env bash
set -euo pipefail
unset COS_CHIEF_TOKEN LEDGER_DIR LEDGER_AS CLAUDE_CODE_SESSION_ID

root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/cos-claim-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
trap 'rm -rf "$tmp"' EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

export COS_STATE=$tmp/state GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
branch=juan/Feat-1
gh_url=https://github.com/O/R.git
mkdir -p "$tmp/remotes/O" "$tmp/elsewhere" "$tmp/bin"
git init -q --bare "$tmp/remotes/O/R.git"
git -C "$tmp/remotes/O/R.git" config receive.advertisePushOptions true
git init -q -b main "$tmp/wt"
git -C "$tmp/wt" commit -q --allow-empty -m init
# The remote's URL says github.com, so the hook accepts it; the pushes themselves reach the bare repo
# through an insteadOf that only the command (never the hook) sees.
git -C "$tmp/wt" remote add origin "$gh_url"
git -C "$tmp/wt" checkout -q -b "$branch"
git -C "$tmp/wt" commit -q --allow-empty -m one
store=$tmp/state/.sessions/subscriptions.json
hooklog=$tmp/state/.sessions/hook.log

# A Reason stub: the session in CLAUDE_CODE_SESSION_ID is_me, with an address that names it.
cat >"$tmp/bin/reason-network" <<'EOF'
#!/usr/bin/env bash
[[ $1 == who && $2 == --json ]] || exit 2
jq -nc --arg a "me/$CLAUDE_CODE_SESSION_ID" \
  '{person: "me", sessions: [{address: "other/x-1", is_me: false, status: "online", since: 1},
                             {address: $a, is_me: true, status: "online", since: 2}]}'
EOF
chmod +x "$tmp/bin/reason-network"
export REASON_NETWORK=$tmp/bin/reason-network

# fire <sid> <json fields>: the hook's stdout. Never fails the test by itself.
fire() {
  local sid=$1 out
  out=$(jq -nc --arg s "$sid" --argjson f "$2" '{session_id: $s} + $f' | python3 "$root/bin/claim.py" 2>"$tmp/err") ||
    fail "hook exited $? for $2"
  [[ ! -s $tmp/err ]] || fail "hook wrote to stderr: $(cat "$tmp/err")"
  printf '%s' "$out"
}
# hook <label> <sid> <cwd> <command>: run the command, then its PostToolUse hook, which must print nothing.
hook() {
  local label=$1 sid=$2 cwd=$3 command=$4 out
  (cd "$cwd" && GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0="url.$tmp/remotes/.insteadOf" \
    GIT_CONFIG_VALUE_0="${insteadof:-https://github.com/}" bash -c "$command") >/dev/null 2>&1 || true
  out=$(jq -nc --arg s "$sid" --arg c "$cwd" --arg cmd "$command" \
    '{hook_event_name: "PostToolUse", tool_name: "Bash", cwd: $c, tool_input: {command: $cmd}}
     + if $s == "" then {} else {session_id: $s} end' | python3 "$root/bin/claim.py" 2>&1) ||
    fail "$label: hook exited $?"
  [[ -z $out ]] || fail "$label: hook printed '$out'"
}
subscribers() { jq -c "[.branches[\"o/r $branch\"].subscribers[] | .conv | sub(\"claude-code:\"; \"\")]" "$store"; }
unchanged() { cmp -s "$tmp/kept" "$store" || fail "$1: store changed: $(cat "$store")"; }
keep() { cp "$store" "$tmp/kept"; }
head_sha() { git -C "$tmp/wt" rev-parse HEAD; }

hook "cd, then push, from another cwd" s-1 "$tmp/elsewhere" "echo canary-7f3 && cd '$tmp/wt' && git push origin $branch"
[[ -f $store ]] || fail "cd then push: no store in $(find "$tmp/state" -type f)"
jq -e --arg wt "$tmp/wt" --arg sha "$(head_sha)" \
  '.v == 1 and (.branches | keys) == ["o/r juan/Feat-1"] and (.prs | length) == 0
   and (.branches["o/r juan/Feat-1"] | .repo == "o/r" and .branch == "juan/Feat-1" and (.subscribers | length) == 1
     and (.subscribers[0] | .conv == "claude-code:s-1" and .address == "me/s-1" and .worktree == $wt and .via == "push"
       and .status == "active" and .push.sha == $sha and (.push.at | type) == "number"))' "$store" >/dev/null ||
  fail "cd then push: store $(cat "$store")"
! grep -rq canary-7f3 "$tmp/state" || fail "the command text was stored"
[[ ! -e $tmp/state/.sessions/claims ]] || fail "the hook wrote a claim file"

git -C "$tmp/wt" commit -q --allow-empty -m two
git -C "$tmp/wt" branch -q -u "origin/$branch"
CLAUDE_CODE_SESSION_ID=s-2 hook "git -C, no refspec, session id from the environment" "" "$tmp/elsewhere" "git -C '$tmp/wt' push"
[[ $(subscribers) == '["s-1","s-2"]' ]] || fail "a second session's push did not add a subscriber: $(subscribers)"
jq -e --arg sha "$(head_sha)" '.branches[] | .subscribers[1] | .push.sha == $sha and .address == "me/s-2"' "$store" >/dev/null ||
  fail "second subscriber: $(cat "$store")"

keep
echo x >"$tmp/wt/f" && git -C "$tmp/wt" add f
hook "git stash push" s-3 "$tmp/wt" "git stash push -q"
unchanged "git stash push"
git -C "$tmp/wt" stash pop -q

git -C "$tmp/wt" reset -q --hard HEAD~1
git -C "$tmp/wt" commit -q --allow-empty -m other-line
hook "failed push after another session's push" s-4 "$tmp/wt" "git push origin $branch; echo done"
unchanged "failed push"
git -C "$tmp/wt" checkout -q -b never-pushed
hook "failed push of a new branch" s-4 "$tmp/wt" "git push nowhere never-pushed; true"
[[ $(jq '.branches | length' "$store") == 1 ]] || fail "failed push: wrote $(cat "$store")"

git -C "$tmp/wt" checkout -q "$branch"
git -C "$tmp/wt" reset -q --hard "origin/$branch"
git -C "$tmp/wt" commit -q --allow-empty -m three
export GIT_COMMITTER_DATE="@$(( $(date +%s) - 700 )) +0000"
hook "stale push" s-5 "$tmp/wt" "git push origin HEAD"
unset GIT_COMMITTER_DATE
unchanged "stale reflog"

git -C "$tmp/wt" commit -q --allow-empty -m four
hook "push HEAD:refs/heads/<branch> with options" s-6 "$tmp/wt" "git -c core.x=1 push --force-with-lease -o ci.skip origin HEAD:refs/heads/$branch"
[[ $(subscribers) == '["s-1","s-2","s-6"]' ]] || fail "refspec with dst: $(subscribers)"
keep
hook "another session's no-op push of the same commit" s-8 "$tmp/wt" "git push origin $branch; true"
unchanged "no-op push of a pushed commit"
hook "another session's failed push of the same commit" s-8 "$tmp/wt" "git push nowhere-remote $branch; git push origin $branch; true"
unchanged "failed push of a pushed commit"

for bad in 'not json' '{"session_id": "s-7", "cwd": "/nonexistent", "tool_input": {"command": "git push"}}' \
           '{"hook_event_name": "PostToolUse", "session_id": "s-7", "cwd": "/nonexistent", "tool_input": {"command": "git push"}}' \
           '{"hook_event_name": "PostToolUse", "session_id": "bad id", "cwd": "'"$tmp/wt"'", "tool_input": {"command": "git push origin HEAD"}}' \
           '{"hook_event_name": "PostToolUse", "session_id": "s-7", "cwd": "'"$tmp/wt"'", "tool_input": {"command": "git push \"unbalanced"}}' \
           '{"hook_event_name": "Elicitation", "session_id": "s-7"}'; do
  out=$(printf '%s' "$bad" | python3 "$root/bin/claim.py" 2>&1) || fail "bad payload: exited $?: $bad"
  [[ -z $out ]] || fail "bad payload printed '$out': $bad"
done
unchanged "bad payloads"
[[ -s $hooklog ]] && grep -Eq '^[0-9T:Z-]+ \? JSONDecodeError' "$hooklog" || fail "bad payload: no failure line in hook.log: $(cat "$hooklog" 2>/dev/null)"
[[ $(wc -l <"$hooklog" | tr -d ' ') == 3 ]] || fail "hook.log: want a line per failed payload, got: $(cat "$hooklog")"

# Declined stays declined; a later push by another session appends a subscriber and replaces nobody.
jq '(.branches[].subscribers[] | select(.conv == "claude-code:s-6") | .status) = "declined"' "$store" >"$tmp/declined" && mv "$tmp/declined" "$store"
git -C "$tmp/wt" commit -q --allow-empty -m five
hook "a declined subscriber's next push" s-6 "$tmp/wt" "git push origin $branch"
jq -e --arg sha "$(head_sha)" '.branches[] | .subscribers[] | select(.conv == "claude-code:s-6")
  | .status == "declined" and .push.sha == $sha' "$store" >/dev/null ||
  fail "declined: its own push did not keep it declined at the new head: $(cat "$store")"
keep
hook "another session's no-op push after a decline" s-9 "$tmp/wt" "git push origin $branch"
unchanged "a no-op push after a decline"
git -C "$tmp/wt" commit -q --allow-empty -m six
hook "another session's push after a decline" s-9 "$tmp/wt" "git push origin $branch"
[[ $(subscribers) == '["s-1","s-2","s-6","s-9"]' ]] || fail "another session's push: $(subscribers)"
jq -e '.branches[] | [.subscribers[] | .status] == ["active","active","declined","active"]' "$store" >/dev/null ||
  fail "statuses after another session's push: $(cat "$store")"

# A remote that is not on github.com writes nothing.
git -C "$tmp/wt" remote add local "$tmp/remotes/O/R.git"
git -C "$tmp/wt" commit -q --allow-empty -m seven
keep
hook "a plain local remote" s-10 "$tmp/wt" "git push local $branch"
unchanged "a local remote"
for url in "https://github.com.evil.example/O/R.git" "git@gitlab.com:O/R.git" "https://example.com/github.com/O/R.git"; do
  git -C "$tmp/wt" remote set-url origin "$url"
  insteadof=${url%O/R*} hook "a lookalike remote $url" s-10 "$tmp/wt" "git push origin $branch"
  unchanged "remote $url"
done
# Every GitHub URL form is accepted, ssh host aliases included.
n=20
for url in "https://github.com/O/R.git" "https://tok@github.com/O/R" "git@github.com:O/R.git" "ssh://git@github.com/O/R.git" "git@github.com-work:O/R.git"; do
  n=$((n + 1))
  git -C "$tmp/wt" remote set-url origin "$url"
  git -C "$tmp/wt" commit -q --allow-empty -m "form $n"
  insteadof=${url%O/R*} hook "remote $url" "s-$n" "$tmp/wt" "git push origin $branch"
  [[ $(subscribers | jq -r '.[-1]') == "s-$n" ]] || fail "remote $url was refused: $(subscribers)"
done
git -C "$tmp/wt" remote set-url origin "$gh_url"

# The default branch writes nothing: main when origin/HEAD is unknown, whatever origin/HEAD names when known.
git -C "$tmp/wt" checkout -q main
git -C "$tmp/wt" commit -q --allow-empty -m on-main
keep
hook "main, default branch unknown" s-10 "$tmp/wt" "git push origin main"
unchanged "main with an unknown default"
git -C "$tmp/wt" symbolic-ref refs/remotes/origin/HEAD refs/remotes/origin/main
git -C "$tmp/wt" commit -q --allow-empty -m on-main-2
hook "main, default branch known" s-10 "$tmp/wt" "git push origin main"
unchanged "main with a known default"
git -C "$tmp/wt" symbolic-ref refs/remotes/origin/HEAD refs/remotes/origin/develop
git -C "$tmp/wt" checkout -q -b develop
git -C "$tmp/wt" commit -q --allow-empty -m on-develop
hook "develop, the known default" s-10 "$tmp/wt" "git push origin develop"
unchanged "the known default develop"
git -C "$tmp/wt" checkout -q "$branch"

# gh pr create: the PR URL in tool_response.stdout subscribes the conversation to the PR.
pr=https://github.com/o/r/pull/12
[[ -z $(fire s-30 '{"hook_event_name": "PostToolUse", "cwd": "'"$tmp/wt"'", "tool_input": {"command": "gh pr create --fill"},
  "tool_response": {"stdout": "Creating pull request\nhttps://github.com/O/R/pull/12\n", "stderr": "", "interrupted": false}}') ]] ||
  fail "gh pr create printed"
jq -e --arg wt "$tmp/wt" --arg pr "$pr" '.prs[$pr] | .number == 12 and .repo == "o/r" and .owner == null
  and (.subscribers | length) == 1 and (.subscribers[0] | .conv == "claude-code:s-30"
  and .via == "pr-create" and .address == "me/s-30" and .worktree == $wt and .status == "active")' "$store" >/dev/null ||
  fail "gh pr create: $(cat "$store")"
keep
fire s-31 '{"hook_event_name": "PostToolUse", "cwd": "'"$tmp/wt"'", "tool_input": {"command": "gh pr view https://github.com/o/r/pull/12"},
  "tool_response": {"stdout": "https://github.com/o/r/pull/12\n"}}' >/dev/null
fire s-31 '{"hook_event_name": "PostToolUse", "cwd": "'"$tmp/wt"'", "tool_input": {"command": "gh pr create"},
  "tool_response": {"stdout": "a pull request create failed\n"}}' >/dev/null
fire s-31 '{"hook_event_name": "PostToolUse", "cwd": "'"$tmp/wt"'", "tool_input": {"command": "echo gh pr create"},
  "tool_response": {"stdout": "https://github.com/o/r/pull/13\n"}}' >/dev/null
unchanged "a gh command that created no PR"
fire s-32 '{"hook_event_name": "PostToolUse", "cwd": "'"$tmp/wt"'", "tool_input": {"command": "gh pr create --fill 2>&1"},
  "tool_response": "https://github.com/o/r/pull/12\n"}' >/dev/null
[[ $(jq -r --arg pr "$pr" '[.prs[$pr].subscribers[].conv] | join(",")' "$store") == claude-code:s-30,claude-code:s-32 ]] ||
  fail "gh pr create with a string tool_response: $(cat "$store")"

# gh's own options before or inside the subcommand do not hide the create.
n=50
for cmd in "gh -R o/r pr create --fill" "gh --repo=o/r pr create" "gh -Ro/r pr create" "gh pr create -R o/r" "gh --hostname github.com pr create"; do
  n=$((n + 1))
  fire "s-$n" '{"hook_event_name": "PostToolUse", "cwd": "'"$tmp/wt"'", "tool_input": {"command": "'"$cmd"'"},
    "tool_response": {"stdout": "https://github.com/o/r/pull/20\n"}}' >/dev/null
  jq -e --arg c "claude-code:s-$n" '.prs["https://github.com/o/r/pull/20"].subscribers | any(.conv == $c)' "$store" >/dev/null ||
    fail "$cmd: did not subscribe: $(cat "$store")"
done
fire s-60 '{"hook_event_name": "PostToolUse", "cwd": "'"$tmp/wt"'", "tool_input": {"command": "gh -R o/r pr view create"},
  "tool_response": {"stdout": "https://github.com/o/r/pull/20\n"}}' >/dev/null
! jq -e '.prs["https://github.com/o/r/pull/20"].subscribers | any(.conv == "claude-code:s-60")' "$store" >/dev/null ||
  fail "gh pr view create subscribed"
# A failed create (no URL) is logged; a declined subscriber stays declined; two creates pair with two URLs.
grep -q 'PostToolUse ValueError: gh pr create printed no PR URL' "$hooklog" || fail "no log line for a create with no URL: $(cat "$hooklog")"
fire s-34 '{"hook_event_name": "PostToolUse", "cwd": "'"$tmp/wt"'", "tool_input": {"command": "gh pr create"},
  "tool_response": {"stdout": "https://github.com/o/r/pull/14\n"}}' >/dev/null
jq '(.prs["https://github.com/o/r/pull/14"].subscribers[0].status) = "declined"' "$store" >"$tmp/d" && mv "$tmp/d" "$store"
keep
fire s-34 '{"hook_event_name": "PostToolUse", "cwd": "'"$tmp/wt"'", "tool_input": {"command": "gh pr create"},
  "tool_response": {"stdout": "https://github.com/o/r/pull/14\n"}}' >/dev/null
unchanged "gh pr create by a declined subscriber"
fire s-35 '{"hook_event_name": "PostToolUse", "cwd": "'"$tmp/wt"'", "tool_input": {"command": "gh pr create; gh pr create"},
  "tool_response": {"stdout": "https://github.com/o/r/pull/15\nhttps://github.com/o/r/pull/16\n"}}' >/dev/null
[[ $(jq -r '[.prs["https://github.com/o/r/pull/15"], .prs["https://github.com/o/r/pull/16"] | .subscribers[0].conv] | join(",")' "$store") == claude-code:s-35,claude-code:s-35 ]] ||
  fail "two creates: $(cat "$store")"

# SessionEnd: every subscriber with this conv goes offline, in branches and PRs; the others do not.
[[ -z $(fire s-1 '{"hook_event_name": "SessionEnd", "reason": "other", "cwd": "'"$tmp/wt"'"}') ]] || fail "SessionEnd printed"
jq -e '[.branches[].subscribers[] | select(.conv == "claude-code:s-1")]
  | length == 1 and .[0].status == "offline" and .[0].offline.why == "session ended"' "$store" >/dev/null &&
  jq -e '([.branches[].subscribers[] | select(.conv != "claude-code:s-1" and .status == "offline")] | length) == 0' "$store" >/dev/null ||
  fail "SessionEnd: $(cat "$store")"
fire s-30 '{"hook_event_name": "SessionEnd", "reason": "prompt_input_exit"}' >/dev/null
jq -e --arg pr "$pr" '.prs[$pr].subscribers | [.[] | .status] == ["offline","active"] and .[0].offline.why == "session ended"' "$store" >/dev/null ||
  fail "SessionEnd on a PR subscriber: $(cat "$store")"
jq -s -e 'map(select(.kind == "offline")) | length >= 2' "$tmp/state/.sessions/subscriptions.jsonl" >/dev/null || fail "SessionEnd: no offline event"

# SessionStart: only a resume does anything. The missed packet is printed once and the resumer owns the PR.
jq --arg pr "$pr" '.prs[$pr].missed = {key: "k1", packet: "PACKET one\nline two"}
  | .prs[$pr].subscribers += [{conv: "claude-code:s-33", address: null, address_at: null, worktree: null, via: "watch",
                               status: "declined", since: "2026-01-01T00:00:00Z"}]' "$store" >"$tmp/m" && mv "$tmp/m" "$store"
keep
[[ -z $(fire s-30 '{"hook_event_name": "SessionStart", "source": "startup"}') ]] || fail "SessionStart startup printed"
unchanged "SessionStart startup"
[[ -z $(fire s-33 '{"hook_event_name": "SessionStart", "source": "resume"}') ]] || fail "a declined subscriber got the packet"
[[ -z $(fire s-99 '{"hook_event_name": "SessionStart", "source": "resume"}') ]] || fail "a stranger got the packet"
jq -e --arg pr "$pr" '.prs[$pr].missed.key == "k1" and .prs[$pr].subscribers[2].status == "declined"' "$store" >/dev/null ||
  fail "a declined subscriber or a stranger changed the missed packet: $(cat "$store")"
out=$(fire s-30 '{"hook_event_name": "SessionStart", "source": "resume"}')
[[ $out == $'PACKET one\nline two' ]] || fail "SessionStart resume printed '$out'"
jq -e --arg pr "$pr" '.prs[$pr] | .owner == "claude-code:s-30" and .missed == null
  and .replayed.key == "k1" and .replayed.conv == "claude-code:s-30"
  and .subscribers[0].status == "active" and (.subscribers[0] | has("offline") | not)' "$store" >/dev/null ||
  fail "SessionStart resume: $(cat "$store")"
[[ -z $(fire s-30 '{"hook_event_name": "SessionStart", "source": "resume"}') ]] || fail "the missed packet printed twice"
# A returning subscriber never takes over a live owner: s-32 resumes while s-30 owns the PR.
jq --arg pr "$pr" '.prs[$pr].missed = {key: "k2", packet: "PACKET two"}' "$store" >"$tmp/m" && mv "$tmp/m" "$store"
keep
[[ -z $(fire s-32 '{"hook_event_name": "SessionStart", "source": "resume"}') ]] || fail "a non-owner took the packet"
jq -e --arg pr "$pr" '.prs[$pr] | .owner == "claude-code:s-30" and .missed.key == "k2"' "$store" >/dev/null ||
  fail "a resume while another session owns the PR: $(cat "$store")"
jq --arg pr "$pr" '.prs[$pr].missed = null' "$store" >"$tmp/m" && mv "$tmp/m" "$store"
fire s-1 '{"hook_event_name": "SessionStart", "source": "resume"}' >/dev/null
jq -e '[.branches[].subscribers[] | .status] == ["active","active","declined","active","active","active","active","active","active"]
  and ([.branches[].subscribers[] | select(.conv == "claude-code:s-1") | .address] == ["me/s-1"])' "$store" >/dev/null ||
  fail "SessionStart resume on a branch subscriber: $(cat "$store")"

# A corrupt store is never touched: the hook logs it and exits 0.
echo '{"v": 1,' >"$store"
keep
git -C "$tmp/wt" commit -q --allow-empty -m eight
hook "a corrupt store" s-40 "$tmp/wt" "git push origin $branch"
fire s-1 '{"hook_event_name": "SessionEnd"}' >/dev/null
unchanged "a corrupt store"
grep -q 'PostToolUse Corrupt' "$hooklog" && grep -q 'SessionEnd Corrupt' "$hooklog" || fail "corrupt store: hook.log: $(cat "$hooklog")"
echo "cos-claim: ok"
