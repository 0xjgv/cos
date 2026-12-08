#!/usr/bin/env bash
# Git reads only the fixture's repositories: none of the caller's git variables, no global or system config and no
# template. No python writes bytecode where a caller's PYTHONPYCACHEPREFIX names.
for v in $(compgen -e); do [[ $v != GIT_* ]] || unset "$v"; done
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_TEMPLATE_DIR= PYTHONDONTWRITEBYTECODE=1
unset PYTHONPYCACHEPREFIX
. "$(dirname "$0")/cos-start.bash"
seed_ledgers
chief_tab
# Lead a, launched as tests/cos-start-launch.sh launches it: the shims run in its worktree on its PATH.
start a >/dev/null
wt="$repo/.worktrees/feat-a"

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
  [[ $status -eq 1 && $err == "git: cos leads may not run git stash"*"git show <commit before the fix>:"* ]] || fail "lead git $args: exited $status: $err"
done
[[ $(git -C "$repo" stash list) == "stash@{0}: On sib: sibling" && ! -e $sib/f && ! -e $wt/f ]] ||
  fail "lead git: the sibling's stash changed: $(git -C "$repo" stash list)"
[[ $(cd "$wt" && PATH=$lead_path git stash list 2>&1) == "stash@{0}: On sib: sibling" ]] || fail "lead git: stash list refused"
[[ $(cd "$wt" && PATH=$lead_path git -C "$sib" --no-pager log -1 --format=%s) == init ]] || fail "lead git: log failed"
git -C "$repo" worktree remove "$sib"
mkdir "$tmp/cwd-git"
printf '#!/bin/sh\necho cwd git\n' >"$tmp/cwd-git/git"
chmod +x "$tmp/cwd-git/git"
[[ $(cd "$tmp/cwd-git" && PATH="$root/shims:" git version 2>&1) == "cwd git" ]] || fail "lead git: lost an empty PATH component"
status=0
err=$(cd "$tmp/cwd-git" && PATH="$root/shims" git version 2>&1) || status=$?
[[ $status -eq 127 && $err == "git: no git on PATH after $root/shims" ]] || fail "lead git: shim-only PATH exited $status: $err"
printf '#!/bin/sh\necho "next git $*"\n' >"$tmp/cwd-git/git"
[[ $(PATH="$root/shims:$tmp/cwd-git" git --help stash 2>&1) == "next git --help stash" ]] || fail "lead git: --help stash refused"
# A test's fake git ahead of the shim that execs the git it found first, the shim, reaches the git after the shim.
mkdir "$tmp/fake-git"
printf '#!/bin/sh\nruns=$((${runs:-0} + 1)); export runs\n[ "$runs" -lt 5 ] || { echo looped; exit 1; }\nexec "%s/shims/git" "$@"\n' \
  "$root" >"$tmp/fake-git/git"
chmod +x "$tmp/fake-git/git"
out=$(PATH="$tmp/fake-git:$root/shims:$tmp/cwd-git" git version 2>&1) || true
[[ $out == "next git version" ]] || fail "lead git: a fake git ahead of the shim: $out"

touch "$tmp/owner-only" "$tmp/owner-login"
lead_gh() { (cd "$wt" && PATH=$lead_path gh pr view 1 2>&1); }
status=0; out=$(lead_gh) || status=$?
[[ $status -ne 0 ]] || fail "lead gh: read the owner's repo with no origin: $out"
git -C "$wt" remote add origin git@github.com:o/r.git
[[ $(lead_gh) == OPEN ]] || fail "lead gh: not run as the origin's owner: $(lead_gh)"
lead_tok() { (cd "$wt" && PATH=$lead_path "$@" tok 2>&1); }
for args in "-R x/y" "--repo x/y" "--repo=x/y" "-Rx/y" "pr view 1 -R x/y"; do
  read -ra argv_ <<<"$args"
  [[ $(lead_tok gh "${argv_[@]}") == tok= ]] || fail "lead gh $args: $(lead_tok gh "${argv_[@]}")"
