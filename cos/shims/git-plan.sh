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
# A lead's push (COS_ROLE=lead and LEDGER_AS, as cos start launches a lead) may be held: cos's pre-push hook
# (cos/bin/prepush.py) holds it until each commit it sends is ready.
[ "$sub" = push ] && [ -n "${LEDGER_AS:-}" ] && [ "${COS_ROLE:-}" = lead ] || run
# The push's options: help (-h, in a short cluster too, --help or --help-all) and git's completion queries are git's,
# before any check of cos's; the last of --dry-run (-n, in a short cluster too) and --no-dry-run wins, so does the last
# of --recurse-submodules=<value> (its value in the next argument too) and --no-recurse-submodules, and so does the last
# of --no-verify and --verify (--no-no-verify too): git takes any unambiguous prefix of a long one (--no-verify from
# --no-veri). An option's operand (-o <value>, as the last of a short cluster too) and each argument after -- are no
# options.
i=0 skip= stop= dry= recurse= no_verify=
for a in "$@"; do
  i=$((i + 1))
  if [ "$i" -le "$n" ] || [ -n "$stop" ]; then continue; fi
  if [ -n "$skip" ]; then [ "$skip" = 1 ] || recurse=$a; skip=; continue; fi
  case $a in
    --|--end-of-options) stop=1 ;;
    --help|--help-all|--git-completion-helper|--git-completion-helper-all) run ;;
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
# The shim's own shell, whose one change is PATH, runs the probes, so neither sees a variable this subshell set:
# prepush.py scope, with the caller's options before push, prints held only for a push it identifies as the lead's, and
# any other outcome (no output, a failure, no python3) runs git as the caller ran it; then git version. Their answers
# go before the caller's arguments, which they leave once read.
printf 'set -- "$(%s scope' "$(q "$hook")"
i=1
while [ "$i" -lt "$n" ]; do printf ' "${%s}"' "$i"; i=$((i + 1)); done
printf ' 2>/dev/null)" "$(%s version 2>/dev/null)" "$@"\n' "$(q "$bin")"
printf '[ "$1" = held ] || { shift 2; exec %s "$@"; }\n' "$(q "$bin")"
# git runs a hook defined in its config from 2.54 on (its release notes); an older git would push without cos's. The
# patterns take major 3 to 9, major 10 on, 2.54 to 2.59, 2.60 to 2.99 and 2.100 on.
old="git: cos holds a lead's push with a pre-push hook in git's config, which needs git >= 2.54; $bin is"
printf 'case $2 in\n'
printf '  "git version "[3-9].*|"git version "[1-9][0-9]*|"git version 2.5"[4-9]*|"git version 2."[6-9][0-9]*) ;;\n'
printf '  "git version 2."[1-9][0-9][0-9]*) ;;\n'
printf '  "git version "?*) echo %s" ${2#git version }." >&2; exit 1 ;;\n' "$(q "$old")"
printf '  *) echo %s >&2; exit 1 ;;\nesac\n' "$(q "$old a git that does not say its version.")"
[ -z "$no_verify" ] || {
  printf 'echo %s >&2; exit 1\n' "$(q "git: cos holds a lead's push to its pre-push hook, which $no_verify would skip; there is no bypass. Make the head ready (cos verify; the brief check, step 3 of your terms), then push without it.")"
  exit
}
# The hook is git's config-defined hook cos-push-hold-<the shim's pid>-<16 random hex digits>, a name no config holds,
# so it replaces no hook the repo or the caller configures, and no config of theirs turns it off or replaces it. git
# runs config-defined hooks in the order it meets their event lines, -c after every config file, so the repo's own run
# before cos's, and the file-backed pre-push hook runs last. git runs the command with the shell, its own arguments
# after it: the path goes in single quotes, the mode after it.
h=hook.cos-push-hold-$$-$(od -An -N8 -tx1 /dev/urandom 2>/dev/null | tr -d ' \n')
printf 'shift 2; exec %s -c %s -c %s "$@"\n' "$(q "$bin")" "$(q "$h.command=$(q "$hook") hook")" "$h.event=pre-push"
