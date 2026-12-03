#!/usr/bin/env bash
. "$(dirname "$0")/cos-start.bash"
seed_ledgers
chief_tab
# What the start tests before --recover made, which the recovers below read.
accounts
trial_profile
mode_profiles
codex_plugin
printf '{"installed":[{"pluginId":"pstack@pstack-claude","version":"0.9","enabled":true}]}\n' >"$tmp/codex-plugins.json"
usage=$("$root/bin/cos-start" --help)

unset COS_LEAD_CONFIG
gitc() { git -C "$rwt" -c user.name=t -c user.email=t@t "$@"; }
rwt="$repo/.worktrees/feat-r"
git init -q --bare "$tmp/origin.git"
git -C "$repo" worktree add -q -b feat-r "$rwt"
gitc commit -q --allow-empty -m pushed
gitc remote add origin "$tmp/origin.git"
# The repo's memory folder is now its origin's <owner>-<repo>: the origin path's last two parts.
mem_key="${tmp##*/}-origin"
memory_terms >"$tmp/memory.md"
gitc push -q -u origin feat-r 2>/dev/null
gitc commit -q --allow-empty -m 'unpushed work'
echo wip >"$rwt/wip.txt"
rbrief="$tmp/brief r.md"
{ printf 'Ship r.\n\n'; sed 's#CHIEF#me/old-chief#g' "$root/agents/lead.md"; } >"$rbrief"
jq -n --arg b "$rbrief" --arg w "$rwt" --arg r "$repo" '{id: "r", state: "review", fields: {repo: $r, brief: $b, worktree: $w,
  branch: "feat-r", pr: "https://github.com/o/r/pull/7", done: "PR green, 0 threads"}, history: [
  {kind: "say", seq: 3, at: "T1", actor: "r", text: "lesson: x was wrong -> y; f.py:3"},
  {kind: "set", seq: 4, at: "T2", actor: "r", fields: {state: "review"}},
  {kind: "say", seq: 5, at: "T3", actor: "driver", text: "decision: keep z\nnot w"},
  {kind: "say", seq: 6, at: "T4", actor: "r", text: "quoting: You own this work until its PR merges. Your parent, the session that launched you with `cos start`, is at the Reason address `x`"}]}' >"$tmp/tasks/r.json"
cp "$tmp/tasks/r.json" "$tmp/r.before"
recover() { "$root/bin/cos-start" --recover r "$@"; }
new1="$rbrief.recover-1.md"

jq '.state = "dropped"' "$tmp/r.before" >"$tmp/tasks/r.json"
refuses "recover dropped" "cos-start: task r is dropped: nothing to recover" --recover r
cp "$tmp/r.before" "$tmp/tasks/r.json"
echo r >"$tmp/workers"
refuses "recover live" "cos-start: r has a live worker: recovery is for a lost conversation" --recover r
: >"$tmp/workers"
touch "$tmp/pr-merged"
refuses "recover merged" "cos-start: r's PR https://github.com/o/r/pull/7 is merged: cos close r, never resume it" --recover r
refuses "recover merged, dry run" "cos-start: r's PR https://github.com/o/r/pull/7 is merged: cos close r, never resume it" --recover r --dry-run
rm "$tmp/pr-merged"
touch "$tmp/pr-flip"
rm -f "$tmp/log"; status=0
err=$(recover 2>&1 >/dev/null) || status=$?
[[ $status -eq 1 && $err == "cos-start: r's PR https://github.com/o/r/pull/7 is merged: cos close r, never resume it" ]] ||
  fail "recover, PR merged after the first read: exited $status with '$err'"
! grep -q 'launch' "$tmp/log" && cmp -s "$tmp/r.before" "$tmp/tasks/r.json" ||
  fail "recover, PR merged after the first read: launched or changed the task: $(cat "$tmp/log")"
