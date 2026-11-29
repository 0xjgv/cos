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
the asker's agent session variables dropped and the rest of its environment kept,
the teammate's own `.claude/settings.json` merged into `--settings` (its grants after cos's, its denies after the credential denies),
cwd the teammate's directory with its repo as `--add-dir`,
the session returned,
`--resume` for a thread and one fresh answer when it fails,
a run waiting on `run.lock`),
`cos teammate tidy` (from any cwd: `nothing to tidy` and no run until a lesson waits or `MEMORY.md` passes 200 lines;
the pending lessons as JSON after the tidy prompt in one run with the contract and role in the teammate's directory;
a failed run one stderr line with the cursor kept;
the cursor at the count read before the run, so a lesson logged during it waits;
a `tidy` entry with its cost;
a tidy started during another waits and runs nothing;
a teammate that never answered here refused),
a global teammate run with no `--add-dir` and reading its own folder but no other config,
`locate` refusing a bad name,
a missing description and a codex harness,
resolving a worktree to the main checkout's teammate,
the nearest `teammates/<name>` at or above the repo or dir winning over a global one,
and a nested repo reaching its parent dir's teammate,
`cos teammate new` (from a worktree, only `PROFILE.md` in the main checkout, its description read back as given and its harness;
`--global` from outside a repo writing only the global `PROFILE.md`, and without it the cwd's `teammates/`;
each refusal one stderr line with nothing written: a bad or taken name, an empty, multi-line or padded description, a bad or codex harness;
bad usage),
`cos teammates` (what `ask` reaches from each cwd: nested repos at any depth, an outside worktree, a sibling and a prefix sibling out, a dir above out;
nearest first,
a name once,
the global ones last,
an unreadable profile reported with exit 1,
`--json`,
the scope line,
`--all` from anywhere,
bad usage) and `--report` (the window's counts, cost with tidy runs, median turnaround, memory lines, counts per `role` version, each lesson with the role of its thread's latest answer before it, even one before the window and not a later resumed answer's;
a teammate with no log;
all entries without `--since`;
bad usage).
A headless teammate starts without its caller's Herdr identity.
