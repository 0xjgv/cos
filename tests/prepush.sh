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
# Each script this test writes reads the fixture's directory and tree from these, quoted inside a body of its own, so a
# quote in TMPDIR reads as no shell source.
export FIXTURE_DIR=$tmp FIXTURE_TREE=${root%/cos}
# Each repository starts from an empty template: a caller's could link a fixture hook to a file of the caller's.
export GIT_TEMPLATE_DIR=$tmp/template
mkdir -p "$tmp/bin" "$tmp/ghbin" "$COS_STATE" "$GIT_TEMPLATE_DIR"
# This tree's ledger, each call logged.
cat >"$tmp/bin/ledger" <<'SH'
#!/bin/sh
echo "$*" >>"$FIXTURE_DIR/ledger.log"
exec python3.13 -c 'import sys; sys.path.insert(0, sys.argv.pop(1)); from cos.ledger.cli import main; sys.exit(main())' "$FIXTURE_TREE" "$@"
SH
# gh pr create with no --head pushes the branch with the git on its PATH, as this fake does; its stash command, as an
# extension might, stashes in a scratch repository of its own, and its env command prints each line of caller.env (a
# variable and the caller's value) that its environment holds, and nothing else.
cat >"$tmp/ghbin/gh" <<'SH'
#!/bin/sh
[ "$1" != env ] || { env | grep -xFf "$FIXTURE_DIR/caller.env"; exit 0; }
[ "$1" != stash ] || exec git -C "$FIXTURE_DIR/ext" stash push -q -m ext
exec git push -q --set-upstream origin "HEAD:refs/heads/$(git branch --show-current)-pr"
SH
# A git that says it is 2.53, which runs no hook defined in config, or what FIXTURE_GIT_VERSION says.
mkdir "$tmp/oldgit"
printf '#!/bin/sh\n[ "$1" != version ] || { echo "${FIXTURE_GIT_VERSION-git version 2.53.0}"; exit 0; }\nexec "%s" "$@"\n' \
  "$(command -v git)" >"$tmp/oldgit/git"
chmod +x "$tmp/bin/ledger" "$tmp/ghbin/gh" "$tmp/oldgit/git"
lead_path=$root/shims:$tmp/ghbin:$tmp/bin:$PATH
old_path=$root/shims:$tmp/oldgit:${lead_path#*:}
L() { LEDGER_AS=driver "$tmp/bin/ledger" "$@" >/dev/null; }
L new h-lead "the lead's task"
L set h-lead "brief=/briefs/h.md" "check=make test" "worktree=$tmp/wt" "repo=$tmp/wt"
# A ledger that never answers passes the push once 30 s are up, well before the fake's 90 s: that push runs beside the
# rest, and the end waits for it.
mkdir -p "$tmp/slow"
printf '#!/bin/sh\nexec sleep 90\n' >"$tmp/slow/ledger"
chmod +x "$tmp/slow/ledger"
git init -q --bare "$tmp/slow-remote.git"
git init -q -b main "$tmp/slow-wt"
git -C "$tmp/slow-wt" commit -q --allow-empty -m slow
set -m  # the push gets a process group of its own, which cleanup ends
(
  cd "$tmp/slow-wt"
  start=$SECONDS st=0
  LEDGER_AS=h-lead COS_ROLE=lead PATH=$tmp/slow:$lead_path git push "$tmp/slow-remote.git" main || st=$?
  echo "exit $st after $((SECONDS - start)) s"
) </dev/null >"$tmp/slow.out" 2>&1 &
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
  printf '#!/bin/sh\necho "argv: $*" >>"$FIXTURE_DIR/own.log"\ncat >>"$FIXTURE_DIR/own.log"\n[ ! -e "$FIXTURE_DIR/own.fail" ]\n' \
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
# So does push.recurseSubmodules=only in config: cos reads git's effective setting (a command-line flag that overrides
# it is not seen, and such a push passes), as git push reads it, so GIT_CONFIG, a file only git config reads, naming an
# empty one hides nothing; and the shim refuses neither --no-verify nor a git before 2.54 on such a push.
git -C "$wt" config push.recurseSubmodules only
: >"$tmp/empty.cfg"
for label in "" "GIT_CONFIG an empty file" --no-verify "git 2.53"; do
  case $label in
    "") push push origin feat ;;
    GIT_CONFIG*) GIT_CONFIG=$tmp/empty.cfg push push origin feat ;;
    --no-verify) push push --no-verify origin feat ;;
    *) lead_path=$old_path push push origin feat ;;
  esac
  [[ $status -eq 0 && -z $(remote feat) ]] ||
    fail "push.recurseSubmodules=only of an unready head${label:+, $label}: exited $status: $out"
