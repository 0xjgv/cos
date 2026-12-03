`tests/test_canary.py`: the canary (`cos/canary.py`) against a temp state root and a temp `COS_SRC` whose `origin` is a temp bare repo,
its `cos check` faked but in the last case: a failing check recorded in `.canary/result.json` with its version,
SHA,
exit,
log,
the load when the check started and its triage,
the log in `.canary/logs/<version>-<sha7>.log` holding what `cos check` printed and then the check's own log,
the check run at main's SHA in the canary's own clone as `LEDGER_AS=canary`,
the ledger task `canary` holding `check=make test` and the clone as its worktree;
`cos doctor --alert`'s canary problem from that record, keyed `canary:<sha7>`, printed each run and filed once with `cos flag` as an open item in the inbox of the chief whose ledger's `chief.json` works in `COS_SRC`, the log as its evidence, with no pop-up (a stub `reason-network`);
today's canary replayed (its check's `FAILED:` line names the 25 units that failed under load on 0.16.0 at 1351dbf): each unit rerun alone and in order through `make test UNITS=<unit>` in the clone (the test's own Makefile),
with its load before it,
its exit and its output in `.canary/logs/<version>-<sha7>.<unit>.log`;
all of them passing alone makes `cos doctor`'s problem load or a flake and not a defect, naming the pass's load, the cores, each rerun's load and the `rm` line that reruns the pass;
today's interrupted canary at b6f9bf5 replayed, its failed units passing alone, saying it may still be a defect since the check was interrupted before it ran every unit;
a unit that fails alone a defect, its problem naming it, the `make test UNITS=` line to reproduce it, both logs and the end of its rerun's output, filed once;
a unit past the pass's deadline, or a name that is not a unit's (`-j9`, a `$(...)`, `a;b`), not rerun and never reaching make, and a problem with a unit not rerun saying it may still be a defect;
a pass no problem and a plain line;
a second pass at the same version and SHA running nothing, a new SHA or a new version running again, and a record from another version saying nothing;
a held lock skipping the pass with one line and no record;
a failed fetch (the origin gone) recording no result,
with one line,
its line in `.canary/unfetched`,
whose mtime the next failure keeps,
no problem for an hour and then `cos doctor`'s canary problem (`canary:unfetched`) naming `COS_SRC` and that time,
a fetch removing it,
and a failing check's problem winning over it;
a pass killed mid-check (a child process) leaving its `cos check` running and its process group in `.canary/running`, the next pass skipping with one line, no check and no record while that group lives, and, once the recorded end has passed, killing the group and running, the file removed;
a command's process group and its end on the wall clock in `.canary/running` while it runs and the file gone after, and a recorded group that ended no orphan, its file removed;
a setup step that fails (the ledger dir a file) recorded with the failing command and its output, and no check run;
and the real `cos check` of this checkout (`ledger` from a shim on PATH) running `make test` at main's SHA: a failing Makefile recorded with make's exit 2 and the check's log, a passing one with exit 0.
