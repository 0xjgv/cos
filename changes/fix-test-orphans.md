A test's long-lived servers now end with the test, however it dies (SIGKILL, a tool timeout, a `setUpClass` that raises): before, a killed `make test` left its `restate-server`, `cos durable serve` and the python under `uv run` running with no parent.
`tests/reaper.py` starts a `sh` that blocks on a pipe only the test holds and owns the process group the test's children join; when the test dies the kernel closes the pipe and the reaper sends the group SIGTERM, then SIGKILL 5 seconds later.
`tests/durable_harness.py`, `tests/test_serve.py`, `tests/test_watches.py` and `tests/test_queue.py` spawn their servers into that group, and `stop()` still ends them in order first;
`tests/claim.sh`'s and `tests/cos-start.sh`'s ingress stubs exit when their stdin, a FIFO the test shell holds, closes.
