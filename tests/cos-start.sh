#!/usr/bin/env bash
# Covers: cos-start refusing bad input before any change; --dry-run printing
# the commands a fresh start runs and running none; a full start (task, one
# worktree, fields, lead terms with the chief's address, launch in the chief's
# session); a failed launch reported on the task, then a rerun that finishes
# with one task, one worktree and one worker; a rerun with a live worker doing
# nothing; refusing a started task with no worker; COS_LEAD_CONFIG; and
# --recover: refusals, the brief it writes, a failed launch rerun once, and a
# PR read with its owner's gh token; --code-mode on a fresh start, a rerun and
# --recover; the terms in a file passed as --append-system-prompt-file, and at
# the end of the brief when rex-agents lacks that flag or the brief holds them;
# the lead's git refusing `git stash` through the shim on its PATH, and its gh
# running as the account that owns the repo's origin; no other task's lesson,
# from any ledger or distill's outcomes, in a lead's brief or terms; --profile
# on a fresh start, a rerun and --recover, refused for an unknown profile and
# for one whose plugin the lead's Claude Code has not installed.
set -euo pipefail
# A chief's shell exports these; no test may inherit them (make test leaks them on purpose).
unset COS_CHIEF_TOKEN LEDGER_DIR LEDGER_AS
# A lead's shell has an installed cos's shims first on PATH, whose git refuses the
# `git stash` this test sets up with: drop them; the test adds its own shims.
PATH=$(printf '%s\n' "$PATH" | tr : '\n' | grep -v '/cos/shims$' | paste -sd : -)

root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/cos-start-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
trap 'rm -rf "$tmp"' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

# Stubs log every call that changes something to $tmp/log. ledger keeps one
# file per task under $tmp/tasks, and ledger-down makes show fail; rex-agents lists the names in $tmp/workers,
# and launch-down makes its launch fail; launch --help lists --append-system-prompt-file
# unless $tmp/old-rex exists; resume reopens a worker only while $tmp/resumable exists. A task
# kept as <id>.json is shown whole, and set and say update it.
mkdir -p "$tmp/bin" "$tmp/tasks" "$tmp/home/.reason/bin"
cat >"$tmp/bin/ledger" <<'SH'
#!/bin/sh
case "$1" in
  new) [ "$2 $4" = "--lead --" ] || exit 2
       [ -e "$STUB/tasks/$5" ] && { echo "ledger: Task $5 exists." >&2; exit 1; }
       echo todo >"$STUB/tasks/$5" ;;
  show) [ -e "$STUB/ledger-down" ] && exit 1
        [ -e "$STUB/tasks/$3.json" ] && { cat "$STUB/tasks/$3.json"; exit 0; }
        [ -e "$STUB/tasks/$3" ] || { echo '{"error": "unknown_task"}' >&2; exit 1; }
        printf '{"state":"%s"}\n' "$(cat "$STUB/tasks/$3")"; exit 0 ;;
esac
echo "ledger $*" >>"$STUB/log"
f="$STUB/tasks/$2.json"
[ -e "$f" ] || exit 0
case "$1" in
  set) shift 2
       for kv in "$@"; do
         jq --arg k "${kv%%=*}" --arg v "${kv#*=}" '.fields[$k] = $v' "$f" >"$f.new" && mv "$f.new" "$f"
       done ;;
  say) jq --arg t "$3" '.history += [{kind: "say", seq: 99, at: "T", actor: "driver", text: $t}]' "$f" >"$f.new" &&
         mv "$f.new" "$f" ;;
esac
SH
cat >"$tmp/bin/wt-impl" <<'SH'
#!/bin/sh
echo "wt-impl $* in $PWD" >>"$STUB/log"
wt="$PWD/.worktrees/$1"
[ -d "$wt" ] || git worktree add -q -b "$1" "$wt" >&2 || exit 1
echo "$wt"
SH
cat >"$tmp/bin/rex-agents" <<'SH'
#!/bin/sh
# status --all lists $STUB/workers, "<name> [<owner hash>]" lines; launch and
# resume add one owned by the calling conversation.
me=$(printf '%s' "claude-code:${CLAUDE_CODE_SESSION_ID:-}" | shasum -a 256 | cut -c 1-16)
if [ "$1" = status ]; then
  jq -Rn '{workers: [inputs | split(" ") | {name: .[0], owner: (.[1] // "")}]}' "$STUB/workers"; exit
fi
if [ "$1 $2" = "launch --help" ]; then
  echo "  --task-file PATH"
  [ -e "$STUB/old-rex" ] || echo "  --append-system-prompt-file FILE"
  exit
fi
echo "rex-agents $*" >>"$STUB/log"
if [ "$1" = resume ]; then
  echo "resume as ${CLAUDE_CODE_SESSION_ID:-}" >>"$STUB/resumed-as"
  [ -e "$STUB/resumable" ] || { echo "rex-agents: No record for worker $3 at /x/$3.json; yours: none" >&2; exit 1; }
  echo "$3 $me" >>"$STUB/workers"; exit 0
