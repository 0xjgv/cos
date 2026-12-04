A check GitHub Actions never started because the account's payments failed or its spending limit is reached now reads `BLOCKED`,
not failed: it sets no `ci-failed` flag and sends no WAKE,
`cos queue` lists the PR ready as one with no checks once its grace passes (`cos merge-verified` merges it on `cos check` and `cos evidence`),
`cos board` and `cos pr` show `CI blocked: billing`,
and `cos doctor --alert` pops the human up once per GitHub owner (`ci-blocked:<owner>`) where each PR was a stuck-PR item for its chief.
A real failure beside it still wakes the lead, and a check that runs again gates as before.
The poller's read asks each check run for its first annotation: the same one GraphQL call per 20 PRs, 3 points per PR instead of 2.
