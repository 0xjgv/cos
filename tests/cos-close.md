`tests/cos-close.sh`: `cos close` refusals (open PR, dirty worktree, missing fields) and the close order (a blocked task goes straight to done), never `-f` or a bare cleanup;
cleanup as the task's owner conversation, refusing a missing or mismatched owner and keeping the worktree while the worker is open;
processes left running in the worktree stopped (KILL after TERM), sparing those outside it and the shell running close.
The drop path refuses a recorded PR, a dirty worktree or a mismatched branch.
For a task without a PR it stops its worker, removes the worktree and conditionally marks the task dropped.
