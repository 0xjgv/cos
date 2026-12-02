`tests/test_human.py`: `human.not_human()`, the check every cos decision passes, on the process table a stub `ps` prints with this process's pid in it.
A human's shell in a Rex pane (a server name holding spaces) under the Claude desktop app (`Claude`) passes, and so does an empty marker;
each agent marker set (`LEDGER_AS`, `CLAUDECODE`, `CODEX_THREAD_ID`, `ANTIGRAVITY_CONVERSATION_ID`, `COS_ROLE`) refuses with its name;
`claude`, `codex` or `agy` among the parents refuses with no marker set, naming it and its pid;
no controlling terminal (`??` on macOS, `?` on Linux) refuses;
and a table it cannot read (`ps` failing, missing, or without this process) or trace (a missing parent, a cycle) refuses.
`tests/fixtures/bin/ps` is the stub the other tests put first on `PATH` to show the check a human's terminal (`FAKE_PS_TTY` and `FAKE_PS_AGENT` reshape it); it passes every other `ps` to the real one.
