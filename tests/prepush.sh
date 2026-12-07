#!/usr/bin/env bash
# A lead's git push on the PATH cos start gives a lead (cos/shims first): cos's pre-push hook, a config-defined hook that
# the git shim names for each push, holds it until each commit it sends is ready, and the repo's own pre-push hooks run too.
set -euo pipefail
# A caller's git environment would point the fixture's git commands at the caller's repository or config files, so each
# reads only the fixture's: no repository-local variable (git rev-parse --local-env-vars) and no global or system config.
unset LEDGER_AS COS_ROLE GIT_CONFIG GIT_CONFIG_PARAMETERS GIT_CONFIG_COUNT GIT_DIR GIT_WORK_TREE GIT_IMPLICIT_WORK_TREE \
  GIT_INDEX_FILE GIT_COMMON_DIR GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_GRAFT_FILE GIT_NO_REPLACE_OBJECTS \
  GIT_REPLACE_REF_BASE GIT_PREFIX GIT_SHALLOW_FILE GIT_NAMESPACE
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
# push's overrides come from each case alone: an in or git the caller exported would point a push at the caller's
# repository, with a git that is not the shim.
unset in git as role
PATH=$(printf '%s\n' "$PATH" | tr : '\n' | grep -v '/cos/shims$' | paste -sd : -)
root=$(cd "$(dirname "$0")/../cos" && pwd)
tmp_raw=$(mktemp -d "${TMPDIR:-/tmp}/prepush-test.XXXXXX")
tmp=$(cd "$tmp_raw" && pwd -P)
slow=
cleanup() {  # the slow push below and every process it started end before the directory they run in goes
  [[ -z $slow ]] || { kill -- -"$slow"; wait "$slow"; } 2>/dev/null || true
  rm -rf "$tmp"
}
trap cleanup EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
export COS_STATE=$tmp/state LEDGER_DIR=$tmp/ledger
# Each repository starts from an empty template: a caller's could link a fixture hook to a file of the caller's.
export GIT_TEMPLATE_DIR=$tmp/template
mkdir -p "$tmp/bin" "$tmp/ghbin" "$COS_STATE" "$GIT_TEMPLATE_DIR"
# This tree's ledger, each call logged.
cat >"$tmp/bin/ledger" <<SH
#!/bin/sh
echo "\$*" >>"$tmp/ledger.log"
exec python3.13 -c 'import sys; sys.path.insert(0, sys.argv.pop(1)); from cos.ledger.cli import main; sys.exit(main())' "${root%/cos}" "\$@"
SH
# gh pr create with no --head pushes the branch with the git on its PATH, as this fake does; its stash command, as an
# extension might, stashes in a scratch repository of its own, and its env command prints the environment it got.
printf '#!/bin/sh\n[ "$1" != env ] || exec env\n[ "$1" != stash ] || exec git -C "%s/ext" stash push -q -m ext
exec git push -q --set-upstream origin "HEAD:refs/heads/$(git branch --show-current)-pr"\n' "$tmp" >"$tmp/ghbin/gh"
chmod +x "$tmp/bin/ledger" "$tmp/ghbin/gh"
lead_path=$root/shims:$tmp/ghbin:$tmp/bin:$PATH
L() { LEDGER_AS=driver "$tmp/bin/ledger" "$@" >/dev/null; }
L new h-lead "the lead's task"
L set h-lead "brief=/briefs/h.md" "check=make test" "worktree=$tmp/wt" "repo=$tmp/wt"
# A ledger that never answers holds the push once 30 s are up: that push runs beside the rest, and the end waits for it.
mkdir -p "$tmp/slow"
printf '#!/bin/sh\nexec sleep 60\n' >"$tmp/slow/ledger"
chmod +x "$tmp/slow/ledger"
git init -q --bare "$tmp/slow-remote.git"
git init -q -b main "$tmp/slow-wt"
git -C "$tmp/slow-wt" commit -q --allow-empty -m slow
set -m  # the push gets a process group of its own, which cleanup ends
(cd "$tmp/slow-wt" && LEDGER_AS=h-lead COS_ROLE=lead PATH=$tmp/slow:$lead_path git push "$tmp/slow-remote.git" main ||
  echo "exit $?") </dev/null >"$tmp/slow.out" 2>&1 &
