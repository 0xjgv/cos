#!/usr/bin/env bash
. "$(dirname "$0")/cos-start.bash"
seed_ledgers
chief_tab

touch "$tmp/launch-down"
rm -f "$tmp/log"
status=0
err=$(start a 2>&1 >/dev/null) || status=$?
[[ $status -eq 1 ]] || fail "launch down: exited $status"
[[ $err == "cos-start: launch failed: rex-agents: error: Rex is down"* ]] || fail "launch down: stderr '$err'"
[[ $err == *"cos-start: command: python3 "*"/leadpane.py rex-agents launch "* ]] || fail "launch down: no command in '$err'"
[[ $err == *"cos-start: rerun: $root/bin/cos-start a --repo "* ]] || fail "launch down: no rerun in '$err'"
err=$(COS_INVOKED_AS="cos start" start a 2>&1 >/dev/null) && fail "launch down via cos start: exited 0"
[[ $err == *"cos-start: rerun: cos start a --repo "* ]] || fail "launch down via cos start: no rerun in '$err'"
grep -qxF 'ledger say a start failed: launch: rex-agents: error: Rex is down' "$tmp/log" ||
  fail "launch down: not on the task: $(cat "$tmp/log")"
[[ $(cat "$tmp/tasks/a") == todo ]] || fail "launch down: task is $(cat "$tmp/tasks/a")"
! grep -qE 'cos_build=|terms_digest=' "$tmp/log" || fail "launch down: recorded a launch"

