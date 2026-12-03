`tests/cos-close.sh`: `cos close` refusals (open PR, dirty worktree, missing fields) and the close order (a blocked task goes straight to done), never `-f` or a bare cleanup;
cleanup as the task's owner conversation, refusing a missing or mismatched owner and keeping the worktree while the worker is open;
processes left running in the worktree stopped (KILL after TERM), sparing those outside it and the shell running close.
A `codex:<id>` owner cleans up as that conversation (`CODEX_THREAD_ID`, with Claude Code's variables dropped); `tests/test_identities.py` maps each harness, `antigravity:<id>` included.