done
git -C "$wt" config --unset push.recurseSubmodules
# The task's worktree gone, or never named, cos cannot identify a push from its repo as the lead's, so it passes (cos
# queue stalls the PR).
L set h-lead "worktree=$tmp/gone"
push push origin feat:refs/heads/gone
pushed "a push from the task's repo, its worktree gone" gone "$one"
L set h-lead worktree=
push push origin feat:refs/heads/unnamed
pushed "a push from the task's repo, no worktree named" unnamed "$one"
# A worktree that is a plain directory inside a checkout (left behind once its own worktree went) is neither a
# worktree's root nor a bare repository, so it names no repository: the checkout's push passes.
mkdir "$wt/leftover"
L set h-lead "worktree=$wt/leftover"
push push origin feat:refs/heads/leftover
pushed "a push from the checkout that holds the plain directory named as the task's worktree" leftover "$one"
rmdir "$wt/leftover"
L set h-lead "worktree=$wt"
# Each refused ref is one line, a character that does not print (a newline in the name the caller gave) escaped.
push push origin "HEAD@{0 seconds"$'\n'"ago}:refs/heads/feat"
refused "an unready commit named with a newline, escaped in one line" "$(unready 'HEAD@{0 seconds\nago}' "$one")"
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
printf '#!/bin/sh\necho "$*" >>"$FIXTURE_DIR/named.log"\ncat >/dev/null\n' >"$tmp/named"
chmod +x "$tmp/named"
sq() { local q="'" e="'\\''"; printf "'%s'" "${1//$q/$e}"; }  # sq <word>: the word quoted for the shell git runs it in
# A hook of the caller's named cos-push-hold-<the shim's pid>, all of the name a caller can know, keeps its command and
# runs, since cos's name ends in random digits too.
git=$tmp/named-git push -c "hook.@H@.command=$(sq "$tmp/named") pid" -c hook.@H@.event=pre-push push origin feat
refused "a caller's hook named cos-push-hold-<pid>" "$(unready refs/heads/feat "$one")"
grep -qxF "pid origin $tmp/remote.git" "$tmp/named.log" ||
  fail "a caller's hook named cos-push-hold-<pid> did not run: $(cat "$tmp/named.log" 2>/dev/null)"
rm "$tmp/named.log"
# The repo's own config hooks named cos-push-hold and cos (cos's earlier names), each for pre-push and another event,
# stay the repo's: cos still refuses, and on a ready push below both run for each event.
for h in cos-push-hold cos; do
  git -C "$wt" config "hook.$h.command" "$(sq "$tmp/named") $h"
  git -C "$wt" config --add "hook.$h.event" pre-push
  git -C "$wt" config --add "hook.$h.event" reference-transaction