slow=$!
set +m

wt=$tmp/wt
git init -q --bare "$tmp/remote.git"
git --git-dir="$tmp/remote.git" config receive.advertisePushOptions true
git init -q -b main "$wt"
git -C "$wt" commit -q --allow-empty -m init
git -C "$wt" remote add origin "$tmp/remote.git"
git -C "$wt" push -q origin main
git -C "$wt" checkout -q -b feat
commit() { git -C "$wt" commit -q --allow-empty -m "$1" && git -C "$wt" rev-parse HEAD; }
one=$(commit one)
# The repo's own pre-push hook logs its argv and stdin, and fails while own.fail exists. A hook is written as a new file,
# never through a link.
own_hook() {  # own_hook <hooks dir>
  mkdir -p "$1"
  rm -f "$1/pre-push"
  printf '#!/bin/sh\necho "argv: $*" >>"%s/own.log"\ncat >>"%s/own.log"\n[ ! -e "%s/own.fail" ]\n' "$tmp" "$tmp" "$tmp" \
    >"$1/pre-push"
  chmod +x "$1/pre-push"
}
own_hook "$wt/.git/hooks"
# A hook git does not run for the repo: if cos ran it, it would fail the push.
wrong_hook() { rm -f "$1/pre-push"; printf '#!/bin/sh\necho "not the repo hook" >&2\nexit 1\n' >"$1/pre-push"; }

push() {  # push <git args...>: $git (git) in $in (the worktree) on the lead's PATH as $as (h-lead; empty: no LEDGER_AS)
  status=0  # with COS_ROLE=$role (lead), as cos start launches a lead
  out=$(cd "${in-$wt}" && { [[ -z ${as-h-lead} ]] || export LEDGER_AS=${as-h-lead} COS_ROLE=${role-lead}; } &&
    PATH=$lead_path "${git-git}" "$@" 2>&1) || status=$?
}
remote() { git --git-dir="$tmp/remote.git" rev-parse -q --verify "refs/heads/$1" || true; }
refused() {  # refused <label> <line>: the last push failed, with line in its output
  [[ $status -ne 0 ]] || fail "$1: pushed: $out"
  grep -qxF -- "$2" <<<"$out" || fail "$1: no line '$2' in: $out"
}
pushed() {  # pushed <label> <branch> <sha>: the last push passed and the remote's branch is sha
  [[ $status -eq 0 ]] || fail "$1: exited $status: $out"
  [[ $(remote "$2") == "$3" ]] || fail "$1: the remote's $2 is '$(remote "$2")', want $3: $out"
}
verified() {  # verified <sha>: cos verify's passing record of make test at sha, where verify.judge reads it
  mkdir -p "$COS_STATE/verify"
  touch "$COS_STATE/verify/$1.running"  # the marker a run makes before its record
  jq -n --arg s "$1" '{sha: $s, command: "make test", verdict: "pass", exit: 0, why: [], units: null}' \
    >"$COS_STATE/verify/$1.json"
}
checked() {  # checked <sha>: a brief check at sha that reads clean
  mkdir -p "$wt/.cos/brief-check"
  printf '# sha: %s\n## Rules\n(none)\n## Writers\n(none)\n## Deleting paths\n(none)\n' "$1" >"$wt/.cos/brief-check/$1.md"
}
unready() {  # unready <local ref> <sha> [verify|brief]: the hook's line for it, both gates failing, or the one named
  local v="not verified at ${2:0:7}: no record" b="rules not checked at ${2:0:7}: .cos/brief-check/$2.md is missing"
  local why="$v; $b" run="cos verify and the brief check (step 3 of your terms)"
  case ${3-} in
    verify) why=$v run="cos verify" ;;
    brief) why=$b run="the brief check (step 3 of your terms)" ;;
  esac
  printf "cos: %s at %s is not ready: %s. Run %s at it, then push again; cos holds a lead's push until its head is ready, and there is no bypass" \
    "$1" "${2:0:7}" "$why" "$run"
}

