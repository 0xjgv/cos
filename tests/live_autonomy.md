`tests/live_autonomy.py`: run by hand, never by `make test` (its name does not match `test_*.py`), since it starts real Claude Code sessions (`claude -p --model haiku`) that spend real tokens: about 18 minutes and 0.05 USD for the four scenarios, at most 0.5 USD a call and 2 USD a run.
It needs `claude` on PATH and logged in, and what `tests/durable_harness.py` needs (`restate-server`, and `restate-sdk` or uv).
Through the harness,
with a stub `gh` and the harness's stub `reason-network`: a probe session that says one word,
then per scenario a mock repository (a bare remote under a `github.com/` path) where a fresh session pushes a one-line fix,
the PR gains the scenario's review,
the WAKE packet is its next prompt (`claude -p --resume`),
and the ack timer fires after `COS_ACK_S=150`;
an inconclusive scenario runs once more;
then `cos cost --json` over copies of the transcripts.
It keeps the sessions off this machine's restate-server and ledgers: `ZDOTDIR` an empty dir, so the Bash tool's zsh reads no `~/.zshenv` (which can export the production `COS_RESTATE_*`);
the agent's `cos` pinned to the harness's addresses and state root with the ledger variables dropped;
`--setting-sources project,local`, so no user hook, plugin or CLAUDE.md loads;
no scenario unless the probe's own Bash tool shows the harness's addresses and nothing on `ts.net`;
and every remaining session stopped once a tool output names the production host.
One table on stdout, the JSON report at `COS_LIVE_REPORT` (default beside the harness's temp dir) with the transcripts and logs beside it; the mock sessions' transcripts are removed from the config home's `projects/`.
Exit 0 only when the probe, every scenario and the cost read pass.
