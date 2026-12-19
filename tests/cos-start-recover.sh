#!/usr/bin/env bash
. "$(dirname "$0")/cos-start.bash"
seed_ledgers
chief_tab
# What the start tests before --recover made, which the recovers below read.
accounts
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
# A brief from before the spec's shape, which a start refuses and a recover relaunches.
! python3 "$root/bin/spec.py" "$rbrief" 2>/dev/null || fail "the recovered task's brief is in the spec's shape"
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
refuses "recover live" "cos-start: r has a live worker: recovery is for a lost conversation; for a pane Rex restored as a bare shell, run cos revive --dry-run, then the husk: line it prints for r alone, then cos start --recover r" --recover r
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
# COS_LEADS_MAX holds no recover: not with the ledger at the cap counting r's own task, nor with 5 open leads beside it.
for others in "l1 l2 l3 l4" "l1 l2 l3 l4 l5"; do
  jq -n '[$ARGS.positional[] | {id: ., lead: ., state: "active", fields: {}}] | {tasks: ., leads: length}' \
    --args r $others >"$tmp/board.cos-chief"
  recover --dry-run >/dev/null 2>"$tmp/err" || fail "recover beside $others: $(cat "$tmp/err")"
  ! grep -qe 'leads are open' -e 'open leads' "$tmp/err" || fail "recover beside $others: stderr $(cat "$tmp/err")"
done
rm "$tmp/board.cos-chief"
# A relative TMPDIR names the PR read's stderr file from the caller's directory, never from the lead's worktree.
mkdir "$tmp/caller"
(cd "$tmp/caller" && TMPDIR=. "$root/bin/cos-start" --recover r --dry-run >/dev/null) ||
  fail "recover, relative TMPDIR: exited $?"
left=$(find "$rwt" "$tmp/caller" -maxdepth 1 -name 'cos-start.*')
[[ -z $left ]] || fail "recover, relative TMPDIR: left $left"
touch "$tmp/owner-only"
grep -qF 'pull/7 (state unknown: change: no read of https://github.com/o/r/pull/7)' <<<"$(recover --dry-run)" ||
  fail "recover, owner not logged in: no unknown state"
refuses "recover unread PR" "cos-start: r's PR state cannot be read, so it is not resumed" --recover r
touch "$tmp/owner-login"
grep -qF 'pull/7 (OPEN)' <<<"$(recover --dry-run)" || fail "recover: PR not read with the owner's token"
# A line change.py writes to stderr beside a state it read is no part of that state.
# The wrapper runs the python3 after its own directory, which it takes off PATH (cos/shims/next-path.sh): the path
# `command -v python3` prints may be a shim that searches PATH again and finds the wrapper, forever.
mkdir "$tmp/warns"
printf '#!/bin/sh\n. "%s/shims/next-path.sh"\ncase "$1" in */change.py) "$bin" "$@"; s=$?; echo warning >&2; exit $s ;; esac\nexec "$bin" "$@"\n' \
  "$root" >"$tmp/warns/python3"
chmod +x "$tmp/warns/python3"
grep -qF 'pull/7 (OPEN)' <<<"$(PATH="$tmp/warns:$PATH" recover --dry-run)" ||
  fail "recover: change.py's stderr read as its state"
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
# A task with no profile field recovers as the poteto lead and records none.
[[ $(jq -r '.fields.profile // ""' "$tmp/r.before") == "" ]] || fail "recover rerun: task r has a profile"
out=$(recover) || fail "recover rerun: exited $?"
[[ $(tail -n 1 <<<"$out") == "cos-start: recovered r in $rwt from $new1" ]] || fail "recover rerun: got '$out'"
[[ ! -e $rbrief.recover-2.md ]] || fail "recover rerun: wrote a second brief"
[[ $(grep -c '^## Terms' "$terms1") == 1 ]] || fail "recover rerun: terms added $(grep -c '^## Terms' "$terms1") times"
grep -q '^## Terms' "$new1" && fail "recover rerun: brief holds the terms"
[[ $(grep -c '^rex-agents launch ' "$tmp/log") == 1 ]] || fail "recover rerun: launches $(cat "$tmp/log")"
grep -qF -- "--name r --cwd $rwt --model claude-opus-5-5 --effort high --permission-mode bypassPermissions --task-file $new1 --append-system-prompt-file $terms1 --env COS_TERMS=$(digest "$terms1") --env LEDGER_DIR=$LEDGER_DIR --env LEDGER_AS=r --env PATH=$root/shims:$PATH --env COS_ROLE=lead --env COS_PROFILE=lead --settings $psettings --disallowed-tools" "$tmp/log" ||
  fail "recover rerun: launch $(cat "$tmp/log")"
