#!/usr/bin/env bash
. "$(dirname "$0")/cos-start.bash"
seed_ledgers
chief_tab
# The accounts tests/cos-start-launch.sh makes: Sol, --account below names one that exists.
accounts

# --harness overrides the lead's harness for one launch, with --why.
spec 'Try it.' >"$tmp/brief t.md"
t_args=(t --repo "$repo" --branch feat-t --title "Lead t" --brief "$tmp/brief t.md" --done D)
refuses "bad harness" "cos-start: unknown harness 'gpt'. Use one of: claude, codex" "${t_args[@]}" --harness gpt:x --why trial
refuses "harness, no model" "cos-start: invalid harness spec 'claude': expected harness:model[:effort]" "${t_args[@]}" --harness claude --why trial
refuses "harness, no why" 'cos-start: --harness needs --why "<reason>": the pick and its reason go on the task' "${t_args[@]}" --harness claude:sonnet
for bad in "" "  " $'one\ntwo'; do
  refuses "--why '$bad'" "cos-start: --why takes the reason for the pick on one line: '$bad'" "${t_args[@]}" --harness claude:sonnet --why "$bad"
done
spec 'Try fable.' >"$tmp/brief u.md"
over="cos-start: claude-fable-5-2 at effort max is over the limits in $HOME/.config/cos/limits.json: claude-fable-*:high; only the human allows more, for one task: ledger ask <task> \"limit_override=claude-fable-*:max claude-fable-5-2 at max: <why>\" --to human"
refuses "harness over the limits" "$over" u --repo "$repo" --branch feat-u --title "Lead u" --brief "$tmp/brief u.md" --done D \
  --harness claude:fable:max --why "a hard design"
[[ ! -e $tmp/tasks/u ]] && ! git -C "$repo" rev-parse -q --verify feat-u >/dev/null || fail "harness over the limits: changed state"
rm -f "$tmp/log"
start u --harness claude:fable:high --why "a hard design" >/dev/null || fail "harness override: exited $?"
grep -qF -- "--model claude-fable-5-2 --effort high --permission-mode" "$tmp/log" || fail "harness override: $(cat "$tmp/log")"
grep -qF -- " harness=claude:fable:high model=claude-fable-5-2 effort=high why=a hard design done_items=1 owner=" "$tmp/log" ||
  fail "harness override: field $(cat "$tmp/log")"
# Only a human's approval of an ask to the human naming the override and its effort allows it, for that task.
spec 'Try fable at xhigh.' >"$tmp/brief fx.md"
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
# A Codex lead needs pstack's Codex plugin, which a stub codex reports from the folder the lead launches in.
export CODEX_HOME="$tmp/codex settings"
codex_plugin
printf '{"installed":[{"pluginId":"pstack@pstack-claude","version":"0.9","enabled":true}]}\n' >"$tmp/codex-plugins.json"
git -C "$repo" worktree add -q -b feat-v "$repo/.worktrees/feat-v"
printf '%s\n' "$repo/.worktrees/feat-v" >"$tmp/plugin-cwd"
spec 'Try codex.' >"$tmp/brief v.md"
rm -f "$tmp/log"
start v --harness codex:gpt-6.1-sol --why "a codex trial" >/dev/null || fail "codex harness: exited $?"
grep -qF -- "--model gpt-6.1-sol --effort medium --task-file $tmp/brief v.md --append" "$tmp/log" || fail "codex harness: $(cat "$tmp/log")"
grep -q -e --permission-mode -e --disallowed-tools -e --settings -e COS_TERMS "$tmp/log" && fail "codex harness: a Claude flag: $(cat "$tmp/log")"
# Codex's own memories, shared by every Codex session of the user, are not written by a lead.
grep -qF -- " --config memories.generate_memories=false" "$tmp/log" || fail "codex harness: writes Codex's memories: $(cat "$tmp/log")"
grep -qF -- "sha=$sha evidence_shape=2 harness=codex:gpt-6.1-sol:medium model=gpt-6.1-sol effort=medium why=a codex trial done_items=1 owner=" "$tmp/log" ||
  fail "codex harness: field $(cat "$tmp/log")"
cmp -s "$tmp/brief v.terms.md" <(lead_terms me/cos-chief-home codex) ||
  fail "codex harness: terms not the Codex preface, lead.md and the lead's on Codex: $(head -c 300 "$tmp/brief v.terms.md")"