fi
[ -e "$STUB/launch-down" ] && { echo "rex-agents: error: Rex is down" >&2; exit 1; }
while [ $# -gt 0 ]; do
  [ "$1" = --name ] && echo "$2 $me" >>"$STUB/workers"
  [ "$1" = --env ] && printf '%s\n' "$2" >>"$STUB/env"
  shift
done
echo '{"name": "x"}'
SH
# gh: with $tmp/owner-only, only the owner o's token (owner-tok) reads a PR;
# `gh auth token --user o` prints it while $tmp/owner-login exists. A last
# argument `tok` prints the GH_TOKEN it runs with.
cat >"$tmp/bin/gh" <<'SH'
#!/bin/sh
[ $# -eq 0 ] && { echo "gh help"; exit; }
for a; do :; done
[ "$a" = tok ] && { echo "tok=${GH_TOKEN:-}"; exit; }
if [ "$1 $2" = "auth token" ]; then
  [ "$3 $4" = "--user o" ] && [ -e "$STUB/owner-login" ] && echo owner-tok
  exit
fi
if [ -e "$STUB/owner-only" ] && [ "${GH_TOKEN:-}" != owner-tok ]; then
  echo "GraphQL: Could not resolve to a Repository" >&2; exit 1
fi
[ "$1 $2" = "pr view" ] && echo OPEN
SH
cat >"$tmp/home/.reason/bin/reason-network" <<'SH'
#!/bin/sh
[ "$1 $2" = "who --json" ] && echo '{"sessions": [{"address": "me/other"},
  {"address": "me/cos-chief-home", "is_me": true}]}'
SH
chmod +x "$tmp/bin/"* "$tmp/home/.reason/bin/reason-network"
: >"$tmp/workers"
export PATH="$tmp/bin:$PATH" STUB="$tmp" HOME="$tmp/home" LEDGER_DIR="$tmp/state/cos-chief"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
unset GIT_DIR GIT_WORK_TREE COS_LEAD_CONFIG CLAUDE_CONFIG_DIR CODEX_THREAD_ID COS_CHIEF_TOKEN
# The task's owner field records the conversation that launched the lead.
export CLAUDE_CODE_SESSION_ID=chief-conv