rm "$tmp/pr-flip" "$tmp/pr-flipped"
# A lead with a rex-agents record: one that exited cleanly or runs elsewhere is never reopened, checked after the refresh.
owner=claude-code:own-r; oh=$(printf %s "$owner" | shasum -a 256 | cut -c 1-16)
recs=$tmp/home/.local/state/rex-agents
mkdir -p "$recs/workers/$oh" "$tmp/state/.sessions/ended"
echo '{"kind": "claude", "id": "conv-r"}' >"$recs/workers/$oh/r.json"
jq --arg o "$owner" '.fields.owner = $o' "$tmp/r.before" >"$tmp/tasks/r.json"
echo logout >"$tmp/state/.sessions/ended/claude-code:conv-r"
for case in clean far; do
  [[ $case == far ]] && { rm "$tmp/state/.sessions/ended/claude-code:conv-r"; touch "$tmp/elsewhere"; }
  want=$([[ $case == clean ]] && echo "cos-start: r's lead exited cleanly, so cos never resumes it" || echo "cos-start: r's lead runs elsewhere (me/far)")
  rm -f "$tmp/log"; status=0
  err=$(recover 2>&1 >/dev/null) || status=$?
  [[ $status -eq 1 && $err == "$want" ]] || fail "recover, $case: exited $status with '$err'"
  ! grep -qE '^rex-agents|launch' "$tmp/log" || fail "recover, $case: resumed or launched: $(cat "$tmp/log")"
done
rm -rf "$recs" "$tmp/state/.sessions" "$tmp/elsewhere"
cp "$tmp/r.before" "$tmp/tasks/r.json"

touch "$tmp/resumable"
# The resume is placed by the same rule as a launch: a new tab of the playground (none yet), else --with a lead in a
# tab with room (tests/test_leadpane.py); cos writes no rex-agents record.
rm -f "$tmp/log"
out=$(recover) || fail "recover resumable: exited $?"
[[ $(tail -n 1 <<<"$out") == "cos-start: rex-agents resume reopened r: nothing to recover" ]] ||
  fail "recover resumable: got '$out'"
[[ $(head -1 "$tmp/log") == "wt-impl feat-r in $repo" && $(sed 1d "$tmp/log" | cut -d ' ' -f 1-6) == "rex-agents resume --new-session cos-chief-leads --name r" && ! -e $new1 ]] ||
  fail "recover resumable: ran $(cat "$tmp/log")"
[[ $(tail -n 1 "$tmp/argv") == "rex-agents resume --new-session cos-chief-leads --name r --task "* ]] ||
  fail "recover resumable: not a new playground tab: $(tail -n 1 "$tmp/argv")"
[[ ! -e $tmp/home/.local/state/rex-agents ]] || fail "recover resumable: cos wrote rex-agents state"
cp "$tmp/r.before" "$tmp/tasks/r.json"
rm "$tmp/resumable"
: >"$tmp/workers"
jq '.fields.owner = "claude-code:old-chief"' "$tmp/r.before" >"$tmp/tasks/r.json"
touch "$tmp/resumable"
rm -f "$tmp/resumed-as"
recover >/dev/null || fail "recover as owner: exited $?"
[[ $(cat "$tmp/resumed-as") == "resume as old-chief" ]] || fail "recover as owner: '$(cat "$tmp/resumed-as")'"
rm "$tmp/resumable"
: >"$tmp/workers"
cp "$tmp/r.before" "$tmp/tasks/r.json"

rm -f "$tmp/log"
dry=$(recover --dry-run) || fail "recover dry run: exited $?"
[[ ! -e $tmp/log && ! -e $new1 ]] || fail "recover dry run: changed state"
cmp -s "$tmp/r.before" "$tmp/tasks/r.json" || fail "recover dry run: changed the task"
touch "$tmp/owner-only"
grep -qF 'pull/7 (state unknown: GraphQL: Could not resolve to a Repository)' <<<"$(recover --dry-run)" ||
  fail "recover, owner not logged in: no unknown state"
refuses "recover unread PR" "cos-start: r's PR state cannot be read, so it is not resumed" --recover r
touch "$tmp/owner-login"
grep -qF 'pull/7 (OPEN)' <<<"$(recover --dry-run)" || fail "recover: PR not read with the owner's token"
rm "$tmp/owner-only" "$tmp/owner-login"

printf 'my notes\n' >"$rbrief.recover-1.terms.md"
rm -f "$tmp/log"
status=0
err=$(recover 2>&1 >/dev/null) || status=$?
[[ $status -eq 1 && $err == "cos-start: $rbrief.recover-1.terms.md exists without the lead terms: move it" ]] ||
  fail "recover foreign terms file: exited $status with '$err'"
