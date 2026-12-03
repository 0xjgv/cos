#!/usr/bin/env bash
. "$(dirname "$0")/cos-start.bash"
seed_ledgers
chief_tab
# The accounts tests/cos-start-launch.sh makes: Sol, --account below names one that exists.
accounts

# A user profile names its harness, skills and plugins; --harness overrides the harness for one launch.
trial_profile
printf 'Try it.\n' >"$tmp/brief t.md"
t_args=(t --repo "$repo" --branch feat-t --title "Lead t" --brief "$tmp/brief t.md" --done D)
refuses "bad harness" "cos-start: unknown harness 'gpt'. Use one of: claude, codex" "${t_args[@]}" --profile trial --harness gpt:x --why trial
refuses "harness, no model" "cos-start: invalid harness spec 'claude': expected harness:model[:effort]" "${t_args[@]}" --harness claude --why trial
refuses "harness, no why" 'cos-start: --harness needs --why "<reason>": the pick and its reason go on the task' "${t_args[@]}" --harness claude:sonnet
for bad in "" "  " $'one\ntwo'; do
  refuses "--why '$bad'" "cos-start: --why takes the reason for the pick on one line: '$bad'" "${t_args[@]}" --harness claude:sonnet --why "$bad"
done
rm -f "$tmp/log"
start t --profile trial >/dev/null || fail "user profile: exited $?"
grep -qF -- "--model claude-sonnet-5-5 --effort high --permission-mode bypassPermissions" "$tmp/log" ||
  fail "user profile: not its harness: $(cat "$tmp/log")"
# Its memory key is ignored: a lead writes no memory of its own.
grep -qF -- "--settings $(guarded '{"skillOverrides":{"other":"off"},"enabledPlugins":{"pstack@cursor-plugins":false}}') --disallowed-tools" "$tmp/log" ||
  fail "user profile: settings $(cat "$tmp/log")"
[[ ! -e $HOME/.config/cos/profiles/trial/memory ]] || fail "user profile: made its memory folder"
grep -qF -- "profile=trial harness=claude:sonnet:high model=claude-sonnet-5-5 effort=high owner=" "$tmp/log" ||
  fail "user profile: no harness, model or effort field: $(cat "$tmp/log")"
# A skill only the launch worktree holds is turned off too, not just those in --repo's checkout.
git -C "$repo" worktree add -q -b feat-w "$repo/.worktrees/feat-w"
mkdir -p "$repo/.worktrees/feat-w/.claude/skills/wtonly"
touch "$repo/.worktrees/feat-w/.claude/skills/wtonly/SKILL.md"
printf 'Worktree skill.\n' >"$tmp/brief w.md"
rm -f "$tmp/log"
start w --profile trial >/dev/null ||
  fail "worktree skill: exited $?"
grep -qF -- "--settings {\"skillOverrides\":{\"other\":\"off\",\"wtonly\":\"off\"}," "$tmp/log" ||
  fail "worktree skill: not turned off: $(cat "$tmp/log")"
printf 'Try fable.\n' >"$tmp/brief u.md"
over="cos-start: claude-fable-5-2 at effort max is over the limits in $HOME/.config/cos/limits.json: claude-fable-*:high; only the human allows more, for one task: ledger ask <task> \"limit_override=claude-fable-*:max claude-fable-5-2 at max: <why>\" --to human"
refuses "harness over the limits" "$over" u --repo "$repo" --branch feat-u --title "Lead u" --brief "$tmp/brief u.md" --done D \
  --profile trial --harness claude:fable:max --why "a hard design"
[[ ! -e $tmp/tasks/u ]] && ! git -C "$repo" rev-parse -q --verify feat-u >/dev/null || fail "harness over the limits: changed state"
rm -f "$tmp/log"
start u --profile trial --harness claude:fable:high --why "a hard design" >/dev/null || fail "harness override: exited $?"
grep -qF -- "--model claude-fable-5-2 --effort high --permission-mode" "$tmp/log" || fail "harness override: $(cat "$tmp/log")"
grep -qF -- "profile=trial harness=claude:fable:high model=claude-fable-5-2 effort=high why=a hard design owner=" "$tmp/log" ||
  fail "harness override: field $(cat "$tmp/log")"
