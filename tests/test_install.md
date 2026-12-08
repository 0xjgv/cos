`tests/test_install.py`: `scripts/package.sh` builds one wheel and `install.sh` installs it into temp uv dirs: `cos version` prints the latest reachable tag's version and the build's commit (`0.9.0 (16002b9)`, `-dirty` after the hash for a build with uncommitted changes),
`ledger version` the version alone,
the git and gh shims and `cos-gh` ship executable,
with `next-path.sh` and the gh shim's checker `prhold.py`,
each skill the package ships linked into `CLAUDE_CONFIG_DIR/skills`,
`~/.claude/skills`,
`COS_LEAD_CONFIG/skills`,
each account's and `~/.agents/skills`,
an account being a `~/.claude-<name>` holding `.claude.json`,
not a `.bak` copy or a folder with none,
and one config named twice linked once,
a link into an older cos install or a dangling one renewed,
the user's own link or directory left alone,
a missing link put back by a rerun,
an unwritable dir a warning with the install going on,
a skill added to the installed package linked by an up-to-date run,
a folder with no `SKILL.md` left unlinked,
and a standalone `ledger` uv tool is uninstalled,
a rerun included,
so no uninstall of it can delete cos's `ledger`;
a private release (stub `curl` failing, stub `gh` serving dist/) installs through gh as the repo owner's account when the active one cannot read it (only for the default release URL), or as the active account when the owner is not logged in or its token fails, a set `GH_TOKEN` kept;
the install's service refresh calling no `launchctl` for the machine's own jobs;
`cos update`, latest or pinned, stops at checksums.txt when installed and installs the wheel as the owner when not.
Needs uv (skipped without it); every uv call in it sets `UV_TOOL_DIR` and `UV_TOOL_BIN_DIR`, and every install `CLAUDE_CONFIG_DIR` and a temp `HOME`, uv keeping the machine's cache and Pythons and the refresh its LaunchAgents.