done
push push origin feat
refused "the repo's config hooks named cos-push-hold and cos" "$(unready refs/heads/feat "$one")"
[[ -z $(remote feat) ]] || fail "a refused push reached the remote: $out"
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
# A caller's exported variable reaches git, its hooks, gh's extensions and the probes the shims run as the caller set
# it, whatever its name: each name the shims assign (read from their source) carries a value of the caller's, its line
# in caller.env. A config hook of the repo's and the fake gh's env print each such line their environment holds, and
# nothing else. The git after the shim on PATH, a dispatcher, runs git only while each holds the caller's value, else
# fails: a probe that saw a value of the shim's would refuse a ready push (git version) or pass an unready one
# (prepush.py scope).
names=$(sed '/^ *#/d' "$root"/shims/* | grep -oE '(^|[ ;(])[a-z_][a-z0-9_]*=|for [a-z_][a-z0-9_]* ' |
  sed -E 's/^[ ;(]//; s/^for //; s/[= ]$//' | sort -u)
[[ $names == *bin* ]] || fail "no variable read from the shims: $names"
vars=()
for v in $names; do vars+=("$v=the caller's $v"); done
printf '%s\n' "${vars[@]}" | sort >"$tmp/caller.env"
mkdir "$tmp/dispatch"
printf '#!/bin/sh\nenv | grep -xFf "$FIXTURE_DIR/caller.env" | sort | cmp -s - "$FIXTURE_DIR/caller.env" || exit 1\nexec "%s" "$@"\n' \
  "$(command -v git)" >"$tmp/dispatch/git"
printf '#!/bin/sh\nenv | grep -xFf "$FIXTURE_DIR/caller.env" >"$FIXTURE_DIR/hook.env"\ncat >/dev/null\n' >"$tmp/env-hook"
chmod +x "$tmp/env-hook" "$tmp/dispatch/git"
git -C "$wt" config hook.env.command "$(sq "$tmp/env-hook")"
git -C "$wt" config hook.env.event pre-push
dispatched() {  # dispatched <git args...>: a lead's git from the worktree, each name exported and the dispatcher after the shim
  status=0
  out=$(cd "$wt" && env "${vars[@]}" LEDGER_AS=h-lead COS_ROLE=lead PATH="$root/shims:$tmp/dispatch:${lead_path#*:}" \
    git "$@" 2>&1) || status=$?
}
dispatched push origin feat:refs/heads/dispatched
pushed "a ready head, each name the shims assign exported" dispatched "$one"
for kv in "${vars[@]}"; do
  grep -qxF -- "$kv" "$tmp/hook.env" || fail "the repo's hook did not get the caller's ${kv%%=*}"
done
dispatch=$(git -C "$wt" commit-tree -p "$one" -m dispatch "$one^{tree}")
dispatched push origin "$dispatch:refs/heads/dispatched"
refused "an unready commit, each name the shims assign exported" "$(unready "$dispatch" "$dispatch")"
gh_env=$(cd "$wt" && env "${vars[@]}" LEDGER_AS=h-lead COS_ROLE=lead GH_TOKEN=x PATH="$lead_path" gh env 2>&1) || true
for kv in "${vars[@]}"; do
  grep -qxF -- "$kv" <<<"$gh_env" || fail "gh's extension did not get the caller's ${kv%%=*}"
done
git -C "$wt" config --remove-section hook.env
# The shim reads git's version as numbers: 2.54 and later push a ready head, and an earlier one, or none, is refused.
k=0
for v in 2.54 2.54.0 2.59.9 2.60.1 2.100.0 3.0.0 10.1; do
  k=$((k + 1))
  FIXTURE_GIT_VERSION="git version $v" lead_path=$old_path push push origin "$one:refs/heads/v$k"
  pushed "a ready head, git $v" "v$k" "$one"
done
for v in 2.53.0 2.6.0 2.10.0 2.5.4 1.99.0 x; do
  FIXTURE_GIT_VERSION="git version $v" lead_path=$old_path push push origin "$one:refs/heads/vx"
  refused "a ready head, git $v" "git: cos holds a lead's push with a pre-push hook in git's config, which needs git >= 2.54; $tmp/oldgit/git is $v."
done
FIXTURE_GIT_VERSION= lead_path=$old_path push push origin "$one:refs/heads/vx"
refused "a ready head, a git that prints no version" "git: cos holds a lead's push with a pre-push hook in git's config, which needs git >= 2.54; $tmp/oldgit/git is a git that does not say its version."
[[ -z $(remote vx) ]] || fail "a git before 2.54 pushed: $out"
# A remote named scope, which git takes, reaches cos's hook as git's argument, not as a mode of its own: an unready
# commit pushed there is refused.
git -C "$wt" config remote.scope.url "$tmp/remote.git"
odd=$(git -C "$wt" commit-tree -p "$one" -m odd "$one^{tree}")
push push scope "$odd:refs/heads/odd"
refused "an unready commit to a remote named scope" "$(unready "$odd" "$odd")"
[[ -z $(remote odd) ]] || fail "an unready commit reached a remote named scope: $out"
git -C "$wt" config --remove-section remote.scope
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
# A tag of a tree gives the hook no commit to judge, so it passes.
git -C "$wt" tag -a tree1 -m tree1 "$one^{tree}"
push push origin tree1
[[ $status -eq 0 && $(git --git-dir="$tmp/remote.git" rev-parse -q --verify refs/tags/tree1) == $(git -C "$wt" rev-parse tree1) ]] ||
  fail "a tag of a tree: exited $status: $out"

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

# A delete gives the hook no commit to judge, so it passes, and so does a tag of a tree, while the rest of the same push
# is judged: one unready commit among them holds them all.
git -C "$wt" tag -a tree2 -m tree2 "$one^{tree}"
mixed=$(git -C "$wt" commit-tree -p "$one" -m mixed "$one^{tree}")
push push origin :r1 tree2 "$mixed:refs/heads/mixed"
refused "a delete and a tag of a tree beside an unready commit" "$(unready "$mixed" "$mixed")"
[[ $(grep -c '^cos: ' <<<"$out") == 1 && $(remote r1) == "$one" ]] ||
  fail "a delete and a tag of a tree beside an unready commit: refused other than the commit, or r1 moved: $out"
deleted() {  # deleted <git args...>: a delete of r1 passes; r1 is pushed again after
  push "$@"
  pushed "git $*" r1 ""
  push push origin "$one:refs/heads/r1"
  pushed "a ready commit to r1" r1 "$one"
}
deleted push origin :r1
deleted push -d origin r1
deleted push --delete origin r1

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
# --no-verify, which skips cos's hook, and a git before 2.54, which runs none in its config, are refused only on a push
# cos holds: one from another repository passes, while one from there into the task's worktree with -C does not.
in=$tmp/scratch push push --no-verify "$tmp/scratch-remote.git" main:refs/heads/no-verify
scratch_pushed "--no-verify on a push from another repository" no-verify
in=$tmp/scratch push -C "$wt" push --no-verify origin feat
refused "--no-verify, from another repository with -C the task's worktree" "git: cos holds a lead's push to its pre-push hook, which --no-verify would skip; there is no bypass. Make the head ready (cos verify; the brief check, step 3 of your terms), then push without it."
lead_path=$old_path push push origin feat
refused "git 2.53" "git: cos holds a lead's push with a pre-push hook in git's config, which needs git >= 2.54; $tmp/oldgit/git is 2.53.0."
# Help for git push (-h, alone or in a short cluster, --help-all, and --help, here through a man viewer that echoes the
# page) and git's completion queries are git's, before any check of cos's.
for opt in -h -vh --help-all; do
  lead_path=$old_path push push "$opt" origin feat
  [[ $out == "usage: git push "* ]] || fail "git push $opt, git 2.53: exited $status: $out"
done
for opt in --git-completion-helper --git-completion-helper-all; do
  lead_path=$old_path push push "$opt"
  [[ $status -eq 0 && " $out " == *" --dry-run "* ]] || fail "git push $opt, git 2.53: exited $status: $out"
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
# A bare repository named as the task's worktree is its repository, and a directory inside it names none.
in=$tmp/bare push push "$tmp/scratch-remote.git" "$notyet:refs/heads/bare"
refused "a push from the task's bare repository" "$(unready "$notyet" "$notyet")"
L set h-lead "worktree=$tmp/bare/refs"
in=$tmp/bare push push "$tmp/scratch-remote.git" "$notyet:refs/heads/bare-refs"
scratch_pushed "a push from the bare repository that holds the directory named as the task's worktree" bare-refs
L set h-lead "worktree=$wt"
# With no python3 on PATH, prepush.py cannot say a push is the lead's, so it passes as git would.
mkdir "$tmp/nopy"
for c in git cat od tr; do ln -s "$(command -v "$c")" "$tmp/nopy/$c"; done
nopy=$(commit nopy)
lead_path=$root/shims:$tmp/nopy push push origin feat
pushed "a lead's unready head, no python3 on PATH" feat "$nopy"
# Scope never fails on what the ledger shows: a task whose fields are no dict, or whose worktree is no string, holds a
# NUL or a lone surrogate, names no repository, so prepush.py scope prints nothing, not even an error, cos's hook passes
# what git hands it, and the push passes.
mkdir "$tmp/odd"
printf '#!/bin/sh\ncat "$FIXTURE_DIR/odd/show.json"\n' >"$tmp/odd/ledger"
chmod +x "$tmp/odd/ledger"
k=0
for show in '{"id": "h-lead", "state": "todo", "fields": []}' \
  '{"id": "h-lead", "state": "todo", "fields": {"check": "make test", "worktree": "x\u0000y"}}' \
  '{"id": "h-lead", "state": "todo", "fields": {"check": "make test", "worktree": 5}}' \
  '{"id": "h-lead", "state": "todo", "fields": {"check": "make test", "worktree": "\ud800"}}'; do
  printf '%s\n' "$show" >"$tmp/odd/show.json"
  got=$(cd "$wt" && LEDGER_AS=h-lead PATH=$tmp/odd:$PATH "$root/bin/prepush.py" scope 2>&1) || got="exit $?: $got"
  [[ -z $got ]] || fail "prepush.py scope, the ledger showing $show: $got"
  got=$(cd "$wt" && printf 'refs/heads/feat %s refs/heads/feat %040d\n' "$nopy" 0 |
    LEDGER_AS=h-lead PATH=$tmp/odd:$PATH "$root/bin/prepush.py" hook origin "$tmp/remote.git" 2>&1) || got="exit $?: $got"
  [[ -z $got ]] || fail "prepush.py hook, the ledger showing $show: $got"
  k=$((k + 1))
  lead_path=$root/shims:$tmp/odd:${lead_path#*:} push push origin "feat:refs/heads/odd-$k"
  pushed "a lead's unready head, the ledger showing $show" "odd-$k" "$nopy"
done
got=$(cd "$wt" && printf 'refs/heads/feat %s refs/heads/feat %040d\n' "$nopy" 0 |
  LEDGER_AS=h-lead PATH=$tmp/bin:$PATH "$root/bin/prepush.py" hook origin "$tmp/remote.git" 2>&1) &&
  fail "prepush.py hook, the task's own ledger: passed: $got"
grep -qxF -- "$(unready refs/heads/feat "$nopy")" <<<"$got" || fail "prepush.py hook, the task's own ledger: $got"

L set h-lead brief=
five=$(commit five)
push push origin feat
refused "a check-only task's unverified head" "$(unready refs/heads/feat "$five" verify)"
# The task is found as cos verify finds it, so the hold asks only for a receipt cos verify can write: a dropped task,
# which cos verify refuses, is not held.
L set h-lead state=dropped
push push origin feat:refs/heads/dropped
pushed "a dropped task's unverified head" dropped "$five"
L set h-lead state=todo
verified "$five"
push push origin feat
pushed "a check-only task's verified head, no brief check" feat "$five"
# git pushes a submodule's commits first (--recurse-submodules=on-demand), with the push's -c, cos's hook among them:
# a submodule is no repository of the task's, so cos's hook passes its push, and holds the superproject's.
git init -q --bare -b main "$tmp/sub-remote.git"
git init -q -b main "$tmp/sub"
git -C "$tmp/sub" commit -q --allow-empty -m sub
git -C "$tmp/sub" push -q "$tmp/sub-remote.git" main
git init -q --bare -b main "$tmp/super-remote.git"
git init -q -b main "$tmp/super"
git -C "$tmp/super" -c protocol.file.allow=always submodule add -q "$tmp/sub-remote.git" sub
git -C "$tmp/super" commit -q -m super
git -C "$tmp/super/sub" commit -q --allow-empty -m sub-unready
git -C "$tmp/super" commit -q -am bump
L set h-lead "worktree=$tmp/super"
in=$tmp/super push push --recurse-submodules=on-demand "$tmp/super-remote.git" main
refused "a superproject's unready head, its submodule's commit pushed first" "$(unready refs/heads/main "$(git -C "$tmp/super" rev-parse HEAD)" verify)"
verified "$(git -C "$tmp/super" rev-parse HEAD)"
in=$tmp/super push push --recurse-submodules=on-demand "$tmp/super-remote.git" main
[[ $status -eq 0 && $(git --git-dir="$tmp/super-remote.git" rev-parse main) == $(git -C "$tmp/super" rev-parse HEAD) &&
  $(git --git-dir="$tmp/sub-remote.git" rev-parse main) == $(git -C "$tmp/super/sub" rev-parse HEAD) ]] ||
  fail "a superproject's ready head with --recurse-submodules=on-demand, its submodule's commit unchecked: exited $status: $out"
L set h-lead "worktree=$wt"
L set h-lead check=
six=$(commit six)
push push origin feat
pushed "a task with neither field" feat "$six"
no_verify=$(commit no-verify)
push push --no-verify origin feat
pushed "--no-verify by a task with neither field" feat "$no_verify"

# Nor is an all-digit task, which ledger show reads as an inbox item.
L new 123 "an all-digit task"
L set 123 "check=make test" "worktree=$wt"
seven=$(commit seven)
as=123 push push origin feat
pushed "an all-digit task's unverified head" feat "$seven"
as=nobody push push origin feat:refs/heads/nobody
pushed "a lead whose LEDGER_AS names no task, in a ledger with tasks (a test's own)" nobody "$seven"
# A chief's push (COS_ROLE=chief) reads no ledger, and pushes and deletes as git would.
: >"$tmp/ledger.log"
as=chief role=chief push push origin feat
pushed "a chief's push" feat "$seven"
as=chief role=chief push push origin "$one:refs/heads/r1"
pushed "a chief's push by refspec" r1 "$one"
as=chief role=chief push push origin :r1
pushed "a chief's delete" r1 ""
[[ ! -s $tmp/ledger.log ]] || fail "a chief's push read the ledger: $(cat "$tmp/ledger.log")"

# A ledger that does not name the lead's task passes its push, and the shim its --no-verify (cos queue stalls the PR):
# one with no events.jsonl, one that cannot be read, and one that gives no answer in 30 s (the slow push above).
L set h-lead "check=make test"
mv "$LEDGER_DIR/events.jsonl" "$tmp/events.keep"
missing=$(commit missing)
push push origin feat
pushed "a ledger with no events.jsonl" feat "$missing"
mv "$tmp/events.keep" "$LEDGER_DIR/events.jsonl"
echo garbage >>"$LEDGER_DIR/events.jsonl"
garbled=$(commit garbled)
push push origin feat
pushed "an unreadable ledger" feat "$garbled"
push push --no-verify origin feat:refs/heads/no-verify-unread
pushed "--no-verify while the ledger cannot be read" no-verify-unread "$garbled"
eight=$(commit eight)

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
grep -qx "refs/heads/feat $eight refs/heads/feat $garbled" "$tmp/own.log" || fail "the repo's hook did not run: $out"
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
secs=$(sed -n 's/^exit 0 after \([0-9]*\) s$/\1/p' "$tmp/slow.out")
[[ -n $secs ]] && ((secs < 60)) &&
  [[ $(git --git-dir="$tmp/slow-remote.git" rev-parse -q --verify refs/heads/main) == $(git -C "$tmp/slow-wt" rev-parse HEAD) ]] ||
  fail "a ledger that never answers: $(cat "$tmp/slow.out")"

echo "prepush: ok"