# Only a human's approval of an ask to the human naming the override and its effort allows it, for that task.
printf 'Try fable at xhigh.\n' >"$tmp/brief fx.md"
jq -n '{id: "fx", state: "todo", fields: {limit_override: "claude-fable-*:xhigh"}, history: [{kind: "ask", seq: 5, at: "T",
  to: "human", text: "limit_override=claude-fable-*:xhigh claude-fable-5-2 at xhigh: the design is subtle"}]}' >"$tmp/tasks/fx.json"
refuses "an override no human approved" \
  "cos-start: claude-fable-5-2 at effort xhigh is over the limits in $HOME/.config/cos/limits.json: claude-fable-*:high; only the human allows more, for one task: ledger ask fx \"limit_override=claude-fable-*:xhigh claude-fable-5-2 at xhigh: <why>\" --to human" \
  fx --repo "$repo" --branch feat-fx --title "Lead fx" --brief "$tmp/brief fx.md" --done D --harness claude:fable:xhigh --why "subtle design"
jq '.history += [{kind: "decision", seq: 6, at: "T", by: "human", verdict: "approve", n: 5}]' "$tmp/tasks/fx.json" >"$tmp/fx.new" &&
  mv "$tmp/fx.new" "$tmp/tasks/fx.json"
rm -f "$tmp/log"
start fx --harness claude:fable:xhigh --why "subtle design" >/dev/null || fail "an approved override: exited $?"
grep -qF -- "--model claude-fable-5-2 --effort xhigh --permission-mode" "$tmp/log" || fail "an approved override: $(cat "$tmp/log")"
printf 'Try codex.\n' >"$tmp/brief v.md"
mkdir -p "$HOME/.config/cos/profiles/bare"
printf -- '---\ndescription: Bare.\n---\n## Profile: bare\n' >"$HOME/.config/cos/profiles/bare/PROFILE.md"
rm -f "$tmp/log"
start v --profile bare --harness codex:gpt-6.1-sol --why "a codex trial" >/dev/null || fail "codex harness: exited $?"
grep -qF -- "--model gpt-6.1-sol --effort medium --task-file $tmp/brief v.md --append" "$tmp/log" || fail "codex harness: $(cat "$tmp/log")"
grep -q -e --permission-mode -e --disallowed-tools -e --settings -e COS_TERMS "$tmp/log" && fail "codex harness: a Claude flag: $(cat "$tmp/log")"
# Codex's own memories, shared by every Codex session of the user, are not written by a lead.
grep -qF -- " --config memories.generate_memories=false" "$tmp/log" || fail "codex harness: writes Codex's memories: $(cat "$tmp/log")"
grep -qF -- "sha=$sha profile=bare harness=codex:gpt-6.1-sol:medium model=gpt-6.1-sol effort=medium why=a codex trial owner=" "$tmp/log" ||
  fail "codex harness: field $(cat "$tmp/log")"
cmp -s "$tmp/brief v.terms.md" <(cat "$root/agents/harness/codex.md"; echo; sed 's#CHIEF#me/cos-chief-home#g' "$root/agents/lead.md"; echo '## Profile: bare'; memory_terms) ||
  fail "codex harness: terms not the Codex preface, lead.md and the profile's: $(head -c 300 "$tmp/brief v.terms.md")"
