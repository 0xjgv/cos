`cos verify` counts a deleted test file whose name is not ASCII (`tests/café.sh`) as removed in diff; before, it failed the record with `dropped:`, since `git diff --name-only` quoted the name.
A codex or agy teammate's snapshot no longer stops with `UnicodeDecodeError` on a repo whose HEAD tracks a file name that is not UTF-8: `cos/teammate.py` and `cos/bin/verify.py` read the lists of paths they use from git as bytes, with `-z` where git has it (`count-objects` has none).
On APFS, which cannot check such a name out, the snapshot's clone now fails with git's own error instead.
A codex teammate's fence denies each object store a repo borrows whole under `core.quotePath=false` too: before, a store whose name held U+2028 was cut short, and one whose name held a quote and an accent stopped the run.
`cos verify` refuses a worktree with a staged or changed name that is not UTF-8 under `core.quotePath=false` as dirty; before, it stopped with `UnicodeDecodeError`.
