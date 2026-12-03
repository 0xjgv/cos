Teammates run on Codex (`codex exec` with no user config or rules, reading of your home only a snapshot of its repo and its own folder, writing only `memory/`) and Antigravity (`agy -p` in its terminal sandbox, writing only `memory/`, no MCP) as well as Claude Code, within the human's model limits;
a codex or agy teammate with a `.mcp.json` or `.claude/settings.json` beside it is refused, since only Claude Code honors them.
A codex or agy teammate reads a snapshot, never the repo itself or its `.git`, since agy cannot be kept from a `.env` there and the git of either reads each commit in `.git`.
A codex teammate is denied each worktree of the repo whole, the main checkout and its siblings included, and a file made there during the run.
It is denied each git dir and object store the repo reads, wherever it lies: a linked worktree's, a `--separate-git-dir` checkout's or a submodule's, one inside the teammate's own folder, and each store a `--shared` or `--reference` clone borrows.
A path its fence must deny with a control or glob character in it refuses the run before codex starts, since codex's sandbox ignores a rule on such a path and the path stays readable.
Its shell's `TMPDIR` is a fresh `tmp/` in the teammate's state folder, the one temp dir its fence writes, since the asker's `$TMPDIR` may be unset, as on Linux, or inside a repo.
Its zsh writes a here-doc's temp file there, not at `/tmp/zsh`, where the here-doc failed after its redirect had emptied the file: a tidy lost both of a teammate's notes that way.
The snapshot is a shallow clone of HEAD alone with no remote, the uncommitted changes to tracked files copied in, so no older commit, stash, remote URL or untracked file reaches it, nor a base to diff committed work against;
a repo whose HEAD or tracked files hold a credential, by its name or by a path a home-dir deny names (a dotfiles repo's `.netrc` or `.ssh/`), is refused before codex or agy starts, as is a repo with no commit yet.
A codex teammate is refused while `/etc/codex/config.toml` or `managed_config.toml` defines `mcp_servers`, which `--ignore-user-config` keeps, and its fence denies each disk mounted under `/Volumes`.
`cos teammate tidy` on codex or agy skips a lesson whose repo it may not snapshot, with its reason on stderr, and tidies the rest.
The built-in limits let Astra run at `max`, so `cos teammate new reviewer --global` works on a clean install; your own `limits.json` still wins.
`cos teammate new design-advisor|optimizer|reviewer --global` writes a packaged role; `reviewer` runs `codex:gpt-6.2-astra:max`, the human's pick, since the cross-family review experiment measured Astra at high and max is unmeasured.
A global teammate asked here reads the asker's worktree (none outside a git repo), its credentials denied; its lesson logs that worktree, and `cos teammate tidy` reads it to check the lesson.
A teammate's answer has 30 minutes, not 15, so a max-effort review finishes.
`cos evidence` prints each teammate consult the lead lists in its evidence file's `consults`, `unverified` with its outcome when this machine's teammate log has no answer to that task on that thread, so a lead cannot cite another lead's thread.
