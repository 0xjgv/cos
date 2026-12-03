A lead's `git` shim lets `git stash list` through,
since it only reads the shared stash,
and its refusal of every other `git stash` says how to see a test fail before the fix: commit,
swap the old file in with `git show <commit before the fix>:<path>`,
run the test,
restore it with `git checkout HEAD -- <path>`.
