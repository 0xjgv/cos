`cos teammate sync` syncs a teammates root (the global one, or a repo's `teammates/` that the repo's own git does not track) between the human's machines through a git remote the human makes: `--remote <url>` once per machine joins it,
and then each teammate's run syncs before it copies `memory/` and after it saved a note,
and `new` after it writes `PROFILE.md`,
each warning on stderr when it fails and never costing the answer.
It carries each teammate's `PROFILE.md` and `memory/` and nothing else, so `.claude/` and `.mcp.json` stay on each machine; a note or `PROFILE.md` both machines changed keeps both versions, and each `memory/MEMORY.md` merges by line.
`cos memory sync` now merges each `MEMORY.md` in its folder by line, a nested one included, where it kept a nested one's other version beside it.
