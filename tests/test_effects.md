`tests/test_effects.py`: `cos/bin/effects.py`: `classify` on a fixed clock (a working pane hung `COS_HUNG_MIN` after its newest record, blocked, done, error, unknown);
`refresh_includes` through a stub `wt-impl` on temp repos: from the root for a resume (a stale include copy replaced, a newer one and the lead's edits kept), a failed run one stderr line and a rootless one nothing, neither raising;
`lead_panes` (none for a task with no lead, the chief's own, not a pane named after its id),
`open_rows` (each wait state: none, waiting, ready, and invalid for a dropped, missing, self, cyclic or chained-invalid dependency or a task not blocked;
`after` only while its task is open and its PR does not read merged, an open or closed read keeping it, and a name no task has, `-` among them, kept as it is;
None for no after, which no task's name can be) and `ci_round` (a shared failed check on a new head counts, the same head once, another check, a new owner or only `checks failed` starts over, a wake with no `ci-failed` none);
and `prstate.derive`'s flags (a ready PR none,
an approval's body none,
an unanswered comment and a conflict not ready) `wake_key` (the base's head,
else `baseRefOid`,
in a conflict's key alone) and `states` (a branch read asking for its PRs' heads alone,
the PR fragment sent only with a PR and asking for the base branch's head);
a check GitHub never started for billing (its annotation, as read on a real PR) `BLOCKED`,
no flag,
ready only once `prstate.derive`'s no-checks grace passes (its next `CI blocked: billing` until then),
listed under `blocked` and shown as `CI blocked: billing` by `prstate.show` and `prstate.board`,
a real failure beside it `ci-failed` with only itself in the packet,
a job that ran and quotes the billing text in a second annotation,
a rollup with more checks than the 100 read,
and a null annotation node,
`ci-failed`,
and one beside a running check `PENDING`;
`prstate.todo`, the wake packet's `do:` line, one step per flag in order.
`Guards`,
against a stub `gh`,
a real repo (made with git's environment the fixture's own: every caller `GIT_` variable cleared, system and global config off, `commit.gpgsign=false`;
`COS_GH_BIN` names the stub and `BASH_ENV` is cleared, so a direct run's git and gh calls stay in its temp dir) and temp rex-agents records and state: `lead_pr` reads the recorded PR,
else the branch's,
read with the GraphQL query `gh pr list --head <branch> --state all` sends (`prstate.branch_prs`: open, closed and merged, its first 30, newest first),
of two ended PRs at heads the worktree holds the first GitHub returns: none for a branch never pushed,
a merged one when its tracking ref was pruned,
or below a newer local commit,
an open PR from its repository (owner and repo in any case) or an ended one at a commit the worktree holds,
never an older one at another commit,
one whose head is already on the default branch (unless it is HEAD itself: the lead's own, merged),
or a fork's;
unknown for an unreadable worktree, a failed `gh`, a reply that does not parse, or a listing whose nodes are no list of objects (`{}`, a null row, a null row beside the lead's own merged PR);
a found PR's state the one its listing read,
with no second read,
and unknown,
with no PR named,
for a row of its repository that is not `prstate.known`: a state that is none of open,
merged and closed (empty, null, `DRAFT`) at a head the worktree holds or not,
or an open or merged row with no head (empty or null),
alone or beside the lead's own merged PR,
so `pr_refusal` refuses the resume as unknown,
while a fork's such row is none;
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
`Holder`: `branch_holder`,
on a real repo and two temp ledgers with a stub `read_board`: a task is not its own holder when `LEDGER_DIR` names its ledger as it is,
through a link to it,
through a link to its state root or by a relative path,
and,
on a disk that folds case (skipped elsewhere),
in another case,
while another task of that ledger and another ledger's task of the same name hold the branch,
named with the ledger as the state root lists it;
an ended task, another branch and another repo hold nothing, and a board that cannot be read is `READ_FAILED` with its ledger.
`RexStatusWait`: against a stub `rex-agents` that answers in 2 s, with `effects.REX_STATUS_S` at 1 s and `effects.SUPERVISOR_S` at 15 s, `cos watchdog` and `cos restart-stale`, each with `--auto`, wait for it and exit 0, while `cos board` gives up after 1 s with why, then its own line.
`MakeTestEnv`, under `make test`'s environment only: `REASON_NETWORK` names nothing that runs, so `deliver.popup` with a notify person sends nothing.
`COS_INVOKED_AS` is empty there, so `cos verify`'s own invocation never shows in a script's rerun line.
