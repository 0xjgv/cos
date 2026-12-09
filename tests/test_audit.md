`tests/test_audit.py`: `cos audit` (`cos/bin/audit.py`) on hand-written transcripts in a temp `CLAUDE_CONFIG_DIR`: each signal and its `file:line` (a `Skill` call by `name` or `plugin:name`,
a `Read` of `<name>/SKILL.md`,
a Bash command naming one through a shell variable (`$P/<name>/SKILL.md`),
an `Agent` call to `comment-sicko` for `no-comments`);
the subagents' transcripts read after the main one;
a near-miss path (`skills/deslop-extra/SKILL.md`, `SKILL.md.bak`) and a prefix of a skill's name not counted, nor the agent's name asked as a skill;
a tool call a forked transcript copies counted once;
exit 0 when every skill has a signal, 1 when one has none;
a task resolved through a stub `ledger show --json` to its lead's transcript;
exit 2 for a task or transcript not found and for bad usage.
`agent_after` skips an `Agent` call with no timestamp and finds the same call once it has one, and `--agent-after` is bad usage; `tests/test_verify.py` covers the calls it finds.
