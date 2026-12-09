`make test` no longer hangs: `scripts/test.py` gives each unit 900 s (`--timeout <seconds>`), then kills the unit's process group, frees its slot and fails it as `timed out after 900 s` with the output it had printed.
Each unit runs in a process group of its own, which is killed when the unit ends, when the run is interrupted and when the runner dies, so a unit leaves no process of its group behind.
An interrupted run names the units that were running and prints their output so far (`INTERRUPTED`), and a filter that keeps no unit is an error (exit 2, `no unit matches <filter>`) even beside one that keeps some, so `make test UNITS="claim.sh typo"` fails.
Four tests whose stub of `python3`, `jq`, `sed` or `git` ran the path `command -v` found no longer loop forever under a shim that searches PATH again (Corgea's `python3`, which hung `tests/cos-start-recover.sh`): each stub runs the tool after its own directory.
CI runs `make test` on Linux for every pull request (when it opens or reopens, on each push, and when a draft is marked ready) and cancels the run of an earlier head.
Its job and the release's may run 30 minutes, up from 20, so the runner names a hung unit before the job is cut.
The `ci` label starts nothing now, and the docs no longer say the repo is private.
