`cos serve` holds an exclusive `flock` on `<state root>/serve.lock`, so a second one on the same machine exits 1 with `cos serve: another cos serve holds <path>` before it starts a listener.
Before, a `cos serve` started by hand beside the launchd job ran a second host, with its own `teammates` and `cos-actions` listeners, and a second doctor and distill loop; on the orchestrator until its endpoint failed to bind port 19080, and with `--host-only` for good.
The kernel drops the lock when the process dies, so a crash or a launchd restart leaves nothing stale.
