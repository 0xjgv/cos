A lead's `git` and `gh` shims run the first `git` or `gh` after their own directory on PATH, so a test's fake `git` ahead of the shim that calls the shim no longer loops forever.