[[ $(grep -cv -e '^rex-agents resume ' -e '^wt-impl ' "$tmp/log") == 0 ]] || fail "recover foreign terms file: ran $(cat "$tmp/log")"
[[ $(cat "$rbrief.recover-1.terms.md") == 'my notes' && ! -e $new1 ]] || fail "recover foreign terms file: changed files"
cmp -s "$tmp/r.before" "$tmp/tasks/r.json" || fail "recover foreign terms file: changed the task"
rm "$rbrief.recover-1.terms.md"

touch "$tmp/launch-down"
status=0
out=$(recover 2>"$tmp/err") || status=$?
[[ $status -eq 1 && $(head -1 "$tmp/err") == "cos-start: launch failed: rex-agents: error: Rex is down" ]] ||
  fail "recover launch down: exited $status, stderr $(cat "$tmp/err")"
[[ $out == "$(head -n "$(grep -c '^' <<<"$out")" <<<"$dry")" ]] || fail "recover dry run printed
$dry
but the recovery ran
$out"
grep -qxF "ledger say r recover failed: launch: rex-agents: error: Rex is down" "$tmp/log" ||
  fail "recover launch down: not on the task: $(cat "$tmp/log")"
[[ -f $new1 ]] || fail "recover: no brief $new1"
for want in 'Ship r.' 'PR green, 0 threads' "$(git -C "$rwt" rev-parse HEAD)" \
  'https://github.com/o/r/pull/7 (OPEN)' 'unpushed work' '?? wip.txt' \
  '- #3 T1 r: lesson: x was wrong -> y; f.py:3' '- #5 T3 driver: decision: keep z' '  not w'; do
  grep -qF -- "$want" "$new1" || fail "recover brief lacks '$want':
$(cat "$new1")"
done
grep -q 'me/old-chief' "$new1" && fail "recover brief kept the old terms"
terms1="$rbrief.recover-1.terms.md"
no_sentinel "lessons: another task's lesson in a recover brief or its terms" "$new1" "$terms1"
grep -q '^## Terms' "$new1" && fail "recover brief holds the terms"
cmp -s "$terms1" <(lead_terms me/cos-chief-home) || fail "recover terms file: $(cat "$terms1")"
[[ $(sed -n '/^- Unpushed/,/^- Uncommitted/p' "$new1" | grep -c '^[0-9a-f]\{7,\} ') == 1 ]] ||
  fail "recover brief: want one unpushed commit in $(cat "$new1")"

rm "$tmp/launch-down" "$tmp/log"
# A task with no profile field (a plain lead's, before the lead profile) recovers as the lead and records it.
[[ $(jq -r '.fields.profile // ""' "$tmp/r.before") == "" ]] || fail "recover rerun: task r has a profile"
out=$(recover) || fail "recover rerun: exited $?"
[[ $(tail -n 1 <<<"$out") == "cos-start: recovered r in $rwt from $new1" ]] || fail "recover rerun: got '$out'"
[[ ! -e $rbrief.recover-2.md ]] || fail "recover rerun: wrote a second brief"
[[ $(grep -c '^## Terms' "$terms1") == 1 ]] || fail "recover rerun: terms added $(grep -c '^## Terms' "$terms1") times"
grep -q '^## Terms' "$new1" && fail "recover rerun: brief holds the terms"
[[ $(grep -c '^rex-agents launch ' "$tmp/log") == 1 ]] || fail "recover rerun: launches $(cat "$tmp/log")"
grep -qF -- "--name r --cwd $rwt --model claude-opus-5-5 --effort medium --permission-mode bypassPermissions --task-file $new1 --append-system-prompt-file $terms1 --env COS_TERMS=$(digest "$terms1") --env LEDGER_DIR=$LEDGER_DIR --env LEDGER_AS=r --env PATH=$root/shims:$PATH --env COS_ROLE=lead --env COS_PROFILE=lead --settings $psettings --disallowed-tools" "$tmp/log" ||
  fail "recover rerun: launch $(cat "$tmp/log")"
[[ $(jq -r .fields.profile "$tmp/tasks/r.json") == lead ]] || fail "recover rerun: profile not recorded: $(jq -c .fields "$tmp/tasks/r.json")"
[[ $(jq -r .fields.brief "$tmp/tasks/r.json") == "$new1" ]] || fail "recover: brief field not set"
[[ $(tail -n 1 "$tmp/log") == "ledger say r recovered: $new1" ]] || fail "recover: no recovered line: $(cat "$tmp/log")"
grep -qE '^ledger set r( .*)? state=' "$tmp/log" && fail "recover: set the task's state: $(cat "$tmp/log")"
[[ $(git -C "$repo" worktree list | grep -c feat-r) == 1 ]] || fail "recover: made a worktree"