# A Codex lead gets cos's hook on each event it reads through rex-agents launch --config, and no lead without it.
# Codex runs a hook with zsh -c, which reads ~/.zshenv first: the hook names the lead's PATH, so a startup file (here
# bash's BASH_ENV) that puts another cos first does not pick it.
hooks=$(python3 - "$tmp/launch.jsonl" <<'PY'
import json, re, sys
argv = json.loads(open(sys.argv[1]).readlines()[-1])
pairs = [argv[i + 1] for i, a in enumerate(argv[:-1]) if a in ("--config", "--env")]
hooks = {k[len("hooks."):]: json.loads(re.fullmatch(r'\[\{matcher="\*",hooks=\[\{type="command",command=("(?:[^"\\]|\\.)*"),'
                                                     r'timeout=10\}\]\}\]', v).group(1))
         for k, v in (p.split("=", 1) for p in pairs) if k.startswith("hooks.")}
print(json.dumps({"hooks": hooks, "path": next(p[len("PATH="):] for p in pairs if p.startswith("PATH="))}))
PY
)
[[ $(jq -c '.hooks | keys' <<<"$hooks") == '["PostToolUse","PreToolUse","SessionEnd","SessionStart","Stop"]' ]] &&
  [[ $(jq -r '[.hooks[]] | unique | length' <<<"$hooks") == 1 ]] || fail "codex hooks: $hooks"
cmd=$(jq -r .hooks.Stop <<<"$hooks")
[[ $cmd == "PATH="*" cos claim-hook --harness codex || true" ]] || fail "codex hook: $cmd"
echo "export PATH=$tmp/decoy:\$PATH" >"$tmp/startup"
got=$(BASH_ENV=$tmp/startup PATH=/usr/bin:/bin bash -c "${cmd%% cos claim-hook*}; printf %s \"\$PATH\"")
[[ $got == "$(jq -r .path <<<"$hooks")" ]] || fail "codex hook: PATH '$got', want the lead's: $hooks"
touch "$tmp/no-config"
printf 'Try codex hooks.\n' >"$tmp/brief vh.md"
refuses "codex lead, no --config" "cos-start: a Codex lead needs rex-agents launch --config for cos's hooks: update rex-agents" \
  vh --repo "$repo" --branch feat-vh --title "Lead vh" --brief "$tmp/brief vh.md" --done "PR green" --profile bare --harness codex:gpt-6.1-sol --why trial
rm "$tmp/no-config"
# An overlay may hold keys and no terms: the lead's terms end with PROFILE.md's.
mkdir -p "$HOME/.config/cos/profiles/keysonly"
printf -- '---\ndescription: Keys.\n---\n## Profile: keysonly\n' >"$HOME/.config/cos/profiles/keysonly/PROFILE.md"
printf -- '---\npermission_mode: auto\n---\n' >"$HOME/.config/cos/profiles/keysonly/on-claude.md"
printf 'Keys only.\n' >"$tmp/brief ko.md"
rm -f "$tmp/log"
start ko --profile keysonly >/dev/null || fail "keys-only overlay: exited $?"
grep -qF -- "--permission-mode auto --task-file $tmp/brief ko.md" "$tmp/log" || fail "keys-only overlay: launch $(cat "$tmp/log")"
cmp -s "$tmp/brief ko.terms.md" <(cat "$root/agents/harness/claude-code.md"; echo; sed 's#CHIEF#me/cos-chief-home#g' "$root/agents/lead.md"; echo '## Profile: keysonly'; memory_terms) ||
  fail "keys-only overlay: terms $(cat "$tmp/brief ko.terms.md")"