# A Codex lead gets cos's hook on each event it reads through rex-agents launch --config, and no lead without it.
# Codex runs a hook with zsh -c, which reads ~/.zshenv first: the hook names the lead's PATH, so a startup file (here
# bash's BASH_ENV) that puts another cos first does not pick it.
hooks=$(python3.13 - "$tmp/launch.jsonl" <<'PY'
import json, sys, tomllib
argv = json.loads(open(sys.argv[1]).readlines()[-1])
pairs = [argv[i + 1] for i, a in enumerate(argv[:-1]) if a in ("--config", "--env")]
configs = {k[len("hooks."):]: tomllib.loads("value=" + v)["value"]
           for k, v in (p.split("=", 1) for p in pairs) if k.startswith("hooks.")}
for event, groups in configs.items():
    assert len(groups) == 1 and groups[0]["matcher"] == "*"
    assert all(set(h) == {"type", "command", "timeout"} and h["type"] == "command" and h["timeout"] == 10
               for h in groups[0]["hooks"])
    assert len(groups[0]["hooks"]) == (2 if event == "SessionStart" else 1)
hooks = {event: [h["command"] for h in groups[0]["hooks"]] for event, groups in configs.items()}
assert len({hooks[e][0] for e in hooks}) == 1
print(json.dumps({"hooks": hooks, "path": next(p[len("PATH="):] for p in pairs if p.startswith("PATH="))}))
PY
)
[[ $(jq -c '.hooks | keys' <<<"$hooks") == '["PostToolUse","PreToolUse","SessionEnd","SessionStart"]' ]] &&
  [[ $(jq -r '[(.hooks.SessionStart | length), (.hooks.SessionStart[1] | contains("ledger _hook session-start --channel-only"))] | @json' <<<"$hooks") == '[2,true]' ]] || fail "codex hooks: $hooks"
cmd=$(jq -r '.hooks.PreToolUse[0]' <<<"$hooks")
[[ $cmd == "PATH="*" cos claim-hook --harness codex || true" ]] || fail "codex hook: $cmd"
echo "export PATH=$tmp/decoy:\$PATH" >"$tmp/startup"
got=$(BASH_ENV=$tmp/startup PATH=/usr/bin:/bin bash -c "${cmd%% cos claim-hook*}; printf %s \"\$PATH\"")
[[ $got == "$(jq -r .path <<<"$hooks")" ]] || fail "codex hook: PATH '$got', want the lead's: $hooks"
export COS_TEST_SOURCE="${root%/cos}" COS_TEST_EXPECT_ACTOR=v
mkdir -p "$LEDGER_DIR" "$tmp/other-ledger"
mv "$LEDGER_DIR/events.jsonl" "$tmp/saved-events.jsonl"
PYTHONPATH="$COS_TEST_SOURCE" LEDGER_AS=driver python3.13 -c 'from cos.ledger.cli import main; main(["post", "right ledger"])'
PYTHONPATH="$COS_TEST_SOURCE" LEDGER_DIR="$tmp/other-ledger" LEDGER_AS=driver python3.13 -c 'from cos.ledger.cli import main; main(["post", "wrong ledger"])'
printf 'export LEDGER_DIR=%q LEDGER_AS=other\n' "$tmp/other-ledger" >"$tmp/startup"
cmd=$(jq -r '.hooks.SessionStart[1]' <<<"$hooks")
got=$(BASH_ENV=$tmp/startup bash -c "$cmd" <<< '{}')
[[ $got == *'right ledger'* && $got != *'wrong ledger'* ]] || fail "codex ledger hook: $got"
mv "$tmp/saved-events.jsonl" "$LEDGER_DIR/events.jsonl"
touch "$tmp/no-config"
printf '%s\n' "$repo" >"$tmp/plugin-cwd"
spec 'Try codex hooks.' >"$tmp/brief vh.md"
refuses "codex lead, no --config" "cos-start: a Codex lead needs rex-agents launch --config for cos's hooks: update rex-agents" \
  vh --repo "$repo" --branch feat-vh --title "Lead vh" --brief "$tmp/brief vh.md" --done "PR green" --harness codex:gpt-6.1-sol --why trial