: >"$tmp/workers"
recover >/dev/null || fail "second recover: exited $?"
[[ $(jq -r .fields.brief "$tmp/tasks/r.json") == "$rbrief.recover-2.md" ]] || fail "second recover: brief field"
[[ $(grep -c '^## Where you are' "$rbrief.recover-2.md") == 1 ]] || fail "second recover: nested the first"
grep -qF -- "- #99 T driver: recovered: $new1" "$rbrief.recover-2.md" || fail "second recover: lacks the first recovery"
jq '.fields.mode = "codemode"' "$tmp/tasks/r.json" >"$tmp/r.cm" && mv "$tmp/r.cm" "$tmp/tasks/r.json"
refuses "recover --code-mode" "cos-start: $usage" --recover r --code-mode
refuses "recover --requires" "cos-start: $usage" --recover r --requires no-comments
refuses "recover --check" "cos-start: $usage" --recover r --check "make test"
: >"$tmp/workers"
rm -f "$tmp/log"
recover >/dev/null || fail "code mode recover: exited $?"
new3="$rbrief.recover-3.md"
grep -qF -- "--task-file $new3 --append-system-prompt-file $rbrief.recover-3.terms.md --env COS_TERMS=$(digest "$rbrief.recover-3.terms.md") --env LEDGER_DIR=$LEDGER_DIR --env LEDGER_AS=r --env PATH=$root/shims:$PATH --env COS_ROLE=lead --env COS_PROFILE=lead --env CLAUDE_CODE_EXPERIMENTAL_CODE_MODE=1 --settings $psettings --disallowed-tools" "$tmp/log" ||
  fail "code mode recover: launch $(cat "$tmp/log")"
[[ $(grep -c '^## Terms' "$rbrief.recover-3.terms.md") == 1 ]] || fail "code mode recover: terms not once"
ends_with_addendum "$rbrief.recover-3.terms.md" || fail "code mode recover: terms $(cat "$rbrief.recover-3.terms.md")"
grep -q '^## Terms' "$new3" && fail "code mode recover: brief holds the terms"
touch "$tmp/old-rex"
: >"$tmp/workers"
rm -f "$tmp/log"
recover >/dev/null 2>&1 || fail "old rex recover: exited $?"
new4="$rbrief.recover-4.md"
grep -q -- --append-system-prompt-file "$tmp/log" && fail "old rex recover: passed the flag: $(cat "$tmp/log")"
[[ ! -e $rbrief.recover-4.terms.md && $(grep -c '^## Terms' "$new4") == 1 ]] || fail "old rex recover: terms not once in the brief"
ends_with_addendum "$new4" brief || fail "old rex recover: brief $(cat "$new4")"
# --recover takes the profile from the task too, before the code-mode terms, and refuses --profile; a task recorded as
# poteto, the lead's old name, recovers as the lead and records it.
rm "$tmp/old-rex"
jq '.fields.profile = "poteto"' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
refuses "recover --profile" "cos-start: $usage" --recover r --profile poteto
: >"$tmp/workers"
recover >/dev/null || fail "profile recover: exited $?"
terms5="$rbrief.recover-5.terms.md"
[[ $(grep -cxF -- "$profile_heading" "$terms5") == 1 ]] || fail "profile recover: terms $(cat "$terms5")"
[[ $(grep -cxF -- '## Lead terms' "$terms5") == 1 ]] || fail "profile recover: lead-only terms not once"
grep -qF -- "$pstack/skills/poteto-mode/SKILL.md" "$terms5" || fail "profile recover: no plugin path"
[[ $(grep -cxF -- "$skill_line" "$terms5") == 1 ]] || fail "profile recover: skill not inlined once: $(cat "$terms5")"
ends_with_addendum "$terms5" || fail "profile recover: the code-mode terms are not last"
grep -qF -- "--model claude-opus-5-5 --effort medium" "$tmp/log" || fail "profile recover: not the profile's harness: $(cat "$tmp/log")"
grep -qF -- "--settings $psettings" "$tmp/log" || fail "profile recover: no settings: $(cat "$tmp/log")"
[[ $(jq -r .fields.profile "$tmp/tasks/r.json") == lead ]] || fail "profile recover: profile not recorded as lead"
grep -qF -- "--env COS_TERMS=$(digest "$terms5") " "$tmp/log" || fail "profile recover: launched without its digest"
same_terms r "$terms5" || fail "profile recover: cos terms renders other terms: $(hook r 0123456789abcdef)"
# --recover keeps the task's harness and refuses --harness and --why; a task with no model and effort recorded (one
# started before cos recorded them) relaunches on its harness and records them.
refuses "recover --harness" "cos-start: $usage" --recover r --harness claude:fable
refuses "recover --why" "cos-start: $usage" --recover r --why trial
[[ $(jq -r '"\(.fields.model) \(.fields.effort)"' "$tmp/tasks/r.json") == "claude-opus-5-5 medium" ]] ||
  fail "recover: no model and effort recorded: $(jq -c .fields "$tmp/tasks/r.json")"
