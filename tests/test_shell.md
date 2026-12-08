`tests/test_shell.py`: `cos/bin/shell.py` reads a task's JSON values as the Bash tools did with `jq -r '<field> // ""'` and `$(...)`: null and false as the default,
which an empty string does not replace,
a string as is with its last newlines cut,
a number or `true` as its JSON,
an object indented by 2 with its non-ASCII text literal and DEL escaped,
and a lone surrogate as U+FFFD.
