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
`cos memory sync` runs on two machines,
`mini` and `air`: two state roots,
each naming itself in `machine.json`,
`air`'s spelled through `/var` where `mini`'s is `/private/var`,
both syncing to one bare remote in the temp dir,
with `HOME`'s git config signing each commit with a program that fails and naming no user.
A first push with `--remote` puts every note (one in a subfolder) and `MEMORY.md` on the remote, leaves out the lock and a `.partial` copy, authors the commit as `mini`, unsigned, and a second sync prints `up to date`.
A first join, after a bare sync refused for want of a remote, keeps every note of both, a note both hold alike once, both versions of `n.md` (`mini`'s as `n.mini.md`, said on stdout, with cos's line for the copy) and each `MEMORY.md` line once, the same on both machines and the remote.
A bare sync of a folder whose history shares none with its origin exits 1 naming `--remote`, the folder as it was.
A round trip carries a note and its line from `mini` to `air`, and lines both machines appended between syncs are all kept on both.
A merge keeps `air`'s duplicate line, its CRLF, U+2028 and last line with no newline as they were, and `mini`'s new line holding a U+2028 whole.
A prune on `mini` travels to `air`, which appended the next line meanwhile, and no line on either points at the pruned file;
a line `air` edited for a file `mini` pruned goes with the file;
in one merge, a file pruned on one machine and edited on the other (either way round), a file both edited, and a file both edited whose line one machine changed end with ours' lines in place and cos's one line for each copy;
a clean merge gives `a.md`, whose line `mini` dropped while `air` edited it, its line back, and `c.md`, edited on `air` while `mini` edited its line, `mini`'s line alone;
an index line one machine edited replaces the old one on both.
A note both machines edited keeps both versions with no conflict marker, no merge in progress and nothing left to commit, the other's version with cos's line for the copy;
a rule after cos's in `info/attributes` that lets git merge text (`*.md merge`) still leaves both versions and no conflict marker;
a note this machine made a link exits 1 naming it with the remote and the link's target as they were, and syncs once the link is gone;
a `MEMORY.md` link a clone pushed to the remote exits 1 naming it in origin, the folder as it was;
a note whose name holds a newline, an escape, a bidirectional mark and a non-ASCII letter keeps its bytes and is printed escaped;
a commit pushed from a plain clone by an author named `a/b<ESC>[2J` names the copy `a.ab2J.md`.
A remote that is gone exits 1 with git's fetch error, and a remote that refuses the push (`receive.maxInputSize`) exits 1 with git's push error, the files as they were and no merge in progress; once the remote takes it, the next sync merges.
With no `git` on PATH a sync exits 1 naming git's `OSError`.
A sync waits for another process holding the folder's lock.
`--if-changed` pushes an unsynced note, and with nothing changed and the remote gone exits 0 with no output, so it made no fetch.
A folder with no `.git`, then one with no `origin`, gets no `.git` and no commit from prune, which prints only its own lines, and migrate prints only `nothing to migrate`.
A prune whose sync fails exits 0 with a stderr warning naming git's cause and that the next sync pushes it; the next sync does.
`sync` with any other arguments exits 2 with the usage.
A local git call reads none of the human's setup: with `~/.config/git/config` signing,
`~/.config/git/ignore` naming `scratch.md`,
`~/.config/git/attributes` setting `eol=crlf`,
a `GIT_CONFIG_SYSTEM` file,
`GIT_CONFIG_PARAMETERS` (`core.autocrlf`),
`GIT_CONFIG_COUNT` (`commit.gpgsign`) and `GIT_INDEX_FILE` set,
both versions of `scratch.md` are kept and every note keeps its LF bytes.
A folder cloned from the remote by hand gains cos's `info/exclude` lines after its own rule and `info/attributes`, so neither its rule's file nor the lock nor a `.partial` copy is pushed, and a second sync adds nothing.
Switching a synced folder to a new empty remote with `--remote` pushes its notes there.
`IndexDrawTests` runs the index merge `merged` calls,
`memory.indexes` (a pure function: `memory.index` once per `MEMORY.md` dir, then the copy lines, `with_copies`),
on 2,000 merges drawn from a fixed seed (`check_draws`) at the top of a chief's folder,
and on 2,000 more that each draw two indexes at once,
`alice/memory/` and `bob/memory/` of one teammates root,
with the same file names and their own lines and versions,
merged together through the teammates root's kind,
each checked against its own draw,
so a fact,
a line or a copy that crosses dirs fails;
each draw has a base index with a heading, a URL, an absolute link, doubled lines and two lines for one note, and two sides that prune, edit (sometimes alike), re-line, drop or double lines and add notes;
some draws are a first join with the same lines on both, hold a retired copy `n0.mini.md` that one side prunes while both edit `n0.md`, hold a copy `n0.mini.md`, indexed or not, whose bytes theirs' new `n0.md` matches, so the merge reuses it, or have ours unindex a note both edit;
the tree's files follow git's rule, and a note both changed gets a copy named as `place` names it.
It checks that no line is rewritten,
that no line names a file the result lacks,
that each new copy has exactly one line and it is cos's,
and a reused copy only the lines a side held,
that a both-changed note keeps ours' lines alone,
that every file of the tree either side indexed has a line,
that ours' surviving lines lead in their order with every copy,
that a line unchanged from the base is in the result no more often than in ours (at most once when only theirs kept it, and then as its file's only line),
that no `os.stat` or `os.lstat` runs,
and that the dirs merged are the drawn ones,
none at the top of a teammates root;
and that 5,000 notes, every line cut by the other side, merge in under 2 s.
A larger draw runs by hand: `python3.13 -c 'import tests.test_memory as t; print(t.check_draws(<seed>, <count>))'`, with a third argument `("alice/memory/", "bob/memory/")` for a teammates root's.