rm "$tmp/launch-down" "$tmp/log"
out=$(start a) || fail "rerun: exited $?"
wt="$repo/.worktrees/feat-a"
[[ $(tail -n 1 <<<"$out") == "cos-start: started a in $wt; read in its brief: done_items=1, no review: line; link it to the request it serves: ledger set a request=<req>" ]] || fail "rerun: got '$out'"
[[ $(cat "$tmp/log") == "wt-impl feat-a in $repo
ledger set a repo=$repo branch=feat-a worktree=$wt account=default brief=$tmp/brief a.md done=PR green, 0 threads sha=$sha evidence_shape=2 harness=claude:opus:low model=claude-opus-5-6 effort=low done_items=1 owner=claude-code:chief-conv parent=me/cos-chief-home mode=
ledger set a launch_pending=unknown $(digest "$tmp/brief a.terms.md")
rex-agents launch --new-session cos-chief-leads --name a --cwd $wt --model claude-opus-5-6 --effort low --permission-mode bypassPermissions --task-file $tmp/brief a.md --append-system-prompt-file $tmp/brief a.terms.md --env COS_TERMS=$(digest "$tmp/brief a.terms.md") --env LEDGER_DIR=$LEDGER_DIR --env LEDGER_AS=a --env PATH=$root/shims:$PATH --env COS_ROLE=lead --env COS_PROFILE=lead --settings $psettings --disallowed-tools Artifact Workflow ScheduleWakeup AskUserQuestion SendFeedback ListAgents
ledger set a --if launch_pending=unknown $(digest "$tmp/brief a.terms.md") state=active cos_build=unknown terms_digest=$(digest "$tmp/brief a.terms.md") launch_pending=" ]] ||
  fail "rerun: ran '$(cat "$tmp/log")'"
# The start makes the task active once the launch succeeded, so cos revive resumes a lead that dies before its own
# first ledger set.
[[ $(cat "$tmp/tasks/a") == active ]] || fail "start: task is $(cat "$tmp/tasks/a"), not active"
# No playground yet: the lead opens a new one, cos-chief-leads, not the parent's tab.
[[ $(tail -n 1 "$tmp/argv") == "rex-agents launch --new-session cos-chief-leads --name a "*" SendFeedback ListAgents" ]] ||
  fail "rerun: not in a new playground: $(tail -n 1 "$tmp/argv")"
[[ $(worktrees) == 2 && $(cut -d " " -f 1 "$tmp/workers") == a && $(ls "$tmp/tasks") == a ]] ||
  fail "rerun: $(worktrees) worktrees, workers '$(cat "$tmp/workers")', tasks '$(ls "$tmp/tasks")'"
no_sentinel "lessons: another task's lesson in a fresh lead's terms or brief" "$tmp/brief a.md" "$tmp/brief a.terms.md"
cmp -s "$tmp/brief a.terms.md" <(lead_terms me/cos-chief-home) ||
  fail "rerun: terms file $(cat "$tmp/brief a.terms.md")"
cmp -s "$tmp/brief a.md" <(spec 'Do the thing.') || fail "rerun: brief $(cat "$tmp/brief a.md")"
[[ ! -e $LEDGER_DIR/chief-address.json && ! -e $LEDGER_DIR/chief.lock ]] || fail "start: wrote a chief record"

rm -f "$tmp/log"
[[ $(start a) == "cos-start: a already has a live worker" ]] || fail "live worker: wrong output"
[[ ! -e $tmp/log ]] || fail "live worker: ran $(cat "$tmp/log")"
echo "a $(printf '%s' claude-code:other-chief | shasum -a 256 | cut -c 1-16)" >"$tmp/workers"
refuses "another conversation's worker" "cos-start: a live worker named a belongs to another conversation: choose another lead name" a "${ok_args[@]}"
: >"$tmp/workers"
# The start left a active, so with its worker gone a rerun points at --recover.
refuses "no worker" "cos-start: task a is active with no live worker: cos start --recover a" a "${ok_args[@]}"

export COS_LEAD_CONFIG="$tmp/work config"
mkdir -p "$COS_LEAD_CONFIG/plugins"
cp "$HOME/.claude/plugins/installed_plugins.json" "$COS_LEAD_CONFIG/plugins/"
rm -f "$tmp/log" "$tmp/rex-log"
dry=$(CLAUDE_CODE_SESSION_ID=sid-b REX_BLOCK=block:gone start b --dry-run) || fail "dry run: exited $?"
[[ ! -e $tmp/log && ! -e $tmp/rex-log && ! -e $tmp/tasks/b && $(worktrees) == 2 ]] || fail "dry run: changed state"
cmp -s "$tmp/brief b.md" <(spec 'Do the other thing.') || fail "dry run: changed the brief"
[[ ! -e "$tmp/brief b.terms.md" ]] || fail "dry run: wrote the terms file"
out=$(CLAUDE_CODE_SESSION_ID=sid-b REX_BLOCK=block:gone start b) || fail "start b: exited $?"
grep -qF -- "owner=claude-code:sid-b parent=me/second" "$tmp/log" ||
  fail "start b: the second parent not recorded: $(cat "$tmp/log")"
cmp -s "$tmp/brief b.terms.md" <(lead_terms me/second) ||
  fail "start b: CHIEF is not its parent's address: $(head -c 300 "$tmp/brief b.terms.md")"
[[ $dry == "$(sed '$d' <<<"$out")" ]] || fail "dry run printed
$dry
but the start ran
$out"
# The dry run digests the terms it would write: the start's file.
grep -qF -- "--append-system-prompt-file $(printf '%q' "$tmp/brief b.terms.md") --env COS_TERMS=$(digest "$tmp/brief b.terms.md") --env" <<<"$dry" ||
  fail "dry run: no system prompt file or its digest in $dry"
[[ $(grep -c "^" <<<"$dry") == 7 ]] || fail "dry run: want 7 commands (task, worktree, fields, terms, prepare-launch, launch, active), got $dry"
mkdir "$tmp/checksum-down"
printf '#!/bin/sh\ncat >/dev/null\necho "checksum unavailable" >&2\nexit 17\n' >"$tmp/checksum-down/shasum"
chmod +x "$tmp/checksum-down/shasum"
spec 'Check hashing.' >"$tmp/brief hash.md"
status=0
err=$(PATH="$tmp/checksum-down:$PATH" start hash --dry-run 2>&1 >/dev/null) || status=$?
[[ $status == 1 && $err == "cos-start: terms-digest failed: checksum unavailable"* ]] ||
  fail "checksum unavailable: exited $status with '$err'"
[[ ! -e $tmp/tasks/hash && ! -e "$tmp/brief hash.terms.md" ]] || fail "checksum unavailable: changed state"

[[ $(tail -n 1 "$tmp/argv") == "rex-agents launch --new-session cos-chief-leads --name b "* ]] ||
  fail "second parent: not a tab of cos-chief-leads: $(tail -n 1 "$tmp/argv")"
grep -qv -e '^ls ' <(sed 's/^rex //' "$tmp/rex-log") && fail "second parent: changed Rex: $(cat "$tmp/rex-log")"
grep -qF -- "--env COS_PROFILE=lead --env CLAUDE_CONFIG_DIR=$tmp/work config --settings $psettings --disallowed-tools" "$tmp/log" ||
  fail "COS_LEAD_CONFIG: $(cat "$tmp/log")"
grep -qF -- "worktree=$repo/.worktrees/feat-b account=$tmp/work config brief=" "$tmp/log" ||
  fail "COS_LEAD_CONFIG: not the task's account: $(cat "$tmp/log")"

# --account <name> runs the lead on ~/.claude-<name>, an account while its .claude.json exists, over COS_LEAD_CONFIG and
# the caller's CLAUDE_CONFIG_DIR; --account default on no config dir at all; with neither, the caller's. The task records it.
accounts
spec 'Use an account.' >"$tmp/brief acct.md"
acct_args=(acct --repo "$repo" --branch feat-acct --title "Lead acct" --brief "$tmp/brief acct.md" --done D)
# The accounts it lists are those a name can pick: not ~/.claude-\u0131 (dotless i), which re.I takes for i.
mkdir "$HOME/.claude-ı" && echo '{}' >"$HOME/.claude-ı/.claude.json"
for bad in nope spare; do
  refuses "account $bad" "cos-start: no account '$bad': no $HOME/.claude-$bad/.claude.json; accounts: default, work" \
    "${acct_args[@]}" --account "$bad"
done
rm -r "$HOME/.claude-ı"
refuses "account Work" "cos-start: --account takes default or an account name, [a-z0-9][a-z0-9_-]*: 'Work'" \
  "${acct_args[@]}" --account Work
[[ ! -e $tmp/tasks/acct ]] && ! git -C "$repo" rev-parse -q --verify feat-acct >/dev/null || fail "account refusals: changed state"
rm -f "$tmp/log" "$tmp/config"
CLAUDE_CONFIG_DIR="$tmp/chief config" start acct --account work >/dev/null || fail "--account work: exited $?"
grep -qF -- "worktree=$repo/.worktrees/feat-acct account=$HOME/.claude-work brief=" "$tmp/log" ||
  fail "--account work: not recorded: $(cat "$tmp/log")"
grep -qF -- "--env COS_PROFILE=lead --env CLAUDE_CONFIG_DIR=$HOME/.claude-work --settings $psettings --disallowed-tools" "$tmp/log" ||
  fail "--account work: launch $(cat "$tmp/log")"
spec 'Use the default account.' >"$tmp/brief acct2.md"
rm -f "$tmp/log" "$tmp/config"
CLAUDE_CONFIG_DIR="$tmp/chief config" start acct2 --account default >/dev/null || fail "--account default: exited $?"
grep -qF -- "worktree=$repo/.worktrees/feat-acct2 account=default brief=" "$tmp/log" ||
  fail "--account default: not recorded: $(cat "$tmp/log")"
! grep -q CLAUDE_CONFIG_DIR "$tmp/log" && [[ $(cat "$tmp/config") == none ]] ||
  fail "--account default: launched with a config dir: $(cat "$tmp/log" "$tmp/config")"
spec "Use the caller's account." >"$tmp/brief acct3.md"
rm -f "$tmp/log"
(unset COS_LEAD_CONFIG; CLAUDE_CONFIG_DIR="$tmp/chief config" start acct3 >/dev/null) || fail "caller's account: exited $?"
grep -qF -- "worktree=$repo/.worktrees/feat-acct3 account=$tmp/chief config brief=" "$tmp/log" &&
  grep -qF -- "--env COS_PROFILE=lead --env CLAUDE_CONFIG_DIR=$tmp/chief config --settings $psettings --disallowed-tools" "$tmp/log" ||
  fail "caller's account: $(cat "$tmp/log")"

# An agy chief: its conversation is the owner, and Reason finds its address as an antigravity session.
spec 'Do g.' >"$tmp/brief g.md"
rm -f "$tmp/log"
env -u CLAUDE_CODE_SESSION_ID ANTIGRAVITY_CONVERSATION_ID=agy-1 "$root/bin/cos-start" g --repo "$repo" --branch feat-g \
  --title "Lead g" --brief "$tmp/brief g.md" --done "PR green, 0 threads" >/dev/null || fail "agy chief: exited $?"
grep -qF -- "owner=antigravity:agy-1 parent=me/agy-chief" "$tmp/log" || fail "agy chief: fields $(cat "$tmp/log")"
cmp -s "$tmp/brief g.terms.md" <(lead_terms me/agy-chief) ||
  fail "agy chief: CHIEF is not its address: $(head -c 300 "$tmp/brief g.terms.md")"

spec 'Do s2.' >"$tmp/brief s2.md"
touch "$tmp/launch-down"
start s2 >/dev/null 2>&1 && fail "rerun parent: the launch did not fail"
rm "$tmp/launch-down"
CLAUDE_CODE_SESSION_ID=sid-b start s2 >/dev/null || fail "rerun parent: exited $?"
cmp -s "$tmp/brief s2.terms.md" <(lead_terms me/second) ||
  fail "rerun parent: CHIEF is not the new parent's: $(head -c 300 "$tmp/brief s2.terms.md")"
touch "$STUB/old-rex" "$tmp/launch-down"
# A brief that ends in its (none) with no newline: the terms appended to it start on a line of their own, so the rerun
# reads the same brief.
{ printf 'Do s3.\n\n'; brief_of "Ship it." "- It works. proof: a test." - "$scope"; printf '## Open choices\n(none)'; } \
  >"$tmp/brief s3.md"
start s3 >/dev/null 2>&1 && fail "old rex rerun parent: the launch did not fail"
rm "$tmp/launch-down"
CLAUDE_CODE_SESSION_ID=sid-b start s3 >/dev/null 2>&1 || fail "old rex rerun parent: exited $?"
rm "$STUB/old-rex"
grep -qF '`me/second`' "$tmp/brief s3.md" && ! grep -qF '`me/cos-chief-home`' "$tmp/brief s3.md" ||
  fail "old rex rerun parent: the brief's terms keep the old parent: $(grep -F 'Reason address' "$tmp/brief s3.md")"
[[ $(grep -cF -- "${marker:-Your parent, the session}" "$tmp/brief s3.md") == 1 ]] ||
  fail "old rex rerun parent: the terms are in the brief more than once"
grep -qx '(none)' "$tmp/brief s3.md" || fail "old rex rerun parent: the terms joined the brief's last line: $(grep -F '(none)' "$tmp/brief s3.md")"
# Leads open in the playground, cos-chief-leads, never the parent's tab: --with a lead in the first of its tabs
# with room, else a new tab of it. tests/test_leadpane.py has the rule itself: sizes, unsized tabs, other panes, resizes.
placed() { # lead, then the placement its launch must get
  spec "Do $1." >"$tmp/brief $1.md"
  start "$1" >/dev/null || fail "placement $1: exited $?"
  [[ $(tail -n 1 "$tmp/argv") == "rex-agents launch $2 --name $1 "* ]] || fail "placement $1: $(tail -n 1 "$tmp/argv")"
}
echo '{"columns": 281, "rows": 71, "desired": [{"columns": 281, "rows": 71}]}' >"$tmp/size"
chief_tab "$(jq -nc --arg o "$me" '[{block_id: "block:w0", label: "rex-agents:\($o):w0"}]')"
placed p3 "--new-session cos-chief-leads"  # the chief's tab has room, and takes no lead
playground 1
placed p4 "--with l0"
rm "$tmp/size"
chief_tab
touch "$tmp/no-reason"
spec 'Do p10.' >"$tmp/brief p10.md"
rm -f "$tmp/log"
err=$(REX_BLOCK= start p10 2>&1 >/dev/null) || fail "no parent: exited $?: $err"
rm "$tmp/no-reason"
[[ $err == "cos-start: this session has no Reason address: the lead's messages wait in the ledger inbox" ]] ||
  fail "no parent: stderr '$err'"
grep -qE -- "owner=claude-code:chief-conv parent=$" "$tmp/log" || fail "no parent: fields $(cat "$tmp/log")"
[[ $(tail -n 1 "$tmp/argv") == "rex-agents launch --new-session cos-chief-leads --name p10 "* ]] || fail "no parent: $(tail -n 1 "$tmp/argv")"
grep -qF 'is at the Reason address `none`' "$tmp/brief p10.terms.md" &&
  grep -qF 'send every message with `cos tell "<message>"`' "$tmp/brief p10.terms.md" &&
  grep -qF 'When `cos tell` prints `no live chief reached`' "$tmp/brief p10.terms.md" ||
  fail "no parent: terms do not send through cos tell: $(head -c 600 "$tmp/brief p10.terms.md")"
long=$(printf 'l%.0s' {1..64})
[[ $(cd "$root/bin" && python3 -c 'import leadpane, sys; print(leadpane.leads_label("/x/" + sys.argv[1]))' "$long") =~ ^l{48}-[0-9a-f]{8}-leads$ ]] ||
  fail "a 64-character ledger name: no bounded leads label"
chief_tab

unset COS_LEAD_CONFIG
grep -qxF -- "$codemode_heading" "$tmp/brief a.terms.md" "$tmp/brief b.terms.md" && fail "default start appended the code-mode terms"
grep -q 'mode=' "$tmp/log" && fail "default start set a mode: $(cat "$tmp/log")"
grep -q CLAUDE_CODE_EXPERIMENTAL_CODE_MODE "$tmp/log" && fail "default start set Code Mode"
spec 'Try code mode.' >"$tmp/brief c.md"
rm -f "$tmp/log"
dry=$(start c --code-mode --dry-run) || fail "code mode dry run: exited $?"
[[ ! -e $tmp/log && ! -e $tmp/tasks/c ]] || fail "code mode dry run: changed state"
touch "$tmp/launch-down"
out=$(start c --code-mode 2>/dev/null) && fail "code mode launch down: exited 0"
# The failed launch stops before the step that makes the task active, which the dry run prints last.
[[ $dry == "$out"$'\n'"ledger set c --if launch_pending=unknown\ $(digest "$tmp/brief c.terms.md") state=active cos_build=unknown terms_digest=$(digest "$tmp/brief c.terms.md") launch_pending=" ]] || fail "code mode dry run printed
$dry
but the start ran
$out"
rm "$tmp/launch-down"
start c --code-mode >/dev/null || fail "code mode rerun: exited $?"
grep -qxF "ledger set c repo=$repo branch=feat-c worktree=$repo/.worktrees/feat-c account=default brief=$tmp/brief c.md done=PR green, 0 threads sha=$sha evidence_shape=2 mode=codemode harness=claude:opus:low model=claude-opus-5-6 effort=low done_items=1 owner=claude-code:chief-conv parent=me/cos-chief-home" "$tmp/log" ||
  fail "code mode: no mode field: $(cat "$tmp/log")"
[[ $(grep -cF -- "--append-system-prompt-file $tmp/brief c.terms.md --env COS_TERMS=$(digest "$tmp/brief c.terms.md") --env LEDGER_DIR=$LEDGER_DIR --env LEDGER_AS=c --env PATH=$root/shims:$PATH --env COS_ROLE=lead --env COS_PROFILE=lead --env CLAUDE_CODE_EXPERIMENTAL_CODE_MODE=1 --settings $psettings --disallowed-tools" "$tmp/log") == 2 ]] ||
  fail "code mode: launch $(cat "$tmp/log")"
ends_with_addendum "$tmp/brief c.terms.md" || fail "code mode: terms $(cat "$tmp/brief c.terms.md")"
[[ $(grep -c 'the Reason address `me/cos-chief-home`' "$tmp/brief c.terms.md") == 1 ]] || fail "code mode: lead terms not once"
cmp -s "$tmp/brief c.md" <(spec 'Try code mode.') || fail "code mode: brief $(cat "$tmp/brief c.md")"
# A rerun without --code-mode clears the mode an earlier, failed run recorded: cos terms --hook reads it.
spec 'Try code mode, then not.' >"$tmp/brief e.md"
touch "$tmp/launch-down"
start e --code-mode >/dev/null 2>&1 && fail "code mode then not: launch down exited 0"
rm "$tmp/launch-down" "$tmp/log"
start e >/dev/null || fail "code mode then not: rerun exited $?"
grep -q " parent=me/cos-chief-home mode=$" "$tmp/log" || fail "code mode then not: rerun kept the mode: $(cat "$tmp/log")"
ends_with_addendum "$tmp/brief e.terms.md" && fail "code mode then not: Code Mode terms kept"

grep -q 'requires=' "$tmp/log" && fail "a start with no --requires set requires: $(cat "$tmp/log")"
for bad in "a, b" A "" "a,,b"; do
  refuses "requires '$bad'" "cos-start: --requires takes skill names joined by commas, each [a-z0-9][a-z0-9:-]*, with no spaces: '$bad'" \
    s "${ok_args[@]}" --requires "$bad"
done
spec 'Run the skills.' >"$tmp/brief s.md"
rm -f "$tmp/log"
start s --requires no-comments,dataviz >/dev/null || fail "requires: exited $?"
grep -qxF "ledger set s repo=$repo branch=feat-s worktree=$repo/.worktrees/feat-s account=default brief=$tmp/brief s.md done=PR green, 0 threads sha=$sha evidence_shape=2 harness=claude:opus:low model=claude-opus-5-6 effort=low requires=no-comments,dataviz done_items=1 owner=claude-code:chief-conv parent=me/cos-chief-home" "$tmp/log" ||
  fail "requires: no requires field: $(cat "$tmp/log")"
# Each skill it requires is on, dataviz over the profile's off; a requires= set while the worktree is made is read too.
spec 'Run the late skill.' >"$tmp/brief late.md"
echo "late dataviz" >"$tmp/wt-requires"
start late >/dev/null || fail "late requires: exited $?"
rm "$tmp/wt-requires"
grep -qF -- "--settings $(jq -c '.skillOverrides.dataviz = "on"' <<<"$psettings") --disallowed-tools" "$tmp/log" ||
  fail "late requires: dataviz not on: $(cat "$tmp/log")"
grep -qF -- "--settings $(jq -c '.skillOverrides += {"no-comments": "on", dataviz: "on"}' <<<"$psettings") --disallowed-tools" "$tmp/log" ||
  fail "requires: the required skills not on: $(cat "$tmp/log")"

grep -q 'check=' "$tmp/log" && fail "a start with no --check set check: $(cat "$tmp/log")"
for bad in "" "  " $'make lint\nmake test'; do
  refuses "--check '$bad'" "cos-start: --check takes the command CI runs on one line, such as 'make test': '$bad'" \
    k "${ok_args[@]}" --check "$bad"
done
spec 'Prove it locally.' >"$tmp/brief k.md"
rm -f "$tmp/log"
start k --check "make test" >/dev/null || fail "check: exited $?"
grep -qxF "ledger set k repo=$repo branch=feat-k worktree=$repo/.worktrees/feat-k account=default brief=$tmp/brief k.md done=PR green, 0 threads sha=$sha evidence_shape=2 harness=claude:opus:low model=claude-opus-5-6 effort=low check=make test done_items=1 owner=claude-code:chief-conv parent=me/cos-chief-home" "$tmp/log" ||
  fail "check: no check field: $(cat "$tmp/log")"

# A brief's repairs: line goes on the task as repairs= and its review: line as needs_review=, which the last line shows;
# brief k, with neither, set neither above.
grep -qE 'repairs=|needs_review=' "$tmp/log" && fail "a brief with no repairs: or review: line set one: $(cat "$tmp/log")"
{ spec 'Fix what #3 broke.'; printf 'repairs: https://github.com/o/r/pull/3\nreview: it won’t fail aloud\n'; } >"$tmp/brief f.md"
rm -f "$tmp/log"
out=$(start f) || fail "repairs: exited $?"
grep -qxF "ledger set f repo=$repo branch=feat-f worktree=$repo/.worktrees/feat-f account=default brief=$tmp/brief f.md done=PR green, 0 threads sha=$sha evidence_shape=2 harness=claude:opus:low model=claude-opus-5-6 effort=low repairs=https://github.com/o/r/pull/3 needs_review=it won’t fail aloud done_items=1 owner=claude-code:chief-conv parent=me/cos-chief-home" "$tmp/log" ||
  fail "repairs: no repairs or needs_review field: $(cat "$tmp/log")"
[[ $(tail -n 1 <<<"$out") == *"; read in its brief: repairs=https://github.com/o/r/pull/3 needs_review=it won’t fail aloud done_items=1; link it to "* ]] ||
  fail "repairs: the last line does not show what it read: $out"

needs_plugin="cos-start: the lead needs the Claude Code plugin pstack@cursor-plugins: claude plugin install pstack@cursor-plugins"
spec 'Settle the design.' >"$tmp/brief p.md"
p_args=(p --repo "$repo" --branch feat-p --title "Lead p" --brief "$tmp/brief p.md" --done D)
COS_LEAD_CONFIG="$tmp/bare config" refuses "lead, no plugin in the lead's config" "$needs_plugin" "${p_args[@]}"
rm -rf "$memory"
rm -f "$tmp/log"
dry=$(start p --dry-run) || fail "lead dry run: exited $?"
[[ ! -e $tmp/log && ! -e $tmp/tasks/p && ! -e $memory ]] || fail "lead dry run: changed state"
touch "$tmp/launch-down"
out=$(start p 2>/dev/null) && fail "lead launch down: exited 0"
# The failed launch stops before the step that makes the task active, which the dry run prints last.
[[ $dry == "$out"$'\n'"ledger set p --if launch_pending=unknown\ $(digest "$tmp/brief p.terms.md") state=active cos_build=unknown terms_digest=$(digest "$tmp/brief p.terms.md") launch_pending=" ]] || fail "lead dry run printed
$dry
but the start ran
$out"
rm "$tmp/launch-down"
start p >/dev/null || fail "lead rerun: exited $?"
grep -qxF "ledger set p repo=$repo branch=feat-p worktree=$repo/.worktrees/feat-p account=default brief=$tmp/brief p.md done=PR green, 0 threads sha=$sha evidence_shape=2 harness=claude:opus:low model=claude-opus-5-6 effort=low done_items=1 owner=claude-code:chief-conv parent=me/cos-chief-home" "$tmp/log" ||
  fail "lead: fields $(cat "$tmp/log")"
[[ $(grep -cxF -- "$lead_heading" "$tmp/brief p.terms.md") == 1 ]] || fail "lead: terms not once: $(cat "$tmp/brief p.terms.md")"
[[ $(grep -cxF -- '## Lead terms' "$tmp/brief p.terms.md") == 1 ]] || fail "lead: lead-only terms not once"
grep -qF -- 'Report to `me/cos-chief-home`' "$tmp/brief p.terms.md" || fail "lead: no chief in the lead-only terms"
[[ $(grep -c 'the Reason address `me/cos-chief-home`' "$tmp/brief p.terms.md") == 1 ]] || fail "lead: lead terms not once"
grep -qF -- "is \`$pstack/skills/poteto-mode/SKILL.md\`" "$tmp/brief p.terms.md" || fail "lead: no plugin path: $(cat "$tmp/brief p.terms.md")"
[[ $(grep -cxF -- "$skill_line" "$tmp/brief p.terms.md") == 1 && $(grep -cxF -- "$adapter_line" "$tmp/brief p.terms.md") == 1 ]] ||
  fail "lead: inlined files not once: $(cat "$tmp/brief p.terms.md")"
[[ $(grep -nxF -- "$skill_line" "$tmp/brief p.terms.md" | cut -d: -f1) -lt $(grep -nxF -- "$adapter_line" "$tmp/brief p.terms.md" | cut -d: -f1) ]] ||
  fail "lead: inlined files out of order"
grep -q -e PLUGIN -e CHIEF -e '^use_when:' "$tmp/brief p.terms.md" && fail "lead: a placeholder or the frontmatter is in the terms"
cmp -s "$tmp/brief p.md" <(spec 'Settle the design.') || fail "lead: brief $(cat "$tmp/brief p.md")"
[[ ! -e $memory && ! -e $HOME/.local/state/cos/memory ]] || fail "lead: a start made a memory folder"
[[ $(grep -cF -- "--env PATH=$root/shims:$PATH --env COS_ROLE=lead --env COS_PROFILE=lead --settings $psettings --disallowed-tools" "$tmp/log") == 2 ]] ||
  fail "lead: launch without the lead's settings: $(cat "$tmp/log")"
touch "$tmp/no-settings"
spec 'Old rex, no settings.' >"$tmp/brief q.md"
rm -f "$tmp/log"
err=$(start q 2>&1 >/dev/null) || fail "lead, no --settings: exited $?"
[[ $err == "cos-start: rex-agents launch lacks --settings: the lead keeps its own skills and plugins, not the poteto lead's
cos-start: rex-agents launch lacks --settings: the lead runs without cos's merge guard and writes its own memory" ]] ||
  fail "lead, no --settings: stderr $err"
grep -q -- '--settings' "$tmp/log" && fail "lead, no --settings: passed it: $(cat "$tmp/log")"
rm "$tmp/no-settings"

# A task the chief made itself (ledger new with no --lead) gets the lead a start launches on it: cos watchdog, board
# and revive follow a lead only when its task names it. A rerun on a task that names it (a above) sets no lead.
spec 'Take it over.' >"$tmp/brief o.md"
jq -n '{id: "o", state: "todo", lead: null, fields: {}, history: []}' >"$tmp/tasks/o.json"
rm -f "$tmp/log"
start o >/dev/null || fail "a task with no lead: exited $?"
grep -q '^ledger set o repo=.* parent=me/cos-chief-home lead=o mode=$' "$tmp/log" ||
  fail "a task with no lead: its lead not set: $(cat "$tmp/log")"

# wt-impl links a root target/ into every worktree; outside a Cargo repo the link stays.
mkdir "$repo/target"
spec 'Build it.' >"$tmp/brief n.md"
start n >/dev/null || fail "no cargo: exited $?"
[[ -L $repo/.worktrees/feat-n/target ]] || fail "no cargo: the target link: $(ls -ld "$repo/.worktrees/feat-n/target")"
# In a Cargo repo, the lead gets a target/ of its own instead.
printf '[workspace]\n' >"$repo/Cargo.toml"
git -C "$repo" add Cargo.toml
git -C "$repo" -c user.name=t -c user.email=t@t commit -qm cargo
spec 'Build it.' >"$tmp/brief t.md"
start t >/dev/null || fail "cargo: exited $?"
t_target="$repo/.worktrees/feat-t/target"
[[ -d $t_target && ! -L $t_target && -d $repo/target ]] || fail "cargo: the lead's target: $(ls -ld "$t_target")"
rm -f "$t_target/x" "$repo/target/x"
touch "$t_target/x"
[[ ! -e $repo/target/x ]] || fail "cargo: the lead builds into the root's target"

echo "cos-start-launch: ok"