# Terms at the end of a brief (an old rex-agents): a sed that fails on any of the profile's files fails the terms step,
# not only one on its last file.
mkdir -p "$tmp/badsed"
cat >"$tmp/badsed/sed" <<SH
#!/bin/sh
for a; do last=\$a; done
case "\$*:\$last" in *"s#PLUGIN#"*:*/PROFILE.md) echo "sed: PROFILE.md: unreadable" >&2; exit 1 ;; esac
exec $(command -v sed) "\$@"
SH
chmod +x "$tmp/badsed/sed"
printf 'Bad sed.\n' >"$tmp/brief bs.md"
touch "$tmp/old-rex"
err=$(PATH="$tmp/badsed:$PATH" start bs 2>&1 >/dev/null) && fail "profile terms, a failed sed: exited 0"
rm "$tmp/old-rex"
grep -qxF "cos-start: profile-terms failed: sed: PROFILE.md: unreadable" <<<"$err" || fail "profile terms, a failed sed: stderr $err"
# A profile's permission_mode sets the lead's (identities.py records it on the task from the worker's record,
# covered in tests/test_directory.py).
mode_profiles
printf 'Try auto.\n' >"$tmp/brief am.md"
grep -qF -- "--effort medium --permission-mode auto --task-file" <<<"$(start am --profile autolead --dry-run)" ||
  fail "auto profile: dry run $(start am --profile autolead --dry-run)"
rm -f "$tmp/log"
start am --profile autolead >/dev/null || fail "auto profile: exited $?"
grep -qF -- "--effort medium --permission-mode auto --task-file" "$tmp/log" || fail "auto profile: launch $(cat "$tmp/log")"
printf 'Try yolo.\n' >"$tmp/brief bm.md"
refuses "unknown permission mode" "cos-start: profile badmode: unknown permission_mode 'yolo': use one of acceptEdits, auto, bypassPermissions, dontAsk, manual, plan" \
  bm --repo "$repo" --branch feat-bm --title "Lead bm" --brief "$tmp/brief bm.md" --done D --profile badmode
[[ ! -e $tmp/tasks/bm.json ]] && ! git -C "$repo" rev-parse -q --verify feat-bm >/dev/null || fail "unknown permission mode: changed state"

# Every start with no --profile runs the lead: --profile default refuses, and COS_DEFAULT_PROFILE changes nothing.
printf 'Default profile.\n' >"$tmp/brief dp.md"
dp_args=(dp --repo "$repo" --branch feat-dp --title "Lead dp" --brief "$tmp/brief dp.md" --done D)
refuses "--profile default" "cos-start: --profile default is gone: every lead runs the lead profile, so omit --profile; for small work pass a lower effort with --harness" \
  "${dp_args[@]}" --profile default
# A new task's --profile poteto-sol refuses too: it would launch Codex with no --why. --recover keeps it (below).
refuses "--profile poteto-sol" "cos-start: profile poteto-sol is gone: pass --harness codex:gpt-6.2-sol:high --why <reason>" \
  "${dp_args[@]}" --profile poteto-sol
[[ ! -e $tmp/tasks/dp ]] || fail "--profile default: made the task"
lead_dry=$(start dp --dry-run) || fail "lead dry run: exited $?"
[[ $(COS_DEFAULT_PROFILE=tester start dp --dry-run) == "$lead_dry" ]] || fail "COS_DEFAULT_PROFILE: not ignored"
[[ $(start dp --profile lead --dry-run) == "$lead_dry" ]] || fail "--profile lead: not a start with no --profile"
# An old name of the lead starts the lead and records its name.
[[ $(start dp --profile poteto --dry-run) == "$lead_dry" ]] || fail "--profile poteto: not the lead"
grep -qF -- "profile=lead harness=claude:fable:high model=claude-fable-5-2 effort=high why=trial owner=" <<<"$(start dp --harness claude:fable:high --why trial --dry-run)" ||
  fail "lead: --harness did not override its harness"

