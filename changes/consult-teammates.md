Teammates run on Codex (`codex exec` with no user config or rules) and Antigravity (`agy -p` in its terminal sandbox, no MCP) as well as Claude Code, within the human's model limits;
a codex or agy teammate with a `.mcp.json` or `.claude/settings.json` beside it is refused, since only Claude Code honors them.
Each reads a snapshot of its repo, a shallow clone of HEAD with the uncommitted changes to tracked files, and writes only `memory/`; a codex teammate's fence also denies every worktree, git dir and object store of the repo, each disk under `/Volumes` and the rest of your home.
So no older commit, stash, remote URL or untracked file reaches it, nor a base to diff committed work against.
cos refuses before either starts a repo whose HEAD or tracked files hold a credential, by its name or by a path a home-dir deny names (a dotfiles repo's `.netrc` or `.ssh/`), and a repo with no commit yet;
it refuses a codex teammate while `/etc/codex/config.toml` or `managed_config.toml` defines `mcp_servers`, which `--ignore-user-config` keeps.
`cos teammate tidy` on codex or agy skips a lesson whose repo it may not snapshot, with its reason on stderr, and tidies the rest.
`cos teammate new design-advisor|optimizer|reviewer --global` writes a packaged role; `reviewer` runs `codex:gpt-6.2-astra:max`, the human's pick, since the cross-family review experiment measured Astra at high and max is unmeasured.
The built-in limits let Astra run at `max`, so the packaged `reviewer` installs on a clean machine; your own `limits.json` still wins.
A global teammate asked here reads the asker's worktree (none outside a git repo), its credentials denied; its lesson logs that worktree, and `cos teammate tidy` reads it to check the lesson.
A teammate's answer has 30 minutes, not 15, so a max-effort review finishes.
`cos evidence` prints each teammate consult the lead lists in its evidence file's `consults`, `unverified` with its outcome when this machine's teammate log has no answer to that task on that thread, so a lead cannot cite another lead's thread.
