`tests/test_serve.py`: `cos serve` (`cos/serve.py`) against a stub `reason-network` and a temp state root: `--host-only` listening as `teammates` and `cos-actions` and running `cos doctor --alert` after its first wait (its pop-up sent) and none while the listeners start while it keeps running,
and removes the stamps no loop there renews,
the canary's,
`cos merge-verified`'s,
`cos failover`'s and `cos revive --auto`'s,
from loops older `cos serve`s ran,
its supervised loops reading a stub `rex-agents`;
`cos restart-stale --auto` running each tick by default, and `auto_restart` `off` in `machine.json` stopping it at its next tick while promises run on and the process stays up;
`cos watchdog --auto` running each tick and stopped by `machine.json`'s `auto_watchdog` `off` at its next tick while promises run on;
`cos promises --auto` the same with `auto_promises` while restart-stale runs on;
`supervised`'s answer and source: on by default, `machine.json`'s `on` or `off`, `COS_AUTO_RESTART` at `1` or `0` over it both ways, any other value ignored, and the same for `auto_watchdog` and `COS_AUTO_WATCHDOG`;
a part that stops (a failing `reason-network team`) ending the process with exit 1 and one `cos serve: host stopped` line;
a second `cos serve` while one runs exiting 1 with one line naming `serve.lock`, and one started after the first is killed running;
the orchestrator,
its endpoint,
host and cos commands stubbed in the child,
running the endpoint on port 19080,
the doctor,
`cos watchdog --auto` and `cos promises --auto` (`COS_AUTO_RESTART=0`),
removing the canary's,
`cos merge-verified`'s,
`cos failover`'s and `cos revive --auto`'s stamps,
and exiting 1 when the endpoint returns;
the orchestrator with `.sweeps` a regular file still starting its endpoint, with one line for the stamp it cannot remove;
one pass of `supervise`, its `cos` and `time.sleep` patched, switched on and off, stamping `.sweeps/restart-stale` with its 900 s deadline and `serve.uptime()`, and one of `doctor` stamping `.sweeps/doctor` with 2700;
each loop stamping before its first wait, with no command run yet;
a stamp that cannot be written printing one line each time while the loop goes on;
bad usage refused.
The land loop, its `cos` commands logged and the endpoint and host waiting forever: on the orchestrator with `land_repos` in `machine.json`, `cos land --pass` runs once at start, not again before `LAND_S` with no wake, and within 2 s of each touch of `<state root>/land/wake`;
a pass that takes 30 s holds back no `cos promises --auto` tick;
no pass runs under `--host-only`, off the orchestrator or with no `land_repos`, each serve its own process.
