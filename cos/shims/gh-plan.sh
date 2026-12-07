# Sourced by the gh shim in a subshell: prints the commands the shim's own shell runs, each word quoted (q).
lead_path=$PATH
. "${0%/*}/next-path.sh"
# gh pr create (gh pr new) pushes with the git on gh's PATH: for it alone this directory stays on that PATH, so that push
# is the git shim's, held by cos's pre-push hook. gh's -R/--repo and its value may come before the command.
cmd= next=
for a in "$@"; do
  if [ -n "$next" ]; then next=; continue; fi
  case $a in
    -R|--repo) next=1 ;;
    -*) ;;
    *) cmd="$cmd $a"; [ "$cmd" = " pr" ] || break ;;
  esac
done
case $cmd in " pr create"|" pr new") PATH=$lead_path ;; esac
printf 'PATH=%s\n' "$(q "$PATH")"
run() { printf 'exec %s "$@"\n' "$(q "$bin")"; exit; }  # gh, as the caller ran it
[ $# -gt 0 ] && [ "$1" != auth ] && [ -z "${GH_TOKEN:-}${GITHUB_TOKEN:-}${COS_GH:-}" ] || run
repo= next=
for a in "$@"; do
  [ -z "$next" ] || { repo=$a; break; }
  case $a in
    -R|--repo) next=1 ;;
    --repo=*) repo=${a#--repo=}; break ;;
    -R*) repo=${a#-R}; break ;;
  esac
done
[ -n "$repo" ] || repo=${GH_REPO:-}
# With no repo named, the URL is origin's: the shim's own shell, whose one change is PATH, runs git remote get-url, so
# it sees no variable this subshell set. Its answer goes before the caller's arguments, cos-gh's first; with none, gh
# runs as the caller ran it.
if [ -n "$repo" ]; then printf 'set -- %s "$@"\n' "$(q "https://github.com/$repo")"
else printf 'set -- "$(git remote get-url origin 2>/dev/null)" "$@"\n[ -n "$1" ] || { shift; exec %s "$@"; }\n' "$(q "$bin")"; fi
printf 'COS_GH_BIN=%s exec %s "$@"\n' "$(q "$bin")" "$(q "${0%/*}/../bin/cos-gh")"
