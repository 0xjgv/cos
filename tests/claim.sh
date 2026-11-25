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
mkdir -p "$tmp/remotes/O" "$tmp/elsewhere"
git init -q --bare "$tmp/remotes/O/R.git"
git -C "$tmp/remotes/O/R.git" config receive.advertisePushOptions true
git init -q -b main "$tmp/wt"
git -C "$tmp/wt" commit -q --allow-empty -m init
git -C "$tmp/wt" remote add origin "$tmp/remotes/O/R.git"
git -C "$tmp/wt" checkout -q -b "$branch"
git -C "$tmp/wt" commit -q --allow-empty -m one
claim=$tmp/state/.sessions/claims/$(printf 'o/r\n%s' "$branch" | shasum -a 256 | cut -c 1-16).json

hook() {
  local label=$1 sid=$2 cwd=$3 command=$4 out
  (cd "$cwd" && bash -c "$command") >/dev/null 2>&1 || true
  out=$(jq -nc --arg s "$sid" --arg c "$cwd" --arg cmd "$command" \
    '{hook_event_name: "PostToolUse", tool_name: "Bash", cwd: $c, tool_input: {command: $cmd}}
     + if $s == "" then {} else {session_id: $s} end' | python3 "$root/bin/claim.py" 2>&1) ||
    fail "$label: hook exited $?"
  [[ -z $out ]] || fail "$label: hook printed '$out'"
}
field() { jq -r ".$1" "$claim"; }

hook "cd, then push, from another cwd" s-1 "$tmp/elsewhere" "echo canary-7f3 && cd '$tmp/wt' && git push origin $branch"
[[ -f $claim ]] || fail "cd then push: no claim in $(find "$tmp/state" -type f)"
jq -e --arg wt "$tmp/wt" --arg sha "$(git -C "$tmp/wt" rev-parse HEAD)" \
  '.v == 1 and .repo == "o/r" and .branch == "juan/Feat-1" and .conv == "claude-code:s-1"
   and .worktree == $wt and .sha == $sha and .via == "push"
   and (.at | test("^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]{8}Z$")) and (keys | length) == 9 and (.pushed | type) == "number"' "$claim" >/dev/null ||
  fail "cd then push: claim $(cat "$claim")"
! grep -rq canary-7f3 "$tmp/state" || fail "the command text was stored"

git -C "$tmp/wt" commit -q --allow-empty -m two
git -C "$tmp/wt" branch -q -u "origin/$branch"
CLAUDE_CODE_SESSION_ID=s-2 hook "git -C, no refspec, session id from the environment" "" "$tmp/elsewhere" "git -C '$tmp/wt' push"
[[ $(field conv) == claude-code:s-2 && $(field sha) == "$(git -C "$tmp/wt" rev-parse HEAD)" ]] ||
  fail "git -C push: a second session's push did not replace the claim: $(cat "$claim")"

cp "$claim" "$tmp/kept"
echo x >"$tmp/wt/f" && git -C "$tmp/wt" add f
hook "git stash push" s-3 "$tmp/wt" "git stash push -q"
cmp -s "$tmp/kept" "$claim" || fail "git stash push: claim changed: $(cat "$claim")"
git -C "$tmp/wt" stash pop -q

git -C "$tmp/wt" reset -q --hard HEAD~1
git -C "$tmp/wt" commit -q --allow-empty -m other-line
hook "failed push after another session's push" s-4 "$tmp/wt" "git push origin $branch; echo done"
cmp -s "$tmp/kept" "$claim" || fail "failed push: claim changed: $(cat "$claim")"
git -C "$tmp/wt" checkout -q -b never-pushed
hook "failed push of a new branch" s-4 "$tmp/wt" "git push nowhere never-pushed; true"
[[ $(find "$tmp/state/.sessions/claims" -type f | wc -l | tr -d ' ') == 1 ]] || fail "failed push: wrote $(ls "$tmp/state/.sessions/claims")"

git -C "$tmp/wt" checkout -q "$branch"
git -C "$tmp/wt" reset -q --hard "origin/$branch"
git -C "$tmp/wt" commit -q --allow-empty -m three
export GIT_COMMITTER_DATE="@$(( $(date +%s) - 700 )) +0000"
hook "stale push" s-5 "$tmp/wt" "git push origin HEAD"
unset GIT_COMMITTER_DATE
cmp -s "$tmp/kept" "$claim" || fail "stale reflog: claim changed: $(cat "$claim")"

git -C "$tmp/wt" commit -q --allow-empty -m four
hook "push HEAD:refs/heads/<branch> with options" s-6 "$tmp/wt" "git -c core.x=1 push --force-with-lease -o ci.skip origin HEAD:refs/heads/$branch"
[[ $(field conv) == claude-code:s-6 ]] || fail "refspec with dst: claim $(cat "$claim")"
cp "$claim" "$tmp/kept"
hook "another session's no-op push of the same commit" s-8 "$tmp/wt" "git push origin $branch; true"
cmp -s "$tmp/kept" "$claim" || fail "no-op push of a pushed commit: claim changed: $(cat "$claim")"
hook "another session's failed push of the same commit" s-8 "$tmp/wt" "git push nowhere-remote $branch; git push origin $branch; true"
cmp -s "$tmp/kept" "$claim" || fail "failed push of a pushed commit: claim changed: $(cat "$claim")"

for bad in 'not json' '{"session_id": "s-7", "cwd": "/nonexistent", "tool_input": {"command": "git push"}}' \
           '{"session_id": "bad id", "cwd": "'"$tmp/wt"'", "tool_input": {"command": "git push origin HEAD"}}' \
           '{"session_id": "s-7", "cwd": "'"$tmp/wt"'", "tool_input": {"command": "git push \"unbalanced"}}'; do
  out=$(printf '%s' "$bad" | python3 "$root/bin/claim.py" 2>&1) || fail "bad payload: exited $?: $bad"
  [[ -z $out ]] || fail "bad payload printed '$out': $bad"
done
[[ $(field conv) == claude-code:s-6 ]] || fail "bad payloads changed the claim: $(cat "$claim")"

jq '.declined = true' "$claim" >"$tmp/declined" && mv "$tmp/declined" "$claim"
git -C "$tmp/wt" commit -q --allow-empty -m five
hook "a declined claim, its owner's next push" s-6 "$tmp/wt" "git push origin $branch"
jq -e --arg sha "$(git -C "$tmp/wt" rev-parse HEAD)" \
  '.conv == "claude-code:s-6" and .declined == true and .sha == $sha' "$claim" >/dev/null ||
  fail "declined claim: its owner's push did not keep it declined at the new head: $(cat "$claim")"
cp "$claim" "$tmp/kept"
hook "a declined claim, another session's no-op push" s-9 "$tmp/wt" "git push origin $branch"
cmp -s "$tmp/kept" "$claim" || fail "declined claim: a no-op push took it: $(cat "$claim")"
git -C "$tmp/wt" commit -q --allow-empty -m six
hook "a declined claim, another session's push" s-9 "$tmp/wt" "git push origin $branch"
jq -e --arg sha "$(git -C "$tmp/wt" rev-parse HEAD)" \
  '.conv == "claude-code:s-9" and .sha == $sha and (has("declined") | not) and (keys | length) == 9' "$claim" >/dev/null ||
  fail "declined claim: another session's push did not replace it: $(cat "$claim")"
echo "cos-claim: ok"
