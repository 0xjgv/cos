here=${0%/*} p=":$PATH:"
while :; do
  case $p in *":$here:"*) p=${p%%":$here:"*}:${p#*":$here:"} ;; *) break ;; esac
done
[ "$p" != : ] || { echo "${0##*/}: no ${0##*/} on PATH after $here" >&2; exit 127; }
p=${p#:}
PATH=${p%:}
