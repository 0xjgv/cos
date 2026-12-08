`cos close` and `cos check` are Python scripts,
`cos/bin/close.py` and `cos/bin/check.py`,
in place of the Bash `cos-close` and `cos-check`,
with the same output,
exit statuses and files but for two diagnostics and a `TMPDIR` it cannot write in,
which no longer stops `cos close`,
since it reads the PR's diagnostics in memory.
A refusal that an `OSError` causes in `cos check` names that error on the line before its own, where the Bash printed the failing tool's message, and the log of a check a signal killed names `cos-check: line 1:` in its `Terminated` line, where the Bash named its own path.
`cos doctor` still warns about a `cos-close` or `cos-check` an old install left beside the `cos` command.