jq '.fields.harness = "claude:sonnet:low" | del(.fields.model, .fields.effort)' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
: >"$tmp/workers"
rm -f "$tmp/log"
recover >/dev/null || fail "harness recover: exited $?"
grep -qF -- "--model claude-sonnet-5-5 --effort low --permission-mode" "$tmp/log" || fail "harness recover: $(cat "$tmp/log")"
grep -qF -- "model=claude-sonnet-5-5 effort=low owner=" "$tmp/log" || fail "harness recover: model and effort not recorded: $(cat "$tmp/log")"
# The model ID and effort the task recorded win over its harness's alias.
jq '.fields.harness = "claude:opus:medium" | .fields.model = "claude-sonnet-5-5" | .fields.effort = "low"' "$tmp/tasks/r.json" >"$tmp/r.p" &&
  mv "$tmp/r.p" "$tmp/tasks/r.json"
: >"$tmp/workers"
rm -f "$tmp/log"
recover >/dev/null || fail "recorded model recover: exited $?"
grep -qF -- "--model claude-sonnet-5-5 --effort low --permission-mode" "$tmp/log" || fail "recorded model recover: $(cat "$tmp/log")"
# --recover takes the permission mode from the task's profile.
jq '.fields.profile = "autolead"' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
: >"$tmp/workers"
rm -f "$tmp/log"
recover >/dev/null || fail "auto recover: exited $?"
grep -qF -- "--model claude-sonnet-5-5 --effort low --permission-mode auto --task-file" "$tmp/log" || fail "auto recover: $(cat "$tmp/log")"
# --recover keeps the task's account, whatever COS_LEAD_CONFIG its caller has, and refuses --account; a task with
# none recorded (one started before accounts) takes the caller's.
refuses "recover --account" "cos-start: $usage" --recover r --account work
jq --arg a "$HOME/.claude-work" '.fields.account = $a' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
for caller in "" "$tmp/other config"; do
  : >"$tmp/workers"
  rm -f "$tmp/log"
  COS_LEAD_CONFIG=$caller recover >/dev/null || fail "work recover ($caller): exited $?"
  grep -qF -- "--env CLAUDE_CONFIG_DIR=$HOME/.claude-work --" "$tmp/log" && ! grep -qF "other config" "$tmp/log" ||
    fail "work recover ($caller): $(cat "$tmp/log")"
done
jq '.fields.account = "default"' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
: >"$tmp/workers"
rm -f "$tmp/log" "$tmp/config"
COS_LEAD_CONFIG="$tmp/other config" CLAUDE_CONFIG_DIR="$tmp/chief config" recover >/dev/null || fail "default recover: exited $?"
! grep -q CLAUDE_CONFIG_DIR "$tmp/log" && [[ $(sort -u "$tmp/config") == none ]] ||
  fail "default recover: launched with a config dir: $(cat "$tmp/log" "$tmp/config")"
