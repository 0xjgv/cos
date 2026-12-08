`cos close` and `cos check` are Python scripts, `cos/bin/close.py` and `cos/bin/check.py`, in place of the Bash `cos-close` and `cos-check`, with the same output, exit statuses and files.
A refusal that an `OSError` causes in `cos check` names that error on the line before its own, where the Bash printed the failing tool's message.
`cos doctor` still warns about a `cos-close` or `cos-check` an old install left beside the `cos` command.
