The `Stop` hook waits up to 5 s for `Owner.stop`, not 1.5 s.
Under load the hook spent most of 1.5 s starting, gave up, and `Owner.stop` still marked the wake as named, so neither that stop nor the next was refused.
`test_durable_pr.StopGateTests` failed for the same reason under `make test`.
