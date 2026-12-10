`tests/test_teammate.py` covers `cos/teammate.py`.
A teammate with `machine:` asked on another machine through a stub `reason-network` sends the question, thread and asker to that machine's `teammates` session from a fresh reply session, and prints the reply's stdout, stderr and rc, with nothing run or logged here.
It is refused with one line and rc 1, never run here, when the machine is not on the team, `reason-network team` fails, the send fails or no reply comes.
On its own machine it answers here, and a teammate with no machine never asks Reason.
`cos teammate host` answers one request as the teammate, replies to its sender with `--reply-to` and logs `from` the asker via its address, its `model`, and no `head`.
It replies rc 1 with nothing run for a teammate that lives elsewhere or is unknown, and answers a stray message with a note.
It asks a teammate for a sender whose Reason person is on its team (the other machine's, its own, from a reply session, a lead or a terminal) and for no other: a person the team does not list,
a person the team does not list whose session is named as a member is (`eve/mp`),
a machine's name,
a member's name in another case or with more after it,
an address with no `/` and one that would not print (shown escaped) each get a reply of rc 1 whose error says why and what to do,
one line in the host's log,
and no run or log entry;
a member removed since the host started is refused at its next question, and while `reason-network team` fails every sender is.
`cos teammate ask` prints the answer, then `thread: <id>`, logs `from` (the asker's `LEDGER_AS`), the role's hash, cost, session, `thread`, the teammate's `model` and the asker's worktree `head` (null before its first commit), and writes `profile.json`.
An answer logged after a record cut short (no final newline) starts its own line, so the cut record is the only one lost.
An answer also starts its own line when an older cos, which takes no lock, cuts its record short after this cos takes the lock and before its bytes land.
An answer waits while another writer holds the log's flock, and once that writer dies mid-record and lets go it starts its own line past the torn bytes, so only the torn record is lost.
`--thread` resumes a session answered here within a day, and an unknown or day-old id answers fresh with one stderr note.
A `lesson:` is logged against its thread with no run, a failed run is one stderr line, rc 1 and an `error` entry, and no such teammate is one line with nothing logged.
An answer of `reviewer` or `reviewer-x` prints as any answer and logs the rows of its `## Rules` section,
between its one `<<<cos-rules>>>` line and the one `<<<end-cos-rules>>>` line that ends it (to its `## Writers`, trailing blanks and CR and blank lines aside),
as `rules`,
each `asked`,
`unasked` or `deletes data`,
`(none)` as `[]`,
and 200 rows of 300-character rules with four-digit ids all kept.
A finding's own headings and rows before the markers are not read, nor a marked heading that names no section after the Rules: a `### Scheduled jobs` under `## Writers`, and a `# Writers of the draft` after `## Deleting paths`.
Only the marked section is read,
in each answer of #307's review rounds 7 to 10 ending with its real section marked under the exact headings,
and blank lines after it: a sample before it,
quoted bare,
under an exact `## Rules`,
a mistyped `## Rules:` or a bold `**Rules**`,
with no Writers or Deleting paths of its own,
a `## Writers` and `(none)`,
or all three,
its row unindented,
indented one or three spaces or indented as code,
never stands in for the real section: the real deleting `R7` is logged and never the sample's `(none)`,
and the real `(none)` is logged as `[]` and never the sample's deleting `R9`.
A code fence before the marked section,
of each shape (backticks around a sample report,
tildes,
indented two spaces,
four backticks around a three-backtick example,
opened after a list item's or a quote's marker,
around plain code,
a diff block that adds a fence line,
four backticks left open around a closed three-backtick one,
and a line that starts with a three-backtick code span),
leaves the real `R7` logged,
and so does a fence under the marked `## Writers`.
A bad section is still an answered entry with no `rules`, and its `rules_error` and one stderr line, both compared literally, say what was wrong;
the stderr line says the answer was logged, how to end one (`<<<cos-rules>>>`, the three headings, `<<<end-cos-rules>>>`) and that `cos evidence` needs the section on a task with a brief and no review waiver, and asks for no new run.
An answer with no `<<<cos-rules>>>` line is refused with its own sentence: no marker at all, a bold `**Rules**`, the three sections unmarked, a sample's three sections quoted with no marker, an end marker alone, and a start marker indented, quoted or with text after it, each of which counts as none.
An answer whose last nonblank line is not `<<<end-cos-rules>>>` is refused with its own sentence: text after the end marker, a fenced sample after it, the end before the start, no end, an indented end, and a fenced marked sample's `(none)` followed by the real deleting `R7` unmarked.
A block that more than one start marker opens is refused with its own sentence: a deleting `R7` whose `## Deleting paths` quote a marked `(none)` sample left open, and a sample left open before the real block.
An answer with more than one `<<<end-cos-rules>>>` line is refused with its own sentence: that `R7` whose quoted sample closes with its own end marker, a closed sample before the real block, one after it, a stray end marker before it, and a closed sample before a real block that quotes an open one.
A block whose first nonblank line is not `## Rules` is refused with its own sentence: a mistyped `## Rules:` over `R7`, then a quoted `## Rules` and `(none)` before the real `## Writers`, and a finding's `### Rules engine` over the Rules.
A block with a line after its `## Rules` that starts with the word `rules` is refused with its own sentence, naming the line escaped: a `(none)` whose `## Writers` hold `## Rules:`, `**Rules**`, `### rules` or a quoted `> Rules` with a control character, over a deleting `R7`.
Each logs no rows.
Each wrong set of marked lines equal to a section heading is refused naming them,
so a mistyped heading leaves its section missing: `## Rules:`,
`### Rules`,
`## RULES` or a bold `**Rules**` for `## Rules`,
`## Writers:`,
`### deleting`,
no `## Deleting paths`,
`## Deleting paths` before `## Writers`,
a second `## Rules`,
and none at all.
Each bad Rules line is refused alone: a line that is no row (`Unasked:` and `## Unasked` among them, a row indented three spaces, and an id of five digits),
one holding an escape or a lone surrogate (shown escaped),
a rule or citation with nothing visible,
a 301-character rule,
a repeated id,
`(none)` beside rows,
a section with neither,
and 201 rows.
A bad line long enough to push the sentence past 300 characters is cut there.
The refusal, `reviewer.md` and the hint `cos evidence` prints (read from `verify.py`'s source, since it cannot import `teammate`) each name both markers and the three headings.
The same answer from `echo`, `reviewers` or `code-reviewer`, and a reviewer's failed run or lesson, log neither key.
An entry logged before `rules` existed reads back unchanged through `waiting.entries`, beside the new one, and `--thread` resumes its session.
A global codex or agy teammate asked from a dir outside a git work tree gets the note after its role (codex's developer instructions, agy's agent file), the question is logged without it, and the asker gets the way-out line on stderr, compared literally;
a claude teammate asked there, and a global codex teammate asked from a repo, get neither.
An agy run asked there that ends with agy's denied-`read_file` message (its text from 2026-12-08) prints the way-out line, then the failure in cos's words, with rc 1 and an `error` entry;
asked from a repo, agy's own words stand, cut at 300 characters, and a codex run that times out on a question quoting agy's words keeps its timeout.
A name logged for another profile that still exists is refused with nothing run, and re-pointed once that profile is gone.
A name logged under another spelling of the profile found now, through a link or, on a disk that ignores case, in another case, answers and re-points to the found path.
An ask reads, checks and writes `profile.json` while it holds a flock on the name's state folder, so one that waits on it sees the record another ask wrote meanwhile.
A profile's `account:` picks the `CLAUDE_CONFIG_DIR` the claude run gets, and the caller's `CLAUDE_CONFIG_DIR` names a third dir.
`HOME` is a temp dir that holds `~/.claude-work`, `~/.claude-Personal`, the copy `~/.claude-work.bak`, `~/.claude-ı` (dotless i, which `re.I` takes for `i`) and, on a case-sensitive disk, `~/.claude-Work`.
None keeps the caller's, `work` gives `~/.claude-work` as typed (never `~/.claude-Work`), `personal` gives `~/.claude-personal` on a case-insensitive disk, `default` drops it, and an edit to `PROFILE.md` between asks changes what the next run gets.
`work` is found in a home dir the run may search but not list, and a relative `HOME`, or one through a link then `..`, gives the harness that account's dir, absolute.
An account the machine lacks is refused before the run takes a slot, and one removed while it waits for the slot is refused once it holds it, each leaving `memory/` as it was.
An account that is no name (`work.bak`, `Work`, `../x`, one with an escape and a format character, a blank one shown as `""`) or that a codex or agy teammate names is refused as the profile is read, and one the machine lacks as the run starts.
Each runs no harness and is one stderr line naming the profile, the value (escaped) and the accounts a teammate can name, each once: `default, personal, work`, or `default, work` on a case-sensitive disk, where `personal` cannot reach `~/.claude-Personal`.
The `claude -p` run gets the profile's model and effort, the contract then the role as its system prompt, only the teammate's `.mcp.json`, its auto-memory in its run's copy of `memory/`, credentials denied, the asker's stdin and a 30-minute timeout.
Its cwd is the teammate's directory,
with its repo and that copy as `--add-dir`,
the copy its one `Edit` allow (an absolute `//` path),
`memory/` itself an `Edit` deny,
beside a teammate's own `Edit(./memory/**)` grant,
and the teammate's own `.claude/settings.json` merges into `--settings`,
its grants after cos's and its denies after the credential denies.
It returns the session, resumes a thread with `--resume` and a prompt that names its run's copy of `memory/`, answers fresh once when that fails, and waits on `run.lock`, which an older cos holds for its whole run.
A continuation runs at the harness's `thread_effort` when it has one, and at its effort without one, and the fresh answer after a failed continuation at its effort.
Every harness's answer prompt tells the run that cos stops it 29 minutes after it starts and the UTC clock time it does, which on agy is its `--print-timeout`; a tidy's prompt holds no clock.
Every harness drops the asker's agent session variables and the lead's `cos/shims` from `PATH` and keeps the rest of the environment.
A claude run whose profile names `account: work` gets `CLAUDE_CONFIG_DIR=~/.claude-work` whatever the asker's, through `ask` too, `account: default` gets none, and no account keeps the asker's.
An account whose dir holds no `.claude.json` on this machine is refused before anything runs, called through `answer` too.
The `codex exec` run gets the model and effort as TOML `-c` values, no user config, rules, apps, hooks or web search, `-C` and cwd the teammate's folder, nothing on stdin, and `resume <id>` after the options.
Its `developer_instructions` hold the contract, the role, where memory goes (its run's copy) and that copy's `MEMORY.md`, with no index when `memory/MEMORY.md` or `memory/` is a link, which the copy leaves out (on agy too).
Its shell gets `GIT_CONFIG_GLOBAL=/dev/null`, and as `TMPDIR` a `tmp/` of its run's own, empty as it starts, with `TMPPREFIX` in it, whatever the asker's `$TMPDIR` (set, unset or inside the repo).
Its fence reads `/` and `memory/`, writes only its run's copy of `memory/` (there on a new teammate's first codex or agy run, whose note then lands in a new `memory/`) and that `tmp/`, and denies the credentials as paths and as file globs under the snapshot, the repo and the teammate's folder.
It denies every other slot's run dir, one that starts after it included.
Of the home dir it reads only the snapshot, the teammate's folder, codex's install, `~/.codex/AGENTS.md` and the codex on `PATH`, each other entry denied and the dirs above them still read.
Of `~/.codex` no credential, transcript, config or file added later reads.
It denies the repo whole, a file made there during the run included, outside the home dir or under it, and entry by entry beside the snapshot in a repo that holds it, its folder still read.
It denies each git dir and object store the repo reads wherever it lies: a `--separate-git-dir` checkout's or a submodule's (inside the teammate's folder too) and each alternates store, relative, chained or quoted by git.
So a `.env` only an older commit holds stays out of reach: the snapshot's git has one commit and no `HEAD~1`, and the answer names the repo's paths.
It denies each disk under `/Volumes` but the way to what it reads, and leaves a link there to `/` out.
It is refused before codex starts for a path to deny with a control or glob character in it (a git dir or store with a newline, a worktree with a `[`), and while codex's system or managed config defines `mcp_servers`.
It parses the last agent message and the thread from `--json` with no cost, and a `turn.failed` raises at exit 0 or 1.
On a profile with `harness: codex:gpt-6.2-astra:max` and `thread_effort: high`, a new thread runs at `max`, a continuation at `high`, and the fresh answer after a failed continuation at `max`; with no `thread_effort` a continuation runs at `max`.
An agy profile whose spec names no effort gets `--effort` from its `thread_effort` on a continuation alone.
A global codex teammate is denied each other entry under `~/.config` but not its own folder.
The `agy -p` run writes the `cos-teammate` agent into its run's dir, its frontmatter then the contract, role and memory as its body, and runs it with `--sandbox` and `GIT_CONFIG_GLOBAL=/dev/null` in its environment.
Its settings allow reading the snapshot, nothing else of the repo, and reading and writing its run's copy of `memory/`, and deny MCP tools, `PROFILE.md`, that folder and the credential paths, with no deny glob, no `command(...)` allow and no `--dangerously-skip-permissions`.
It gets `--effort` only for a three-part spec, `--print-timeout` a minute or more under the run's timeout and `--conversation` for a thread.
It parses the response and conversation with no cost, and a status other than `SUCCESS` raises with an error string or object.
`git_dirs` finds each borrowed object store whole in a repo set to `core.quotePath=false`, one whose name holds a line separator (U+2028) or a quote and an accent included.
`tracked` returns each changed name as a string `os.fsencode` turns back into the bytes git stores, one that is not UTF-8 (`bad\xff.bin`) or holds a newline included: HEAD holds both, put in the index by plumbing since APFS cannot check the first out, and the work tree lacks them.
The snapshot both read is a clone of HEAD in the run's dir with the uncommitted changes to tracked files (changed, staged and deleted) and no untracked file or `.env`, made with a global `post-checkout` hook off.
Its git log is HEAD's commit alone, with no older blob, stash, tag, remote or remote URL, and it is never a worktree of the repo.
Made under a hook's `GIT_DIR` and `GIT_INDEX_FILE`, it leaves the repo's staged change and remote alone.
It holds no file taken out of the index but kept on disk and no file under a tracked dir replaced by a link to outside the repo.
It writes nothing through a link: a staged link that replaces a dir, or a dir that replaces a link HEAD has.
The prompt names it as a copy of the repo, the answer's paths are rewritten to the repo's (and its memory copy's to `memory/`), and it is removed after the run, a failed run or a timeout, and one a killed run left goes with that run's dir at the next run.
Before codex or agy starts,
one message refuses a credential in HEAD or a tracked change by its name (under `venv` too, or deleted but not committed) or by a path a home-dir deny names (`.netrc` anywhere, `.ssh/config`, a staged `.aws/credentials`),
an SSH key by its name outside `.ssh/` (`id_rsa`, `deploy/id_ed25519`, `keys/ID_ECDSA_SK`, `old/id_dsa.bak`),
a token file by its name (`.npmrc`, `ci/.pypirc`, `.git-credentials`),
a key store and a Terraform state by their suffix (`keys/release.p12`, `infra/prod.tfstate`, `infra/prod.tfstate.backup`) and `.kube/config` and `.gnupg/secring.gpg` by their path,
each a row only its own rule refuses,
in any case (`SECRETS/Prod.PEM`, `.ſsh/config`, and `.env.EXAMPLE`, which is no template).
All of a repo's `.codex/` is refused (`config.toml`, `history.jsonl`, `.env.example`) but its codex hooks, `.codex/hooks.json` and `.codex/hooks/`, which a repo may track and both harnesses then read;
a file under `hooks/` is still refused by its name or by a path from any dir down (`stop/.aws/credentials`, a nested `.codex/hooks/`).
The teammate's own folder has no hooks exception.
An untracked `.env` and a tracked `.env.example` do not count.
A credential in the teammate's folder or in its run's copy of `memory/` (taken out of `memory/` after the copy), a dir that is no git work tree's top, a repo with no commit and a HEAD that moved before the clone are refused too, and through `ask` each is one line, an `error` entry and no run.
A `.git` in the teammate's folder (its top included) or in its run's copy of `memory/`, a checkout's dir, a linked worktree's file or `.GIT`, is refused before codex or agy starts, naming the path; with it gone, the run goes on.
A dir there that cannot be listed (mode 0300) is refused too, naming it, and a `.git` file a SECRETS path also matches (`.config/.git`) is named once.
The path a secret, `.git` or unlistable-dir refusal names, when it holds a character that is not printable (a newline, an escape, a zero-width space), is printed quoted and escaped on one line, printable non-ASCII (`é`) kept.
Asks to one teammate run at once, each on its own copy of `memory/` in its slot's `runs/<i>` of its state folder, emptied when it ends.
Two runs that save notes at once keep both notes and both index lines, merged by `git merge-file --union`.
A note a run removes goes while `memory/` holds what the run was given, and stays when another run changed it meanwhile.
A killed run's dir is emptied, its notes and snapshot unsaved, by the next run to start, in its slot or another, while a dir whose slot a run holds stays.
A harness whose `cos` was killed keeps its slot and dir until it ends: the next run takes another slot, and once the harness ends, that one.
A slot whose lock cannot be opened is one stderr line, and the run goes on.
A run past `RUNS` at once waits until one of them ends.
A link or FIFO a run leaves in its copy saves nothing it points to.
Nothing is written through a link in `memory/`: a note saved at a link's path replaces the link, and one under a linked dir is one stderr line, unsaved.
A note or dir of the copy the merge cannot read (mode 000) is kept, not removed, and the closed dir is emptied with the rest.
A note `memory/` cannot read when the run ends (mode 000) is left as it is, with one stderr line.
Nothing under a `.git` in `memory/`, `.Git` included, is copied to a run, and nothing a run writes under one is saved.
A file whose name a save draws for its temp stays.
A note that replaces a dir of notes is saved, as is one renamed only in case, where the disk ignores case.
A saved note keeps its permissions (0600),
a new note takes its copy's less the umask's bits (0600 stays 0600 and 0664 saves 0644 under umask 022),
the temp file a save writes is never more open than the note it replaces,
a run's dir is its owner's alone (0700),
and a note whose name takes 255 bytes saves.
A run's start removes an older cos's `tmp/`, `snapshots/` and `agy/` in the state folder, a read-only subtree included, and a relative `COS_STATE` reaches the harness as an absolute path.
What of them it cannot remove is one stderr line, and the run goes on.
`cos teammate tidy`, from any cwd, prints `nothing to tidy` and runs nothing until a lesson waits or `MEMORY.md` passes 200 lines.
It hands the pending lessons as JSON after the tidy prompt to one run with the contract and role in the teammate's directory, and logs a `tidy` entry with its cost.
A failed run is one stderr line with the cursor kept, and the cursor moves to the count read before the run, so a lesson logged during it waits.
A tidy started during another waits and runs nothing, and a teammate that never answered here is refused.
On codex or agy a lesson whose repo tracks `cert.pem` is skipped with one stderr line, while the other lesson is tidied and the cursor passes both.
A scoped teammate's answer and tidy add its repo alone beside the run's memory copy, given an asker's dir or a lesson's `dir`.
A global teammate run with no asker reads no repo, and of `~/.config` its own folder alone.
A global teammate asked here reads the asker's worktree, its toplevel from a subdir: on claude as `--add-dir`, on codex and agy as a snapshot, its file globs denied under the snapshot and the worktree and no grant on the shared `.git`.
On codex the worktree, a file made there during the run, the main checkout, a sibling worktree and the `.git` they share are denied, outside the home dir or under it.
It reads none outside a git repo, nor when `cos teammate host` answers for it, and a lesson through the host logs no `dir`.
A lesson asked here logs the asker's worktree as `dir` (none outside a git repo) and, from a linked worktree, its main checkout as `repo`.
A bare repo's worktree logs no `repo`, with the bare repo in a plain dir, inside another work tree, at its top or named `.git`.
Its tidy reads each `dir` of its pending lessons that remains, else the lesson's `repo`, once each: on claude a `--add-dir` each with the `dir` in the prompt, on codex and agy a snapshot of each with file globs denied under each.
It reads none for lessons logged without a `dir`.
`locate` refuses a bad name, a missing description, an unknown harness kind (`antigravity` included) and a codex or agy teammate with `.mcp.json` or `.claude/settings.json` beside it (a claude one keeps them).
It refuses an `account` that is no `default` or `[a-z0-9][a-z0-9_-]*` name, and any `account` on codex or agy, and resolves a claude teammate whose account this machine does not hold.
It refuses a harness over the human's limits, naming the limits file and no `ledger ask`.
Astra at max passes the packaged caps and fails a human's `*:xhigh` file, astra at ultra and fable at xhigh fail, an agy model ID's trailing level counts, and a spec that names an effort beside that level is refused.
A `thread_effort` is read as the harness's effort (none without it), and refused as the spec refuses an effort: an unknown one, `minimal` on claude, one beside an agy model that names its level, and a blank one; one over the limits is refused as the harness's own effort is.
It resolves codex and agy teammates, a worktree to the main checkout's teammate, the nearest `teammates/<name>` at or above the repo or dir over a global one, and a nested repo to its parent dir's teammate.
`cos teammate new` from a worktree writes only `PROFILE.md` in the main checkout, its description read back as given and its harness, and accepts a codex harness.
`--global` from outside a repo writes only the global `PROFILE.md`, and without it the cwd's `teammates/`.
With no `--description` and no limits file it writes each packaged role as packaged, and a human's `*:xhigh` file refuses `reviewer` with nothing written.
The packaged `reviewer` reads as effort `max` and `thread_effort` `high`.
`--harness` replaces the role's harness line and drops its `thread_effort` line, so `reviewer` with `agy:gemini-4-neon-xhigh` is written, and `--description` writes the template as before.
Each refusal is one stderr line with nothing written: a bad or taken name, an empty, multi-line or padded description, a bad harness, one over the limits or of an unknown kind, and bad usage exits 2.
A global profile is global under any spelling of its path (a link, or another case on a disk that ignores case), and a `teammates/` elsewhere serves its dir.
`cos teammates` lists what `ask` reaches from each cwd: nested repos at any depth and an outside worktree, but not a sibling, a prefix sibling or a dir above.
After the teammates a cwd reaches it prints how to ask one, follow up and correct it, word for word, and nothing with none in reach or with `--all`.
It lists them nearest first, a name once, the global ones last, with `--json`, the scope line and `--all` from anywhere, and exits 1 on an unreadable profile and 2 on bad usage.
It prints `lives on: <machine>` and `account: <name>` only for a teammate whose profile names them, and `--json` gives each its `machine` and `account`, null when unnamed.
`--report` gives the window's counts, cost with tidy runs, median turnaround, memory lines and counts per `role` version.
A log line cut short in the middle or at the end, or one that holds no object (`null`, `[]`) or bytes that are not UTF-8, is skipped by `--thread`, `tidy` and `--report` alike.
The thread resumes, the tidy cursor counts whole lessons only, and the report prints the same rows with rc 0, those lines counted in its `skipped` field.
The reader splits on LF alone, so a CR inside a record is whitespace, and counts a UTF-16 line, one nested past the decoder's depth and a non-UTF-8 line as skipped, but not a blank one.
Each lesson takes the role of its thread's latest answer before it, even one before the window and not a later resumed answer's, and never shows its `dir`.
It covers a teammate with no log, all entries without `--since`, and bad usage (exit 2).
An ask logs a claude reply's token `usage` (`input`, `cache_creation`, `cache_read`, `output`) and no `usage` for a reply that holds no integer count (none, `{}`, only other keys, a string);
a run that hits the answer timeout logs `outcome` `error` with `timed_out: true`, and a run that fails fast logs no `timed_out`.
