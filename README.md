# cos

The chief of staff's tools, as one installed package with two commands, `cos` and `ledger`.
A chief (`cos chief`, also used by `ses cos` in `~/.utils`) drives leads,
each a Claude Code or Codex session in its own worktree with one PR,
and keeps their state in a [ledger](#ledger) usually under `${COS_STATE:-${XDG_STATE_HOME:-~/.local/state}/cos}/cos-<repo dir>` (`LEDGER_DIR` when set; see [Two chiefs for one repo](#two-chiefs-for-one-repo)).
Chiefs and leads run a versioned, checksummed release of it, not a live dotfiles checkout.

![How work reaches a merge in cos: you prompt the chief, it starts one lead per PR, cos serve's wakes loop wakes the lead its PR needs, leads report through the ledger, and only your approval merges](docs/system.png)

## Install

cos is a public repo, and the install line below downloads its installer with `gh`.
With [uv](https://docs.astral.sh/uv/) and a `gh` logged in to an account that can read 0xjgv/cos, install the latest release:

```sh
gh release download -R 0xjgv/cos -p install.sh -O - | sh
```

When that account is not `gh`'s active one, the download fails with `release not found`.
Export its token first, so the one-liner's own download uses it:

```sh
export GH_TOKEN=$(gh auth token -u 0xjgv)
gh release download -R 0xjgv/cos -p install.sh -O - | sh
```

The installer, and so `cos update`, needs no export: with no `GH_TOKEN` or `GITHUB_TOKEN` set, it asks `gh auth token --user 0xjgv` for the token.
The installer fetches `checksums.txt` and `cos-<version>-py3-none-any.whl` with anonymous `curl`,
then with `gh release download`,
checks the wheel's SHA-256,
keeps it under `~/.local/share/cos/releases` (`COS_HOME`) and installs it with `uv tool install` into `uv tool dir --bin` (`COS_BIN_DIR`),
usually `~/.local/bin`.
uv fetches a Python 3.11 or later when none is installed; the wheel has no dependency.

Pin a release with `COS_VERSION`:

```sh
gh release download -R 0xjgv/cos -p install.sh -O - | COS_VERSION=v0.4.0 sh
```

Once installed, `cos update` runs the installer bundled with the installed version for the latest release, and `cos update vX.Y.Z` installs that release.
When a release download finds `cos` and `ledger` already at that version and no standalone `ledger` tool left, either relinks the skills, prints `<bin dir>/cos is already up to date: <version>` and runs the two steps below, so running it again finishes an update that was cut short.
`cos update main` installs the head of main, released or not, from any directory.
It clones `https://github.com/0xjgv/cos` (`COS_SOURCE`) into a temp folder that it removes, then builds and installs the clone as `make install` does (below), without `make test`; it needs `git`, `uv` and `python3`, and no GitHub login.
When the installed `cos` and `ledger` are already that build and no standalone `ledger` tool is left, it builds and installs nothing, says so, relinks the skills and runs the two steps below.
It ends with the installed `cos version` line and the steps left to you, which it never takes itself: for each ledger whose chief runs and whose asker does not, the line that starts the asker in a Rex pane, and `cos restart-me` in each running session.
A step that fails exits 1 with `cos update: <clone|build|install|refresh>: <cause>`.
A failed clone or build leaves the installed cos as it was, and after a failed refresh the new one is installed; run it again.
On a new macOS machine, run `cos install-launchd` once, and add the Claude Code hook block ([Leads](#leads)) to each Claude Code config by hand: the installer writes neither.
Every install then runs `cos install-launchd --refresh`: it removes launchd jobs that run this cos but that it no longer ships (the distill,
durable,
teammate host,
heartbeat and doctor jobs,
and `com.0xjgv.restate-server` whatever it runs,
its state dir left in place,
once `wakes.db` holds its import (below);
a LaunchDaemon only once an admin runs the commands it prints),
and,
when a job here runs this cos,
installs this machine's jobs with their own `PATH` and `REX_SERVER` (a LaunchDaemon's `cos serve` also keeps its `SSH_AUTH_SOCK`, or its lack of one, and never takes this shell's, which may be a Rex pane's own;
a plain `cos install-launchd` takes this shell's when it has one, else keeps the installed job's).
A job loaded with the same file keeps running, and a job disabled in launchd stays off;
an enabled `com.0xjgv.cos` whose file is unchanged is restarted when its `cos serve` runs another build than this one (`serve.lock` names the one it runs; a build from a checkout with uncommitted changes always restarts),
so `cos serve` runs the new code: `launchctl kickstart -k` for a LaunchAgent,
a SIGTERM to its pid for a LaunchDaemon (it runs as you, so no `sudo`; launchd's `KeepAlive` starts it again).
A LaunchDaemon whose file changed waits for the admin's commands, which restart `cos serve`.
Until they run, the old `cos serve` keeps the old code.
A job launchd will not let go keeps its file, is named on stderr with the cause, and makes the refresh exit 1; run it again.
On a machine where no job runs this cos, a refresh does nothing.
Last, an install whose refresh worked runs `cos leftovers`, which lists what older versions left here and writes nothing.
`cos leftovers --remove` deletes the rows it marks `remove`: files no cos code uses now, under names only cos gives, that hold what cos wrote there (the doctor's, the old revive's and the heartbeat's state, the wheels of earlier versions), and dead skill links into a cos install.
A file it cannot prove cos's is named `kept` with the reason, and so is each record no rerun can make again (old logs, `distill/`, `improve/`, Restate's data), which is yours to delete.
A file it cannot read or delete is named on stderr with the cause, and it exits 1.
Its last line counts what cos keeps on purpose: verify records, ledgers, and the worktrees and branches of closed tasks.
A running `cos queue --serve` or `cos queue --next` keeps the code it started with, and the refresh leaves it running.
After an update, stop each one and start it again.
Each machine updates on its own, since no wake crosses machines.
An install into other directories (`COS_BIN_DIR`, `UV_TOOL_DIR`, `COS_HOME`) needs the same variables on `cos update`.
Uninstalling leaves the launchd jobs,
the hook block and the skill links: first run `launchctl bootout gui/$(id -u)/com.0xjgv.cos`,
and the same for `com.0xjgv.cos-doctor` where an older install left it,
and delete their files in `~/Library/LaunchAgents` (for a LaunchDaemon an admin runs `sudo launchctl bootout system/<label>` and removes `/Library/LaunchDaemons/<label>.plist`),
the `cos claim-hook` entries in each Claude Code config's `settings.json`,
and each `skills/teammates` and `skills/handoff` link there and in `~/.agents` that points into the cos install.
Then run `uv tool uninstall cos`; `rm -rf ~/.local/share/cos` (or your `COS_HOME`) drops every wheel an install downloaded.
Releases are not signed: the checksums come from the same release as the wheel.

`cos serve` runs its parts in threads: `cos teammate host`, and `cos wakes` (the wakes loop, [Leads](#leads)), `cos restart-stale --auto`, `cos watchdog --auto` and `cos promises --auto` each minute; `--host-only`, which an older `com.0xjgv.cos` passes, changes nothing.
A minute loop starts each pass a minute after the last one started, or as soon as it ends when it ran longer.
It exits 1 when any part stops, so launchd starts it again; launchd leaves one that hangs alone.
`cos serve` logs to `~/.local/state/cos/cos-launchd.log`.
cos runs `reason-network` from `REASON_NETWORK`, default `~/.reason/bin/reason-network`, but `cos start`'s lookup of the lead's parent uses the default path.

Build and install from this checkout:

```sh
make test      # every test
make package   # dist/: cos-<version>-py3-none-any.whl, install.sh, checksums.txt
make install   # scripts/restate_cutover.py, then installs dist/ with `uv tool install --force` into `uv tool dir --bin`
```

On the machine that ran restate-server, the first install of this build is `make install` from a clean clone of it, into an absent `wakes.db`: the one supported path.
Before the installer,
it runs `scripts/restate_cutover.py`,
which reads restate-server's admin API (`COS_RESTATE_ADMIN`, default `http://127.0.0.1:19070`) once and writes into this machine's `wakes.db`,
in one transaction,
each PR not ended that has an entry of this machine (one whose Reason person is `machine.json`'s),
with those entries,
its last read,
acks,
decisions and the wakes it delivered or missed,
each PR that ended under a week ago with an entry of this machine,
with its end,
its decisions and acks,
and its end notice again,
at the first pass,
for each session whose close its Owner left unfinished,
whatever that session did since (Restate kept no notice's outcome, which a close needs),
at the told time its Owner knew that close by,
so deliver gives again a result it kept for that close,
and each branch's entries of this machine.
The first pass reads a PR only while Restate's poller still read it, so one Restate stopped reading at its end stays unread until a push or `cos watch`.
It writes nothing over a PR or branch a hook or this loop already wrote into `wakes.db`, as they can once `cos update` installed this build: that doc stays as it is, and the cutover names its key on a line.
Each import ends with a line naming the supported path.
Restate's entries, history, wake and end state for that key are lost, and its sessions come back by their next push, `cos watch` or `cos watchdog --auto`.
A wake pending at the cutover is offered again at the first pass or gets its ack timer armed an ack delay on, so no wake is left that no timer ends, and one it drops (its key no longer the PR's wake) leaves the PR's delivered wakes, so a read offers it again;
each PR it leaves for want of an entry of this machine is named on a line.
It ends with a `("Cutover", "restate")` row holding the counts it prints, and with that row there a rerun reads and writes nothing.
With no admin answering, it exits 0 only where Restate never ran (`launchctl` says it has no `com.0xjgv.restate-server` job, and no data dir) or the import is already there;
else it exits 1, `launchctl` saying neither loaded nor absent included, as it does when `machine.json` names no Reason person, and `make install` stops before the installer retires restate-server.
The installer's `cos install-launchd --refresh` then retires `com.0xjgv.restate-server` and leaves its data dir in place.
On a machine with no screen login, where restate-server is a LaunchDaemon, the refresh cannot retire it: it prints the line an admin runs for it, `sudo launchctl bootout system/com.0xjgv.restate-server && sudo rm <its plist>`, or the `sudo rm` alone when launchd says it has no such job.
`cos update` to a release on that machine installs the new cos,
but its refresh leaves a loaded restate-server job in place while `wakes.db` holds no `("Cutover", "restate")` row (or while `launchctl` cannot say whether it runs, or its bootout leaves it loaded, each named): it refreshes the other jobs and exits 1 (`cos update` then exits 3) naming the fix,
`python3 scripts/restate_cutover.py` from a checkout,
then `cos install-launchd --refresh`.
Another machine gets no wakes until it installs this build; each of its sessions then comes back on its PRs by its next push, `cos watch` or `cos watchdog --auto`.

`scripts/package.sh` stamps the wheel with the latest tag and the commit it builds from (`git describe --always --dirty --exclude '*'`), so `cos version` prints `0.9.0 (d2dbe0d)`, or `0.9.0 (d2dbe0d-dirty)` from a checkout with uncommitted changes to tracked files; `cos --version` prints the same.
The commit tells apart the builds between two tags, which all report one version, though two dirty builds of one commit print the same.

One install gives two commands from one wheel, `cos` and `ledger`, at one version.
It also uninstalls a standalone `ledger` uv tool if one is left: that tool's record still claims the `ledger` command, so uninstalling it later would delete cos's `ledger`.
It links each skill it ships, a folder of `cos/skills/` holding `SKILL.md` (`teammates`, `handoff`), into `skills/<name>` of each Claude Code config cos launches from, an up-to-date rerun included.
Those are `${CLAUDE_CONFIG_DIR:-~/.claude}`, `~/.claude`, `$COS_LEAD_CONFIG` when set, and each account, a `~/.claude-<name>` holding `.claude.json`, so sessions and leads on any account can load them.
It links them into `~/.agents/skills/<name>` too, the user-global skills dir Codex and agy read.
It renews a link into a cos install or a dangling one, leaves your own directory or link there alone, and only warns when it cannot link.

`make install` honours `UV_TOOL_DIR`, `UV_TOOL_BIN_DIR` (`COS_BIN_DIR` wins over it), `COS_HOME`, `CLAUDE_CONFIG_DIR`, `COS_LEAD_CONFIG` and `HOME`, so a trial install can go to a throwaway directory once `COS_BIN_DIR` and `COS_LEAD_CONFIG` are blank or point there too.
It points the installer's `COS_DOWNLOAD_BASE` (the release base URL, or a directory holding the assets) at `dist/`, and a directory is always installed, since a rebuilt wheel may keep its version.
The wheel's version is the latest `v*` tag reachable from HEAD (`make release` tags the next one; there is no version commit): `cos start` records it on every task.

## Commands

`cos help <command>` prints each command's usage and every detail; the table says what each does.
For each command `cos help` lists, `cos <command> -h` or `cos <command> --help`, the flag alone, prints the same and runs nothing; `cos ledger -h` and `--help` are ledger's own.

| Command | What it does |
|---|---|
| `cos chief` | Opens a chief of staff session on this repo's ledger |
| `cos memory migrate`, `cos memory sync` | Folds each Claude Code account's memory of this repo into the chiefs' shared folder, or syncs it with the human's other machines |
| `cos watch <PR url> [--take]` | Has the wakes loop wake this session when its PR needs work |
| `cos unwatch <PR url>` | Declines the PR's wakes for this session |
| `cos ack [--ask] <PR url> <reason>` | Answers this session's wake with no push |
| `cos set <scope> <key> [<value>] [--for <duration>]` | Sets a rule for the wakes of one PR, a repo, an owner or every PR: a `note` they carry, `kinds` that wake nobody, a `pause`, or `bots`, logins that count as review bots ([Rules](#rules-on-the-fly)) |
| `cos rules [<PR url>]` | The rules `cos set` wrote, or those that hold for a PR |
| `cos flag <ledger\|repo> "<issue>"` | Files a defect in another repo's chief's inbox and rings that chief |
| `cos handoff <brief> \| --where <name>` | Hands a thread's brief to its repo's chief as a request and rings that chief ([Hand-offs](#leads)) |
| `cos tell "<message>"` | Sends a lead's message to its ledger's inbox and live chief |
| `cos claim-hook` | The hooks' command: subscribes a session to each branch it pushes, and refuses merges and deploys |
| `cos board [--live] [--all] [--delta]` | The board: each PR as the wakes loop last read it, each lead's pane, the open requests; with `--delta`, only what changed since this conversation's last `--delta` read |
| `cos report [--since <days> \| --all]` | [Sweep all local ledgers](#learn-across-repositories) or read one ledger. Merged tasks, launch details, reviewer asks, weighted tokens, findings left open or sent back, repairs, and post-merge outcomes. [Find recurring mistakes](#find-recurring-mistakes) and [compare two builds](#compare-two-builds) on a mistake you tried to prevent. |
| `cos directory [target]` | Finds the owner and assignment history of a task, PR or lead |
| `cos queue [--json\|--next\|--serve [--port N]]` | Everything that needs you across every ledger, ranked: a list, one item at a time, or a page |
| `cos decide <id> approve\|reject\|note [--reason <text>]` | Records your decision on a queue item and acts on it (a ready PR's approve merges, then records) |
| `cos merge <PR url>` | The chief's own merge of a ready PR, outside the repos you keep for yourself ([Who merges](#who-merges)) |
| `cos asker` | The session that puts your decisions to you, on your phone too ([below](#the-asker)) |
| `cos watches [--json\|--serve [--port N]]` | Every PR cos watches, its owner and its wakes |
| `cos pr <lead\|number\|PR url>` | One PR's live state from one GraphQL call and its acks in `wakes.db` |
| `cos start <lead> …` | Starts a lead: task, worktree, terms and launch in one rerunnable step |
| `cos close <task>` | Closes a lead whose PR merged or closed |
| `cos revive [--all] [--dry-run]` | Reopens the leads a Rex kill or restart halted |
| `cos restart-stale [--dry-run] [--name <worker>] \| --auto` | Moves idle agent sessions onto the installed Claude Code |
| `cos restart-me [--force] ["<note>"] \| --fresh "<handoff>"` | Has your own Claude Code session restarted in place, then continues from the note; `--fresh` starts a chief on a new conversation with the handoff |
| `cos watchdog [--auto]` | Keeps each PR task's lead on its PR's wakes, and brings the chief a PR wake no session takes or a message whose ring missed it |
| `cos promises [--auto]` | Fires each held promise and blocked `wait_for` whose trigger holds, once, to its chief |
| `cos verify [<task>]` | Runs a lead's check on its HEAD merged onto the default branch's tip, in a clean worktree, and records the verdict |
| `cos evidence <task>` | Checks a lead's evidence file against its PR head |
| `cos audit <task\|transcript.jsonl> <skill>...` | Which of the named skills a lead ran, from its transcripts here |
| `cos profile [--harness <spec>]` | Opens an interactive session as the poteto lead, here |
| `cos teammate new\|ask\|tidy\|host` | Creates a teammate, asks it one question now, tidies its memory, or answers other machines' questions ([Teammates](#teammates)) |
| `cos teammates [--json\|--all\|--report]` | The teammates you can ask from here, or each one's numbers |
| `cos machine [--write …]` | Prints or records this machine's name, Rex address, notify person and switches |
| `cos prompt <cos\|brief\|lead\|lead-codemode> [--chief ADDR]` | Prints a packaged prompt; `--chief` fills in a lead's parent |
| `cos terms lead … \| --hook` | Prints a lead's terms; as a hook, points a session at its changed terms |
| `cos install-launchd [--refresh]` | Installs the launchd job that runs `cos serve` |
| `cos update [vX.Y.Z\|main]` | Installs the latest release, that one, or the head of main ([Install](#install)) |
| `cos leftovers [--remove]` | Lists what older cos versions left on this machine, and with `--remove` deletes what is provably cos's ([Install](#install)) |
| `cos serve [--host-only]` | The one long-running cos process, which launchd keeps alive |
| `cos wakes` | Runs one pass of the loop that wakes sessions for their PRs, as `cos serve` does each minute |
| `cos ledger <verb>` | Runs [ledger](#ledger), the same as `ledger <verb>` |
| `cos help [<command>\|env]` | The commands by stage of work, one command's usage and details, or the environment |
| `cos version` | Prints the version and the commit the install was built from |

launchd keeps `cos serve` running whether or not a chief is live;
its parts that act on a lead are `cos watchdog --auto`,
which subscribes a PR task's lead to its PR,
`cos restart-stale --auto`,
which restarts an idle lead onto the installed Claude Code,
the wakes loop,
which delivers a WAKE to a lead or resumes a gone one with it,
and the close of a lead whose PR ended ([Leads](#leads)).
Leads ring their parent over Reason; it reads `ledger inbox` on each wake and runs no wait of its own.
When a parent exits, its leads' panes, worktrees and ledger entries stay.
`cos queue` lists as stalled a ledger task's open PR at a head no one decided that is neither ready nor flagged and has had no GitHub activity for `COS_STALLED_MIN` minutes (120),
at once one whose lead is woken for no more bot review ([Bot rounds](#bot-rounds)),
and at once a ready PR of a task with a `check`,
a brief,
`needs_review` or `done_items` whose head `cos evidence` refuses ([Local check and Queue gate](#leads)),
but one whose base moved over its files,
which the pass reads not ready and sends back to its lead.
Closing a whole Rex session closes the worker panes it contains.

### Harnesses

A chief runs on Claude Code, and a lead on Claude Code or Codex, under one contract: the same terms, the same hooks and the same guard.
`cos/bin/identities.py`'s `HARNESSES` holds one record per harness cos's hooks read,
agy's included (its conversation variable, its command, whether cos names a new conversation at launch and its clean-exit rule),
and `tests/test_harness_contract.py` runs the hooks' contract over it against the hook payloads each harness really sent (`tests/fixtures/hooks/<kind>/`),
and the chief's launch against a stub `claude`.

| | Claude Code | Codex | agy |
|---|---|---|---|
| Clean exit (`cos revive`, wake hand-off) | `SessionEnd` with any reason but `other` | any `SessionEnd`: Codex fires it (reason `other`) on `/quit` and Ctrl-C, never on SIGTERM, SIGHUP or a closed pane | none |
| Transcript | `~/.claude/projects/<project>/<id>.jsonl` | `~/.codex/sessions/<y>/<m>/<d>/rollout-<time>-<id>.jsonl` | `~/.gemini/antigravity-cli/brain/<id>/.system_generated/logs/transcript_full.jsonl` |

`cos chief` runs `claude` on `claude-opus-5-6`,
the model `opus` names in a harness spec,
at `--effort medium` with the `Concise` output style and the advisor off,
`--name cos-<repo dir>`,
the terms in `--append-system-prompt`,
`--dangerously-skip-permissions`,
a `--session-id` it names at launch,
the repo's shared memory folder as its `autoMemoryDirectory`,
cos's hook on each event it reads (`SessionStart`, `PreToolUse` and `PostToolUse` on Bash, `SessionEnd` and `PreCompact`),
and a `Stop` hook that runs `cos memory sync --if-changed` in the repo,
in `--settings` (run twice where the user's settings run them too, which the hook takes).
`cos chief <claude args>` passes the arguments before a `--` you give after cos's default model, effort and name and before its `--settings`, terms and other options; the `--` and what follows it come after cos's options, followed only by a restart's prompt, since claude reads no option after it.
A reopen that names the recorded chief's conversation (plain `cos chief`, `cos chief --resume <its id>`, `cos restart-stale`'s line, or another process of the live chief) launches with the `--model` and `--effort` `chief.json` recorded, after cos's, so a recorded one beats the default;
a `--model` or `--effort` the caller gives replaces the recorded one, and a reopen of an exited chief records it;
`--continue`, the picker, `--fresh` and `--session-id` keep none.
Every launch argument is per session: a chief writes nothing under `~/.claude`.
`cos chief --harness` is refused, whatever its value; a `chief.json` that an earlier cos's Codex or agy chief wrote (`harness: codex` or `agy`) is never resumed, and its ledger stays that chief's ([Two chiefs for one repo](#two-chiefs-for-one-repo)).
`cos decide` hands the answer to a task-less ask to the ledger's live chief: its conversation comes from its session registry, or, for such a Codex or agy chief, from `chief.json`, which names none (`conv: null`) until that chief's first prompt;
until then `cos decide` leaves the answer in the chief's inbox, where a later run delivers it, never to the conversation before it (`previous`).
The chief gets `cos/agents/cos.md`, and a lead `cos/agents/lead.md`, after its harness's preface, `cos/agents/harness/<kind>.md`: the terms name capabilities (run in the background, a fresh-context subagent, your conversation, your agent config) and the preface names the harness's tool for each.
A launch drops every conversation id it inherited, so the session's own is the one its tool shells see.
The hooks cos passes run `cos claim-hook --harness <kind> || true`, `<kind>` being `claude-code`, `codex` or `antigravity`.
cos sets `COS_ROLE` (`chief`, `lead`, `profile` or `asker`) and `COS_PROFILE` (`lead` for a lead and a `cos profile` session, unset for the chief) for each session it launches, for a statusline or hook to read.
Every chief of a repo shares one memory folder, `<state root>/memory/<owner>-<repo>` (from its origin remote, else `cos-<main checkout dir>`), on any account and from any worktree; a lead reads it at the end of its terms and writes none, sending a lesson as a `lesson:` line its chief promotes.
`cos memory migrate [--config <dir>]...`, run once in the repo by hand, copies each account's Claude Code memory of the repo into that folder, renames each copied dir `memory.pre-cos` (numbered when taken) and links its path to the folder;
a file that differs from one there is kept beside it under a name of its own, `MEMORY.md` gains the lines it lacks, and a second run prints `nothing to migrate`.

The folder syncs between the human's machines through a git remote, a private repo per folder that the human makes; cos never makes one.
`cos memory sync --remote <url>`, run once per machine in the repo (it needs git 2.38 or later, for `git merge-tree --write-tree`), makes the folder a git repo whose `origin` is `<url>` and joins its notes to the remote's, histories unrelated or not; then `cos memory sync` alone syncs it.
A sync, under the lock `cos memory migrate` takes, commits the folder's changes, fetches, and pushes, fast-forwards or merges on branch `main`, the wait for the lock and its git calls bounded together at 15 s;
a merge is made outside the folder and pushed before the folder changes, so a failure leaves the files as they were (a local commit may stay), and it exits 1 with git's cause.
git merges a file one side changed;
a file both sides changed keeps this machine's version under its name and the other's beside it as `<stem>.<their machine><ext>` (`memory.place`'s rule, the machine the name of the remote commit's author, reduced to letters, digits, `_` and `-`), said on stdout;
a file one side edited and the other deleted stays.
`MEMORY.md` merges by line, and a line lives as long as its file: this machine's lines stay where they were, bytes and copies, less those whose file the merge removed and those the other side removed while another line indexes their file;
then come the other side's new lines once, then, for each file no line indexes, the other side's line for it;
sync rewrites no line of either side.
A copy no line indexes gets one line cos writes, `- [<copy>](<<copy>>) — <their machine>'s version of <name>, kept beside it by cos memory sync`, and the other side's lines for that file are not added, so its own description of its version is not carried over;
a copy that reuses a file already holding those bytes keeps the line it had.
A folder syncs regular files alone: when this machine's commit or the remote's holds a link or a nested repo, `MEMORY.md` included, a sync exits 1 naming it before it pushes or merges, and the folder syncs once it is gone.
Its local git calls read the folder's own `.git` and nothing of the human's setup: no system or global config, no `~/.config/git/ignore` or `attributes`, no system attributes and no git variable, so signing, an ignore rule or a missing `user.name` cannot touch them;
`fetch` and `push` keep the human's config and environment, less the variables that point git at another repo, for their credentials and transport rules, with hooks off and no prompt.
Each sync adds cos's lines to the folder's `.git/info/exclude` and `attributes` when they are missing, keeping what is there.
`cos chief` syncs before Claude Code reads the folder and starts anyway, with a warning, when the sync fails or runs past 15 s; its `Stop` hook, `cos memory sync --if-changed`, pushes each turn's writes, and makes no network call when nothing is left to commit or push.
`cos memory migrate` syncs at its end and, since its own work is done, warns with the cause and exits 0 when that fails.
A folder with no `.git` or no `origin` does not sync: chief and migrate run no git that writes there and print nothing more.
On `SessionStart`, a Claude Code chief or lead also runs `cos terms --hook || true` (see Terms reload), and the chief and supported leads run `ledger _hook session-start --channel-only || true` for channel context.
A bare `cos claim-hook`, as the user's Claude Code settings have it, reads a Claude Code payload, or an agy one by its `conversationId`.
A Claude Code chief's `PreCompact` hook prints the instructions for its compaction summary, which Claude Code takes from the stdout of a `PreCompact` hook that exits 0 (up to 10,000 characters).
They keep the summary to pointers: each open ask for the human, the action in flight, every task, request, PR, branch and SHA it names with a few words on its state, and each correction the human gave, in their words.
They drop briefs, the terms, memory notes, board and inbox listings, file contents and the output of any command the chief can run again, and end by naming plain `cos board` and `ledger inbox`.
In any other session, a lead's included, and on any harness but Claude Code, it prints nothing.
Codex runs a hook with `zsh -c`, which reads `~/.zshenv` first, so a `PATH` set there could pick another `cos`: a Codex lead's hook names the `PATH` `cos start` gives the lead.
Claude Code and agy run a hook with `sh -c`, which reads no startup file (measured with a decoy `cos` first on a scratch `ZDOTDIR`'s `PATH`).
The `|| true` makes the guard fail open: a `cos` too old for `--harness` exits 2, which Claude Code and Codex read as a refusal of every shell command (a live Codex worker showed it).

The guard is cos's, on every harness: `cos claim-hook` on `PreToolUse` denies `gh pr merge`, a `gh api` merge and the production deploys with "the human merges: cos queue" and the inert commands that may name one, in that harness's reply shape.
To a chief (`COS_ROLE=chief`) the reason adds that it merges with `cos merge <PR url>`, when you say so ([Who merges](#who-merges)).
It denies a pattern kill too (`pkill`, `killall`, a `kill` in a command that runs `pgrep`, `pidof` or `ps`, or a `kill` of pid `-1` or `0`), with the stop to use instead, since every agent session's command line carries cos's terms and so matches one.
A Claude Code chief therefore holds no merge for your approval in its pane: approve it in `cos queue`, merge on GitHub or, outside the repos you keep, tell the chief to merge it.
Codex does not support a hook's `ask` (it runs the command), and agy under `--dangerously-skip-permissions` runs it too, so the guard denies everywhere.
`cos start` gives a Claude Code lead the guard in its `rex-agents launch --settings` (and warns that the lead runs unguarded when rex-agents has no `--settings`),
beside the hooks of the user's own settings,
and a Codex lead every hook through `rex-agents launch --config` (rex-agents#13),
its `--env` reaching the lead's tool shells as `shell_environment_policy.set`;
`cos start` refuses a Codex lead when `rex-agents launch --help` lists no `--config`.
A Code Mode lead (`--code-mode`) runs its shell inside the `REPL` tool, which the guard does not read, so only its terms keep it from merging too.
The guard refuses a command whose text names a merge or a deploy script in run position, unless each command it runs is inert.
A merge is `gh pr merge` (`gh`'s or `pr`'s flags before `merge` too, and with `--auto`),
a `gh api` PUT to `pulls/<n>/merge` or `merge-async` (`<n>` a number or a variable),
a `gh api` call of `repos/<owner>/<repo>/merges` (it merges one branch into another),
or a `mergePullRequest`,
`enablePullRequestAutoMerge` or `enqueuePullRequest` mutation.
A deploy script is in run position at a command's start, run by itself or by `python` or `uv run`.
The guard also reads the words of each command that holds a deploy script's name, past its `NAME=value` assignments and the wrappers it knows with their options, so `AWS_PROFILE=prod python3 deploy_web.py`, `nohup python3 deploy_web.py` and `sudo -u root python3 deploy_web.py` are refused too.
The guard reads the text as written and again without the quoting of each word of one piece,
so `gh pr 'merge'`,
`gh pr mer\ge` and `gh api -X "PUT"` are refused as the plain commands are,
while a quoted text of several words stays one argument (`gh issue create --title 'the pr' --body 'merge it'` runs).
A command that names nothing costs time linear in its length: the guard looks for `pr` within 300 characters of `gh`, and for a deploy command's start in the 300 characters before the script's name.
A command that names a merge, holds a deploy script's name or holds `kill` is then read word by word with Python's `shlex`, whose cost grows with the square of a single word's length (0.15 s for a word of 100 KB, 5.5 s for one of 800 KB, python 3.9.6).
The inert commands are `grep`, `egrep`, `fgrep`, `rg` (without `--pre` or `--hostname-bin`), `ledger`, `cat`, `echo`, `head`, `tail`, `wc`, `date`, `true`, `:`, `cd`, `ls` and `git commit`, `log`, `show`, `diff`, `status`, `add` and `blame`.
A `git` one may follow `--no-pager` or `-P`, and `git commit` and `git add` count only without `--edit`, `--patch` or `--interactive`, which open an editor or a prompt.
Each counts only with no variable assignment or wrapper (`env`, `sudo`, `xargs`) before it, though a shell keyword (`if`, `then`, `do`) may come first and a lone `fi`, `done`, `esac` or `}` counts as inert, and a command substitution's commands count too.
So a `git commit -m`, a `grep`, a `ledger say` or a quoted heredoc written by `cat` that only names a merge runs, while `gh pr comment --body '...'` that names one is refused, as is `bash test.sh && git commit -m '...'`: run the two apart.
It refuses a command that names a merge and that it cannot read, one nested too deep say.
The guard is a filter over one Bash command's text that stops a mistake, not a boundary: an agent's `gh` and `git` carry your own token, and nothing on GitHub stops a session that sets out to merge.
It does not follow a file such a command writes (a script, a git hook or config), which a later command that names nothing can run.
It does not read a tool that is not the shell: an MCP server's merge tool, or a Code Mode `REPL`.
It does not see a name the text does not hold: a variable (`m=merge; gh pr $m`), a `gh` alias, an escape in bash's `$'...'` (`$'\x6derge'`), or words `xargs` puts together.
It reads quoting as Python's `shlex` does, so bash's `$'...'` can also hide a command from it (`$'\''` closes no quote there).
It names no merge in a REST call `curl` makes (a mutation's name counts in any command), a push or a ref update to the default branch, or a workflow run.
A `python` flag that takes a value (`python3 -X dev deploy_web.py`) or `python3 -m` hides a deploy, and so do assignments or a wrapper in a command handed to another program as text (`watch -n 5 'A=1 python3 deploy_web.py'`, `ssh host nohup python3 deploy_web.py`).
A raw merge needs the human,
and the guard never blocks the human's path: it is a hook inside agent sessions,
so `gh pr merge`,
the GitHub page,
`cos decide` and `cos queue --next` run from the human's own shell pass through no hook,
and inside an agent `cos decide` and `cos queue --next` refuse by themselves (`review_queue.py`'s `agent()`, which runs `cos/bin/human.py`'s check) while the guard lets their command line run.

### The asker

Your decisions come to you in Claude Code's own question dialog (`AskUserQuestion`), on your phone too, and the chief never waits on them.
In Rex, `cos chief` opens `cos asker` on the chief's right, a third of the tab, labelled `cos-asker:<ledger>` and unfocused; outside Rex, run `LEDGER_DIR=<ledger> cos asker` in a terminal of your own.
The asker is a Claude Code session of its own, on Haiku with Remote Control on and named `<ledger> decisions`, so each dialog it opens shows in its pane and in the Claude app on your phone, and you answer it in either.
Each of its model calls carries only what its loop uses: its own prompt in place of Claude Code's (`--system-prompt`), and the tools Bash and AskUserQuestion (`--tools`).
It loads no MCP server (`--strict-mcp-config`), no user, project or local settings file and so none of their plugins (`--setting-sources ""`), no auto-memory, and not the built-in easel plugin's chart tool.
Its `--settings` hold cos's hooks, skip the bypass-permissions prompt, keep the phone's push notifications on and the advisor tool off.
They also set `disableAgentView`, so ← at its prompt and `/background` cannot move it to the background: Claude Code 2.1.337 would fork it into a background copy under a new conversation, which is not the process `asker.json` records, so the hook would refuse its every dialog.
It runs in the chief's directory, which Claude Code already trusts (in a folder it does not, Claude Code stops at "Is this a project you trust?"), on the chief's account (`CLAUDE_CONFIG_DIR` unset for the default account), with the ledger's `LEDGER_DIR`, `LEDGER_AS=driver` and `COS_ROLE=asker`.
`<ledger>/asker.json` records its process (pid and start time),
conversation,
Rex pane,
directory and `CLAUDE_CONFIG_DIR` (null for the default account): a second `cos asker` is refused while that process runs,
saying where it runs,
and `cos chief` then opens no pane when that asker runs on the chief's account or on one `asker.json` does not record.
When it runs on another account, `cos chief` stops it (SIGTERM to its recorded processes, SIGKILL to any still running 10 seconds later, each only while `ps` shows it with its recorded start time, then closes its recorded Rex pane), opens a new one on the chief's account and says so in one line;
while its hook may be recording an answer (a merge's record, or a question state it cannot read) it stays where it is,
and `cos chief` prints the line that moves it once that is done,
and an asker that outlives SIGKILL,
or a new one started meanwhile that still runs or that `ps` cannot read,
costs the same warning as a pane Rex cannot open;
a question the stopped asker was showing is asked again, since what an asker has asked is kept per conversation.
`cos asker` refuses to start when `ps` cannot read its own start time, since a record without one matches no process.
When `claude` fails to start, `cos asker` puts back the record it replaced.
A Rex that cannot open the pane costs the chief a warning naming the line that starts it on the chief's account, never the chief.
Once its process is gone, a pane you closed included, nothing reopens the asker while the chief runs: `cos chief` opens it only when it starts a chief.
Start it by hand as `cos chief` would, in a Rex pane beside the chief: `cd <chief.json's cwd> && env CLAUDE_CONFIG_DIR=<chief.json's config> COS_STATE=<the chief's state root> LEDGER_DIR=<ledger> cos asker`, with `env -u CLAUDE_CONFIG_DIR` when `chief.json`'s `config` is null (the default account).
Run any other way, `cos asker` records the caller's directory and `CLAUDE_CONFIG_DIR` in `asker.json` and reads the queue under the caller's state root; the next `cos chief` on another account moves it to its own.
Stale sessions does not move the asker: it stays on its Claude Code version and account until it exits or the next `cos chief` starts on another account.
Esc on a dialog in the asker's pane interrupts its turn, and with it the loop (measured on 2.1.335): the asker idles until you type anything in its pane, which starts the loop again.

Its prompt (`cos/agents/asker.md`) is a loop.
It runs `cos asker --wait` in the background and ends its turn, so it spends no model turn while nothing waits.
`cos asker --wait` blocks until the ledger holds a decision for you that this conversation has not asked: an ask to the human, or a ready PR not held (below), ranked as `cos queue` ranks them and read without Rex (with `wakes.db` unread, the asks alone).
It prints that one question and exits; the asker asks it exactly as printed, and runs the wait again once the dialog closes.
The wait stats the ledger's `events.jsonl` every 2 s and reads the queue again when it changed, and `wakes.db` once a minute for a PR turned ready, so a new ask comes within seconds and a ready PR within a minute.
One dialog at a time, with no timeout: it stays open until you answer it, and the chief works on meanwhile, since the open dialog holds the asker's turn, not the chief's.
The chief cannot call `AskUserQuestion` (`cos chief` launches Claude Code with `--disallowedTools=AskUserQuestion`): it files each decision for you with `ledger ask --to human`, and your answer reaches it as a message from `cos decide`, as any answer does.

An ask shows its whole text and its options as filed,
each labelled by its id (the text before its `:`, or its whole text for a later option whose id repeats; a label is shown once, before `(Recommended)` is added) with the rest as its description,
the pick of whoever filed it first and labelled `(Recommended)`;
one with a single option offers Reject beside it, one with no options offers Approve and Reject, one with more than 4 names the rest in its text.
A ready PR offers `Merge #<n> @<sha7>` and `Hold`, and its text shows the PR, base and whole head your answer acts on, `<PR URL> into <base> at <head>.`, and says that typing something sends it back with your words.
Before the PR, the text names the labels `cos evidence` prints (the evidence file, under [Leads](#leads)), each ended by a period (`1 criterion on the lead's word: <criterion>.`).
A ready PR whose task has a brief reaches the asker only once `cos evidence` passes at its head.
Until then `cos queue` lists it as stalled (Queue gate, under [Leads](#leads)).
Each question's text ends with its queue id, `[cos <id>]`, since the dialog's header holds 12 characters.
The dialog's "Type something" is yours too: on an ask it approves with your text as the answer, so whoever asked gets your words (a note would reach no one); on a ready PR it sends the PR back with your text as the reason.
The asker's `PostToolUse` hook (`cos claim-hook`) reads your answers from Claude Code's record of the dialog (`tool_response.answers`) and decides each through `cos decide`'s code, as you, so whoever asked gets it exactly as from `cos decide`, the chief over Reason for its own task-less asks;
each answer to a ready PR (a merge or a send-back) records nothing once the question's `<PR URL> into <base> at <head>.` no longer matches the task's PR (a new PR at the same head included),
and a merge records nothing once its question is no longer the one the item asks now (its title or labels changed at the same head, by new evidence, say),
the question then asked again,
and a merge merges only at that head (`--match-head-commit`) and is refused when the chief held the PR meanwhile or when GitHub,
read right before the merge,
shows another base or head than the question (a PR retargeted before the loop read it),
or a base that moved over the PR's files since `cos verify` (another PR merged a minute ago: Local check, under [Leads](#leads));
Hold, or a question left unanswered, records nothing and the item stays in `cos queue`;
the asker asks each question once per conversation,
however many wait (`asked` in its state file, from the moment its dialog shows, so a dialog you dismiss is not asked again either, and a wait whose ledger read failed keeps them all),
so it comes back only as another question,
a ready PR at its next head,
a decision that left the queue and came back (a PR the chief held, then released),
or in a new asker;
an answer that failed to record (a merge `gh` refused, a ledger write that failed) is asked again while the decision still waits.
Decide an item elsewhere (`cos queue --next`, `cos decide`) while its dialog is open and that dialog goes stale: an answer there records nothing, since the item has left the queue or is no longer one the asker asks (one the chief held since, say).

`ledger set <task> pr=<url>` and `ledger decide --pr <url>` take a PR URL exactly as GitHub writes one,
`https://github.com/<owner>/<repo>/pull/<n>` with owner and repo in any case,
or a change's compare key,
`https://github.com/<owner>/<repo>/compare/<base>...<branch>#<ledger>/<task>` with owner and repo in lowercase;
each stores either as given and refuses any other with `bad_pr` (a query, a fragment, a trailing slash or a second PR reference, say), and `ledger set <task> pr=` with no value clears the field.
A merge takes only such a PR URL.
A reader takes more spellings (`keys.PR`), among them a sub-path, a query or a fragment after the number.
So `cos queue` offers a ready PR whose task holds `https://github.com/o/r/pull/12/files`, and an approve of it merges nothing and records nothing (`no PR URL as GitHub writes one and head to merge`).
Nothing merges a compare key, and nothing reads one, so `cos pr`, `cos close`, `cos evidence` and `cos start --recover` get no state for it.
Readers compare two by their key (`keys.change_key`, owner and repo in lowercase), so `https://github.com/O/R/pull/1` and `https://github.com/o/r/pull/1` name one PR.
`cos pr <PR url>` shows the first task in `ledger board --all` of `LEDGER_DIR`'s ledger whose `pr` is that URL as you typed it, done or dropped ones included, else the one task whose `pr` has its key.
When two tasks have its key and neither holds it as typed, `cos pr` shows the PR with no `ledger:` line.
To pick one, pass its task or lead name instead; `cos pr` refuses a name that more than one task matches.
A PR whose task's history cannot be read is listed as a stalled PR, `its history could not be read: <the PR>`, with a good read of it in `wakes.db` or none, never hidden.

Only your answer decides, never the model's, and only in the asker.
Claude Code lets a model pass `answers` in its own `AskUserQuestion` input,
which a `PreToolUse` hook sees and a human's answer never shows in (measured on 2.1.334, where the dialog still shows and your pick replaces the model's): the asker's `PreToolUse` hook denies a tagged question whose input carries `answers`,
and one that is not exactly the question of a decision waiting now (text, header, options and their descriptions, `multiSelect`);
it denies an untagged question too, whose answer nothing would record, with "the asker asks only the questions cos asker --wait prints, exactly as printed";
the `PostToolUse` hook records only a call its `PreToolUse` let through, so a failed `PreToolUse` hook records nothing.
A tagged question in any other session where the hook runs is denied with a note that the asker puts cos's decisions to you, while that session's own untagged questions go through; a chief cannot call `AskUserQuestion` at all.
The asker's hook also denies a tagged question unless it runs in the process `<ledger>/asker.json` records (not in a Claude Code session started inside it) and `ps` can read the process table: an answer from anywhere else could not record.
Such a refusal also files one open inbox item for the chief per refused conversation (`ledger ask --as asker`, keyed `asker-unowned:<conversation>`), since no decision reaches you meanwhile.
The item names that conversation, why cos refused it (not the recorded process, or `asker.json` or the process table unreadable) and the pid and conversation `asker.json` records, and rings the chief when it is new, saying how to close it;
the refusal's reason then ends `told the chief (inbox #<n>)`.
A failure to file, or a ring that reaches no chief, changes no refusal and appends one line to `.sessions/hook.log`.
It denies one it cannot check too (an error reading the queue, taking `asker.json.lock` or writing its state), naming the error, since that answer could not record either.
A `/clear` in the asker starts a new conversation in that process: its next question moves `asker.json` to it, so its answers record.
The state is one file per asker conversation, `<ledger>/asks/<session id>.json`.
The hook's `ledger decide` runs inside the asker, so it records only an item that call asked, while its `PostToolUse` records it ([Only the human decides](#only-the-human-decides)).
A model that forges hook payloads by running `cos claim-hook` itself is not stopped.

`cos audit <task|transcript.jsonl> <skill>...` prints, per skill, each sign the lead ran it (a Skill call, a read of its `SKILL.md`, or an Agent call to the agent it spawns) with its `file:line`, else `none`, and exits 1 when a skill has no sign and 2 when the transcript is not on this machine.
Known gap: `cos audit` reads only Claude Code transcripts, so a Codex or agy session's actions are missing from it until a follow-up adds those parsers.

### Captures on the queue page

A lead whose change a person sees (UI or CLI output) saves up to 4 stills and one clip under `.cos/captures/` in its worktree and lists them in its evidence file as `"captures": [{"path", "kind": "still" | "clip", "sha"}]`.
`cos queue --json` gives a ready item `media`, `[{"kind", "path"}]` with absolute paths, from the entries whose `sha` names the PR head (7 or more characters as a prefix);
an entry at an older head, outside `.cos/captures/` (symlinks resolved), of another type than png, jpg, gif or webp (stills) or mp4, webm, mov or gif (a clip), or over 32 MB is left out, and an item whose worktree or evidence file is gone has none.
`cos queue --serve` shows each still as a thumbnail and the clip as a play control on the row, both opening the file in a new tab.
`GET /media?p=<path>` serves a file only when the page's last `/items` reply listed that exact path, with the token and Host checks of every request (403 otherwise, 404 for any other path).
Captures are never required: `cos evidence` does not read them, and a row without them shows no media.

### Only the human decides

Only you record a decision: `ledger decide`, and with it `cos decide`, `cos queue --next` and `cos queue --serve`'s writes refuse with nothing written unless the human runs them.
They check, in this order (`cos/bin/human.py`), that no agent marker is set non-empty (`LEDGER_AS`, `CLAUDECODE`, `CODEX_THREAD_ID`, `ANTIGRAVITY_CONVERSATION_ID`, `COS_ROLE`);
that they have a controlling terminal, which an agent's tool shell lacks (measured for Claude Code and `codex exec`), as does a process detached from yours (a LaunchAgent, `at`, `setsid`);
and that no process above them, up to pid 1, is an agent CLI by name (`claude`, `codex` or `agy`; the Claude desktop app is `Claude` and passes), so unsetting or emptying a marker, or giving the command a pty (`script`), changes nothing.
One `ps -A -o pid=,ppid=,tty=,comm=` reads all three, and a table it cannot read or trace refuses too.
A command you type into an agent (Claude Code's `!`) runs under it and refuses as well: use your own terminal.
The asker's dialog hook ([The asker](#the-asker)) runs inside the asker, under `claude` with no terminal, so its `ledger decide` passes `--dialog <tool_use_id>` instead;
that records only an item the `AskUserQuestion` call asked,
only while the call is cleared in the state of the conversation `<ledger>/asker.json` records,
`<ledger>/asks/<session id>.json` (from its `PreToolUse` letting it through until its `PostToolUse` has recorded it),
and that `PostToolUse` is recording it (`answering`),
when the asker's model can run no tool;
and only from under a process `<ledger>/asker.json` records, where the asker's hooks run and the chief, a lead, another session or a pane does not.
Each decision event says which way it came, `via: terminal` or `via: dialog`.
The check refuses a decision from an agent's own tool shell, not deliberate forgery: a pty the agent double-forks to launchd; a fake `ps` first on its `PATH`; a forged hook payload (running `cos claim-hook` itself); or a direct write to `events.jsonl`, `<ledger>/asks/` or `asker.json`.
Nor does it close three shorter paths: a decide command an agent starts in a new Rex or tmux pane (`rex run`) is one command, and nothing tells it from yours;
a request to a running `cos queue --serve` with its token read from the screen acts through your own process;
and an agent CLI that runs under another name (`node`) passes the name check, so only the terminal check stops it.
The asker's own model runs its tool shells under the asker too,
but never while a `PostToolUse` records (inferred from Claude Code running one tool and its hooks at a time, not measured),
so a call left cleared (the asker died, or you dismissed the dialog) records nothing from it,
nor does one a killed hook left answering in an earlier asker's conversation;
its `PreToolUse` hook also refuses a Bash command that names `ledger decide` or `cos decide`, though a model set on forging one still can (a script file that runs it).

### Who merges

You merge any PR, in `cos queue` or on GitHub.
A chief merges one only with `cos merge <PR url>`, and its terms let it only when you tell it to in that conversation.
Leads, teammates, the asker and every other session merge nothing.

`cos merge` refuses, with the cause and with nothing merged or recorded, unless all of these hold:

- It runs in the ledger's live chief: `COS_ROLE` is `chief`, and only shells stand between it and a live process `$LEDGER_DIR/chief.json` records.
  Any other process between, such as a `claude -p` the chief starts, whatever `ps` calls it, or `timeout`, is named and refused (exit 3).
  A chief whose `claude` runs under a wrapper (an npm install's `node`) is refused too: merge its PRs yourself, or install Claude Code's own binary.
- The PR's repo is not one you keep for yourself, by its URL and by the name GitHub gives it right before the merge, since GitHub redirects the old URL of a repo that moved.
- `cos queue` lists the PR as ready, not held, for a task of that ledger.
  A `watch:ready:` item, or a PR of another ledger's task, is yours to merge.
- GitHub, read right before the merge, still shows the PR open at the base and head the queue lists, and the base has not moved over the PR's files since `cos verify`, as for your own approve.
  When that base check cannot run (a fetch that fails, say), the merge goes on, also as for yours.
- Its task, read last, still holds that PR, not held and with no decision of yours at that head.

It merges with the repo's default method, only at that head (`--match-head-commit`), then notes `chief merged: <url> @ <sha> (<method>)` on the task.
A PR in a repo with a merge queue may only be queued: `cos merge`, like your own approve, then says it is queued on GitHub and not merged yet, exits 1 and records nothing.
One GitHub merged at another head than the one judged is said so, with both heads, and is not recorded either.
That note is no decision event: only you record a decision.
When the note fails, it exits 1 saying the merge stands, with the `ledger say` line that records it.
Checks, review and threads are as `cos serve` last read them, as for your own approve: a check that failed since that read does not stop the merge.

The repos you keep are in `${XDG_CONFIG_HOME:-~/.config}/cos/merges.json`:

```json
{"version": 1, "human": ["Corgea/*"]}
```

Each entry is an `fnmatch` pattern on `<owner>/<repo>`, in either case, or `*` for every repo.
With no file, cos keeps `Corgea/*`; a file replaces that, so name `Corgea/*` in yours to keep it.
A file cos cannot read, or a malformed one (bad JSON, a `version` other than 1, `human` missing or not a list, an entry that is neither `*` nor `<owner>/<repo>`, a link to nothing), refuses every chief's merge, naming its path.
The file is yours: cos never writes it, and a chief or lead never edits it.
Your own `cos decide` and `cos queue` never read it.
This stops a mistake, not a session that sets out to merge: an agent's `gh` carries your own token.

### Lead harness per repo

A lead started without `--harness`, and `cos profile` without one, runs on the harness `${XDG_CONFIG_HOME:-~/.config}/cos/leads.json` names for its repo, else on `claude:opus:low`.
The file is yours: cos never writes it, and a chief or lead never edits it.

```json
{"version": 1, "harness": {"0xjgv/cos": "claude:opus:high", "Corgea/*": "claude:opus:medium", "*": "claude:opus:high"}}
```

Each key is an `fnmatch` pattern on the repo's `<owner>/<repo>`, read from its `origin` remote, in either case, and its value a harness spec, as `--harness` takes it.
The first pattern in the file that matches wins; a pattern that is exactly `*` matches only a repo no other pattern matches, or one whose `origin` is missing or on no host (a path, `file://`).
A repo whose `origin` git cannot read refuses the launch, naming the cause, rather than falling back.
The harness it picks is recorded on the task, so `--recover` keeps it whatever the file says later (a task that recorded none, started before cos recorded it, relaunches on the file's pick), and the limits (Model limits) still apply to it.
A file cos cannot read, or a malformed one (bad JSON, a `version` other than 1, `harness` missing or not an object, a value that is no harness spec), refuses every launch without `--harness`, naming its path.
A teammate's harness is its `PROFILE.md`'s, never this file's.
It lives in your config and not in a repo, since cos builds in repos other people write, whose text grants no authority.

### Model limits

`cos start`, `cos profile` and every teammate refuse a model at an effort over the limits in `${XDG_CONFIG_HOME:-~/.config}/cos/limits.json`.
A resume (`cos start --recover` or `cos revive` reopening a lead's own conversation) is not checked again: it reruns the model and effort the conversation launched on,
which the limits allowed then,
and a conversation on another model or effort than its task's is never resumed but relaunched,
and the relaunch is checked.
The file is yours: cos never writes it, and a chief or lead never edits it.

```json
{"version": 1, "max_effort": {"claude-fable-*": "high", "gpt-6.2-astra*": "max", "*": "xhigh"}}
```

Each key of `max_effort` is an `fnmatch` pattern on the resolved model ID (`claude-fable-5-2`, never the alias `fable`), and its value the highest effort the pattern allows, in the order `none`, `minimal`, `low`, `medium`, `high`, `xhigh`, `max`, `ultra` (`none` and `minimal` are Codex's alone).
A pattern that is exactly `*` caps only a model no other pattern matches; among the other patterns that match, every rule applies, so the strictest wins.
A model no pattern matches is uncapped.
So the file above lets Astra run at `max`, Fable at `high` and every other model at `xhigh`.
A rule's name is `<pattern>:<cap>`, such as `claude-fable-*:high`.
With no file, cos applies the default above: Astra at `max` at most, for the packaged `reviewer` teammate, Fable at `high`, every other model at `xhigh`, so no other `max` and no `ultra`.
A malformed file (bad JSON, a `version` other than 1, `max_effort` missing or not an object, an unknown effort) refuses every launch, naming its path.
A refusal names the file and each rule the launch breaks, and prints the ask that would allow it.
Only you allow more,
for one task and up to the effort you approve: the chief files `ledger ask <task> "limit_override=<pattern>:<effort> <model> at <effort>: <why>" --to human` (a lead not started yet gets its task first, `ledger new --lead <lead> -- <lead> "<title>"`),
and your approval of that ask in `cos queue` or `cos decide` lets that task run a model the pattern matches up to that effort and no higher,
in place of the file's rules for it,
`*` included,
`cos start --recover` included.
So approving `limit_override=claude-fable-*:xhigh` lets that task run Fable at `xhigh` but not `max`; with two approvals for one model the higher holds.
A `limit_override` field on the task allows nothing, and `ledger decide` refuses in an agent's session.
Nor does an approved ask with options (`--option`) allow anything, since `cos queue` records picking any option as an approve, nor an approve with a reason, since the asker's question records your own typed answer as one: approve it plainly.
`cos profile` has no task, so you raise its caps by editing the file.

`claude-2*`, `claude-instant-*` and `claude-3-*` are retired (`RETIRED` in `cos/bin/profiles.py`), refused at any effort.
A lead whose task records a retired model is neither relaunched nor resumed,
since its conversation would rerun that model: `cos start --recover` stops before the `wt-impl` refresh and any resume,
`cos revive` before the resume,
closing its husk pane so the relaunch finds no live worker,
and both ask you which harness to relaunch it on (`ledger ask <task> ... --to human`, keyed `model-unavailable:<task>:<model>`).
The chief then sets `model=` and `effort=` on the task and reruns `cos start --recover <task>`.
A resume reruns the model and effort the lead's rex-agents record holds,
since `rex-agents resume` takes no model,
so when they are not the task's `model=` and `effort=`,
`cos start --recover` relaunches the lead on the task's rather than resuming it,
saying why,
and `cos revive` fails it,
closes its husk pane and names its `cos start --recover` line.
A record that cannot be read or names no model resumes.

### Two chiefs for one repo

Two chiefs can run for one repo at once, each on its own ledger: `LEDGER_DIR=<state>/cos-<repo dir>.<name> cos chief` runs a second.
With no `LEDGER_DIR`, `cos chief` takes `cos-<repo dir>` unless a Codex or agy chief, which an earlier cos opened, recorded it first, live or exited; then it takes `cos-<repo dir>.claude` (a repo's ledger name never holds a `.`, so it is no other repo's), and that ledger stays the other chief's.
A ledger whose chief record cos cannot read (a cos 0.9 `chief.json`, or tasks and no record) is the chief's own, and a second chief on one ledger is refused unless `COS_CHIEF_FORCE=1`, which joins the live chief's record.
The ledger split is what makes this safe: everything a chief owns lives in its ledger (its `driver` inbox, `chief.json`, board, held starts, auto-close refusals and the human's answers to its `-` asks), and what is not per ledger goes by conversation (Owner objects, revive, a close's task lookup).
Two chiefs on one ledger share all of that: in a scratch race one chief answered the other's lead once its chief had exited, and a forced second chief joined the first's `chief.json`, so the human's answers to its own asks reach the first.
Each chief owns the tasks its ledger holds, so tasks that predate the second chief stay the first's; a chief that exits leaves its leads' items waiting in its ledger, and the other chief never sees them.
`cos queue`, its cap and `cos board --all` read every ledger, so the human queue and its cap stay one per machine.
A branch is one lead's: `cos start` refuses a branch that an open task in any ledger of the repo holds.
The task being started is never its own holder, however `LEDGER_DIR` spells its ledger: through a link, or in another case on a disk that folds case.

### Ownership directory

```sh
cos directory fix-build
cos directory --all https://github.com/owner/repo/pull/42
cos directory --all --archive fix-build --json
```

The target matches an exact task ID, a current or historical lead name, or a PR URL.
With no target the command lists the working directory for the selected ledger.
`--all` includes sibling ledgers and keeps matches with the same lead name in distinct sections.

Each PR entry has its own assignment history.
The lead's native conversation and the conversation that assigned it are recorded separately.
A lead without a recorded conversation appears as unknown.
A solo watcher (a task in the `solo` ledger, which `cos watch` wrote in earlier builds) owns its own assignment.

The directory shows an address when Reason resolves the recorded conversation.
Offline conversations keep their IDs.
An unavailable Reason read shows unknown.

The PR state is its doc's last read (`last`) in this machine's `wakes.db`, with its timestamp and age.
The poller reads a PR while a session is subscribed to it (a lead subscribes by its push) until a read finds it merged or closed and every subscriber told it ended;
a push or `cos watch` reads it again, so a reopen returns the PR and its history to the working directory, and its state is kept 7 days after it ends;
a PR no session subscribed to is `unobserved`.
Open and unread PRs stay in the working directory even if their task ends.
`--archive` selects PRs last read closed or merged.
When `wakes.db` cannot be read, each PR's status is `unavailable`.

The directory also lists each matched PR's subscribers in its doc (every PR with no target; `--archive` selects ended ones: its doc's `ended`, or a last read of closed or merged), with the subscription's status and the owner marked, so a push claim's owner is visible;
a branch's doc shows only with no target.
A `wakes.db` that cannot be read shows as an error naming the file and its cause, and leaves the exit status alone.

`--json` prints a `ledgers` array with each ledger's entries and read errors, an `errors` array for a ledger it could not open, and a `wakes` object with the `prs` and any `error`.
Local read errors return status 1 with any results available.
The command makes no GitHub calls, sends no messages, and changes no ledger files.

`cos start` records its caller on the task as the lead's parent, in two fields: `owner` (the launching conversation, `claude-code:<id>` or `codex:<id>`) and `parent` (its Reason address, from `reason-network who`).
A rerun or a `--recover` relaunch from another session records that session instead.
`cos start` writes the parent's address into the lead terms as `CHIEF`.
A session with no Reason address gets one stderr line, an empty `parent` and a `CHIEF` of `none`, and its lead's messages wait in `ledger inbox`.
rex-agents lets only the owner conversation resume or close the lead's worker, so `cos close`, `cos revive` and `cos decide`'s resume act as it, even after that session is gone.
A task with no owner field (started before it) is never resumed or closed by name: `cos close` refuses it until the chief sets it.

**Lead panes.** Every lead opens in its ledger's playground, the Rex session `<ledger>-leads` (`cos-cos-leads` for the ledger `cos-cos`), never in its parent's tab, so the chief's tab holds the chief alone.
`cos start`, `cos start --recover`, `cos revive`, `cos decide`'s resume and the wakes loop's `deliver` place leads through `cos/bin/leadpane.py`, under the ledger's `leadpane.lock` (waited on for at most a minute).
Leads share a playground tab as an equal grid: rex-agents grids a tab that holds only its caller's workers, 2 side by side, 4 as 2x2, 9 as 3x3.
A tab takes another lead while every pane of the grid it would then hold keeps at least 80x24 cells at the tab's size, so a Claude Code permission prompt reads whole; the lead opens there `--with` one of its leads.
Else it opens in a new tab of the playground (`--new-session`), which rex-agents creates for the first lead.
At 281x71 a tab holds six leads (three columns of 92 by two rows of 34) and the seventh opens the next tab; at 200x55 a tab holds four.
cos reads a tab's size from its own panes a Rex client has sized (`rex block call … size` with a desired size), each axis from the pane with the largest share of it, rounded down, so a size read from part of a tab may be a cell short, never long.
A tab Rex cannot size takes no lead;
one with no sized pane takes another playground tab's size (the tabs of one session share their client's window),
else the size of the caller's own tab (`$REX_BLOCK`'s) when a client sized every pane of it,
since rex-agents creates the playground with no client attached and you show it in the same Rex window;
with none of these (`cos start` run outside Rex, say), each lead opens a tab of its own.
A tab with any other pane in it (a shell, another conversation's worker, a `--group` worker), a floating pane, or a column that is not a plain stack takes no lead, since rex-agents would grow it into another shape.
Leads started from a shell with no agent conversation share tabs under rex-agents' human owner (`-`).
Rex does not rebalance a tab when a pane closes, so once a lead opens in a tab cos evens out its borders: equal columns, and equal rows within each column.
rex-agents reuses the one session labeled `<ledger>-leads` for a new tab, whoever's panes it holds, and refuses when two sessions carry the label (an older rex-agents made one per owner conversation): close or rename the extra one;
a ledger name that is not a valid Rex label (a dot in it, say) or too long for Rex's 64 characters is cut to its valid characters and keeps a digest.
A resume takes the same placement flags (`rex-agents resume --with <lead> | --new-session <ledger>-leads`); cos never writes rex-agents' worker record.
With a rex-agents whose `resume` lacks those flags, a resume through cos fails before it runs anything, so `cos revive` keeps the husk.
A bare `rex-agents resume` replays the placement its record last saved, from the launch or the last placed resume, and refuses rather than open beside a `--with` lead that has ended.

## Teammates

A teammate is a long-lived expert agent that other agents ask with `cos teammate ask`, with access they lack (a database, logs, a long memory of one system).
It runs once per question, in the asker's shell: there is no loop to start, stop or restart after `cos update`.
The asker decides whether a question continues an earlier answer's thread; any other question starts clean, so only its `memory/` carries over.

- Create: `cos teammate new <name> --description "<what it answers>"` in the repo writes `teammates/<name>/PROFILE.md` in its main checkout (outside a repo, in the current dir) from `cos/agents/teammate-profile.md` (`--harness` defaults to `claude:opus:medium`), and nothing else.
  It refuses, writing nothing, a bad or taken name, a description that is empty, multi-line or does not read back as given, and a harness it cannot run or that is over the limits.
  The folder starts untracked: commit it to keep it.
  A teammate reads its repo (credentials denied), runs read-only shell commands there, and writes only `memory/`; on claude, anything more comes from its `.claude/settings.json`, which is the human's to add.
  `--global` writes `${XDG_CONFIG_HOME:-~/.config}/cos/teammates/<name>/PROFILE.md` instead, from any directory: a teammate for every session, which reads the repo of whoever asks it (see Ask).
- Roles: `cos teammate new <role>` with no `--description` writes a packaged role from `cos/agents/teammates/`, in the repo or with `--global` for every session, `--harness` replacing its own harness line and dropping its `thread_effort` line, picked for that harness.
  `design-advisor` answers an open design question with options, trade-offs and a pick (`claude:fable:high`).
  `optimizer` answers a number to move with what limits it and the next change to measure (`agy:gemini-4-neon-xhigh`).
  `reviewer` reviews a finished diff for the defects it adds (`codex:gpt-6.2-astra:max`, the human's pick: the cross-family review experiment measured Astra at high, and max is unmeasured), a `--thread` continuation, a fix-delta round, at high (`thread_effort: high`, the human's pick).
  A defect that breaks an entry of the repo's `AGENTS.md` Guidelines names that entry's id, and one of a known class with no entry says `no guideline` (a `reviewer` written before keeps its own `PROFILE.md`, which `ask` reads: copy the rule from `cos/agents/teammates/reviewer.md` into it).
  `rsi` [learns across repositories](#learn-across-repositories) and proposes changes to prevent recurring mistakes (`claude:opus:high`).
- Reach: `ask` runs the nearest `teammates/<name>` at or above the cwd's repo main checkout (outside a repo, the cwd), so a worktree outside the repo counts, else the global one.
  `~/Code/corgea/doghouse` reaches `~/Code/corgea` and `~/Code`; `~/Code/cos` does not reach `~/Code/corgea`, and `~/Code` does not reach the teammates under it.
- Define: `teammates/<name>/PROFILE.md` in any repo, frontmatter then the role.
  `description` (what it answers) is required; `harness` defaults to `claude:opus:medium`.
  `harness` is `claude:<model>[:<effort>]`,
  `codex:<model>[:<effort>]` or `agy:<model>[:<effort>]`,
  within the human's limits (`${XDG_CONFIG_HOME:-~/.config}/cos/limits.json`, else the packaged caps, as for a lead): a harness over them is refused wherever the profile is read,
  and no task can lift a limit for a teammate.
  An agy model ID carries its level (`gemini-4-neon-xhigh`), so the limits read that level; only a spec whose model ID has none names an effort, which agy then gets as `--effort`, and one that names both is refused.
  `thread_effort: <effort>` runs a `--thread` continuation at that effort, and a new thread, or a resume that fails and answers fresh, at the harness's;
  it is read as the harness's effort is, so one the harness does not take, one over the limits or one beside an agy model ID that carries its level is refused.
  `account: <name>|default` runs a claude teammate on that Claude Code account of the machine that answers,
  as `cos start --account` names one (Lead accounts): `<name>` is the `~/.claude-<name>` that holds `.claude.json`,
  as typed (the disk resolves its case, so on macOS's default disk any case does),
  and `default` drops `CLAUDE_CONFIG_DIR` so Claude Code reads `~/.claude`.
  Without it, the run gets the asker's `CLAUDE_CONFIG_DIR`, and under `cos teammate host` that of `cos serve`, whose launchd job names none and is rewritten at each `cos update`, so a host runs such a teammate on `default`.
  Claude Code looks for a `--thread`'s transcript in the run's config dir on the machine that answers: the account's when the profile names one, whoever asks, else the answering process's.
  A name that is not `[a-z0-9][a-z0-9_-]*` (a blank `account:` included), or any name on a codex or agy teammate, is refused wherever the profile is read, `cos teammates` included;
  a name the answering machine lacks is refused before the run takes a slot and again once it holds one, and `tidy` honors it too.
  Each refusal names the profile, the value (quoted and escaped when it holds a character that is not printable) and the accounts of the machine that refuses.
  For an ordinary question, an account the answering machine lacks logs an `error`, and that attempt launches no harness.
  A usage cap never makes `cos` switch accounts.
  Permissions and MCP servers stay in the files Claude Code reads beside it: `.claude/settings.json` and `.mcp.json`.
  Only Claude Code honors them, so a codex or agy teammate with either beside its `PROFILE.md` is refused.
  Commit `memory/` beside it.
- Ask: `cos teammate ask <name> "<question>"` runs the teammate's harness once in its directory: on claude, `claude -p` reads what is piped to `ask`; codex and agy get nothing on stdin.
  It reads one repo besides its directory: the repo that holds `teammates/`, or for a global teammate the asker's worktree (`git rev-parse --show-toplevel` in the asker's cwd), where a lead's changes live; asked outside a git repo, from `~` say, it reads none.
  A global teammate reads none when `cos teammate host` runs it, since its cwd is not the asker's, and at `tidy` it reads the worktrees its lessons were asked from.
  A global codex or agy teammate asked here from outside a git work tree is told, after its role, that cos gave it no copy of the asker's directory, that what it reads is its folder and its memory directory, and to ask the asker for a file's text;
  `ask` prints on stderr `cos teammate: <name> gets no copy of your directory, since you asked from outside a git work tree; to show it files, commit them in a git repo and ask from there, or put their text in the question`.
  On claude it runs one `claude -p`, with `--add-dir` that repo, the profile's model and effort, `cos/agents/teammate.md` then the role as its appended system prompt, its auto-memory in its run's copy of `memory/` (see Run at once), `dontAsk` permissions and credential files denied.
  The teammate's own `.claude/settings.json` rides `--settings`, its grants added to those, because Claude Code ignores a project's settings in a dir nobody trusted, as a global teammate's is.
  The run gets the asker's environment without its agent session variables (`CLAUDECODE`, `CLAUDE_CODE_SESSION_ID`, `LEDGER_AS` and the like) and without a lead's `cos/shims` on `PATH`, whose `git` a codex teammate's fence denies.
  On codex it runs one `codex exec` with no user config, rules, apps, hooks or web search, and on agy one `agy -p --sandbox` as the agent `cos-teammate`, with no MCP tool, `command(...)` allow or `--dangerously-skip-permissions`.
  Each gets the contract, the role and its memory (where notes go, then `MEMORY.md`), and writes only its run's copy of `memory/`.
  Neither reads the repo itself: each reads a snapshot, a shallow clone of HEAD with the uncommitted changes to tracked files copied in and no remote, under `${COS_STATE:-${XDG_STATE_HOME:-~/.local/state}/cos}/teammates/<name>/runs/<i>/snapshots/` and removed after the run.
  So it holds no older commit, stash, tag, remote URL or untracked file, and `git diff <base>...HEAD` there finds no base: give the teammate the diff of committed work.
  The prompt names each snapshot and the repo it copies, and the answer names the repo's paths; `snapshots` in `cos/teammate.py` says why.
  codex's fence (`codex_argv`) reads `/` but the credentials, each worktree, git dir and object store of the repo and each disk under `/Volumes`, and of your home only the snapshot, the teammate's folder and codex's own files.
  It writes only its run's copy of `memory/` and its run's own `tmp/`, its shell's `TMPDIR`, and reads no `memory/` but that copy, which passed the secret check: another run may merge into `memory/` meanwhile.
  agy's settings (`agy_argv`) allow reading the snapshots and reading and writing its run's copy of `memory/` and deny reading `memory/` itself and the credential paths;
  measured on agy 1.5.22, its tools write only its memory (on 1.5.24, its run's copy and not `memory/`), reach no network and read neither the repo nor the rest of your home.
  Before either starts,
  cos refuses,
  with one line and an `error` in the log,
  a repo whose HEAD or tracked changes hold a credential by its name (`.env*` but its templates,
  `*.pem`,
  `*.key`,
  `*.p12`,
  `*.tfstate`,
  `*.tfstate.backup`,
  an SSH key's `id_rsa*`,
  `id_dsa*`,
  `id_ecdsa*` or `id_ed25519*`,
  `auth.json`,
  `.netrc`,
  `.npmrc`,
  `.pypirc`,
  `.git-credentials` and the like) or its path from the repo's top (`.ssh/`,
  `.aws/`,
  `.config/`,
  `.codex/`,
  `.docker/`,
  `.reason/`,
  `.kube/`,
  `.gnupg/`).
  A name decides, never what the file holds: a project's `.npmrc` with no token and a public `id_rsa.pub` are refused too.
  Names match in any case.
  A repo's codex hooks, `.codex/hooks.json` and `.codex/hooks/`, are not refused by their path, since they hold that project's hooks; a file under `hooks/` is still refused by its name or path there, and the rest of `.codex/` (`config.toml`, `history.jsonl`) stays refused.
  It refuses a credential or a `.git` in any case (a checkout's dir, or a linked worktree's or submodule's file) in the teammate's folder or its run's copy of `memory/`, a dir that is no git work tree's top, a repo with no commit and a HEAD that moved before the clone too: run that teammate on claude.
  A dir in either that cannot be listed is refused too, since it could hide one.
  On codex it refuses a path its fence cannot deny (one with a control or glob character) and an `mcp_servers` in `/etc/codex/config.toml` or `managed_config.toml`, which `--ignore-user-config` keeps.
  git runs with no global config, `--thread` resumes (`codex exec <options> resume <id>`, `agy --conversation <id>`), and neither prints a cost, so the log's `cost_usd` is null.
  It prints the final message, then `thread: <id>`, the run's session (Claude Code's session, Codex's thread or agy's conversation).
  A run that fails prints `cos teammate: <name> could not answer: <why>`, exits 1 and logs an `error`.
  When agy, asked so, ends with no answer because headless mode denied a `read_file`, the why is `agy was denied a file read and gave no answer`, not agy's own fix, which would lift the fence.
  `PROFILE.md` is read for each question.
  An answer takes minutes, 30 at most: an agent runs it in the background.
  The question it gets ends with its clock: cos stops the run 29 minutes after it starts, at the UTC time it names, and a stopped run returns nothing, so it answers by then with what it has found (agy's own `--print-timeout` cuts at 29 minutes).
  An ask from a lead (`LEDGER_AS` and `LEDGER_DIR` set) records its wait in its own ledger while it runs, wherever the teammate answers: `$LEDGER_DIR/teammate-waits/<name>/<id>.json`, holding the lead (`LEDGER_AS`) and when it started, and nothing in the teammate's own state.
  An ask with either unset records nothing.
  The ask holds that file's lock for its whole life, so one that dies, `SIGKILL` included, leaves no live wait; the next ask on that teammate from that ledger removes such a file, and a staging file (`<id>.tmp`) no one holds that is over a minute old.
  For an hour from its start, the wait keeps `cos watchdog` from filing the lead's orphaned PR wake (see PR tasks), and `cos board` shows it.
  State is kept per name, so `ask` refuses (one line, nothing run) when this machine's log for the name belongs to another profile that still exists, another file and not the same one under another spelling (a link, another case); when that profile is gone, the teammate moved, and the log follows it.
- Run at once: up to 4 runs of one teammate (`RUNS` in `cos/teammate.py`) run at once on a machine, and another waits for one of them to end.
  Each run takes one of `RUNS` slots and its dir, `runs/<i>/` in the teammate's state folder, readable by its owner alone, and fills it with a copy of the regular files in `memory/` (no link, nothing under a `.git` in any case) that its harness reads and alone writes.
  Every slot's dir exists before any run starts, so a codex fence, which denies what exists as codex starts, denies each other run's, one that starts later included.
  A claude run's settings deny an `Edit` and a `Read` of `memory/` itself, so an `Edit` grant in the teammate's own `.claude/settings.json` cannot write there while another run merges, and the run reads only its copy;
  a path of either with a glob character in it refuses the run, since a rule's path is a glob.
  When the run ends, answered or not, what it changed in that copy merges into `memory/` under `run.lock`.
  A note it added or changed is taken whole while `memory/` still holds the version the run was given, else merged with `memory/`'s by `git merge-file --union`, each side's lines kept.
  A note it removed goes only while `memory/` still holds that version, never one the merge could not read in the copy, and a dir that leaves empty goes with it.
  Removals go first, so a note can take the place of a dir of notes, or of one whose name differs only in case on a disk that ignores case.
  A note whose path in `memory/` the merge cannot read is left as it is, with one stderr line.
  The merge writes nothing through a link in `memory/`, keeps a note's permissions, gives a new note its copy's less the umask's bits, and then empties the run's dir.
  A resumed thread's prompt names its run's copy, since its earlier turns may name another run's: without that, a resumed agy run tried a write its settings refuse and failed (measured on agy 1.5.24).
  The harness holds its slot's lock too, so when its `cos teammate ask` is killed, the slot and its dir stay the harness's until it ends.
  Each run's start empties every other slot's dir no run holds, so the next run after the harness ends empties the killed run's, its notes unsaved.
  A run's start also removes an older cos's scratch, `tmp/`, `snapshots/` and `agy/` in the state folder, a read-only dir in it included, and names on stderr what it cannot.
- Continue: `ask --thread <id>` resumes that session when an answer on it was logged less than a day ago; if the resumed run fails, the question is answered fresh once.
  An unknown or older id answers fresh, with one note on stderr.
  The id is a session uuid only `ask` printed: holding it is what lets an asker continue.
- Correct: `ask <name> --thread <id> "lesson: <what was wrong> -> <what is right>"` logs it (`outcome: lesson`, the text, and `about`, the thread) and starts no run.
  A global teammate's lesson asked here also logs `dir`, the asker's worktree (none outside a git repo), so `tidy` can check it there, and `repo`, a linked worktree's main checkout, read instead once the worktree is gone;
  a bare repo's worktree logs no `repo`, since the dir that holds the bare repo is no checkout of it.
- Tidy: `cos teammate tidy <name>`,
  from any directory,
  for a teammate with a `profile.json` on this machine (else it refuses),
  runs the teammate once with `cos/agents/teammate-tidy.md` and the lessons logged since the last tidy,
  as quoted data: it checks each with its own access before it changes a note,
  drops what it cannot verify,
  merges and deletes notes,
  keeps `memory/MEMORY.md` an index under 200 lines,
  and prints a summary.
  A global teammate reads each `dir` its pending lessons logged that still exists, else that lesson's `repo`, once each, so it checks a lesson where it was asked: on claude a `--add-dir` each, on codex and agy a snapshot of each, its credential globs denied under each;
  a scoped one reads its repo alone.
  On codex or agy a lesson whose dir cos would refuse to snapshot (above) is skipped, with one stderr line naming it and why, and the others still go; with none left and a short index it runs nothing.
  With no pending lesson and a short index it prints `nothing to tidy` and runs nothing.
  `ask --thread`, `tidy`, `--report` and `cos evidence` skip a nonblank `requests.jsonl` line that holds no JSON object, such as a record a killed ask cut short.
  The cursor (`tidy.json`, the lessons handled) moves only after a good run, or with no run once every pending lesson was skipped, to the count read before it.
  A tidy that overlaps another waits on `tidy.lock`, then finds those lessons handled.
- Report: `cos teammates --report [--since <YYYY-MM-DDTHH:MM:SSZ>]` prints one JSON line per teammate with a `profile.json` on this machine,
  with its numbers per `role` version,
  its lessons and `skipped` (log lines that hold no JSON object),
  and exits 1,
  leaving that teammate's line out,
  when its profile,
  log or memory file cannot be read.
- Find: `cos teammates` lists each teammate `ask` reaches from the current directory, with its scope and, when its `PROFILE.md` names them, the machine it lives on and its account.
  After them it prints how to ask one, follow up on its answer and correct it, so the list alone tells a session how to use a teammate; `--all` and `--json` print the list only.
  `--all` lists every one with a `profile.json` on this machine, and `--json` prints the list as JSON.
- Live on one machine: `machine: <name>` in `PROFILE.md` (a Reason Network machine name, as `reason-network team` prints it) keeps the teammate there.
  On that machine `ask` answers as above.
  On any other machine `ask` sends the question, its thread and the asker to that machine's `teammates` Reason session and prints the reply: the answer and `thread: <id>` on stdout, any note on stderr, its exit code.
  Nothing runs or is logged on the asking machine, so the teammate's access (an MCP server's credentials, a VPN) never leaves its machine.
  When Reason cannot say which machine this is, the machine is not on the team, the send fails or no reply comes within the answer timeout, `ask` refuses with one line and exits 1; it never falls back to running the teammate here.
  `cos teammate host`, which `cos serve` runs, answers those questions one at a time as each teammate whose `PROFILE.md` names this machine and that has a `profile.json` here (written when its first ask or lesson starts), logged `from` the asker and its Reason address, and replies to the sender.
  It asks a teammate only for a sender whose Reason person is a member of this machine's team,
  as `reason-network team` lists it when the question arrives: any other sender,
  and every sender while the team cannot be read,
  gets a reply that says why as its error (`ask` prints it and exits 1),
  and nothing runs or is logged.
  Reason Network itself connects only a team's machines and lets each speak for its own person alone, so this is a second check of the name Reason printed: every member of the team may ask, and it proves nothing Reason does not.
  A teammate without `machine:` answers wherever it is asked.
- Sync between machines: `cos teammate sync --remote <url>` (`--global` for the global root) makes the teammates root `new` writes to a git repo whose origin is that remote, or repoints it, and syncs it; cos never creates the remote, which the human makes, private, on their git host.
  After that, `cos teammate sync` with no `--remote` syncs it, and so does each teammate's run: before it copies `memory/`, and after its merge, which makes no network call when nothing is left to commit or push; `new` syncs after it writes `PROFILE.md`, and `tidy` through its run.
  The repo sits at the root, never in a teammate's folder, so the secret scan, which refuses a `.git` there, still passes, and a codex or agy teammate's snapshot of its repo never holds the root's `.git`, which git never tracks.
  It syncs as `cos memory sync` syncs a chief's folder (see Harnesses),
  and needs git 2.38 or later too,
  with the same code: each teammate's `PROFILE.md` and `memory/` and nothing else in the root (its `.claude/` and `.mcp.json` grant access, so they stay on each machine for the human to grant there),
  committed as the machine's name,
  fetched,
  then fast-forwarded,
  pushed or merged,
  a merge pushed before the folder changes.
  A note or `PROFILE.md` both machines changed keeps ours, and theirs beside it as `<stem>.<machine>.md`, said on stdout (on stderr in a run); a copy of a `PROFILE.md` is never read as a profile, since `ask` and `cos teammates` read `<name>/PROFILE.md` alone.
  Each `memory/MEMORY.md` merges by line as a chief's does, and cos's line for a copy goes in the nearest `MEMORY.md` above it; a copy with none above it gets no line, and no index is written at the root.
  A teammate whose `account:` the other machine lacks is listed there and refused at its `ask` (see Define); one with `machine:` answers on its machine, as above.
  Each sync holds the root's `.sync.lock`, then each teammate's `run.lock` there, by name, for at most 15 s, so it never commits a note half merged; a run's merge holds its `run.lock` alone and the run syncs outside it.
  A sync refuses,
  naming it and pushing nothing,
  an entry in a teammate's `PROFILE.md` or `memory/` that is no regular file,
  a link in the root or as a teammate's `memory/` (a folder moved and linked back, which git would push as its files deleted),
  and a credential or `.git` in its `memory/`,
  before git runs.
  A sync that fails exits 1 with git's cause, the files as they were; in a run, `new` or `tidy` it is one warning line on stderr, whatever it raised, and the answer is printed as before.
  A root with no origin does not sync: no git runs but a read of its config, nothing is written or printed, and `cos teammate sync` exits 1 saying so.
  `--remote` refuses a root in which a repo's own git tracks a file,
  naming it,
  through a link or in another case on a disk that ignores case: that repo's git already carries the teammates,
  and a `.git` inside it would give each file two histories (the outer repo goes on tracking the files and adds new ones beside the inner repo).
  So the verb is for the global root and for a repo's `teammates/` that the repo ignores or does not track.
- Tell: the skill `cos/skills/teammates/` tells an agent to do that before it guesses.
  The install links it into Claude Code's skills and into `~/.agents/skills/`, which Codex and agy read (see [Install](#install)).

State lives in `${COS_STATE:-${XDG_STATE_HOME:-~/.local/state}/cos}/teammates/<name>/`: `runs/<i>/` (one per slot, with its run's copy of `memory/`, its snapshots, codex's `tmp/` and agy's agent folder),
`runs/<i>.lock` (held by the slot's run and its harness),
`run.lock` (held while a run copies `memory/` and while it merges back),
`profile.json` (the profile its latest ask or lesson used, read, checked and written when it starts under a flock on this folder),
`tidy.json` (the lessons `tidy` has handled),
`tidy.lock` (held for a whole tidy) and `requests.jsonl` (one record per question, each one JSON object on its own line;
each new append starts with a newline;
readers (`waiting.entries`) skip blank lines;
each record holds `time`,
`from` (the asker's `LEDGER_AS`, else its cwd),
the first 160 characters of the `question`,
outcome,
turnaround,
cost,
`role` (the first 12 hex of PROFILE.md's sha256 as read for that answer),
`session`,
`thread` (the session it resumed, or null),
`model`,
`head` (the asker's HEAD, which `cos evidence` matches to a PR's head),
`usage` (a claude run's token counts that it reported: `input`, `cache_creation`, `cache_read` and `output`; cos reads none from codex or agy, nor from a run that gave no answer),
`timed_out: true` on an `error` whose run cos killed at its answer timeout (agy stops itself a minute before, and its record holds no `timed_out`),
while a lesson's record holds `lesson`,
`about` and,
for a global teammate asked here,
`dir` instead).

## ledger

A per-repo record of work for a driver agent (chief of staff) and its leads: tasks, who leads them, their state, messages, and one inbox.
It records facts and never acts: no launching, waking, or verifying agents.
It ships with cos: the same install puts `ledger` on PATH beside `cos`, and `cos ledger <verb>` runs the same code.
cos, its prompts and its leads call it as `ledger <verb>`.
`ledger version` prints the cos version.

- Store: append-only `events.jsonl` under `git rev-parse --git-common-dir`/ledger, written under a lock.
  `LEDGER_DIR=/abs/dir` uses that directory instead, from any cwd; its parent must exist.
  A chief's ledger is `LEDGER_DIR=${COS_STATE:-${XDG_STATE_HOME:-~/.local/state}/cos}/cos-<repo dir>`, or `cos-<repo dir>.claude` beside it for a Claude Code chief when a Codex or agy chief recorded `cos-<repo dir>` first.
- Names: `--as <name>` or `LEDGER_AS`; the default is `driver`.
  Nothing checks who uses a name, but a name is 1 to 63 lowercase letters, digits, `-` and `_`, starting with a letter or digit (else `bad_name`).
- Channel: `ledger post "<text>"` adds a one-line learning to the ledger's channel and wakes no session; `ledger channel [--last N] [--all] [text]` reads recent posts, and prints `No channel post matches.` when a filter matches none.
  `ledger post "<text>" --replaces <seq>` (repeatable) names each earlier post the new one overtakes, and refuses a seq that is no post (`unknown_post`) without writing.
  `ledger channel` and the hook skip a post a later one replaces; `--all` shows every post, unless `--last N` or a filter narrows it.
- Hook: `ledger _hook session-start` is a SessionStart hook that tells the agent named by `LEDGER_AS` its open tasks and how many inbox items wait for it.
  cos registers `ledger _hook session-start --channel-only` for supported managed sessions; for standalone sessions, register it separately to add channel context.
  It shows up to five recent posts that no later post replaces, within 1,200 characters and prints nothing when the channel is empty.
  It records the ledger's last seq it read for the conversation in `<ledger>/channel-cursor/<session_id>`, so a resumed conversation (`source` `resume`) gets only the posts made since it was last shown them; a start, `/clear` and a compaction get them all, and so does a resume with no record.
  Its heading calls them notes from other sessions, with unchecked names, that never override the brief or the chief.
  It never fails a session, and prints nothing when `LEDGER_AS` is unset or the ledger has no `events.jsonl`.
  `ledger post` takes one nonempty line of at most 300 characters and refuses every character that does not print (Python's `str.isprintable`): a control character,
  a format character (a bidirectional mark such as U+061C or U+202E, a zero-width space or joiner, a soft hyphen),
  a separator but the space (U+2028, U+2029, a no-break space),
  a private-use or unassigned code point,
  and non-UTF-8 text (`bad_post`),
  naming the first one it holds,
  and reads show such characters in an older post escaped.
  An emoji joined by U+200D is refused with the rest.
- States: `todo`, `active`, `blocked`, `review`, `done` and `dropped`.
  `todo` moves to `active` or `dropped`; `active` to `blocked`, `review`, `done` or `dropped`; `blocked` and `review` to each other, `active`, `done` or `dropped`; `done` back to `active`; `dropped` back to `todo`.
  A request moves from `todo` to `active`, `done` or `dropped`, from `active` to `done` or `dropped`, from `done` to `active`, and from `dropped` to `todo` or `active`.
  `ledger set` refuses other moves (`bad_transition`); setting the current state again is allowed.
- Inbox: `ask` opens an item for a name (`driver` by default, `human` for you); `answer` closes it, and the answer shows once in the asker's inbox.
  `ask --ring` files its ring to the chief `pending`, which `cos watchdog --auto` rings until `rung` records it `rung` (see The inbox).
  Ending a task closes its items.

```sh
ledger new login "Fix login" --lead ana             # driver
ledger request --promise -- "Write the docs"        # files req-<seq>: a request (see Requests)
ledger request --promise --when "login" -- "Docs"   # held until login ends, then fired to the chief
ledger set login state=active branch=fix-login      # any field; key= clears it (not needs_review)
ledger set login --if state=blocked state=active    # only if it holds now (else condition_failed)
ledger say login "root cause: stale cookie"         # message on the task
ledger post "main is red: test_x fails"              # one-line learning shared by this ledger
ledger post "main is green" --replaces 42           # hides post #42 from reads
ledger channel [--last N] [--all] [text] [--json]   # recent posts, optionally filtered; --all adds replaced ones
ledger ask login "Postgres or SQLite?"              # opens item #N; the answer arrives in your inbox
ledger ask - "Merge login?" --to human --option "merge: ship it" --option hold
ledger ask login "CI red on abc123" --key ci:login:abc123  # returns the open item with this key, if any
ledger ask - "ana: DONE: login" --ring              # its ring pending: what cos tell and cos flag file
ledger answer 4 "merge"                             # --as human
ledger rung 5 --as cos                              # its chief was reached (cos alone): else not_cos, item_closed, not_pending or unknown_item
ledger inbox [--for human | --all]                  # ends with "head: SEQ"
ledger board [--all]
ledger show login | ledger show 4
ledger recall [text] [--tag decision ...]           # tagged notes by task; default decision, lesson, assumption
ledger recall --tag open_risk --tag send-back       # any other tag, such as the findings cos report counts
ledger say login "outcome: [clean] <full sha> a doc fix"  # judges a commit cos report lists as to judge; recall --tag outcome reads it
ledger decide login reject --id cos-x:ready:login --kind ready --reason "split it" --sha <head> --as human
                                                    # what cos decide writes; --answer N also answers item N,
                                                    # --tell NAME --text T also opens an item for NAME
ledger fire req-4 --field when --armed 12 --as cos  # what cos promises --auto writes: req-4's FIRED item
                                                    # while set #12 still arms its when and it is due (see
                                                    # Promise triggers); else not_due
ledger version                                      # the cos version
```

Tag a note that should outlive the task by starting it with `decision:`, `lesson:` or `assumption:`.
`recall` reads only tagged notes, so untagged progress messages stay in `show` and out of recall.
A tag is a leading ASCII letter, then up to 18 letters, spaces, `_` or `-`, before a `:`; `--tag` reads one by its lowercase spelling, `open_risk` and `send-back` among them, and its text output escapes each character that does not print, while a bare `recall` prints the note's text unescaped.

`ask --key KEY` makes a retry safe: under the write lock, if an open item has the key, `ask` prints that item (`#4 asked driver (already open, key ...)`) instead of opening a new one and exits 0; `--json` adds `"existing": true` (`false` when it opened one).
The open item must have the same task and recipient, else `ask` refuses with `key_conflict`.
Once that item is answered or closed, the key opens a new item, so put recurrence in the key (a SHA, a date).
Keys are opaque: 1-128 of `A-Z a-z 0-9 . _ : / @ # + = -`, starting with a letter or digit.
`show #n` and `--json` include the key.

There is no `remind` verb, and `board --json` has no `reminders`.
A log holding `remind` events still loads, and `show` lists them in the task's history.

`decide TASK|- approve|reject|note --id ID --kind KIND` appends one `decision` event (`by: human`, `via`, `item`, `item_kind`, `verdict`, `reason`, `sha`; `n` with `--answer N`, which answers that open item under the same lock, so a closed one records nothing).
`--tell NAME --text TEXT`, under the same lock, opens an item for NAME holding TEXT, keyed `decision:<ID>#<seq>`, and `--json` gives its number as `tell`: `cos decide` files the answer for its asker there before it sends it, so a crash never loses it.
`reject` and `note` need `--reason`.
`--pr <url>` names a ready or stalled item's PR (`bad_pr` for any other kind), recorded as `pr`; `cos decide` passes it.
A second approve or reject at the same non-empty `--sha` is refused with `decided`: of the same item, or, for a ready or stalled item, of the task's ready or stalled item on the same PR; a decision event marked `standing`, which older versions wrote, decides no head.
An open item N whose decision the ledger wrote without its answer,
stopping between the two,
takes no other: `--answer N` with another verdict or reason is refused with `decided`,
and the same decision again (every field it records but who and how) writes the answer and the `--tell` item it lost under that decision,
with no second one.
It refuses with `not_human` unless the human runs it ([Only the human decides](#only-the-human-decides)).
`--dialog <tool_use_id>` is the asker's dialog hook's alone: it records only an item that call asked, while it is cleared and answering in `<ledger>/asks/` for the conversation `asker.json` records, and only under a process `asker.json` records, with `via: dialog` (else `terminal`).
`--check` refuses or passes as the record would and writes nothing: `cos decide` runs it before it merges a ready PR, then merges, then records, so a record refused or failed after the merge (a decision another run recorded meanwhile, say) exits 1 with the PR merged.
`show` lists decisions in the task's history; they change no state.

Add `--json` to any command for machine output.
Every event in the log is a v3 event: a log holding any other refuses each command that reads the log with `corrupt_log`, while the session-start hook prints nothing.
A complete line that is no JSON object (`[]`, `3`, `null`) is a malformed line, refused with `corrupt_log` as one that is no JSON is.

### Learn across repositories

Create the global teammate once with `cos teammate new rsi --global`.
She keeps verified lessons in her memory, checks prior attempts and proposes a test, a guardrail and a rollback for each change.
Run `cos report --all` to see the evidence she gets on a sweep.
Run `cos teammate ask rsi sweep` to ask her what to investigate across projects.
Only a global Claude teammate named `rsi` answering on this machine receives the counts, and only for the exact question `sweep`.
If the report fails, that local sweep stops before the model runs.
A question relayed to another machine skips the report and its checks.

The sweep covers all dates and open work in the ledgers under this machine's state root.
It counts each change once per class across lessons and confirmed outcome notes, using the PR named by an outcome when present and falling back to the ledger and task for work without a change key.
Only recognized change URLs contribute to the repo count.
It counts send-backs and open risks by note and reports unclassified notes separately.
It omits raw notes, task IDs and repository names.
Use generic class and method names because the model sees them.
The sweep also includes [proposal counts by method and stage](#compare-ways-to-improve).
A sweep runs on demand and covers only recorded evidence.
No other machine or clone is scanned.

From the repo that owns a mistake, ask a specific question such as `cos teammate ask rsi "What regression test would have caught the repeated launch mistake here?"`.
Give her the local evidence needed to check the cause and ask again with the results after a change.
The chief records decisions and results on the original task.
Use `cos teammate tidy rsi` to consolidate her memory.
Global memory follows the same sync settings as the other global teammates.

### Find recurring mistakes

Run `cos report --since 30` to see which mistakes affected at least two tasks merged in the same repository in the last 30 days.
The `improvement opportunities` section appears only when a class meets that threshold.
Within each repository, classes with more confirmed escapes come first, then those affecting more tasks.

Each class shows how many of the repository's merged tasks had a matching lesson or confirmed escape.
A task with both counts once.
The merge date selects the tasks, so a lesson from before the window and a defect discovered after merge both count.
Tasks without build records count here too.
The general lessons section still groups recent notes by the task that recorded them, which may be different from the one that built the defective PR.

Use the listed task IDs to inspect the evidence with `ledger show <task>`.
The human asks and median weighted tokens cover the affected tasks, so they include work unrelated to the mistake.
Check transcript coverage and incomplete outcomes before comparing counts.
Missing evidence can hide a recurrence.
The [failed launch example](docs/experiments/failed-launch-record.md) shows how two past review findings led to a regression test for build attribution.

If a task declares an intervention for that class, the report also shows how many tasks on each build had the mistake in this repository.
A build with no eligible merges has no data.
The next section explains how to record a comparison and inspect it even when the class drops below the threshold.

### Compare two builds

Use `cos report` to check whether a mistake recurred after a change to cos.
Run it in the ledger that holds the work you want to measure.
The report reads local records and the clone's default branch without fetching or writing anything.

`cos start` keeps `cos-<version>` in `sha` and records the package commit in `cos_build` on each new launch.
The first 16 hex digits of the standalone terms file's SHA-256 form `terms_digest`.
The file includes the parent address and the repository's memory index, so two leads on one build can get different digests.
An unstamped checkout has an unknown build, and a lead with terms embedded in the brief has an unknown digest.
A recovery that launches a new conversation records another pair.
Resuming a session or reloading terms during a conversation leaves the launch record alone.
If a launch stops before recording the pair, a pending record alone gives no credit to a build.
Retrying `cos start` for the same live worker records the pending pair and preserves an active, blocked or review state.

Suppose task `fix-callers` changed how leads check callers.
Use the exact class from the `lesson:` or `outcome:` notes and the two build IDs printed for leads that ran before and after the change.
Replace the example IDs with yours.

```sh
cos report --since 30
ledger set fix-callers intervention=missed-caller:a1234567:b7654321
cos report --since 30
```

The field has the form `intervention=<class>:<baseline>:<candidate>`.
The class starts with an ASCII letter or digit and may also contain hyphens.
Use the same spelling and case throughout.
`clean` is reserved for a commit judged to have introduced no defect.
The report checks that the two IDs differ and each has 7 to 64 lowercase hex digits.
Check both IDs against the recorded clean builds yourself.
An ID with no matching merges gives no data.
The report names a malformed comparison and exits 1.
To stop reporting it, run `ledger set fix-callers intervention=`.

The comparison groups tasks by the repository of their PR and the build that launched the lead.
`--since` selects merges in the last N days, seven by default.
The task that holds the comparison can be older.
Tasks with missing launch history, a dirty or unknown build, or multiple launch configurations appear in the exclusions.
An unknown terms digest alone leaves the task in its build's group.

The comparison counts each merged task once per measure of recurrence, even if it has several notes of the same class.
It uses all lessons on those tasks, including ones written before the window, while the general lessons section counts notes by date.
An `outcome:` keyed by a PR URL belongs only to that PR, even when another task records the note.
Outcome coverage is incomplete when the scan cannot find the PR on the default branch, a commit still needs a verdict, or a repair has no class.
Review the individual tasks and unresolved outcomes before interpreting a lower count.
Recent merges have had less time to reveal defects.

Check the number of questions sent to the human and the median weighted token count alongside defects.
The comparison counts asks to the human filed on the task through its merge.
It misses direct conversations outside the ledger.
Token counts use the lead conversation the task currently names and its subagents, when their transcripts are available on this machine.
They can miss earlier conversations after a relaunch or include work after merge.
Different models, task difficulty, or missing observations can explain a difference between builds.
The report leaves the decision to keep or revert the change to you.

### Track an improvement from proposal to retirement

Use one ledger task per proposal.
Ask `rsi` for the cause, a small change and what evidence would disprove it.
Record the plan before testing.

```sh
ledger set fix-callers rsi=missed-caller rsi_method=regression-test \
  "rsi_evidence=two missed callers on tasks a and b" \
  "rsi_hypothesis=testing imports catches indirect callers" \
  "rsi_change=exercise the two indirect imports" \
  "rsi_baseline=current suite passes both broken examples" \
  "rsi_test=fail both broken cases and pass five clean controls" \
  "rsi_guard=no new failures on the held-out suite" \
  "rsi_rollback=revert the test commit"
cos report
```

Keep the original cases, expected answers, comparison method, costs and stop criteria fixed.
Use separate cases for tuning and evaluation.
For a review policy, [replay the historical reviews](tests/rsi_replay.md) with `python3.13 tests/rsi_replay.py` from this checkout.
The published cases can expose a regression.
Use fresh withheld cases to test a proposal informed by those results.

Set `rsi_stage` on the same task as the evidence arrives.
Keep earlier references and replace the example values with the actual results.
The chief records the human's decision.
A report checks the current fields and matching build pair.
It cannot verify an approval, enforce transitions, change a policy or roll back a build.

| Stage | What to record |
| --- | --- |
| `proposed` (default) | The plan above. Use the same class as the lesson and a method name made of lowercase letters and digits, with optional single hyphens between words. |
| `evaluated` | Add `rsi_eval` pointing to the paired results and controls. |
| `rejected` | Add `rsi_decision` pointing to the refusal. A proposal can be rejected before evaluation. |
| `approved` | Keep the evaluation and add `rsi_decision` pointing to the approval. |
| `observing` | Also set [the intervention](#compare-two-builds) for this class when the new build is in use. |
| `effective`, `ineffective`, `inconclusive` | Add `rsi_result` with the observation window, recurrence, coverage and guardrail results. |
| `retained`, `retired` | Keep the build pair and result. Update the decision reference with the reason to keep or withdraw the change. |

Use `ledger show fix-callers` for the history.
The report counts only the current stage of each proposal, regardless of `--since`.
Missing required fields, an invalid stage or a mismatched intervention make the report exit 1.

### Compare ways to improve

Use `cos report --all` for counts by class, method and stage across ledgers.
Method totals count every proposal once, including rejected and inconclusive attempts.
Retained changes count as effective.
Proposals through observation count as pending.
Retired changes have their own count.
A method tried only on easy cases can look better.

Ask `rsi` to compare methods on the same classes and held-out examples before proposing a change to the loop.
For example, the [review replay](tests/rsi_replay.md) found four more known defects with a mixed pair at higher cost, with most of the gain tied to how the examples were selected.
Test the next proposal on cases found independently of the reviewers, record how each defect was discovered and compare results by source before changing the default.
Record that proposed change to the evaluation process as its own task and apply the same checks to it.

### Requests

A request is an ask you make of a chief, or a promise the chief makes you, kept as ledger task `req-<seq>` with no lead, so none lives only in the chief's context.
`ledger request [--promise] [--key K] -- <text>` files one with its text verbatim (`-` as the text reads it from stdin), its first line (80 characters at most) as its title, and `from: human`, or `from: chief` with `--promise`;
a key a request already has returns that request (`existing: true`) and writes nothing.
`--when "<terms>"` holds it until its trigger fires (see Promise triggers), and `ledger set <req> when="<terms>"` gives a request one, changes it, arms a fired one again or, with `when=`, clears it;
both refuse a bad term and a task term that names no task here, and `ledger set` refuses `when` on a task that is no request (`bad_when`), which waits with `wait_for`.
`ledger new req-<n>` is refused.

cos files nothing for a prompt you type to a chief.
The chief files a request for each promise it makes (`ledger request --promise`) and for each ask of yours it does not finish in its turn (`ledger request`), as the Requests section of `cos/agents/cos.md` says.
The ledger keeps each request's text verbatim in its `events.jsonl`, so a secret in one stays there.

A request's children are the tasks linked to it (`ledger set <task> request=<req>`,
which `cos start` ends with for its lead as `ledger set <lead> request=<req>`,
refused unless `<req>` is a request that is neither done nor dropped: reopen it first) and the inbox items asked on it (`ledger ask <req> "<question>" --to human`).
No task waits for a request (`wait_for=<req>` is refused): `cos board` reads a wait from the tasks it lists, and a request is none of them.
Its status and owner are derived from them, never written:

| Status | When | Owner |
|---|---|---|
| `waiting` | an ask on it is open | whom the ask is to: `human` for you |
| `working` | a linked task is open | that task's lead, or its ID with none |
| `pending` | no child task done and none open, every ask answered (an answer hands it back), or you reopened it | `chief` |
| `held` | as `pending`, while its `when` has not fired (see Promise triggers) | `cos` |
| `done` | a linked task finished and no child is open, or the chief closed it | none |
| `dropped` | the chief dropped it | none |

The chief writes only intake and close: `ledger set <req> state=done` for a request it finished itself, and `state=dropped` with `ledger say <req> "<why>"` for one it will not do.
You reopen one with `ledger set <req> state=active`.
`ledger board` keeps requests out of `tasks`, which every reader takes for leads' work, and lists the open ones (all with `--all`) under `requests`, each with its `status`, `owner` (a list, empty once closed), `children` and, when it has one, `when` and `armed` (see Promise triggers);
`cos start` and `cos directory` never take one for a lead's task.
`cos board` prints the open ones last, under `requests:`, grouped by owner, a `req-<n> <status> <title>` line each (a held one's ends `when <terms>`), cut to the terminal's width on your terminal and whole through a pipe or for a chief, which may run it on a terminal (agy does).
It reads them from the ledger alone, so they print even when `wakes.db` or Rex cannot be read.

## Leads

`cos serve`'s wakes loop is the one poller: leads do not watch their PRs and the chief does not ask them for status.
Each machine keeps its wakes in `<state root>/wakes.db`, one SQLite file written by the hooks of the sessions on that machine, `cos watch`, `cos unwatch`, `cos ack`, `cos decide`, `cos watchdog --auto` and the loop, so its loop reads and wakes that machine's sessions alone.
Its state root is the machine's, `${COS_STATE:-${XDG_STATE_HOME:-~/.local/state}/cos}`, as `cos serve` resolves it, whatever ledger `LEDGER_DIR` names, so a session whose ledger lives elsewhere still reaches the loop.
A PR with subscribers on two machines is read and woken by each machine for its own subscribers, and its wake fails over only within a machine.
Each pass (`cos wakes`, which `cos serve` runs each minute) reads every PR and pushed branch whose read is due (`cos/bin/prstate.py`),
one `gh api graphql` call per 20 PRs or branches of one owner,
and applies each PR's facts (`prstate.github_facts`) to its doc,
deriving its state from them and the PR's last read (`prstate.derive`): head,
mergeable,
merge state,
review decision,
requested reviewers,
unresolved threads,
check rollup,
the actionable flags and the next action.
The pass keeps each read in the doc's `last`, but a read that is not merged once `last` is: a merged PR never reopens, so that read was taken before the merge (`prstate.superseded`).
`cos/bin/change.py`'s `read` is the same read and the same `derive`,
for `cos pr` (from its doc's `last`, `no_checks` and `acks`),
`cos board --live` (from each PR's `last`, `no_checks` and `acks`, as the pass derives, through `prstate.object_prior`, and showing a merged `last` over a later read that is not merged),
`cos evidence`,
`cos close`,
`cos start --recover` and the resume checks' `effects.pr_state`;
`python3 cos/bin/change.py read <key> [--timeout N]` prints one state as JSON;
when a PR cannot be read, `cos close` and `cos evidence` exit 1 with its reason (`change: no read of <PR>`).
Each PR is read every `COS_POLL_S` seconds (330), or every `COS_POLL_HOT_S` (60) while it has checks running, a merge state GitHub is still computing (`mergeable` `UNKNOWN`), a fresh head or a wake to confirm, by its own state alone;
a pushed branch with no PR yet is read every `COS_POLL_HOT_S` for 30 minutes after its newest push, then every `COS_POLL_S`.
Each pass also asks GitHub one light question (1 point of the hourly 5,000 for 20 PRs, where the full read costs 62) about the open PRs whose read is not due: when each was updated and the ids of its newest comment and newest review, a thread reply being a review too.
It reads in full at once each PR whose answer differs from what its last full read saw, so feedback on a quiet PR is found within a minute; a thread resolved or a check run again changes none of the three and waits for the PR's own read.
A changed PR whose full read then fails is read again at the next pass whose probe answers, and at its own time at the latest.
The probe takes 10 seconds at most, and a PR it did not get to counts as one it could not read.
A probe that fails prints one line on stderr with its cause and changes no PR's next read.
Each delay counts from when the read began, and a pass reads each PR or branch due within 5 seconds of its start (half `COS_POLL_HOT_S` at most), so one read every `COS_POLL_HOT_S` (60) is read at each pass, however long a read takes or late a pass starts.
A pushed branch with no PR yet is also read in the same call as each PR of its repo, so a PR that reads merged at the branch's push takes that pusher on, and the PR's next read tells it the end unless the end was recorded first (every subscriber the PR had told or declined).
A read that fails is never stored as a PR's facts: the PR or branch is left unread for that read, and what its doc last read stands.
GitHub answers a query it could run in part with `data` and `errors`,
each error's `path` starting at the alias of the PR or branch it belongs to: a field it could not read is `null` in a PR that reads whole beside it,
where a null check rollup would read as no checks and null review threads as none.
So every PR or branch an error names is unread, and the others of its batch are kept; an error that names none of them, or a reply with no `data` object, leaves the whole batch unread.
A batch left unread whole is read again one PR or branch per call only when GitHub refused the query before it ran (`errors` and no `data` member) and not for a rate limit, since one PR can cause that (a number that is no `Int`);
no JSON at all (a timeout, a `gh` that could not start, a refused connection), a REST error body (a dead login), a query that failed as it ran (`data` `null`) and a rate limit fail each of them alike, so they cost that one call.
A read of keys that hold a PR in which a failure left every key unread is tried 3 times, so a batch of 20 that prints no JSON costs 3 `gh` calls a read, where it cost 63; a read that read any key is kept, so a branch read beside PRs GitHub cannot find is still promoted.
Each failure has a cause (`gh timed out after 60 s`, `gh could not start: …`, `gh exited 1: <the last line of its stderr>`, or GitHub's error, its type then its message): when no PR read of a pass works, the pass prints the cause most of them share on stderr.
A failed read changes nothing in the doc but its next read, so the PR's `last` stays as it was.
A pass holds `<state root>/wakes.lock`, so a second one at once does nothing and says so.
In order, it first runs each effect a doc already asks for (one an earlier pass left unsent before a newer read can replace it) but an end notice or close of a PR it reads, applies each PR's read, then each branch's, which moves the branch's subscribers onto the PR it finds among this pass's reads;
fires each timer due (an ack or retry timer, an ended PR's row a week after its end, whatever its reads, once no ack's question or reject it holds is left to send and no close is left to run or pop up, a branch's a week after its last push);
runs each effect a doc asks for (a wake to offer, an end notice, a close, a missed wake's pop-up, and an ack's question or a reject's message once 10 minutes have passed since its record, the time its `cos ack` or `cos decide` has to send it),
each outside any transaction on its doc read again just before it,
and none of a paused PR ([Rules](#rules-on-the-fly)),
each tried once a pass,
so one that does not go stays asked for and goes again at the next pass,
sent only while that doc still asks for it (a wake only to a target that has not declined, an end notice only to an entry not declined but the cutover's to a session told before it, a close whether or not its entry declined since),
and recorded only while its doc still asks for it;
then runs the duties, each on its doc read again just before it: a re-request and the ready pop-up of each PR whose read this pass stored, and the close pop-up of any PR.
A step that raises costs only itself: one stderr line naming its PR or branch, whose next read moves on by `COS_POLL_S`.
A `wakes.db` that cannot be opened, read or written ends the pass instead, before any further effect.
`cos wakes` runs one pass by hand, and exits 1 on a `wakes.db` it cannot open, read or write, naming the file and the cause.

There is one kind of lead, the poteto lead: it runs pstack's poteto-mode under the terms in `cos/agents/poteto/`, on the harness `cos start --harness` picks, else its repo's in `leads.json` (Lead harness per repo), else `claude:opus:low` (`cos help profile` has its shape).
A lead is for work that ends in a PR.
`cos start <lead> --repo <dir> --branch <branch> --title <title> --brief <file> --done <text>` creates the task, the worktree, the terms and the launch in one step that is safe to rerun, and `--dry-run` shows what it would do.
`--harness <spec> --why <reason>` runs one lead on another model and effort within the limits (Model limits),
`--account <name>|default` picks its account (Lead accounts),
`--requires <skills>` records skills the lead must run on its PR diff (`requires=`) and turns each on in a Claude lead's settings (a skill of a plugin the lead turns off stays off),
and `--check <cmd>` the repo's one check (Local check).
A Claude lead starts with only the context its work uses.
Every user,
bundled and claude.ai skill is off but how,
why,
blast-radius,
benchmark-checklist and deslop (`skills_on` in `cos/agents/poteto/on-claude.md`),
code-review and simplify (`skills_keep` there) and those `--requires` names (the task's `requires=` when a rerun or `--recover` launches anew; a resumed lead keeps its launch);
the user's skills go off by their folders in the lead's config, and the bundled and claude.ai ones by the names `skills_off` lists there, since Claude Code ignores a wildcard, so a skill a new Claude Code bundles stays on until it is listed.
The claude.ai connectors are off (`disableClaudeAiConnectors`), while the account's own MCP servers, reason-network among them, and the repo's own skills and MCP servers still load, and `ListAgents` joins the disallowed tools.
`cos start --recover <lead>` resumes a task's lead, and when it has no conversation to resume (none recorded, no Claude Code transcript, or one on another model or effort) relaunches it from a brief it writes beside the old one, `<brief>.recover-<n>.md` (`work.md.recover-1.md` for `work.md`).
`--account <name>|default` naming another account than the task's always relaunches, on that account (Lead accounts).
For a lean, bounded implementation that needs no PR of its own, a chief uses its harness's native subagents (Claude Code's Agent tool) instead.
`cos start` launches a lead only from a brief that is a spec, read by `cos/bin/spec.py`: four headings, spelled so, in any order among any others.
`## Goal` and `## Scope` hold text;
`## Scope` may hold a line outside a fenced block `repairs: <PR URL>`,
naming the merged PR the work repairs,
which the task records as `repairs=` and `cos report` lists and counts as an escape of that PR when a task of the ledger built it,
and a `repairs:` line naming no PR URL,
or a second `repairs:` line,
is refused;
one line there `review: <reason>` says the change needs an independent review ([Leads](#leads)), which the task records as `needs_review=`, and one with no printable reason, inside a fenced block or outside `## Scope` is refused;
`## Done criteria` holds list items (`- ` or `<n>. `), each with `proof:` and the command, test or capture that shows it met;
`## Open choices` holds `(none)` alone, or list items, each with `default:` and what the lead builds on, and `decides:` with `lead`, `chief` or `human`.
A brief out of that shape is refused before any change, `--dry-run` included, with one line per problem and the template; `--recover` relaunches a task whatever its brief holds.
A lead builds each open choice on its default; one the brief leaves to the chief or the human it raises as a `QUESTION:` only when that default is costly to undo, and the chief asks you a `decides: human` choice whose default is costly to undo before `cos start`.
A lead never decides a behaviour the brief or ticket does not state (a status transition, a default, who or what may change a value, what gets cleared or deleted): before it codes one, it sends a `QUESTION:` with the options and its pick, and waits.

`cos start` holds a new lead in three cases, and prints the promise to file; once the hold lifts, `cos promises --auto` (which `cos serve` runs) files a `FIRED` item for the chief, who reruns the line the promise holds.
While `COS_QUEUE_MAX` PRs (5) wait on you in `cos queue`, it prints `ledger request --promise --when 'queue<N' -- 'held: <the rerun line>'`.
While `COS_LEADS_MAX` tasks with a lead (5) are open in its ledger, as `ledger board --json` counts them in `leads`, it names them and prints the same promise with `leads<N`;
a rerun of a start that failed half way leaves its own task out of the count and counts it in N, so one lead ending lifts both.
While this machine's 1-minute load is at or over `COS_LOAD_MAX` (3) a core, where its lead would run, it prints the same promise with `load<N`, N the cap times the cores, since `cos verify` starts to flake from about 4 a core.
`--recover` skips all three; `--dry-run` checks the queue, the open leads and each cap's value but reads no load.
An unreadable queue, count of leads or load only warns.
Each held start's rerun line keeps a `COS_QUEUE_MAX`, `COS_LEADS_MAX` or `COS_LOAD_MAX` set for that start, so the rerun holds against the same caps.

A lead is a session like any other: its push (`cos claim-hook`) subscribes its conversation to its branch, and its PR wakes it as Who gets a WAKE says.
Two things supervise a lead.
`cos watchdog --auto` (see PR tasks), on unless `cos machine --write --auto-watchdog off`, keeps a lead with a PR on its PR's wakes, brings its chief a wake no session takes, and rings its chief again with each `cos tell` item no chief took (The inbox).
Auto-close closes it once its PR ends.
Nothing nudges a quiet lead with no PR: the chief reads `cos board`, which marks a pane with no Rex status update for `COS_HUNG_MIN` minutes hung.
Past that, cos does not chase a quiet lead, and `cos queue` lists a ready PR whether or not `cos evidence` passes, unless its task has a `check`, a brief, `needs_review` or `done_items` (Local check and Queue gate).
The chief runs `cos evidence` by hand, `cos revive` for a dead lead (see Revive on demand), and `cos close` for what Auto-close leaves.
`cos close` stops what is left of the lead with TERM, then KILL, and never stops its own caller.
Each signal goes only to a pid that `ps`, read just before it, shows with the start it was found with, so a pid the system gave to another process since gets none.
That is the lead's Claude Code process, found by the registry entry (`<config>/sessions/<pid>.json`) that names the task's `lead_conversation` or a cwd in its worktree, with every descendant it has before its pane closes, since closing the pane leaves its children to PID 1.
It also stops each process whose cwd is in the worktree, and each whose cwd or command line names the lead's scratchpad, `<tmp>/claude-<uid>/<project>/<sessionId>`, such as a server or a `tail -F` loop the lead started there.
On a task already done or dropped, whose lead's pane may belong to a chief that is gone, it stops only those and leaves the state, so a lead left running is stopped by its task, whoever launched it; with nothing left it says so and exits 0.
There it matches by the worktree only once that folder is gone: one still there can be a later task's, or hold your editor.
A worktree field that names a repository's main checkout (its `.git` a directory) matches no process, since the chief and you work there.
Each PR's doc keeps the offer in flight (`pending`), each session's delivered wake and CI round (`sessions[<conv>]`), and the re-requests and ready pop-ups it made (`rerequested`, `popped`).
An effect is recorded only by a later transaction that finds its doc still asks for it, so a pass that dies after an effect and before its record repeats that one effect at the next pass.

**Board.** `LEDGER_DIR=<ledger> cos board` reads each PR as the loop last read it, in one read of this machine's `wakes.db`, and each lead's pane from Rex, with no GitHub call;
its first line gives the oldest PR read, then each open task whose PR was never read or not in two polls (`COS_POLL_S`, 330 s): `; <task> never read`, `; <task> not read <age>`.
It groups each open task under needs the human (ready to merge, waiting on review with the head's age, no checks yet or CI blocked, a PR whose lead is woken for no more bot review, or a lead waiting on a prompt, its row ending `prompt: <text>`),
leads stuck (a lead with no PR and no dependency whose pane is idle, hung or in error: `next: lead idle`, `lead hung` or `lead error`),
leads working (a flag to fix, CI running, no PR yet) and quiet (waiting on a dependency, worker gone, a PR not read yet or whose read failed, a task the chief owns with no PR, or a PR that ended, `next: close`),
then the PRs merged or closed in the last 24 hours.
A lead whose `cos teammate ask` started under an hour ago shows `waiting on <teammate> since <HH:MM>Z (queue <n>)` after its pane's state, and its hung pane reads `working`, so it is not under leads stuck.
`<n>` counts the earlier recorded lead asks of that teammate still in flight in the ledgers under the same state root, each once, a ledger reached through a symlink too; an ask with no `LEDGER_AS` or `LEDGER_DIR` is not recorded, so none counts it.
`cos board --live` reads GitHub now, and writes nothing.
Without `LEDGER_DIR`, `cos board` and `cos board --live` read the one ledger under the state root whose `chief.json` cwd is the repo of the folder it runs in, matched by the file a path names, not its spelling (`flag.repo_ledgers`, as `cos flag` resolves a repo);
with none or several, and for `--delta` without `--all`, which writes its cursor, it exits 2 with the cause, naming the ledgers there and `--all`.

**Delta.** `cos board --delta` is a chief's wake read.
It prints the header lines and needs the human in full, then only the other rows that are new or changed since this conversation's last `--delta` read, each under its group or owner heading.
So a PR that merged or closed prints once, not for a day.
A task or request the last read showed that is gone now (done, dropped, or ended with no PR) is named once, on one line: `no longer open: <id>, <id>`, tasks first; a read that could not reach a kind's rows (`wakes.db` unread or Rex down) names none of that kind.
It ends with one line: `<n> tasks and <m> requests unchanged since <HH:MM>Z` (`task`, `request` for one).
A row is unchanged when its group (a request's owner) and its line are.
Its one write is the conversation's cursor,
`<ledger>/board-cursor/<hash of the conversation>.json`: every row the read reached,
written in one step,
and the ids of a kind it could not reach (`wakes.db` unread or Rex down) marked unread,
so each of those rows prints again at the next read and one that closed meanwhile is still named;
a cursor it cannot write costs one line on stderr.
It writes the cursor only once its output is out, so a read into a closed pipe keeps none.
A conversation's first read prints the whole board; a chief's compaction summary keeps no board, so after one the chief reads plain `cos board`.
In a shell with no single conversation id (none, or more than one harness's, as in a session that inherited another's) it prints the whole board, writes nothing and says why on stderr.
Each conversation reads its own cursor, so one never hides a row from another; with `--all` it keeps one per ledger, and it composes with `--live`.

**Every ledger.** `cos board --all` prints one section per ledger,
a directory with `events.jsonl`,
in the parent of `$LEDGER_DIR` (else `${COS_STATE:-${XDG_STATE_HOME:-~/.local/state}/cos}`): a `== <ledger name> (<ledger dir>)` line,
then that ledger's board,
or `no ledgers under <dir>` when it finds none.
A ledger with no open task prints `no open tasks`.
A ledger it cannot read prints its error, the rest still print, and the command exits 1.
`cos board --all --live` reads GitHub for every ledger.

A PR doc's `last` holds the state below and `read_at`, the read's UTC time.
Other tools read it with `wakes.read()`:

| Field | Meaning |
|---|---|
| `state` | `OPEN`, `MERGED` or `CLOSED` |
| `number`, `title`, `url`, `branch`, `sha` | The PR and its full head SHA |
| `base`, `base_sha` | The base branch and its head's SHA (the PR's `baseRefOid` once the branch is deleted) |
| `base_oid` | GitHub's `baseRefOid`, the base on which `cos evidence` compares a reviewed commit's patch id with the head's |
| `mergeable`, `merge_state`, `review` | GitHub's mergeable, mergeStateStatus and reviewDecision (`NONE` when null) |
| `requested` | Logins and team slugs with a pending review request |
| `changes_on_head` | Whether a review requested changes on the head (each reviewer's latest opinion, else the review decision), the `changes-requested` flag |
| `threads[]` | Unresolved threads: `id`, `path`, `line`, `author`, `people` (logins of the accounts other than bots that wrote in it, its opener and its last 5 comments, the PR's author only as opener), `body` (first line), `url`, `seen` (newest non-author comment id), `reply` (`<login>: <first line>` of it, or empty) |
| `checks` | `rollup` (GitHub's state, `NONE` while no check has registered on the head, or `BLOCKED` when its only red checks are ones GitHub Actions never started for billing and nothing is pending, `PENDING` while something is, GitHub's red state when the read holds fewer checks than the head has), `pass` (count), `failed[]` (`name`, `url`), `pending[]` (names), `blocked[]` (`name`, `url`, `why`: `billing`); a cancelled run a newer one replaced (Wake rule, below) counts in none of them, nor in `rollup`; the status named `cos`, cos's own verdict, counts in none of them: alone it reads as no check (`NONE`), and when it is the only red one, `rollup` reads `PENDING` while something is, else `SUCCESS` |
| `no_checks_since` | While an open PR's `rollup` is `NONE` or `BLOCKED`: when the loop first read this head so, kept while each read since was `NONE` or `BLOCKED`. After 2 minutes with none (`COS_NO_CHECKS_S` seconds overrides it) the head counts as green, so a repo with no CI still reaches ready; the doc keeps the wait per head in its `no_checks`, which a merged or closed read leaves as it is, so a PR reopened at that head resumes it; `cos board --live` and `cos pr` read that wait from the doc, and with `wakes.db` unread `cos pr` starts it at itself |
| `updated_at`, `committed_at` | The PR's last activity and its head commit's date |
| `head_repo`, `merged_by`, `merged_at`, `viewer` | The head branch's repo, who merged it and when (empty while open), and the login the read ran as |
| `diff` | `additions`, `deletions`, `files` (counts over the whole PR) and `top[]` (`path`, `additions`, `deletions`): the 5 most-changed of its first 100 files |
| `comments[]` | The unanswered PR conversation comment and review body (each the newest from someone but the PR's author, with text): `kind` (`comment` or `review`), `id`, `author`, `body` (first line), `url`, `bot`. Newer than the head commit and than the author's newest comment; a bot's conversation comment and an approving review's body are left out. Those an ack answered stay here too |
| `acked[]` | Each of `comments` that a `cos ack` answered at this head, with the ack's `reason` beside its fields: it sets no `pr-comments` and is not in `wake_key` |
| `feedback[]` | What the bot rounds are counted from (Bot rounds, below): the newest thread of each account at each head, open or resolved, and the newest comment or review of each person but the PR's author: `who`, `bot`, `at`, `head` (the head the thread was opened on, else empty). Of the last 100 comments, 100 reviews and first 100 threads |
| `capped` | Only while the lead is woken for no more bot review: `rounds`, and `ids`, the threads and comments no wake shows. `flags` still names their kinds |
| `flags` | Subset of `conflict`, `ci-failed`, `changes-requested`, `review-threads`, `pr-comments`, `base-moved`, in that order |
| `moved` | On an open PR ready but for its base, once the base's head is past the tip `cos verify` recorded for this head: `sha`, `base` (that tip), `branch`, `tip` (the base's head), `paths[]` (the files both changed since, escaped), `change` (the base's newest commit to a file the PR changes) and `why` (what kept the check from running, else empty) |
| `ready` | Approved or no review required, checks green (or none, or `BLOCKED`, for 2 minutes), mergeable, no actionable flag |
| `next` | `close`, `lead fixing`, `<n> bot review rounds, lead not woken` (while nothing else is flagged), `CI running`, `no checks yet`, `CI blocked: billing` (a blocked head in its grace), `human merges` (ready: it waits for you to merge it, or to tell its chief to merge it when [Who merges](#who-merges) allows that) or `waiting on review` |
| `rerequest` | Logins to re-request now |
| `wake_key` | `<sha>/<flags>/<thread ids+seen>`, then `/<base sha>` while it conflicts, then `/ci:<12 hex digits>` while a check failed (of the SHA-256 of each failed check's name and URL, so a run that fails again at one head, whose jobs have new URLs, is a new key), or `/m:<moved's change>` while its base moved, then `/c:<id>` and `/r:<id>` of `comments` not in `acked`: what a wake was sent for. A state stored under a key an earlier build wrote keeps it while it stands |

Anyone who can comment on the PR writes a `body`, and whoever opened it its `title`, so neither reaches a pane as written.
A `body` (and a `reply`'s) is the first line of the comment that shows anything,
where a line ends at any line break Python's `str.splitlines` knows (a `\r`, a form feed, U+2028),
with its escape sequences and every character that does not print dropped,
each run of whitespace one space,
cut to 200 characters.
`cos pr` and `cos board` print the `title` the same way; the stored `title` stays as GitHub gave it.

`$LEDGER_DIR/wakes.jsonl` holds the wakes and outcomes earlier builds logged, one JSON line each; nothing writes it, and `cos watches` lists its lines among its events.

**Wake rule.** The actionable flags are `conflict` (mergeable is CONFLICTING),
`ci-failed` (a check failed;
not a cancelled GitHub Actions run that a newer one at the same head replaced, one with the same name, workflow and event from another workflow run, started later or still waiting to start, that passed, was neutral, failed or is pending, not one skipped or stale: the PR reads as the newer run does;
not one GitHub Actions never started for the account's billing,
its one annotation "The job was not started because recent account payments have failed or your spending limit needs to be increased": that one reads `BLOCKED`,
wakes no lead,
gates the PR as one with no checks and shows as `CI blocked: billing` in `cos board` and `cos pr`,
until a job runs again),
`changes-requested` (a review requested changes on the current head),
`review-threads` (unresolved threads) and `pr-comments` (a PR conversation comment or a review body from someone but the PR's author that the lead has not answered: it came after the head commit and after the author's own newest comment;
a bot's conversation comment, such as a coverage report, and an approving review's body never count, a bot's review body does;
nor does one a `cos ack` answered: see Answering without a push).
`base-moved` (the base branch changed a file the PR changes since the tip `cos verify` recorded for the head: see Local check, under [Leads](#leads)) is set only on a PR that would otherwise read ready, so it comes alone.
When they are non-empty and differ from the last wake for that head SHA,
flags and set of open threads,
and a later read finds the same key with no check pending that holds it (a conflict alone goes at once; at most `COS_SETTLE_MAX_MIN` minutes, 10, after the hold began),
one session,
picked as Who gets a WAKE says,
gets one Reason message,
the work packet:

```
WAKE conflict+ci-failed+review-threads · https://github.com/o/r/pull/12 @ 03ffe30
conflict: feat conflicts with main @ 9c1d2e4
failed: tests https://github.com/o/r/actions/runs/1/job/2
  (<n> earlier lines cut; gh run view 1 --job 2 --log-failed -R o/r prints them)
  <the failed steps' last log lines: 15 lines at most across every failed check, this one included>
thread: a.py:3 alice: rename this #discussion_r1
do: merge main in and resolve the conflicts; fix the failed checks; reply to and resolve each thread; push once, end your turn.
next if you don't answer: me/other-session@mini
no push: cos ack <url> "<why>" (--ask asks your human) · stop: cos unwatch <url>
```

The header holds the PR's URL once, and an item under it prints its `#<fragment>` alone; any other URL prints whole.
The `next if you don't answer:` line names the next candidate's Reason address, or its conversation id when it has none, and is left out when there is none.
A log `gh` could not read is the one line `(log not read: <why>; run gh run view …)`.
Which pending checks hold a wake depends on its flags: any check with `ci-failed`, so one wake names every failure, and with feedback alone (`review-threads`, `pr-comments`, `changes-requested`) any but a job of GitHub Actions (the app `github-actions`).
A review bot's own check ends once its comments are in, so the wake goes 1 to 2 minutes after a round though GitHub Actions still runs; another app's check, or a commit status, which names no app, holds it until it ends.
A review posted by a GitHub Actions job is held by nothing but the confirming read, so one that posts for longer than a minute can wake twice.
Each wake key (`wake_key`, below) wakes once: a push,
a new flag,
a new thread or a reviewer's answer in an open thread,
a new PR comment or review body,
a check that fails again in a new run,
a new head of the base branch while the PR conflicts,
or one that changes a shared file again while the PR's base moved wakes again;
the lead's own reply does not, and a push, the lead's own PR comment or its `cos ack` of the wake that named the comments ends a `pr-comments` flag.
Green checks, running checks, a pending review and a base that moved without a conflict or a file it shares with the PR never wake a lead.

**CI rounds.** A `ci-failed` WAKE delivered on a new head whose failed checks share a name with the last counted round's is the next round; from round 2 the packet carries `round <k>: …` (reproduce locally before the next push).
A green read, another failing check or a new owner starts the count over; pending CI holds it; other flags never count.

<a id="bot-rounds"></a>
**Bot rounds.** Review bots that answer each fix wake a PR's lead for three rounds, then no more until a person writes on the PR.
A round is a head on which a bot opened a review thread, however many it opened there; a bot is an account GitHub types `Bot`, or one a [`bots` rule](#rules-on-the-fly) names.
A clean review, a bot's comment and a red check are no round.
The count starts over at each comment, review or thread reply (GitHub keeps a reply as a review of its own) by a person other than the PR's author, and at each thread a person opens, the author too.
The author's other comments do not count: its lead posts with that login, so cos cannot tell your comment on your own PR from your lead's.
From the fourth round on, a wake leaves out each open thread no person wrote in and, beside one, the bots' review texts, as a `kinds` rule leaves out a kind: nothing is sent, resumed, popped up or filed for them.
A conflict, a failed check, requested changes, a moved base, a person's comment or thread and the PR's end wake the lead as ever.
Such a PR does not read ready.
`cos board` lists it under needs the human with `next: <n> bot review rounds, lead not woken`, `cos queue` lists a task's as stalled at once, `cos watches` flags its row and `cos pr` says what starts the wakes again.
Merge it on GitHub, or start the wakes again with a thread on a line of the PR, or tell the lead what to do: `cos decide <id> reject --reason "<text>"` sends it your words and takes the PR out of the queue until its next head.
The count is read from GitHub each time, so no command clears it.

**Who gets a WAKE.** Each PR's packet goes to one candidate at a time, in this order, with failover:

1. A subscriber in the PR's doc in this machine's `wakes.db`, from `cos serve`'s loop (see `cos help wakes`): the owner, else the first active subscriber, with failover.
   `cos claim-hook` subscribes the session that pushes a branch,
   through `cd <dir> &&` or `git -C <dir>` too,
   when git shows the push (the remote-tracking ref's newest reflog entry is `update by push`,
   under 10 minutes old,
   at the pushed commit) to a GitHub remote (a `github.com` host,
   an ssh alias such as `github.com-work` and a port included) and the branch is not the default one (`<remote>/HEAD`,
   else `main` and `master`): it writes the push,
   with its `sha` and reflog time,
   to the branch's doc in `wakes.db`,
   the newest per conversation kept.
   Each push is subscribed once: the first hook to see a reflog entry marks it in `<state root>/.sessions/pushes`, so a later no-op or failed push of the same commit by another session sends nothing.
   The poller hands the branch's subscribers to the PR once it opens; each later push goes to that PR at once, so the owner's own push acks its pending wake.
   `cos watch <url>` subscribes a session directly, and `cos unwatch <url>` declines it for good: its later pushes and watches stay declined until `cos watch <url> --take`.
   A lead is a subscriber like any session: its push subscribes it, and a wake it does not answer with a push or `cos ack` within `COS_ACK_MIN` passes on as a session's does.
2. Nobody left: the PR keeps the wake as `missed`,
   and once per head pops you up with the resume line of each offline subscriber,
   a pop-up that waits while the wake is on offer to a session that came since and does not go again at each pass while the wake stays missed,
   and a read that finds the PR needing nothing ends it;
   `cos watchdog --auto` files it for the chief (see PR tasks).
   A session on the PR's branch that never pushed it runs `cos watch <url>`.

A wake goes out only while the PR's last read shows it, and its text is built from that read as it is sent.
A wake that a newer read replaced is not sent, shown to a resumed session or popped up, its ack timer takes no session offline, and the state that replaced it gets a wake of its own once it settles.
A session that resumes while a pass is sending the wake it missed to another one is shown it at once and owns it, so both sessions can have it, and no session is sent it again for that.

<a id="rules-on-the-fly"></a>
**Rules on the fly.** `cos set <scope> <key> [<value>] [--for <duration>]` changes what the wakes of some PRs say, which kinds of event wake anyone, which accounts count as review bots, or whether cos sends anything about them, from the next pass on, with no restart.
The scope is `'*'` or `'owner/*'` (quoted, or the shell expands it), `owner/repo`, `owner/repo#N` or a PR's URL, kept in lower case.
For one PR and one key the narrowest scope's rule holds alone: a narrower rule replaces a wider one, and only `pause off` cancels one.

The first three lines below set a rule, the fourth, with no value, removes one, and the last prints what holds for a PR, from which scope, set by whom and when:

```
cos set owner/repo#12 kinds -review-threads
cos set owner/repo note "keep the diff under 300 lines" --for 2d
cos set owner/repo#12 pause on --for 2h
cos set owner/repo#12 kinds
cos rules https://github.com/owner/repo/pull/12
```

- `note`: every wake of a PR in scope, and the replay a resumed session prints, carries `note: <text>` after its `do:` line.
  It is read when the wake is sent and is no part of the wake key, so a changed note sends no wake again.
- `kinds`: a comma-separated list of `-conflict`, `-ci-failed`, `-changes-requested`, `-review-threads`, `-pr-comments` and `-base-moved`.
  A dropped kind sends no wake, resumes no session, pops nobody up and files nothing for the chief.
  A wake for the kinds that remain names only those.
  The PR's stored read keeps every flag, so `cos queue`, `cos board`, `cos watches` and `cos pr` still show a dropped kind and the PR does not read ready.
- `bots`: a comma-separated list of GitHub logins, in any case, that count as review bots in [Bot rounds](#bot-rounds): a bot that posts through a user account, which GitHub does not type `Bot`.
  Name only an account no person writes with, since past three rounds what it writes wakes nobody.
- `pause`: `on`, or `off` to exempt a narrower scope from a wider pause.
  While it is on, cos sends nothing about the PR by itself: no wake, no resume of a gone session, no replay at a session's start, no end notice, no close of its lead, no reviewer re-request, no pop-up and no item or ring for the chief.

A paused PR is still read, so `cos queue`, `cos board`, `cos watches` and `cos pr` stay current, and the merge question still asks you about a ready one.
What you or a session asks for goes at once: `cos decide`, `cos ack` (with `--ask` too), `cos watch`, `cos unwatch` and a push, which subscribes its session.
Only a rejection or an `--ask` question whose command stopped before its send was recorded, which a pass sends 10 minutes after the record, waits for the pause's end.
A message already on its way when the pause starts still arrives.
When the pause ends, by removal or once its `--for` passes, the next pass sends what is due then, once each: the wake the PR's last read shows, unless it was answered (a `kinds` rule that a read in the pause saw start or end makes it due again, as below);
the end notice of a PR that merged or closed meanwhile, then its lead's close (neither for a PR that a read in the pause found open again);
a reviewer re-request or a ready pop-up, at the PR's next read.
A session that holds a wake gets a whole ack delay again, counted from the last pass that ran its timers in the pause, so no session goes offline for a delay that ran out in the pause.
Each pass moves that delay on, so a pause in which none ran its timers, one a few minutes long during a slow pass or one with `cos serve` off, leaves it where it was.
A session resumed during the pause is shown nothing: a wake it held goes to it again after the next read, and one no session had taken once the pause ends.
A close waiting on a busy lead keeps its bound: one that passed in the pause closes the lead at the first pass after, whatever its pane reads.

When a `kinds` rule starts or ends, by removal or once its `--for <number>m|h|d` passes, and drops or gives back a kind that the PR's last read found open, the PR's next read decides what goes out.
Until that read no wake of the PR is sent, timed, replayed or popped up, not even one that names no dropped kind.
If the kind is still open, the read then sends one wake for the kinds that show, if any, even when they woke their session before and it answered.
It goes at that read and the one that confirms it, about 6.5 minutes at most, or up to `COS_SETTLE_MAX_MIN`, 10, more while a check that holds it runs (see Wake rule).
If the kind has closed and the rest shows as before, a wake already sent for that rest goes on as it was, with its ack timer; a read that finds the PR needing nothing clears the wake.
A wake that names a kind a rule drops waits for as long as the rule holds.
A session resumed while its wake waits is shown nothing, and no ack timer runs on it.
The read that finds the wake again, once the rule is over, sends it, to the PR's owner first, if it has one.
Until that read a `cos ack` from the session that holds the wake, or that missed it, answers it, which does not keep the read from sending what a rule changed.
From a session that held or missed it, then resumed and was shown nothing, `cos ack` prints `cos ack: this session holds no delivered wake on <url>, so nothing was acked; …`, exits 1 and changes nothing.
A rule set and ended between two reads of a PR leaves things as that first read had them: what it held back goes out at the next pass, and no wake its session already got comes back, unless that session resumed meanwhile and was shown nothing.
`cos rules` lists each rule with its value, its end, when it was set and by whom: the conversation that ran `cos set`, else `shell`.
Any shell or session may set one.
They live in one row of `wakes.db`, which each `cos set` reads and writes in one transaction, and whose doc only `cos/bin/rules.py` reads.

**Answering without a push.** A wake that needs no push (a review with nothing to fix, a check that fails on `main` too, a thread that waits on you) is answered with `cos ack <url> "<why>"` from the session it reached.
Only the PR's owner, active on it, with the wake delivered to it, can ack.
The ack clears the pending wake, so the ack timer fails nobody over and pops nobody up.
The wake key stays delivered, so the same state does not wake the session again; a new state does.
A check run again at the same head that fails again is a new state, since the key holds the failed checks' names and URLs and a job run again has a new URL: it wakes once more, and a read of the same failed run again does not.
The ack also answers the PR comments and review bodies its wake named, at that head.
Every state derived after it leaves them out of `pr-comments`: the PR doc's, which `cos board` and `cos queue` read, and the fresh reads of `cos board --live` and `cos pr`, which take the doc's acks.
So a PR flagged by them alone reads ready once its other gates pass (review, checks, mergeable), `cos queue` lists it then, and `cos pr` shows `comments acked: <reason>`.
It answers nothing else: a comment or review that comes after it, the same comments at a new head, and every other flag still count.
A wake with other flags beside `pr-comments` comes once more with those alone, since its state changed, unless the PR still keeps a delivery of that state's wake (it keeps the last 20).
The ack moves the PR's next read up to `COS_POLL_HOT_S` from now, and the stored state changes on the next read that succeeds.
Only an ack row of the head, with `pr-comments` in its key's flags, that names a comment answers it, so a row trimmed past the last 20 answers nothing and the flag returns.
A late ack counts too: once the ack timer has marked the session `no ack` and the wake missed,
a `cos ack` from the session it was delivered to,
while no wake of the PR is out and the PR still counts this one as delivered to it (a rule or a newer read that kept it from a session ends that, and the wake comes again),
makes that session active and the owner again and clears `missed`;
the pop-up already sent stays.
A push of another head than the missed wake's, from whichever session, as `cos claim-hook` sends it through the branch (not one a branch's move onto its PR carries, which may predate the wake), answers it too: `missed` and any offer of that wake to another subscriber are cleared.
The pusher is sent nothing and, unless it declined, owns the PR, whose next read is due at once, so the next wake is the new head's and goes to the pusher first.
Anyone else gets `acked: false`, nothing changes, and `cos ack` exits 1 with a line that names the usual cause: a newer state of the PR replaced the wake, and a new WAKE follows if it needs the session.
`cos ack --ask <url> "<question>"` also pops you up once with the question and the session's resume line,
after its row is written (`popped` null until then),
so a `cos ack` killed in between leaves the pop-up to the first pass 10 minutes on,
and a pass whose pop-up does not go leaves it to the next;
when the record of whether the pop-up went fails, `cos ack` says the ack and the pop-up's outcome, names the cause and exits 1, and the pass pops you up with it again 10 minutes on;
when `cos ack` fails before it could try the pop-up, it says the question did not go, names the cause and exits 1, and the pass pops you up with it 10 minutes on.
The PR's doc keeps the last 20 acks (`key`, `conv`, `reason`, `ask`, `popped`, `at`, and `late: true` for a late one), and an older one whose question has not gone, until it goes.

The pass delivers each packet on its own machine, in process (`deliver.act`), since Reason resolves a conversation's address only on the session's machine and each `wakes.db` holds only its machine's sessions.
Each hook records where its session runs on the PR entry: `cos claim-hook`'s push and `SessionStart` (`resume`) and `cos watch` send `pane` (`REX_BLOCK`) and `cwd` (the session's real one), and a later reading replaces them.
The pass hands deliver `{conv, pane, cwd, packet, resume: true, same}`, `same` the PR and the wake key, one delivery at a time.
deliver sends the packet to a live pane's session, or resumes a gone one with it as its prompt (see [deliver.py](cos/bin/deliver.py)).
A Reason message starts no turn in an idle Antigravity session, so there deliver sends the packet, then types one fixed line of its own into the session's Rex pane and presses Enter; it answers `delivered` only once Rex shows the turn ([agy.py](cos/bin/agy.py)).
It does so only when its last look at the pane showed that conversation, idle, with an empty prompt or with only that line, left by an earlier offer, on which it presses Enter alone.
Rex cannot press a key on condition, so Enter acts on what you type, open or switch to in the 0.1 s or so after that look.
To a session it finds mid-turn it sends nothing and answers `unknown`, so the wake is offered again until the session is idle; a turn that starts while the packet goes gets `unknown` too, and the next offer sends the packet once more.
A draft, a menu, a dialog, another conversation, a turn that has not moved for `COS_HUNG_MIN` (30 minutes) or a missing `lsof` gets no key and answers `failed` with that cause.
`delivered` and `resumed` make the candidate the owner, with `COS_ACK_MIN` (15 minutes; `COS_ACK_S` seconds overrides it) to ack;
`failed` marks it `offline` (`deliver failed: <deliver's cause>`) and the next candidate is offered the wake in the same pass;
`unknown`, or any other answer, holds the wake, which the next eligible read offers again (during a failover, the ack timer does).
Each offer, end notice or close that does not deliver prints one line to `cos serve`'s log naming the PR, the session and the cause.
Each failed or unanswered offer backs that subscriber off the wake: a later read offers it again no sooner than the hot interval (`COS_POLL_HOT_S`, 60 s, or `COS_POLL_S` when smaller) after the miss, doubling with each miss up to an hour (the ack timer's failover does not wait on it);
a new wake key, a delivery to that subscriber, or its push, watch, ack or session start, starts over.

Delivery needs `cos serve` (`com.0xjgv.cos`) running on the session's machine: a machine with none wakes none of its sessions.
`cos teammate host`, which `cos serve` runs, listens as that machine's `cos-actions` session, where your pop-ups from another machine land, and logs each message there, acting on none.
On the mini, `cos machine --write --notify <the laptop's Reason person>` sends your pop-ups (missed, ready to merge, a failed re-request) to the laptop's screen; with none named they go to the mini's own.

When a PR merges or closes, each subscriber that has not declined it, a lead included, gets one line, once.
The loop stops reading the PR once each subscriber was told or had declined, so a reopen while a line is still out is read; after that, a subscriber's push or `cos watch` reads it again, so a reopened PR wakes its subscribers again, while a reopen with neither goes unseen.
A line its machine cannot answer (`unknown`) goes again at the PR's next read that finds it merged or closed, and none goes when that read finds it open again.
The exception is the cutover's line to a subscriber Restate had told already, whose close it left unfinished: no read tells it again, so on `unknown` it goes again at each pass.
The end is recorded once each subscriber was told or had declined, and a subscriber added after it, by its push, `cos watch` or the watchdog, gets no line and no close: the PR's next read reopens it or takes it out of the reads again.
A branch's read only moves its pushers onto the PR and makes it due a read: the PR's own read alone tells them an end not yet recorded or reopens it, and when a pass reads a PR, it applies that read before it sends the PR's end lines and closes.
A merge you approve through `cos decide`'s code (`cos queue`, `cos decide`, the asker) makes the PR due a read at once (`wakes.hurry`), so the next pass, within a minute, reads it and that line does not wait for the poll, even when a read of it was out as you merged.
Your approve of a ready PR with no reason tells no one, since the PR's end notice tells its lead it merged; an approve with a reason, and every reject, tells the ledger task's lead (the chief for a task it owns), while a `watch:ready:` PR's reject alone goes to its subscriber.
That reject is recorded (`told` null) before it goes, so a `cos decide` killed in between leaves it to the first pass 10 minutes on, which tries it again each pass until it reaches someone or no active subscriber is left, and then `told` names who got it, `""` for no one;
when that last record fails after a subscriber was reached, `cos decide` says the reject went, names the cause and exits 1, and when `wakes.db` fails after the reject is recorded and before it went, `cos decide` says it is recorded and not sent, names the cause and exits 1, and the pass sends it.
A reject that reached no one and whose record of that fails is the pass's to try again: `cos decide` says so, names the cause and exits 1, without asking you to tell it.
A `cos decide` that waited for the reject's lock while a pass took it, and finds its record gone from the PR's last 20 decisions, says who was told is unknown and exits 1, sending nothing.
It goes to the owner first,
then each other active subscriber,
each sent only while it is still active in the PR's doc read again once Reason named its address,
to that address or else the one the doc holds then,
and then to each active subscriber of the doc read again that none tried,
until none is left;
the PR's doc keeps the last 20 decisions and an older reject that has not gone, and a reject that goes once 20 later decisions came leaves the doc.
One sender at a time sends it: `cos decide` and the pass each hold its lock (`<state root>/sends/`) while they send,
and each reads the doc again once it holds the lock,
so a pass leaves alone a reject `cos decide` still sends,
however long that takes,
and a `cos decide` that waited for the lock sends none the pass sent.
`cos ack --ask` and the pass hold an ack question's lock the same way.
That move goes on every way the decision ends after the merge, its exit status unchanged: after the decision is recorded, or its record failed, and after any delivery of its reason to the lead was attempted; when `wakes.db` cannot be written, the merge stands and the next poll finds it.
The pass puts `fyi: <the PR>` on that line's deliver request, and deliver sends it to every live subscriber with `reason-network send --fyi`, which starts no model turn.
Claude Code never reads an FYI (measured on Claude Code 2.1.353 with reason-network 0.12.17), so a session there learns nothing of its PR's end by itself: prompt one that waited on it.

**Auto-close.** Right after a subscriber is told its PR ended (its end notice delivered, or its session gone),
the pass has this machine's deliver close the open ledger task (active, review or blocked) whose `pr` is the PR and whose lead is that subscriber (its `lead_conversation` field or its rex-agents record).
Until the bound, an ack delay (`COS_ACK_MIN`, 15 minutes) after the pass recorded the end notice, deliver closes only a lead whose pane, as `cos board` reads it, does not read working: idle, waiting on a prompt or errored, or a lead gone at its notice and still gone, closes at once;
for a pane reading working or hung, an unreadable pane, a Rex or Reason read that fails, or a lead in no worker pane, in more than one, or whose entry names a pane other than its worker's, deliver answers `busy`, and the pass asks again 60 seconds later, the last time at the bound.
From the bound on, the close runs whatever the pane reads.
The doc keeps that bound, so a changed `COS_ACK_MIN` moves none already set.
deliver runs `cos close <task>`, so the lead's pane, processes and worktree go and the task reads `done` (`dropped` for a closed PR).
A close that ran files one open item for the task's driver in that task's ledger,
on no task so it outlives the task,
with no ring (`ledger ask - ... --to driver --as heartbeat --key auto-close:<task>:<end>`): `cos <cos close's line> (lead <lead>)`,
whose line names the PR `MERGED` or `CLOSED`,
after `<pr> ended; ` when that line names another PR.
A `cos close` that finds the task already ended, a chief having closed it since deliver read the board, stops what is left of its lead, prints `<task> is already <state>; ` and what it stopped (`stopped processes: <n>` or `no process of its lead runs`), and files no item.
A lead sends nothing when its PR ends and records its lessons before the merge; one mid-turn then works on until the close, which a dirty worktree refuses as below.
A subscriber that leads no task on the PR, such as a `cos watch` session, or a task a chief already closed (done or dropped, its worktree gone), closes nothing;
a task that reads done or dropped with its worktree still there (its lead set the state itself) goes to its driver with the lines that reopen and close it.
deliver leaves the close to the task's driver when the lead missed its end notice (`notice` not delivered or gone: a failed send or a session elsewhere; or gone then and live again now in its recorded Rex pane, its worker's current one or Reason),
or when a rex-agents worker `cos close` would stop by name,
live or recorded,
is not verified as that subscriber on this task (`identities.task_worker`: its record names this ledger, task, worktree and conversation).
That, or a refused close (a dirty worktree, say), leaves the task as it was and asks its driver once (`ledger ask <task> ... --to driver --as heartbeat --key auto-close:<task>:<end>`), naming why.
A close whose item, either one, cannot be written reads `unknown`, and its retry writes only that item, then pops you up as below.
A `cos close` the chief runs by hand files no item.
Nothing runs when the PR reads open again by then,
nor for a reap left from an earlier end of a reopened PR,
nor again for a close already answered delivered or failed at that end: deliver keeps that result for a week by PR,
conversation and end (`deliveries.json`),
so a retry after a pass that died before recording it gets it again without acting.
A close deliver cannot answer (`unknown`: an unreadable ledger, a deliver that raised, a reply a close does not take) goes again at the bound, or from the bound on an ack delay later, three times in all (a `busy` answer counts toward none), then pops you up.
A close the PR no longer asks for (it reopened or ended again) is cancelled and pops nobody up; its lead's decline changes neither its retries nor its pop-up, since deliver gives a close that ran its result again and writes only the item still owed.
The PR's doc keeps the reply as `sessions[<conv>].close`.
Fast-forwarding the root checkout, recording lessons and starting waiting work stay with the chief, as does a task no reap reached, which `cos board` keeps showing `next: close`.
The chief learns the PR ended from that item, read at its next wake (`cos board --delta` counts it on its `inbox:` line).
When the poller reads a subscribed PR ready to merge,
you get one pop-up per head (``cos <o/r#n>: <title> <url> is ready to merge (review <decision>, checks green|no checks|CI blocked: <why>); cos queue lists it``,
`no checks` once a head has had none for 2 minutes,
`CI blocked: <why>` once it has had only checks GitHub never started for as long) while a `cos watch` subscriber has not declined it,
and `cos queue` lists it as `watch:ready:` while no open task of any ledger claims the PR and no one decided its head;
`cos decide` refuses a `watch:ready:` id while a ledger cannot be read, since an open task there may claim the PR;
a PR only pushed, a lead's included, gets neither, and `cos queue` lists a ledger task's ready PR, verified at its head when the task has a `check`, a brief, `needs_review` or `done_items`, as `<ledger>:ready:<task>`.
A deliver that cannot read Rex or Reason wakes no session: the wake waits for the next read.

The hooks go in the `settings.json` of each Claude Code config a session runs on: `~/.claude` (or `$CLAUDE_CONFIG_DIR`), `$COS_LEAD_CONFIG` and each `~/.claude-<account>`:

```json
{"hooks": {
  "PostToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "cos claim-hook"}]}],
  "PostToolUseFailure": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "cos claim-hook"}]}],
  "SessionStart": [{"matcher": "resume", "hooks": [{"type": "command", "command": "cos claim-hook"}]}],
  "SessionEnd": [{"hooks": [{"type": "command", "command": "cos claim-hook"}]}]}}
```

`PostToolUse` takes no `if`, since a filter on `git` skips a push inside a script the command writes and runs, and `PostToolUseFailure` is there for a command that pushes and then exits nonzero, which fires it in place of `PostToolUse`.

It reads the hook's `hook_event_name`,
`session_id`,
`source`,
`reason`,
`cwd`,
`tool_name` and `tool_input.command`,
and for the asker's questions their `tool_input` and `tool_response`,
never stores the command,
prints nothing but a resumed session's missed packets,
a chief's `PreCompact` instructions (see Harnesses),
on `PreToolUse` the guard's refusal (a merge, a deploy or a pattern kill),
and the asker's question checks (see The asker),
does nothing on a `Stop` event,
which a session started by an older cos still sends,
and exits 0 on every error;
when `wakes.db` cannot be opened or stays locked past the hook's budget it appends one line (time, conversation, then repo, branch and sha or the hook event, and the error, naming the file and the cause) to `<state root>/.sessions/hook.log`,
and when the hook itself raises it appends the traceback there.
A Codex session cos did not launch, which runs none of these hooks, subscribes with `cos watch`.

The session hooks keep a session's PRs in step with it.
When a session exits cleanly (any `SessionEnd` but Claude Code's reason `other`),
the hook marks it,
in one `wakes.db` transaction,
on each PR that lists it: the subscriber turns `offline` (`session ended`),
stops being the owner,
and a wake still waiting on its ack goes on to the next subscriber in the order (an offline one too, unless backed off from that wake),
delivered at the loop's next pass,
instead of after `COS_ACK_MIN` (with none left the wake is missed and the human gets the reopen pop-up).
A clean end also leaves `<state root>/.sessions/ended/<conversation>`, holding its reason, which the session's next `SessionStart` removes; while it is there neither `cos revive` nor `deliver` resumes the session.
An unclean end (reason `other`: a SIGTERM, which a restart or `pkill` sends first, or a closed pane) sends nothing, as a SIGKILL sends no `SessionEnd`.
The session keeps its wakes: its resume (`cos revive` by hand, or `deliver` on its PR's next wake) gets its WAKE again (see Reboot); a wake still unanswered `COS_ACK_MIN` after its delivery goes on, as after a SIGKILL.
Claude Code gives a `SessionEnd` hook 1.5 s, so it waits for `wakes.db`'s lock until 0.8 s after it starts.
When `claude --resume` reopens the session (same session id),
each PR where it is active or offline takes it back with its pane and cwd,
so the next wake finds the pane it resumed in: it is active again,
a live owner keeps the PR,
and with no owner a wake that went missed while it was closed is printed into the resumed session's context (not while it waits for a read, see Who gets a WAKE),
recorded as delivered to it (and in the doc's `sessions[<conv>]`),
with `COS_ACK_MIN` to answer.
An `offline` session is looked up again when a later wake reaches it in the order, and comes back active when it is live, so a resume whose hook failed still comes back.
Branch subscribers are left alone: a branch carries no wake, and the poller's hand-off adds them to the PR as active.

**Re-request.** When a reviewer,
not a bot and not the PR's author,
left a latest review that commented or requested changes on an older head of an open PR,
they have not approved,
every thread that reviewer opened is resolved,
and no request is pending for them by name,
the pass re-requests them in one GitHub call,
for the PR's duty subscriber (its owner while active, else the first active one, else the first not declined),
once per (sha, reviewer),
and keeps the marks in the PR's doc (`rerequested`).
Leads never re-request.
A failure is one pop-up for you per (sha, reviewers), not tried again at that head, and none once every subscriber has declined the PR; a failure no pop-up told you of (it failed too, or no subscriber was left) is marked nothing, so the next read with a subscriber to do it for tries again.

**Lead accounts.** A lead starts on its `--account` and keeps it until `cos start --recover <lead> --account <name>|default` moves it: the task's `account` field records it, and `cos start --recover` relaunches on it.
An account is a Claude Code config dir: `<name>` is `~/.claude-<name>`, known while it holds `.claude.json`, and `default` is no `CLAUDE_CONFIG_DIR` at all, so Claude Code reads `~/.claude` and `~/.claude.json` (`CLAUDE_CONFIG_DIR=~/.claude` would read `~/.claude/.claude.json` and lose the login).
A `<name>` is `[a-z0-9][a-z0-9_-]*`, so a copy such as `~/.claude-work.bak`, `.old`, `~` or `.2026-12-02` is no account (a copy named with a dash, such as `~/.claude-work-old`, still is): cos reads no transcript, registry entry or memory there, and `cos start` lists none.
`cos start --account <name>|default` picks a Claude lead's account.
With no `--account`, the lead runs on `$COS_LEAD_CONFIG`, else on the caller's `$CLAUDE_CONFIG_DIR`, which rex-agents hands a Claude worker when no `--env` names one, else on `default`.
An unknown account is refused before any change, naming the missing `.claude.json` and the accounts that exist, and so is `--account` for a Codex lead.
The task records the account as `account=<dir>` or `account=default`.
Three things keep it: rex-agents records the launch's `--env CLAUDE_CONFIG_DIR=<dir>` and replays it on each resume (`cos revive`, `deliver`, `cos decide`),
`cos start --recover` relaunches on the recorded account whatever `COS_LEAD_CONFIG` its caller has,
and `cos start` unsets `CLAUDE_CONFIG_DIR` for a `default` lead.
A task from before accounts has no `account` field, so `--recover` runs it on the caller's `COS_LEAD_CONFIG`.
A `default` lead that another path resumes from a shell with `CLAUDE_CONFIG_DIR` set gets that dir, since its rex-agents record names none (a known limit).
No lead moves to another account by itself: one whose account hits its usage cap, is logged out, or is rate limited per minute stops where it is.
Once the cap resets, the chief or you tell it to carry on.
To keep the work going sooner, the conversation that owns the lead closes its pane with `rex-agents cleanup --name <lead>`, and `cos start --recover <lead> --account <name>|default` relaunches it on another account;
Claude Code stamps a conversation with the account that started it, so the lead comes back as a new conversation from its brief, ledger and worktree, never a resume, and a clean exit of the old one is no refusal.
The task records the new account once the relaunch is launched, so a failed launch leaves the old one and a rerun is safe.
An `--account` naming the task's own folder, by its name or a link, is a plain `--recover`.

**Root hub.** Leads work in worktrees; the repo's main checkout is the hub they draw from (teammates' `PROFILE.md`, `.worktreeinclude`, agent config).
When a lead's PR merges, the chief fast-forwards it, not cos.
Before `deliver` or `cos decide`'s reject resumes a gone lead,
and before `cos start --recover` resumes or relaunches one,
cos reruns `wt-impl <branch>` from the root,
which recopies the include files the root updated since (a worktree copy edited after the root's stays) and fast-forwards the worktree to `origin/<branch>`;
`cos revive` does not.
A failed `wt-impl` costs one stderr line, never the resume.
In a Cargo repo, `wt-impl` links a worktree's `target/` to the root's, and `cos start` (`--recover` too) replaces that link with a directory of the lead's own: cargo keys a workspace member's artifacts by its relative path and mtime, so leads sharing one target run each other's builds.
A lead's first build is cold, and its `target/` holds its builds, often several GB, until `cos close` removes the worktree.
`cos close` stops with `worktree <path> has uncommitted changes, the human's to keep or drop: ledger ask - "<question naming <task>>" --to human --option "<your pick, keep or drop>: <desc>" --option "<the other>: <desc>"` when `git status --porcelain` reports a change,
as it does for build files in a `target/` the repo does not ignore.

`cos board` counts a lead live while a rex-agents pane of the conversation its task records as `owner` is open in any Rex session (`rex-agents status --all`), so the board reads the same from any shell.
A gone lead stays gone until a PR wake brings it back (see Revive on demand), or the chief runs `cos revive` or `cos start --recover`.

**Revive on demand.** A dead session comes back only when someone brings it back or there is work for it, never after a clean exit, and never as a lead whose PR is merged or closed.
No periodic sweep reopens dead sessions: nothing scans for a dead lead, chief or asker and brings it back on a timer.
The one chief a pass brings back is one `cos restart-stale` itself exited and was killed before reopening (Stale sessions, below).
A PR wake is the one event that resumes a session by itself (`deliver`'s resume): it brings back the gone lead of a ledger task whose PR it is for, and a Claude Code subscriber with no rex-agents record whose transcript and directory exist on the machine.
Anything else stays down until you or the chief run the command for it.
A lead whose task is active, in review or blocked: `cos revive` (its ledger's `LEDGER_DIR`, or `--all`), or `cos start --recover <task>` once its conversation is lost.
A lead killed before it wrote a transcript is a lost conversation too, since `rex-agents resume` reopens it and claude exits at once.
When Rex restored its pane after a restart, that pane is a husk, a bare shell with no agent status records still labelled with the lead; `cos revive` closes it before it resumes the lead.
`cos start --recover` refuses a lead rex-agents still lists, naming these steps, so for a lost conversation first run `LEDGER_DIR=<ledger> cos revive --dry-run`: for each lead whose own pane is a husk it prints `<ledger>/<task>: husk: rex --autostart=false block close -s <session> <block>`.
Run that line, then `LEDGER_DIR=<ledger> cos start --recover <task>` from the chief that owns the task.
A chief: `LEDGER_DIR=<the dead chief's ledger> cos chief` in a Rex pane, on the account the last chief ran on (`env -u CLAUDE_CONFIG_DIR` for the default account), which resumes its conversation and opens the asker beside it;
on another account it starts a new chief there and prints the line that resumes the old one;
plain `cos chief` in the repo does the same for the repo's default ledger.
An asker: `cd <chief.json's cwd> && env CLAUDE_CONFIG_DIR=<chief.json's config> COS_STATE=<the chief's state root> LEDGER_DIR=<ledger> cos asker`, with `env -u CLAUDE_CONFIG_DIR` when `chief.json`'s `config` is null (the default account), in a Rex pane beside its chief (see The asker).
`cos start` sets a new task `active` once its launch succeeded, so `cos revive` brings back a lead killed before its own first `ledger set` too.
Every resume path,
`deliver`,
`cos revive`,
`cos start --recover` and a queue reject,
asks one guard first (`effects.refusal`),
and `deliver`'s and a reject's resume ask it again after the worktree refresh: no resume when the task and its rex-agents record name different conversations or the task's is malformed,
the conversation exited cleanly,
it runs elsewhere on Reason,
or the lead's PR is merged or closed.
The PR is the task's `pr`, else the one GitHub has from the lead's repository's branch, open, else ended at its pushed head, its HEAD or a commit below HEAD not on the default branch (a lead opens it before recording it); it is read at each check, and a branch never pushed has none.
With no `pr` recorded, the PR cannot be read when GitHub lists any PR of that branch in the lead's repository with no head or with a state other than open, merged or closed, even beside one that reads open.
A PR or Reason that cannot be read refuses too, as `unknown`, so a WAKE is offered again rather than handed on.
rex-agents refuses to resume a worker while any pane carries its label (`already has a Rex pane`), the husk Rex restores after a reboot included, so `deliver`'s and a reject's resume close the lead's husk first, as `cos revive` does (`effects.resume_placed`).
A lead whose pane runs again, before the resume or when it fails, was reopened by another resume meanwhile: `deliver` answers `unknown`, so its WAKE is offered again and reaches it live, and `cos revive` reports it live; the same refusal while no pane of it runs fails.

**Reboot.** A restart is one more unclean death: it kills every session with no clean-exit mark.
On a machine where `cos serve`, Rex and Reason run as LaunchDaemons, they come back with the machine before anyone logs in.
On a machine with no screen login, `cos install-launchd` stages `com.0xjgv.cos` as a LaunchDaemon under `<state root>/boot` and prints the `sudo` lines an admin runs once to install it.
Rex restores each pane as an empty shell, a husk, and reruns no command; only a pane with its own Rex resume record, such as a chief launched from a shell, gets `claude --resume` from Rex.
Every lead, chief and asker the restart killed stays down until someone brings it back (see Revive on demand); a lead with an open PR also comes back on its next WAKE.
`cos revive` tells a lead that last wrote its transcript before the machine booted (`kern.boottime` on macOS, `btime` in `/proc/stat` on Linux) that the machine restarted and that any command it had running died with it.
A WAKE delivered to a session that died before it answered comes back when the session resumes: its `SessionStart` hook prints the wake again,
as the PR was last read,
and the ack timer starts over,
unless the PR no longer shows it or the session started with that WAKE (`deliver`'s resume, or the hook already printed it).
The restart hands that WAKE to no one and pops up no one: its SIGTERM ends each Claude Code session with reason `other`, an unclean end, which keeps the session's wakes (session hooks, above).
With FileVault on, the machine waits at its unlock screen until someone types the password, unless it restarted with `sudo fdesetup authrestart`.

**Stale sessions.** When Claude Code updates, a running session keeps the binary it started with until it restarts.
`cos restart-stale` finds each one on this machine and restarts it onto the installed version at its next safe point, never mid-turn.
`--dry-run` prints what each session would get and types nothing; `--name <worker>` takes one rex-agents worker and no chief.
`cos serve` runs `cos restart-stale --auto` each minute on every machine unless `cos machine --write --auto-restart off` (read each minute, so with no restart) or `COS_AUTO_RESTART=0` in its environment switches it off; `COS_AUTO_RESTART=1` keeps it on whatever `machine.json` says.
A session is a rex-agents worker pane running Claude Code (leads, role workers, the agents a lead launches) or a ledger's chief from `<ledger>/chief.json`; a pane the human started, with no rex-agents label, is never touched.
Its version and state come from Claude Code's own registry,
`<config>/sessions/<pid>.json` under `CLAUDE_CONFIG_DIR`,
`COS_LEAD_CONFIG`,
`~/.claude` or a `~/.claude-*` account,
for the pid in the pane's foreground (`rex block call ... process`),
compared with the version `~/.local/bin/claude` links to.
Only a newer installed version makes a session stale, never an older one: that link flipped between 2.1.334 and 2.1.335 sixteen times in one night, and each flip restarted every session again.
A worker is restarted only when that registry says `idle` and has said so for 2 minutes (an entry with no time waits); `busy` (mid-turn), `shell` (a background shell or Monitor runs) and `waiting` (a question or permission prompt open) wait, and each pass says why.
A worker it cannot restart is reported once per session,
installed version and kind of stall: Remote Control attached by hand,
its folder gone,
`shell` held an hour (naming the oldest command its Bash tool or Monitor runs, from `ps`, and its age),
3 failed tries (with the last failure's why),
or a Claude Code with no `/restart`;
a version that flips away and back reports nothing again.
The report goes to the live chief of the ledger the worker's task is in (`cos queue`'s chief lookup, so a Claude Code, Codex or agy chief), else to you as a pop-up.
A ledger board that cannot be read counts as no task, so you get the pop-up; when neither is reached, nothing is recorded and the next pass tries again; `--dry-run` sends nothing.
A record outlives a pass that misses its session (a failed pane read, say) until the session has been unseen a day, so one bad read never repeats an alert or a try.
Rex's pane state is not used: it reads `working` for as long as a background shell runs after the turn ended.
The restart is Claude Code's `/restart`,
typed into the session's prompt,
and counts only once lsof and the registry both show the installed version on the same pid: the same pid and pane,
`--resume` of the same conversation on the installed binary,
with its model,
effort,
permission mode,
settings,
appended system prompt and disallowed tools.
It fires no `SessionEnd`, so cos records no clean exit, its PRs never see the session go offline, and `cos revive` sees it live throughout.
Keys typed into an open dialog answer it (Enter approves a permission prompt, Esc cancels the tool call and the turn), so `/restart` is typed only after an idle check and entered only after a second one finds the session still idle with exactly `/restart` on its prompt;
anything else gets no further key, and the next pass enters the `/restart` it left.
When that second check fails with the session idle (at once, or within 10 s once a short turn ends), Backspace erases what the prompt holds if it is a piece of the text the pass typed, so the prompt is left empty; any other text is left alone.
A vim-mode prompt (`editorMode` in the session's `<config>/settings.json`) gets no key unless Claude Code's `-- INSERT --` label shows below the prompt,
and a `-- NORMAL --` label there gets none: it draws no label in normal mode,
where typed letters run as commands (`/remote-control` left `te-control` on a second line).
The prompt is read from the pane's VT capture without its dim text: Claude Code draws its placeholder and its suggested next prompt dim, which a plain capture shows as typed.
Claude Code's reply to `/restart` is read from what the session's transcript (`<config>/projects/<dir>/<sessionId>.jsonl`) gains after the Enter, not from the screen, which wraps a reply and scrolls an old one off.
Claude Code refuses `/restart` while Remote Control is connected, and that refusal did not reach the transcript within 30 seconds, so `cos start` launches each Claude lead with `remoteControlAtStartup: false` in its `--settings`, which beats your own settings' `true`.
The chief's terms have it launch its own role workers on a `claude-*` model through `rex-agents launch --settings` the same way.
Attach Remote Control to one by hand with `/remote-control` in its pane: the pass then gives it no key and tells its chief once per version to disconnect it the same way or restart it by hand.
A worker whose folder (its registry's `cwd`) is gone, where `/restart` answers "Can't restart this session here.
Its folder, <cwd>, can't be found.", gets no key either, and its chief is told once per version that it is orphaned and to close it with `cos close`.
A Claude Code without `/restart` (one outside its native install root, `${XDG_DATA_HOME:-~/.local/share}/claude/versions`, hides it) answers `Unknown command: /restart`: the pass reports it, keeps the prompt empty, and never tries that session again on that version.
A session launched with a flag `/restart` cannot carry over (`--append-system-prompt-file`, a tool allowlist or restricted settings) answers "Can't switch to the new version from inside this session".
The pass reports it the same way and never tries it again on that version.
cos passes a lead's and a chief's terms inline, so only a session launched another way gets that answer.
A chief in a Rex pane, from `<ledger>/chief.json`, is restarted too, once idle 2 minutes with an empty prompt, but by exit and resume: its Remote Control is yours, and `/restart` refuses it.
It gets `/exit` only while its own process is its pane's foreground: a chief suspended under another program, another Claude Code say, gets no key.
cos types `/exit`,
waits for its process to end and its pane to show its shell,
then types `cd <cwd> && env CLAUDE_CONFIG_DIR=<dir> 'COS_CHIEF_PROMPT=cos: restarted onto <version>.' LEDGER_DIR=<ledger> cos chief <its flags> --resume <id>` (`env -u CLAUDE_CONFIG_DIR` on the default account),
and Enter.
It counts once a Claude Code process in that pane runs the same conversation, on any version: the installed one can flip while it starts, and the pass's output names one other than it.
That is a new process, so `cos chief` renders its terms anew, and Remote Control comes back by itself on the same link (`remoteControlAtStartup`; 7.2 seconds, measured on 2.1.335).
A chief that has not exited 30 seconds after `/exit` pops you up with the line to run by hand once its pane shows its shell; one whose pane shows no shell after it exits, or that is not back within 30 seconds, pops you up with the line to run by hand.
A chief in no Rex pane is left alone.
A chief is reopened only while its ledger's `chief.reopen.lock` is held, so when a ledger linked into two state roots has two restart passes, the one that finds it reopening types nothing and leaves it to its next pass.
A pass killed while it reopens a chief (one that ran when `cos serve` was restarted, say) does not leave it down.
Right before it types the `/exit`, the pass writes `<ledger>/chief.reopen.json`: the line it will type, the pane, the process that exits, what a pop-up would say, the time, and why no pass may type the line, once one typed it or popped you up.
It removes the file once the chief is back, you were popped up or the `/exit` was not entered.
It types nothing it could not write there first: when a write fails, on a full disk say, it removes the file and pops you up with the line.
Each later `--auto` or plain pass that finds the file takes the lock and acts on it first:
- A live chief on the ledger, whoever started it: it removes the file.
- The old process still running: it leaves the file to the next pass, and no pass types another `/exit` while the file is there;
  after 5 minutes one that Claude Code's registry still lists loses the file, and its `cos restart-me` request, still pending, is tried again;
  any other pops you up with the line.
- The old process gone, the line not typed, its pane showing its shell and the file under 5 minutes old: it types the line, so the chief comes back with the same first prompt, the note or handoff in it.
- Anything else gets no key and pops you up with the line to run by hand: the line already typed by a pass that ended before the chief was back, a pop-up that reached nobody, a pane with another program in front or gone, a file over 5 minutes old or one that does not parse.

The file stays until a pop-up reaches you, and a pass killed right after one went sends it again.
`--dry-run` and `--name` neither act on the file nor mention it.
cos sees that the pane shows its shell, not what is typed there: the line lands after any text you left on that prompt.
Each try is written to `<state root>/.sessions/restarts.json` before any key is typed; a pass that typed no key (the session busy again, its prompt holding a human's draft) takes the try back.
A session gets at most 3 tries per installed version, 10 minutes apart on any version, then the pass names it each minute for a restart by hand; its record, with its tries and what was reported for each version, stays while the session is seen, current or not, and goes once it has been unseen a day.
A Reason message that lands in the second or so while a session re-execs can be lost: one of eleven in testing stayed `accepted` and never reached the session.
A lost WAKE is not dropped: with no ack within `COS_ACK_MIN` the PR offers it to the next subscriber, or with none keeps it as missed and pops you up (`wakes.timeout`, `nobody`).
That timeout also marks the restarted lead, still running, offline (`no ack`), so the pop-up asks you to reopen a session that is live; the PR's next wake key reaches it again.

`cos terms lead --parent <addr> [--harness <spec>] [--worktree <dir>] [--code-mode]` prints the terms `cos start` writes beside the brief.

**Terms reload.** A restart keeps the appended system prompt the session launched with, as `/compact` does, so on its own it picks up no new lead terms or plugin path they name.
`cos chief` on Claude Code and `cos start` for a Claude lead with a terms file set `COS_TERMS`, the digest of the terms they launch with, and run `cos terms --hook || true` on each `SessionStart`.
The hook renders the session's terms as the installed cos would now: a chief's from `cos/agents/`, a lead's from its task's `parent`, `harness`, `worktree` and `mode` fields (`ledger show --json "$LEDGER_AS"`).
Matching `COS_TERMS`, it prints nothing.
Otherwise it writes them to `<state root>/.sessions/terms/<digest>.md` (in one step, and only when that file is missing or differs) and adds a short note to the session's context: read that file in full before anything else; it replaces the launch terms, and where they differ the file wins.
The note names the file rather than holding the terms,
since Claude Code saves a hook's context over about 10 KB to a file and shows a 2 KB preview (measured, Claude Code 2.1.334, where a session followed the note after `/restart` and after `/compact`),
and a lead's terms run about 36 KB (measured 2026-12-08).
It comes back after each restart or compaction until the session is launched anew; any failure (an unreadable task, a harness that no longer resolves) prints nothing and leaves the launch terms.
A session launched before this hook and a Codex lead have no reload: their terms change only with a fresh launch.

**Restart on request.** A Claude Code session asks for its own restart with `cos restart-me [--force] ["<note>"]`, run as a tool call, then ends its turn: after `cos update`, say, or once its hooks or plugins changed.
A restart loads the installed Claude Code binary, plugins, skills, settings files and hook code anew;
the appended system prompt (a lead's terms) is part of the command line `/restart` replays, so it stays as launched, and a session cos launched with `cos terms --hook` is pointed at the installed cos's terms when they changed (Terms reload);
a chief's exit and resume renders its terms anew.
It is refused with exit 2,
and nothing written,
outside an agent session,
on Codex or agy,
naming `rex-agents resume --name <worker>` for a worker (and `codex resume <id>` by hand on Codex),
whose pane ends when it exits,
and telling a Codex or agy chief an earlier cos started (its `COS_ROLE` is `chief`) that cos cannot restart it,
without telling it to exit,
when this machine's restart pass is off (`machine.json`'s `auto_restart` is `off`, or `COS_AUTO_RESTART=0` in its environment),
naming `cos machine --write --auto-restart on` or that the variable be unset (a `COS_AUTO_RESTART=1` in its environment does not overrule `machine.json`'s `off`: it is the caller's, not `cos serve`'s),
without a Claude Code process above it whose registry names its conversation,
or with one whose entry has no `startedAt`,
when its last restart loaded what a new one would (below) and `--force` is not given,
outside a Rex pane (`rex whoami --json`),
or when that pane's foreground process is another.
It writes `<state root>/.sessions/restart-me/<sessionId>.json` in one step, and only where none is.
The request holds the pid, the registry's `startedAt`, the pane, the note (one line, at most 500 characters), when it asked, its transcript's size then, its tries, the last failure's why, the session's Claude Code config dir, and whether its `COS_ROLE` is `chief`.
A second request while one is pending keeps the first and its note, and says so; one left from before the session's last restart is replaced.
Each `cos restart-stale` pass acts on these first, under its record's lock, and also when `rex-agents status` fails.
It reads the session's registry entry and transcript in the config dir its request names, so it finds a session under its own `CLAUDE_CONFIG_DIR` that `cos serve`'s environment does not name.
`cos restart-me` never waits on that lock: before the pass writes or removes a request it reads the file again, and leaves it to the next pass when its pid, `startedAt` or time asked changed, since `cos restart-me` replaced it.
A prompt that reaches the session after it asked drops the request, with no alert, since the session has moved on: a transcript line of type `user` from after it, with text, not `isMeta`, and not a local command (`/restart`, `/remote-control`), its output or a background task's notice.
A Reason message is `isMeta`, so a WAKE does not drop it.
A requester is restarted once its registry has said `idle` for 5 seconds, a chief too and on any version: the request is its consent.
A worker's restart is the same `/restart`, typed and checked the same way, but it counts once the registry's `startedAt` grows: `/restart` rewrites it on the same pid, on the same version too, where lsof and the version show nothing.
A worker with Remote Control connected, or whose folder is gone, gets no key: its request is given up at once and its task's chief told why.
A chief (its `COS_ROLE` when it asked, or a ledger's `chief.json`) is exited and resumed as a stale chief is, with `cos: restarted onto <version>; continue: <note>` as its resume's first prompt, and its request is done once it is back, on any version;
one no `chief.json` names, or whose `chief.json` records no pane, waits, and is given up after 30 minutes.
A session whose launch flags `/restart` cannot carry over (see Stale sessions) has its request given up at once; the refusal is kept in the request, so when the alert reaches nobody, the next pass alerts again and types nothing.
For a worker, the pass after the restart, not the same one, sends `cos: restarted onto <version>; continue: <note>` (`cos: restarted onto <version>.` with no note) over Reason to the conversation, so the session takes a turn on it: a Reason message sent while a session re-execs can be lost.
The note is never typed into the prompt; when Reason does not take it, the request stays and the next pass sends it again.
Each restart on request is recorded, for a day, in `<state root>/.sessions/restart-me/receipts.json`: the version it restarted onto and the mtimes of what it loaded (its config dir's `settings.json` and `plugins/installed_plugins.json`, and the installed cos).
`cos restart-me` refuses while the installed version and all those mtimes match: "already restarted onto <version> at <time>; nothing it reloads changed since".
That check sees no hook script, skill outside a plugin, local plugin directory or project `.claude/settings`, so the refusal names `cos restart-me --force`, which skips it.
The plain call keeps the check, so a session that asks after each restart cannot loop.
A request gets 3 tries to restart, and 30 minutes for the restart and its note; then the chief of the task the session leads, else you by pop-up, gets `cos restart-me: <name> (<conv>) asked to restart and cos could not: <why>.`, and the request goes once someone was reached.
A request whose session is gone, or whose registry names another conversation (after a `/clear`), is dropped (a chief that a killed pass exited has its note in `chief.reopen.json`, above);
a pass that typed no key takes its try back;
`--dry-run` writes nothing, and `--name` acts on that worker's request alone, found by its registry's name or its rex-agents pane.
The stale pass leaves a session with a request alone.
The pane stays shared: a keystroke, or a WAKE, that lands after the pass's last idle check and before its Enter still meets the `/restart`.
Sending the note over Reason leaves `/restart` the one thing typed, which narrows that window; it does not close it.

**Fresh start.** A chief leaves a long conversation at a milestone with `cos restart-me --fresh "<handoff>"`, the handoff naming the action in flight, its ids and what to do next, so its next conversation starts small.
It is refused with exit 2, and nothing written, with no handoff, in a session whose `COS_ROLE` is not `chief` (a lead's or worker's context is its task, which a new conversation would lose), and on Codex or agy, as plain `cos restart-me` is.
It skips the receipt check, so it needs no `--force`, and it accepts one.
The request is the same file with `"fresh": true` and the handoff as its note (one line, at most 500 characters), so the handoff is on disk before `/exit` is typed.
A second `--fresh` while one is pending keeps the first and its handoff, and says so; a `--fresh` while a plain request is pending replaces it.
An accepted plain request replaces a pending `--fresh` one, but while the receipt check refuses the plain call the `--fresh` request stays, and `cos restart-me --force "<note>"` replaces it then.
A second live process on the chief's ledger (a `cos chief` that joined it, by its pid and start time in `chief.json`) makes `cos chief --fresh` refuse to start.
Then the pass types nothing, leaves the chief running and gives the request up at once, popping you up with that process's pid and pane.
Otherwise the pass exits the chief as it exits any chief, then types `cd <cwd> && env CLAUDE_CONFIG_DIR=<dir> 'COS_CHIEF_PROMPT=<first prompt>' LEDGER_DIR=<ledger> cos chief <its flags> --fresh` (`env -u CLAUDE_CONFIG_DIR` on the default account) in its pane's shell.
The first prompt is `cos: fresh start; the conversation before this one is <id>, transcript <path>: search it with grep for an id when you need its detail, never read it whole. Handoff: <handoff>`;
the transcript is `projects/*/<id>.jsonl` under the chief's Claude config dir, and with none on disk the prompt names the old conversation and the handoff alone.
It counts once a Claude Code process in that pane runs the conversation `chief.json` then records, and that is not the old one.
A `/restart` in place while it is pending keeps the old conversation, so it does not count and sends nothing over Reason: the pass still drops the request on a newer prompt, gives it up after 30 minutes and waits for an idle chief, then starts it on a new conversation.
A chief back on the old conversation, on one `chief.json` does not record, or not back within 30 seconds pops you up with the line to run by hand, which carries `--fresh` and the handoff.
So does a chief that has not exited 30 seconds after `/exit`, the pop-up saying to run the line once its pane shows its shell.
The receipt of a fresh start is filed under the new conversation, so a plain `cos restart-me` from there is refused while nothing it reloads changed, and `--force` asks anyway.
The new conversation has the terms, the shared memory folder and the ledger (`cos board`, `ledger inbox`), and none of the old one's context; the old transcript stays on disk, and the first prompt names it.

**PR tasks.** `cos watchdog --auto` keeps each lead with a PR on its PR's wakes and brings the chief a wake no live session takes.
`cos serve` runs it each minute on every machine unless `cos machine --write --auto-watchdog off` (read each minute, so with no restart) or `COS_AUTO_WATCHDOG=0` in its environment switches it off; `COS_AUTO_WATCHDOG=1` keeps it on whatever `machine.json` says.
Each pass then rings the chief again with each inbox item whose ring is pending (The inbox), a line each; a ledger with none makes no call for it.
It never waits for a ledger's `deliver.lock`: while another ring holds it, the item prints `its ledger's deliver.lock is held, rung again next pass`.
`cos watchdog` alone prints the subscribe or item each PR task would get, and each pending ring as `would ring its chief`; it writes and sends nothing.
A pass that cannot read `rex-agents status --all` subscribes and files nothing: it prints `cos watchdog: rex-agents status --all failed` and exits 1.
Each pass reads the open PR tasks' docs from this machine's `wakes.db`, one read a ledger; a ledger whose read fails gets one line (`<ledger>: PR checks failed: <cause>`) and the pass goes on to the next.
It covers each open task whose PR its doc has not read merged or closed; one never read counts, so a PR that merged unseen is subscribed, then told of its end and reaped.
When that doc lists no entry for the task's lead conversation, in any status, it subscribes the lead (`wakes.subscribe`, `via: ledger`, after any session there), as `cos watch` would: its Reason address, worktree, its pane and its real cwd.
`wakes.subscribe` takes a `via: ledger` subscribe only for a conversation it lists no entry for, so one sent from an older read never overwrites what a later push or `cos watch` wrote, its pane and cwd included.
That covers a push `cos claim-hook` never saw: a `git push` the lead ran in the background fires its `PostToolUse` hook when it starts, before the push lands, so the hook finds no fresh push and subscribes nothing.
A push the hook did see waits on its branch's doc until a read finds the PR, so a lead listed there, under the branch the PR was last read on or else the task's `branch`, is not subscribed or printed: the wakes pass puts it on the PR with `via: push`.
After two of the loop's slower reads (`COS_POLL_S`, 11 minutes in all by default) with the lead still off the PR, the pass subscribes it all the same, since no read of the branch finds a PR that merged before the first one or whose branch is not the task's.
A lead that declined the PR stays declined.
A PR read open whose flagged wake no live session takes is `missed` (no subscriber could take it) and on offer to none, or flagged while the lead has no live pane (a wake the lead acked with `cos ack` before it died stays delivered and never sets `missed`);
a PR only ready to merge files nothing, since `cos queue` holds it for you;
one that another active subscriber owns is not, since that session holds the wake, and neither is one whose lead has a `cos teammate ask` in flight that started under an hour ago.
For it the pass files one inbox item to the driver, keyed `orphan:` and 16 hex digits of the SHA-256 of the PR and wake key (a wake key can outrun the 128 characters an item key holds), and rings the chief with the same text.
A task with no lead, the chief's own, gets no subscribe, and its PR goes to the chief only on a `missed` wake, with `Take it: cos watch <url> --take.` in place of a lead's resume line.
The text names the PR, its flags, the wake key, the task, the lead's resume line and `cos watch <url> --take`.
A ring Reason fails goes again next pass, until Reason delivers it or finds none of the chief's conversations live, and the task's record keeps the item rung; an item answered first ends it too, read from `ledger show` since `ledger inbox` lists open items only.
A new wake key is told again.
A ring counts as delivered only when a chief conversation has a live Reason address and `reason-network send` exits 0 without `queued:` in its output (a send to an offline session is only queued);
the chief is each conversation `cos queue` sends a chief its answers at, a Claude Code chief's from its registry and a Codex or agy chief's from `chief.json`, and it is unreachable only when each of them is.
`<state root>/.sessions/watchdog.json` holds, per task, the last orphan item whose ring went out (an entry an older cos wrote may hold other keys, which nothing reads); a task that ended, or whose ledger is gone, drops its record.

**Promise triggers.** A promise the chief makes, such as "start X after Y merges", "release when the PRs are in", "rerun when load drops" or "check back at 15:00", is a request with a `when`, so cos keeps it with its trigger and the chief does not keep it in its context.
`ledger request --promise --when "<terms>" -- "<text>"` files one, and `ledger set <req> when="<terms>"` gives one to a request already filed, yours included (see Requests).
Its terms are separated by spaces, and all must hold: `<task>`, a task in this ledger, done or dropped (for a PR, its task);
a UTC time passed (`2026-12-03T15:00Z`, seconds optional);
`queue<N`, fewer than N PRs waiting on you (`cos queue`'s ready and stalled items, as `cos start` counts them against `COS_QUEUE_MAX`);
`leads<N`, fewer than N open tasks with a lead in the ledger, requests left out, as `ledger board --json` counts them in `leads` (and `cos start` counts them against `COS_LEADS_MAX`);
and `load<N`, this machine's 1-minute load average below N (as `cos start` holds a lead against `COS_LOAD_MAX`).
`cos/bin/when.py` holds the grammar, and `ledger` loads it by its path; it refuses a term on a task not in the ledger, and any term holding a `/` (a PR URL, or `<ledger>/<task>`) with a line that names the term to use: the PR's task, or a promise filed in the other ledger.
A held request whose stored `when` holds such a term, filed by an older cos, stays held, and `cos promises` prints `check failed:` with that line for it each pass, until the chief sets its `when` again.
A request whose `when` has not fired since it was set reads `held`, owned by `cos`, on `cos board`, with `when <terms>` after its title, where it would read `pending` for the chief; an open ask or a live child task still comes first, and a done child still closes it.
`cos promises --auto` reads each held promise in every ledger here.
Once every term holds, it runs `ledger fire`, which files one item on the request for the driver, from `cos` and keyed `fired:<req>`: `FIRED req-<n>: <text> (when <terms>)`, the text cut at 2000 characters, which the ledger composes from the request as it writes.
Then it rings the ledger's live chief at its address now with that text and `(inbox #<n>)`, once; with none reached the item's ring stays `pending`, and `cos watchdog --auto` rings until one is (The inbox).
The request then reads `waiting` on the driver until the chief answers the item, and `pending` for the chief after.
`ledger fire` checks and writes in one ledger write,
under the ledger's own lock: it files the item only while the set the pass judged still arms the request's `when`,
with no set of its `when` and no FIRED item since (the one `ledger fire` files, keyed `fired:<req>` from `cos` to the driver;
`ledger board --json` gives each request with a `when` and each task `armed`, the seq of the event that set its `when` or `wait_for`, `null` once it fired, and the pass passes it as `--armed`),
the request still reads `held`,
and each term the ledger judges itself (a task here and `leads<N`) still holds;
else it refuses with `not_due`, and the pass files and rings nothing.
The pass judges the other terms (a time, `queue<N`, `load<N`), reading the queue at most once per ledger to find what is due, then reads them again for each due one just before its `ledger fire`, so a read an earlier fire waited past never fires a later one.
So a promise fires once each time its `when` is set, to the same terms too, however many passes run, and `ledger set <req> when="<terms>"` on a fired request arms it again.
Each `ledger` command the pass runs gives up after 20 seconds (the `ledger inbox` reads `queue<N` makes through `cos queue` have no such limit),
and a ledger whose `ledger fire` fails fires nothing more that pass,
so a ledger whose lock another process holds costs the pass one wait,
fires at a later pass,
and the other ledgers fire now.
A term that cannot be read (`cos queue` unread) does not hold that pass, and the pass prints why; one ledger's failure never stops the others.
`queue<N` counts what `cos queue` lists from this machine's `wakes.db`, so it holds on every machine, over the PRs that machine's sessions subscribed to.
Nothing of a promise lives outside its ledger, so a chief restart loses none, and the ring goes to the chief's conversation as it is when the promise fires.
A blocked task's `wait_for` fires the same way,
once each time its `wait_for` is set: a blocked task whose `wait_for` task is done,
as the ledger holds it when it writes,
gets one item keyed `fired:<task>`,
``FIRED <task>: <wait_for> is done; run `ledger set <task> --if wait_for=<wait_for> --if state=blocked state=active wait_for=`, then tell its lead.``,
and the ring;
one whose `wait_for` task was dropped gets `FIRED <task>: <wait_for> was dropped; decide whether <task> still applies, and tell its lead.` instead.
A request's `when`, or a task's `wait_for`, set again closes the task's FIRED item still open (`superseded: <field> set again`), whose command names the old wait;
clearing it with that command leaves the item to the chief's answer, and a `wait_for` set on a request, which fires on its `when` alone, leaves it and its arming too.
An open item keyed `fired:<task>` that is not on the task from `cos` to the driver (on another task, or a human's or chief's ask on it) is no FIRED item: a set leaves it open and it consumes no arming,
and while it is open a trigger otherwise due gets `key_conflict` from `ledger fire`,
and the pass prints `not fired: <why>` each pass until that item is answered and fires the ledger's others;
an open ask on a request itself makes the request `waiting`, not held, so `cos promises` skips its `when`, printing nothing, until the ask is answered.
cos only tells the chief: starting the work stays the chief's.
`cos promises` alone prints each held promise and blocked task's `wait_for`, each term and whether it holds now, and what `--auto` would fire or that it fired already (`ledger board --json` gives a task whose `wait_for` fired since it was set `armed: null`); it writes and sends nothing.
`cos serve` runs `--auto` each minute on every machine, over its own ledgers, unless `cos machine --write --auto-promises off` (read each minute, so with no restart) or `COS_AUTO_PROMISES=0` in its environment switches it off; `COS_AUTO_PROMISES=1` keeps it on whatever `machine.json` says.
Known gaps: a trigger is seen up to a minute late, plus the time a pass takes.

**Lead activity.** `cos board` and `cos queue` read each live lead's pane state from Rex (`rex block call ... program_status`: the record the agent reports with OSC 7501), once per pane.
A working pane is hung when it has had no Rex status update for `COS_HUNG_MIN` minutes (30): its newest report, root or child, arrived that long ago.
A record's `updated_at` is when its last report arrived; it does not track progress.
`cos board` shows the state as `worker=<state>` and a waiting lead's prompt on its row; `cos queue` lists a lead whose pane waits on a prompt first.
A task the chief owns itself (`ledger new` with no `--lead`) has no lead: `cos board` shows it `worker=chief`, `cos revive` skips it as `no lead: the chief owns it`, `cos watchdog` files no no-pane item for its PR, and `cos decide` tells the chief.
`cos verify` and `cos evidence` refuse it as `not a lead's task`, so `cos queue` stalls its ready PR as `not verified at <sha7>: not a lead's task` while it has a `check`, a brief, `needs_review` or `done_items`.
`cos start` on such a task sets `lead=<lead>`, and refuses a task that names another lead.

**The inbox.** A lead sends each `QUESTION:`, `DONE:` or `FAILED:` with `cos tell`, which leaves it in `ledger inbox` (`ledger ask - "<lead>: <message>" --to driver --ring`), so its parent, or a session that opens the ledger after it ends, reads it there.
`cos tell` then rings the ledger's live chief at the Reason address it has at that moment, never the address `cos start` gave the lead, so a parent that restarts with a new address still gets its leads' messages.
`cos flag <ledger|repo> "<issue>" [--evidence <path>]... [--key <key>]`, from any agent here, files a defect it found in another repo as an open `driver` item on that repo's ledger, naming the sender and each evidence path, and rings its live chief;
the same issue again, by `--key` or else a hash of the ledger and the issue, finds the open item.
So does the same message told again by the same sender: while its first item is open, it files no second one, so a lead that timed out can send it again, and one that means to repeat itself changes the words.
A second run rings no one the first one reached, and sends a ring still pending.
Both file their item with `--ring`, as `cos handoff` and `cos promises --auto` do: its ring is `pending` until one reaches the ledger's chief, which `ledger rung` records as `rung`.
A ring holds the ledger's `deliver.lock` from its read of the item to its `ledger rung`,
and sends only while that read shows the item open and its ring pending,
so two rings at once send it once and an item answered before that read is never rung (`ledger answer` takes no such lock, so an answer during the send does not stop it).
Delivery is at least once: a ring whose send went out but whose `ledger rung` failed stays pending, and the next pass sends it again.
When none reaches the chief,
they print `no live chief reached` (a send Reason only queued, for a chief gone offline, included) or `Reason failed` (Reason could not be read, or its send failed),
then `so the next cos watchdog --auto pass that reads this ledger rings its chief`,
and each pass of `cos watchdog --auto`,
which `cos serve` runs each minute unless switched off (PR tasks),
rings the chief with each open item whose ring is pending,
its text and `(inbox #<n>)`,
until a ring reaches it or the item closes,
so a chief that comes back gets it once.
A `ledger rung` that fails after the send says so and leaves the ring pending, so the next pass sends it again.
When no live chief is reached, the lead also sends the message to you with `notify: true`.
A `cos tell` or `cos flag` item with no `--ring`, one filed before it existed, is never rung again;
an answer `cos decide` could not deliver (its `decision:` item) still goes again at your next `cos decide` or `cos queue --next` or `--serve`, and an orphan PR wake through the watchdog's own retry (PR tasks).
A Claude Code chief is rung at the conversation its session registry names, never at the one before its `/clear` (`previous`), which may run elsewhere now.
Reason Network 0.12.17 keys a session to the conversation it saw at its last Reason tool call,
so a chief idle after `/clear` has no address for its new conversation until it makes such a call or restarts: until then a `cos tell` or `cos flag` ring stays pending and a `cos decide` answer waits as its `decision:` item,
and once it has an address the watchdog's next pass rings a `cos tell` or `cos flag` item,
while a `decision:` item goes at your next `cos decide`,
`cos queue --next` or `--serve`.
Reason is the doorbell; the ledger is the mailbox.

**Solo sessions.** A Claude or Codex session with no chief runs `cos watch <PR url>` from its own shell: it becomes a subscriber of the PR's doc in this machine's `wakes.db`, with its conversation, Reason address and directory, and `cos serve`'s loop wakes it as Who gets a WAKE says.
With no subscriber left to take a wake, you get one pop-up per head listing each offline subscriber's resume line, newest push first (`cd <dir> && claude --resume <id>`, `codex resume <id>` or `agy --conversation <id>`); when every subscriber declined, none.
An Antigravity subscriber's line also names why it is offline, and one whose pane is still open names what to do there in place of a resume line.
`cos unwatch <PR url>` declines it, and another session takes it over with `cos watch <PR url> --take`.
Run outside an agent session, `cos unwatch <PR url>` declines every subscriber, those on the PR's pushed branch too.
The `solo` ledger that `cos watch` wrote before stays as history: `cos directory` shows its tasks, and with no open task it gives the other commands nothing to act on.

**Hand-offs.** A session you open outside any lead (a thread) hands a brief it wrote to its repo's chief with `cos handoff <brief> [--repo <dir>] [--evidence <path>]...`, which files it as one request on the repo's ledger, so a lead builds it under the chief's gates.
`cos handoff --where <name>` prints where to write first, `<ledger>/briefs/<name>.md` and `<ledger>/briefs/evidence/<name>/`, then the brief's template from `cos/bin/spec.py`; it writes nothing.
A brief and its evidence live there, never in a session's scratchpad, which is cleared.
`--where` refuses (exit 2) a name that is not a plain file name (empty, holding `/` or a newline, or starting with a dot);
a name whose brief exists, so no thread writes over another's;
an evidence folder whose real path lies outside `<ledger>/briefs/` (a link to a scratchpad);
and a `briefs/`, `briefs/evidence/` or evidence path that exists but is no folder.
It finds the ledger from `--repo` (default: the current directory) as `cos flag` resolves a directory, whatever `LEDGER_DIR` says, a ledger whose chief `cos chief` registered before its first write included.
Before any write it refuses (exit 2) a folder git cannot read, or whose main checkout it cannot read;
a state root it cannot list;
a repo two ledgers share;
a brief or evidence path that is missing, holds a newline or no UTF-8, or whose real path lies outside `<ledger>/briefs/`;
a brief in a subfolder of `<ledger>/briefs/` or not named `*.md`, since its stem keys the request;
a brief whose evidence holds no folder, where the chief and the thread write answers (default evidence: `<ledger>/briefs/evidence/<brief stem>/` when it exists);
and a brief out of the spec's shape, with `spec.py`'s lines and template.
The request names the brief, its evidence, and the sender as `cos flag` names one; its key is `handoff:<brief stem>`, or `handoff#<hash of the stem>` for a stem past 112 characters or holding a character a key cannot, so a second run finds it.
A request with that key that the chief closed (done or dropped) is found too: the run files and rings nothing, and a brief for new work needs a name of its own.
The ring is an inbox item on the request, keyed `handoff-ring:<request>`: it goes to the ledger's live chief once, and with none reached from a second run or from `cos watchdog --auto` (The inbox).
It exits 0 once the request is filed or found, 1 when the ledger refuses a write or a second run cannot read its board, 2 when refused, and 3 with one line when the repo has no ledger on this machine.
The command cannot tell whether you asked for the hand-off: the `handoff` skill (`cos/skills/handoff/`) carries that rule, with when a thread hands off and when it builds the change itself.

cos reads, merges and re-requests reviews on the PRs of a repo whose owner is a logged-in gh account with that account's token (`cos/bin/cos-gh`); an owner with no login gets gh's active account.
It takes the owner from an https, scp-style or ssh-alias (`git@github.com-work:<owner>/…`) GitHub URL.
A lead's `PATH` starts with `cos/shims`: its `git` refuses every `git stash` but `git stash list`, since every worktree of a repo shares one stash, and its `gh` (`cos/shims/gh`) runs as the account that owns the `-R`/`--repo` or `GH_REPO` repo, else the worktree's origin, through `cos-gh`;
`gh auth`, a set `GH_TOKEN` or `GITHUB_TOKEN`, and a call that names no repo run plain gh.

A lead sends its chief `DONE: PR ...` only when a criterion is on its word (below), for the chief to check; any other PR is done once `cos evidence` passes at its head, and until then `cos queue` offers it to you no merge.
A lead reports done as data: `.cos/evidence.json` in its worktree (format in `cos prompt lead`) holds the PR,
the head SHA it tested and,
per done criterion,
the criterion and the command that proves it,
with any test files that prove it (`tests`),
or `run: false` and the lead's own exit and output tail (`claimed`) for one cos cannot run,
plus one to three `review` places (`where`, a `file:line`, and `why` a reviewer should read it first),
assumptions and open risks.
The task's `evidence` field names the file, relative to the worktree or absolute.
`cos evidence <task>` re-runs nothing, and refuses a task that is done or dropped, or that lacks its `pr`, `worktree` or `evidence` field;
it prints `ok <task>: <n> criteria at <sha> (<r> run, <g> red-green, <c> on the lead's word)`,
naming only the parts that are not 0,
only when that file parses,
matches the task's PR (its key, or the key of GitHub's URL for it, as after a rename) and its current head (a SHA of 7 or more characters matches as a prefix),
it names its review places,
each `consults` entry it lists holds `teammate`,
`thread`,
`question` and `outcome` as strings,
the file lists as many criteria as the task asks for (below),
where the task has `needs_review`,
the head had an independent review (below),
and,
with a `check` field,
`cos verify`'s record at that head passed that command and ran the file's criteria (Local check, below),
and on a task with a brief and a `check`,
a proof went red on the base and green at the head or the brief gives its reason for none (below),
then,
with a `check` field,
a `verify: <check> passed at <sha7> (<record>)` line and one `ran: <criterion>: <command>` line per proof,
or `red-green: <criterion>: exit 0 at the head, exit <code> on the base: <command>`,
an `independent review: <teammate> <thread> (<model>) at <sha7>` line,
or with no review `independent review: not required: no needs_review on the task`,
one `consult: <teammate> <thread>: <outcome>` line per teammate consult the lead lists in `consults` (`unverified: consult: …`, with the outcome, when this machine's teammate log has no answer to the task on that thread),
the labels (below),
one `review: <where>: <why>` line per place and one `unproven: <risk>` line per open risk;
else it exits 1 with one `cos-evidence: <task>: <problem>` line per problem on stderr.
A criterion marked `run: false`, and every criterion of a task with no `check`, is on the lead's word, since cos did not run it.
`cos evidence` labels them `1 criterion on the lead's word: <criterion>` or `<k> criteria on the lead's word: <c1>; <c2>`.
After that label it prints `base check could not run: <cause>` when it could not tell whether the base moved over the PR's files (Local check, below).
On a task with a brief and a `check`,
`cos evidence` fails with `red-green: no proof went red on the base and green at the head; ...` unless a proof went red on the base and green at the head (Local check, below),
or a line `red-green: none, <reason>` under the brief's `## Done criteria`,
outside a fenced block,
gives the reason,
which it then prints as a label.
It also fails with `criteria: <c> in <file>, fewer than the <n> asked: ...` when the file lists fewer criteria than the task's `done_items` plus the skills in its `requires`; more pass.
It compares the counts, not what the criteria say.
`cos start` stores `done_items`, how many items the brief's `## Done criteria` held when it checked it, and prints it; a task with none, as one an older cos started, is not counted, and a criterion the chief adds later counts once `ledger set <task> done_items=<n>` says so.
A task `cos start` did not set `evidence_shape=2` on,
whose lead started before cos ran proofs,
needs no such proof or reason: its criteria may keep the older shape (`exit_code`, `output_tail`, `pass`),
read as on the lead's word,
one whose `pass` is false failing as `fails: <criterion> (exit <exit_code>): <command>`,
as before,
and with a brief and a `check` and no red-green proof it prints the label `red-green: not required: <task> was started before cos ran proofs`.
`cos queue` ends a ready PR's ask with the labels, each after `; `, so its listing, `--next` and `--serve` show them, and the merge question names them ([The asker](#the-asker)).
After its verdict,
`cos evidence` posts it as a commit status named `cos` on the PR head,
and so does `cos verify` once its run's head is the PR's: `success` or `failure`,
with one line of at most 139 characters and no link,
such as `check ok · 1 red-green · 1 run · review gpt`,
with `no review` in its place for a head that has none,
or `failed: <the first problem>`.
It posts only in a repo whose owner is a GitHub login `gh auth status` lists on this machine,
and once per verdict,
repo and head (`<state root>/verify/<head>.<owner>.<repo>.status` keeps the last attempt),
then prints `status: posted <state>: <description>`,
with ` (not kept: <why>)` after it when it could not write that file,
or `status: not posted: <why>`;
a `gh auth status` that fails prints `status: not posted: gh auth status failed: <why>` in any repo, a failed post changes neither the verdict nor the exit, and in a repo whose owner is no login listed it neither posts nor prints anything.
`cos queue` judges with no gh call, so it posts none.

**Queue gate.** `cos queue` holds a ready PR to the same verdict.
On a task with a `check`, a brief, `needs_review` or `done_items`, it lists the PR as stalled, `not verified at <sha7>: <first problem>: <line>`, until `cos evidence` would pass at its head, judging the head the PR object last read.
It leaves out one whose base moved over its files, which the pass sends back to its lead (Local check, below).
It judges the task as its `ledger show`,
read after the board,
has it,
and stalls the PR as `its task changed while it was read` when that read's stored `pr` differs from the board's or its state is done or dropped,
or its fields differ while either read gives the task a `check`,
a brief,
`needs_review` or `done_items`.
Like every queue row it is cut at 200 characters, in `cos queue --json` too.
The asker does not ask a stalled PR.
It stays in `cos queue`, and you can still merge it on GitHub.

**Independent review.** On a task with `needs_review`, `cos evidence` refuses a PR head with no review by another model family than its lead's.
`cos start` sets the field from a line `review: <reason>` in the brief's `## Scope` and prints it, and `cos evidence` never reads the brief for it, so a later change to the brief changes nothing.
The chief writes it for a change that can break silently where no test or proof of the brief would show it, such as a stored shape, a delivery or merge path or a migration.
A line with no printable reason, in a fenced block or outside `## Scope` is refused, so indent an example.
After the start, `ledger set <task> needs_review="<reason>"` asks for the review; nothing drops the field: `ledger set` refuses a blank one, and a rerun of `cos start` on a brief without the line keeps it.
With no such field, as on a task an older cos started, a head with no review passes.
A review a reviewer did answer there still counts, and prints.
A lead whose task has no such field asks no reviewer: it sends a `QUESTION:` when it finds such a risk.
A lead fixes nothing its review finds until the chief picks what goes back: it sends every finding in one `QUESTION:` before its PR opens, fixes the picks alone, and gets one fix-delta round on that fix, whose findings wait for a pick too.
Only the lead's and the chief's terms say so; no code counts rounds or holds a PR for a pick.
On a PR already open the lead keeps the review out of its evidence file's `consults` until then, so for a task with `needs_review` `cos evidence` refuses the head, and `cos queue` shows a PR that is otherwise ready as `not verified`.
`cos evidence` reads the review from this machine's teammate log, not from the lead's word.
Only a reviewer reviews: a teammate named `reviewer` or `reviewer-<x>` (a codex lead asks `reviewer-claude`, say), so an answer from `design-advisor` or `optimizer` is no review.
A reviewer's `consults` entry counts when that teammate's `requests.jsonl` here holds an `answered` record on its thread from the task,
whose `model` is of another family than the task's,
and whose `head`,
the asker's worktree `HEAD` that `cos teammate ask` logs,
is the PR head or an earlier commit whose change on the PR's base commit (`baseRefOid`) has the head's patch id.
A family is `claude`, `gpt` or `gemini`, a model ID's first `-` segment; a task whose `model` names none, as an alias such as `opus` does, takes its `harness`'s (`claude`, `codex` as `gpt`, and `agy` as `gemini` when it runs a gemini model); an unknown family on either side never counts.
An earlier commit H counts when `git patch-id --verbatim` gives one id, not empty, to two diffs: H's, from the one merge-base of the base commit and H, and the head's, from the one merge-base of the base commit and the head.
Each diff pins its options (prefixes, 3 lines of context, no inter-hunk context, the myers algorithm, no renames, a binary file's full patch) and runs in an empty repo that borrows the worktree's objects, so no config, attribute or diff driver of the lead's shapes it.
A path is its bytes, so one that holds a newline or a byte that is not UTF-8 keeps like any other.
So a merge of the base whose changes all lie more than 3 lines from the PR's hunks keeps the review,
while a commit of the lead's own that changes the PR's diff,
a change of whitespace inside a line,
a base change inside a hunk's 3 lines of context (though git merges it cleanly),
a conflict resolved beside the change,
an edit in a merge,
and a merge of a branch the base lacks each need another.
An empty commit, or an amend of a message alone, leaves the diff and so keeps it.
A diff that holds a NUL keeps nothing, since `git patch-id` reads no byte past one: in a text file whose first NUL comes past byte 8000, which git diffs as text, a change to a line or its context that holds the NUL needs a review at the head.
A base that holds the head already diffs empty against it, and an empty id keeps nothing, so only an answer at that head stands; nor does a commit with more than one merge-base with the base keep anything.
A git failure judging it,
a base or reviewed commit missing from the worktree say,
or a PR read that names no base commit,
fails the evidence with `independent review: could not judge the answer at <sha7>: <why>` unless another answer counts or the task has no `needs_review`,
when the `not required` line ends with that cause.
An earlier answer that covers the head still counts past one it could not judge.
Of the answers that count, it names the latest by its log time, then by its place in its log, then by its teammate's name.
A teammate on another machine logs its answers there, so its consult stays unverified here and does not count; nor does a review the lead ran itself, or an answer logged before `model` and `head` were.
`cos evidence` reads the evidence file once and judges every field from that read, so a file replaced while it reads GitHub lends it nothing.
Known limits: any local process can write the teammate log, which is cos's record, not the lead's evidence;
a reviewer that declines to review is still logged `answered`;
the logged `head` is the asker's checkout, not the copy or diff the reviewer read;
and a PR retargeted to another base keeps a review of its exact head.

**Local check.** A task's `check` field, set by `cos start --check "<cmd>"`, holds the repo's one CI check, such as `make test` in cos.
The lead commits, then runs `cos verify` before every push: it is the lead's own proof, on its machine, before the head leaves it.
CI is the second net, on Linux, for every pull request (the end of this section), and replaces none of it.
`cos verify` is the installed cos, never the lead's branch, so no commit of the lead's changes the code that records the verdict; the check itself runs the merged tree, the lead's test runner included.
The record it writes is a file the lead's own Unix user can write too (see the open risks).
It refuses a done or dropped task,
a request (`a request, not a lead's task`),
the chief's own task (`not a lead's task`),
one with no `check` or `worktree` field,
a worktree with no commit or with uncommitted changes (commit first),
and a second run while one runs at that head (`<task>: a run at <sha7> is in progress`);
it fetches origin's default branch into a ref of its own as the base (writing no `FETCH_HEAD`),
makes the commit that landing the head on the base's tip lands: the base's tip when it holds the head already,
the head when the head holds the tip,
else the head merged into the tip,
as GitHub merges a PR into its base (`git merge-tree --write-tree <tip> <head>`,
which reads the tip's `.gitattributes`,
not the lead's checkout's,
then `git commit-tree` with the tip the first parent,
a fixed author and committer dated a second after the newer parent's committer date,
and no signature,
so the same head and tip make the same commit),
checks that commit out with `git worktree add --detach` under `<state root>/verify/work/` for the check,
with hooks and sparse checkout off,
runs the check there as `bash -o pipefail -c "<check>"` with stdin `/dev/null`,
in its own process group,
and removes the checkout after.
No git command of its own,
nor `ledger show`,
nor the check,
sees the caller's repository-local git variables (git's own list, `git rev-parse --local-env-vars`: `GIT_DIR`, `GIT_INDEX_FILE`, `GIT_SHALLOW_FILE` and the like) or `GIT_NAMESPACE`,
and replace objects are off,
so the commit checked out is the SHA recorded.
So a head that passes alone fails when the tip's changes break it once merged, as when main gained a PR after the head last ran its check; a head whose merge with the tip conflicts fails with no check run, `conflicts with <default>@<sha7>: <paths>`.
A head fails when the check exits non-zero, moves HEAD or changes a tracked file (a file it writes that git does not track is its output), or leaves a checkout whose HEAD or status git cannot read or cannot start on (`could not read the checkout after the check: <the error>`).
Once the check passes, `cos verify` runs the proofs in the same checkout: the `command` of each criterion in the evidence file the task's `evidence` field names (above), read before the run, in order, as it runs the check, each ended past 600 s.
A command equal to the check takes the check's run, and a criterion marked `run: false` is copied into the record, never run.
A proof fails the head, as `proof <n> (<criterion>): <why>`, when it exits non-zero, runs past 600 s, moves HEAD or changes a tracked file, and no proof runs after one that moved HEAD or changed a file;
one whose command names the lead's worktree, which the checkout lacks, fails unrun, saying so, and a failed one that names `.cos/` says so too.
A proof with `tests` that passed is red-green: each path must be repo-relative and changed in the PR,
from the merge-base to the head,
read as bytes,
and the proof runs again in a checkout of its own of the merge-base with the head's version of those paths laid over it,
where it must fail: exit other than 0,
126 or 127 within 600 s.
So a test that passes without the change proves nothing: `proof <n> (<criterion>): passed on the base <sha7> with its tests laid over: <its last line>` fails the head, as do `could not run on the base (exit <code>): <its last line>` for 126 or 127 and `ran past 600 s on the base`.
On a task `cos start` set `evidence_shape=2` on,
no `evidence` field (`evidence: no evidence field: ledger set <task> evidence=.cos/evidence.json, then cos verify`),
an evidence file it cannot read or not of the shape `cos help evidence` gives (`evidence: <the problem>; write it before cos verify`),
or one whose `sha` is not 7 or more characters of the head (`evidence: at <sha>, head <sha7>: write it for this head`) fails the head;
on a task without it, no proof runs then and nothing is added.
`cos verify` prints `verify: pass|fail at <sha7> in <n>s: <record>`, then each why, one a line, and exits 0 on a pass, 1 on a fail, 2 when it refuses or cannot run, and 130 when interrupted, writing no record unless it had published one already.
When the task's PR head is that SHA, it posts the commit status after the whys and prints its line (above).
The verdict is `<state root>/verify/<sha>.json`: `sha`, `clone`, `base`, `default_branch`, `merge_base`, `merged`, `verifier` (`<version>@<commit>`), `command`, `exit`, `verdict`, `why`, `proofs`, `wall_s`, `load`, `log` and `at`;
a record an older cos wrote holds `units` and `skipped` too, which nothing reads, and no `proofs`, which reads as none.
`proofs` holds,
in order,
one entry per criterion the run reached (none when the check failed): a run proof's `criterion`,
`command`,
`tests`,
`exit` (null past 600 s, or for one refused unrun, whose `tail` then reads `not run: it names the lead's worktree`),
`tail` (its output's last 20 lines, at most 2000 characters) and `wall_s`,
with `base`,
the same three,
for a red-green run;
a claimed criterion's `criterion`, `command` and `claimed`.
`wall_s` covers the check and every proof.
`sha` is the head, the record's key, `base` the tip, `default_branch` its name, and `merged` the commit the check ran on (null on a conflict).
Beside it are its run's log, `<sha>.<attempt>.log` (the UTC time and the pid), which only that record names, so no rerun writes over it, and a run that publishes no record deletes its own;
and `<sha>.running`, whose `flock` a run holds while it runs at that SHA;
every run leaves its marker behind, so only a run's lock on it marks a run live, and a SHA with no marker reads `no record`, since a run makes its marker before its record.
A record passes only while no run holds its marker (a rerun reads `running`, whatever the record says, until it ends), read under a shared lock on the marker that no run can take meanwhile, and only when it is a pass throughout: verdict `pass`, exit 0, and no why (an empty one reads `failed`).
A head passes only until the default branch changes a file the PR changes.
Then, with `base` the record's and the tip as GitHub has it, `cos evidence` refuses the head: `base moved: <default> @ <sha7> changed <n> files this PR changes since cos verify ran on <sha7>: <paths>; run cos verify; if it fails, merge origin/<default>, fix, push`.
A wakes pass that reads such a PR otherwise ready flags it `base-moved`, so it is not ready, `cos queue` leaves it out, `cos board` shows `lead fixing base-moved`, and its lead gets one wake:

```
WAKE base-moved · https://github.com/o/r/pull/12 @ 03ffe30
base moved: main @ 9c1d2e4 changed 2 files this PR changes since cos verify ran on 1f2e3d4: README.md, a.py
do: cos ack <url> "re-checking", then cos verify, which checks your head merged onto that tip; if it passes, end your turn with no push; if it fails, merge main in, fix, cos verify, push once.
no push: cos ack <url> "<why>" (--ask asks your human) · stop: cos unwatch <url>
```

The wake names 5 paths at most, then `and <n> more`; `cos evidence` names them all.
The ack comes first since a check can outlast the ack delay.
A pass at the same head replaces its record with one on the tip, and the PR reads ready again at the loop's next read of it, up to `COS_POLL_S` later, with its CI run, approvals and review kept.
A later tip that changes no shared file again sends nothing; one that does sends one more wake.
The paths are the bytes git gives for the head since `merge_base` and for the default branch since `base`, a rename counting under both names, read in `clone`, the repo's git dir, which outlives the lead's worktree.
The pass and `cos evidence` fetch a tip that clone lacks (30 s at most, onto no ref, once a pass for each clone and tip); `cos queue` takes the pass's result, or looks in the clone when the pass has none or could not tell, leaves the PR out on a shared file, and fetches nothing.
The loop reads a PR up to `COS_POLL_S` after another one merges,
so `cos decide` checks once more right before it merges,
against the tip GitHub has then,
with one such fetch at most: a shared file refuses the merge with that `base moved: ...` line and records nothing,
and the lead gets its wake once the loop reads the PR.
A merge made on github.com itself is outside this check.
When that check cannot run (a fetch or git fails, the clone is gone, GitHub names no tip), the PR stays ready, a merge goes on, the pass tries again at its next read, and `cos evidence`, the queue's row and the merge question carry the label `base check could not run: <cause>`.
An error `cos decide`'s check does not foresee stops no merge either, and one line on stderr names it; a failed fetch or git prints none there.
A PR into another branch than the default one, a head with no passing record, and a record an older cos wrote, with no `clone`, get no such check.
`cos queue` ends a ready PR's row with `verified on <default>@<sha7>`, the record's tip, then `, <n> behind` while the lead worktree's `origin/<default>` is n > 0 commits past it; the merge question leaves that note out, since n moves as origin does and a question that changes is asked again.
Keyed by the SHA alone,
a push leaves the record behind: `cos evidence` refuses a PR head with no passing record of the task's check (`verify: <why>; run cos verify`),
and `cos queue` lists a ready PR at such a head as stalled,
`not verified at <sha7>: <first problem>`,
so it never reaches the merge question.
A passing record proves the check passed on the lead's machine, a Mac, not on CI's Linux: a Linux-only break still shows only where Linux runs.
Open risks: a head whose check or test runner reports a pass without running its tests passes (the diff shows it);
the record is a file the lead's own Unix user can write, so a lead that forges one on purpose passes;
the base is origin in the lead's repo config, which the lead can point elsewhere;
the base is origin's default branch, so a stacked PR is verified against it, not against the PR's own base;
a repo with no `origin/HEAD` is verified against origin's `main`, and refused when origin has none;
the default branch is the clone's cached `origin/HEAD`, so a remote whose default branch changed since is verified against the old one while it still exists;
two forks that share a head SHA share its record, so a pass on one's base passes the other's PR too, and with different checks each run replaces the other's record;
a SIGKILLed run leaves its worktree under `<state root>/verify/work/` and its check's process group running, which a rerun at that SHA does not wait for, and records and their logs are never pruned, a replaced record's log included;
a check that leaves a process in the background is judged on the check's own exit, and what that process writes later lands in the log unjudged;
a replace ref in the lead's repo reaches a unit that runs git itself, since `scripts/test.py` passes a unit only `PATH`, `LANG`, `LC_ALL` and `TMPDIR` (its `PASSED`), not `GIT_NO_REPLACE_OBJECTS`;
a check that reapplies sparse checkout in the verification worktree narrows it again, since that worktree inherits the lead's `core.sparseCheckout`;
a check that needs a git config the caller passes in `GIT_CONFIG_COUNT` or `GIT_CONFIG_PARAMETERS` (`git -c`) runs without it, since git lists both as repository-local;
the merge onto the tip reads the lead repo's `info/attributes` and global attributes file beside the tip's `.gitattributes`, and runs any merge driver the lead's repo configures;
a record stays a pass once the tip moves on in files the PR does not change, so two PRs that break one behaviour from different files still land, and the head shows only as `n behind`, counted against the lead clone's last fetch of origin, not origin itself;
a default branch force-pushed back past `base` is compared from where the two fork, so a file only a dropped commit changed is not seen;
the record is written on the machine that runs `cos verify`, so a lead on another machine than the chief's leaves its PR stalled in that chief's `cos queue`.
In cos, `test.yml` runs `make test` on Linux for every pull request: when it opens or reopens, on each push to it, and when a draft is marked ready.
A draft gets no run, a push cancels the run of the pull request's earlier head, and a label starts none, so no head runs twice for one.
It also runs on any branch by hand (`gh workflow run test.yml --ref <branch>`), and on main nightly when main moved since its last green run.
cos is a public repo, where GitHub's standard runners cost nothing, so every head gets the run: it catches what differs under Linux (dash as `/bin/sh`, GNU tools, `pgrep`, `kill`), which `cos verify` on a Mac cannot.
A pull request with no checks, or only checks GitHub never started, counts as green 2 minutes (`COS_NO_CHECKS_S` seconds) after its `PR` object first read that head so.

Leads keep ownership of their PRs when follow-up requests arrive.
Their brief names the starting revision, review scope and verified test runner.
For new work whose shape is open, the chief sharpens the brief first (see `cos/agents/brief.md`'s Sharpen rule, printed by `cos prompt brief`) and quotes the user's request under `User's words`.
Existing-PR maintenance reviews the assigned changes; a new feature reviews the full diff.
Detailed logs stay in evidence files, and messages carry decisions and changes.

For a shared failure, record its evidence and fix owner once in the ledger.
Affected leads compare their failing logs, reuse the diagnosis and keep doing independent work.
When a lead has nothing left until that fix lands, park it:

```sh
ledger set <lead> state=blocked wait_for=<fix-task>
```

`cos board` names the wait: `waiting on <task>`, `continue after <task>` once it is done, or `check dependency <task>` when it is missing or dropped, its own wait is broken, the waits form a cycle, or the lead is not `blocked`.
Nothing holds the lead's PR wakes meanwhile.
Once the dependency is done, `cos promises --auto` files a `FIRED <task>` item in the chief's inbox and rings it (see Promise triggers); the chief sets the lead active and tells it:

```sh
ledger set <lead> --if wait_for=<dep> --if state=blocked state=active wait_for=
```

`--if key=value` (repeatable; key is `state`, `lead`, `title` or a field; an empty value means unset) makes `ledger set` refuse with `condition_failed` unless every condition holds when it takes the lock, so a wait the lead changed first is never overwritten.
A task without a PR must be marked done by its owner after verifying the result.

## Files

| File | Purpose |
|---|---|
| `cos/cli.py` | The `cos` command: runs each tool in `cos/bin/` (its `SCRIPTS` table), and itself handles `pr`, `watch`, `unwatch`, `ack`, `prompt`, `profile`, `memory`, `install-launchd`, `update`, `version` and `help` |
| `cos/serve.py` | `cos serve`: the wakes loop, the host and the minute loops as threads of the one process launchd keeps alive |
| `cos/chief.py` | `cos chief`: picks the repo's ledger, records `chief.json`, opens the asker beside it and launches the chief |
| `cos/memory.py` | A repo's chief memory under `<state root>/memory/`, shared by every chief of the repo, `cos memory migrate` and `cos memory sync` |
| `cos/directory.py` | `cos directory`: task assignments, each PR's last state and subscribers in this machine's `wakes.db`, and current Reason addresses |
| `cos/bin/` | The tools, Bash scripts and Python ones (for the system `python3`), run from the installed package; `actions.py` finds the Claude Code accounts and reads their transcripts; `keys.py` is the change key parser (`change_key`, `change_ref`); `prstate.py` is a PR's facts from GitHub, the one state derivation (`derive`) and the board renderer; `change.py` is the live read of a change's state, `prstate.states` then `derive`; `effects.py` holds the subprocess, git, ledger, Rex and Reason helpers and the WAKE packet's fallback; `wakes.py` is `cos wakes`, the one reader and writer of `<state root>/wakes.db` and the pass `cos serve` runs each minute, `rules.py` is the one reader of the rules `cos set` writes there, and `deliver.py` the deliver a pass runs on a session of its machine; `board.py` is `cos board` and the readers of a PR doc that `cos queue` and `cos watches` share; `claim.py` is `cos claim-hook`, which writes each push to its branch's doc; `terms.py` is `cos terms`, the one renderer of a chief's and a lead's terms, which `cos chief` imports and `cos start` runs; `audit.py` is `cos audit`, which reads transcripts with `actions.py`; `report.py` is `cos report`, which reads the ledger, the reviewer logs through `waiting.entries` and transcripts with `actions.py`; `verify.py` is `cos verify`, the one reader of its records (`read`, through `checked`), and `cos evidence`: `judge`, the verdict on a PR head, which `cos queue` runs too, holding the rule by which a later head keeps an earlier head's review (`keeps`); `close.py` is `cos close`, which shares `shell.py`, what the Bash tools got from the shell, with `cos evidence`; `leftovers.py` is `cos leftovers`, with the table of the names older versions wrote |
| `cos/ledger/` | ledger: the `ledger` command and `cos ledger` (`cli.py`), the event fold (`model.py`) and the locked log (`store.py`) |
| `cos/agents/` | Prompts: `cos.md` (the chief), `brief.md` (the chief's rules for a brief and `cos start`, printed by `cos prompt brief`), `asker.md` (the asker's loop), `lead.md` (each lead's terms, appended to its system prompt), `teammate.md` (the contract every teammate's role follows), `teammate-profile.md` (the role `cos teammate new` writes), `teammate-tidy.md` (the prompt of `cos teammate tidy`), `lead-codemode.md` (a Code Mode lead's terms), `harness/` (each harness's preface: `claude-code.md`, `codex.md`), `poteto/` (the lead's `LEAD.md` and its overlay per harness) and `teammates/` (the packaged roles `reviewer.md`, `design-advisor.md`, `optimizer.md`, `rsi.md`) |
| `cos/teammate.py` | `cos teammate` and `cos teammates`: the answer loop behind a teammate's mailbox |
| `cos/launchd/` | The `com.0xjgv.cos` launchd job template |
| `tests/` | Bash tests per tool, `test_cli.py` for the command, `test_ledger.py` for ledger, `test_wakes_pr.py`, `test_wakes_poller.py`, `test_wakes_close.py`, `test_wakes_decide.py`, `test_wakes_deliver.py`, `test_wakes_subscribe.py`, `test_wakes_store.py` and `test_wakes_e2e.py` for `wakes.py` through `wake_harness.py` (a scratch state root, a clock the test sets and a fake of what a pass reaches), and `test_restate_cutover.py` for the cutover; a `tests/<stem>.md` beside a test says what it covers |
| `scripts/package.sh`, `install.sh` | The release: wheel, installer and checksums; `cos/install.sh` links the installer into the wheel for `cos update` |
| `scripts/restate_cutover.py` | Carries the Restate state of the machine that ran restate-server into its `wakes.db` once, before `make install` or `cos update main` installs ([Install](#install)) |
| `scripts/release.sh`, `.github/workflows/release.yml` | Tag and publish |
| `changes/`, `scripts/changelog.sh` | Each PR's changelog entry as its own file, which `sh scripts/changelog.sh X.Y.Z` folds into `CHANGELOG.md` at release; `scripts/release.sh` refuses while one is left |
| `scripts/reflow.py` | Puts each sentence of a Markdown file on its own line; `make test` runs its `--check` on `README.md`, `AGENTS.md`, `tests/*.md` and `changes/*.md` |
| `scripts/test.py`, `Makefile` | The runner `make test` uses, one process per unit, each killed and failed once it runs 900 s (`--timeout`), and the `test`, `package`, `install` and `release` targets |
| `.github/workflows/test.yml` | `make test` on Linux, for every pull request, by hand and nightly (Local check) |
| `cos/shims/` | What a lead's `PATH` finds first: `gh` as the repo owner's account, and `git`, which refuses `git stash` |
| `cos/skills/` | The `handoff` and `teammates` skills an install links into each Claude Code config and `~/.agents` |

The state root is `${COS_STATE:-${XDG_STATE_HOME:-~/.local/state}/cos}`; the sections above say what each file holds.

| State file | Purpose |
|---|---|
| `cos-<repo dir>/` | A chief's ledger (`LEDGER_DIR`): `events.jsonl`, `chief.json`, `chief.reopen.json`, `asker.json`, `asks/`, `board-cursor/`, `teammate-waits/`, `briefs/`, `wakes.jsonl` and its locks |
| `machine.json` | This machine's name, Rex address, notify person and switches (`cos machine --write`) |
| `wakes.db`, `wakes.lock` | This machine's wakes, the PRs and branches its sessions watch, and the lock one pass of the loop holds |
| `memory/<owner>-<repo>/` | The repo's chiefs' shared memory |
| `teammates/<name>/` | A teammate's runs, cursor and `requests.jsonl` |
| `verify/` | `cos verify`'s records and logs |
| `.sessions/` | The hooks' state: `hook.log`, `pushes`, `ended/`, `restarts.json`, `restart-me/`, `terms/`, `watchdog.json` |
| `serve.lock` | One `cos serve` per machine |
| `deliveries.json` | deliver's close results, kept a week per PR, conversation and end, and its pop-up for a session off Reason, kept a week per conversation |
| `.restate/`, `boot/` | The data dir restate-server kept on the machine that ran it, left in place, and the LaunchDaemon files an admin installs |