jq 'del(.fields.account)' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
: >"$tmp/workers"
rm -f "$tmp/log"
COS_LEAD_CONFIG="$tmp/other config" recover >/dev/null || fail "recover, no account: exited $?"
grep -qF -- "--env CLAUDE_CONFIG_DIR=$tmp/other config --" "$tmp/log" || fail "recover, no account: $(cat "$tmp/log")"
# An unknown mode refuses --recover of a lost conversation (no rex-agents record with a conversation) before
# wt-impl refreshes the worktree; one whose record holds a conversation is refreshed and resumes with its flags.
jq '.fields.profile = "badmode" | .fields.owner = "claude-code:old-chief"' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
printf '.env\n' >"$repo/.worktreeinclude"
echo root-new >"$repo/.env"; echo wt-old >"$rwt/.env"; touch -t 202601010000 "$rwt/.env"
: >"$tmp/workers"
rm -f "$tmp/log"
err=$(recover 2>&1 >/dev/null) && fail "recover, unknown mode: exited 0"
[[ $err == "cos-start: profile badmode: unknown permission_mode 'yolo': use one of acceptEdits, auto, bypassPermissions, dontAsk, manual, plan" ]] ||
  fail "recover, unknown mode: stderr $err"
[[ $(cat "$rwt/.env") == wt-old ]] || fail "recover, unknown mode: refreshed the worktree"
grep -q -e '^wt-impl' -e '^ledger' "$tmp/log" && fail "recover, unknown mode: changed state: $(cat "$tmp/log")"
old_key=$(printf '%s' claude-code:old-chief | shasum -a 256 | cut -c 1-16)
mkdir -p "$HOME/.local/state/rex-agents/workers/$old_key" "$HOME/.claude/projects/-r"
: >"$HOME/.claude/projects/-r/conv-r.jsonl" # a transcript: conv-r has something to resume
echo '{"kind": "claude", "id": "conv-r"}' >"$HOME/.local/state/rex-agents/workers/$old_key/r.json"
touch "$tmp/resumable"
: >"$tmp/workers"
[[ $(recover 2>&1 | tail -n 1) == "cos-start: rex-agents resume reopened r: nothing to recover" ]] || fail "recover, unknown mode: not resumed"
[[ $(cat "$rwt/.env") == root-new ]] || fail "recover, unknown mode: resumed without the refresh"
# A record on another model than the task's is relaunched, not resumed, so the unknown mode refuses before the refresh.
echo '{"kind": "claude", "id": "conv-r", "model": "claude-opus-5-5", "effort": "medium"}' >"$HOME/.local/state/rex-agents/workers/$old_key/r.json"
echo wt-old >"$rwt/.env"; touch -t 202601010000 "$rwt/.env"
: >"$tmp/workers"
err=$(recover 2>&1 >/dev/null) && fail "recover, unknown mode, another model: exited 0"
[[ $err == "cos-start: profile badmode: unknown permission_mode 'yolo': use one of acceptEdits, auto, bypassPermissions, dontAsk, manual, plan" ]] ||
  fail "recover, unknown mode, another model: stderr $err"
[[ $(cat "$rwt/.env") == wt-old ]] || fail "recover, unknown mode, another model: refreshed the worktree"
rm "$tmp/resumable" "$HOME/.local/state/rex-agents/workers/$old_key/r.json"
# A task with no owner resumes as the caller, so the caller's record decides.
jq 'del(.fields.owner)' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
my_key=$(printf '%s' claude-code:chief-conv | shasum -a 256 | cut -c 1-16)
mkdir -p "$HOME/.local/state/rex-agents/workers/$my_key"
echo '{"kind": "claude", "id": "conv-r"}' >"$HOME/.local/state/rex-agents/workers/$my_key/r.json"
touch "$tmp/resumable"
: >"$tmp/workers"
[[ $(recover 2>&1 | tail -n 1) == "cos-start: rex-agents resume reopened r: nothing to recover" ]] || fail "recover, unknown mode, no owner: not resumed"
rm "$tmp/resumable" "$HOME/.local/state/rex-agents/workers/$my_key/r.json"
# A deleted profile still lets --recover reopen a resumable conversation.
jq '.fields.profile = "deleted"' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
touch "$tmp/resumable"
: >"$tmp/workers"
[[ $(recover 2>&1 | tail -n 1) == "cos-start: rex-agents resume reopened r: nothing to recover" ]] || fail "recover, deleted profile: not resumed"
rm "$tmp/resumable"
# --recover of a poteto lead last launched on Sol relaunches it on Codex, with the lead's terms on Codex (its Codex
# overlay, as cos terms renders them); so does a poteto-sol lead that recorded no harness, model or effort.
cp "$tmp/tasks/r.json" "$tmp/r.keep"
jq '.fields += {profile: "poteto", model: "gpt-6.2-sol", effort: "high"}' "$tmp/r.keep" >"$tmp/tasks/r.json"
printf '%s\n' "$rwt" >"$tmp/plugin-cwd"
: >"$tmp/workers"
dry=$(CODEX_HOME="$tmp/codex settings" recover --dry-run) || fail "recover, poteto on Sol: dry run exited $?"
grep -qF -- "/terms.py lead --parent me/cos-chief-home --profile lead --harness codex:gpt-6.2-sol:high --worktree " <<<"$dry" ||
  fail "recover, poteto on Sol: not the lead's terms on Codex: $dry"
