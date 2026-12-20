`cos overlap` is gone, and `cos start` no longer refuses a lead whose files an open task also changes: `--after` and `--beside` are unknown flags, and a brief needs no `files:` line.
No code reads a task's `after=` or `beside=`, so a ready PR that waited on another by `after=` is offered at once; to keep one back, set `held=<its head sha>` on its task.
A held start's rerun line that has `--after` or `--beside` in it is refused: take the flag out.
`cos handoff` files its request with no `overlap:` line.
`cos evidence` and the merge question no longer list the rules a review found the brief did not ask for, and a reviewer's answer needs no `## Rules`, `## Writers` or `## Deleting paths` section to count.
An answer an earlier cos logged still counts.
An earlier answer that covers the head now counts past a later one git could not judge on every task, not only on one with no brief.
