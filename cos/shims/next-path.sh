# Sourced by each shim in the subshell where it plans: q quotes a word for the plan, and the rest finds the tool (bin)
# and the PATH it runs with.
q() {  # q <word>: the word in single quotes, as the shell that runs the plan reads it back
  s=$1 o=
  while :; do
    case $s in
      *\'*) o=$o${s%%\'*}\'\\\'\' s=${s#*\'} ;;
      *) printf "'%s'" "$o$s"; return ;;
    esac
  done
}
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
