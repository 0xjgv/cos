`tests/test_memory.py`: `cos memory migrate`, run in a temp repo whose `origin` is `git@github.com:o/r.git`, with `HOME`, `COS_STATE` and `CLAUDE_CONFIG_DIR` in a temp dir.
Two accounts' memory folders for the repo (`~/.claude-work`, the `CLAUDE_CONFIG_DIR`, then `~/.claude`) fold into `<COS_STATE>/memory/o-r`, and a `~/.claude-<name>` with no `projects/`, or a `~/.claude-work.bak` with one, is no account;
a file both hold the same is copied once, a file that differs keeps both, the later account's copy named `<stem>.<config dir><ext>` and said in the output, and `MEMORY.md` takes the later account's lines it lacks, its pointer to the differing file rewritten to that copy.
Each old folder is kept whole as `memory.pre-cos` (`memory.pre-cos-2` when an earlier one holds that name, which stays as it was), and its path becomes a link to the shared folder.
A second run prints `nothing to migrate` and changes no file, link or text under `HOME` or the state root.
With `--config` dirs,
an old path that links elsewhere is skipped and said (one that links to the folder is not, when `COS_STATE` spells it in another case on a disk that folds case, a test skipped elsewhere),
and a copy that fails (an unreadable file) exits 1 with the error,
leaving that old folder in place,
not renamed or linked;
once the file reads, a rerun copies it, with nothing else in the shared folder, and links the old path.
Run in a worktree of the repo, it finds the old folder under the main checkout's path, as Claude Code keys every worktree's memory by it.
Anything but `migrate` with `--config <dir>` pairs exits 2 with the usage.
