`tests/test_durable_harness.py`: `tests/durable_harness.py` built in a child Python, every process it spawned (`restate-server`, `cos durable serve` and the python under `uv run`) gone within 10 seconds of a SIGKILL of that child, and within 5 seconds of `stop()`;
it removes the directory a killed Harness leaves.
It skips as `tests/test_durable.py` does, without `restate-server` or a way to run `restate-sdk`.
