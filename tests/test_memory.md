`tests/test_memory.py`: `cos memory migrate` and `cos memory prune`, run in a temp repo whose `origin` is `git@github.com:o/r.git`, with `HOME`, `COS_STATE` and `CLAUDE_CONFIG_DIR` in a temp dir.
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
A lock migrate cannot take (`.MEMORY.md.lock` a folder) exits 1 with one stderr line naming the cause.
`cos memory prune` removes each named fact file,
by its bare name or a path to it through a link to the folder,
a name given twice once,
and each `MEMORY.md` line whose first link names it (`a.md`, `./c.md`, `<e.md> "title"`, `<f g.md>`),
keeping a line that only mentions it after its own entry,
a file whose name holds another's (`ab.md`),
a last line with no newline,
a CRLF ending and a U+2028 inside a line it keeps as they were,
and posts `memory pruned <files>: <reason>` through a stub `ledger` before it removes anything.
It refuses, exiting 1 with nothing removed or posted, a path outside the folder, `MEMORY.md`, a directory, a link, a missing file, `.` and `..`.
It refuses while another chief of the repo is live by its `chief.json` (a ledger under the state root whose chief's `cwd` is in the repo and whose process runs, or that registered with no event yet), not for a dead one;
a caller whose `LEDGER_DIR` names that ledger is refused unless it is a chief (`COS_ROLE=chief`), which is one of the ledger's processes, and a second live process (a `sleep` of its own) that joined its record is refused;
when `ps` cannot be read, every chief counts as live, the caller's own too.
A `ledger post` that fails exits 1 with its stderr and removes nothing.
A prune with no file, no `--why`, an empty reason or two `--why` exits 2 with the usage.
Migrate runs whole under the same lock, `.MEMORY.md.lock`, which the folder comparisons leave out.
