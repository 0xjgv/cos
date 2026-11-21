# Sourced by the shims in this directory, not run: sets PATH to PATH without the
# shim's directory, every other component (empty ones too) kept, so the shim
# runs the next command of its name.
here=${0%/*} p=":$PATH:"
while :; do
  case $p in *":$here:"*) p=${p%%":$here:"*}:${p#*":$here:"} ;; *) break ;; esac
done
# ":" is no component left; "::" is one empty one, the cwd.
[ "$p" != : ] || { echo "${0##*/}: no ${0##*/} on PATH after $here" >&2; exit 127; }
p=${p#:}
PATH=${p%:}