done
[[ $(lead_tok env GH_REPO=x/y gh) == tok= ]] || fail "lead gh: GH_REPO=x/y ran as origin's owner"
[[ $(lead_tok gh -R o/z) == tok=owner-tok ]] || fail "lead gh -R o/z: $(lead_tok gh -R o/z)"
[[ $(cd "$wt" && PATH=$lead_path gh 2>&1) == "gh help" ]] || fail "lead gh: bare gh did not reach gh"
[[ $(lead_tok gh auth status) == tok= ]] || fail "lead gh auth: $(lead_tok gh auth status)"
[[ $(lead_tok env GH_TOKEN=mine gh) == tok=mine ]] || fail "lead gh: replaced the caller's GH_TOKEN"
[[ $(lead_tok env GITHUB_TOKEN=mine gh) == tok= ]] || fail "lead gh: overrode the caller's GITHUB_TOKEN"
[[ $(lead_tok "$root/bin/cos-gh" https://github.com/x/y) == tok= ]] || fail "lead cos-gh: rerouted to origin's owner"
[[ $(lead_tok "$root/bin/cos-gh" https://github.com/o/y) == tok=owner-tok ]] || fail "lead cos-gh: lost the owner's token"
# A fake gh ahead of the shim that execs the shim reaches the gh after it through cos-gh too.
mkdir "$tmp/fake-gh"
printf '#!/bin/sh\nruns=$((${runs:-0} + 1)); export runs\n[ "$runs" -lt 5 ] || { echo looped; exit 1; }\nexec "%s/shims/gh" "$@"\n' \
  "$root" >"$tmp/fake-gh/gh"
chmod +x "$tmp/fake-gh/gh"
[[ $(lead_tok env PATH="$tmp/fake-gh:$lead_path" gh -R o/z) == tok=owner-tok ]] ||
  fail "lead gh: a fake gh ahead of the shim: $(lead_tok env PATH="$tmp/fake-gh:$lead_path" gh -R o/z)"
git -C "$wt" remote remove origin
rm "$tmp/owner-only" "$tmp/owner-login"

# gh pr create in the environment the launch passed, its task as ledger show --json gives the one cos start made (its
# lead a, with a check and a brief): held in the task's worktree at a head with no cos verify record and no brief
# check, run from another checkout, and run in the worktree once the head has both, as origin's owner once it has an
# origin.
launch_env=()
while IFS= read -r kv; do launch_env+=("$kv"); done <"$tmp/env"
jq -n --arg repo "$repo" --arg wt "$wt" --arg brief "$tmp/brief a.md" '{id: "a", title: "Lead a", state: "active",
  lead: "a", fields: {repo: $repo, branch: "feat-a", worktree: $wt, brief: $brief, check: "make test"}}' >"$tmp/tasks/a.json"
head=$(git -C "$wt" rev-parse HEAD)
lead_pr() { status=0; out=$(cd "$1" && env "${launch_env[@]}" gh pr create tok 2>&1) || status=$?; }
lead_pr "$wt"
[[ $status -eq 1 && $out == *"not verified at ${head:0:7}: no record"* && $out == *"rules not checked at ${head:0:7}"* &&
  $out != *tok=* ]] || fail "lead gh pr create at an unready head: exited $status: $out"
lead_pr "$repo"
[[ $status -eq 0 && $out == tok= ]] || fail "lead gh pr create in another checkout: exited $status: $out"
records="$HOME/.local/state/cos/verify"
mkdir -p "$records" "$wt/.cos/brief-check"
touch "$records/$head.running"
jq -n --arg s "$head" '{sha: $s, command: "make test", verdict: "pass", exit: 0, why: [], units: null}' >"$records/$head.json"
printf '# sha: %s\n## Rules\n(none)\n## Writers\n(none)\n## Deleting paths\n(none)\n' "$head" >"$wt/.cos/brief-check/$head.md"
lead_pr "$wt"
[[ $status -eq 0 && $out == tok= ]] || fail "lead gh pr create at a ready head: exited $status: $out"
git -C "$wt" remote add origin git@github.com:o/r.git
touch "$tmp/owner-login"
lead_pr "$wt"
[[ $status -eq 0 && $out == tok=owner-tok ]] || fail "lead gh pr create at a ready head with an origin: exited $status: $out"
git -C "$wt" remote remove origin
rm "$tmp/tasks/a.json" "$tmp/owner-login"

echo "cos-start-shims: ok"
