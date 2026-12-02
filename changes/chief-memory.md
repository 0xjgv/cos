Every chief of a repo shares one memory folder, `~/.local/state/cos/memory/<owner>-<repo>` (from its `origin` remote, else `cos-<repo dir>`), whatever its Claude Code account or harness.
`cos chief` passes it to a Claude chief as its `autoMemoryDirectory`, and to a Codex or agy chief in its prompt, with the format and `MEMORY.md` as it stands.
`cos memory migrate`, run once by hand in a repo, copies each Claude Code account's own memory of the repo into that folder, keeps the old folder as `memory.pre-cos` and links its path there; nothing migrates on its own.
