`tests/test_durable_two_machines.py` runs a wake's whole path across two machines in `make test`.
The orchestrator runs the real `PR` and `Owner` objects on a test `restate-server`, and a second machine runs a real `cos teammate host` with its own state root, `machine.json`, `HOME`, and stub `rex`, `rex-agents`, `claude` and `reason-network`.
The stub `reason-network` in `tests/durable_harness.py` hands each send to that machine's `cos-actions` session to its host, which delivers there and resolves the reply's awakeable at the test server's ingress.
Its tests cover a live session delivered, a gone one resumed, an earlier build's entry with no `person`, a merged PR's end notice, and one request handed over twice.
Each of the first, third and fourth fails when the fix of #134, #137 or #138 is undone.
The file adds about 5 seconds to `make test`.
