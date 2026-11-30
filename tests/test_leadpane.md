`tests/test_leadpane.py` runs the managed Herdr launch path with stubbed RPC, ledger writes and Rex placement.
It also starts a lead through `cos start` against a Unix socket stub and a temporary ledger, then reruns the command to verify that it uses the existing viewer and terminal.
It checks runtime names, identity labels, the id retained in the ledger, and the matching view name.
It also checks name collisions, reuse of a pending launch even when opening the Rex viewer fails, and resuming a saved Codex conversation under a new terminal id.
Resume tests verify that rejection preserves the old terminal binding and a lost reply can be reconciled using the staged nonce for a live or finished terminal without resending its prompt.
A staged resume with no terminal stays unconfirmed until `RESUME_ATTEMPT_S`, then is cleared and launched again under a new nonce.
A fake Codex executable verifies that the startup wrapper forwards Herdr's terminal id to Codex tool shells.
It also verifies that the wrapper clears the core's stale Restate routes and GitHub credentials and carries the caller's explicit GitHub configuration.
