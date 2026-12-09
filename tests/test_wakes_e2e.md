`tests/test_wakes_e2e.py`: the processes a session runs (`cos claim-hook`, `cos watch`, `cos unwatch`, `cos ack`) and the pass `cos serve` runs each minute (`cos wakes`), end to end on a scratch state root.
Each test runs `cos` from PATH, as a session does, in an environment of `PATH`, the locale and what the test sets: its own `COS_STATE`, `HOME` and `XDG_STATE_HOME`, and no ledger, role or Rex pane of the runner's.
It sets a one-second read delay (`COS_POLL_S`), a 600 s ack delay and no settle wait.
Stubs on PATH answer what the code reaches outside it.
`gh` answers the batched GraphQL of `prstate.states` and `prstate.state` from the test's fixtures and logs each read.
`reason-network` resolves a session to its address and logs each send.
`rex` reports a pane that runs Claude Code, and `claude` and `rex-agents` refuse, so no test starts a session.
A pass is `cos wakes`: the real `wakes.main`, reading GitHub through the real `prstate.states` and `cos-gh` and delivering through the real `deliver.act`.
Each pass must exit 0 and print nothing, so no step of it failed, and a test that waits for a read runs the pass once the doc is due and sees the stub's log grow.
The tests read `wakes.db` through `wakes.read()`.

A real `git push` to a `github.com/` bare remote, fed to `cos claim-hook` as Claude Code's PostToolUse hook from a linked subdirectory of the clone in Rex pane `block:s-1`, writes the branch's entry with the push, the worktree, the pane and the real cwd, and logs no failure.
The first pass promotes the branch to its PR (the branch keeps only `{pr: {url, at}}`).
The second wakes the pusher with the exact WAKE text, footer included, after deliver looked for it in the recorded pane; the PR names it owner, its wake delivered and kept in `sessions[conv].wake`.
The same push's hook run again leaves the PR's doc as it was, and a pass sends nothing more.
The pusher's next push acks the wake: no `pending`, the same owner, the entry's push the new one.

`cos watch` and `cos unwatch` print and toggle a session's entry: this session first, with its address and worktree, and a read of the healthy PR sends nothing.
A repeat watch changes nothing, a second session is told it comes behind the first, and `--take` back and forth three times puts each session first and makes it owner.
A declined session's watch exits 1 until `--take`, a decline gives up the PR, `cos unwatch` outside a session declines everyone, and a second one prints the no-active-subscriber line.

`cos unwatch` outside a session, after a pass found no PR on a pushed branch, declines the subscriber of the branch its gh read of the PR names.
The next pass promotes it to the PR declined, and the pass that reads the PR's failed check sends nothing.

`cos ack` answers the wake delivered after `cos watch`: it clears `pending`, keeps the owner and records the reason in `acks`.
A second `cos ack` exits 1, and the pass that reads the acked state again sends nothing.

A closed PR's read tells its owner the exact end notice, and its next read, with no notice out, takes the PR out of the reads (`ended` set, no `due`).
Reopened, it wakes its owner again with the same WAKE once the owner runs `cos watch`, and `ended` is cleared.
