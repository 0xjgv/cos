`tests/test_teammate.py`: `cos/teammate.py`: a teammate with `machine:` asked on another machine through a stub `reason-network` (the question,
thread and asker sent to that machine's `teammates` session from a fresh reply session,
its reply's stdout,
stderr and rc printed,
nothing run or logged here;
refused with one line and rc 1, never run here, when the machine is not on the team, `reason-network team` fails, the send fails or no reply comes;
on its own machine answered here, and a teammate with no machine never asking Reason),
`cos teammate host` (one request answered as the teammate and replied to its sender with `--reply-to` and logged `from` the asker via its address, a teammate that lives elsewhere or is unknown replied rc 1 with nothing run, a stray message answered with a note),
`cos teammate ask` (the answer, then `thread: <id>`, printed and logged with `from` (the asker's `LEDGER_AS`), the role's hash, cost, session and `thread`, and `profile.json` written;
`--thread` resuming a session answered here within a day, an unknown or day-old id answering fresh with one stderr note;
a `lesson:` logged against its thread with no run;
a failed run one stderr line, rc 1 and an `error` entry;
no such teammate one line and nothing logged;
a name logged for another profile that still exists refused with nothing run, and re-pointed once that profile is gone),
the `claude -p` run (the profile's model and effort,
the contract then the role as its system prompt,
only the teammate's `.mcp.json`,
memory in `memory/`,
credentials denied,
the asker's agent session variables and the lead's `cos/shims` on `PATH` (on every harness) dropped and the rest of its environment kept,
the asker's stdin passed through,
the teammate's own `.claude/settings.json` merged into `--settings` (its grants after cos's, its denies after the credential denies),
cwd the teammate's directory with its repo as `--add-dir`,
the session returned,
`--resume` for a thread and one fresh answer when it fails,
a 30-minute timeout,
a run waiting on `run.lock`),
the `codex exec` run (the profile's model and effort as TOML `-c` values,
no user config,
rules,
apps,
hooks or web search,
`GIT_CONFIG_GLOBAL=/dev/null` for its shell,
the contract,
the role,
where memory goes and `memory/MEMORY.md` as `developer_instructions` (no index when it or `memory/` is a link, on agy too),
a permissions profile that reads `/`,
of the home dir only a snapshot of the repo,
the teammate's folder,
codex's own files and the codex on `PATH` (each other entry denied, the dirs above them still read, since git stats them),
writes only `memory/` (made on a new teammate's first codex or agy run, since their fence writes only a folder that exists) and the temp dir and denies the credentials as paths,
the file globs under the snapshot,
the repo and the teammate's folder,
and the repo itself,
its `.git` included,
with the repo outside the home dir or under it,
so that a `.env` only an older commit holds stays out of reach (the snapshot's git has one commit and no `HEAD~1`, and the answer names the repo's paths),
while a `.env` in HEAD is refused before codex starts,
and of `~/.codex` reads codex's own install and `AGENTS.md` but no credential,
transcript,
config or file added later,
`-C` and cwd the teammate's folder with nothing on stdin,
the last agent message and the thread parsed from `--json` with no cost,
`resume <id>` after the options,
a `turn.failed` raising at exit 0 or 1;
a global teammate denied each other entry under `~/.config` but not its own folder),
the `agy -p` run (the `cos-teammate` agent written into the teammate's state folder with its frontmatter and the contract,
role and memory as its body,
`--sandbox` and settings that allow reading a snapshot of the repo,
nothing else of it,
and writing `memory/` and deny MCP tools,
`PROFILE.md`,
that folder and the credential paths (no deny glob, which agy ignores),
with no `command(...)` allow and no `--dangerously-skip-permissions`,
the snapshot a clone of HEAD in the teammate's state folder holding the uncommitted changes to tracked files (a changed, a staged and a deleted file) and no untracked file or `.env`,
made with a global `post-checkout` hook off,
its git log HEAD's commit alone,
with no older blob,
stash,
tag,
remote or remote URL,
and never a worktree of the repo,
made under a hook's `GIT_DIR` and `GIT_INDEX_FILE` with the repo's staged change and remote left alone,
without a file taken out of the index but kept on disk,
a file under a tracked dir replaced by a link to outside the repo,
or a write through a link (a staged link that replaces a dir, a dir that replaces a link HEAD has),
named in the prompt as a copy of the repo,
its path in the answer rewritten to the repo's,
and it removed after the run,
a failed run or a timeout,
and one a killed run left removed at the next;
`GIT_CONFIG_GLOBAL=/dev/null` in its environment (not on claude or codex);
refused,
with one message,
before codex or agy starts when HEAD or the snapshot holds a file named as a credential (named by its repo path, one under `venv` too, and one deleted but not committed; an untracked `.env` and a tracked `.env.example` do not count),
when the teammate's folder holds one,
and for a dir that is not the top of a git work tree,
and through `ask` on either one line,
an `error` entry and no run;
`--effort` only for a three-part spec, `--print-timeout` a minute or more under the run's timeout, `--conversation` for a thread, the response and conversation parsed with no cost, a status other than `SUCCESS` raising with an error string or object),
`cos teammate tidy` (from any cwd: `nothing to tidy` and no run until a lesson waits or `MEMORY.md` passes 200 lines;
the pending lessons as JSON after the tidy prompt in one run with the contract and role in the teammate's directory;
a failed run one stderr line with the cursor kept;
the cursor at the count read before the run, so a lesson logged during it waits;
a `tidy` entry with its cost;
a tidy started during another waits and runs nothing;
a teammate that never answered here refused;
a scoped teammate's answer and tidy reading its repo alone, given an asker's dir or a lesson's `dir`),
a global teammate run with no `--add-dir` and reading its own folder but no other config,
a global teammate asked here reading the asker's worktree (its toplevel from a subdir, none outside a git repo) on claude (`--add-dir`),
codex (a snapshot of it, its file globs denied under the snapshot and the worktree, and the worktree and the `.git` it shares with its main checkout denied, outside the home dir or under it) and agy (a snapshot of it, with no grant on the main checkout's `.git`; none outside a git repo),
and none when `cos teammate host` answers for it (a lesson through the host logs no `dir`),
a lesson asked here logging the asker's worktree as `dir` (none outside a git repo),
and no `repo` from a bare repo's worktree (the bare repo in a plain dir, inside another work tree, at its top or named `.git`),
and its tidy reading each `dir` of its pending lessons that remains,
else the lesson's `repo`,
the main checkout of a worktree since removed,
once each,
on claude (`--add-dir` each, the `dir` in the prompt),
codex (a snapshot of each, file globs denied under each snapshot and each dir) and agy (a snapshot of each, with no grant on any `.git`),
and none for lessons logged without one,
`locate` refusing a bad name,
a missing description,
an unknown harness kind (`antigravity` included),
a codex or agy teammate with `.mcp.json` or `.claude/settings.json` beside it (a claude one keeps them),
and a harness over the human's limits (astra at max refused under the packaged caps and allowed under the human's file, fable at xhigh refused, an agy model ID's trailing level checked and a spec that names an effort beside it refused, the refusal naming the limits file and no `ledger ask`),
resolving codex and agy teammates,
resolving a worktree to the main checkout's teammate,
the nearest `teammates/<name>` at or above the repo or dir winning over a global one,
and a nested repo reaching its parent dir's teammate,
`cos teammate new` (from a worktree, only `PROFILE.md` in the main checkout, its description read back as given and its harness;
`--global` from outside a repo writing only the global `PROFILE.md`, and without it the cwd's `teammates/`;
a codex harness accepted;
with no `--description` each packaged role written as packaged, `reviewer` on `codex:gpt-6.2-astra:max` refused under the packaged limits with nothing written, `--harness` replacing the role's harness line, and `--description` writing the template as before;
each refusal one stderr line with nothing written: a bad or taken name, an empty, multi-line or padded description, a bad harness, one over the limits or of an unknown kind;
bad usage),
`cos teammates` (what `ask` reaches from each cwd: nested repos at any depth, an outside worktree, a sibling and a prefix sibling out, a dir above out;
nearest first,
a name once,
the global ones last,
an unreadable profile reported with exit 1,
`--json`,
the scope line,
`--all` from anywhere,
bad usage) and `--report` (the window's counts, cost with tidy runs, median turnaround, memory lines, counts per `role` version, each lesson with the role of its thread's latest answer before it, even one before the window and not a later resumed answer's, and never its `dir`;
a teammate with no log;
all entries without `--since`;
bad usage).
