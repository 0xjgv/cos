On the orchestrator, `cos install-launchd --refresh`, which every install and update runs, waits before it restarts `cos serve` until restate-server shows no invocation `running`, `ready` or `suspended`, at most 2 × `COS_DELIVER_S` (180 s).
An invocation in flight at the restart replays on the new code, and one whose handler's Restate operations changed meets other commands in its journal and holds its object until killed, as in #133.
The wait covers the kickstart of an unchanged LaunchAgent, the reload of a changed one and the SIGTERM to an unchanged LaunchDaemon's pid; a changed LaunchDaemon still waits for the admin's commands, which restart `cos serve` with no wait.
It prints `Waited <n> s for the Restate invocations in flight to finish` when it waited, and nothing when nothing was in flight.
It names each `paused` or `backing-off` invocation on stderr and does not wait for it, since neither drains by itself.
At the cap it names each invocation still in flight and restarts anyway, and an admin API that does not answer for the whole cap restarts it with no drain.