push push -u origin feat
refused "an unready head" "$(unready refs/heads/feat "$one")"
[[ -z $(remote feat) ]] || fail "an unready head reached the remote: $out"
# The command git runs is the hook's path in single quotes: cos/shims under a path with a space and a quote holds too.
ln -s "$root" "$tmp/it's cos"
lead_path=$tmp/it\'s\ cos/shims:${lead_path#*:} push push origin feat
refused "an unready head, cos at a path with a space and a quote" "$(unready refs/heads/feat "$one")"
# A dry run publishes nothing: it runs the repo's own hook as git would, not cos's.
rm -f "$tmp/own.log"
for opt in --dry-run -nv; do
  push push "$opt" origin feat
  [[ $status -eq 0 && -z $(remote feat) ]] || fail "a dry run ($opt) of an unready head: exited $status: $out"
done
[[ $(grep -c "^refs/heads/feat $one " "$tmp/own.log") == 2 ]] || fail "a dry run did not run the repo's hook: $out"
rm "$tmp/own.log"
push push -n --no-dry-run origin feat
refused "a dry run undone by --no-dry-run" "$(unready refs/heads/feat "$one")"
# A push with --recurse-submodules=only (its value in the next argument too, or a prefix of the option) publishes no
# commit of this repository, so it passes as a dry run does; a later --recurse-submodules or --no-recurse-submodules
# undoes it.
for opts in "--recurse-submodules=only" "--recurse-submodules only" "--recurse-submodules=check --recu=only"; do
  read -ra o <<<"$opts"
  push push "${o[@]}" origin feat
  [[ $status -eq 0 && -z $(remote feat) ]] || fail "git push $opts of an unready head: exited $status: $out"
done
for opts in "--recurse-submodules=only --recurse-submodules=check" "--recurse-submodules only --no-recurse-submodules"; do
  read -ra o <<<"$opts"
  push push "${o[@]}" origin feat
  refused "git push $opts" "$(unready refs/heads/feat "$one")"
done
# The task's worktree gone, a push from its repo is held, its refusal naming the worktree on one line.
L set h-lead "worktree=$tmp/gone"$'\n'"dir"
push push origin feat
refused "a worktree path with a newline, escaped in one line" \
  "cos: refs/heads/feat at ${one:0:7} is not ready: not verified at ${one:0:7}: no record; rules not checked at ${one:0:7}: worktree $tmp/gone\\ndir is gone. Run cos verify and the brief check (step 3 of your terms) at it, then push again; cos holds a lead's push until its head is ready, and there is no bypass"
L set h-lead "worktree=$wt"
push push origin HEAD:refs/heads/feat
refused "HEAD by refspec" "$(unready HEAD "$one")"
for opt in --no-verify --no-veri; do
  push push "$opt" origin feat
  refused "$opt" "git: cos holds a lead's push to its pre-push hook, which $opt would skip; there is no bypass. Make the head ready (cos verify; the brief check, step 3 of your terms), then push without it."
done
# A later --verify undoes it, as git reads them, and so does --no-no-verify.
for opts in "--no-verify --verify" "--no-veri --no-no-v"; do
  read -ra o <<<"$opts"
  push push "${o[@]}" origin feat
  refused "$opts" "$(unready refs/heads/feat "$one")"
done
# No config of the caller's turns cos's hook off or replaces it: not its own -c (a -c include.path= among them),
# --config-env nor GIT_CONFIG_COUNT, and not a hooks dir of its own. The shim names the hook cos-push-hold-<its pid>,
# and a caller that execs git keeps its pid for the shim, as this one does: @H@ in an argument or a GIT_CONFIG_KEY_<n>
# reads as that name, and the inc.cfg it writes turns that hook off.
cat >"$tmp/named-git" <<'SH'
#!/usr/bin/env bash
h=cos-push-hold-$$
printf '[hook "%s"]\n\tenabled = false\n' "$h" >"${0%/*}/inc.cfg"
for k in ${!GIT_CONFIG_KEY_*}; do export "$k=${!k//@H@/$h}"; done
exec git "${@//@H@/$h}"
SH
chmod +x "$tmp/named-git"
not_off() {  # not_off <git options...>: a push with those options before push still meets cos's refusal
  git=$tmp/named-git push "$@" push origin feat
  refused "a caller's $*" "$(unready refs/heads/feat "$one")"
}
not_off -c "core.hooksPath=$tmp/x"
not_off -c core.hooksPath=/dev/null
not_off -c hook.@H@.enabled=false
not_off -c hook.@H@.command=true
not_off -c hook.@H@.event=
OFF=false not_off --config-env=hook.@H@.enabled=OFF
not_off -c "include.path=$tmp/inc.cfg"
GIT_CONFIG_COUNT=2 GIT_CONFIG_KEY_0=hook.@H@.enabled GIT_CONFIG_VALUE_0=false GIT_CONFIG_KEY_1=hook.@H@.event \
  GIT_CONFIG_VALUE_1= git=$tmp/named-git push push origin feat