rm "$tmp/no-config"
# Terms at the end of a brief (an old rex-agents): a sed that fails on the overlay fails the terms step, though the
# sed on LEAD.md after it would succeed. Its other calls run the sed after its own directory, which it takes off PATH
# (cos/shims/next-path.sh): the path `command -v sed` prints may be a shim that searches PATH again and finds this stub.
mkdir -p "$tmp/badsed"
cat >"$tmp/badsed/sed" <<SH
#!/bin/sh
for a; do last=\$a; done
case "\$*:\$last" in *"s#PLUGIN#"*:*/on-claude.md) echo "sed: on-claude.md: unreadable" >&2; exit 1 ;; esac
. "$root/shims/next-path.sh"
exec "\$bin" "\$@"
SH
chmod +x "$tmp/badsed/sed"
spec 'Bad sed.' >"$tmp/brief bs.md"
touch "$tmp/old-rex"
err=$(PATH="$tmp/badsed:$PATH" start bs 2>&1 >/dev/null) && fail "profile terms, a failed sed: exited 0"
rm "$tmp/old-rex"
grep -qxF "cos-start: profile-terms failed: sed: on-claude.md: unreadable" <<<"$err" || fail "profile terms, a failed sed: stderr $err"
# The lead on a Codex harness takes its Codex overlay, whose inline files require the developer-instruction channel,
# even with a legacy brief.
spec 'Try Sol.' >"$tmp/brief sol.md"
sed 's/CHIEF/old\/chief/g' "$root/agents/lead.md" >>"$tmp/brief sol.md"
cp "$tmp/brief sol.md" "$tmp/legacy-sol.md"
sol=(--harness codex:gpt-6.2-sol:high --why sol)
sol_args=(sol --repo "$repo" --branch feat-sol --title "Lead sol" --brief "$tmp/brief sol.md" --done D "${sol[@]}")
printf '{"installed":[]}\n' >"$tmp/codex-plugins.json"
refuses "Sol, no plugin" "cos-start: the lead needs the installed and enabled Codex plugin pstack@pstack-claude" "${sol_args[@]}"
printf '{"installed":[{"pluginId":"pstack@pstack-claude","version":"0.9","enabled":true}]}\n' >"$tmp/codex-plugins.json"
refuses "Sol, --account" "cos-start: --account picks a Claude Code account: a codex lead takes none" "${sol_args[@]}" --account work
touch "$tmp/old-rex"
refuses "Sol, old rex" "cos-start: a Codex lead needs rex-agents launch --append-system-prompt-file: update rex-agents" "${sol_args[@]}"
[[ ! -e $tmp/tasks/sol && ! -e $repo/.worktrees/feat-sol ]] || fail "Sol refusals changed state"
rm "$tmp/old-rex"
sol_worktree="$repo/.worktrees/feat-sol"
# A dry run whose worktree is not made yet lists the plugins from the nearest folder that exists.
printf '%s\n' "$repo" "$repo/.worktrees" >"$tmp/plugin-cwd"
[[ -d $repo/.worktrees && ! -e $sol_worktree ]] || fail "Sol: want .worktrees and no worktree yet"
unmade=$(start sol "${sol[@]}" --dry-run) || fail "Sol: dry run before its worktree exited $?"
git -C "$repo" worktree add -q -b feat-sol "$sol_worktree"
printf '%s\n' "$sol_worktree" >"$tmp/plugin-cwd"
made=$(start sol "${sol[@]}" --dry-run) || fail "Sol: dry run exited $?"
[[ $unmade == "$made" ]] || fail "Sol: dry run before its worktree printed
$unmade
and after it
$made"
[[ ! -e $tmp/log && ! -e $tmp/tasks/sol ]] || fail "Sol dry run changed state"
start sol "${sol[@]}" >/dev/null || fail "Sol: exited $?"
grep -qF -- "--model gpt-6.2-sol --effort high --task-file $tmp/brief sol.md --append-system-prompt-file $tmp/brief sol.terms.md" "$tmp/log" ||
  fail "Sol: missing developer instructions: $(cat "$tmp/log")"
grep -q -e --permission-mode -e --disallowed-tools -e --settings -e COS_TERMS "$tmp/log" && fail "Sol: got a Claude flag"
grep -qF -- "--env CODEX_HOME=$CODEX_HOME" "$tmp/log" || fail "Sol: lost the caller's Codex configuration"
grep -qF -- " harness=codex:gpt-6.2-sol:high model=gpt-6.2-sol effort=high why=sol done_items=1 owner=" "$tmp/log" ||
  fail "Sol: missing ledger fields: $(cat "$tmp/log")"
grep -qxF -- '## Lead terms' "$tmp/brief sol.terms.md" || fail "Sol: missing shared lead terms"
[[ $(grep -cxF -- "$lead_heading" "$tmp/brief sol.terms.md") == 1 ]] || fail "Sol: lead heading not once"
grep -q '^Work in poteto-mode' "$tmp/brief sol.terms.md" || fail "Sol: missing the Codex overlay's terms"
grep -q -e '^You work in poteto-mode' -e '^codex_plugin:' -e '^inline:' -e PLUGIN "$tmp/brief sol.terms.md" &&
  fail "Sol: the Claude terms, a frontmatter line or a placeholder in the terms"
grep -qF -- "$sol_skill" "$tmp/brief sol.terms.md" || fail "Sol: missing Codex plugin path"
cmp -s <(tail -n "$((3 + $(grep -c '^' "$tmp/memory.md")))" "$tmp/brief sol.terms.md") <(printf "Pstack skill.\n\nCodex adapter.\n"; memory_terms) ||
  fail "Sol: inlined files out of order"
