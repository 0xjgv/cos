#!/usr/bin/env bash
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
# A caller's exported variable reaches gh's extension through cos-gh, and the shim's origin lookup, as the caller set it:
# each name the gh shim and cos-gh assign (read from their source) carries a value of the caller's, its line in
# caller.env, which the fake gh's env prints when its environment holds it, with the owner's token.
names=$(sed '/^ *#/d' "$root/shims/gh" "$root/shims/gh-plan.sh" "$root/shims/next-path.sh" "$root/bin/cos-gh" |
  grep -oE '(^|[ ;(])[a-z_][a-z0-9_]*=|for [a-z_][a-z0-9_]* ' | sed -E 's/^[ ;(]//; s/^for //; s/[= ]$//' | sort -u)
[[ $names == *token* ]] || fail "lead gh: no variable read from the gh shim and cos-gh: $names"
vars=()
for v in $names; do vars+=("$v=the caller's $v"); done
printf '%s\n' GH_TOKEN=owner-tok "${vars[@]}" >"$tmp/caller.env"
out=$(cd "$wt" && env "${vars[@]}" PATH="$lead_path" gh -R o/z env 2>&1)
grep -qx GH_TOKEN=owner-tok <<<"$out" || fail "lead gh -R o/z env: not run as the owner"
for kv in "${vars[@]}"; do
  grep -qxF -- "$kv" <<<"$out" || fail "lead gh: the extension did not get the caller's ${kv%%=*}"
done
# The git after the shim's directory on PATH, a dispatcher, answers git remote get-url only while each of those names
# holds the caller's value: the lookup the shim runs sees them so, and gh runs as origin's owner, as git, run directly,
# names origin.
mkdir "$tmp/dispatch"
printf '#!/bin/sh\nenv | grep -xFf "$STUB/dispatch.env" | sort | cmp -s - "$STUB/dispatch.env" || exit 1\nexec "%s" "$@"\n' \
  "$(command -v git)" >"$tmp/dispatch/git"
chmod +x "$tmp/dispatch/git"
printf '%s\n' "${vars[@]}" | sort >"$tmp/dispatch.env"
dispatch_path=${lead_path%%:*}:$tmp/dispatch:${lead_path#*:}
[[ $(cd "$wt" && env "${vars[@]}" PATH="$tmp/dispatch:$PATH" git remote get-url origin) == git@github.com:o/r.git ]] ||
  fail "lead gh: the dispatcher, run directly, did not name origin"
[[ $(lead_tok env "${vars[@]}" PATH="$dispatch_path" gh) == tok=owner-tok ]] ||
  fail "lead gh: the origin lookup saw a value of the shim's: $(lead_tok env "${vars[@]}" PATH="$dispatch_path" gh)"
git -C "$wt" remote remove origin
rm "$tmp/owner-only" "$tmp/owner-login"

# A git push in the environment cos start gave lead a: cos's pre-push hook holds a head with no passing cos verify record
# of its task's check, and lets it through once one is there.
launch_env=()
while IFS= read -r kv; do launch_env+=("$kv"); done <"$tmp/env"
jq -n --arg wt "$wt" '{id: "a", state: "todo", fields: {check: "make test", worktree: $wt}}' >"$tmp/tasks/a.json"
git init -q --bare "$tmp/pushed.git"
git -C "$wt" -c user.name=t -c user.email=t@t commit -q --allow-empty -m e2e
head=$(git -C "$wt" rev-parse HEAD)
lead_push() { status=0; out=$(cd "$wt" && env "${launch_env[@]}" git push "$tmp/pushed.git" HEAD:refs/heads/e2e 2>&1) || status=$?; }
lead_push
[[ $status -ne 0 && $out == *"cos: HEAD at ${head:0:7} is not ready: not verified at ${head:0:7}: no record. Run cos verify at it"* ]] ||
  fail "lead git push of an unverified head: exited $status: $out"
records="$HOME/.local/state/cos/verify"
mkdir -p "$records"
touch "$records/$head.running"
jq -n --arg s "$head" '{sha: $s, command: "make test", verdict: "pass", exit: 0, why: [], units: null}' >"$records/$head.json"
lead_push
[[ $status -eq 0 && $(git --git-dir="$tmp/pushed.git" rev-parse -q --verify refs/heads/e2e) == "$head" ]] ||
  fail "lead git push of a verified head: exited $status: $out"
rm "$tmp/tasks/a.json"

echo "cos-start-shims: ok"
