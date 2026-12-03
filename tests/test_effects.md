`tests/test_effects.py`: `cos/bin/effects.py`: `classify` on a fixed clock (a working pane hung `COS_HUNG_MIN` after its newest record, blocked, done, error, unknown);
`refresh_includes` through a stub `wt-impl` on temp repos: from the root for a resume (a stale include copy replaced, a newer one and the lead's edits kept), a failed run one stderr line and a rootless one nothing, neither raising;
`lead_panes`,
`open_rows` (each wait state: none, waiting, ready, and invalid for a dropped, missing, self, cyclic or chained-invalid dependency or a task not blocked;
`after` only while its task is open) and `ci_round` (a shared failed check on a new head counts, the same head once, another check, a new owner or only `checks failed` starts over, a wake with no `ci-failed` none);
and `prstate.derive`'s flags (a ready PR none,
an approval's body none,
an unanswered comment and a conflict not ready) `wake_key` (the base's head,
else `baseRefOid`,
in a conflict's key alone) and `states` (a branch read asking for its PRs' heads alone,
the PR fragment sent only with a PR and asking for the base branch's head);
`prstate.keep_conflict` (a read `UNKNOWN` on the head and base branch the last read found conflicting gets its conflict in `FLAGS` order, its base, `wake_key` and `next`, the read passed in left as it was;
a new head, another base branch, no conflict before, a known `mergeable` or a closed PR returned as read);
`prstate.flags_since` (kept while one head stays flagged, more flags included; now at a new head, at flags new on a head, or for an earlier build's read with none; none with no flags) and `prstate.todo`, the wake packet's `do:` line, one step per flag in order.
`Guards`,
against a stub `gh`,
a real repo and temp rex-agents records and state: `lead_pr` reads the recorded PR,
else the branch's: none for a branch never pushed,
a merged one when its tracking ref was pruned,
or below a newer local commit,
an open PR from its repository (its owner's login in any case) or an ended one at a commit the worktree holds,
never an older one at another commit,
one whose head is already on the default branch (unless it is HEAD itself: the lead's own, merged),
or a fork's;
unknown for an unreadable worktree or a failed `gh`;
none for a repository with no GitHub origin or a task with no worktree or branch;
`lead_conversation` refuses a malformed or disputed one;
`refusal` names each reason a lead stays down (another conversation, Reason unread or elsewhere, an ended PR, named before a clean exit with its `ledger set` line when unrecorded, a clean exit unless `clean=False`);
`resume_lead` asks before its refresh,
touching nothing for an ended PR,
then reads the task again and asks again,
Reason included (an unread PR `unknown`; a closed one, another conversation, one come back elsewhere or a task dropped meanwhile, or a PR merged during the refresh `failed`),
and resumes otherwise through `rex-agents resume`,
whose failure (its last stderr line in the reason) is `failed`,
`already has a Rex pane` too while no pane of the lead runs,
and an unread `rex-agents status --all` `unknown`;
run as a script with `resume` it prints the refusal for `cos start --recover` and exits 1.
`RexStatusWait`: against a stub `rex-agents` that answers in 2 s,
with `effects.REX_STATUS_S` at 1 s and `effects.SUPERVISOR_S` at 15 s,
`cos revive`,
`cos watchdog`,
`cos failover` and `cos restart-stale`,
each with `--auto`,
wait for it and exit 0,
while `cos board` gives up after 1 s with why,
then its own line.
`MakeTestEnv`, under `make test`'s environment only: `REASON_NETWORK` names nothing that runs, so `deliver.popup` with a notify person sends nothing.
`COS_INVOKED_AS` is empty there, so `cos check`'s own invocation never shows in a script's rerun line.