[[ $(jq -r '.fields.profile // "none"' "$tmp/tasks/r.json") == none ]] || fail "recover rerun: recorded a profile: $(jq -c .fields "$tmp/tasks/r.json")"
[[ $(jq -r .fields.brief "$tmp/tasks/r.json") == "$new1" ]] || fail "recover: brief field not set"
# r's task names no lead: the recover names r, or cos watchdog, board and revive would read it as the chief's own.
[[ $(jq -r .fields.lead "$tmp/tasks/r.json") == r ]] || fail "recover: lead not set: $(jq -c .fields "$tmp/tasks/r.json")"
[[ $(tail -n 1 "$tmp/log") == "ledger say r recovered: $new1" ]] || fail "recover: no recovered line: $(cat "$tmp/log")"
grep -qE '^ledger set r( .*)? state=' "$tmp/log" && fail "recover: set the task's state: $(cat "$tmp/log")"
[[ $(git -C "$repo" worktree list | grep -c feat-r) == 1 ]] || fail "recover: made a worktree"

: >"$tmp/workers"
# The chief edits the copy the task names now; the next recovery is built from it, whatever it quotes or no longer holds.
asks() { python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import spec; print(spec.review(open(sys.argv[2]).read()))' "$root/bin" "$1"; }
[[ $(asks "$new1") == "[]" ]] || fail "first recover: asks for a review: $(cat "$new1")"
edit=$'## Scope\nKeep "Your earlier conversation on this task is lost." as it is.\nreview: it moves a merge gate\n'
printf '%s\n' "$edit" | cat - "$new1" >"$tmp/edited" && mv "$tmp/edited" "$new1"
recover >/dev/null || fail "second recover: exited $?"
[[ $(asks "$rbrief.recover-2.md") == "['it moves a merge gate']" ]] || fail "second recover: lost the edit: $(cat "$rbrief.recover-2.md")"
[[ $(grep -c '^## Recovery' "$rbrief.recover-2.md") == 1 ]] || fail "second recover: $(cat "$rbrief.recover-2.md")"
[[ $(jq -r .fields.brief "$tmp/tasks/r.json") == "$rbrief.recover-2.md" ]] || fail "second recover: brief field"
[[ $(grep -c '^## Where you are' "$rbrief.recover-2.md") == 1 ]] || fail "second recover: nested the first"
grep -qF -- "- #99 T driver: recovered: $new1" "$rbrief.recover-2.md" || fail "second recover: lacks the first recovery"
# A finished copy the chief wrote anew, without what the recovery added, is still the brief; one that is gone stops it.
cp "$tmp/tasks/r.json" "$tmp/r.two" && printf '%s\n' "$edit" >"$rbrief.recover-2.md" && : >"$tmp/workers"
recover >/dev/null || fail "third recover: exited $?"
[[ $(asks "$rbrief.recover-3.md") == "['it moves a merge gate']" ]] || fail "third recover: $(cat "$rbrief.recover-3.md")"
cp "$tmp/r.two" "$tmp/tasks/r.json" && rm "$rbrief.recover-3.md" "$rbrief.recover-3.terms.md" && mv "$rbrief.recover-2.md" "$tmp/away.md" && : >"$tmp/workers"
refuses "recover without its brief" "cos-start: no brief file: $rbrief.recover-2.md" --recover r
mv "$tmp/away.md" "$rbrief.recover-2.md"
jq '.fields.mode = "codemode" | .fields.requires = "dataviz"' "$tmp/tasks/r.json" >"$tmp/r.cm" && mv "$tmp/r.cm" "$tmp/tasks/r.json"
refuses "recover --code-mode" "cos-start: $usage" --recover r --code-mode
refuses "recover --requires" "cos-start: $usage" --recover r --requires no-comments
refuses "recover --check" "cos-start: $usage" --recover r --check "make test"
: >"$tmp/workers"
rm -f "$tmp/log"
recover >/dev/null || fail "code mode recover: exited $?"
new3="$rbrief.recover-3.md"
grep -qF -- "--task-file $new3 --append-system-prompt-file $rbrief.recover-3.terms.md --env COS_TERMS=$(digest "$rbrief.recover-3.terms.md") --env LEDGER_DIR=$LEDGER_DIR --env LEDGER_AS=r --env PATH=$root/shims:$PATH --env COS_ROLE=lead --env COS_PROFILE=lead --env CLAUDE_CODE_EXPERIMENTAL_CODE_MODE=1 --settings $(jq -c '.skillOverrides.dataviz = "on"' <<<"$psettings") --disallowed-tools" "$tmp/log" ||
  fail "code mode recover: launch, the task's required skill on: $(cat "$tmp/log")"
[[ $(grep -c '^## Terms' "$rbrief.recover-3.terms.md") == 1 ]] || fail "code mode recover: terms not once"
ends_with_addendum "$rbrief.recover-3.terms.md" || fail "code mode recover: terms $(cat "$rbrief.recover-3.terms.md")"
grep -q '^## Terms' "$new3" && fail "code mode recover: brief holds the terms"
jq 'del(.fields.requires)' "$tmp/tasks/r.json" >"$tmp/r.cm" && mv "$tmp/r.cm" "$tmp/tasks/r.json"
touch "$tmp/old-rex"
: >"$tmp/workers"
rm -f "$tmp/log"
recover >/dev/null 2>&1 || fail "old rex recover: exited $?"
new4="$rbrief.recover-4.md"
grep -q -- --append-system-prompt-file "$tmp/log" && fail "old rex recover: passed the flag: $(cat "$tmp/log")"
[[ ! -e $rbrief.recover-4.terms.md && $(grep -c '^## Terms' "$new4") == 1 ]] || fail "old rex recover: terms not once in the brief"
ends_with_addendum "$new4" brief || fail "old rex recover: brief $(cat "$new4")"
# A task recorded under any profile, the lead's old names and the deleted ones alike, recovers as the poteto lead: the
# same steps, settings, permission mode and terms (their digest in the launch) as a task with no profile field.
rm "$tmp/old-rex"
jq 'del(.fields.profile)' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
: >"$tmp/workers"
rm -f "$tmp/log"
plain=$(recover --dry-run) || fail "plain recover: dry run exited $?"
for old in humanlayer tester poteto poteto-auto lead; do
  jq --arg p "$old" '.fields.profile = $p' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
  [[ $(recover --dry-run) == "$plain" ]] || fail "recover, profile=$old: not the poteto lead's launch: $(recover --dry-run)"
done
[[ ! -e $tmp/log ]] || fail "recover dry runs: changed state: $(cat "$tmp/log")"
jq '.fields.profile = "humanlayer"' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
recover >/dev/null || fail "humanlayer recover: exited $?"
terms5="$rbrief.recover-5.terms.md"
[[ $(grep -cxF -- "$lead_heading" "$terms5") == 1 ]] || fail "humanlayer recover: terms $(cat "$terms5")"
[[ $(grep -cxF -- '## Lead terms' "$terms5") == 1 ]] || fail "humanlayer recover: lead-only terms not once"
grep -qF -- "$pstack/skills/poteto-mode/SKILL.md" "$terms5" || fail "humanlayer recover: no plugin path"
[[ $(grep -cxF -- "$skill_line" "$terms5") == 1 ]] || fail "humanlayer recover: skill not inlined once: $(cat "$terms5")"
ends_with_addendum "$terms5" || fail "humanlayer recover: the code-mode terms are not last"
grep -qF -- "--model claude-opus-5-5 --effort high --permission-mode bypassPermissions --task-file" "$tmp/log" ||
  fail "humanlayer recover: not the lead's harness and mode: $(cat "$tmp/log")"
grep -qF -- "--env COS_ROLE=lead --env COS_PROFILE=lead --env CLAUDE_CODE_EXPERIMENTAL_CODE_MODE=1 --settings $psettings --disallowed-tools" "$tmp/log" ||
  fail "humanlayer recover: not the lead's settings: $(cat "$tmp/log")"
grep -qF -- "--env COS_TERMS=$(digest "$terms5") " "$tmp/log" || fail "humanlayer recover: launched without its digest"
same_terms r "$terms5" || fail "humanlayer recover: cos terms renders other terms: $(hook r 0123456789abcdef)"
# --recover keeps the task's harness and refuses --harness and --why; a task with no model and effort recorded (one
# started before cos recorded them) relaunches on its harness and records them.
refuses "recover --harness" "cos-start: $usage" --recover r --harness claude:fable
refuses "recover --why" "cos-start: $usage" --recover r --why trial
[[ $(jq -r '"\(.fields.model) \(.fields.effort)"' "$tmp/tasks/r.json") == "claude-opus-5-5 high" ]] ||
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
# --recover keeps the task's account, whatever COS_LEAD_CONFIG its caller has; a task with none recorded (one started
# before accounts) takes the caller's.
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
# A conversation the worker's record holds, under the task's owner, is refreshed and resumes with its flags.
jq '.fields.owner = "claude-code:old-chief"' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
printf '.env\n' >"$repo/.worktreeinclude"
echo root-new >"$repo/.env"; echo wt-old >"$rwt/.env"; touch -t 202601010000 "$rwt/.env"
old_key=$(printf '%s' claude-code:old-chief | shasum -a 256 | cut -c 1-16)
mkdir -p "$HOME/.local/state/rex-agents/workers/$old_key" "$HOME/.claude/projects/-r"
: >"$HOME/.claude/projects/-r/conv-r.jsonl" # a transcript: conv-r has something to resume
echo '{"kind": "claude", "id": "conv-r"}' >"$HOME/.local/state/rex-agents/workers/$old_key/r.json"
touch "$tmp/resumable"
: >"$tmp/workers"
[[ $(recover 2>&1 | tail -n 1) == "cos-start: rex-agents resume reopened r: nothing to recover" ]] || fail "recover, owner's record: not resumed"
[[ $(cat "$rwt/.env") == root-new ]] || fail "recover, owner's record: resumed without the refresh"
rm "$tmp/resumable" "$HOME/.local/state/rex-agents/workers/$old_key/r.json"
# A task with no owner resumes as the caller, so the caller's record decides.
jq 'del(.fields.owner)' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
my_key=$(printf '%s' claude-code:chief-conv | shasum -a 256 | cut -c 1-16)
mkdir -p "$HOME/.local/state/rex-agents/workers/$my_key"
echo '{"kind": "claude", "id": "conv-r"}' >"$HOME/.local/state/rex-agents/workers/$my_key/r.json"
touch "$tmp/resumable"
: >"$tmp/workers"
[[ $(recover 2>&1 | tail -n 1) == "cos-start: rex-agents resume reopened r: nothing to recover" ]] || fail "recover, no owner: not resumed"
rm "$tmp/resumable" "$HOME/.local/state/rex-agents/workers/$my_key/r.json"
# --recover of a lead last launched on Sol relaunches it on Codex, with the lead's terms on Codex (its Codex overlay,
# as cos terms renders them); a poteto-sol lead that recorded no harness, model or effort relaunches on the default
# harness, since a task's profile field names nothing.
cp "$tmp/tasks/r.json" "$tmp/r.keep"
jq '.fields += {profile: "poteto", model: "gpt-6.2-sol", effort: "high"}' "$tmp/r.keep" >"$tmp/tasks/r.json"
printf '%s\n' "$rwt" >"$tmp/plugin-cwd"
: >"$tmp/workers"
dry=$(CODEX_HOME="$tmp/codex settings" recover --dry-run) || fail "recover, poteto on Sol: dry run exited $?"
grep -qF -- "/terms.py lead --parent me/cos-chief-home --harness codex:gpt-6.2-sol:high --worktree " <<<"$dry" ||
  fail "recover, poteto on Sol: not the lead's terms on Codex: $dry"
grep -qF -- "--model gpt-6.2-sol --effort high --task-file" <<<"$dry" && grep -qF -- "--append-system-prompt-file" <<<"$dry" ||
  fail "recover, poteto on Sol: launch $dry"
jq '.fields += {profile: "poteto-sol"} | del(.fields.harness, .fields.model, .fields.effort)' "$tmp/r.keep" >"$tmp/tasks/r.json"
dry=$(CODEX_HOME="$tmp/codex settings" recover --dry-run) || fail "recover, poteto-sol: dry run exited $?"
grep -qF -- "/terms.py lead --parent me/cos-chief-home --harness claude:opus:high --worktree " <<<"$dry" &&
  grep -qF -- "--model claude-opus-5-5 --effort high --permission-mode bypassPermissions --task-file" <<<"$dry" ||
  fail "recover, poteto-sol: launch $dry"
cp "$tmp/r.keep" "$tmp/tasks/r.json"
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
# A worktree from before cos gave a Cargo lead its own target/ still links the root's: --recover replaces the link.
printf '[workspace]\n' >"$rwt/Cargo.toml"
rm -rf "$rwt/target"
ln -s "$repo/target" "$rwt/target"
cp "$tmp/r.before" "$tmp/tasks/r.json"
# A link to anywhere but the root's target/ is the lead's own choice, and stays.
ln -sfn "$tmp/own-target" "$rwt/target"
: >"$tmp/workers"
out=$(recover --dry-run 2>&1) || fail "cargo recover, own link: exited $?: $out"
! grep -q '&& mkdir ' <<<"$out" || fail "cargo recover, own link: replaced: $out"
# A target link the branch tracks stays too.
ln -sfn "$repo/target" "$rwt/target"
git -C "$rwt" add target
: >"$tmp/workers"
out=$(recover --dry-run 2>&1) || fail "cargo recover, tracked link: exited $?: $out"
! grep -q '&& mkdir ' <<<"$out" || fail "cargo recover, tracked link: replaced: $out"
git -C "$rwt" rm -q --cached target
: >"$tmp/workers"
out=$(recover --dry-run 2>&1) || fail "cargo recover, dry run: exited $?: $out"
grep -qxF "rm $(printf %q "$rwt/target") && mkdir $(printf %q "$rwt/target")" <<<"$out" || fail "cargo recover, dry run: no target step: $out"
[[ -L $rwt/target ]] || fail "cargo recover, dry run: replaced the link"
: >"$tmp/workers"
recover >/dev/null || fail "cargo recover: exited $?"
[[ -d $rwt/target && ! -L $rwt/target ]] || fail "cargo recover: the lead's target: $(ls -ld "$rwt/target")"
# --recover --account <name> moves a lead to another account: a new conversation, never a resume of the old one, which
# Claude Code stamps with the account that started it. r has a resumable conversation with a transcript, so each case
# that relaunches would resume without --account.
work=$HOME/.claude-work
mkdir -p "$recs/workers/$oh" "$HOME/.claude/projects/-r" "$tmp/state/.sessions/ended"
echo '{"kind": "claude", "id": "conv-r"}' >"$recs/workers/$oh/r.json"
: >"$HOME/.claude/projects/-r/conv-r.jsonl"
touch "$tmp/resumable"
on_account() { jq --arg a "$1" --arg o "$owner" '.fields += {account: $a, owner: $o}' "$tmp/r.before" >"$tmp/tasks/r.json"; cp "$tmp/tasks/r.json" "$tmp/r.acct"; }
moves() { # moves <label> <task's account> <--account> <its dir>: relaunched on the dir, recorded once launched
  on_account "$2"
  : >"$tmp/workers"
  rm -f "$tmp/log" "$tmp/launch.jsonl"
  out=$(recover --account "$3") || fail "$1: exited $?: $out"
  grep -qxF "cos-start: r's conversation ran on $(printf %q "$2"), not $(printf %q "$4"): relaunching it, not resuming it" <<<"$out" ||
    fail "$1: no reason: $out"
  ! grep -q '^rex-agents resume' "$tmp/log" && [[ $(grep -c '^rex-agents launch ' "$tmp/log") == 1 ]] || fail "$1: $(cat "$tmp/log")"
  [[ $(jq -r .fields.account "$tmp/tasks/r.json") == "$4" ]] || fail "$1: account $(jq -r .fields.account "$tmp/tasks/r.json")"
  set_at=$(grep -nxF "ledger set r account=$4" "$tmp/log" | cut -d : -f 1)
  [[ -n $set_at && $set_at -gt $(grep -n '^rex-agents launch ' "$tmp/log" | cut -d : -f 1) ]] ||
    fail "$1: account not set after the launch: $(cat "$tmp/log")"
}
moves "work to default" "$work" default default
jq -e 'any(.[]; startswith("CLAUDE_CONFIG_DIR="))' "$tmp/launch.jsonl" >/dev/null && fail "work to default: launched with a config dir: $(cat "$tmp/launch.jsonl")"
[[ $(tail -n 1 "$tmp/config") == none ]] || fail "work to default: rex-agents ran with $(tail -n 1 "$tmp/config")"
moves "default to work" default work "$work"
jq -e --arg d "CLAUDE_CONFIG_DIR=$work" 'index($d)' "$tmp/launch.jsonl" >/dev/null || fail "default to work: $(cat "$tmp/launch.jsonl")"
# A clean exit refuses a resume of the recorded conversation, never a move, which starts a new one.
echo logout >"$tmp/state/.sessions/ended/claude-code:conv-r"
on_account default
for args in "" "--account default"; do
  : >"$tmp/workers"
  rm -f "$tmp/log"; status=0
  err=$(recover $args 2>&1 >/dev/null) || status=$?
  [[ $status -eq 1 && $err == "cos-start: r's lead exited cleanly, so cos never resumes it" ]] &&
    ! grep -qE '^rex-agents|launch' "$tmp/log" || fail "recover $args, clean exit: exited $status with '$err': $(cat "$tmp/log")"
done
moves "clean exit, default to work" default work "$work"
rm "$tmp/state/.sessions/ended/claude-code:conv-r"
# The task's own account, however spelled (its name, or a link to its folder), is a plain --recover: a resume.
ln -s "$work" "$tmp/work link"
for a in "$work" "$tmp/work link"; do
  on_account "$a"
  : >"$tmp/workers"
  rm -f "$tmp/log"
  [[ $(recover --account work 2>&1 | tail -n 1) == "cos-start: rex-agents resume reopened r: nothing to recover" ]] &&
    grep -q '^rex-agents resume' "$tmp/log" && cmp -s "$tmp/r.acct" "$tmp/tasks/r.json" || fail "recover --account work on $a: $(cat "$tmp/log")"
done
# With no pstack on the account the profile fails: the task's own account still resumes, a move to it stops.
mv "$work/plugins/installed_plugins.json" "$tmp/plugins.keep"
on_account "$work"
: >"$tmp/workers"
[[ $(recover --account work 2>&1 | tail -n 1) == "cos-start: rex-agents resume reopened r: nothing to recover" ]] ||
  fail "recover --account work, no pstack: not resumed"
on_account default
: >"$tmp/workers"
rm -f "$tmp/log"
recover --account work >/dev/null 2>&1 && fail "move to work, no pstack: exited 0"
[[ ! -e $tmp/log ]] && cmp -s "$tmp/r.acct" "$tmp/tasks/r.json" || fail "move to work, no pstack: $(cat "$tmp/log")"
mv "$tmp/plugins.keep" "$work/plugins/installed_plugins.json"
# Refused before any change: an unknown account, a Codex lead, any other flag, a live worker (naming its cleanup once
# the account is known).
echo r >"$tmp/workers"
refuses "recover live --account nope" "cos-start: no account 'nope': no $HOME/.claude-nope/.claude.json; accounts: default, work" --recover r --account nope
on_account default
for args in "--account nope" "--account work --code-mode" "--account work --harness claude:fable" "--account work --why x" \
  "--account work --check x" "--account work --requires x" "--account work --repo x" "--account work --branch x" \
  "--account work --title x" "--account work --brief x" "--account work --done x" "--account work --after x" \
  "--account work --beside x"; do
  read -ra args <<<"$args"
  : >"$tmp/workers"
  want="cos-start: $usage"
  [[ ${args[1]} != nope ]] || want="cos-start: no account 'nope': no $HOME/.claude-nope/.claude.json; accounts: default, work"
  refuses "recover ${args[*]}" "$want" --recover r "${args[@]}"
  cmp -s "$tmp/r.acct" "$tmp/tasks/r.json" || fail "recover ${args[*]}: changed the task"
done
jq '.fields += {model: "gpt-6.2-sol", effort: "high"}' "$tmp/r.acct" >"$tmp/tasks/r.json"
cp "$tmp/tasks/r.json" "$tmp/r.acct"
: >"$tmp/workers"
CODEX_HOME="$tmp/codex settings" refuses "recover a Codex lead --account work" \
  "cos-start: --account picks a Claude Code account: a codex lead takes none" --recover r --account work
cmp -s "$tmp/r.acct" "$tmp/tasks/r.json" || fail "recover a Codex lead --account work: changed the task"
on_account "$work"
echo r >"$tmp/workers"
refuses "recover live --account" "cos-start: r has a live worker: recovery is for a lost conversation; for a pane Rex restored as a bare shell, run cos revive --dry-run, then the husk: line it prints for r alone, then cos start --recover r --account default; to move it to another account, the conversation that owns its worker runs rex-agents cleanup --name r first" --recover r --account default
cmp -s "$tmp/r.acct" "$tmp/tasks/r.json" || fail "recover live --account: changed the task"
# --dry-run previews the move and changes nothing; a failed launch keeps the task's account, and a rerun moves it.
: >"$tmp/workers"
ledger_log=$(cat "$tmp/state/cos-chief/events.jsonl")
dry=$(recover --account default --dry-run) || fail "dry run move: exited $?"
grep -qF "rex-agents launch --name r " <<<"$dry" && ! grep -qF CLAUDE_CONFIG_DIR <<<"$dry" && grep -qxF "ledger set r account=default" <<<"$dry" ||
  fail "dry run move: $dry"
[[ ! -e $tmp/log && $(cat "$tmp/state/cos-chief/events.jsonl") == "$ledger_log" ]] && cmp -s "$tmp/r.acct" "$tmp/tasks/r.json" ||
  fail "dry run move: changed state: $(cat "$tmp/log" 2>/dev/null)"
touch "$tmp/launch-down"
recover --account default >/dev/null 2>&1 && fail "move, launch down: exited 0"
[[ $(jq -r .fields.account "$tmp/tasks/r.json") == "$work" ]] || fail "move, launch down: account $(jq -r .fields.account "$tmp/tasks/r.json")"
rm "$tmp/launch-down"
: >"$tmp/workers"
recover --account default >/dev/null || fail "move rerun: exited $?"
[[ $(jq -r .fields.account "$tmp/tasks/r.json") == default ]] || fail "move rerun: account $(jq -r .fields.account "$tmp/tasks/r.json")"
rm -r "$tmp/resumable" "$recs" "$tmp/work link"
echo "cos-start-recover: ok"
