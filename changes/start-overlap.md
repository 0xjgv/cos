A brief's `## Scope` now holds a line that starts `files:`, outside a fenced block, listing each repo-relative file or directory the lead changes, with no glob or placeholder.
`cos start` refuses a brief without one before any change, `--dry-run` included, with the template that shows it; `cos start --recover` still relaunches a task whose brief has none.
`cos start` then refuses a lead while an open task of the same repo on its ledger shares a path with those files, as declared in that task's brief, committed on its branch or changed in its worktree, printing one line per task with the shared paths and their sources;
a git read of the repo or such a task's work that fails refuses too.
The chief answers each task with `--after <task>`, which records `after=<task>` as `ledger set` does, or `--beside <task>`, which records `beside=` on the new task; a rerun's newest answer replaces the old, and only the new task's answers count.
A name that is no open task sharing a path is refused, and so is an `after=` that leads back to the lead through the open tasks' `after=` fields, since none of those PRs could merge first.
A worktree on a branch no task of the repo names prints as `other:` and needs no answer; one git cannot read, and an open task whose repo is a folder git cannot read, print a warning and never refuse.
`cos overlap --brief <file>` or `cos overlap <path>...` prints the same lines from any session, finding the ledger from the repo as `cos flag` does, exits 1 when it prints one and writes nothing.
The chief's Overlap rule names the command and the two answers in place of comparing files by reading, and its Brief rule names the `files:` line.
A brief started before this release keeps working under `--recover`, but a fresh `cos start` of it needs the `files:` line first.
The check finds two tasks that edit one file, not two tasks that change one behaviour from different files.