grep -qF -- "--model gpt-6.2-sol --effort high --task-file" <<<"$dry" && grep -qF -- "--append-system-prompt-file" <<<"$dry" ||
  fail "recover, poteto on Sol: launch $dry"
jq '.fields += {profile: "poteto-sol"} | del(.fields.harness, .fields.model, .fields.effort)' "$tmp/r.keep" >"$tmp/tasks/r.json"
dry=$(CODEX_HOME="$tmp/codex settings" recover --dry-run) || fail "recover, poteto-sol: dry run exited $?"
grep -qF -- "/terms.py lead --parent me/cos-chief-home --profile lead --harness codex:gpt-6.2-sol:high --worktree " <<<"$dry" &&
  grep -qF -- "--model gpt-6.2-sol --effort high --task-file" <<<"$dry" ||
  fail "recover, poteto-sol: launch $dry"
jq '.fields.profile = "trial"' "$tmp/r.keep" >"$tmp/tasks/r.json"
# --recover reruns wt-impl from the root first: a stale include copy refreshed; a newer worktree copy,
# a tracked file and an uncommitted edit kept; a failed wt-impl only warns.
printf '.env\n.secret\n' >"$repo/.worktreeinclude"
echo root-new >"$repo/.env"; echo wt-old >"$rwt/.env"; touch -t 202601010000 "$rwt/.env"
echo root-old >"$repo/.secret"; touch -t 202601010000 "$repo/.secret"; echo wt-new >"$rwt/.secret"
echo v1 >"$rwt/t.txt"; gitc add t.txt; gitc commit -q -m t; echo edit >"$rwt/t.txt"
head_before=$(git -C "$rwt" rev-parse HEAD)
: >"$tmp/workers"
rm -f "$tmp/log"
recover >/dev/null || fail "include recover: exited $?"
[[ $(head -1 "$tmp/log") == "wt-impl feat-r in $repo" ]] || fail "include recover: log $(cat "$tmp/log")"
[[ $(cat "$rwt/.env") == root-new ]] || fail "include recover: stale copy kept: $(cat "$rwt/.env")"
[[ $(cat "$rwt/.secret") == wt-new ]] || fail "include recover: newer copy replaced: $(cat "$rwt/.secret")"
[[ $(cat "$rwt/t.txt") == edit && $(git -C "$rwt" rev-parse HEAD) == "$head_before" ]] ||
  fail "include recover: tracked file or edit moved"
: >"$tmp/workers"
grep -qxF "cd $(printf '%q' "$repo") && wt-impl feat-r" <<<"$(recover --dry-run)" || fail "include recover: dry run lacks the refresh"
touch "$tmp/wt-down"
recover >/dev/null 2>"$tmp/err" || fail "recover, wt-impl fails: exited $?"
[[ $(head -1 "$tmp/err") == "cos-start: wt-impl did not refresh $rwt: wt: fetch origin/feat-r failed" ]] ||
  fail "recover, wt-impl fails: stderr $(cat "$tmp/err")"
rm "$tmp/wt-down"
# A retired recorded model stops --recover before the refresh and any resume (a resume reruns its model too), and asks
# the human which harness to relaunch on, once per key; --dry-run asks nothing.
jq '.fields.model = "claude-3-opus-20240229" | .fields.effort = "high"' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
gone="claude-3-opus-20240229 is retired, so the relaunch of r stopped; reply with the harness to relaunch on, then the chief sets model= and effort= on the task and reruns cos start --recover r"
touch "$tmp/resumable"
: >"$tmp/workers"
rm -f "$tmp/log"
status=0
err=$(recover --dry-run 2>&1 >/dev/null) || status=$?
[[ $status -eq 1 && $err == "cos-start: $gone" && ! -e $tmp/log ]] || fail "retired model, dry run: exited $status with '$err', ran $(cat "$tmp/log" 2>/dev/null)"
status=0
err=$(recover 2>&1 >/dev/null) || status=$?
[[ $status -eq 1 && $err == "cos-start: $gone" ]] || fail "retired model: exited $status with '$err'"
[[ $(cat "$tmp/log") == "ledger ask r $gone --to human --key model-unavailable:r:claude-3-opus-20240229" ]] ||
  fail "retired model: want only the ask, ran $(cat "$tmp/log")"