# The lead on a Codex harness takes its Codex overlay; a Codex profile with inline files requires the
# developer-instruction channel, even with a legacy brief.
export CODEX_HOME="$tmp/codex settings"
codex_plugin
printf '%s\n' "$repo" >"$tmp/plugin-cwd"
printf 'Try Sol.\n' >"$tmp/brief sol.md"
sed 's/CHIEF/old\/chief/g' "$root/agents/lead.md" >>"$tmp/brief sol.md"
cp "$tmp/brief sol.md" "$tmp/legacy-sol.md"
sol=(--harness codex:gpt-6.2-sol:high --why sol)
sol_args=(sol --repo "$repo" --branch feat-sol --title "Lead sol" --brief "$tmp/brief sol.md" --done D "${sol[@]}")
printf '{"installed":[]}\n' >"$tmp/codex-plugins.json"
refuses "Sol, no plugin" "cos-start: profile lead needs the installed and enabled Codex plugin pstack@pstack-claude" "${sol_args[@]}"
printf '{"installed":[{"pluginId":"pstack@pstack-claude","version":"0.9","enabled":true}]}\n' >"$tmp/codex-plugins.json"
refuses "Sol, --account" "cos-start: --account picks a Claude Code account: a codex lead takes none" "${sol_args[@]}" --account work
touch "$tmp/old-rex"
refuses "Sol, old rex" "cos-start: profile lead needs rex-agents launch --append-system-prompt-file: update rex-agents" "${sol_args[@]}"
[[ ! -e $tmp/tasks/sol && ! -e $repo/.worktrees/feat-sol ]] || fail "Sol refusals changed state"
rm "$tmp/old-rex"
sol_worktree="$repo/.worktrees/feat-sol"
git -C "$repo" worktree add -q -b feat-sol "$sol_worktree"
printf '%s\n' "$sol_worktree" >"$tmp/plugin-cwd"
start sol "${sol[@]}" --dry-run >/dev/null || fail "Sol profile: dry run exited $?"
[[ ! -e $tmp/log && ! -e $tmp/tasks/sol ]] || fail "Sol dry run changed state"
start sol "${sol[@]}" >/dev/null || fail "Sol profile: exited $?"
grep -qF -- "--model gpt-6.2-sol --effort high --task-file $tmp/brief sol.md --append-system-prompt-file $tmp/brief sol.terms.md" "$tmp/log" ||
  fail "Sol: missing developer instructions: $(cat "$tmp/log")"
grep -q -e --permission-mode -e --disallowed-tools -e --settings -e COS_TERMS "$tmp/log" && fail "Sol: got a Claude flag"
grep -qF -- "--env CODEX_HOME=$CODEX_HOME" "$tmp/log" || fail "Sol: lost the caller's Codex configuration"
grep -qF -- "profile=lead harness=codex:gpt-6.2-sol:high model=gpt-6.2-sol effort=high why=sol owner=" "$tmp/log" ||
  fail "Sol: missing ledger fields: $(cat "$tmp/log")"
grep -qxF -- '## Lead terms' "$tmp/brief sol.terms.md" || fail "Sol: missing shared lead terms"
[[ $(grep -cxF -- "$profile_heading" "$tmp/brief sol.terms.md") == 1 ]] || fail "Sol: profile heading not once"
grep -q '^Work in poteto-mode' "$tmp/brief sol.terms.md" || fail "Sol: missing the Codex overlay's terms"
grep -q -e '^You work in poteto-mode' -e '^codex_plugin:' -e '^inline:' -e PLUGIN "$tmp/brief sol.terms.md" &&
  fail "Sol: the Claude terms, a frontmatter line or a placeholder in the terms"
grep -qF -- "$sol_skill" "$tmp/brief sol.terms.md" || fail "Sol: missing Codex plugin path"
cmp -s <(tail -n "$((3 + $(grep -c '^' "$tmp/memory.md")))" "$tmp/brief sol.terms.md") <(printf "Pstack skill.\n\nCodex adapter.\n"; memory_terms) ||
  fail "Sol: inlined files out of order"
cmp -s "$tmp/brief sol.md" "$tmp/legacy-sol.md" || fail "Sol: changed the legacy brief"
# cos terms renders, from the fields cos start records, the terms cos start wrote: the lead on Codex, then on Claude
# Code. The stub ledger keeps a task's fields once its tasks/<task>.json exists.
git -C "$repo" worktree add -q -b feat-tx "$repo/.worktrees/feat-tx"
printf '%s\n' "$repo/.worktrees/feat-tx" >"$tmp/plugin-cwd"
for t in tx tc; do
  printf 'Check the terms.\n' >"$tmp/brief $t.md"
  jq -n --arg t "$t" '{id: $t, state: "todo", fields: {}, history: []}' >"$tmp/tasks/$t.json"
