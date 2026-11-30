`tests/live_profile.py`: run by hand, never by `make test` (its name does not match `test_*.py`), since it starts a real Claude Code session that spends real tokens: about 5 seconds and 0.10 USD, at most 0.5 USD.
It needs `claude` on PATH and logged in, with the `pstack@cursor-plugins` plugin installed.
It runs the real `cos profile poteto` with `COS_STATE` in a temp dir, so the real profile memory stays untouched, and a `claude` shim first on PATH that execs the real binary with the flags cos built plus a headless one-turn canary question (`-p`, no tools, no MCP servers, no saved session).
The user's settings and hooks load, since the plugin is installed at user scope, so `COS_RESTATE_INGRESS` and `COS_RESTATE_ADMIN` name a closed port and `cos claim-hook` cannot reach this machine's restate-server.
From the binary's init event: an Opus model, `bypassPermissions`, the pstack plugin loaded, `pstack:poteto-agent` among the agents, and the memory directory under `COS_STATE`.
From the answer, which proves the profile's terms and inlined files reached the model: the poteto-mode `SKILL.md` path, the subagent kickoff line with the path filled in, the adapter's `pstack:poteto-agent`, and the memory directory.
The expected paths come from the plugin path the init event reports, so the path cos put in the terms must be the one Claude Code loaded the plugin from.
One table on stdout and the cost; on a failure, the answer and `cos profile`'s stderr on stderr.
Exit 0 only when `cos profile` exits 0, both events arrive and every row passes.
