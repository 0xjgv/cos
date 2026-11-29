`tests/live_herdr.py` exercises a managed `cos watch`, a Restate PR observation, delivery to a terminal with no Rex viewer, and `cos ack`.
It starts private foreground Herdr cores and a temporary Restate server, stubs GitHub and Reason, and compiles a small foreground program named `codex` that records the WAKE.
The connected-core cases deliver to a second core over Herdr's machine protocol and resume an ended lead there from a temporary ledger.
The resumed program records the WAKE it received as its launch prompt.
Run it from the checkout with a C compiler, restate-server, the project dependencies and Herdr 0.1.22 installed:

```sh
COS_TEST_HC_BINARY="$(command -v hc)" .venv/bin/python tests/live_herdr.py
```
