CI fails when the durable tests would skip: `test.yml` and `release.yml` set `COS_REQUIRE_DURABLE=1`,
which `scripts/test.py` passes to each unit and `tests/durable_harness.py`'s `skip_reason()` turns into an error,
so a broken `restate-server` install no longer gives a green run that tested nothing.
A local `make test` without `restate-server` still skips them.
