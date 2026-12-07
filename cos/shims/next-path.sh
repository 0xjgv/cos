here=${0%/*} p=":$PATH:"
# The tool runs from the first directory after this one on PATH: one before it, such as a test's fake that execs the
# shim it found, would exec this shim again, forever.
case $p in *":$here:"*) r=${p#*":$here:"} ;; *) r=${p#:} ;; esac
bin=
while [ -n "$r" ]; do
  d=${r%%:*} r=${r#*:}
  [ "$d" != "$here" ] && [ -f "${d:-.}/${0##*/}" ] && [ -x "${d:-.}/${0##*/}" ] && { bin=${d:-.}/${0##*/}; break; }
done
[ -n "$bin" ] || { echo "${0##*/}: no ${0##*/} on PATH after $here" >&2; exit 127; }
while :; do
  case $p in *":$here:"*) p=${p%%":$here:"*}:${p#*":$here:"} ;; *) break ;; esac
done
p=${p#:}
PATH=${p%:}
