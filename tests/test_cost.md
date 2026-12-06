`tests/test_cost.py`: `cos cost` (`cos/bin/cost.py`) on hand-written transcripts in temp `CLAUDE_CONFIG_DIR` and `COS_LEAD_CONFIG` homes and a temp `HOME`,
a temp state root with two ledgers and `.sessions/stops.jsonl`,
a stub admin `/query` and a stub `gh`: each call charged once (one per message id, the larger output of a repeated id) by its own `cwd` and `gitBranch`,
a cwd in a ledger task's worktree to that task's PR on its branch,
the default branch or none (another branch in an old task's worktree going to the PR that names it) and a `PR` subscriber's worktree only on the PR's branch,
so a chief on `main` that launched the leads and watched one PR is charged to none;
one session in two worktrees split by call;
a subagent's calls placed by their own cwd, and in the main chain's wake window by time;
the split at `createdAt`;
a wake window from a WAKE receipt (one delivery recorded twice counted once) to the next human or peer prompt, cos notices, task notifications and hook feedback not ending it;
human and peer prompts;
ledger and `PR` object decisions;
`stops.jsonl` rows as nudges and would-nudges (a torn line skipped);
the `PR` object's `acks`;
a transcript older than `--since` not read until the date reaches it;
a transcript under `~/.claude-work`, which neither variable names, read;
a transcript under an Orca profile home, `~/.orca/claude-profiles/<id>/home`, read with no `CLAUDE_CONFIG_DIR`, while `actions.homes()`, which `deliver`, `restart`, `revive` and `cos close` walk, leaves every Orca profile home out;
the summary (median and p90 units, human prompts and decisions per merged PR, the in-wakes share, the units on PRs closed unmerged);
the cohort (calls read equal to those charged plus those on no PR's branch, an unreadable transcript and the codex sessions counted apart, the top places on no PR's branch);
the text report;
a worktree and branch reused for a later PR split by time, and the time rule for one PR too (a call within a day after its PR ended that PR's, a later one on no PR's branch and in the top places);
a forked transcript's copied prompt and WAKE receipt counted once, the fork's own call still in the copied wake window;
a call no ledger task or `PR` object places looked up on GitHub by repository and branch in the same GraphQL call (a removed worktree's repository from the path before `/.worktrees/`, a fork's PR from a branch of the same name not taken;
the default branch, a detached `HEAD`, a GitLab origin and a gone directory not looked up);
a call recorded on the default branch or none in a live worktree under `.worktrees/` looked up by git's branch (one `git branch --show-current` per directory) and in a removed one by the longest path prefix with a PR, a ledger task's worktree placed as before, all in one GraphQL call;
a repository GitHub does not have (`NOT_FOUND` on its alias) answered with no PR and exit 0, the rest of the query read, while `FORBIDDEN` on the alias and a `data: null` reply (`NOT_FOUND` or `RATE_LIMITED`) stay one `gh:` line and exit 1;
a failed `gh` read of the PRs or of the branches and an unreachable admin API one stderr line each and exit 1, the rest still printed and the text report ending in its `incomplete:` line;
one GraphQL call, one `SELECT`, nothing written;
bad usage.
