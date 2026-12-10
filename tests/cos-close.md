`tests/cos-close.sh`: `cos close` refusals (open PR, dirty worktree naming its `ledger ask`, missing fields, a PR that cannot be read and a change's compare key, which nothing reads yet, each with `change.py read`'s reason, even when the compare key's branch spells a merged PR's URL),
each stopping no process working in the worktree,
and the close order (a blocked task goes straight to done);
a failed `rex-agents cleanup` or `wt-impl rm` names the command and sets no state;
never `-f` or a bare cleanup;
cleanup as the task's owner conversation, refusing a missing or mismatched owner and keeping the worktree while the worker is open;
processes left running in the worktree stopped (KILL after TERM), sparing those outside it and the shell running close;
a lead's child and grandchild outside the worktree stopped after its pane closed and left them to PID 1.
A done or dropped task stops what is left of its lead and keeps its state, running nothing else: a lead its registry entry names by conversation, with its tree;
one whose registry cwd is in the removed worktree, sparing one in a folder that only starts the same;
a PPID-1 process whose command line names the lead's scratchpad, sparing another session's and a pid whose entry is older than its process;
never the shell running close, even when a registry entry names it;
with nothing left, or no conversation or worktree recorded, it says so and exits 0;
when ps cannot list processes it refuses;
a worktree field naming the repository's main checkout stops nothing working there;
and a worktree still there stops nothing working in it, neither a process whose cwd is there (an editor) nor a lead of another conversation whose registry cwd is there.
A pid in the snapshot `cos close` reads before the pane closes gets no signal once ps shows it with another start (`restart.close stop`).
Nor does one whose pid is reused between the read that finds it and the signal: a `ps` stub shows it with another start after its first full listing.
The test's session ids carry its pid, since the scratchpad match reads every process on the machine.
A `codex:<id>` owner cleans up as that conversation (`CODEX_THREAD_ID`, with Claude Code's variables dropped); `tests/test_identities.py` maps each harness, `antigravity:<id>` included.