done
start tx "${sol[@]}" >/dev/null || fail "terms on Codex: exited $?"
[[ $(jq -r '"\(.fields.profile) \(.fields.harness)"' "$tmp/tasks/tx.json") == "lead codex:gpt-6.2-sol:high" ]] ||
  fail "terms on Codex: fields $(jq -c .fields "$tmp/tasks/tx.json")"
same_terms tx "$tmp/brief tx.terms.md" || fail "terms on Codex: cos terms renders other terms: $(hook tx 0123456789abcdef)"
unset CODEX_HOME
start tc >/dev/null || fail "terms on Claude Code: exited $?"
[[ $(jq -r '"\(.fields.profile) \(.fields.harness)"' "$tmp/tasks/tc.json") == "lead claude:opus:medium" ]] ||
  fail "terms on Claude Code: fields $(jq -c .fields "$tmp/tasks/tc.json")"
grep -qF -- "--env COS_TERMS=$(digest "$tmp/brief tc.terms.md") " "$tmp/log" || fail "terms on Claude Code: launched without its digest"
same_terms tc "$tmp/brief tc.terms.md" || fail "terms on Claude Code: cos terms renders other terms: $(hook tc 0123456789abcdef)"
printf 'State root.\n' >"$tmp/brief ts.md"
COS_STATE="$tmp/state root" start ts >/dev/null || fail "state root: exited $?"
grep -qF -- "--env COS_STATE=$tmp/state root " "$tmp/log" || fail "state root: the lead lost the caller's COS_STATE: $(cat "$tmp/log")"
grep -qF -- "Edit(/$tmp/state root/memory/**)" "$tmp/log" ||
  fail "state root: deny rule not under it: $(cat "$tmp/log")"

touch "$tmp/old-rex" "$tmp/launch-down"
printf 'Old rex.\n' >"$tmp/brief d.md"
rm -f "$tmp/log"
err=$(start d --code-mode 2>&1 >/dev/null) && fail "old rex launch down: exited 0"
grep -qxF "cos-start: rex-agents launch lacks --append-system-prompt-file: the terms go at the end of the brief" <<<"$err" ||
  fail "old rex: stderr $err"
rm "$tmp/launch-down"
start d --code-mode >/dev/null 2>&1 || fail "old rex rerun: exited $?"
grep -q -- --append-system-prompt-file "$tmp/log" && fail "old rex: passed the flag: $(cat "$tmp/log")"
[[ ! -e "$tmp/brief d.terms.md" ]] || fail "old rex: wrote a terms file"
head -1 "$tmp/brief d.md" | grep -qxF 'Old rex.' || fail "old rex: brief lost its text"
[[ $(grep -c 'the Reason address `me/cos-chief-home`' "$tmp/brief d.md") == 1 ]] || fail "old rex: lead terms not once"
ends_with_addendum "$tmp/brief d.md" brief || fail "old rex: brief $(cat "$tmp/brief d.md")"
rm "$tmp/old-rex"
: >"$tmp/workers"
echo todo >"$tmp/tasks/d"
rm -f "$tmp/log"
start d --code-mode >/dev/null || fail "old brief rerun: exited $?"
grep -q -- --append-system-prompt-file "$tmp/log" && fail "old brief rerun: passed the flag: $(cat "$tmp/log")"
[[ ! -e "$tmp/brief d.terms.md" && $(grep -c '^## Terms' "$tmp/brief d.md") == 1 ]] ||
  fail "old brief rerun: terms moved or doubled"
grep -q -e COS_TERMS -e 'cos terms' "$tmp/log" && fail "old brief rerun: a terms reload with no terms file: $(cat "$tmp/log")"

echo "cos-start-profiles: ok"
