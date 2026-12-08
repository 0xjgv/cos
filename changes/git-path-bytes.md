`cos verify` counts a deleted test file whose name is not ASCII (`tests/café.sh`) as removed in diff; before, it failed the record with `dropped:`, since `git diff --name-only` quoted the name.
A codex or agy teammate's snapshot no longer stops with `UnicodeDecodeError` on a repo whose HEAD tracks a file name that is not UTF-8: `cos/teammate.py` and `cos/bin/verify.py` read every list of paths from git with `-z` as bytes.
On APFS, which cannot check such a name out, the snapshot's clone now fails with git's own error instead.
