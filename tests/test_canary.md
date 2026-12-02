`tests/test_canary.py`: the canary (`cos/canary.py`) against a temp state root and a temp `COS_SRC` whose `origin` is a temp bare repo,
its `cos check` faked but in the last case: a failing check recorded in `.canary/result.json` with its version,
SHA,
exit and log,
the log in `.canary/logs/<version>-<sha7>.log` holding what `cos check` printed and then the check's own log,
the check run at main's SHA in the canary's own clone as `LEDGER_AS=canary`,
the ledger task `canary` holding `check=make test` and the clone as its worktree;
`cos doctor --alert`'s canary problem from that record, printed each run and popped up once (a stub `reason-network`);
a pass no problem and a plain line;
a second pass at the same version and SHA running nothing, a new SHA or a new version running again, and a record from another version saying nothing;
a held lock skipping the pass with one line and no record;
a failed fetch (the origin gone) recording no result, with one line, its line in `.canary/unfetched`, whose mtime the next failure keeps, no problem for an hour and then `cos doctor`'s canary problem naming `COS_SRC` and that time, a fetch removing it, and a failing check's problem winning over it;
a pass killed mid-check (a child process) leaving its `cos check` running and its process group in `.canary/running`, the next pass skipping with one line, no check and no record while that group lives, and, once the recorded end has passed, killing the group and running, the file removed;
a command's process group and its end on the wall clock in `.canary/running` while it runs and the file gone after, and a recorded group that ended no orphan, its file removed;
a setup step that fails (the ledger dir a file) recorded with the failing command and its output, and no check run;
and the real `cos check` of this checkout (`ledger` from a shim on PATH) running `make test` at main's SHA: a failing Makefile recorded with make's exit 2 and the check's log, a passing one with exit 0.
