A root `CLAUDE.md` imports `AGENTS.md`, so every Claude Code session started in the cos repo, a lead's subagents included, now loads it.
A session already running keeps the instructions it started with.
`AGENTS.md` ends with a `## Guidelines` section: nine entries, one per class of defect the reviewer keeps finding, each with an id, a bad and a good form from this repo and a check.
`cos/agents/teammates/reviewer.md` asks the reviewer to name the entry's id beside a defect that breaks one, and `no guideline` for a known class no entry covers.
A live reviewer reads its own `PROFILE.md`, which this change does not touch: copy that sentence into the `PROFILE.md` of each `reviewer*` teammate `cos teammates` lists.