cmp -s "$tmp/brief sol.md" "$tmp/legacy-sol.md" || fail "Sol: changed the legacy brief"
# cos terms renders, from the fields cos start records, the terms cos start wrote: the lead on Codex, then on Claude
# Code. The stub ledger keeps a task's fields once its tasks/<task>.json exists; a start records no profile field.
git -C "$repo" worktree add -q -b feat-tx "$repo/.worktrees/feat-tx"
printf '%s\n' "$repo/.worktrees/feat-tx" >"$tmp/plugin-cwd"
for t in tx tc; do
  spec 'Check the terms.' >"$tmp/brief $t.md"
  jq -n --arg t "$t" '{id: $t, state: "todo", fields: {}, history: []}' >"$tmp/tasks/$t.json"
done
# A packaged build's stamp is distinct from its release tag; the checkout itself has no stamp.
stamped="$tmp/stamped cos"
cp -R "$root" "$stamped"
printf '__version__ = "0.21.0"\n__commit__ = "74be0dd"\n' >"$stamped/__init__.py"
root="$stamped" start tx "${sol[@]}" >/dev/null || fail "terms on Codex: exited $?"
[[ $(jq -r '[.fields.sha, .fields.cos_build, .fields.terms_digest] | join(" ")' "$tmp/tasks/tx.json") == \
  "cos-0.21.0 74be0dd $(digest "$tmp/brief tx.terms.md")" ]] ||
  fail "terms on Codex: missing stamped build or terms digest: $(jq -c .fields "$tmp/tasks/tx.json")"
[[ $(jq -r '"\(.fields.profile // "none") \(.fields.harness)"' "$tmp/tasks/tx.json") == "none codex:gpt-6.2-sol:high" ]] ||
  fail "terms on Codex: fields $(jq -c .fields "$tmp/tasks/tx.json")"
same_terms tx "$tmp/brief tx.terms.md" || fail "terms on Codex: cos terms renders other terms: $(hook tx 0123456789abcdef)"
unset CODEX_HOME
start tc >/dev/null || fail "terms on Claude Code: exited $?"
[[ $(jq -r '"\(.fields.profile // "none") \(.fields.harness)"' "$tmp/tasks/tc.json") == "none claude:opus:low" ]] ||
  fail "terms on Claude Code: fields $(jq -c .fields "$tmp/tasks/tc.json")"
grep -qF -- "--env COS_TERMS=$(digest "$tmp/brief tc.terms.md") " "$tmp/log" || fail "terms on Claude Code: launched without its digest"
same_terms tc "$tmp/brief tc.terms.md" || fail "terms on Claude Code: cos terms renders other terms: $(hook tc 0123456789abcdef)"
# With no --harness, the lead runs on its repo's entry in leads.json, by the repo's origin, and records it.
spec 'Per repo.' >"$tmp/brief tl.md"
jq -n '{id: "tl", state: "todo", fields: {}, history: []}' >"$tmp/tasks/tl.json"
mkdir -p "$HOME/.config/cos"
printf '{"version": 1, "harness": {"o/r": "claude:sonnet:medium", "*": "claude:haiku:high"}}' >"$HOME/.config/cos/leads.json"
git -C "$repo" remote add origin git@github.com:o/r.git
start tl >/dev/null || fail "leads.json: exited $?"
git -C "$repo" remote remove origin
rm "$HOME/.config/cos/leads.json"
[[ $(jq -r '"\(.fields.harness) \(.fields.model) \(.fields.effort)"' "$tmp/tasks/tl.json") == "claude:sonnet:medium claude-sonnet-5-5 medium" ]] ||
  fail "leads.json: fields $(jq -c .fields "$tmp/tasks/tl.json")"
spec 'State root.' >"$tmp/brief ts.md"
COS_STATE="$tmp/state root" start ts >/dev/null || fail "state root: exited $?"
grep -qF -- "--env COS_STATE=$tmp/state root " "$tmp/log" || fail "state root: the lead lost the caller's COS_STATE: $(cat "$tmp/log")"
grep -qF -- "Edit(/$tmp/state root/memory/**)" "$tmp/log" ||
  fail "state root: deny rule not under it: $(cat "$tmp/log")"

touch "$tmp/old-rex" "$tmp/launch-down"
spec 'Old rex.' >"$tmp/brief d.md"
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
grep -qxF 'ledger set d --if launch_pending=unknown unknown state=active cos_build=unknown terms_digest=unknown launch_pending=' "$tmp/log" ||
  fail "old brief rerun: attributed embedded terms: $(cat "$tmp/log")"

echo "cos-start-harness: ok"
