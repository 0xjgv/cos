`tests/test_serve.py`: `cos serve` (`cos/serve.py`) against a stub `reason-network` and a temp state root: listening as `teammates` and `cos-actions` while it keeps running, its supervised loops reading a stub `rex-agents`;
`cos restart-stale --auto` running each tick by default, and `auto_restart` `off` in `machine.json` stopping it at its next tick while promises run on and the process stays up;
`cos watchdog --auto` running each tick and stopped by `machine.json`'s `auto_watchdog` `off` at its next tick while promises run on;
`cos promises --auto` the same with `auto_promises` while restart-stale runs on;
`supervised`'s answer and source: on by default, `machine.json`'s `on` or `off`, `COS_AUTO_RESTART` at `1` or `0` over it both ways, any other value ignored, and the same for `auto_watchdog` and `COS_AUTO_WATCHDOG`;
a part that stops (a failing `reason-network team`) ending the process with exit 1 and one `cos serve: host stopped` line;
`serve.lock` naming the pid and build of the `cos serve` that holds it;
a second one exiting 1 with one line naming that file, and one started after the first is killed running;
with and without `--host-only`, its host and cos commands stubbed in the child, running `cos wakes`, `cos watchdog --auto` and `cos promises --auto` (`COS_AUTO_RESTART=0`) and no other command while no part ends, and writing no `.sweeps` stamp;
one pass of `supervise`, its `cos` and `time.sleep` patched, running its command switched on and not switched off, writing nothing under the state root;
a supervised loop starting each tick a minute after the last one started, or at once after one that ran longer (ticks of 20 s, 90 s and none sleep 40 s, none and 60 s);
bad usage refused.
