Teammates run on Codex (`codex exec` with no user config or rules, reading of your home only a snapshot of its repo and its own folder, writing only `memory/`) and Antigravity (`agy -p` in its terminal sandbox, writing only `memory/`, no MCP) as well as Claude Code, within the human's model limits;
a codex or agy teammate with a `.mcp.json` or `.claude/settings.json` beside it is refused, since only Claude Code honors them.
A codex or agy teammate reads a snapshot, never the repo itself or its `.git`, since agy cannot be kept from a `.env` there and the git of either reads each commit in `.git`.
A codex teammate is denied the whole repo, a file made there during the run included, and the git dir a linked worktree, a `--separate-git-dir` checkout or a submodule keeps outside it.
Its zsh writes a here-doc's temp file in `$TMPDIR`, which its fence lets it write, not at `/tmp/zsh`, where the here-doc failed after its redirect had emptied the file: a tidy lost both of a teammate's notes that way.
The snapshot is a shallow clone of HEAD alone with no remote, the uncommitted changes to tracked files copied in, so no older commit, stash, remote URL or untracked file reaches it, nor a base to diff committed work against;
a repo whose HEAD or tracked files hold a file named as a credential is refused before codex or agy starts, as is a repo with no commit yet.
`cos teammate new design-advisor|optimizer|reviewer --global` writes a packaged role; `reviewer` runs `codex:gpt-6.2-astra:max`, the human's pick, since the cross-family review experiment measured Astra at high and max is unmeasured.
A global teammate asked here reads the asker's worktree (none outside a git repo), its credentials denied; its lesson logs that worktree, and `cos teammate tidy` reads it to check the lesson.
A teammate's answer has 30 minutes, not 15, so a max-effort review finishes.
`cos evidence` prints each teammate consult the lead lists in its evidence file's `consults`, `unverified` when this machine's teammate log has no answer on that thread.
