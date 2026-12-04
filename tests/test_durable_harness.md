`tests/test_durable_harness.py`: `tests/durable_harness.py` built in a child Python, every process it spawned (`restate-server`, `cos durable serve` and the python under `uv run`) gone within 10 seconds of a SIGKILL of that child, and within 5 seconds of `stop()`;
it removes the directory a killed Harness leaves.
A Harness whose first ingress port another socket already listens on starts again on fresh ports, its endpoint registered.
Three such starts raise, with `restate-server`'s "failed binding" log from each.
A Harness with no endpoint answers an admin query at once: it waits until every partition runs, not only for `/health`.
A Harness with no endpoint answers an admin query at once: it waits until every partition runs, not only for `/health`.
It skips as `tests/test_durable.py` does, without `restate-server` or a way to run `restate-sdk`.
