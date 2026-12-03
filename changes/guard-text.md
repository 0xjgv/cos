`cos claim-hook`'s guard now reads a command's words, as its kill guard does, and refuses `gh pr merge`, a `gh api` merge or a deploy only where the command runs one.
A quoted argument, a quoted heredoc's body or a grep pattern that only names one now runs, so a `git commit -m`, `ledger say` or `rg` that names `gh pr merge` is no longer refused.
It now also refuses `gh pr -R o/r merge`, a deploy inside `sh -c` or `eval`, and `/usr/bin/python3 deploy_web.py`.
It no longer refuses a command string another program runs, such as `ssh host '...'` or `watch '...'`.