repo="$tmp/my repo"
git init -q -b main "$repo"
git -C "$repo" -c user.name=t -c user.email=t@t commit -q --allow-empty -m init
printf 'Do the thing.\n' >"$tmp/brief a.md"
printf 'Do the other thing.\n' >"$tmp/brief b.md"
# cos start records the cos version as the task's sha.
sha=cos-$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$root/__init__.py")
[[ $sha =~ ^cos-[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "no cos version: $sha"

# start <lead> [args]: cos-start with lead <lead> on branch feat-<lead>.
start() {
  local lead=$1; shift
  "$root/bin/cos-start" "$lead" --repo "$repo" --branch "feat-$lead" --title "Lead $lead" \
    --brief "$tmp/brief $lead.md" --done "PR green, 0 threads" "$@"
}
# refuses <label> <stderr> <cos-start args>: exit 1 with that stderr, no change.
refuses() {
  local label=$1 want=$2 got status=0; shift 2
  rm -f "$tmp/log"
  got=$("$root/bin/cos-start" "$@" 2>&1 >/dev/null) || status=$?
  [[ $status -eq 1 ]] || fail "$label: exited $status"
  [[ $got == "$want" ]] || fail "$label: stderr '$got', want '$want'"
  [[ ! -e $tmp/log ]] || fail "$label: ran $(cat "$tmp/log")"
}
worktrees() { git -C "$repo" worktree list | wc -l | tr -d ' '; }

ok_args=(--repo "$repo" --branch feat-a --title T --brief "$tmp/brief a.md" --done D)
for bad in bad_name Upper -dash; do
  refuses "bad name $bad" "cos-start: lead name must be 1-64 lowercase letters, digits and hyphens: '$bad'" "$bad" "${ok_args[@]}"
done
touch "$tmp/ledger-down"
refuses "ledger down" "cos-start: ledger show a failed" a "${ok_args[@]}"
rm "$tmp/ledger-down"
refuses "no brief" "cos-start: no brief file: $tmp/nope.md" a --repo "$repo" --branch feat-a --title T --brief "$tmp/nope.md" --done D
for bad in list rm done prune; do
  refuses "branch $bad" "cos-start: branch name is a wt-impl subcommand: $bad" a --repo "$repo" --branch "$bad" --title T --brief "$tmp/brief a.md" --done D
done
printf 'my notes\n' >"$tmp/brief a.terms.md"
refuses "foreign terms file" "cos-start: $tmp/brief a.terms.md exists without the lead terms: move it" a "${ok_args[@]}"
rm "$tmp/brief a.terms.md"
refuses "not a repo" "cos-start: not a git repo: $tmp/home" a --repo "$tmp/home" --branch feat-a --title T --brief "$tmp/brief a.md" --done D
usage=$("$root/bin/cos-start" --help) || fail "--help: exited $?"
[[ $usage == "usage: cos start <lead> --repo "* ]] || fail "--help: got '$usage'"
[[ $("$root/bin/cos-start" -h) == "$usage" ]] || fail "-h: not the usage"
status=0
got=$("$root/bin/cos-start" 2>&1) || status=$?
[[ $status -eq 2 && $got == "$usage" ]] || fail "no args: exited $status with '$got'"
refuses "missing done" "cos-start: $usage" a --repo "$repo" --branch feat-a --title T --brief "$tmp/brief a.md"
LEDGER_DIR="" refuses "no ledger" "cos-start: LEDGER_DIR is not set" a "${ok_args[@]}"
[[ -z $(ls "$tmp/tasks") && $(worktrees) == 1 ]] || fail "refusals changed state"

# Another task's lesson on this repo, in this ledger and a sibling one, and its cause in
# distill's outcomes: none may reach a lead (PR #21 copied such lessons into the terms).
mkdir -p "$LEDGER_DIR" "$tmp/state/cos-sibling" "$tmp/state/distill"
for l in "$LEDGER_DIR" "$tmp/state/cos-sibling"; do
  jq -nc --arg r "$repo" '{v: 3, seq: 1, at: "2026-11-01T00:00:00Z", kind: "set", task: "other", fields: {repo: $r}},
    {v: 3, seq: 2, at: "2026-11-02T00:00:00Z", kind: "say", task: "other", actor: "other", text: "lesson: SENTINEL-OTHER-TASK was wrong -> right"}' >"$l/events.jsonl"
done
printf '%s\n' '{"v":1,"at":"2026-11-03T00:00:00Z","kind":"lesson","ledger":"cos-chief","seq":2,"task":"other","created":"2026-11-01T00:00:00Z","said":"2026-11-02T00:00:00Z","cause":"sentinel-cause"}' \
  '{"v":1,"at":"2026-11-03T00:00:00Z","kind":"pr","cause":"sentinel-cause","pr":"https://github.com/o/r/pull/9","state":"open","code":true}' >"$tmp/state/distill/outcomes.jsonl"
# no_sentinel <label> <file>...: fails <label> when a file holds either sentinel.
no_sentinel() { local label=$1; shift; ! grep -qF -e SENTINEL-OTHER-TASK -e sentinel-cause "$@" || fail "$label"; }

# A failed launch is reported on the task, which stays todo.
touch "$tmp/launch-down"
rm -f "$tmp/log"
status=0
err=$(start a 2>&1 >/dev/null) || status=$?
[[ $status -eq 1 ]] || fail "launch down: exited $status"
[[ $err == "cos-start: launch failed: rex-agents: error: Rex is down"* ]] || fail "launch down: stderr '$err'"
[[ $err == *"cos-start: command: rex-agents launch "* ]] || fail "launch down: no command in '$err'"
[[ $err == *"cos-start: rerun: $root/bin/cos-start a --repo "* ]] || fail "launch down: no rerun in '$err'"
err=$(COS_INVOKED_AS="cos start" start a 2>&1 >/dev/null) && fail "launch down via cos start: exited 0"
[[ $err == *"cos-start: rerun: cos start a --repo "* ]] || fail "launch down via cos start: no rerun in '$err'"
grep -qxF 'ledger say a start failed: launch: rex-agents: error: Rex is down' "$tmp/log" ||
  fail "launch down: not on the task: $(cat "$tmp/log")"
[[ $(cat "$tmp/tasks/a") == todo ]] || fail "launch down: task is $(cat "$tmp/tasks/a")"

# The rerun skips the task and the terms, reuses the worktree and launches once.
rm "$tmp/launch-down" "$tmp/log"
out=$(start a) || fail "rerun: exited $?"
wt="$repo/.worktrees/feat-a"
[[ $(tail -n 1 <<<"$out") == "cos-start: started a in $wt" ]] || fail "rerun: got '$out'"
grep -q '^sed ' <<<"$out" && fail "rerun: rewrote the terms file: $out"
[[ $(cat "$tmp/log") == "wt-impl feat-a in $repo
ledger set a repo=$repo branch=feat-a worktree=$wt brief=$tmp/brief a.md done=PR green, 0 threads sha=$sha owner=claude-code:chief-conv
rex-agents launch --new-session cos-chief --name a --cwd $wt --model claude-opus-5-5 --effort medium --permission-mode bypassPermissions --task-file $tmp/brief a.md --append-system-prompt-file $tmp/brief a.terms.md --env LEDGER_DIR=$LEDGER_DIR --env LEDGER_AS=a --env PATH=$root/shims:$PATH --disallowed-tools Artifact Workflow ScheduleWakeup AskUserQuestion SendFeedback" ]] ||
  fail "rerun: ran '$(cat "$tmp/log")'"
[[ $(worktrees) == 2 && $(cut -d " " -f 1 "$tmp/workers") == a && $(ls "$tmp/tasks") == a ]] ||
  fail "rerun: $(worktrees) worktrees, workers '$(cat "$tmp/workers")', tasks '$(ls "$tmp/tasks")'"
no_sentinel "lessons: another task's lesson in a fresh lead's terms or brief" "$tmp/brief a.md" "$tmp/brief a.terms.md"
# The terms file holds the terms with the chief's address, once; the brief only the task.
cmp -s "$tmp/brief a.terms.md" <(sed 's#CHIEF#me/cos-chief-home#g' "$root/agents/lead.md") ||
  fail "rerun: terms file $(cat "$tmp/brief a.terms.md")"
cmp -s "$tmp/brief a.md" <(printf 'Do the thing.\n') || fail "rerun: brief $(cat "$tmp/brief a.md")"
# The start records the chief's address, and its session, for `cos chief-address`.
[[ $(jq -c '[.session_id, .address]' "$LEDGER_DIR/chief-address.json") == '["chief-conv","me/cos-chief-home"]' ]] ||
  fail "start: chief address $(cat "$LEDGER_DIR/chief-address.json")"

# The lead's git refuses `git stash`, however it is spelled, and runs the rest:
# the stash is one stack for every worktree, so a lead's pop could take a sibling's work.
lead_path=$(sed -n 's/^PATH=//p' "$tmp/env" | tail -n 1)
[[ -n $lead_path ]] || fail "lead git: no PATH in the launch: $(cat "$tmp/env")"
sib="$repo/.worktrees/sib"
git -C "$repo" worktree add -q -b sib "$sib"
echo work >"$sib/f"
git -C "$sib" add f
git -C "$sib" -c user.name=t -c user.email=t@t stash push -q -m sibling
for args in "stash" "stash pop" "-C ../sib stash drop" "-c core.pager=cat stash clear" "--no-pager stash push" "--shallow-file x stash pop"; do
  read -ra argv_ <<<"$args"
  status=0
  err=$(cd "$wt" && PATH=$lead_path git "${argv_[@]}" 2>&1) || status=$?
  [[ $status -eq 1 && $err == "git: cos leads may not run git stash"* ]] || fail "lead git $args: exited $status: $err"
done
[[ $(git -C "$repo" stash list) == "stash@{0}: On sib: sibling" && ! -e $sib/f && ! -e $wt/f ]] ||
  fail "lead git: the sibling's stash changed: $(git -C "$repo" stash list)"
[[ $(cd "$wt" && PATH=$lead_path git -C "$sib" --no-pager log -1 --format=%s) == init ]] || fail "lead git: log failed"
git -C "$repo" worktree remove "$sib"
# The next git is found on the rest of PATH as written, empty components (the cwd) included.
mkdir "$tmp/cwd-git"
printf '#!/bin/sh\necho cwd git\n' >"$tmp/cwd-git/git"
chmod +x "$tmp/cwd-git/git"
[[ $(cd "$tmp/cwd-git" && PATH="$root/shims:" git version 2>&1) == "cwd git" ]] || fail "lead git: lost an empty PATH component"
# With no other component, no git runs, not even one in the cwd.
status=0
err=$(cd "$tmp/cwd-git" && PATH="$root/shims" git version 2>&1) || status=$?
[[ $status -eq 127 && $err == "git: no git on PATH after $root/shims" ]] || fail "lead git: shim-only PATH exited $status: $err"
# A global --help opens the manual for stash rather than running it: passed through.
printf '#!/bin/sh\necho "next git $*"\n' >"$tmp/cwd-git/git"
[[ $(PATH="$root/shims:$tmp/cwd-git" git --help stash 2>&1) == "next git --help stash" ]] || fail "lead git: --help stash refused"

# The lead's gh runs as the account that owns its repo's origin, which only that account reads.
touch "$tmp/owner-only" "$tmp/owner-login"
lead_gh() { (cd "$wt" && PATH=$lead_path gh pr view 1 2>&1); }
status=0; out=$(lead_gh) || status=$?
[[ $status -ne 0 ]] || fail "lead gh: read the owner's repo with no origin: $out"
git -C "$wt" remote add origin git@github.com:o/r.git
[[ $(lead_gh) == OPEN ]] || fail "lead gh: not run as the origin's owner: $(lead_gh)"
# The owner -R/--repo (or GH_REPO) names wins over origin's: x has no login, so gh runs as the active account.
lead_tok() { (cd "$wt" && PATH=$lead_path "$@" tok 2>&1); }
for args in "-R x/y" "--repo x/y" "--repo=x/y" "-Rx/y" "pr view 1 -R x/y"; do
  read -ra argv_ <<<"$args"
  [[ $(lead_tok gh "${argv_[@]}") == tok= ]] || fail "lead gh $args: $(lead_tok gh "${argv_[@]}")"
done
[[ $(lead_tok env GH_REPO=x/y gh) == tok= ]] || fail "lead gh: GH_REPO=x/y ran as origin's owner"
[[ $(lead_tok gh -R o/z) == tok=owner-tok ]] || fail "lead gh -R o/z: $(lead_tok gh -R o/z)"
# As before: a bare gh, gh auth, a token the caller set, and cos-gh's own gh when the URL's owner has no login.
[[ $(cd "$wt" && PATH=$lead_path gh 2>&1) == "gh help" ]] || fail "lead gh: bare gh did not reach gh"
[[ $(lead_tok gh auth status) == tok= ]] || fail "lead gh auth: $(lead_tok gh auth status)"
[[ $(lead_tok env GH_TOKEN=mine gh) == tok=mine ]] || fail "lead gh: replaced the caller's GH_TOKEN"
[[ $(lead_tok env GITHUB_TOKEN=mine gh) == tok= ]] || fail "lead gh: overrode the caller's GITHUB_TOKEN"
[[ $(lead_tok "$root/bin/cos-gh" https://github.com/x/y) == tok= ]] || fail "lead cos-gh: rerouted to origin's owner"
[[ $(lead_tok "$root/bin/cos-gh" https://github.com/o/y) == tok=owner-tok ]] || fail "lead cos-gh: lost the owner's token"
git -C "$wt" remote remove origin
rm "$tmp/owner-only" "$tmp/owner-login"

# A live worker ends the run; a started task with no worker is refused.
rm -f "$tmp/log"
[[ $(start a) == "cos-start: a already has a live worker" ]] || fail "live worker: wrong output"
[[ ! -e $tmp/log ]] || fail "live worker: ran $(cat "$tmp/log")"
# Another conversation's live worker with that name is not this lead: refused.
echo "a $(printf '%s' claude-code:other-chief | shasum -a 256 | cut -c 1-16)" >"$tmp/workers"
refuses "another conversation's worker" "cos-start: a live worker named a belongs to another conversation: choose another lead name" a "${ok_args[@]}"
: >"$tmp/workers"
echo active >"$tmp/tasks/a"
refuses "no worker" "cos-start: task a is active with no live worker: rex-agents resume --name a" a "${ok_args[@]}"

# --dry-run prints exactly what a fresh start runs, and runs nothing.
export COS_LEAD_CONFIG="$tmp/work config"
rm -f "$tmp/log"
dry=$(CLAUDE_CODE_SESSION_ID=sid-b start b --session cos-x --dry-run) || fail "dry run: exited $?"
[[ ! -e $tmp/log && ! -e $tmp/tasks/b && $(worktrees) == 2 ]] || fail "dry run: changed state"
cmp -s "$tmp/brief b.md" <(printf 'Do the other thing.\n') || fail "dry run: changed the brief"
[[ ! -e "$tmp/brief b.terms.md" ]] || fail "dry run: wrote the terms file"
out=$(CLAUDE_CODE_SESSION_ID=sid-b COS_CHIEF_TOKEN=tok-b start b --session cos-x) || fail "start b: exited $?"
[[ $(jq -c '[.session_id, .token]' "$LEDGER_DIR/chief-address.json") == '["sid-b","tok-b"]' ]] ||
  fail "start b: chief session and lease token not recorded"
[[ $dry == "$(sed '$d' <<<"$out")" ]] || fail "dry run printed
$dry
but the start ran
$out"
grep -qF -- "--append-system-prompt-file $(printf '%q' "$tmp/brief b.terms.md") --env" <<<"$dry" ||
  fail "dry run: no system prompt file in $dry"
[[ $(grep -c '^' <<<"$dry") == 6 ]] || fail "dry run: want 6 commands, got $dry"
grep -qF -- "--new-session cos-x --name b " "$tmp/log" || fail "--session: $(cat "$tmp/log")"
grep -qF -- "--env CLAUDE_CONFIG_DIR=$tmp/work config --disallowed-tools" "$tmp/log" ||
  fail "COS_LEAD_CONFIG: $(cat "$tmp/log")"

# --code-mode records mode=codemode, launches with the Code Mode variable and
# adds the code-mode terms to the terms file once, through a failed launch and its rerun.
unset COS_LEAD_CONFIG
addendum="$tmp/addendum.md"
sed 's#CHIEF#me/cos-chief-home#g' "$root/agents/lead-codemode.md" >"$addendum"
codemode_heading=$(head -n 1 "$addendum")
# ends_with_addendum <brief>: the brief ends with the code-mode terms, once.
ends_with_addendum() {
  [[ $(grep -cxF -- "$codemode_heading" "$1") == 1 ]] && cmp -s <(tail -n "$(grep -c '^' "$addendum")" "$1") "$addendum"
}
grep -qxF -- "$codemode_heading" "$tmp/brief a.terms.md" "$tmp/brief b.terms.md" && fail "default start appended the code-mode terms"
grep -q 'mode=' "$tmp/log" && fail "default start set a mode: $(cat "$tmp/log")"
grep -q CLAUDE_CODE_EXPERIMENTAL_CODE_MODE "$tmp/log" && fail "default start set Code Mode"
printf 'Try code mode.\n' >"$tmp/brief c.md"
rm -f "$tmp/log"
dry=$(start c --code-mode --dry-run) || fail "code mode dry run: exited $?"
[[ ! -e $tmp/log && ! -e $tmp/tasks/c ]] || fail "code mode dry run: changed state"
touch "$tmp/launch-down"
out=$(start c --code-mode 2>/dev/null) && fail "code mode launch down: exited 0"
[[ $out == "$dry" ]] || fail "code mode dry run printed
$dry
but the start ran
$out"
rm "$tmp/launch-down"
start c --code-mode >/dev/null || fail "code mode rerun: exited $?"
grep -qxF "ledger set c repo=$repo branch=feat-c worktree=$repo/.worktrees/feat-c brief=$tmp/brief c.md done=PR green, 0 threads sha=$sha mode=codemode owner=claude-code:chief-conv" "$tmp/log" ||
  fail "code mode: no mode field: $(cat "$tmp/log")"
[[ $(grep -c -- "--append-system-prompt-file $tmp/brief c.terms.md --env LEDGER_DIR=$LEDGER_DIR --env LEDGER_AS=c --env PATH=$root/shims:$PATH --env CLAUDE_CODE_EXPERIMENTAL_CODE_MODE=1 --disallowed-tools" "$tmp/log") == 2 ]] ||
  fail "code mode: launch $(cat "$tmp/log")"
ends_with_addendum "$tmp/brief c.terms.md" || fail "code mode: terms $(cat "$tmp/brief c.terms.md")"
[[ $(grep -c 'the Reason address `me/cos-chief-home`' "$tmp/brief c.terms.md") == 1 ]] || fail "code mode: lead terms not once"
cmp -s "$tmp/brief c.md" <(printf 'Try code mode.\n') || fail "code mode: brief $(cat "$tmp/brief c.md")"

# --profile records profile=<name> and adds the packaged profile's terms, its frontmatter
# dropped and its plugin's path filled in, to the terms file once, through a failed launch
# and its rerun. An unknown profile, and one whose plugin the lead's Claude Code has not
# installed at user scope, are refused before any change.
profile_heading='## Profile: poteto'
needs_plugin="cos-start: profile poteto needs the Claude Code plugin pstack@cursor-plugins: claude plugin install pstack@cursor-plugins"
printf 'Settle the design.\n' >"$tmp/brief p.md"
p_args=(p --repo "$repo" --branch feat-p --title "Lead p" --brief "$tmp/brief p.md" --done D)
refuses "unknown profile" "cos-start: no profile 'nope': cos profiles lists them" "${p_args[@]}" --profile nope
refuses "profile path" "cos-start: no profile '../lead': cos profiles lists them" "${p_args[@]}" --profile ../lead
refuses "profile, no plugin" "$needs_plugin" "${p_args[@]}" --profile poteto
pstack="$tmp/plug ins/pstack/1.0"
mkdir -p "$pstack" "$HOME/.claude/plugins"
jq -n --arg p "$pstack" '{plugins: {"pstack@cursor-plugins": [{scope: "local", installPath: "/elsewhere"},
  {scope: "user", installPath: $p}]}}' >"$HOME/.claude/plugins/installed_plugins.json"
# The lead's Claude Code is the one COS_LEAD_CONFIG names.
export COS_LEAD_CONFIG="$tmp/work config"
refuses "profile, no plugin in the lead's config" "$needs_plugin" "${p_args[@]}" --profile poteto
unset COS_LEAD_CONFIG
grep -qxF -- "$profile_heading" "$tmp/brief a.terms.md" "$tmp/brief c.terms.md" && fail "a start with no profile appended one"
rm -f "$tmp/log"
dry=$(start p --profile poteto --dry-run) || fail "profile dry run: exited $?"
[[ ! -e $tmp/log && ! -e $tmp/tasks/p ]] || fail "profile dry run: changed state"
touch "$tmp/launch-down"
out=$(start p --profile poteto 2>/dev/null) && fail "profile launch down: exited 0"
[[ $out == "$dry" ]] || fail "profile dry run printed
$dry
but the start ran
$out"
rm "$tmp/launch-down"
start p --profile poteto >/dev/null || fail "profile rerun: exited $?"
grep -qxF "ledger set p repo=$repo branch=feat-p worktree=$repo/.worktrees/feat-p brief=$tmp/brief p.md done=PR green, 0 threads sha=$sha profile=poteto owner=claude-code:chief-conv" "$tmp/log" ||
  fail "profile: no profile field: $(cat "$tmp/log")"
[[ $(grep -cxF -- "$profile_heading" "$tmp/brief p.terms.md") == 1 ]] || fail "profile: terms not once: $(cat "$tmp/brief p.terms.md")"
[[ $(grep -c 'the Reason address `me/cos-chief-home`' "$tmp/brief p.terms.md") == 1 ]] || fail "profile: lead terms not once"
grep -qF -- "read \`$pstack/skills/poteto-mode/SKILL.md\`" "$tmp/brief p.terms.md" || fail "profile: no plugin path: $(cat "$tmp/brief p.terms.md")"
grep -q -e PLUGIN -e CHIEF -e '^use_when:' -e '^---$' "$tmp/brief p.terms.md" && fail "profile: a placeholder or the frontmatter is in the terms"
cmp -s "$tmp/brief p.md" <(printf 'Settle the design.\n') || fail "profile: brief $(cat "$tmp/brief p.md")"

# Without the flag in rex-agents, the terms go at the end of the brief, once
# through a rerun, and the launch passes no system prompt file.
touch "$tmp/old-rex" "$tmp/launch-down"
printf 'Old rex.\n' >"$tmp/brief d.md"
rm -f "$tmp/log"
err=$(start d --code-mode 2>&1 >/dev/null) && fail "old rex launch down: exited 0"
[[ $(head -1 <<<"$err") == "cos-start: rex-agents launch lacks --append-system-prompt-file: the terms go at the end of the brief" ]] ||
  fail "old rex: stderr $err"
rm "$tmp/launch-down"
start d --code-mode >/dev/null 2>&1 || fail "old rex rerun: exited $?"
grep -q -- --append-system-prompt-file "$tmp/log" && fail "old rex: passed the flag: $(cat "$tmp/log")"
[[ ! -e "$tmp/brief d.terms.md" ]] || fail "old rex: wrote a terms file"
head -1 "$tmp/brief d.md" | grep -qxF 'Old rex.' || fail "old rex: brief lost its text"
[[ $(grep -c 'the Reason address `me/cos-chief-home`' "$tmp/brief d.md") == 1 ]] || fail "old rex: lead terms not once"
ends_with_addendum "$tmp/brief d.md" || fail "old rex: brief $(cat "$tmp/brief d.md")"
# A rerun after rex-agents gains the flag keeps the terms in the brief: no terms file, no flag.
rm "$tmp/old-rex"
: >"$tmp/workers"
echo todo >"$tmp/tasks/d"
rm -f "$tmp/log"
start d --code-mode >/dev/null || fail "old brief rerun: exited $?"
grep -q -- --append-system-prompt-file "$tmp/log" && fail "old brief rerun: passed the flag: $(cat "$tmp/log")"
[[ ! -e "$tmp/brief d.terms.md" && $(grep -c '^## Terms' "$tmp/brief d.md") == 1 ]] ||
  fail "old brief rerun: terms moved or doubled"

# --recover: task r lost its conversation. Its worktree has a pushed commit, an
# unpushed one and an uncommitted file; its brief carries an older chief's terms.
unset COS_LEAD_CONFIG
gitc() { git -C "$rwt" -c user.name=t -c user.email=t@t "$@"; }
rwt="$repo/.worktrees/feat-r"
git init -q --bare "$tmp/origin.git"
git -C "$repo" worktree add -q -b feat-r "$rwt"
gitc commit -q --allow-empty -m pushed
gitc remote add origin "$tmp/origin.git"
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
  {kind: "say", seq: 6, at: "T4", actor: "r", text: "quoting: You own this work until its PR merges. Your chief, the driver that launched you, is the session at the Reason address `x`"}]}' >"$tmp/tasks/r.json"
cp "$tmp/tasks/r.json" "$tmp/r.before"
recover() { "$root/bin/cos-start" --recover r "$@"; }
new1="$rbrief.recover-1.md"

jq '.state = "dropped"' "$tmp/r.before" >"$tmp/tasks/r.json"
refuses "recover dropped" "cos-start: task r is dropped: nothing to recover" --recover r
cp "$tmp/r.before" "$tmp/tasks/r.json"
echo r >"$tmp/workers"
refuses "recover live" "cos-start: r has a live worker: recovery is for a lost conversation" --recover r
: >"$tmp/workers"

touch "$tmp/resumable"
rm -f "$tmp/log"
out=$(recover) || fail "recover resumable: exited $?"
[[ $(tail -n 1 <<<"$out") == "cos-start: rex-agents resume reopened r: nothing to recover" ]] ||
  fail "recover resumable: got '$out'"
[[ $(cut -d ' ' -f 1-4 "$tmp/log") == "rex-agents resume --name r" && ! -e $new1 ]] ||
  fail "recover resumable: ran $(cat "$tmp/log")"
rm "$tmp/resumable"
: >"$tmp/workers"
# The worker belongs to the conversation the task records as its owner, maybe an
# earlier chief's: --recover resumes as that conversation, not as this one.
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
# A private repo only its owner's logged-in account reads.
touch "$tmp/owner-only"
grep -qF 'pull/7 (state unknown: GraphQL: Could not resolve to a Repository)' <<<"$(recover --dry-run)" ||
  fail "recover, owner not logged in: no unknown state"
touch "$tmp/owner-login"
grep -qF 'pull/7 (OPEN)' <<<"$(recover --dry-run)" || fail "recover: PR not read with the owner's token"
rm "$tmp/owner-only" "$tmp/owner-login"

# A recovery terms file cos did not write is refused before any change.
printf 'my notes\n' >"$rbrief.recover-1.terms.md"
rm -f "$tmp/log"
status=0
err=$(recover 2>&1 >/dev/null) || status=$?
[[ $status -eq 1 && $err == "cos-start: $rbrief.recover-1.terms.md exists without the lead terms: move it" ]] ||
  fail "recover foreign terms file: exited $status with '$err'"
[[ $(grep -cv '^rex-agents resume ' "$tmp/log") == 0 ]] || fail "recover foreign terms file: ran $(cat "$tmp/log")"
[[ $(cat "$rbrief.recover-1.terms.md") == 'my notes' && ! -e $new1 ]] || fail "recover foreign terms file: changed files"
cmp -s "$tmp/r.before" "$tmp/tasks/r.json" || fail "recover foreign terms file: changed the task"
rm "$rbrief.recover-1.terms.md"

# A failed launch leaves the brief and its record; the rerun reuses both.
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
cmp -s "$terms1" <(sed 's#CHIEF#me/cos-chief-home#g' "$root/agents/lead.md") || fail "recover terms file: $(cat "$terms1")"
[[ $(sed -n '/^- Unpushed/,/^- Uncommitted/p' "$new1" | grep -c '^[0-9a-f]\{7,\} ') == 1 ]] ||
  fail "recover brief: want one unpushed commit in $(cat "$new1")"

rm "$tmp/launch-down" "$tmp/log"
out=$(recover) || fail "recover rerun: exited $?"
[[ $(tail -n 1 <<<"$out") == "cos-start: recovered r in $rwt from $new1" ]] || fail "recover rerun: got '$out'"
[[ ! -e $rbrief.recover-2.md ]] || fail "recover rerun: wrote a second brief"
[[ $(grep -c '^## Terms' "$terms1") == 1 ]] || fail "recover rerun: terms added $(grep -c '^## Terms' "$terms1") times"
grep -q '^## Terms' "$new1" && fail "recover rerun: brief holds the terms"
[[ $(grep -c '^rex-agents launch ' "$tmp/log") == 1 ]] || fail "recover rerun: launches $(cat "$tmp/log")"
grep -qF -- "--name r --cwd $rwt --model claude-opus-5-5 --effort medium --permission-mode bypassPermissions --task-file $new1 --append-system-prompt-file $terms1 --env LEDGER_DIR=$LEDGER_DIR --env LEDGER_AS=r --env PATH=$root/shims:$PATH --disallowed-tools" "$tmp/log" ||
  fail "recover rerun: launch $(cat "$tmp/log")"
[[ $(jq -r .fields.brief "$tmp/tasks/r.json") == "$new1" ]] || fail "recover: brief field not set"
[[ $(tail -n 1 "$tmp/log") == "ledger say r recovered: $new1" ]] || fail "recover: no recovered line: $(cat "$tmp/log")"
[[ $(git -C "$repo" worktree list | grep -c feat-r) == 1 ]] || fail "recover: made a worktree"

# A later loss recovers again, from the first brief, into the next file.
: >"$tmp/workers"
recover >/dev/null || fail "second recover: exited $?"
[[ $(jq -r .fields.brief "$tmp/tasks/r.json") == "$rbrief.recover-2.md" ]] || fail "second recover: brief field"
[[ $(grep -c '^## Where you are' "$rbrief.recover-2.md") == 1 ]] || fail "second recover: nested the first"
grep -qF -- "- #99 T driver: recovered: $new1" "$rbrief.recover-2.md" || fail "second recover: lacks the first recovery"
# --recover takes the mode from the task, and refuses --code-mode.
jq '.fields.mode = "codemode"' "$tmp/tasks/r.json" >"$tmp/r.cm" && mv "$tmp/r.cm" "$tmp/tasks/r.json"
refuses "recover --code-mode" "cos-start: $usage" --recover r --code-mode
: >"$tmp/workers"
rm -f "$tmp/log"
recover >/dev/null || fail "code mode recover: exited $?"
new3="$rbrief.recover-3.md"
grep -qF -- "--task-file $new3 --append-system-prompt-file $rbrief.recover-3.terms.md --env LEDGER_DIR=$LEDGER_DIR --env LEDGER_AS=r --env PATH=$root/shims:$PATH --env CLAUDE_CODE_EXPERIMENTAL_CODE_MODE=1 --disallowed-tools" "$tmp/log" ||
  fail "code mode recover: launch $(cat "$tmp/log")"
[[ $(grep -c '^## Terms' "$rbrief.recover-3.terms.md") == 1 ]] || fail "code mode recover: terms not once"
ends_with_addendum "$rbrief.recover-3.terms.md" || fail "code mode recover: terms $(cat "$rbrief.recover-3.terms.md")"
grep -q '^## Terms' "$new3" && fail "code mode recover: brief holds the terms"
# Without the flag in rex-agents, recovery appends both terms to the brief once,
# though a ledger line quotes them.
touch "$tmp/old-rex"
: >"$tmp/workers"
rm -f "$tmp/log"
recover >/dev/null 2>&1 || fail "old rex recover: exited $?"
new4="$rbrief.recover-4.md"
grep -q -- --append-system-prompt-file "$tmp/log" && fail "old rex recover: passed the flag: $(cat "$tmp/log")"
[[ ! -e $rbrief.recover-4.terms.md && $(grep -c '^## Terms' "$new4") == 1 ]] || fail "old rex recover: terms not once in the brief"
ends_with_addendum "$new4" || fail "old rex recover: brief $(cat "$new4")"
# --recover takes the profile from the task too, before the code-mode terms, and refuses --profile.
rm "$tmp/old-rex"
jq '.fields.profile = "poteto"' "$tmp/tasks/r.json" >"$tmp/r.p" && mv "$tmp/r.p" "$tmp/tasks/r.json"
refuses "recover --profile" "cos-start: $usage" --recover r --profile poteto
: >"$tmp/workers"
recover >/dev/null || fail "profile recover: exited $?"
terms5="$rbrief.recover-5.terms.md"
[[ $(grep -cxF -- "$profile_heading" "$terms5") == 1 ]] || fail "profile recover: terms $(cat "$terms5")"
grep -qF -- "$pstack/skills/poteto-mode/SKILL.md" "$terms5" || fail "profile recover: no plugin path"
ends_with_addendum "$terms5" || fail "profile recover: the code-mode terms are not last"
echo "cos-start: ok"
