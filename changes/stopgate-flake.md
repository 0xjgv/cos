The `Stop` hook waits on a silent restate-server for up to 5 s from its start, not 1.5 s.
Under load the hook spent most of 1.5 s starting, gave up, and `Owner.stop` still marked the wake as named, so neither that stop nor the next was refused.
`test_durable_pr.StopGateTests` failed for the same reason under `make test`.