# A deleted profile stops it too: the model is checked before the profile is read.
jq '.fields.profile = "deleted"' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
: >"$tmp/workers"
rm -f "$tmp/log"
status=0
err=$(recover 2>&1 >/dev/null) || status=$?
[[ $status -eq 1 && $err == "cos-start: $gone" ]] || fail "retired model, deleted profile: exited $status with '$err'"
[[ $(cat "$tmp/log") == "ledger ask r $gone --to human --key model-unavailable:r:claude-3-opus-20240229" ]] ||
  fail "retired model, deleted profile: want only the ask, ran $(cat "$tmp/log")"
jq '.fields.profile = "trial"' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
# Once the chief sets the human's pick on the task, a conversation whose rex-agents record runs another model or effort
# is relaunched on the task's, not resumed (a resume reruns the record's); one on the task's resumes.
jq '.fields.model = "claude-sonnet-5-5" | .fields.effort = "low"' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
mkdir -p "$HOME/.local/state/rex-agents/workers/$my_key"
echo '{"kind": "claude", "id": "conv-r", "model": "claude-3-opus-20240229", "effort": "high"}' >"$HOME/.local/state/rex-agents/workers/$my_key/r.json"
: >"$tmp/workers"
rm -f "$tmp/log"
out=$(recover) || fail "another model recover: exited $?"
grep -qxF "cos-start: r's conversation runs claude-3-opus-20240229 at effort high, not the task's claude-sonnet-5-5 at effort low: relaunching it, not resuming it" <<<"$out" ||
  fail "another model recover: no reason: $out"
grep -q '^rex-agents resume' "$tmp/log" && fail "another model recover: resumed: $(cat "$tmp/log")"
grep -qF -- "--model claude-sonnet-5-5 --effort low --permission-mode" "$tmp/log" || fail "another model recover: $(cat "$tmp/log")"
echo '{"kind": "claude", "id": "conv-r", "model": "claude-sonnet-5-5", "effort": "low"}' >"$HOME/.local/state/rex-agents/workers/$my_key/r.json"
: >"$tmp/workers"
[[ $(recover 2>&1 | tail -n 1) == "cos-start: rex-agents resume reopened r: nothing to recover" ]] || fail "same model recover: not resumed"
# A conversation that never wrote a transcript (its lead killed before its first turn) is relaunched, not resumed:
# rex-agents resume would reopen it to nothing. One with a transcript only under the task's account resumes.
echo '{"kind": "claude", "id": "conv-r"}' >"$HOME/.local/state/rex-agents/workers/$my_key/r.json"
rm "$HOME/.claude/projects/-r/conv-r.jsonl"
: >"$tmp/workers"
rm -f "$tmp/log"
out=$(recover) || fail "blank recover: exited $?"
grep -qxF "cos-start: r's conversation claude-code:conv-r never wrote a transcript, so it has nothing to resume: relaunching it" <<<"$out" ||
  fail "blank recover: no reason: $out"
grep -q '^rex-agents resume' "$tmp/log" && fail "blank recover: resumed: $(cat "$tmp/log")"
[[ $(grep -c '^rex-agents launch ' "$tmp/log") == 1 ]] || fail "blank recover: not relaunched: $(cat "$tmp/log")"
mkdir -p "$tmp/odd config/projects/-r"
: >"$tmp/odd config/projects/-r/conv-r.jsonl"
jq --arg a "$tmp/odd config" '.fields.account = $a' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
: >"$tmp/workers"
[[ $(recover 2>&1 | tail -n 1) == "cos-start: rex-agents resume reopened r: nothing to recover" ]] || fail "blank recover, account transcript: not resumed"
rm -r "$tmp/resumable" "$HOME/.local/state/rex-agents/workers/$my_key/r.json" "$tmp/odd config"
echo "cos-start-recover: ok"