refused "a caller's GIT_CONFIG_COUNT" "$(unready refs/heads/feat "$one")"
# The repo's own config hooks named cos-push-hold and cos (cos's earlier names), each for pre-push and another event,
# stay the repo's: cos still refuses, and on a ready push below both run for each event.
printf '#!/bin/sh\necho "$*" >>"%s/named.log"\ncat >/dev/null\n' "$tmp" >"$tmp/named"
chmod +x "$tmp/named"
sq() { local q="'" e="'\\''"; printf "'%s'" "${1//$q/$e}"; }  # sq <word>: the word quoted for the shell git runs it in
for h in cos-push-hold cos; do
  git -C "$wt" config "hook.$h.command" "$(sq "$tmp/named") $h"
  git -C "$wt" config --add "hook.$h.event" pre-push
  git -C "$wt" config --add "hook.$h.event" reference-transaction
done
push push origin feat
refused "the repo's config hooks named cos-push-hold and cos" "$(unready refs/heads/feat "$one")"
[[ -z $(remote feat) ]] || fail "a refused push reached the remote: $out"
# A caller's exported variable reaches git, its hooks and gh's extensions as the caller set it, whatever its name: each
# name the shims assign (read from their source) carries a value of the caller's, and a config hook of the repo's and
# the fake's env print what they get.
names=$(sed '/^ *#/d' "$root"/shims/* | grep -oE '(^|[ ;(])[a-z_][a-z0-9_]*=|for [a-z_][a-z0-9_]* ' |
  sed -E 's/^[ ;(]//; s/^for //; s/[= ]$//' | sort -u)
[[ $names == *bin* ]] || fail "no variable read from the shims: $names"
vars=()
for v in $names; do vars+=("$v=the caller's $v"); done
printf '#!/bin/sh\nenv >"%s/hook.env"\ncat >/dev/null\n' "$tmp" >"$tmp/env-hook"
chmod +x "$tmp/env-hook"
git -C "$wt" config hook.env.command "$(sq "$tmp/env-hook")"
git -C "$wt" config hook.env.event pre-push
out=$(cd "$wt" && env "${vars[@]}" LEDGER_AS=h-lead COS_ROLE=lead PATH="$lead_path" git push origin feat 2>&1) || true
gh_env=$(cd "$wt" && env "${vars[@]}" LEDGER_AS=h-lead COS_ROLE=lead GH_TOKEN=x PATH="$lead_path" gh env 2>&1) || true
for kv in "${vars[@]}"; do
  grep -qxF -- "$kv" "$tmp/hook.env" ||
    fail "the repo's hook got $(grep "^${kv%%=*}=" "$tmp/hook.env" || echo "no ${kv%%=*}"), not $kv: $out"
  grep -qxF -- "$kv" <<<"$gh_env" || fail "gh's extension got $(grep "^${kv%%=*}=" <<<"$gh_env" || echo "no ${kv%%=*}"), not $kv"
done
git -C "$wt" config --remove-section hook.env

verified "$one"
push push origin feat
refused "a verified head with no brief check" "$(unready refs/heads/feat "$one" brief)"
checked "$one"
touch "$tmp/own.fail"
push push origin feat
[[ $status -ne 0 && -z $(remote feat) ]] || fail "the repo's failing hook let a ready head through: $out"
rm "$tmp/own.fail" "$tmp/own.log" "$tmp/named.log"
push push -u origin feat
pushed "a ready head" feat "$one"
# The remote had no feat, so its object id is git's zero id, as long as any other (40 digits, 64 under sha256).
[[ $(cat "$tmp/own.log") == "argv: origin $tmp/remote.git
refs/heads/feat $one refs/heads/feat ${one//?/0}" ]] ||
  fail "the repo's hook did not get git's argv and stdin: $(cat "$tmp/own.log")"
for h in cos-push-hold cos; do
  grep -qxF "$h origin $tmp/remote.git" "$tmp/named.log" && grep -qx "$h committed" "$tmp/named.log" ||
    fail "the repo's config hook $h did not run for pre-push and reference-transaction: $(cat "$tmp/named.log")"
  git -C "$wt" config --remove-section "hook.$h"
done
# A remote named --exempt, which git takes, reaches cos's hook as git's argument, not as a mode of its own.
git -C "$wt" config remote.--exempt.url "$tmp/remote.git"
push push -- --exempt feat:refs/heads/dash
pushed "a ready head to a remote named --exempt" dash "$one"
git -C "$wt" config --remove-section remote.--exempt
# Input the hook cannot read as git's records holds the push, and the refusal names the plain form.
status=0
out=$(cd "$wt" && printf 'x\n' | LEDGER_AS=h-lead PATH=$lead_path "$root/bin/prepush.py" hook origin "$tmp/remote.git" 2>&1) ||
  status=$?
refused "input the hook cannot read" \
  "cos: cannot read git's input x\\n, so cos holds this push; there is no bypass. Push in the plain form: git push origin HEAD:refs/heads/<branch>"
# A branch whose name has a no-break space, which git takes, and a local ref with ASCII spaces (a reflog lookup).
nbsp=nb$'\xc2\xa0'sp
git -C "$wt" branch -q "$nbsp" "$one"
push push origin "$nbsp"
pushed "a ready branch whose name has a no-break space" "$nbsp" "$one"
git -C "$wt" branch -q -D "$nbsp"
push push origin "HEAD@{0 seconds ago}:refs/heads/spaced"
pushed "a ready commit named with spaces" spaced "$one"
push push origin "HEAD@{0 seconds"$'\n'"ago}:refs/heads/newline"
pushed "a ready commit named with a newline" newline "$one"
push push -o --no-verification-note origin feat:refs/heads/opt
pushed "a ready head with the push option --no-verification-note" opt "$one"
git -C "$wt" tag -a v1 -m v1 "$one"
push push origin v1
[[ $status -eq 0 && $(git --git-dir="$tmp/remote.git" rev-parse -q --verify refs/tags/v1) == $(git -C "$wt" rev-parse v1) ]] ||
  fail "an annotated tag of a ready commit: exited $status: $out"
# git sends a tag's own object, whatever a replace ref shows: a tag of an unready commit, replaced by v1, is held.
side=$(git -C "$wt" commit-tree -p "$one" -m side "$one^{tree}")
git -C "$wt" tag -a v2 -m v2 "$side"
git -C "$wt" replace "$(git -C "$wt" rev-parse v2)" "$(git -C "$wt" rev-parse v1)"
push push origin v2
refused "a tag of an unready commit, replaced by a tag of a ready one" "$(unready refs/tags/v2 "$side")"
git -C "$wt" replace -d "$(git -C "$wt" rev-parse v2)" >/dev/null
git -C "$wt" tag -a tree1 -m tree1 "$one^{tree}"
tree1=$(git -C "$wt" rev-parse tree1)
push push origin tree1
refused "a tag of a tree" "cos: refs/tags/tree1 at ${tree1:0:7} points at no commit, so no check can make it ready; ask your chief"
verified "$tree1"
checked "$tree1"
push push origin tree1
refused "a tag of a tree, with receipts at its sha" "cos: refs/tags/tree1 at ${tree1:0:7} points at no commit, so no check can make it ready; ask your chief"

git -C "$wt" branch -q ready "$one"
two=$(commit two)
push push origin feat
refused "a push once the head moved" "$(unready refs/heads/feat "$two")"
push push origin ready:refs/heads/r1
pushed "another branch's ready commit by refspec, HEAD unready" r1 "$one"
verified "$two"
checked "$two"
git -C "$wt" checkout -q -b other
three=$(commit three)
git -C "$wt" checkout -q feat
push push origin other
refused "another branch's unready commit, HEAD ready" "$(unready refs/heads/other "$three")"
[[ -z $(remote other) ]] || fail "the unready branch reached the remote"

# A matching push sends each branch the remote has too: main and feat (the rest are the remote's alone).
git -C "$wt" checkout -q main
m1=$(commit m1)
git -C "$wt" checkout -q feat
init=$(remote main)
matching() {  # matching <git args...>: a matching push, with main unready, sends nothing
  push "$@"
  refused "git $*, main unready" "$(unready refs/heads/main "$m1")"
  [[ $(remote main) == "$init" && $(remote feat) == "$one" ]] || fail "git $*: the remote moved: $out"
}
matching push origin :
matching -c push.default=matching push origin
verified "$m1"
checked "$m1"
push push origin :
pushed "a matching push of ready heads" main "$m1"
[[ $(remote feat) == "$two" ]] || fail "the matching push left feat at $(remote feat)"

no_delete() {  # no_delete <git args...>: a delete of r1 is refused
  push "$@"
  refused "git $*" "cos: a lead does not delete a remote branch (refs/heads/r1); ask your chief"
  [[ $(remote r1) == "$one" ]] || fail "git $* deleted r1"
}
no_delete push origin :r1
no_delete push -d origin r1
no_delete push --delete origin r1

# gh pr create's own push, through the gh shim.
push_gh() {  # push_gh <gh args...>
  status=0
  out=$(cd "$wt" && LEDGER_AS=h-lead COS_ROLE=lead GH_TOKEN=x PATH=$lead_path gh "$@" 2>&1) || status=$?
}
four=$(commit four)
for args in "pr create --fill" "-R o/r pr create" "--repo o/r pr new"; do
  read -ra o <<<"$args"
  push_gh "${o[@]}"
  refused "gh $args's push of an unready head" "$(unready HEAD "$four")"
done
[[ -z $(remote feat-pr) ]] || fail "gh pr create pushed an unready head"
# Any other gh command, an extension that stashes among them, runs with cos/shims off its PATH, as before the hold.
git init -q -b main "$tmp/ext"
git -C "$tmp/ext" commit -q --allow-empty -m ext
echo x >"$tmp/ext/f"
git -C "$tmp/ext" add f
push_gh stash
[[ $status -eq 0 && $(git -C "$tmp/ext" stash list) == "stash@{0}: On main: ext" ]] ||
  fail "gh stash, an extension's: exited $status: $out"
verified "$four"
checked "$four"
push_gh pr create --fill
pushed "gh pr create's push of a ready head" feat-pr "$four"

# Only a lead's push of its task's repository is held: one with another COS_ROLE (a unit under scripts/test.py, whose
# LEDGER_AS and LEDGER_DIR are junk) or from another repository (a test's scratch one, under a lead's environment)
# pushes an unready commit.
loose=$(commit loose)
role=leaked-cos-role push push origin feat
pushed "a push whose COS_ROLE is not lead" feat "$loose"
git init -q --bare "$tmp/scratch-remote.git"
git init -q -b main "$tmp/scratch"
git -C "$tmp/scratch" commit -q --allow-empty -m scratch
in=$tmp/scratch push push "$tmp/scratch-remote.git" main
[[ $status -eq 0 && -n $(git --git-dir="$tmp/scratch-remote.git" rev-parse -q --verify refs/heads/main) ]] ||
  fail "a lead's push from another repository: exited $status: $out"
scratch_pushed() {  # scratch_pushed <label> <branch>: the last push passed and the scratch remote has branch
  [[ $status -eq 0 && -n $(git --git-dir="$tmp/scratch-remote.git" rev-parse -q --verify "refs/heads/$2") ]] ||
    fail "$1: exited $status: $out"
}
# With the task's worktree gone its repository is its repo's, so a push from another one still passes.
L set h-lead "worktree=$tmp/gone"
in=$tmp/scratch push push "$tmp/scratch-remote.git" main:refs/heads/gone-worktree
scratch_pushed "a push from another repository, the task's worktree gone" gone-worktree
L set h-lead "worktree=$wt"
# --no-verify, which skips cos's hook, and a git before 2.54, which runs none in its config, are refused only on a push
# cos holds: one from another repository passes, while one from there into the task's worktree with -C does not.
in=$tmp/scratch push push --no-verify "$tmp/scratch-remote.git" main:refs/heads/no-verify
scratch_pushed "--no-verify on a push from another repository" no-verify
in=$tmp/scratch push -C "$wt" push --no-verify origin feat
refused "--no-verify, from another repository with -C the task's worktree" "git: cos holds a lead's push to its pre-push hook, which --no-verify would skip; there is no bypass. Make the head ready (cos verify; the brief check, step 3 of your terms), then push without it."
mkdir "$tmp/oldgit"
printf '#!/bin/sh\n[ "$1" != version ] || { echo "git version 2.53.0"; exit 0; }\nexec "%s" "$@"\n' "$(command -v git)" \
  >"$tmp/oldgit/git"
chmod +x "$tmp/oldgit/git"
old_path=$root/shims:$tmp/oldgit:${lead_path#*:}
lead_path=$old_path push push origin feat
refused "git 2.53" "git: cos holds a lead's push with a pre-push hook in git's config, which needs git >= 2.54; $tmp/oldgit/git is 2.53.0."
# Help for git push (-h, alone or in a short cluster, and --help, here through a man viewer that echoes the page) is
# git's, before any check of cos's.
for opt in -h -vh; do
  lead_path=$old_path push push "$opt" origin feat
  [[ $out == "usage: git push "* ]] || fail "git push $opt, git 2.53: exited $status: $out"
done
lead_path=$old_path push -c man.viewer=t -c man.t.cmd=echo push --help
[[ $status -eq 0 && $out == git-push ]] || fail "git push --help, git 2.53: exited $status: $out"
in=$tmp/scratch lead_path=$old_path push push "$tmp/scratch-remote.git" main:refs/heads/old-git
scratch_pushed "git 2.53 on a push from another repository" old-git
notyet=$(commit notyet)
push push origin feat
refused "the lead's unready head after those" "$(unready refs/heads/feat "$notyet")"
# Repositories compare by file identity: the git dir named in another case, one directory on a case-insensitive disk,
# is the task's, and a bare repository whose name ends in a space is not the one without that space.
if [[ -d $tmp/WT ]]; then
  push --git-dir="$tmp/WT/.git" push origin feat
  refused "the git dir named in another case" "$(unready refs/heads/feat "$notyet")"
fi
git clone -q --bare "$wt" "$tmp/bare"
git clone -q --bare "$wt" "$tmp/bare "
L set h-lead "worktree=$tmp/bare"
in="$tmp/bare " push push "$tmp/scratch-remote.git" "$notyet:refs/heads/spaced"
[[ $status -eq 0 && $(git --git-dir="$tmp/scratch-remote.git" rev-parse -q --verify refs/heads/spaced) == "$notyet" ]] ||
  fail "a push from a bare repository whose name ends in a space, the task's without it: exited $status: $out"
L set h-lead "worktree=$wt"

L set h-lead brief=
five=$(commit five)
push push origin feat
refused "a check-only task's unverified head" "$(unready refs/heads/feat "$five" verify)"
verified "$five"
push push origin feat
pushed "a check-only task's verified head, no brief check" feat "$five"
L set h-lead check=
six=$(commit six)
push push origin feat
pushed "a task with neither field" feat "$six"
push push origin :r1
pushed "a delete by a task with neither field" r1 ""
no_verify=$(commit no-verify)
push push --no-verify origin feat
pushed "--no-verify by a task with neither field" feat "$no_verify"

L new 123 "an all-digit task"
L set 123 "check=make test" "worktree=$wt"
seven=$(commit seven)
as=123 push push origin feat
refused "an all-digit task's unverified head" "$(unready refs/heads/feat "$seven" verify)"
as=nobody push push origin feat
pushed "a lead whose LEDGER_AS names no task, in a ledger with tasks (a test's own)" feat "$seven"
# A chief's push (COS_ROLE=chief) reads no ledger, and pushes and deletes as git would.
: >"$tmp/ledger.log"
as=chief role=chief push push origin feat
pushed "a chief's push" feat "$seven"
as=chief role=chief push push origin "$one:refs/heads/r1"
pushed "a chief's push by refspec" r1 "$one"
as=chief role=chief push push origin :r1
pushed "a chief's delete" r1 ""
[[ ! -s $tmp/ledger.log ]] || fail "a chief's push read the ledger: $(cat "$tmp/ledger.log")"
mv "$LEDGER_DIR/events.jsonl" "$tmp/events.keep"
commit held-by-missing >/dev/null
push push origin feat
refused "a ledger with no events.jsonl" \
  "cos: cannot read task h-lead from the ledger (ledger board --all --json: it has no events), so cos holds this push; there is no bypass"
[[ $(remote feat) == "$seven" ]] || fail "a ledger with no events.jsonl let the push through"
# A push for which git gives no ref update (of what the remote has already) reads no ledger.
push push origin "$seven:refs/heads/feat"
[[ $status -eq 0 ]] || fail "a push of what the remote has, with no events.jsonl: exited $status: $out"
mv "$tmp/events.keep" "$LEDGER_DIR/events.jsonl"
# A ledger with events but no task, one holding only a request, is a healthy one with no task of the lead's.
LEDGER_DIR=$tmp/requests L request "a human's request"
LEDGER_DIR=$tmp/requests push push origin feat:refs/heads/req
pushed "a ledger holding only a request" req "$(git -C "$wt" rev-parse HEAD)"

L set h-lead "check=make test"
echo garbage >>"$LEDGER_DIR/events.jsonl"
eight=$(commit eight)
push push origin feat
[[ $status -ne 0 && $out == "cos: cannot read task h-lead from the ledger (ledger board --all --json: "*"), so cos holds this push; there is no bypass"* ]] ||
  fail "an unreadable ledger: exited $status: $out"
[[ $(remote feat) == "$seven" ]] || fail "an unreadable ledger let the push through"
push push --no-verify origin feat
refused "--no-verify while the ledger cannot be read" "git: cos holds a lead's push to its pre-push hook, which --no-verify would skip; there is no bypass. Make the head ready (cos verify; the brief check, step 3 of your terms), then push without it."

# With no LEDGER_AS the push runs no cos check, and the repo's own hook (here its core.hooksPath, relative) still runs;
# the hook left in .git/hooks, which git no longer reads, would fail it.
git -C "$wt" config core.hooksPath .own-hooks
own_hook "$wt/.own-hooks"
wrong_hook "$wt/.git/hooks"
: >"$tmp/ledger.log"
rm -f "$tmp/own.log"
as= push push origin feat
pushed "a push with no LEDGER_AS" feat "$eight"
[[ ! -s $tmp/ledger.log ]] || fail "a push with no LEDGER_AS read the ledger: $(cat "$tmp/ledger.log")"
grep -qx "refs/heads/feat $eight refs/heads/feat $seven" "$tmp/own.log" || fail "the repo's hook did not run: $out"
# A lead's push runs that hook too, after cos's.
sed '$d' "$LEDGER_DIR/events.jsonl" >"$tmp/events" && mv "$tmp/events" "$LEDGER_DIR/events.jsonl"
L set h-lead check=
rm -f "$tmp/own.log"
nine=$(commit nine)
push push origin feat
pushed "a lead's push, the repo's core.hooksPath set" feat "$nine"
grep -qx "refs/heads/feat $nine refs/heads/feat $eight" "$tmp/own.log" || fail "the repo's core.hooksPath hook did not run"

wait "$slow"
slow=
grep -qxF "cos: cannot read task h-lead from the ledger (ledger board --all --json: no answer in 30 s), so cos holds this push; there is no bypass" "$tmp/slow.out" &&
  grep -qx "exit 1" "$tmp/slow.out" && [[ -z $(git --git-dir="$tmp/slow-remote.git" rev-parse -q --verify refs/heads/main) ]] ||
  fail "a ledger that never answers: $(cat "$tmp/slow.out")"

echo "prepush: ok"
