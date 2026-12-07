# Sourced by the git shim in a subshell: prints the commands the shim's own shell runs, each word quoted (q) or named
# by its place among the caller's arguments.
skip=0 stash= n=0 sub=
for a in "$@"; do
  if [ -n "$stash" ]; then stash=$a; break; fi
  n=$((n + 1))
  if [ "$skip" = 1 ]; then skip=0; continue; fi
  case $a in
    -C|-c|--git-dir|--work-tree|--namespace|--config-env|--attr-source|--shallow-file) skip=1 ;;
    --help) break ;;
    -*) ;;
    stash) stash=push ;;
    *) sub=$a; break ;;
  esac
done
# `git stash list` only reads the shared stash.
case $stash in
  ''|list) ;;
  *)
    echo "git: cos leads may not run git stash: the stash is shared by every worktree of this repository. Commit your work on your branch instead. To see a test fail before your fix, commit, swap the old file in with git show <commit before the fix>:<path> >\"<path>\", run the test, and restore it with git checkout HEAD -- <path>." >&2
    exit 1 ;;
esac
. "${0%/*}/next-path.sh"
printf 'PATH=%s\n' "$(q "$PATH")"
run() { printf 'exec %s "$@"\n' "$(q "$bin")"; exit; }  # git, as the caller ran it
# A lead's push (COS_ROLE=lead and LEDGER_AS, as cos start launches a lead) runs cos's pre-push hook (cos/bin/prepush.py)
# as git's config-defined hook cos-push-hold-<the shim's pid>, a name of its own on each push, so it replaces no hook
# the repo or the caller configures; it holds the push until each commit it sends is ready. Its -c goes right before
# `push`, after all of the caller's options, so it outranks any -c of theirs (a -c include.path= among them) and any
# config file that would turn it off or replace it. git runs config-defined hooks in the order it meets their event
# lines, so the repo's own run before cos's, and the file-backed pre-push hook runs last.
[ "$sub" = push ] && [ -n "${LEDGER_AS:-}" ] && [ "${COS_ROLE:-}" = lead ] || run
# The push's options: help (-h, in a short cluster too, or --help) is git's, before any check of cos's; the last of
# --dry-run (-n, in a short cluster too) and --no-dry-run wins, so does the last of --recurse-submodules=<value> (its
# value in the next argument too) and --no-recurse-submodules, and so does the last of --no-verify and --verify
# (--no-no-verify too): git takes any unambiguous prefix of a long one (--no-verify from --no-veri). An option's
# operand (-o <value>, as the last of a short cluster too) and each argument after -- are no options.
i=0 skip= stop= dry= recurse= no_verify=
for a in "$@"; do
  i=$((i + 1))
  if [ "$i" -le "$n" ] || [ -n "$stop" ]; then continue; fi
  if [ -n "$skip" ]; then [ "$skip" = 1 ] || recurse=$a; skip=; continue; fi
  case $a in
    --|--end-of-options) stop=1 ;;
    --help) run ;;
    --recu*=*) recurse=${a#*=} ;;
    --*=*) ;;
    --dr*) dry=1 ;;
    --no-dr*) dry= ;;
    --recu*) skip=recurse ;;
    --no-recu*) recurse= ;;
    --no-veri*) no_verify=$a ;;
    --veri*|--no-no-*) no_verify= ;;
    --pu*|--rep*|--rece*|--e*) skip=1 ;;  # --push-option, --repo, --receive-pack, --exec
    --*) ;;
    -*)
      case ${a%%o*} in *h*) run ;; *n*) dry=1 ;; esac
      [ "$a" != "${a%%o*}o" ] || skip=1 ;;
  esac
done
# A dry run publishes nothing, and --recurse-submodules=only no commit of this repository: git runs either with the
# repo's own hooks, as it runs anyone's.
[ -z "$dry" ] && [ "$recurse" != only ] || run
hook=${0%/*}/../bin/prepush.py
# git runs a hook defined in its config from 2.54 on (its release notes); an older git would push without cos's. git
# version, a builtin whose output this reads from a pipe, runs no hook, alias or pager, so no variable of this subshell
# reaches anything that reads it.
v=$("$bin" version 2>/dev/null) v=${v#git version }
major=${v%%.*} minor=${v#*.} minor=${minor%%[!0-9]*} why=
case $major/$minor in *[!0-9/]*|/*|*/) major=0 ;; esac
[ "$major" -gt 2 ] || { [ "$major" -eq 2 ] && [ "$minor" -ge 54 ]; } ||
  why="git: cos holds a lead's push with a pre-push hook in git's config, which needs git >= 2.54; $bin is ${v:-a git that does not say its version}."
[ -n "$why" ] || [ -z "$no_verify" ] ||
  why="git: cos holds a lead's push to its pre-push hook, which $no_verify would skip; there is no bypass. Make the head ready (cos verify; the brief check, step 3 of your terms), then push without it."
# Only a push prepush.py --exempt identifies as the lead's is refused, its repository read with the caller's options
# before push; any other passes as git would.
if [ -n "$why" ]; then
  printf '%s --exempt' "$(q "$hook")"
  i=1
  while [ "$i" -lt "$n" ]; do printf ' "${%s}"' "$i"; i=$((i + 1)); done
  printf ' || { echo %s >&2; exit 1; }\n' "$(q "$why")"
fi
# git runs the command with the shell, its own arguments after it: the path goes in single quotes, the mode after it.
h=hook.cos-push-hold-$$
printf 'exec %s' "$(q "$bin")"
i=0
for a in "$@"; do
  i=$((i + 1))
  [ "$i" != "$n" ] || printf ' -c %s -c %s -c %s' "$(q "$h.command=$(q "$hook") hook")" "$h.event=pre-push" "$h.enabled=true"
  printf ' "${%s}"' "$i"
done
echo
