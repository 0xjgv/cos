Teammates run on Codex (`codex exec` with no user config or rules, reading of your home only its repo and its own folder, writing only `memory/`) and Antigravity (`agy -p` in its terminal sandbox, writing only `memory/`, no MCP) as well as Claude Code, within the human's model limits;
a codex or agy teammate with a `.mcp.json` or `.claude/settings.json` beside it is refused, since only Claude Code honors them.
An agy teammate reads a snapshot of the repo's tracked files and their uncommitted changes, never the repo itself, since agy cannot be kept from a `.env` there; a repo that tracks a file named as a credential is refused before agy starts.
`cos teammate new design-advisor|optimizer|reviewer --global` writes a packaged role.
A global teammate asked here reads the asker's worktree (none outside a git repo), its credentials denied; its lesson logs that worktree, and `cos teammate tidy` reads it to check the lesson.
A teammate's answer has 30 minutes, not 15, so a max-effort review finishes.
`cos evidence` prints each teammate consult the lead lists in its evidence file's `consults`, `unverified` when this machine's teammate log has no answer on that thread.
