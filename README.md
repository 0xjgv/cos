# cos

The chief of staff's tools, as one installed package with two commands, `cos` and `ledger`.
A chief (`cos chief`, also used by `ses cos` in `~/.utils`) drives leads, each a Claude session in its own worktree with one PR, and keeps their state in a [ledger](#ledger) under `${XDG_STATE_HOME:-~/.local/state}/cos/<session name>`.
Moved out of `~/.utils` at 5cda6bf so chiefs and leads run a versioned, checksummed release instead of a live dotfiles checkout, like `s1r`.

## Install

cos is a private repo, so anonymous downloads fail.
With [uv](https://docs.astral.sh/uv/) and a `gh` logged in to an account that can read 0xjgv/cos, install the latest release:

```sh
gh release download -R 0xjgv/cos -p install.sh -O - | sh
```

When that account is not `gh`'s active one, the download fails with `release not found`.
Export its token first, so both the one-liner and the installer's own downloads use it (`cos update` needs it too):

```sh
export GH_TOKEN=$(gh auth token -u 0xjgv)
gh release download -R 0xjgv/cos -p install.sh -O - | sh
```

The installer fetches `checksums.txt` and `cos-<version>-py3-none-any.whl` with anonymous `curl`,
then with `gh release download`,
checks the wheel's SHA-256,
keeps it under `~/.local/share/cos/releases` (`COS_HOME`) and installs it with `uv tool install` into `uv tool dir --bin` (`COS_BIN_DIR`),
usually `~/.local/bin`.
uv fetches a Python 3.11 or later when none is installed, and the wheel's one dependency, `restate-sdk[serve]`, from PyPI, so an install needs the network.
The orchestrator runs restate-server, which comes from Homebrew:

```sh
brew install restatedev/tap/restate-server
```

Pin a release with `COS_VERSION`:

```sh
gh release download -R 0xjgv/cos -p install.sh -O - | COS_VERSION=v0.4.0 sh
```

Once installed, `cos update` runs the installer bundled with the installed version for the latest release, and `cos update vX.Y.Z` installs that release.
Either does nothing when that version is already installed.
Every install then runs `cos install-launchd --refresh`: it stops this install's old heartbeat loops and retired commands (such as an old `cos teammate serve`),
removes launchd jobs that run this cos but that it no longer ships (the distill, durable, doctor, teammate host and heartbeat jobs),
and,
when a job here runs this cos,
installs this machine's jobs with their own `PATH` and `REX_SERVER` and restate-server state dir.
A job loaded with the same file keeps running, and a job disabled in launchd stays off;
`com.0xjgv.cos` is restarted even then, so `cos serve` runs the new code: `launchctl kickstart -k` for a LaunchAgent, a SIGTERM to its pid for a LaunchDaemon (it runs as you, so no `sudo`; launchd's `KeepAlive` starts it again).
On the orchestrator the refresh first waits,
at most 2 × `COS_DELIVER_S` (180 s),
until restate-server shows no invocation `running`,
`ready`,
`suspended` or `backing-off`: one in flight at the restart replays on the new code,
and a handler whose Restate operations changed jams it,
holding its PR,
branch or session until killed (#133).
It prints `Waited <n> s for the Restate invocations in flight to finish` when it waited, and nothing when nothing was in flight.
A `paused` invocation never drains by itself, so the refresh names it and does not wait; `cos doctor` prints its `restate inv resume` and `kill` lines.
At the cap the refresh names what is still in flight and restarts anyway, and an admin API that does not answer for the whole cap means a restart with no drain.
A LaunchDaemon whose file changed waits for the admin's commands, which restart `cos serve` with no drain.
Until they run, the old `cos serve` keeps the old code, and `cos doctor` on the orchestrator says so.
A refresh does nothing on a machine where no job runs this cos.
Update the orchestrator first, then every other machine.
A deliver request or reply that changed between two builds can fail between them with no error, as with #134, so `cos doctor` on every other machine reports an orchestrator whose endpoint runs another commit than this machine's install.
An install into other directories (`COS_BIN_DIR`, `UV_TOOL_DIR`, `COS_HOME`) needs the same variables on `cos update`.
To uninstall, run `uv tool uninstall cos`; `rm -rf ~/.local/share/cos` drops the kept wheels.
Releases are not signed: the checksums come from the same release as the wheel.

Build and install from this checkout:

```sh
make test      # every test
make package   # dist/: cos-<version>-py3-none-any.whl, install.sh, checksums.txt
make install   # installs dist/ with `uv tool install --force` into `uv tool dir --bin`
cos doctor     # check the machine
```

`scripts/package.sh` stamps the wheel with the latest tag and the commit it builds from (`git describe --always --dirty`), so `cos version` prints `0.9.0 (d2dbe0d)`, or `0.9.0 (d2dbe0d-dirty)` from a checkout with uncommitted changes to tracked files.
`cos doctor` compares commits, not versions, since every build between two tags reports one version.
Two dirty builds of one commit read as the same build.

One install gives two commands from one wheel, `cos` and `ledger`, at one version.
It also uninstalls a standalone `ledger` uv tool if one is left: that tool's record still claims the `ledger` command, so uninstalling it later would delete cos's `ledger`.
It links the `teammates` skill it ships into `${CLAUDE_CONFIG_DIR:-~/.claude}/skills/teammates`, and into `$COS_LEAD_CONFIG`'s when that is set, so Claude Code sessions and leads can load it, an up-to-date rerun included.
It renews a link into a cos install or a dangling one, leaves your own directory or link there alone, and only warns when it cannot link.

`make install` honours `UV_TOOL_DIR`, `UV_TOOL_BIN_DIR`, `COS_HOME` and `CLAUDE_CONFIG_DIR`, so a trial install can go to a throwaway directory.
It points the installer's `COS_DOWNLOAD_BASE` (the release base URL, or a directory holding the assets) at `dist/`, and a directory is always installed, since a rebuilt wheel may keep its version.
The wheel's version is the latest `v*` tag reachable from HEAD (`make release` tags the next one; there is no version commit): `cos start` records it on every task.

## Commands

| Command | What it does |
|---|---|
| `cos chief [--harness claude\|codex\|agy] [<harness args>]` | Launches an interactive chief of staff session: Claude Code, Codex or agy ([Harnesses](#harnesses)) with `cos/agents/cos.md`, `LEDGER_DIR` (`~/.local/state/cos/cos-<repo dir>` when unset, or `cos-<repo dir>.<harness>` when a chief on another harness recorded that one first: [two chiefs](#two-chiefs-for-one-repo)), `LEDGER_AS=driver` and `COS_ROLE=chief`. One chief per ledger: it records the chief's processes (pid and start time), conversation, Rex pane, directory and its own flags in `<ledger>/chief.json`, and refuses a second while that process runs, printing its conversation (as Claude Code's own session record has it, after any `/clear`), Reason address, Rex session and pane and the resume lines. A chief that exited does not block (it prints `cos chief --resume <id>` to reopen it), nor does `--resume` of the recorded chief. In Rex it opens the side pane beside the chief ([below](#the-side-pane)); `--no-side` skips it. Its memory is the repo's folder `~/.local/state/cos/memory/<owner>-<repo>` (from its `origin` remote, else `cos-<repo dir>`), shared by every chief of the repo on any Claude Code account or harness: a Claude chief gets it as its `autoMemoryDirectory`, a Codex or agy chief in its prompt, with the format and `MEMORY.md` as it stands. `cos help chief` names the human's override |
| `cos memory migrate [--config <dir>]...` | The human runs it once in a repo, by hand: nothing migrates on its own. It copies each Claude Code account's own memory of the repo (`<config dir>/projects/<main checkout's path, each character but a letter or digit a dash>/memory`, for each config home cos knows holding `projects/`: `$CLAUDE_CONFIG_DIR`, `COS_LEAD_CONFIG`, `~/.claude` and each `~/.claude-<account>`, not a backup such as `~/.claude-work.bak`, or each `--config <dir>`) into the chiefs' shared folder, renames it `memory.pre-cos` and links its path to that folder. A file that differs from one already there is kept beside it as `<name>.<config dir><ext>`, said in the output, and `MEMORY.md` gains the lines it lacks, pointing at that copy. Nothing is deleted, a second run prints `nothing to migrate`, and a failed copy exits 1, leaving that folder as it was |
| `cos watch <PR url> [--take]` | From a plain agent session (no chief): subscribes this session (conversation, Reason address, cwd) in Restate's `PR` object for the PR (`PR.subscribe`, keyed `watch:<url>:<conv>:<take>:<id>`, a fresh id per run); `cos durable serve` wakes it when the PR needs work, after any session already subscribed. `--take` puts this session first and makes it the owner. Refused for a session that declined the PR, until `--take`. Exits 1 with the reason when restate-server fails |
| `cos unwatch <PR url>` | Declines the PR for this session (`PR.decline`, keyed `decline:<url>:<conv>:<id>`): its later pushes and watches stay declined until `cos watch --take`. Outside an agent session it declines every subscriber, those still on the PR's pushed branch too (one `gh` read finds the branch). Exits 1 with the reason when restate-server or that read fails (see Who gets a WAKE) |
| `cos ack [--ask] <PR url> <reason>` | From the session a WAKE reached, when the wake needs no push (a review with nothing to fix, a check that fails on `main` too, a thread that waits on you): answers it (`PR.ack`, keyed `ack:<url>:<conv>:<id>`). The ack timer then marks no session `no ack` and pops nobody up; the session stays the owner, and the same state does not wake it again, while a new one does. `--ask` also pops you up once with the reason as its question and the session's resume line. The reason is every word after the URL. Exits 1 when this session holds no delivered wake on the PR or restate-server fails, and outside an agent session, where it sends nothing (see Answering without a push) |
| `cos flag <ledger\|repo> "<issue>" [--evidence <path>]... [--key <key>]` | From any agent on this machine: files a defect it found in another repo's code, cos's own included, as an open inbox item for that repo's chief (`ledger ask - --to driver --as flag`), naming the sender (ledger, `LEDGER_AS`, conversation, repo, branch, commit) and each evidence path, and rings that ledger's live chief at its current Reason address (`review_queue.send_chief`), never at a session name. The target is a ledger's name under the state root, `cos-<target>`, a directory (the ledger whose chief's `chief.json` cwd shares its main checkout), or `owner/repo` or a GitHub URL (the one whose chief's `origin` it is); several or none is refused (exit 2), since a ledger lives on its chief's machine. The item's key is `--key`, else `flag:<hash of the ledger and the issue>`, so the same issue flagged again, by anyone, finds the open item and rings no one. With no live chief the item waits in the inbox, which the chief reads at its next start. Exits 1 when the ledger refuses the write |
| `cos claim-hook [--harness <kind>]` | On `PreToolUse`, the guard: refuses `gh pr merge`, a merge API call and a production deploy in an agent session (Harnesses). A Claude Code `PostToolUse` hook on `Bash`: subscribes the session that pushed a branch to that branch (`Branch.subscribe`), so its PR wakes that session first. As a `SessionEnd` and a `SessionStart` (`resume`) hook it takes the session off its PRs while it is closed (`PR.session`), and records a clean end in `.sessions/ended/<conversation>` (its `reason`; a hangup's `other`, from a closed or killed pane, is not clean), which the next `SessionStart` removes, so `cos revive --auto` never resumes it. As a `Stop` hook it records each wake the session leaves unanswered in `.sessions/stops.jsonl` and, with `cos machine --write --stop-gate block` on the orchestrator, refuses that stop once (`Owner.stop`; see Stop gate). As a chief's `UserPromptSubmit` hook (agy's `PreInvocation`, invocation 0) it files the human's prompt as a ledger request ([Requests](#requests)); a Claude Code chief's also hands it the ledger's waiting decisions to ask, and its `AskUserQuestion` hooks record your answers and close a question left unanswered ([Decisions in the chief](#decisions-in-the-chief)). See Who gets a WAKE |
| `cos board [--live]` | The board (`cos/bin/board.py`): each PR as its `PR` object last read it, in one admin SQL query, and each lead's pane from Rex, no GitHub call and no write; `--live` reads the open tasks' PRs from GitHub instead, and writes nothing. Last come the ledger's open requests, grouped by owner ([Requests](#requests)), from the ledger alone. Exits 1 when the ledger read or Rex fails, or when Restate does not answer (one line, after the requests; `--live` still prints the board) |
| `cos board --all [--live]` | Every ledger's board on this machine: one section per ledger beside `$LEDGER_DIR` (else under `~/.local/state/cos`), from the same one admin query, no GitHub call and no write; `--live` reads GitHub for each ledger |
| `cos directory [target] [--all] [--archive] [--json]` | Finds task and PR owners and assignment history. Reads local records and resolves addresses through Reason. Also lists the subscribers of Restate's `PR` objects for the matched PRs (all of them with no target), the owner marked; an admin API that does not answer shows as an `unreachable` error and leaves the exit status alone |
| `cos queue [--json]` | Everything that needs you across every ledger `cos board --all` walks, one ranked line each: leads waiting on a prompt first, then asks for `human` oldest first, then PRs ready to merge (one held by its `after` field is not listed; a `cos watch` PR while its Restate `PR` object reads it approved or needing no review, green and mergeable at a head not yet decided, and a `cos watch` subscriber has not declined it, as `watch:ready:<o/r#n>`; a PR only pushed is not listed), then stalled PRs. Each line: rank, id (`<ledger>:<kind>:<task or #n>`), age, task, PR, the ask. Reads the ledgers, Rex and, in one query, restate-server's admin SQL API (`COS_RESTATE_ADMIN`): each task's PR as its `PR` object last read it, and the `cos watch` PRs; when it does not answer, the ready, stalled and `cos watch` items are left out and it exits 1: no `gh` call, no write. The `solo` ledger is not read |
| `cos decide <id> approve\|reject\|note [--reason <text>]` | Records your decision on a queue item as a `decision` event in its ledger (`ledger decide`: item, verdict, reason, PR head sha, time, `by: human`), then acts: an ask is answered with the verdict and reason; a ready PR's approve merges it first, as the repo owner's gh account with the repo's default merge method and only at the head the item shows (`--match-head-commit`; a failed merge records nothing); a stalled PR's approve prints the PR to merge on GitHub; every approve or reject of an ask, a ready PR or a stalled PR then tells the asker in one line (the item, the verdict, the option's text, the reason; a PR's reject asks for changes): an ask's asker is its task's lead, or the ledger's chief (from `chief.json`'s live process) for a task-less ask, and a PR's is its task's lead. The same `ledger decide` write files that line as an inbox item for the asker, keyed `decision:<id>#<seq>`; `cos decide` sends it to the asker's live session over Reason, else reopens a gone lead with it, and closes the item once it arrives. An answer that can no longer help (the lead's task ended, its PR merged or closed) closes its item undelivered and says so. An asker it cannot reach keeps the item, `cos board` shows it, and `cos decide` exits 1 so you tell it. `cos decide`, `cos queue --next` and `cos queue --serve` first retry each such item an earlier run left open, a crash between the record and the send included; a send holds the ledger's `deliver.lock` and goes only while its item is open, so two runs never both send it; one approve or reject per item and PR head (`ledger decide` refuses a second under its lock), and either drops the PR from the queue until its head moves; a waiting prompt is recorded only and its pane printed (it never answers a prompt); `note` records only. A `watch:ready:` item writes no ledger: its approve merges the same way, then every verdict goes to the PR object's `PR.decide` (keyed `decide:<url>:<sha>:<verdict>`, a note's key ending in its reason's digest), which records it once per head (one approve or reject, each distinct note; a repeat changes nothing) and sends a reject's reason to the owner, else the next active subscriber (at the address Reason resolves, else the one stored); with none reached it exits 1 so you tell it. `reject` and `note` need `--reason`. An id not in the queue now is refused and nothing is written. Only the human decides: it refuses unless you run it in your own terminal ([Only the human decides](#only-the-human-decides)) |
| `cos queue --next` | The queue one item at a time in the terminal: the first item in full (task, PR, its status and diff, the whole ask, its options with the recommended one first), then one keystroke: `1`-`9` approves with that option, Enter with the recommended one, `a` approves (a ready PR after a `y`; one its chief sent back, `held`, never), `r` rejects and `n` notes (each asks its reason), `/` types a reason first, `s` skips the item for this run, `q` quits. Each decision goes through the same code as `cos decide`, then the next item shows. It keeps nothing but its skips, so a rerun starts at the first open item. It refuses inside an agent, as `cos decide` does |
| `cos queue --serve [--port N]` | The same queue as a page on 127.0.0.1 for batch review (`j`/`k` move, `a` approve, which asks before it merges a ready PR, `r` reject, `n` note, `1`-`9` an ask's option, a reason box; light and dark, phone width), each item with its PR's status and diff summary; `v` switches to a board of every open task across ledgers: needs you, lead working, waiting, done (24h), calling the same code as `cos decide`. Every request needs the random token printed in its URL and a local `Host`; a decision also needs a local `Origin` and a JSON body, else 403. A decision carries the head sha the page showed, and is refused (409, nothing recorded) when the item's head has moved since. |
| `cos side <ledger>` | The side pane `cos chief` opens beside the chief ([below](#the-side-pane)): the open requests at the top, always open, then the ledger's open PRs in merge order with their status (read-only, each a link), then a row naming the selected item's recommended action and its key, a line counting other ledgers' items, the ledger's `cos queue` items one row each with the selected one in full below them, decided with `cos queue --next`'s keys through the same code (`j`/`k` move the selection), and the keys the selected item takes, in words (`?` shows them all). It refuses inside an agent, as `cos decide` does. `cos side --open [<ledger>]`, from any terminal or agent, puts the pane back beside the ledger's live chief as `cos chief` does, or refuses and says how to fix it |
| `cos watches [--json]` | Every watched PR, one line each, and why: a ledger task, or a subscriber in Restate's `PR` object, or its `Branch` object before the PR opens (`restate:<how it subscribed>`, from `cos watch` or a push, read from the admin SQL API at `COS_RESTATE_ADMIN`; it marks the owner, shows each subscriber's subscription status and session liveness, and the pending wake, and links the object's invocation timeline in the Restate UI; an admin API that does not answer leaves those rows out, sets the JSON `restate` field to `unreachable: <reason>` and exits 1, as any failed read does). Each watcher's session: conversation, Reason address, live, gone or unknown (from `rex-agents status --all` for a lead's pane and `reason-network who` as the conversation; a failed read is unknown, never an error), worktree; the PR's checks, review, mergeable, flags and threads from its `PR` object's last read (none before the first read); the last push; the last WAKE in `wakes.jsonl` and its outcome, and open alerts, both left by earlier builds. A row is flagged when a session woken for an open PR is gone or unknown, or is a lead whose pane is live with no Reason session. A PR Restate holds ended is left out. No `gh` call, no write. Claim files, the heartbeat's old `watch:` marks and its old `.sessions/pr-state.json` and `.sessions/wakes.jsonl` are not read |
| `cos watches --serve [--port N]` | The same rows as a read-only page on 127.0.0.1, flagged rows first, with a feed of events newest first (wakes and outcomes from every `wakes.jsonl` and the inbox items cos opened as `heartbeat`, both left by earlier builds), filtered by PR, with each Restate PR's timeline linked; it refreshes every `COS_POLL_S` seconds (330) and on its button. Every request needs the random token printed in its URL and a local `Host`, else 403; it takes no POST |
| `cos pr <lead\|number\|PR url>` | One PR's live state from one GraphQL call: head, mergeable, checks, review, open threads, ledger fields and flags. Read-only |
| `cos start <lead> …` | Starts a lead: task, worktree, terms and launch in one rerunnable step, the lead a pane in the ledger's playground, the Rex session `<ledger>-leads` (see Lead panes), refused before any change while an open task in any ledger (another chief's included) holds the branch in that repo, naming the task and its ledger (wt-impl would put both leads in one worktree; a ledger it cannot read refuses too), and while `COS_QUEUE_MAX` PRs (5) wait on you across every ledger (`cos queue`'s ready and stalled items; it names them and prints the rerun line, and an unreadable queue only warns), and for a request's ID (`req-<n>`: start a task, then `ledger set <task> request=<req>`), the terms as the lead's appended system prompt (`x.terms.md` beside brief `x.md`, or the end of the brief when rex-agents lacks `--append-system-prompt-file`); `--recover` relaunches a lead whose conversation is lost, after rerunning `wt-impl <branch>` from the root to refresh its worktree's include files (a failure only warns); `--code-mode` pilots Claude Code's Code Mode on one lead (`mode=codemode` on the task, kept by `--recover`, split out by `cos retro`; `--recover --code-mode` is refused); `--requires <skills>` records the skills, joined by commas, that the lead must run on its PR diff (`requires=<skills>` on the task, kept by a rerun without the flag, refused when malformed and with `--recover`), and the lead terms tell the lead to read the field, run each skill and add a `skill <name>` criterion to its evidence; `--check <cmd>` records the repo's one CI check (`check=<cmd>` on the task, refused empty and with `--recover`), which the lead runs with `cos check` before each push (see Local check); `--account <name>|default` starts a Claude lead on that Claude Code account (`account=<dir>` or `account=default` on the task, which `cos failover` updates and `--recover` keeps; see Lead accounts); `--profile <name>` gives the lead a profile (see `cos profiles`): its terms added after the lead terms, its harness, and its skills, plugins and memory as Claude Code settings passed with `rex-agents launch --settings` (`profile=<name>` and `harness=<spec>` on the task, kept by `--recover`, split out by `cos retro`). A Claude lead runs its profile's `permission_mode`, else `bypassPermissions`; a mode other than `bypassPermissions` is recorded as `permission=<mode>` on the task from the worker's rex-agents record once it launches, and cleared when a relaunch runs `bypassPermissions`, for `cos retro` to split out. The profile and its required plugins must be available. A Codex profile with inline files requires Rex support for `--append-system-prompt-file`. With no `--profile`, `cos start` gives the lead the `lead` profile, and `--profile default` refuses, naming the change, and so does `--profile poteto-sol`, naming `--harness codex:gpt-6.2-sol:high --why <reason>`. `--recover` keeps the task's recorded profile and records the one it relaunches as: a task with none (a plain lead's, from before) relaunches as `lead`, and so does one recorded as `poteto` or `poteto-sol`, the lead's old names (`poteto-sol` on `codex:gpt-6.2-sol:high` when the task records no harness, model or effort). `--harness <harness:model[:effort]>` overrides the model and effort for one launch, picks a profile's overlay for its harness, and needs `--why "<reason>"`, one line recorded as `why=<reason>` on the task (refused with `--recover`). Every start records the resolved model ID and effort as `model=` and `effort=` on the task, and `--recover` relaunches on them rather than on the harness's alias, which may since name another model (a task with none recorded relaunches on its harness, and records them). A launch over the limits is refused before any change, and a retired recorded model stops `--recover` before the refresh and any resume, while a rex-agents record on another model or effort than the task's is relaunched on the task's, never resumed (see [Model limits](#model-limits)). With an older rex-agents that lacks `--settings`, the lead keeps its own memory, skills and plugins, and cos start says so. A failed step says `start failed: <step>: <error>` on the task (`recover failed:` under `--recover`). `--recover` writes the brief `<brief>.recover-<n>.md` and says `recovered: <that brief>` on the task once launched; a rerun before that line rewrites the same brief. A terms file beside the brief that lacks the lead terms is refused, `--recover` included. The lead's PATH starts with `cos/shims`. Its `git` refuses a direct `git stash` (the stash is shared by every worktree of a repo); it does not see git found by absolute path, git aliases, hooks, `--autostash`, or a lead resumed from a record made before this shim. Its `gh` runs as the account that owns the `-R`/`--repo` or `GH_REPO` repo, else the worktree's `origin`; it runs plain `gh` for `gh auth`, under a set `GH_TOKEN` or `GITHUB_TOKEN`, or with no repo to read |
| `cos close <task>` | Closes a lead whose PR merged or closed (the poller runs it on the lead's machine an ack delay after the lead's end notice; see Auto-close), and sets its task `done` for a merge or `dropped` for a close. A worktree already gone is skipped, so a close that failed after removing it can run again. Refuses when the owner has more than one live worker named for the lead |
| `cos revive [--all] [--dry-run]` | Reopens the leads a Rex kill or restart halted, in `$LEDGER_DIR` or every ledger: closes each husk pane (Rex restores a pane with its label but a fresh shell, which reads as live), resumes each gone lead as its task's owner in the playground (see Lead panes), and names a lost conversation's `cos start --recover` line. It skips, naming why, each lead the resume guard refuses (see Revive on demand): a merged or closed PR, with its `cos close <task>` line; a clean exit; a session running elsewhere on Reason; a task and rex-agents record naming different conversations; and it fails one whose PR or Reason cannot be read, and one whose recorded model is retired, asking you which harness to relaunch it on, or whose rex-agents record runs another model or effort than its task's, naming its `cos start --recover` line, and closes either one's husk pane so that relaunch finds no live worker (see [Model limits](#model-limits)). Resuming a lead by hand lifts `--auto`'s stop on it. `--all` skips the `solo` ledger. Exits 1 when any action failed |
| `cos revive --auto` | `cos serve` runs it each minute on every machine, over every ledger here, unless `machine.json`'s `auto_revive` is `off` (`cos machine --write --auto-revive off`) or `COS_AUTO_REVIVE=0` is in its environment (see Revive on demand): resumes an active lead with no PR that died uncleanly, with backoff, a cap and one pop-up; `<state root>/.sessions/revives.json` is its record |
| `cos restart-stale [--dry-run] [--name <worker>]` | Moves each rex-agents worker on this machine that runs a Claude Code other than the version `~/.local/bin/claude` links to onto that one, once it has been idle 2 minutes, with Claude Code's own `/restart`: the same process, pane and conversation (see Stale sessions). `--dry-run` says what it would do and types nothing; `--name` takes one worker. A chief is told, never restarted unasked. A worker it cannot restart is reported once per installed version to its task's chief, else to you (see Stale sessions). Each pass first acts on the `cos restart-me` requests, and leaves a session with one to it (see Restart on request) |
| `cos restart-me [--force] ["<note>"]` | Run by a Claude Code session in a Rex pane as a tool call, before it ends its turn: the next `cos restart-stale` pass restarts that session in place with `/restart` once it has been idle 5 seconds, a chief too and on any version, and the pass after sends `cos: restarted onto <version>; continue: <note>` over Reason. A restart loads the installed Claude Code, plugins, skills, settings files and hook code anew; the terms appended at launch stay, and a session `cos chief` or `cos start` launched is pointed at the installed cos's terms when they changed (see Terms reload). `<state root>/.sessions/restart-me/<sessionId>.json` is the request; a second while it is pending keeps the first. A prompt that reaches the session first drops it. Refused with exit 2, and nothing written, outside a Claude Code session in a Rex pane (Codex and agy have no in-place restart, and it names their command), while this machine's restart pass is off, and, without `--force`, while nothing its last restart loaded has changed (see Restart on request) |
| `cos restart-stale --auto` | `cos serve` runs it each minute on every machine unless `machine.json`'s `auto_restart` is `off` (`cos machine --write --auto-restart off`) or `COS_AUTO_RESTART=0` is in its environment: the same pass over every worker, at most 3 tries per session and installed version, 10 minutes apart; `<state root>/.sessions/restarts.json` is its record |
| `cos watchdog` | Prints each lead with no PR that `--auto` watches here, over every ledger: what its session or pane reads, for how long, and what `--auto` would do. Writes and sends nothing (see Lead watchdog) |
| `cos failover [--dry-run]` | One pass over this machine's leads and chiefs: each whose Claude account hit its usage cap moves to the next account in the same conversation, at a safe point (see Account failover). `--dry-run` says what it would do and changes nothing |
| `cos failover --auto` | `cos serve` runs it each minute on every machine unless `machine.json`'s `auto_failover` is `off` (`cos machine --write --auto-failover off`) or `COS_AUTO_FAILOVER=0` is in its environment: the same pass, with one pop-up per earliest reset while every account is capped; `<state root>/.sessions/failover.json` is its record |
| `cos watchdog --auto` | `cos serve` runs it each minute on every machine unless `machine.json`'s `auto_watchdog` is `off` (`cos machine --write --auto-watchdog off`) or `COS_AUTO_WATCHDOG=0` is in its environment: a lead idle 4 minutes gets one nudge, one waiting on a prompt or with its Rex pane in error 150 seconds or busy with no write for `COS_HUNG_MIN` minutes (30) goes to its chief, and 15 minutes with no progress after a delivery goes to the next rung, its chief, then a pop-up to you; `<state root>/.sessions/watchdog.json` is its record |
| `cos check [<task>]` | Runs the task's `check` field (`cos start --check`), by default `$LEDGER_AS`'s, from its worktree root as `bash -o pipefail -c "<check>"` and writes `.cos/check/<sha>.log` (see Local check), adding `.cos/` to the repo's `info/exclude`. Refuses a done or dropped task, and a dirty worktree: commit first. Exits with the check's exit, or 1 when the check moved `HEAD` or left the worktree dirty. The log goes through a temp file, so a killed run leaves none at the SHA |
| `cos evidence <task>` | Checks a lead's evidence file against its PR head, and that the lead ran its brief check: a fresh-context `Agent` call (any `subagent_type` but `fork`) in its own Claude Code transcript, not a subagent's, after the second the evidence SHA was committed. When the transcript is not on this machine (a lead on another machine, or a Codex lead), the lead runs Code Mode, the SHA is not in the worktree or `cos audit` fails, it prints `unverified: brief check: <why>` and does not fail. With a `check` field on the task it also fails unless `cos check` left a passing log for that command at the PR head (`.cos/check/<head>.log`), and prints `check: <cmd> passed at <sha7> in <s>s` after `ok` (see Local check). Each entry of the evidence file's optional `consults` list, `{teammate, thread, question, outcome}`, prints `consult: <teammate> <thread>: <outcome>`, or `unverified: consult: <teammate> <thread>: <outcome> (no answer to <task> on that thread in this machine's teammate log)` when that teammate's `requests.jsonl` here has no answer on that thread logged `from` the task (`<task> via <sender>` for a teammate hosted here), so a lead cannot cite another lead's thread (a teammate on another machine logs there); a malformed list fails |
| `cos audit <task \| transcript.jsonl> <skill>...` | Read-only: which of the named skills a lead ran, from its Claude Code transcript on this machine (the task's lead conversation, found as `cos cost` finds transcripts) and its subagents' transcripts. Per skill it prints each signal seen and its `file:line`, else `none`: a `Skill` call naming it, a `Read` of (or a Bash command naming) a path ending `<name>/SKILL.md`, or an `Agent` call to the agent the skill spawns (`comment-sicko` for `no-comments`). A signal is what the session did, not proof it followed the skill. Exit 1 when a named skill has no signal, so a caller can gate on it; 2 when the transcript is not here. `cos audit --agent-after <epoch> <task \| transcript.jsonl>` prints the first `Agent` call not to `fork` in the main transcript issued after that second, as `<subagent_type> <file>:<line>`, else `none in <transcript>` and exit 1; `cos evidence` asks it for the brief check |
| `cos retro` | One JSON line per closed task, for `cos distill` |
| `cos distill` | Weekend run that turns retros into draft PRs |
| `cos cost [--since <YYYY-MM-DD>] [--json]` | Read-only: what each PR cost in tokens and in your touches, from this machine's Claude Code transcripts, so run it where they are (the laptop, not the mini). It reads each transcript changed since the date (default 7 days ago) under `CLAUDE_CONFIG_DIR` (else `~/.claude`), `COS_LEAD_CONFIG`, `~/.claude` and each `~/.claude-*` directory, subagents included, and charges each API call once to the PR of the worktree and branch it ran in: a ledger task's worktree on its branch, the default branch or none, a `PR` subscriber's worktree on the PR's branch, else the PR GitHub names for that repository and branch (never a detached `HEAD`; a fork's PR is not one). A call recorded on the default branch or none in a worktree under `.worktrees/` is looked up by the worktree's own branch, since Claude Code keeps the branch a session started on; elsewhere the default branch is not looked up. Of the PRs that place a call, it goes to the first opened that had not ended when it ran, else to the last that ended within a day before it; a later call is on no PR's branch. Per PR: its state, its tokens before and after the PR opened and inside wake windows, in units (input 1, cache write 1.25, cache read 0.1, output 5), human and peer prompts and WAKE receipts (each counted once across a forked transcript's copies), your decisions, Stop-hook nudges and would-nudges from `stops.jsonl`, and acks. Then, over the PRs merged since the date: median and p90 units, human prompts and decisions per PR, and the share spent in wake windows; the units on PRs closed unmerged; the cohort line (calls read = charged to a PR + on no PR's branch, then the unreadable transcripts and Codex sessions it cannot count); and the five places (repository root, else cwd, and branch) with the most units on no PR's branch. One admin SQL query and one GraphQL call per owner and 50 PRs or branches; it writes nothing. A failed read is one stderr line and exit 1, with the rest still printed and the text report ending in an `incomplete:` line; a repository or PR GitHub says does not exist is an answer with no PR, not a failed read |
| `cos improve metrics\|mine\|sample\|score` | Phase 0's instruments from `docs/recursive-self-improvement.md`, by hand, from this machine's Claude Code transcripts only (as `cos cost` reads them), so run it where they are; it writes under `$COS_STATE/improve/` only (default `~/.local/state/cos/improve/`, never beside a `LEDGER_DIR`), the directory 0700 and turn-quoting files 0600, since turns quote customer code. See Self-improvement |
| `cos profile <name> [--harness <spec>]` | Opens an interactive Claude Code or Codex session in the current directory using the named profile, on its harness or on `--harness`. Run `cos profile lead` for Claude Code or `cos profile lead --harness codex:gpt-6.2-sol:high` for GPT-6.2 Sol at high effort. |
| `cos profiles [--json]` | Lists user and packaged profiles by name, with their purpose, their harness and the harnesses their overlays run on, each with its overlay's `use_when`, `avoid_when` and `gaps`. A profile is a directory holding `PROFILE.md`, in `${XDG_CONFIG_HOME:-~/.config}/cos/profiles/<name>/` (tagged `(user)`, and it wins a name clash) or packaged in `cos/agents/profiles/<name>/`. `PROFILE.md` holds `key: value` frontmatter and terms shared by both launch commands. Put lead-only terms in `LEAD.md` beside it. An overlay per harness, `on-claude.md` or `on-codex.md` beside it (not `claude.md`, which Claude Code reads as `CLAUDE.md` on a case-insensitive disk), holds that harness's keys and terms in the same shape, plus its own `use_when` and `avoid_when` for when to pick that harness, and `gaps`, what a lead on that harness lacks of the lead contract with the chief's workaround for each: on that harness its keys win over `PROFILE.md`'s and its terms follow `PROFILE.md`'s, before `LEAD.md`. A profile with overlays runs on their harnesses alone, so a `--harness` of another kind refuses. cos fills in `PLUGIN` in these files and `CHIEF` when starting a lead. Fields: `description`, `use_when`, `avoid_when`; `harness` (`claude:<fable\|opus\|sonnet\|haiku\|claude-*>[:<effort>]` or `codex:<gpt-*>[:<effort>]`, effort `low` to `ultra` for Claude and `none` to `ultra` for Codex, within the [model limits](#model-limits), default `claude:opus:medium`); `skills` (comma-separated; every other skill in the lead's `skills/` and the worktree's `.claude/skills/` is turned off, except `agent-browser` and `teammates`; absent keeps them all); `skills_on` (comma-separated; each is turned on, over an `off` in the user's `skillOverrides` and over the `skills` list; a name with no skill does nothing); `plugins` (comma-separated; every other installed plugin is turned off, `PLUGIN` is the first one's install path; absent keeps the user's); `memory` (absolute path or `./` path relative to a user profile's directory, such as `./memory`. Default `${COS_STATE:-~/.local/state/cos}/profiles/<name>/memory`. Both launch commands use the same directory); `permission_mode` (a `claude --permission-mode` value: `acceptEdits`, `auto`, `bypassPermissions`, `dontAsk`, `manual` or `plan`; any other refuses the launch. `cos profile` passes it, and absent keeps Claude Code's default; a lead runs it, and absent runs `bypassPermissions`); `inline` (comma-separated files, absolute or under `PLUGIN/`, whose text both launch commands append after the terms, so it rides the system prompt and outlasts a context summary; a missing file refuses the launch). A Codex harness uses native settings for skills, plugins, memory, and permissions. Its optional `codex_plugin: <plugin>@<marketplace>` field requires that plugin to be installed and enabled and supplies the `PLUGIN` path for the terms and `inline`. `lead`, every lead's profile unless `cos start` names another, works in poteto-mode from the pstack plugin (`claude plugin marketplace add cursor/plugins`, then `claude plugin install pstack@cursor-plugins`), and `cos profile lead` opens it with its Claude overlay's `permission_mode: bypassPermissions`. That overlay's `skills_on` turns on `how`, `why`, `blast-radius` and `benchmark-checklist`, user skills that wrap the pstack skills of those names, so a user who keeps them `off` in `skillOverrides` has them in `lead` sessions and leads alone. On a Codex harness (`--harness codex:gpt-6.2-sol:high`) its Codex overlay uses the installed and enabled `pstack@pstack-claude` plugin, inlines its Codex adapter after the skill, and delegates to Sol at medium effort, or high for the hardest work. `tester` proves behavior with tests seen to fail and evidence matched to each claim, and needs the wio plugin (`wio@wio`) installed; `humanlayer` runs the `rpi` or `shipwright` flow inside the lead's worktree, asking its parent at each gate, and needs those skills and their subskills in the lead's `skills/` |
| `cos teammate new <name> --description <text> [--harness <spec>] [--global]` | Writes `teammates/<name>/PROFILE.md` in the repo's main checkout (outside a repo, in the current dir) from the packaged template (`cos/agents/teammate-profile.md`), and nothing else; with `--global`, `${XDG_CONFIG_HOME:-~/.config}/cos/teammates/<name>/PROFILE.md` instead. Refuses, writing nothing, a bad or taken name, a description that is empty, multi-line or does not read back as given, and a harness that is not claude. See [Teammates](#teammates) |
| `cos teammate ask <name> [--thread <id>] <question>` | Answers one question now, in your shell: a `claude -p` as the nearest `teammates/<name>/PROFILE.md` at or above this repo (or dir), else the global one, prints its answer, then `thread: <id>`. `--thread <id>` continues that conversation within a day of its last answer; an unknown or older id answers fresh with a note on stderr. A question that starts `lesson:` is logged against the thread and never run. A failed run prints one line and exits 1. See [Teammates](#teammates) |
| `cos teammate host` | Answers the questions other Reason Network machines send to this machine's `teammates` session, one at a time, as the teammates whose `PROFILE.md` names this machine (`machine:`), and replies to each sender. In its own thread it also listens as `cos-actions` and runs one action, `deliver`, for the orchestrator's Reason person alone (`cos machine --write --orchestrator <person>`; anyone else is refused with one log line and no reply): a packet for a session on this machine, `{id, conv, pane, cwd, packet, resume}`. A session whose Rex pane runs a program gets it over Reason (`delivered`); one with no pane here, or a bare shell there, and no live Reason session is resumed with it when `resume` is true (`resumed`): a lead with a rex-agents record by `rex-agents resume` as its ledger task's owner, placed as `cos start --recover` places it, never a lead whose ledger task's PR is merged or closed (`failed`, or `unknown` while the PR cannot be read), any other Claude Code session by `claude --resume <id>` in a new tab of the Rex session `cos-sessions`; a live Reason session with no pane here is `failed`; a pane that runs a program with no live Reason session for its conversation is `failed` too, after its packet goes to the ledger inbox of the open task the session leads (`--to` its lead, keyed by the packet, so a retried WAKE reuses the item) and you get one pop-up a week per conversation to run `/mcp` in that pane and reconnect reason-network; and a Rex or Reason read that fails is `unknown`, with nothing done. The reply `{id, result, why}` goes back to the sender; a repeated `id` acts once and gets the same reply (`<state root>/deliveries.json`, kept a week). `cos serve` runs it, and `com.0xjgv.cos` keeps that running with `PATH` and `REX_SERVER`. See [Teammates](#teammates) |
| `cos machine [--write [--orchestrator <person>] [--notify <person>] [--stop-gate block\|off] [--auto-revive on\|off] [--auto-restart on\|off] [--auto-watchdog on\|off] [--auto-failover on\|off] [--auto-canary on\|off]]` | Prints this machine's Reason name, Rex tailnet URL, orchestrator, notify person, stop gate and auto switches from `<state root>/machine.json`, else as probed (`reason-network who`, `rex whoami`). `--write` records the probe and keeps the orchestrator, notify person, stop gate and auto switches; `--orchestrator <person>` names the Reason person, the mini's, whose `deliver` requests `cos teammate host` runs here; `--notify <person>` names the Reason person that gets your pop-ups and `cos doctor --alert`'s (on the mini, which has no screen, the laptop's), sent to that person's `cos-actions` session since Reason takes a bare person only as your own name; else they go to this machine's own; `--stop-gate block`, on the orchestrator, has the Stop hook refuse a session's stop once while it holds a wake it has not answered, and `off`, as with none, only records it (see Stop gate). The next stop reads it, with no restart; `--auto-revive off`, `--auto-restart off`, `--auto-watchdog off` and `--auto-failover off` stop `cos serve` running `cos revive --auto`, `cos restart-stale --auto`, `cos watchdog --auto` and `cos failover --auto` here from its next minute, with no restart, and `on`, as with none, runs them (a `COS_AUTO_REVIVE`, `COS_AUTO_RESTART`, `COS_AUTO_WATCHDOG` or `COS_AUTO_FAILOVER` of `1` or `0` in `cos serve`'s environment overrides its switch); `--auto-canary off`, on the orchestrator, stops the canary the same way, and `COS_AUTO_CANARY` overrides it (see Canary) |
| `cos teammate tidy <name>` | From any directory, for a teammate that has answered on this machine: one run as the teammate (as an answer runs, under `run.lock`) with `cos/agents/teammate-tidy.md` and the lessons logged since the last tidy, to check each (a global teammate reading the worktrees they were asked from) and tidy `memory/`. Prints its summary. On codex or agy a lesson from a repo it may not snapshot is skipped with a stderr line, and the rest still go. With no pending lesson and `memory/MEMORY.md` at 200 lines or fewer it prints `nothing to tidy` and runs nothing. Only a good run, or one left with nothing to run once every lesson was skipped, moves its cursor (`tidy.json`). See [Teammates](#teammates) |
| `cos teammates [--json] [--all]` | Each teammate `cos teammate ask` reaches from this directory (see [Teammates](#teammates)), nearest first, then the global ones: name, description, scope (`global` or its dir). `--all` lists every teammate that has answered on this machine. Exits 1 when a record or its profile cannot be read |
| `cos teammates --report [--since <time>]` | One JSON line per teammate that has answered on this machine, from its `requests.jsonl` at or after `--since` (all without it): `requests`, `answered`, `errors`, `senders`, `cost_usd` (tidy runs included), `cost_per_answer`, `median_s`, `memory_lines`, `index_lines`, `versions` (per `role`: requests, errors, lessons) and `lessons` (each with the `role` of the answer it corrects). `cos distill` reads it. Exits 1 when a record cannot be read |
| `cos prompt <cos\|lead\|distill> [--chief ADDR]` | Prints a packaged prompt; `--chief` fills in `CHIEF` |
| `cos terms lead --parent <addr> [--profile <name>] [--harness <spec>] [--worktree <dir>] [--code-mode]` | Prints a lead's terms as `cos start` writes them to `<brief>.terms.md` (`cos/bin/terms.py`, their one renderer): the harness preface, `lead.md`, the profile's terms (`PROFILE.md`'s, its harness overlay's, then `LEAD.md`; `lead` with no `--profile`) and inline files, then the Code Mode terms, with `CHIEF` the parent's address (`none` for `--parent ''`) and `PLUGIN` the profile's plugin directory. Exits 2 on a usage error, 1 when the profile does not resolve |
| `cos terms --hook` | The `SessionStart` hook `cos chief` and `cos start` give a Claude Code chief or lead, not a command to type: when the terms the installed cos renders for the session differ from those it launched on, it points the session at a file holding them (see Terms reload) |
| `cos doctor` | Read-only check: cos and s1r versions, whether `cos serve` runs `cos revive --auto`, `cos restart-stale --auto`, `cos watchdog --auto`, `cos failover --auto` and, on the orchestrator, the canary and why (`COS_AUTO_REVIVE`, `COS_AUTO_RESTART`, `COS_AUTO_WATCHDOG`, `COS_AUTO_FAILOVER` or `COS_AUTO_CANARY` in its installed `com.0xjgv.cos` job, else `machine.json`, else on by default), gh accounts (one whose login gh reports as anything but `success` on a host a problem naming the host, `gh auth status` and `gh auth login`), this machine's launchd jobs loaded as LaunchAgents or LaunchDaemons (`com.0xjgv.cos` everywhere, and `com.0xjgv.restate-server` on the orchestrator; a retired job still loaded is a problem naming its removal: `cos install-launchd --refresh` for a LaunchAgent, the admin's `sudo launchctl bootout` for a LaunchDaemon), and only on the orchestrator `restate-server` on PATH and its admin API answering, the registered endpoint answering its `/health` and running the installed commit (its `Cos.version` handler answers; a `cos serve` that kept its old code after an update, as one under a LaunchDaemon whose file changed does until the admin's commands run, is a problem naming `cos install-launchd --refresh`), no Restate invocation `paused` or `backing-off` (each one a problem line with its target, attempts, last failure and the `restate inv resume` and `kill` lines: it holds its object's key, so later calls to that PR or branch wait behind it), a `cos distill` that failed (`<state root>/.distill-failed` names the day, its attempts and its log) or whose last good run (`.distill-ran`) is over 8 days old, the canary's last pass for the installed version (a failure is a problem naming main's SHA and the log, a pass a plain line) and a canary that has not fetched main for an hour, `rex`, `reason-network`, the shell's Claude Code config (`$CLAUDE_CONFIG_DIR/.claude.json`, else `~/.claude.json`) holding the `reason-network` MCP server when that file exists (without it a session has no Reason address, so no WAKE reaches it: run `reason-network setup` from that shell), what a lead launch needs (every profile resolving: a user profile that fails, or `lead` when it fails, is a problem, since every `cos start` with no `--profile` runs `lead` and then refuses, while a packaged one that fails is a plain `unavailable here` line, as is a resolved profile's `skills_on` name with no `SKILL.md` in the lead config's `skills/`; `rex-agents` on PATH with `launch --help` naming `--settings` and `--append-system-prompt-file`; and each Claude Code config cos launches into, `CLAUDE_CONFIG_DIR` else `~/.claude`, `COS_LEAD_CONFIG` and each `~/.claude-*` holding `.claude.json`, when it exists, running `cos claim-hook` on each event the hooks block below names, a missing `Stop` hook a plain line unless `machine.json`'s `stop_gate` is `block`; each but the first is an account a lead can run on (see Lead accounts), a problem when not logged in (no `oauthAccount` in its `.claude.json`), without the `reason-network` MCP server or without the `pstack@cursor-plugins` plugin the lead profile needs), no more interactive Claude Code or Codex sessions running here than `reason-network who` lists on this machine (cos sends every WAKE over Reason, so an unlisted session cannot be woken: run `/mcp` in it and reconnect `reason-network`, or restart it; `claude -p`, `codex exec`, `claude mcp` and daemons with no terminal are not sessions), that `cos` and `ledger` on PATH are this install's, and on every other machine the orchestrator's ingress (`COS_RESTATE_INGRESS`) answering `/restate/health` (the host resolves each reply there and the hooks subscribe there; set it in the shell profile and rerun `cos install-launchd`) and the orchestrator's endpoint running this install's commit (a wake between two builds can fail with no error, so update the orchestrator first; an ingress that does not answer the probe is not reported as another build). Exits 1 on a problem; warns about a process that runs a cos script from outside this install, and about an old command still on PATH. `cos doctor --alert`, which `cos serve` runs every 15 minutes, checks the Restate items on the orchestrator (paused invocations, not backing-off ones, and the endpoint's commit) and distill and the canary there, elsewhere the orchestrator's ingress and commit, and, everywhere, the sessions missing from Reason and pops you up once per problem (`reason-network send --notify` to `machine.json`'s notify person, else this machine's), again only after it cleared and came back; `.doctor-alerted.json` in the state root is all it writes, under a lock beside it, since `com.0xjgv.cos-doctor` runs it too. Both forms report the `cos serve` loops late past their deadlines as one problem, so one hung `cos serve` pops up once: a stamp in `<state root>/.sweeps/` whose age on the uptime clock is over the deadline it holds (counted from the boot when the machine booted since) means `cos serve` is hung or down, with the `launchctl kickstart -k` line for both domains |
| `cos install-launchd` | Installs this machine's launchd jobs, kept running from login. Every machine gets `com.0xjgv.cos`, which runs `cos serve` with the installing shell's `PATH` and `REX_SERVER` (its parts run `gh`, `rex` and `reason-network`): `--host-only` unless `machine.json` names this machine's own Reason person as the orchestrator. Every machine also gets `com.0xjgv.cos-doctor`, which runs `cos doctor --alert` every 15 minutes outside `cos serve`, with the same environment, logging to `~/.local/state/cos/doctor-launchd.log`: launchd restarts a `cos serve` that exits but leaves one that hangs alone, so only a job outside it sees that. The orchestrator also gets `com.0xjgv.restate-server` (the binary on PATH; state in `<state root>/.restate`, or where the installed job keeps it, RocksDB capped at 256 MiB, ingress `127.0.0.1:18080`, admin `:19070`, node `:15122`). First stops this install's old heartbeat loops and retired commands, and boots out and removes each job file that runs this cos and is not one of these (`com.0xjgv.distill`, `cos-durable`, `cos-teammates` and `cos-heartbeat` among them); leaves a loaded job with the same file running and a disabled one off. Without `restate-server` on PATH it skips that job and exits 1. On a machine with no screen login (no `gui/<uid>` domain, as on the mini) no LaunchAgent loads, so it writes the jobs as LaunchDaemons that run as you (`UserName`, with your `HOME`) to `<state root>/boot/`, changes nothing else, and prints the commands an admin runs once: `launchctl bootout` and `rm` of each retired daemon that runs this cos, then `install` and `launchctl bootstrap` of each new or changed one |
| `cos serve [--host-only]` | The one long-running cos process, which `com.0xjgv.cos` keeps alive. Its parts run in threads: `cos teammate host` (both roles), `cos doctor --alert` a minute after start, once its other parts are up, and every 15 minutes (both roles), `cos revive --auto`, `cos restart-stale --auto`, `cos watchdog --auto` and `cos failover --auto` each minute after that first wait unless switched off, which each minute reads anew (both roles; see `cos machine`, Revive on demand, Stale sessions, Lead watchdog and Account failover), and on the orchestrator the Restate endpoint (`cos durable serve` on `127.0.0.1:19080`) and `cos distill` on Saturday and Sunday from 10:00, once a day: `<state root>/.distill-ran` holds the day of a good run, and a failed run writes its day and attempts to `.distill-failed`, which `cos doctor` reports, and runs again an hour later, 3 runs a day at most; and the canary every 15 minutes unless switched off (see Canary). Each loop stamps `<state root>/.sweeps/<name>` when it starts and after each pass, switched on or off: its text is the deadline in seconds (900, 2700 for the doctor's and 5400 for the canary's) and the uptime at the pass, on a clock that stops while the machine sleeps and restarts at boot (macOS `CLOCK_UPTIME_RAW`, else `CLOCK_MONOTONIC`), which `cos doctor` checks. When any part stops, it exits 1 and launchd starts it again, at most every 10 s; one that hangs, launchd leaves alone, and `com.0xjgv.cos-doctor` reports it. It logs to `~/.local/state/cos/cos-launchd.log` |
| `cos durable serve [--port N]` | The Restate endpoint (`cos/durable/`) on 127.0.0.1 (port 19080): the `PR`, `Branch`, `Poller` and `Owner` objects that route PR wakes, and the stateless `Cos` service, whose `Cos.version` returns the build it runs (`{version, commit}`) for `cos doctor`, with one attempt, so a probe while the endpoint is down fails at once instead of retrying. On start it registers itself with restate-server's admin API (retried for 60 s, else exit 1) and sends `Poller.start` to each owner it knows. `PR.observe` holds a new wake key until a later read finds it again with no checks pending, so one burst of activity split across two reads sends one WAKE naming all of it and a failed check waits for the checks still running; a conflict alone goes at once, and a held wake goes `COS_SETTLE_MAX_MIN` minutes (10) after the hold began, however often its key changed, so a hung check or a stream of comments cannot hold it. `PR` alone picks who gets each WAKE, and each subscriber's own `Owner` (key: its conversation) reaches it: `PR` offers the wake to one subscriber at a time (`Owner.offer`: the PR's owner while active, then the rest in order, an `offline` one included unless it declined or did not ack), the `Owner` looks up the session's Reason address, sends the packet (with `round <k>` from the second CI round on the same checks) naming the next subscriber, and answers `PR.report`: delivered, failed (`gone` with no address, `send failed`), which marks the subscriber `offline` and offers the wake to the next, or unread (the `who` read failed), which leaves it to the next read. A read offers a wake to a subscriber whose offer of it went failed or unread again no sooner than `COS_POLL_HOT_S` seconds later, doubling with each miss up to an hour (kept in the PR's `backoff`): meanwhile the walk passes over one whose offer failed and holds the wake for one whose offer went unread (a failover does not hold), and the pop-up is tried at each read until it goes out; that subscriber's push, `cos watch`, live session start, delivery or ack, or a new wake key, starts it over, and failover at the ack timeout, the next subscriber and the pop-up never wait on it. A delivered wake fails over when its owner does not ack within `COS_ACK_MIN` minutes (15; `COS_ACK_S` seconds overrides it) or its session ends. A merged or closed PR gets one end notice per non-declined subscriber, sent by its `Owner` through the `cos-actions` session of the subscriber's machine as a wake is, but never resuming a gone session; a notice that machine replies `unknown` to or never answers goes again at the next read. Once every such subscriber is told, the PR leaves its owner's `Poller`, and a read of an ended PR removes it again: a push re-adds it through its branch, and `cos watch` reads it again, so a reopened PR wakes again, but a reopen with neither goes unseen. The PR's duty `Owner` (its owner while active, else the first active subscriber) gets each read, re-requests a reviewer (see Re-request) and pops up a ready head while a `cos watch` subscriber has not declined the PR. `PR.prune` retires each subscriber's entry for that PR (`Owner.retire`), so an `Owner` holding no PR holds nothing. Each owner's `Poller` reads its subscribed PRs and pushed branches from GitHub every `COS_POLL_S` seconds (330), or every `COS_POLL_HOT_S` (60) while it holds a branch pushed in the last 30 minutes with no PR yet, one of its PRs has checks running or a head committed in the last 30 minutes, or a PR holds a wake for its confirming read (`PR.observe` sends `Poller.hurry`), 20 PRs to a `gh api graphql` call, on a durable timer that a failed read never stops; it hands each PR's state to `PR.observe` and moves a branch's subscribers onto the PR at their newest push, else its open PR, never an older merged one; a PR that merged or closed before a read saw it open is matched at that push when the poller already reads it. The branch then keeps that PR's URL and also sends each later push straight to `PR.subscribe`, so the owner's push acks its wake with no poll in between; the push still waits on the branch for the poller to match to the PR at its sha, so a branch reused after a merge no read has seen yet finds its new PR. A branch is dropped 7 days after its last push. launchd runs it |
| `cos durable register [--port N]` | Registers the endpoint with restate-server's admin API (`COS_RESTATE_ADMIN`, default `http://127.0.0.1:19070`), as `serve` does on start. Exits 1 when the server refuses or does not answer |
| `cos durable ui` | Opens the Restate UI (the admin API's URL) in the browser and prints the URL. Exits 1 when the admin API does not answer, opening nothing |
| `cos durable status` | Whether restate-server's admin API answers, the deployment that serves `PR`, and how many `PR`, `Branch` and `Poller` objects hold state, from the admin SQL API, and one `stale <rule>: <count>` line per rule cos reads an earlier build's stored values through; a rule at 0 on the orchestrator can be deleted. Exits 1 on a problem |
| `cos ledger <verb> [args]` | Runs [ledger](#ledger): the same code and output as `ledger <verb>` |
| `cos help [<command>\|env]` | The commands grouped by stage of work (set up, run, observe, steer, finish, learn, records), each tagged `[read]` or `[writes]`, and `[LEDGER_DIR]` when it acts on the ledger `$LEDGER_DIR` names. `cos help <command>` prints its usage and hints; `cos help env` the environment cos reads |
| `cos version` | Prints the version and the commit the install was built from, as `0.9.0 (16002b9)`. The commit ends in `-dirty` when the build had uncommitted changes |

launchd keeps `cos serve` running whether or not a chief is live, and nothing in it supervises a lead.
Leads ring their parent over Reason; it reads `ledger inbox` on each wake and runs no wait of its own.
A chief runs leads in parallel only on disjoint files or in separate repos, and orders the merges of leads whose files overlap with `after=`, or holds the second with `wait_for=`.
When a parent exits, its leads' panes, worktrees and ledger entries stay.
Closing a whole Rex session closes the worker panes it contains.

### An agy chief

`cos chief --harness agy` runs the chief on Antigravity CLI instead of Claude Code; it is experimental, and leads stay on Claude Code or Codex.
A `--harness agy:…` (or `antigravity:…`) refuses in `cos start`, `cos profile` and a teammate's profile: cos launches agy only as a chief, and rex-agents cannot launch, resume or revive it, since it takes only `claude-*` and `gpt-*` models.
It is what `agx` runs, `agy --dangerously-skip-permissions`, started with the chief's terms: `agy --add-dir <ledger>/agy --agent cos-chief --model gemini-4-neon-xhigh --dangerously-skip-permissions --settings '{"verbosity": "low"}' [<agy args>]`, never through `agx` or `ses`.
`agx` gets its xhigh effort and low verbosity from the user's `~/.gemini/antigravity-cli/settings.json`; the chief sets both per session (the model names the effort), and merges `verbosity` into a `--settings` object the caller passes, whose own keys win.
Each launch rewrites `<ledger>/agy/.agents`: the `cos-chief` agent, whose body is `cos/agents/cos.md` after its preface, `cos/agents/harness/antigravity.md`, and the `cos-chief` plugin, so nothing under `~/.gemini` changes.
The plugin runs `cos claim-hook --harness antigravity` on `SessionStart` (the chief's conversation into `chief.json`, since agy takes no `--session-id`),
on `run_command`'s `PreToolUse` (it denies `gh pr merge` and the production deploys, "the human merges: cos queue", since under `--dangerously-skip-permissions` agy runs a command a hook only asks about) and `PostToolUse` (the push subscription),
on `PreInvocation` (a turn's first call, invocation 0, files your prompt as a request, as `UserPromptSubmit` does on Claude Code and Codex),
and on `Stop` (the WAKE gate).
Reason Network's MCP server and its four antigravity hooks come from Reason itself: each launch runs `reason-network setup --no-service` under a temporary HOME and copies what it writes, unless `~/.gemini/config/mcp_config.json` already runs `reason-network`.
agy runs a shell command in its first workspace folder in path order,
the `cwd` its hooks get,
and `<ledger>/agy` sorts before most repositories (`~/.local/state/cos` before `~/Code`),
so the chief's commands start in that folder,
not where `cos chief` ran: its preface says to `cd` into the repository for `git` and `gh`,
and `cos claim-hook` resolves a push from that `cwd`,
through any `cd` or `-C`,
as the command ran.
agy hands its tool shells the environment it inherited, so the launch drops every other harness's conversation id; the chief's own is `ANTIGRAVITY_CONVERSATION_ID`, and its tasks' `owner` reads `antigravity:<id>`.
`cos chief --harness agy --resume <id>` (or `--conversation <id>`) reopens one; `chief.json` records `harness: agy`.
Its leads belong to it in rex-agents (`driver: antigravity:<id>`, `rex-agents answer` and the permission relay) from rex-agents b89fd4a (#12) on; an older rex-agents gives them to the human, so `cos close` cannot match them.
Reason hands an Antigravity CLI session its mail (a lead's `DONE:`, a WAKE, a relayed permission prompt) only at its next turn,
so in Rex the launch starts `cos doorbell` beside agy: every 3 s it asks this machine's Reason whether the chief is idle with unread mail,
and types `cos: you have mail.` into its prompt,
only when the prompt is empty,
checked again before Enter (`restart.type_command`, with Esc and `i` first and Esc before Enter when agy's `editorMode` is `vim`, as the launch's `--settings` or else the user's settings.json says);
Reason's hook then delivers the mail with that turn.
It rings again after 60 s while the mail stays unread or a ring found a draft in the prompt, logs to `<ledger>/agy/doorbell.log` and exits with agy.
Once Reason lists the chief's conversation it does what Claude Code's `SessionStart` resume hook does, which agy has no event for: the PRs the chief watches name its new pane, and a WAKE that came while it was closed reaches it as Reason mail.
It is a shortcut until Reason pushes to Antigravity CLI sessions, which would retire it; outside Rex nothing rings, and mail waits for the human's next prompt.
Known gaps: `cos cost` and `cos improve` do not read agy transcripts;
agy has no `SessionEnd`, so no clean-exit mark, `cos revive` never resumes a chief, and an exited agy chief stays an active subscriber of the PRs it watched until a wake finds its pane gone;
a `git push` that runs past agy's 5 s async cut may miss its subscription, so the chief runs `cos watch <PR url>`;
the guard fails open: when `cos claim-hook` cannot run at all, agy runs the command, since a guard that failed closed would block every shell command;
the chief's terms forbid merging either way.

### Harnesses

A chief runs on Claude Code (the default), Codex or agy, and a lead on Claude Code or Codex, under one contract: the same terms, the same hooks and the same guard.
`cos/bin/identities.py`'s `HARNESSES` holds one record per harness (its conversation variable, its command, whether cos names a new conversation at launch, its Stop reply and its clean-exit rule),
and `tests/test_harness_contract.py` runs the contract over it against stub CLIs and the hook payloads each harness really sent (`tests/fixtures/hooks/<kind>/`).

| | Claude Code | Codex | agy |
|---|---|---|---|
| `cos chief --harness` | `claude` (the default) | `codex` | `agy` |
| Terms | `--append-system-prompt` | `-c developer_instructions=…` | the `cos-chief` agent |
| Model, effort, verbosity | `opus`, `--effort xhigh`, the `Concise` output style | `gpt-6.2-astra`, `model_reasoning_effort="xhigh"`, `model_verbosity="low"` | `gemini-4-neon-xhigh`, `verbosity: low` |
| Permission prompts | `--dangerously-skip-permissions` | `--dangerously-bypass-approvals-and-sandbox` | `--dangerously-skip-permissions` |
| cos's hooks on a chief | every event, in `--settings` (run twice where the user's settings run them too, which the hook takes) | every event, `-c hooks.<Event>=…` with `--dangerously-bypass-hook-trust` | the `cos-chief` plugin; agy has no `SessionEnd` |
| The chief's conversation | `--session-id` at launch | its `SessionStart` hook writes it into `chief.json`, at the human's first prompt | its `SessionStart` hook writes it into `chief.json`, at the human's first prompt |
| Mail while idle | Reason pushes it | Reason pushes it | `cos doorbell` rings |
| Clean exit (`cos revive`) | `SessionEnd` with any reason but `other` | any `SessionEnd`: Codex fires it (reason `other`) on `/quit` and Ctrl-C, never on SIGTERM, SIGHUP or a closed pane | none |
| Transcript | `~/.claude/projects/<project>/<id>.jsonl` | `~/.codex/sessions/<y>/<m>/<d>/rollout-<time>-<id>.jsonl` | `~/.gemini/antigravity-cli/brain/<id>/.system_generated/logs/transcript_full.jsonl` |

Every launch argument is per session: a chief writes nothing under `~/.claude`, `~/.codex` or `~/.gemini`.
`cos decide` hands the answer to a task-less ask to the live chief of any harness: a Claude Code chief's conversation comes from its session registry, a Codex or agy chief's from `chief.json`.
Codex and agy fire `SessionStart` at the first prompt,
not at launch,
so until the human types,
a new Codex or agy chief's `chief.json` names no conversation (`conv: null`),
and Reason has no session for it either: `cos decide` leaves the answer in the chief's inbox,
where a later run delivers it,
never to the conversation before it (`previous`);
the doorbell rings nothing;
and a second `cos chief` reports the live chief's conversation as unknown.
Neither harness names it sooner: no flag sets a new conversation's id, and a Codex TUI makes its thread at launch but fires no hook and writes no rollout until the first prompt (measured, codex-cli 0.172.0).
Each harness gets `cos/agents/cos.md` (a lead `cos/agents/lead.md`) after its preface, `cos/agents/harness/<kind>.md`: the terms name capabilities (run in the background, a fresh-context subagent, your conversation, your agent config) and the preface names the harness's tool for each.
A launch drops every conversation id it inherited, so the session's own is the one its tool shells see; a Codex chief's tool shells also get `LEDGER_*`, `COS_*` and `REX_*` through `shell_environment_policy.set`, since a `shell_environment_policy.inherit = "core"` would drop them.
Every hook cos passes runs `cos claim-hook --harness <kind> || true`, but for a Claude Code chief's or lead's second `SessionStart` hook, `cos terms --hook || true` (see Terms reload);
a bare `cos claim-hook`, as the user's Claude Code settings have it, reads a Claude Code payload, or an agy one by its `conversationId`.
Codex runs a hook with `zsh -c`,
which reads `~/.zshenv` first,
so a `PATH` set there could pick another `cos`: a Codex chief's hook runs `PATH=<the launch's PATH> cos claim-hook --harness codex || true`,
still `cos` on `PATH`,
the one `cos chief` ran with,
and a Codex lead's names the `PATH` `cos start` gives the lead.
Claude Code and agy run a hook with `sh -c`, which reads no startup file (measured with a decoy `cos` first on a scratch `ZDOTDIR`'s `PATH`).
The `|| true` makes the guard fail open: a `cos` too old for `--harness` exits 2, which Claude Code and Codex read as a refusal of every shell command (a live Codex worker showed it).

The guard is cos's, on every harness: `cos claim-hook` on `PreToolUse` denies `gh pr merge`, a `gh api` merge and the production deploys with "the human merges: cos queue", in that harness's reply shape.
A Claude Code chief therefore no longer holds a merge for your approval in its pane: approve it in `cos queue` or merge on GitHub.
Codex does not support a hook's `ask` (it runs the command), and agy under `--dangerously-skip-permissions` runs it too, so the guard denies everywhere.
`cos start` gives a Claude Code lead the guard in its `rex-agents launch --settings` (and warns that the lead runs unguarded when rex-agents has no `--settings`),
beside the hooks of the user's own settings,
and a Codex lead every hook through `rex-agents launch --config` (rex-agents#13),
its `--env` reaching the lead's tool shells as `shell_environment_policy.set`;
`cos start` refuses a Codex lead when `rex-agents launch --help` lists no `--config`.
A Code Mode lead (`--code-mode`) runs its shell inside the `REPL` tool, which the guard does not read, so only its terms keep it from merging too.
The guard refuses `gh pr merge` anywhere in a command, a quoted `bash -c` or a commit message that names it included: it is the only merge gate, so it errs on the safe side (commit such a message with `git commit -F <file>`).
Merges need the human,
and the guard never blocks the human's path: it is a hook inside agent sessions,
so `gh pr merge`,
the GitHub page,
`cos decide` and `cos queue --next` run from the human's own shell pass through no hook,
and inside an agent `cos decide` and `cos queue --next` refuse by themselves (`review_queue.py`'s `AGENT_MARKERS`) while the guard lets their command line run.

### Decisions in the chief

A Claude Code chief asks your waiting decisions in Claude Code's own question dialog (`AskUserQuestion`), so you answer them where you already are.
When you type a prompt,
the chief's `UserPromptSubmit` hook (`cos claim-hook`) reads the ledger's asks for you and its ready PRs not held,
ranked as `cos queue` ranks them and read without Rex (with restate-server down, the asks alone),
and hands the chief the exact questions for the first 4,
which it asks at the end of its reply.
An ask shows its whole text and its options as filed, the asker's pick first and labelled `(Recommended)`, the rest of an option's text as its description; one with no options offers Approve and Reject, one with more than 4 names the rest in its text.
A ready PR offers `Merge #<n> @<sha7>` and `Hold`, and its text says that typing something sends it back with your words.
Each question's text ends with its queue id, `[cos <id>]`, since the dialog's header holds 12 characters.
The dialog's "Type something" is yours too: on an ask it approves with your text as the answer, so the asker gets your words (a note would reach no one); on a ready PR it sends the PR back with your text as the reason.
The chief's `PostToolUse` hook reads your answers from Claude Code's record of the dialog (`tool_response.answers`) and decides each through `cos decide`'s code, as you, so the asker gets it exactly as from `cos decide`;
a merge merges only at the head the question showed (`--match-head-commit`), and is refused when the head moved or the chief held the PR meanwhile;
Hold, or a question left unanswered, records nothing and the item stays in `cos queue`;
the hook offers each question once per chief conversation (`asked` in its state file), so it comes back only as another question, a ready PR at its next head.
The hook tells the chief what it recorded; for a task-less ask, whose asker is the chief itself, that note is the delivery, since Reason refuses a session's send to itself.

The open dialog holds the chief's turn, and with it every lead waiting on the chief: a Reason message sent meanwhile waits inside Claude Code, and reaches the chief, in send order, only once the dialog closes (measured on 2.1.334).
So the hook hands no question while something already waits on the chief: an open item in its ledger inbox from anyone else (a lead's `DONE:`, `FAILED:` or `QUESTION:`, a `FLAG`, a heartbeat alert; not the chief's own note to itself),
or a lead's permission prompt rex-agents relayed to it (a request file under rex-agents' `requests/<the chief's owner hash>/`, younger than rex-agents' longest wait).
Its note then says how many decisions wait on you and what holds them, the chief handles those first, and the decisions come with your next prompt.
It holds them one prompt at most: your next prompt gets them whatever still waits, so an item the chief leaves open never keeps your decisions from you.
A dialog you leave open closes by itself after `COS_ASK_MIN` minutes (10, at most 14, under the hook's 15-minute timeout): the chief's `PermissionRequest` hook,
which Claude Code runs while it shows the dialog,
waits that long and then denies the call,
which closes the dialog with no `PostToolUse`,
so nothing is recorded and the items stay in `cos queue` and come back with your next prompt (measured on 2.1.334).
Answer a cos question first and the hook's wait ends there, and one whose answers are still being recorded (a merge) is left to finish;
the call is uncleared before the deny, so no `ledger decide --dialog` records it meanwhile, but an answer you give in the moment the deny goes out still records: Claude Code then ignores the deny and runs `PostToolUse`, which only your answer brings.
The chief's own questions, untagged, close the same way, telling the chief to ask again on your next prompt.
Any wait also ends once the chief's Claude Code registry entry, which reads `waiting` while the dialog shows, reads anything else, so a closed dialog leaves no hook waiting and no late deny.
Only a chief started by this build has the `PermissionRequest` hook; one started before keeps its dialog open until you answer or press Esc.
Claude Code's own `askUserQuestionTimeout` is no substitute: by its description it submits whatever is selected, and passed through `--settings` it closed nothing (measured).
Nothing cos types reaches an open dialog: keys typed there answer it (Enter picks the highlighted option, a lone digit picks that option), and `cos restart-me`'s typing first checks that the chief's registry reads `idle` with no `waitingFor`, while an open dialog reads `waiting`.

Only your answer decides, never the model's.
Claude Code lets a model pass `answers` in its own `AskUserQuestion` input,
which a `PreToolUse` hook sees and a human's answer never shows in (measured on 2.1.334, where the dialog still shows and your pick replaces the model's): the chief's `PreToolUse` hook denies a tagged question whose input carries `answers`,
one that is not exactly as its note gave it (text, header, options and their descriptions, `multiSelect`),
and one on a turn you did not type (a lead's message, a WAKE, a cos notice: you may be away, and the dialog would hold the chief);
the `PostToolUse` hook records only a call its `PreToolUse` let through, so a failed `PreToolUse` hook records nothing.
The state is one file per chief conversation, `<ledger>/asks/<session id>.json`.
The hook's `ledger decide` runs inside the chief, so it records only an item that call asked, while it is cleared ([Only the human decides](#only-the-human-decides)).
A model that forges hook payloads by running `cos claim-hook` itself is not stopped.
Only a chief whose `chief.json` records `asks` is told to ask, since a chief started before this build has no `AskUserQuestion` hooks and would lose your answers.
Codex and agy chiefs have no such dialog: their decisions stay in `cos queue --next`, `cos queue --serve` and the side pane.

`cos chief --harness codex [--resume <id>] [<codex args>]` runs the chief on Codex; `--resume <id>` becomes `codex resume <id>`, and `chief.json` records `harness: codex`.
Codex opens a folder it does not trust on its "Trust this folder?"
dialog, whose Yes writes the trust into `~/.codex/config.toml`; the chief passes `-c projects={"<repo>"={trust_level="trusted"}}` (the repo and the cwd), as rex-agents does for a Codex worker, so it trusts them for that session only and writes nothing.
Known gap: `cos cost`, `cos improve` and `cos audit` read only Claude Code transcripts, so a Codex or agy session's tokens and actions are missing from them until a follow-up adds those parsers.

### Only the human decides

Only you record a decision: `ledger decide`, and with it `cos decide`, `cos queue --next`, `cos queue --serve`'s writes and `cos side`, refuse with nothing written unless the human runs them.
They check, in this order (`cos/bin/human.py`), that no agent marker is set non-empty (`LEDGER_AS`, `CLAUDECODE`, `CODEX_THREAD_ID`, `ANTIGRAVITY_CONVERSATION_ID`, `COS_ROLE`);
that they have a controlling terminal, which an agent's tool shell lacks (measured for Claude Code and `codex exec`), as does a process detached from yours (a LaunchAgent, `at`, `setsid`);
and that no process above them, up to pid 1, is an agent CLI by name (`claude`, `codex` or `agy`; the Claude desktop app is `Claude` and passes), so unsetting or emptying a marker, or giving the command a pty (`script`), changes nothing.
One `ps -A -o pid=,ppid=,tty=,comm=` reads all three, and a table it cannot read or trace refuses too.
A command you type into an agent (Claude Code's `!`) runs under it and refuses as well: use your own terminal.
The chief's dialog hook ([above](#decisions-in-the-chief)) runs inside the chief, under `claude` with no terminal, so its `ledger decide` passes `--dialog <tool_use_id>` instead;
that records only an item the `AskUserQuestion` call asked, only while the call is cleared in `<ledger>/asks/` (from its `PreToolUse` letting it through until its `PostToolUse` has recorded it);
and only from under a process `<ledger>/chief.json` records, where the chief's hooks run and a lead, another session or a pane does not.
Each decision event says which way it came, `via: terminal` or `via: dialog`.
The check refuses a decision from an agent's own tool shell, not deliberate forgery: a pty the agent double-forks to launchd; a fake `ps` first on its `PATH`; a forged hook payload (running `cos claim-hook` itself); or a direct write to `events.jsonl`, `<ledger>/asks/` or `chief.json`.
Nor does it close three shorter paths: a decide command an agent starts in a new Rex or tmux pane (`rex run`) is one command, and nothing tells it from yours;
keys sent to the side pane (`rex` send-key), or a request to a running `cos queue --serve` with its token read from the screen, act through your own process;
an agent CLI that runs under another name (`node`) passes the name check, so only the terminal check stops it;
and a call left cleared (the chief died, or the dialog was dismissed before its `PostToolUse` ran) stays usable for that call's items by the chief's own model, whose tool shells run under the chief too.

### Model limits

`cos start` and `cos profile` refuse a model at an effort over the limits in `${XDG_CONFIG_HOME:-~/.config}/cos/limits.json`.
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
Nor does an approved ask with options (`--option`) allow anything, since `cos queue` records picking any option as an approve, nor an approve with a reason, since the chief's question records your own typed answer as one: approve it plainly.
`cos profile` has no task, so you raise its caps by editing the file.

`claude-2*`, `claude-instant-*` and `claude-3-*` are retired (`RETIRED` in `cos/bin/profiles.py`), refused at any effort.
A lead whose task records a retired model is neither relaunched nor resumed,
since its conversation would rerun that model: `cos start --recover` stops before the `wt-impl` refresh and any resume,
even when the task's profile is gone,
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
A record that cannot be read or names no model resumes as before.

### Two chiefs for one repo

Two chiefs can run for one repo at once, each on its own ledger.
With no `LEDGER_DIR`, `cos chief --harness <h>` takes `cos-<repo dir>` unless a chief on another harness recorded it first, live or exited; then it takes `cos-<repo dir>.<h>` (a repo's ledger name never holds a `.`, so it is no other repo's).
A ledger whose chief this build cannot read (a cos 0.9 `chief.json` or `chief.lock`, or tasks and no record) counts as a Claude chief's.
So a Claude Code chief and a Codex or agy chief split the work, and a second chief on the same harness is refused, as before.
The ledger split is what makes this safe,
not the harness: everything a chief owns lives in its ledger (its `driver` inbox, `chief.json`, board, held starts, auto-close refusals and the human's answers to its `-` asks),
and what is not per ledger goes by conversation (Owner objects, revive, a close's task lookup).
Two chiefs on one ledger share all of that: in a scratch race the Claude chief answered the Codex chief's lead once its chief had exited, and a forced second chief joined the first's `chief.json`, so the human's answers to its own asks reach the first.
Different harnesses is a product rule, the one `cos chief` applies on its own; `LEDGER_DIR=<state>/cos-<repo dir>.<name> cos chief` runs a second chief on the same harness just as safely.
Each chief owns the tasks its ledger holds, so tasks that predate the second chief stay the first's; a chief that exits leaves its leads' items waiting in its ledger, and the other chief never sees them.
`cos queue`, its cap and `cos board --all` read every ledger, so the human queue and its cap stay one per machine.
A branch is one lead's: `cos start` refuses a branch that an open task in any ledger of the repo holds.

### The side pane

In Rex, `cos chief` opens `cos side <ledger>` beside the chief: a split on its right, a third of its tab, labelled `cos-side:<ledger>`, that never takes focus.
It is a view of the ledger, owned by cos, not by the chief, so it survives a chief's restart or compaction, spends no model turn, and works the same for every harness.
A resume or a second launch reuses a live pane with that label in the chief's tab, and replaces one that shows only a shell (a husk, as after a Rex restart); `cos chief --no-side` opens none, and outside Rex nothing opens.
A Rex failure costs a warning, never the chief.
`cos side --open [<ledger>]` does the same from any terminal, an agent's included, beside the ledger's live chief (a name under the state root, a directory, else `LEDGER_DIR`, else the repo's), and prints the pane and whether it opened, reused or replaced it;
with no live chief, or one outside Rex or in a pane Rex no longer has, it refuses and names the `cos chief --resume` line, or `cos side <ledger>` to run in a terminal of your own.
The pane's command runs with the agent variables unset (`LEDGER_AS`, `CLAUDECODE`, `CODEX_THREAD_ID`, `ANTIGRAVITY_CONVERSATION_ID`, `COS_ROLE` and the rest), since only the human decides;
`cos restart-stale` and the doorbell never type into it, as it is no rex-agents worker and not the chief's pane.
On a Claude Code chief's ledger (`cos chief` records `asks` in its `chief.json`, read at each draw; a chief started before this build has none) the chief asks your decisions itself ([Decisions in the chief](#decisions-in-the-chief)),
so the pane shows the to-do and the merge order (half the rows left at most),
then one line,
`N decisions wait: answered in the chief, or `cos queue --next``, with `· M more in `cos queue`` for a lead's prompt or a stalled PR,
and takes `q` alone: no key there decides.
The rest of this section is the pane of a Codex or agy chief.
**To-do** comes first and is always open, giving way only to the selected item on a short pane: a line counting each owner's open requests, then the ledger's request list, from the renderer `cos board` uses for it (`board.requests_lines`), or `no open requests`.
It takes a third of the rows at most, cut with a `… N more` row, and on a pane too short for both it gives up its rows to the selected item, so the selected row still shows.
An ask's numbered options and the next row are never cut while a key can choose one (below 60 columns, nor its question, and a long option wraps under its own text): the question's text, then the list, then the to-do give way;
a pane too short for the options even so drops them and the next row, shows `options hidden: enlarge the pane` above the keys, which then leave out Enter and `1`-`9`, and those and `a` record nothing and say so until the options fit.
**Merge order** comes next: the ledger's open PRs in the order to merge them, one row each with its position, PR number, short title and status.
PRs that can merge now (ready by their PR object's last read, as `cos queue` reads it, with no `after=` hold, not held and not waiting) come first, then the rest, each after the open tasks it waits on (`after=`, a blocked task's `wait_for`, through tasks with no PR too), ties by PR number;
a merged or closed PR drops out, and a PR the human rejected at its head (a reject in its task's ledger history, read on each ledger event) shows `sent back`.
The status is `held`, `conflict`, `failing`, `changes requested`, `threads open`, `comments open`, `checks running`, `sent back` (the human rejected this head), `waiting on <task>`, `after <task>`, `ready`, `in review`, or `not read` before Restate has read the PR.
It comes from the ledger's board and the Restate read the pane makes already, so it updates on the same ledger events and costs no `gh` call.
The section is read-only: no key acts on its rows.
On a terminal each PR number is an OSC 8 hyperlink to the PR, which Rex keeps as a link (`rex capture --format=html` shows it as `<a href>`).
It takes five rows at most, cut with a `… N more` row, and only the rows the to-do, the next row, the list and the selected item's options or first rows leave; below 60 columns each row is the PR number and status only.
The next row names the selected item's recommended action and the key that does it: `Next: Enter → approve "<option>" (#<n>)` for an ask, `Next: a then y → merge #<PR>` for a ready PR, where to answer a prompt, and `Nothing needs you` when nothing waits.
**Needs you** lists this ledger's `cos queue` items one row each: an icon for its kind (`?` an ask, `⇡` a ready PR, `!` a prompt, `…` a stalled PR), a short title (the ask's first clause), its age and task, and `▶` on the selected one.
The list takes a quarter of the rows, three at least, but on a short pane never so many that the selected row goes unseen, and a long task is cut to leave the title 10 columns.
Below the list the selected item shows in full: its title, id, task, PR, status and diff, its whole text, and its options, the first marked `★` and `(recommended)`, Enter's.
`j` and `k`, or the arrow keys, move the selection; another escape key (Shift+Up, F5) does nothing and says so.
The other keys act on the selected item exactly as `--next`'s do (`1`-`9`, Enter, `a`, `r`, `n`, `/`, `s`, `q` closes the pane), through the same code, so a ready PR's merge asks `y` first.
A key that comes within 1.5 s of a refresh bringing a new item to the selection is not applied to it, since it was meant for the one before;
a PR's next head or a lead's next prompt stays selected, and after a decision or a skip the item at its place is selected;
a skip lasts while the queue lists the item, so a lead's next prompt or a PR's next head shows again.
A ready PR its chief sent back shows `⏸ held` in place of its task until its lead pushes again, and an approve of it is refused: the chief runs `ledger set <lead> held=<its head sha>` (7 or more characters of it), and a new head clears it.
One line counts the items on every other ledger, `cos watch` PRs included.
The last row names,
in words,
only the keys the selected item takes: `Enter ★ · 1-N pick · r reject · n note · s skip` for an ask (`1 pick` with one option, `a approve` in place of both with none),
`a merge · r send back · s skip` for a ready PR (no `a` while it is held),
`answer in its pane · s skip` for a prompt,
`n note · r reject · s skip` for a stalled PR and `q quit` with nothing selected,
with `j/k move` when more than one item shows and `? keys` always;
on a pane too narrow for them in two rows, the first row and `? keys`.
A key with no use there says so and points at `?`.
`?` shows every key and what it does in place of the selected item, the to-do and the list giving way to it, until the next key, which only closes it.
Its ledgers are its own and those beside it.
The pane reads each ledger's `events.jsonl` once a second (`stat` only: 0.03% of a core over six ledgers, measured) and the ledgers' boards and inboxes again when one changes (about a second over six ledgers);
Rex (`rex-agents status` and each lead's pane) and restate-server's admin SQL API (the single query `cos board` makes) at most once a minute.
Below 60 columns it shows the to-do's count line, the next row, the counts and the selected item's title and options.
No line is cut inside a word: a long line wraps, or ends at a word with `…`.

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
A solo watcher (a task in the `solo` ledger, which `cos watch` wrote before it moved to Restate) owns its own assignment.

The directory shows an address when Reason resolves the recorded conversation.
Offline conversations keep their IDs.
An unavailable Reason read shows unknown.

The PR state is its Restate `PR` object's last read (`last`), with its timestamp and age.
The poller reads a PR while a session is subscribed to it (a lead subscribes by its push) until every subscriber is told it ended;
a push or `cos watch` reads it again, so a reopen returns the PR and its history to the working directory, and its state is kept 7 days after it ends;
a PR no session subscribed to is `unobserved`.
Open and unread PRs stay in the working directory even if their task ends.
`--archive` selects PRs last read closed or merged.
When Restate does not answer, each PR's status is `unavailable`.

The directory also lists each matched PR's subscribers in Restate's `PR` object (every PR with no target; `--archive` selects ended ones: Restate's `ended`, or a last read of closed or merged), with the subscription's status and the owner marked, so a push claim's owner is visible;
a Branch object shows only with no target.
An admin API that does not answer shows as an error and leaves the exit status alone.

`--json` prints a `ledgers` array with each ledger's entries and read errors, and a `restate` object with the `prs` and any `error`.
Local read errors return status 1 with any results available.
The command makes no GitHub calls, sends no messages, and changes no ledger files.

`cos start` records its caller on the task as the lead's parent, in two fields: `owner` (the launching conversation, `claude-code:<id>` or `codex:<id>`) and `parent` (its Reason address, from `reason-network who`).
A rerun or a `--recover` relaunch from another session records that session instead.
`cos start` writes the parent's address into the lead terms as `CHIEF`.
A session with no Reason address gets one stderr line, an empty `parent` and a `CHIEF` of `none`, and its lead's messages wait in `ledger inbox`.
rex-agents lets only the owner conversation resume or close the lead's worker, so `cos close`, `cos revive` and `cos decide`'s resume act as it, even after that session is gone.
A task with no owner field (started before it) is never resumed or closed by name: `cos close` refuses it until the chief sets it.

**Lead panes.** Every lead opens in its ledger's playground, the Rex session `<ledger>-leads` (`cos-cos-leads` for the ledger `cos-cos`), never in its parent's tab, so the chief's tab holds the chief alone.
`cos start`, `cos start --recover`, `cos revive`, `cos decide`'s resume and `cos teammate host`'s `deliver` place leads through `cos/bin/leadpane.py`, under the ledger's `leadpane.lock` (waited on for at most a minute).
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
  The folder starts untracked: commit it to keep it.
  A teammate reads its repo (credentials denied), runs read-only shell commands there, and writes only `memory/`; on claude, anything more comes from its `.claude/settings.json`, which is the human's to add.
  `--global` writes `${XDG_CONFIG_HOME:-~/.config}/cos/teammates/<name>/PROFILE.md` instead, from any directory: a teammate for every session, which reads the repo of whoever asks it (see Ask).
- Roles: `cos teammate new <role> --global` with no `--description` writes a packaged role from `cos/agents/teammates/`, `--harness` replacing its own harness line.
  `design-advisor` answers an open design question with options, trade-offs and a pick (`claude:fable:high`).
  `optimizer` answers a number to move with what limits it and the next change to measure (`agy:gemini-4-neon-xhigh`).
  `reviewer` reviews a finished diff for the defects it adds (`codex:gpt-6.2-astra:max`, the human's pick: the cross-family review experiment measured Astra at high, and max is unmeasured).
- Reach: `ask` runs the nearest `teammates/<name>` at or above the cwd's repo main checkout (outside a repo, the cwd), so a worktree outside the repo counts, else the global one.
  `~/Code/corgea/doghouse` reaches `~/Code/corgea` and `~/Code`; `~/Code/cos` does not reach `~/Code/corgea`, and `~/Code` does not reach the teammates under it.
- Define: `teammates/<name>/PROFILE.md` in any repo, frontmatter then the role.
  `description` (what it answers) is required; `harness` defaults to `claude:opus:medium`.
  `harness` is `claude:<model>[:<effort>]`,
  `codex:<model>[:<effort>]` or `agy:<model>[:<effort>]`,
  within the human's limits (`${XDG_CONFIG_HOME:-~/.config}/cos/limits.json`, else the packaged caps, as for a lead): a harness over them is refused wherever the profile is read,
  and no task can lift a limit for a teammate.
  An agy model ID carries its level (`gemini-4-neon-xhigh`), so the limits read that level; only a spec whose model ID has none names an effort, which agy then gets as `--effort`, and one that names both is refused.
  Permissions and MCP servers stay in the files Claude Code reads beside it: `.claude/settings.json` and `.mcp.json`.
  Only Claude Code honors them, so a codex or agy teammate with either beside its `PROFILE.md` is refused.
  Commit `memory/` beside it.
- Ask: `cos teammate ask <name> "<question>"` runs the teammate's harness once in its directory: on claude, `claude -p` reads what is piped to `ask`; codex and agy get nothing on stdin.
  It reads one repo besides its directory: the repo that holds `teammates/`, or for a global teammate the asker's worktree (`git rev-parse --show-toplevel` in the asker's cwd), where a lead's changes live; asked outside a git repo, from `~` say, it reads none.
  A global teammate reads none when `cos teammate host` runs it, since its cwd is not the asker's, and at `tidy` it reads the worktrees its lessons were asked from.
  On claude it runs one `claude -p`, with `--add-dir` that repo, the profile's model and effort, `cos/agents/teammate.md` then the role as its appended system prompt, its auto-memory in `memory/`, `dontAsk` permissions and credential files denied.
  The teammate's own `.claude/settings.json` rides `--settings`, its grants added to those, because Claude Code ignores a project's settings in a dir nobody trusted, as a global teammate's is.
  The run gets the asker's environment without its agent session variables (`CLAUDECODE`, `CLAUDE_CODE_SESSION_ID`, `LEDGER_AS` and the like) and without a lead's `cos/shims` on `PATH`, whose `git` a codex teammate's fence denies.
  On codex it runs one `codex exec` with no user config, rules, apps, hooks or web search (`--ignore-user-config --ignore-rules --disable apps --disable hooks`, `web_search` disabled) and `approval_policy` never; an allow rule in `~/.codex/rules` would run its command outside the sandbox.
  Its `developer_instructions` are the contract, the role and its memory (where notes go, then `memory/MEMORY.md`, which cos reads outside the sandbox and so never through a link), as agy's agent body is.
  It reads a snapshot of the repo, as agy does (below), never the repo itself: git reads each commit in the repo's `.git`, so a credential an older commit holds would reach it past any deny (`git cat-file -p HEAD~1:.env`).
  So its git holds HEAD's commit alone, and `git diff <base>...HEAD` finds no base: give it the diff of committed work.
  Its permissions profile writes only `memory/` and its own temp dir (`workspace-write` would open the teammate's directory) and reads the disk but the credentials (the same list as paths, the file globs under the snapshot, the repo and the teammate's directory) and each worktree of the repo.
  So the main checkout and each sibling worktree, which hold other branches and untracked files, are denied too.
  The temp dir is `${COS_STATE:-~/.local/state/cos}/teammates/<name>/tmp/`, emptied at each run, and is its shell's `TMPDIR` with zsh's `TMPPREFIX` in it.
  The asker's `$TMPDIR` may be unset, as on Linux, where codex grants no temp dir, or inside a repo, and a zsh here-doc with nowhere to write empties the file it redirects to.
  Of your home, as a claude teammate reads only its working dirs, it reads only the snapshot, the teammate's directory and codex's own files.
  Each other entry on the way down to them, under your home and under the repo, is denied as the run starts: a deny of the home or the repo itself would deny the stat of the dirs above the teammate's directory, which git needs.
  Each git dir and object store the repo reads is denied too, wherever it lies: the `.git` a worktree shares with its main checkout, a `--separate-git-dir` checkout's even inside the teammate's directory, and each store a `--shared` or `--reference` clone borrows (`git count-objects -v`).
  codex's sandbox ignores a rule on a path with a control or glob character in it (a newline, `*`, `?`, `[`, `]`; measured on codex-cli 0.173.0), so a path to deny with one refuses the run before codex starts.
  git runs with no global config (`GIT_CONFIG_GLOBAL=/dev/null`), since it dies on one it cannot read.
  Under the `~/.codex` deny it reads back only `~/.codex/packages/`, where `~/.local/bin/codex` links and whose binary its sandbox runs again to load `AGENTS.md`, and `~/.codex/AGENTS.md`, since the most specific rule wins; it reads the `codex` on `PATH` too, the path that run names.
  `--thread` resumes with `codex exec <options> resume <id>`, so the options still apply.
  On agy it runs one `agy -p --sandbox` as the agent `cos-teammate`, written at each run into `${COS_STATE:-~/.local/state/cos}/teammates/<name>/agy/` with the contract, the role and its memory as its body.
  agy reads a file that a `read_file` deny glob names (measured on agy 1.5.22), so it never reads the repo itself, whose untracked `.env` it could not be kept from.
  It reads a snapshot: a clone of the repo's HEAD alone (`git clone --depth 1 --no-tags file://<repo>`) in `teammates/<name>/snapshots/` beside that folder, its remote removed, then the repo's uncommitted changes to tracked files copied in.
  So the snapshot holds no older commit, stash, tag, remote URL or untracked file, `git log` there shows HEAD's commit alone, and the teammate reads nothing of the repo's own `.git`.
  cos runs git for it with hooks off and without the variables that point git at a repo or an index (`git rev-parse --local-env-vars`, and `GIT_NAMESPACE`): a clone run under a hook's `GIT_INDEX_FILE` empties that index.
  It reads the changes with `git diff-index`, which never rewrites the repo's index, copies a changed path only when git still tracks it and no dir above it is a link, and writes nothing in the snapshot through a link.
  The prompt names each snapshot and the repo it copies, the answer names the repo's paths in place of the snapshot's, and the snapshot is removed after the run (those a killed run left, at the next); a snapshot of the cos repo takes about 0.25 s, most of it the clone.
  Before codex or agy starts,
  cos refuses,
  with one line and an `error` in the log,
  a repo whose HEAD or tracked changes hold a credential by its name (`.env*`,
  `*.pem`,
  `*.key`,
  `auth.json`,
  `.credentials.json`,
  `.netrc`,
  `.claude.json`,
  in any dir but `.git`,
  `node_modules` and `venv` included,
  but not `.env.example`,
  `.env.sample` or `.env.template`) or by its path in the repo (`.ssh/`,
  `.aws/`,
  `.config/` and the other dirs of your home that the claude denies name,
  as a dotfiles repo holds them),
  even one deleted but not committed,
  since their git reads HEAD past any deny,
  such a file in the teammate's own folder,
  a repo whose HEAD moved between that check and its snapshot,
  and a dir that is not the top of a git work tree: run that teammate on claude.
  cos refuses a codex teammate too while `/etc/codex/config.toml` or `/etc/codex/managed_config.toml` defines `mcp_servers`,
  which codex loads despite `--ignore-user-config` and no `-c` override drops,
  and its fence denies each disk mounted under `/Volumes` but the way to what it reads (a link there, as `Macintosh HD` to `/`, stays open, since codex aborts on its deny).
  Its `--settings` allow reading the snapshots and writing `memory/`, deny MCP tools, `PROFILE.md`, that folder and the credential paths under your home, and run shell commands in the terminal sandbox;
  never `--dangerously-skip-permissions` or a `command(...)` allow, either of which runs a command outside it.
  Measured on agy 1.5.22, its shell and file tools write only `memory/`, reach no network, and read neither the repo nor the rest of your home; a file-tool read that no rule allows ends the run with no answer.
  git runs with no global config (`GIT_CONFIG_GLOBAL=/dev/null`), as on codex.
  `--thread` resumes with `--conversation <id>`.
  Codex and agy print no cost, so the log's `cost_usd` is null.
  It prints the final message, then `thread: <id>`, the run's session (Claude Code's session, Codex's thread or agy's conversation).
  `PROFILE.md` is read for each question.
  An answer takes minutes, 30 at most: an agent runs it in the background.
  State is kept per name, so `ask` refuses (one line, nothing run) when this machine's log for the name belongs to another profile that still exists; when that profile is gone, the teammate moved, and the log follows it.
- Continue: `ask --thread <id>` resumes that session when an answer on it was logged less than a day ago; if the resumed run fails, the question is answered fresh once.
  An unknown or older id answers fresh, with one note on stderr.
  The id is a session uuid only `ask` printed: holding it is what lets an asker continue.
- Correct: `ask <name> --thread <id> "lesson: <what was wrong> -> <what is right>"` logs it (`outcome: lesson`, the text, and `about`, the thread) and starts no run.
  A global teammate's lesson asked here also logs `dir`, the asker's worktree (none outside a git repo), so `tidy` can check it there, and `repo`, a linked worktree's main checkout, read instead once the worktree is gone;
  a bare repo's worktree logs no `repo`, since the dir that holds the bare repo is no checkout of it.
- Tidy: `cos teammate tidy <name>`,
  from any directory,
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
  The cursor (`tidy.json`, the lessons handled) moves only after a good run, or with no run once every pending lesson was skipped, to the count read before it.
  A tidy that overlaps another waits on `tidy.lock`, then finds those lessons handled.
- Report: `cos teammates --report [--since <time>]` prints one JSON line per teammate with its numbers per `role` version and its lessons.
  `cos distill` tidies each teammate, then hands the week's report to its session, which reports on it but changes nothing: a role lives in another repo.
- Find: `cos teammates` lists each teammate `ask` reaches from the current directory, with its scope and, when it has one, the machine it lives on.
  `--all` lists every one that has answered on this machine.
- Live on one machine: `machine: <name>` in `PROFILE.md` (a Reason Network machine name, as `reason-network team` prints it) keeps the teammate there.
  On that machine `ask` answers as above.
  On any other machine `ask` sends the question, its thread and the asker to that machine's `teammates` Reason session and prints the reply: the answer and `thread: <id>` on stdout, any note on stderr, its exit code.
  Nothing runs or is logged on the asking machine, so the teammate's access (an MCP server's credentials, a VPN) never leaves its machine.
  When Reason cannot say which machine this is, the machine is not on the team, the send fails or no reply comes within the answer timeout, `ask` refuses with one line and exits 1; it never falls back to running the teammate here.
  `cos teammate host`, which `cos serve` runs, answers those questions one at a time as each teammate whose `PROFILE.md` names this machine and that has answered here (its `profile.json`), logged `from` the asker and its Reason address, and replies to the sender.
  A teammate without `machine:` answers wherever it is asked.
- Tell: the skill `cos/skills/teammates/` tells an agent to do that before it guesses.
  The install links it into Claude Code's skills (see [Install](#install)); for Codex, link the installed copy into `~/.codex/skills/` yourself.
  A profile's `skills` list never turns it off.

State lives in `${COS_STATE:-~/.local/state/cos}/teammates/<name>/`: `run.lock` (held around each model run, so two never write `memory/` at once),
`profile.json` (the profile it last answered from),
`tidy.json` (the lessons `tidy` has handled),
`tidy.lock` (held for a whole tidy) and `requests.jsonl` (one line per question: `from` (the asker's `LEDGER_AS`, else its cwd), outcome, turnaround, cost, `role` (the first 12 hex of PROFILE.md's sha256 as read for that answer), `session` and `thread` (the session it resumed, or null);
a lesson's line holds `lesson`, `about` and, for a global teammate asked here, `dir` instead).

## ledger

A per-repo record of work for a driver agent (chief of staff) and its leads: tasks, who leads them, their state, messages, and one inbox.
It records facts and never acts: no launching, waking, or verifying agents.
It ships with cos: the same install puts `ledger` on PATH beside `cos`, and `cos ledger <verb>` runs the same code.
cos, its prompts and its leads call it as `ledger <verb>`.
`ledger version` prints the cos version; `ledger update` only says to reinstall cos.

- Store: append-only `events.jsonl` under `git rev-parse --git-common-dir`/ledger, written under a lock.
  `LEDGER_DIR=/abs/dir` uses that directory instead, from any cwd; its parent must exist.
  A chief's ledger is `LEDGER_DIR=${XDG_STATE_HOME:-~/.local/state}/cos/<session name>`.
- Names: `--as <name>` or `LEDGER_AS`; the default is `driver`.
  Nothing checks them.
- Hook: `ledger _hook session-start` is a SessionStart hook that tells the agent named by `LEDGER_AS` its open tasks and how many inbox items wait for it.
  It never fails a session.
- States: `todo → active → review → done`, plus `blocked` (from `active` or `review`; it leaves to `active`, `review`, `done` or `dropped`) and `dropped`.
  `ledger set` refuses other moves; setting the current state again is allowed.
- Inbox: `ask` opens an item for a name (`driver` by default, `human` for you); `answer` closes it, and the answer shows once in the asker's inbox.
  Ending a task closes its items.

```sh
ledger new login "Fix login" --lead ana             # driver
ledger request --promise -- "Write the docs"        # files req-<seq>: a request (see Requests)
ledger set login state=active branch=fix-login      # any field; key= clears it
ledger set login --if state=blocked state=active    # only if it holds now (else condition_failed)
ledger say login "root cause: stale cookie"         # message on the task
ledger ask login "Postgres or SQLite?"              # opens item #N; the answer arrives in your inbox
ledger ask - "Merge login?" --to human --option "merge: ship it" --option hold
ledger ask login "CI red on abc123" --key ci:login:abc123  # returns the open item with this key, if any
ledger answer 4 "merge"                             # --as human
ledger inbox [--for human | --all]                  # ends with "head: SEQ"
ledger board [--all]
ledger show login | ledger show 4
ledger stats [--where sha=abc123 ...]               # cycle time, time in state, reworks, blocks, answer waits
ledger recall [text] [--tag decision ...]           # tagged notes by task; default decision, lesson, assumption
ledger decide login reject --id cos-x:ready:login --kind ready --reason "split it" --sha <head> --as human
                                                    # what cos decide writes; --answer N also answers item N,
                                                    # --tell NAME --text T also opens an item for NAME
ledger version                                      # the cos version
```

Tag a note that should outlive the task by starting it with `decision:`, `lesson:` or `assumption:`.
`recall` reads only tagged notes, so untagged progress messages stay in `show` and out of recall.

`ask --key KEY` makes a retry safe: under the write lock, if an open item has the key, `ask` prints that item (`#4 asked driver (already open, key ...)`) instead of opening a new one and exits 0; `--json` adds `"existing": true` (`false` when it opened one).
The open item must have the same task and recipient, else `ask` refuses with `key_conflict`.
Once that item is answered or closed, the key opens a new item, so put recurrence in the key (a SHA, a date).
Keys are opaque: 1-128 of `A-Z a-z 0-9 . _ : / @ # + = -`, starting with a letter or digit.
`show #n` and `--json` include the key.

There is no `remind`: nothing sent a reminder once the `Ledger` tick went, so the verb is gone, and `board --json` has no `reminders`.
A log holding old `remind` events still loads, and `show` lists them in the task's history.

`decide TASK|- approve|reject|note --id ID --kind KIND` appends one `decision` event (`by: human`, `via`, `item`, `item_kind`, `verdict`, `reason`, `sha`; `n` with `--answer N`, which answers that open item under the same lock, so a closed one records nothing).
`--tell NAME --text TEXT`, under the same lock, opens an item for NAME holding TEXT, keyed `decision:<ID>#<seq>`, and `--json` gives its number as `tell`: `cos decide` files the answer for its asker there before it sends it, so a crash never loses it.
`reject` and `note` need `--reason`.
A second approve or reject of the same item at the same non-empty `--sha` is refused with `decided`.
It refuses with `not_human` unless the human runs it ([Only the human decides](#only-the-human-decides)).
`--dialog <tool_use_id>` is the chief's dialog hook's alone: it records only an item that call asked, while it is cleared in `<ledger>/asks/`, and only under a process `chief.json` records, with `via: dialog` (else `terminal`).
`--check` refuses or passes as the record would and writes nothing: `cos decide` runs it before it merges a ready PR, so a refused record never follows a merge.
`show` lists decisions in the task's history; they change no state.
`cos retro` reads them as each closed task's `decisions[]`.

Add `--json` to any command for machine output.
Logs from ledger 0.1 and 0.2 still load: tasks, leads, states, and requests carry over; proofs are dropped.

### Requests

A request is an ask you make of a chief, or a promise the chief makes you, kept as ledger task `req-<seq>` with no lead, so none lives only in the chief's context.
`ledger request [--promise] [--key K] -- <text>` files one with its text verbatim (`-` as the text reads it from stdin), its first line (80 characters at most) as its title, and `from: human`, or `from: chief` with `--promise`;
a key a request already has returns that request (`existing: true`) and writes nothing.
`ledger new req-<n>` is refused.

cos files each prompt you type to a chief: `cos claim-hook` runs `ledger request --key <kind>:<conversation>:<turn> -- -` on Claude Code's and Codex's `UserPromptSubmit`, and on agy's `PreInvocation` with `invocationNum` 0, a turn's first model call.
It passes the prompt on stdin, since a pasted log can pass the argv limit.
The ledger keeps each prompt verbatim in its `events.jsonl`, so a secret you paste into a chief stays there.
agy's `PreInvocation` takes no matcher, so an agy chief starts the hook on every model call (about 80 ms each), though only a turn's first files a request.
Wakes, Reason mail, `/compact`, `/clear` and the lines cos types (they start `cos: `) file nothing, nor does any session but a chief with `LEDGER_DIR`.
Only Claude Code's hook tells the chief the new ID (`cos: filed req-<n>`); a Codex or agy chief takes the newest pending request on `cos board`.
The chief files each promise itself, `ledger request --promise`, as the Requests section of `cos/agents/cos.md` says.

A request's children are the tasks linked to it (`ledger set <task> request=<req>`, refused unless `<req>` is a request that is neither done nor dropped: reopen it first) and the inbox items asked on it (`ledger ask <req> "<question>" --to human`).
No task waits for a request (`wait_for=<req>` is refused): `cos board` reads a wait from the tasks it lists, and a request is none of them.
Its status and owner are derived from them, never written:

| Status | When | Owner |
|---|---|---|
| `waiting` | an ask on it is open | whom the ask is to: `human` for you |
| `working` | a linked task is open | that task's lead, or its ID with none |
| `pending` | no child task done and none open, every ask answered (an answer hands it back), or you reopened it | `chief` |
| `done` | a linked task finished and no child is open, or the chief closed it | none |
| `dropped` | the chief dropped it | none |

The chief writes only intake and close: `ledger set <req> state=done` for a prompt it answered or finished in the turn, and `state=dropped` with `ledger say <req> "<why>"` for one it will not do.
You reopen one with `ledger set <req> state=active`.
`ledger board` keeps requests out of `tasks`, which every reader takes for leads' work, and lists the open ones (all with `--all`) under `requests`, each with its `status`, `owner` (a list, empty once closed) and `children`;
`ledger stats` leaves them out, and `cos start`, `cos directory` and `cos retro` never take one for a lead's task.
`cos board` prints the open ones last, under `requests:`, grouped by owner, a `req-<n> <status> <title>` line each, cut to the terminal's width on your terminal and whole through a pipe or for a chief, which may run it on a terminal (agy does).
It reads them from the ledger alone, so they print even when Restate or Rex does not answer.

## Leads

`cos durable serve` is the one poller: leads do not watch their PRs and the chief does not ask them for status.
Each repo owner's `Poller` reads every PR and pushed branch a session subscribed to (`cos/bin/prstate.py`),
one `gh api graphql` call per 20 PRs (a PR whose read fails fails alone; a call that fails whole is retried one PR per call),
and derives each PR's state: head,
mergeable,
merge state,
review decision,
requested reviewers,
unresolved threads,
check rollup,
the actionable flags and the next action.
The same function backs `cos pr`.
`PR.observe` keeps each read in the PR's `last`.
A failed read sends no `PR.observe`, so the PR's `last` stays as it was.

A lead is a session like any other: its push (`cos claim-hook`) subscribes its conversation to its branch, and its PR wakes it as Who gets a WAKE says.
Four things supervise a lead.
`cos revive --auto` (see Revive on demand), on unless `cos machine --write --auto-revive off`, resumes a dead one only when there is work for it.
`cos watchdog --auto` (see Lead watchdog), on unless `cos machine --write --auto-watchdog off`, nudges a quiet one with no PR, then tells its chief, then pops you up.
`cos failover --auto` (see Account failover), on unless `cos machine --write --auto-failover off`, moves one whose Claude account hit its usage cap to the next account.
Auto-close closes it once its PR ends.
Past that, cos does not chase a quiet lead, release its wait or hold its PR from you until `cos evidence` passes.
The chief runs `cos evidence` by hand, `cos revive` for what `--auto` leaves, and `cos close` for what Auto-close leaves.
Each session's `Owner` keeps its marks per PR in `prs[<url>]`: the offer in flight, the wake, the CI round, re-requests and ready pop-ups.
Each of its effects runs in a named journaled step, so a replay does not repeat it; a send whose process dies after delivery and before its journal entry repeats once.

**Board.** `LEDGER_DIR=<ledger> cos board` reads each PR as its `PR` object last read it, in one admin SQL query, and each lead's pane from Rex, with no GitHub call; its first line gives the oldest PR read.
It groups each open task under needs the human (ready to merge, held by `after=`, or waiting on review with the head's age, or a lead waiting on a prompt, its row ending `prompt: <text>`),
leads stuck (a lead with no PR and no dependency whose pane is idle, hung or in error: `next: lead idle`, `lead hung` or `lead error`),
leads working (a flag to fix, CI running, no PR yet) and quiet (waiting on a dependency, worker gone, read failed, or a PR that ended, `next: close`),
then since last look: PRs that merged or closed in the last 24 hours.
`cos board --live` reads GitHub now, and writes nothing.

**Every ledger.** `cos board --all` prints one section per ledger,
a directory with `events.jsonl`,
in the parent of `$LEDGER_DIR` (else `${COS_STATE:-${XDG_STATE_HOME:-~/.local/state}/cos}`): a `== <ledger name> (<ledger dir>)` line,
then that ledger's board,
or `no ledgers under <dir>` when it finds none.
A ledger with no open task prints `no open tasks`.
A ledger it cannot read prints its error, the rest still print, and the command exits 1.
`cos board --all --live` reads GitHub for every ledger.

`PR.last` holds the state below and `read_at`, the read's UTC time.
Other tools read it through the admin SQL API:

| Field | Meaning |
|---|---|
| `state` | `OPEN`, `MERGED` or `CLOSED` |
| `number`, `title`, `url`, `branch`, `sha` | The PR and its full head SHA |
| `base`, `base_sha` | The base branch and its SHA |
| `mergeable`, `merge_state`, `review` | GitHub's mergeable, mergeStateStatus and reviewDecision (`NONE` when null) |
| `requested` | Logins and team slugs with a pending review request |
| `threads[]` | Unresolved threads: `id`, `path`, `line`, `author`, `body` (first line), `url`, `seen` (newest non-author comment id), `reply` (`<login>: <first line>` of it, or empty) |
| `checks` | `rollup` (GitHub's state, or `NONE` while no check has registered on the head), `pass` (count), `failed[]` (`name`, `url`), `pending[]` (names) |
| `no_checks_since` | While `rollup` is `NONE`: when the `PR` object first read this head with no checks. After 2 minutes with none (`COS_NO_CHECKS_S` seconds overrides it) the head counts as green, so a repo with no CI still reaches ready; the object keeps the wait per head in its `no_checks` state |
| `updated_at`, `committed_at` | The PR's last activity and its head commit's date |
| `head_repo`, `merged_by`, `merged_at`, `viewer` | The head branch's repo, who merged it and when (empty while open), and the login the read ran as |
| `diff` | `additions`, `deletions`, `files` (counts over the whole PR) and `top[]` (`path`, `additions`, `deletions`): the 5 most-changed of its first 100 files |
| `comments[]` | The unanswered PR conversation comment and review body (each the newest from someone but the PR's author, with text): `kind` (`comment` or `review`), `id`, `author`, `body` (first line), `url`, `bot`. Newer than the head commit and than the author's newest comment; a bot's conversation comment is left out |
| `flags` | Subset of `conflict`, `ci-failed`, `changes-requested`, `review-threads`, `pr-comments`, in that order |
| `ready` | Approved or no review required, checks green (or none for 2 minutes), mergeable, no open threads |
| `next` | `close`, `lead fixing`, `CI running`, `no checks yet`, `human merges` or `waiting on review` |
| `rerequest` | Logins to re-request now |
| `wake_key` | `<sha>/<flags>/<thread ids+seen>`, then `/<base sha>` while it conflicts, then `/c:<id>` and `/r:<id>` of `comments`: what a wake was sent for |

`$LEDGER_DIR/wakes.jsonl` holds one JSON line per wake an earlier build delivered to a lead, and one per outcome.
Nothing writes it now (`Ledger.log` was its only writer), so `cos retro` and `cos distill` find no new wakes in it.
`cos retro` lists each closed task's wakes as `wakes[]` (`id`,
`at`,
`via`,
`sha`,
`flags`,
`failed`,
and the outcome's `after_s`,
`pushed`,
`cleared`,
`still`,
`state`,
null while the wake has none,
`lessons`: each `lesson:` note on the task written at or after the wake and before the next one,
and `actions`: what the lead did after it,
from `actions.jsonl`,
or null).

`cos distill`,
on each run under its lease,
writes `$LEDGER_DIR/actions.jsonl` (`cos/bin/actions.py`): one row per wake whose window has closed,
joined with the lead's Claude Code transcript (`<home>/projects/*/<conv>.jsonl` under `$CLAUDE_CONFIG_DIR` (else `~/.claude`), `$COS_LEAD_CONFIG`, `~/.claude` and each `~/.claude-*`; the newest when several match; a missing one is looked for again each run).
The window opens at the first transcript record, in file order, holding the wake's `WAKE … · PR #<n> @ <sha7>` line, and ends at the lead's next prompt that is not a task or cos notification, the next wake for the PR, or the task's close (`end`: `prompt`, `next-wake`, `close`).
Each tool call becomes labels from a fixed table (`git:merge`, `make:test`, `edit:python-heredoc`, `edit:tool`, `bookkeeping`, `other`, …; reads none);
a row keeps labels, counts and `status` (`labelled`, `empty`, `unreceived`, `no-transcript`, `unsupported` for Codex, and, not counted, `no-conv`, `excluded-via` for a wake not sent to the lead or resumed, `two-prs` for each of two PRs' wakes sharing a window), never command text, paths or output.
Rows carry the parser version `v`; the last row per wake wins, and each sync prunes rows older than 90 days or past 20,000 lines; an expired row is never counted.
A wake or ledger that fails to sync is skipped with a report line.

| Field | Meaning |
|---|---|
| `v`, `kind` | `1`, `wake` |
| `id` | 12 hex digits naming this wake |
| `at` | UTC time it was delivered, `YYYY-MM-DDTHH:MM:SSZ` |
| `task`, `lead`, `owner` | The ledger task, its lead and its `owner` field |
| `conv` | The conversation the wake went to; `null` for a resumed gone lead |
| `via` | `lead` (Reason message), `resume` (gone lead reopened with it), `release` (dependency release), or, from older heartbeats: `ask` (gone `cos watch` session's inbox item), `claim` (the session that pushed the PR's branch, in `<state root>/.sessions/wakes.jsonl`) and, before 0.7.0, `session` (another session on the PR's branch) |
| `to` | Only for `via: claim` and `session`: the session's Reason address |
| `pr`, `number`, `sha` | The PR and the head SHA the wake was sent for |
| `flags`, `failed` | Its actionable flags and the names of its failed checks |
| `threads` | Open review threads |

An `outcome` line has `v`, `kind` (`outcome`) and `at`, and:

| Field | Meaning |
|---|---|
| `wake` | The `id` of the wake it closes |
| `after_s` | Seconds since the wake was delivered (a later dependency release does not restart it), accurate to one read |
| `state`, `sha` | The PR's state (`OPEN`, `MERGED`, `CLOSED`) and head SHA at this read |
| `pushed` | Whether the head moved since the wake |
| `cleared`, `still` | The wake's flags no longer set (not flagged, not proven fixed) and still set |
| `next` | Only when a wake on the same head and flags replaced it (another thread, a reviewer's reply, a new owner) and that wake's line was written: its `id` |

**Wake rule.** The actionable flags are `conflict` (mergeable is CONFLICTING),
`ci-failed`,
`changes-requested` (a review requested changes on the current head),
`review-threads` (unresolved threads) and `pr-comments` (a PR conversation comment or a review body from someone but the PR's author that the lead has not answered: it came after the head commit and after the author's own newest comment;
a bot's conversation comment, such as a coverage report, never counts, a bot's review body does).
When they are non-empty and differ from the last wake for that head SHA,
flags and set of open threads,
and a later read finds the same key with no checks pending (a conflict alone at once; at most `COS_SETTLE_MAX_MIN` minutes, 10, after the hold began),
one session,
picked as Who gets a WAKE says,
gets one Reason message,
the work packet:

```
WAKE conflict+ci-failed · PR #12 @ 03ffe30
conflict: feat conflicts with main @ 9c1d2e4
failed: tests https://github.com/o/r/actions/runs/1/job/2
  <the failed job's last log lines, 15 at most>
thread: a.py:3 alice: rename this https://github.com/o/r/pull/12#discussion_r1
do: merge main in and resolve the conflicts; fix the failed checks; reply to and resolve each thread; push once, then end your turn.
```

Each (sha, flags, threads) wakes once: a push, a new flag, a new thread or a reviewer's answer in an open thread, or a new PR comment or review body wakes again; the lead's own reply does not, and a push or the lead's own PR comment ends a `pr-comments` flag.
Green checks, running checks, a pending review and a base that moved without conflict never wake a lead.

**CI rounds.** A `ci-failed` WAKE delivered on a new head whose failed checks share a name with the last counted round's is the next round; from round 2 the packet carries `round <k>: …` (reproduce locally before the next push).
A green read, another failing check or a new owner starts the count over; pending CI holds it; other flags never count.

**Who gets a WAKE.** Each PR's packet goes to one candidate at a time, in this order, with failover:

1. A subscriber in Restate's `PR` object, from `cos durable serve` (see `cos durable serve` above): the owner, else the first active subscriber, with failover, each reached by its own `Owner` object (key: its conversation), which holds every PR it was woken for.
   `cos claim-hook` subscribes the session that pushes a branch,
   through `cd <dir> &&` or `git -C <dir>` too,
   when git shows the push (the remote-tracking ref's newest reflog entry is `update by push`,
   under 10 minutes old,
   at the pushed commit) to a GitHub remote (a `github.com` host,
   an ssh alias such as `github.com-work` and a port included) and the branch is not the default one (`<remote>/HEAD`,
   else `main` and `master`): it sends `Branch.subscribe` to restate-server's ingress with the push's `sha` and reflog time,
   keyed `sub:<repo>:<branch>:<conv>:<sha>:<pushed>`.
   Each push is subscribed once: the first hook to see a reflog entry marks it in `<state root>/.sessions/pushes`, so a later no-op or failed push of the same commit by another session sends nothing.
   The poller hands the branch's subscribers to the PR once it opens; each later push goes to that PR at once, so the owner's own push acks its pending wake.
   `cos watch <url>` subscribes a session directly, and `cos unwatch <url>` declines it for good: its later pushes and watches stay declined until `cos watch <url> --take`.
   The packet ends with two lines,
   `Nothing to push? Answer with cos ack <url> "<why>"; add --ask to put a question to your human.` and `cos unwatch <url> stops these.` A lead is a subscriber like any session: its push subscribes it,
   and a wake it does not answer with a push or `cos ack` within `COS_ACK_MIN` passes on as a session's does.
2. Nobody left: no session.
   A session on the PR's branch that never pushed it runs `cos watch <url>`.

**Answering without a push.** A wake that needs no push (a review with nothing to fix, a check that fails on `main` too, a thread that waits on you) is answered with `cos ack <url> "<why>"` from the session it reached (`PR.ack`).
Only the PR's owner, active on it, with the wake delivered to it, can ack.
The ack clears the pending wake, so the ack timer fails nobody over and pops nobody up.
The wake key stays delivered, so the same state does not wake the session again; a new state does.
A late ack counts too: once the ack timer has marked the session `no ack` and the wake missed, a `cos ack` from the session it was delivered to makes that session active and the owner again and clears `missed`; the pop-up already sent stays.
Anyone else gets `acked: false`, nothing changes, and `cos ack` exits 1 with a line that names the usual cause: a newer state of the PR replaced the wake, and a new WAKE follows if it needs the session.
`cos ack --ask <url> "<question>"` also pops you up once with the question and the session's resume line.
`PR` keeps the last 20 acks (`key`, `conv`, `reason`, `ask`, `popped`, `at`, and `late: true` for a late one), which `cos cost` counts.

A candidate's `Owner` never sends the packet itself: it asks the session's own machine.
Reason resolves a conversation's address only on that machine,
so each hook records where its session runs on the PR entry: `cos claim-hook`'s push and `SessionStart` (`resume`) and `cos watch` send `person` (the machine's Reason person, from `machine.json`, else `reason-network who`),
`pane` (`REX_BLOCK`) and `cwd` (the session's real one),
and a later reading replaces them.
The `Owner` makes a Restate awakeable,
sends `deliver` (`{id, conv, pane, cwd, packet, resume: true, reply: <the awakeable's id>}`, a new `id` and awakeable per attempt) to `<person>/cos-actions`,
the `cos teammate host` of that machine,
and waits up to `COS_DELIVER_S` seconds (90) for the host to resolve the awakeable with its reply (`{id, result, why}`) at the orchestrator's ingress.
The host sends the packet to a live pane's session, or resumes a gone one with it as its prompt (see [deliver.py](cos/bin/deliver.py)).
`delivered` and `resumed` make the candidate the owner, with `COS_ACK_MIN` to ack;
`failed` marks it `offline` (`deliver failed`) and the next candidate is offered the wake at once;
`unknown`, no reply, or a reply to another `id` holds the wake for the next read, which offers it again with a new `id`.
A session on the mini goes the same way, to the mini's own `cos-actions`.
The `Owner` keeps each PR's last reply as `prs[<pr>].delivery`.
An entry an earlier build wrote names no machine, and is delivered through this machine's own host.

Delivery needs,
on every machine,
`cos machine --write --orchestrator <the orchestrator machine's Reason person>` (the host serves no one else) and the host running (`cos serve`, `com.0xjgv.cos`) with `COS_RESTATE_INGRESS` naming the orchestrator's ingress (`cos install-launchd` copies it from your shell;
the default, `http://127.0.0.1:18080`, is right on the orchestrator itself);
`cos doctor` reports a `machine.json` with no orchestrator and a machine where no `reason-network listen --as cos-actions` runs.
On the mini, `cos machine --write --notify <the laptop's Reason person>` sends your pop-ups (missed, ready to merge, a failed re-request, `cos doctor --alert`) to the laptop's screen; with none named they go to the mini's own.

When a PR merges or closes, each subscriber that has not declined it, a lead included, gets one line, once, and the poller stops reading the PR once all are told; a subscriber's push or `cos watch` reads it again, so a reopened PR wakes its subscribers again, while a reopen with neither goes unseen.

**Auto-close.** An ack delay (`COS_ACK_MIN`, 15 minutes) after a subscriber was told its PR ended (its end notice delivered, or its session gone),
`PR.report`'s delayed `Owner.reap` asks the `cos-actions` session of the machine that subscriber's entry names then to close the open ledger task (active, review or blocked) whose `pr` is the PR and whose lead is that subscriber (its `lead_conversation` field or its rex-agents record).
The host runs `cos close <task>` there, so the lead's pane, processes and worktree go and the task reads `done` (`dropped` for a closed PR).
The delay is the lead's chance to answer its end notice: send `DONE:`, record its lessons.
A subscriber that leads no task on the PR, such as a `cos watch` session, or a task a chief already closed (done or dropped, its worktree gone), closes nothing;
a task that reads done or dropped with its worktree still there (its lead set the state itself) goes to its driver with the lines that reopen and close it.
The host leaves the close to the task's driver when the lead missed its end notice (`notice` not delivered or gone: a failed send, a session elsewhere, a report from before `notice` was kept; or gone then and live again now in its recorded Rex pane, its worker's current one or Reason),
or when a rex-agents worker `cos close` would stop by name,
live or recorded,
is not verified as that subscriber on this task (`identities.task_worker`: its record names this ledger, task, worktree and conversation).
That, or a refused close (a dirty worktree, say), leaves the task as it was and asks its driver once (`ledger ask <task> ... --to driver --as heartbeat --key auto-close:<task>:<end>`), naming why.
A refusal whose item cannot be written reads `unknown`, and its retry writes only that item, then pops you up as below.
Nothing runs when the PR reads open again by then,
nor for a reap left from an earlier end of a reopened PR,
nor again for a close already answered delivered or failed at that end: the host keeps that result for a week by PR,
conversation and end,
so a retry after a lost reply gets it again without acting.
A close that machine cannot answer (`unknown`: no reply, an unreadable ledger) goes again an ack delay later, three times in all, then pops you up, as does an entry that names no machine or a host too old to know a close request.
The `Owner` keeps the reply as `prs[<pr>].close`.
Fast-forwarding the root checkout, recording lessons and starting waiting work stay with the chief, as does a task no reap reached, which `cos board` keeps showing `next: close`.
When the poller reads a subscribed PR ready to merge,
you get one pop-up per head (``cos <o/r#n>: <title> <url> is ready to merge (review <decision>, checks green|no checks); cos queue lists it``, `no checks` once a head has had none for 2 minutes) while a `cos watch` subscriber has not declined it,
and `cos queue` lists it as `watch:ready:`;
a PR only pushed, a lead's included, gets neither, and `cos queue` lists a ledger task's ready PR as `<ledger>:ready:<task>`.
A machine that cannot read its Rex or Reason, or does not answer, wakes no session: the wake waits for the next read.

The hooks go in `~/.claude/settings.json` (Claude Code skips the `PostToolUse` one for a command with no `git` part):

```json
{"hooks": {
  "PostToolUse": [{"matcher": "Bash", "hooks": [
    {"type": "command", "if": "Bash(git *)", "command": "cos claim-hook"}]}],
  "SessionStart": [{"matcher": "resume", "hooks": [{"type": "command", "command": "cos claim-hook"}]}],
  "SessionEnd": [{"hooks": [{"type": "command", "command": "cos claim-hook"}]}],
  "Stop": [{"hooks": [{"type": "command", "command": "cos claim-hook"}]}]}}
```

It reads the hook's `hook_event_name`,
`session_id`,
`source`,
`stop_hook_active`,
`cwd` and `tool_input.command`,
never stores the command,
prints nothing but a resumed session's missed packets,
in block mode a `Stop` decision,
and on `PreToolUse` the guard's refusal of a merge or deploy,
and exits 0 on every error;
when restate-server fails it appends one line (time, conversation, then repo, branch and sha or the hook event, and the error) to `<state root>/.sessions/hook.log`.
A Codex session cos did not launch, which runs none of these hooks, subscribes with `cos watch`.

The session hooks keep a session's PRs in step with it.
When a session ends,
the hook finds each PR where it is an active subscriber (one admin query) and sends `PR.session` with `live: false`: the subscriber turns `offline` (`session ended`),
stops being the owner,
and a wake still waiting on its ack goes to the next active subscriber at once instead of after `COS_ACK_MIN` (with none left the wake is missed and the human gets the reopen pop-up).
Claude Code gives a `SessionEnd` hook 1.5 s, so it gives up on restate-server 0.8 s after it starts.
When `claude --resume` reopens the session (same session id),
each PR where it is active or offline gets `live: true` with its machine,
pane and cwd,
so the next wake finds the pane it resumed in: it is active again,
a live owner keeps the PR,
and with no owner a wake that went missed while it was closed is printed into the resumed session's context,
recorded as delivered to it (and in its `Owner`),
with `COS_ACK_MIN` to answer.
An `offline` session is looked up again when a later wake reaches it in the order, and comes back active when it is live, so a resume whose hook failed still comes back.
Branch subscribers are left alone: a branch carries no wake, and the poller's hand-off adds them to the PR as active.

**Stop gate.** When a session tries to stop,
the `Stop` hook asks its `Owner` once (`Owner.stop`) which wakes it still owes: a wake delivered to it as the PR's active owner,
still the key of the PR's last read on an open PR with flags,
with no push or `cos ack` since the offer,
and not named at an earlier stop.
The hook appends one row per owed wake to `<state root>/.sessions/stops.jsonl` (`{v, at, conv, pr, key, flags, blocked}`).
With `machine.json`'s `stop_gate` at `block` on the orchestrator (`cos machine --write --stop-gate block`), `Owner.stop` also returns a two-line reason and the hook prints `{"decision": "block", "reason": …}`.
Claude Code then refuses that stop and hands the session the reason: it names each PR and its flags, says to stop again if the wake was handled on GitHub, and else to push once or `cos ack`.
The next stop carries `stop_hook_active`, and the hook sends nothing for it, so one wake key refuses one stop at most.
On agy (1.5.21) the hook answers `continue` rather than `block`, and agy's next stop says `continuationActive: false`, against its own docs, but `executionNum: 1`, the stops a hook continued this turn: the hook reads an `executionNum` above 0 as `stop_hook_active`.
Without `block` the hook only records, and that is the default.
`Owner.stop` reads `machine.json` at each stop that owes a wake, so a change needs no restart.
A reply or a resolved thread needs no push, and the last read keeps its flags until the next one, so the gate can refuse one stop it should allow.
The hook gives up on restate-server 1.5 s after it starts; an error costs one `hook.log` line, and the stop stands.

**Re-request.** When a reviewer's latest review commented or requested changes on an older head,
they have not approved,
every thread that reviewer opened is resolved,
and no request is pending for them by name,
the PR's duty `Owner` re-requests them in one GitHub call,
once per (sha, reviewer),
and keeps the marks in its `prs[<pr>].rerequested`.
Leads never re-request.
A failure is one pop-up for you per (sha, reviewers), not tried again at that head.

**Lead accounts.** A lead starts on its `--account`, and `cos failover` may move it to the next account at a usage cap and record the new one in the task's `account` field, which `cos start --recover` then uses (see Account failover).
An account is a Claude Code config dir: `<name>` is `~/.claude-<name>`, known while it holds `.claude.json`, and `default` is no `CLAUDE_CONFIG_DIR` at all, so Claude Code reads `~/.claude` and `~/.claude.json` (`CLAUDE_CONFIG_DIR=~/.claude` would read `~/.claude/.claude.json` and lose the login).
A `<name>` is `[a-z0-9][a-z0-9_-]*`, so a copy such as `~/.claude-work.bak`, `.old`, `~` or `.2026-12-02` is no account (a copy named with a dash, such as `~/.claude-work-old`, still is): cos reads no transcript, registry entry or memory there, `cos doctor` checks none and `cos start` lists none.
`cos start --account <name>|default` picks a Claude lead's account.
With no `--account`, the lead runs on `$COS_LEAD_CONFIG`, else on the caller's `$CLAUDE_CONFIG_DIR`, which rex-agents hands a Claude worker when no `--env` names one, else on `default`.
An unknown account is refused before any change, naming the missing `.claude.json` and the accounts that exist, and so is `--account` for a Codex lead or with `--recover`.
The task records the account as `account=<dir>` or `account=default`.
Three things keep it: rex-agents records the launch's `--env CLAUDE_CONFIG_DIR=<dir>` and replays it on each resume (`cos revive`, `deliver`, `cos decide`),
`cos start --recover` relaunches on the recorded account whatever `COS_LEAD_CONFIG` its caller has,
and `cos start` unsets `CLAUDE_CONFIG_DIR` for a `default` lead.
A task from before accounts has no `account` field, so `--recover` runs it on the caller's `COS_LEAD_CONFIG`.
A `default` lead that another path resumes from a shell with `CLAUDE_CONFIG_DIR` set gets that dir, since its rex-agents record names none (a known limit).
`cos failover` is the only fallback, and only at a usage cap: a lead whose account is logged out, or rate limited per minute, stops.
`cos doctor` checks each account a lead can run on: no login, no `reason-network` or no `pstack` plugin is a problem, since a `cos start` with no `--profile` runs the lead profile, which needs pstack.

**Root hub.** Leads work in worktrees; the repo's main checkout is the hub they draw from (teammates' `PROFILE.md`, `.worktreeinclude`, agent config).
When a lead's PR merges, the chief fast-forwards it, not cos.
Before `cos decide`'s reject resumes a gone lead, and before `cos start --recover` relaunches one, cos reruns `wt-impl <branch>` from the root, which recopies the include files the root updated since (a worktree copy edited after the root's stays) and fast-forwards the worktree to `origin/<branch>`.
A failed `wt-impl` costs one stderr line, never the resume.

`cos board` counts a lead live while a rex-agents pane of the conversation its task records as `owner` is open in any Rex session (`rex-agents status --all`), so the board reads the same from any shell.
A gone lead stays gone until there is work for it (see Revive on demand), or the chief runs `cos revive` or `cos start --recover`.

**Revive on demand.** A dead session comes back only when there is work for it, never just because it died, and never as a lead whose PR is merged or closed.
A lead with an open PR comes back on its PR's next WAKE (`deliver`'s resume).
Every resume path,
`deliver`,
`cos revive`,
`cos start --recover` and a queue reject,
asks one guard first (`effects.refusal`),
and `deliver`'s and a reject's resume ask it again after the worktree refresh: no resume when the task and its rex-agents record name different conversations or the task's is malformed,
the conversation exited cleanly,
it runs elsewhere on Reason,
or the lead's PR is merged or closed.
The PR is the task's `pr`, else the one GitHub has from the lead's repository's branch, open or at its pushed head (a lead opens it before recording it), read once per resume; a branch never pushed has none.
A PR or Reason that cannot be read refuses too, as `unknown`, so a WAKE is offered again rather than handed on.
`cos serve` runs `cos revive --auto` each minute on every machine;
`cos machine --write --auto-revive off` stops it there from its next minute with no restart (it can close a pane someone just started using and reads GitHub beside the Poller), and `COS_AUTO_REVIVE` at `1` or `0` in `cos serve`'s environment overrides `machine.json`;
it runs over the ledgers there: it resumes an `active` lead with no `pr`,
and no PR from its branch on GitHub either (an open one from its repository, or one at its worktree's head, which it opened before recording it; read when a resume is due),
that died uncleanly once it has been seen dead for 3 minutes,
placed as `cos revive` places it,
once a fresh read of its ledger still shows it active with no `pr`.
A lead that died uncleanly is one whose pane is gone or a bare shell,
with no live Reason session elsewhere,
no process on the machine running its id as a whole argument,
and no clean end recorded (`cos claim-hook`'s `SessionEnd` with any reason but `other`, which a hangup gives, cleared by its next `SessionStart`).
Only a Claude Code session whose config runs `cos claim-hook` on `SessionEnd` and whose transcript was written since `--auto` first ran on the machine (`.sessions/revive-since`) is resumed: one that ended before then,
or under a config with no hook,
may have exited cleanly with no record,
and a Codex session,
which records a clean end (any `SessionEnd`, which Codex sends only on `/quit` and Ctrl-C) but whose transcript `--auto` does not read,
stays down until `cos revive`.
After a resume, the next waits 1 minute, then 5; when a fourth would be due in an hour (15 minutes after the third), cos stops resuming that lead and pops you up once (each minute until the pop-up goes) until it is seen live again or someone runs `cos revive` by hand on it.
Each try is written down before its resume runs, so a crash in a pass repeats none; a death between a pop-up and its record repeats that pop-up once.
A chief is never resumed by `--auto`: a dead chief stays down until you start it.

**Stale sessions.** When Claude Code updates, a running session keeps the binary it started with until it restarts.
`cos restart-stale` finds each one on this machine and restarts it onto the installed version at its next safe point, never mid-turn.
`cos serve` runs `cos restart-stale --auto` each minute on every machine unless `cos machine --write --auto-restart off` (read each minute, so with no restart) or `COS_AUTO_RESTART=0` in its environment switches it off; `COS_AUTO_RESTART=1` keeps it on whatever `machine.json` says.
A session is a rex-agents worker pane running Claude Code (leads, role workers, the agents a lead launches) or a ledger's chief from `<ledger>/chief.json`; a pane the human started, with no rex-agents label, is never touched.
Its version and state come from Claude Code's own registry,
`<config>/sessions/<pid>.json` under `CLAUDE_CONFIG_DIR`,
`COS_LEAD_CONFIG`,
`~/.claude` or a `~/.claude-*` account,
for the pid in the pane's foreground (`rex block call ... process`),
compared with the version `~/.local/bin/claude` links to.
A worker is restarted only when that registry says `idle` and has said so for 2 minutes (an entry with no time waits); `busy` (mid-turn), `shell` (a background shell or Monitor runs) and `waiting` (a question or permission prompt open) wait, and each pass says why.
A worker it cannot restart is reported once per session, installed version and kind of stall: `shell` held an hour, 3 failed tries (with the last failure's why), or a Claude Code with no `/restart`.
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
It fires no `SessionEnd`, so cos records no clean exit, `PR.session` never sees the session go offline, and `cos revive` sees it live throughout.
Keys typed into an open dialog answer it (Enter approves a permission prompt, Esc cancels the tool call and the turn), so `/restart` is typed only after an idle check and entered only after a second one finds the session still idle with exactly `/restart` on its prompt;
anything else gets no further key, and the next pass enters the `/restart` it left, or erases a `/remote-control`.
When that second check fails with the session idle (at once, or within 10 s once a short turn ends), Backspace erases what the prompt holds if it is a piece of the text the pass typed, so the prompt is left empty; any other text is left alone.
A vim-mode prompt (`editorMode` in the session's `<config>/settings.json`) gets no key unless Claude Code's `-- INSERT --` label shows below the prompt,
and a `-- NORMAL --` label there gets none: it draws no label in normal mode,
where typed letters run as commands (`/remote-control` left `te-control` on a second line).
The prompt is read from the pane's VT capture without its dim text: Claude Code draws its placeholder and its suggested next prompt dim, which a plain capture shows as typed.
`/restart` is typed first, with Remote Control as it is, and Claude Code's reply is read from what the session's transcript (`<config>/projects/<dir>/<sessionId>.jsonl`) gains after the Enter, not from the screen, which wraps a reply and scrolls an old one off.
Claude Code refuses it while Remote Control is connected ("Can't restart while Remote Control is connected"), and only that refusal gets `/remote-control` and its dialog's "Disconnect this session", then `/restart` again;
Remote Control reconnects by itself once the session is back, under a new session link, so a claude.ai or phone view of the old link goes stale.
A Claude Code without `/restart` (one outside its native install root, `${XDG_DATA_HOME:-~/.local/share}/claude/versions`, hides it) answers `Unknown command: /restart`: the pass reports it, keeps Remote Control connected and the prompt empty, and never tries that session again on that version.
A session launched with a flag `/restart` cannot carry over (`--append-system-prompt-file`, a tool allowlist or restricted settings) answers "Can't switch to the new version from inside this session" before any Remote Control check.
The pass reports it the same way, keeps Remote Control connected and never tries it again on that version.
cos passes a lead's and a chief's terms inline, so only a session launched another way gets that answer.
Esc goes only to that dialog, on screen: one that does not offer that choice is closed with it and the session is left as it was, and when no dialog shows (a turn started instead) no key follows.
A chief is never restarted unasked: once per installed version it gets one Reason line, to the conversation its registry names, saying what it runs and how to restart itself.
A chief from cos 0.9.0 (`chief.lock`, no `chief.json`) is not found and not told.
Each try is written to `<state root>/.sessions/restarts.json` before any key is typed; a pass that typed no key (the session busy again, its prompt holding a human's draft) takes the try back.
A session gets at most 3 tries per installed version, 10 minutes apart, then the pass names it each minute for a restart by hand; its record goes once it is current or gone.
A Reason message that lands in the second or so while a session re-execs can be lost: one of eleven in testing stayed `accepted` and never reached the session.
A lost WAKE is not dropped: with no ack within `COS_ACK_MIN` the PR offers it to the next subscriber, or with none keeps it as missed and pops you up (`PR.timeout`, `nobody`).
Known limit: that timeout also marks the restarted lead, still running, offline (`no ack`), so it gets no further wakes until it pushes or acks, and the pop-up asks you to reopen a session that is live.

**Terms reload.** A restart keeps the appended system prompt the session launched with, as `/compact` does, so on its own it picks up no new lead terms, profile terms or plugin path they name.
`cos chief` on Claude Code and `cos start` for a Claude lead with a terms file set `COS_TERMS`, the digest of the terms they launch with, and run `cos terms --hook || true` on each `SessionStart`.
The hook renders the session's terms as the installed cos would now: a chief's from `cos/agents/`, a lead's from its task's `parent`, `profile`, `harness`, `worktree` and `mode` fields (`ledger show --json "$LEDGER_AS"`).
Matching `COS_TERMS`, it prints nothing.
Otherwise it writes them to `<state root>/.sessions/terms/<digest>.md` (in one step, and only when that file is missing or differs) and adds a short note to the session's context: read that file in full before anything else; it replaces the launch terms, and where they differ the file wins.
The note names the file rather than holding the terms, since Claude Code saves a hook's context over about 10 KB to a file and shows a 2 KB preview, and a lead's terms run about 36 KB (measured, Claude Code 2.1.334, where a session followed the note after `/restart` and after `/compact`).
It comes back after each restart or compaction until the session is launched anew; any failure (an unreadable task, a profile that no longer resolves) prints nothing and leaves the launch terms.
A session launched before this hook, a Codex or agy chief and a Codex lead have no reload: their terms change only with a fresh launch.

**Restart on request.** A Claude Code session asks for its own restart with `cos restart-me [--force] ["<note>"]`, run as a tool call, then ends its turn: after `cos update`, say, or once its hooks or plugins changed.
A restart loads the installed Claude Code binary, plugins, skills, settings files and hook code anew;
the appended system prompt (a lead's or chief's terms) is part of the command line `/restart` replays, so it stays as launched, and a session cos launched with `cos terms --hook` is pointed at the installed cos's terms when they changed (Terms reload).
It is refused with exit 2,
and nothing written,
outside an agent session,
on Codex or agy,
naming `cos chief --harness <codex|agy> --resume <id>` for a chief and `rex-agents resume --name <worker>` for a worker (and `codex resume <id>` by hand on Codex),
whose pane ends when it exits,
when this machine's restart pass is off (`machine.json`'s `auto_restart` is `off`, or `COS_AUTO_RESTART=0` in its environment),
naming `cos machine --write --auto-restart on` or that the variable be unset (a `COS_AUTO_RESTART=1` in its environment does not overrule `machine.json`'s `off`: it is the caller's, not `cos serve`'s),
without a Claude Code process above it whose registry names its conversation,
when its last restart loaded what a new one would (below) and `--force` is not given,
outside a Rex pane (`rex whoami --json`),
or when that pane's foreground process is another.
It writes `<state root>/.sessions/restart-me/<sessionId>.json` in one step, and only where none is.
The request holds the pid,
the registry's `startedAt`,
the pane,
the note (one line, at most 500 characters),
when it asked,
its transcript's size then,
its tries,
the last failure's why,
whether a chief was asked to disconnect Remote Control,
the session's Claude Code config dir,
and whether its `COS_ROLE` is `chief`.
A second request while one is pending keeps the first and its note, and says so; one left from before the session's last restart is replaced.
Each `cos restart-stale` pass acts on these first, under its record's lock, and also when `rex-agents status` fails.
It reads the session's registry entry and transcript in the config dir its request names, so it finds a session under its own `CLAUDE_CONFIG_DIR` that `cos serve`'s environment does not name.
`cos restart-me` never waits on that lock: before the pass writes or removes a request it reads the file again, and leaves it to the next pass when its pid, `startedAt` or time asked changed, since `cos restart-me` replaced it.
A prompt that reaches the session after it asked drops the request, with no alert, since the session has moved on: a transcript line of type `user` from after it, with text, not `isMeta`, and not a local command (`/restart`, `/remote-control`), its output or a background task's notice.
A Reason message is `isMeta`, so a WAKE does not drop it.
A requester is restarted once its registry has said `idle` for 5 seconds, a chief too and on any version: the request is its consent.
The restart is the same `/restart`, typed and checked the same way, but it counts once the registry's `startedAt` grows: `/restart` rewrites it on the same pid, on the same version too, where lsof and the version show nothing.
A lead with Remote Control connected has it disconnected, as a stale worker does.
A chief's Remote Control is never disconnected by cos: a chief (its `COS_ROLE` when it asked, or a ledger's `chief.json`) whose registry shows it connected gets one Reason line,
`cos restart-me: Remote Control is connected; run /remote-control, choose Disconnect this session, and the restart follows.`,
and its request waits.
A session whose launch flags `/restart` cannot carry over (see Stale sessions) has its request given up at once; the refusal is kept in the request, so when the alert reaches nobody, the next pass alerts again and types nothing.
The pass after the restart, not the same one, sends `cos: restarted onto <version>; continue: <note>` (`cos: restarted onto <version>.` with no note) over Reason to the conversation, so the session takes a turn on it: a Reason message sent while a session re-execs can be lost.
The note is never typed into the prompt; when Reason does not take it, the request stays and the next pass sends it again.
Each restart on request is recorded, for a day, in `<state root>/.sessions/restart-me/receipts.json`: the version it restarted onto and the mtimes of what it loaded (its config dir's `settings.json` and `plugins/installed_plugins.json`, and the installed cos).
`cos restart-me` refuses while the installed version and all those mtimes match: "already restarted onto <version> at <time>; nothing it reloads changed since".
That check sees no hook script, skill outside a plugin, local plugin directory or project `.claude/settings`, so the refusal names `cos restart-me --force`, which skips it.
The plain call keeps the check, so a session that asks after each restart cannot loop.
A request gets 3 tries to restart, and 30 minutes for the restart and its note; then the chief of the task the session leads, else you by pop-up, gets `cos restart-me: <name> (<conv>) asked to restart and cos could not: <why>.`, and the request goes once someone was reached.
A request whose session is gone, or whose registry names another conversation (after a `/clear`), is dropped; a pass that typed no key takes its try back; `--dry-run` writes nothing, and `--name` acts on that worker's request alone, found by its registry's name or its rex-agents pane.
The stale pass leaves a session with a request alone: a chief gets no Reason line, and a worker no stale `/restart`.
The pane stays shared: a keystroke, or a WAKE, that lands after the pass's last idle check and before its Enter still meets the `/restart`.
Sending the note over Reason leaves `/restart` the one thing typed, which narrows that window; it does not close it.

**Lead watchdog.** `cos watchdog --auto` chases a lead with no PR that has gone quiet: first one nudge to the lead, then a Reason message to its chief, then a pop-up to you.
`cos serve` runs it each minute on every machine unless `cos machine --write --auto-watchdog off` (read each minute, so with no restart) or `COS_AUTO_WATCHDOG=0` in its environment switches it off; `COS_AUTO_WATCHDOG=1` keeps it on whatever `machine.json` says.
It watches a lead whose task is `active` with no `pr` and no `wait_for`, with no open inbox item on its task, from it or to it, whose conversation is known and did not exit cleanly, and that runs in one live pane on this machine.
Such an item means the lead waits on someone: an ask it filed, its question its chief passed on to you, or an answer not yet delivered.
A Claude Code lead is read from Claude Code's registry for the pid in its pane's foreground, as Stale sessions reads it, with its transcript and its subagents' transcripts (`<config>/projects/<dir>/<sessionId>/subagents/*.jsonl`); a Codex or agy lead from its Rex pane's status records.
Four kinds of quiet open an incident: `idle` for 4 minutes, counted from the registry's last status change or the last transcript write (a Rex pane idle or done), nudges the lead;
`waiting` for 150 seconds (a permission prompt; a Rex pane blocked) goes to its chief, the prompt in the message;
`quiet` for `COS_HUNG_MIN` minutes (30), a lead reading `busy` or `shell` with no status change, transcript or subagent write (a Rex pane working with no status update, the board's hung), goes to its chief with that evidence;
and `error` for 150 seconds, a Rex pane in error, goes to its chief with the pane's message.
A message counts as delivered only when the session has a live Reason address and `reason-network send` exits 0 without `queued:` in its output: a send to an offline session exits 0 too but is only queued, so the next rung gets it in the same pass.
When Reason cannot be read or `reason-network send` fails, whether it arrived is unknown: the next minute tries the same rung again, and the next rung hears nothing yet.
Fifteen minutes after a delivery with no progress, the next rung gets it: the lead's chief, then you as a pop-up (`reason-network send --notify` to `machine.json`'s notify person, else this machine's).
The chief is each conversation `cos queue` sends a chief its answers at: a Claude Code chief's from its registry, a Codex or agy chief's from `chief.json`, and it is unreachable only when each of them is.
After the pop-up nothing more goes until the incident clears; a pop-up that fails is sent again each minute.
Progress, the condition gone, clears the incident.
A lead gets one nudge per conversation: when it goes idle again after its nudge, its chief hears first.
A new conversation for the task starts over, and a pane or registry that cannot be read, or that runs another session than the task names (after a `/clear`, or a fresh `claude` in that pane), decides nothing and keeps the incident as it was.
A lead whose check raises an error is skipped with one line naming its task, its record as it was, and the rest of its ledger still runs.
`cos watchdog` alone prints each watched lead's state, for how long, and what `--auto` would do; it writes and sends nothing.
`<state root>/.sessions/watchdog.json` holds each task's conversation, whether its lead was nudged, and its open incident; a send is recorded right after it goes, so a death between the two repeats that send once, and a task that ended, or whose ledger is gone, drops its record.
The thresholds come from one measured Claude Code 2.1.333 session: its registry read `busy` while a background subagent ran and `shell` while a background shell ran, never `idle`, so idle is real idle;
its status time and transcript stayed frozen for minutes in every state, so neither alone means stuck;
and Claude Code moved a foreground Bash call to the background at 180 s, freezing the transcript no longer (measured in a subagent, inferred for the main thread), so only a background shell or subagent should freeze it for 30 minutes.
Known gaps: that was one session on one model with a small context, so a long compaction on a large context is unmeasured, and a lead whose Claude Code runs from outside its native install root (`.../claude/versions/`) is not read.

**Account failover.** When a running lead or chief hits its Claude account's usage cap, `cos failover --auto` moves it to your next Claude account and it carries on in the same conversation, with no one typing.
An account is the default (no `CLAUDE_CONFIG_DIR`: `~/.claude`, its login in `~/.claude.json`) or each `~/.claude-*` directory holding a `.claude.json`, such as `~/.claude-work`; `CLAUDE_CONFIG_DIR=~/.claude` is another, unconfigured account, so cos never sets it.
A session is capped when the last reply in its transcript is Claude Code's usage-limit error (`apiError: usage_limit_reached`, its reset `apiErrorParams.rate_limit_info.resetsAt`), read from those fields and never the text; a per-minute 429 or a 529 is not, since Claude Code retries those itself.
At a safe point, idle 2 minutes with an empty prompt as in Stale sessions, cos types `/exit`, then copies the transcript, and the directory of the same name beside it, into the next account that is not capped, under the same project directory; the original stays as it was.
A lead then resumes with `rex-agents resume --env CLAUDE_CONFIG_DIR=<dir>` (an empty value for the default, with no `CLAUDE_CONFIG_DIR` in rex-agents' own environment), and its task gets `account=<dir>` and a `failover:` line.
A chief gets `cd <cwd> && env CLAUDE_CONFIG_DIR=<dir> LEDGER_DIR=<ledger> cos chief <its flags> --resume <id> "<why>"` (`env -u CLAUDE_CONFIG_DIR` for the default) typed into its pane's shell, so `chief.json` records its new account; its flags (`--model`, `--settings`, ...)
are those `chief.json` records, less the ones that name its conversation; a chief launched before cos recorded them gets none.
`ledger say` takes only a task, so a chief's move is a line in the `cos serve` log, not on its ledger.
A lead's pane that Rex has not closed after `/exit` is closed before the resume, so a lead never has two.
A session that does not exit, a transcript copy that fails, a pane with no shell after `/exit` and a resume that fails each pop you up, with the exact command when one is left to run.
A session with Remote Control connected still moves, and you get one pop-up to reconnect it with `/remote-control`.
A session stays on its new account after the old one resets: a move rebuilds its prompt cache, so it moves again only when its new account caps.
The two accounts are different organizations, so Claude Code drops the earlier thinking on resume ("Claude can't use thinking from another organization") and the first turn after a move rebuilds the cache.
When every account is capped, nothing moves, and you get one pop-up per earliest reset, naming that reset, its account and how many sessions wait.
`cos serve` runs it each minute on every machine unless `cos machine --write --auto-failover off` (read each minute, so with no restart) or `COS_AUTO_FAILOVER=0` in its environment switches it off.
`cos failover` alone runs one pass and prints it; `--dry-run` reads its record and prints what it would do, writing nothing.
`<state root>/.sessions/failover.json` holds each capped account's reset, the cap each moved session left, and the reset last popped up.
Known gaps: a session resumed on an account whose `settings.json` lacks Rex's SessionStart hook runs without `REX_BLOCK`, and a session under a config dir that is no account (a `COS_LEAD_CONFIG` outside `~/.claude-*`) is not watched.

**Lead activity.** `cos board` and `cos queue` read each live lead's pane state from Rex (`rex block call ... program_status`: the record the agent reports with OSC 7501), once per pane.
A working pane is hung when it has had no Rex status update for `COS_HUNG_MIN` minutes (30): its newest report, root or child, arrived that long ago.
A record's `updated_at` is when its last report arrived; it does not track progress.
`cos board` shows the state as `worker=<state>` and a waiting lead's prompt on its row; `cos queue` lists a lead whose pane waits on a prompt first.

**The inbox.** A lead leaves each message to its parent in `ledger inbox` too (`ledger ask - "<lead>: <message>" --to driver` before each `QUESTION:`, `DONE:` or `FAILED:`), so its parent, or a session that opens the ledger after it ends, reads it there.
A lead sends to the address `cos start` gave it and never looks it up again, so a parent that restarts with a new Reason address reads its leads' messages in the inbox.
When the parent is gone (its address is `none`, or the send fails or is queued offline), the lead also sends the message to you with `notify: true`.
Reason is the doorbell; the ledger is the mailbox.

**Solo sessions.** A Claude or Codex session with no chief runs `cos watch <PR url>` from its own shell: it becomes a subscriber of the PR's Restate object, with its conversation, Reason address and directory, and `cos durable serve` wakes it as Who gets a WAKE says.
With no subscriber left to take a wake, you get one pop-up per head listing each subscriber's resume line (`claude --resume <id>` or `codex resume <id>`).
`cos unwatch <PR url>` declines it, and another session takes it over with `cos watch <PR url> --take`.
The `solo` ledger that `cos watch` wrote before stays as history: `cos directory` shows its tasks, and with no open task it gives the other commands nothing to act on.

PRs of a repo whose owner is a logged-in gh account are read with that account's token (`cos/bin/cos-gh`).
It takes the owner from an https, scp-style or ssh-alias (`git@github.com-work:<owner>/…`) GitHub URL.

A lead reports done as data: `.cos/evidence.json` in its worktree (format in `cos prompt lead`) holds the PR,
the head SHA it tested and,
per done criterion,
the command,
exit code,
output tail and verdict,
plus one to three `review` places (`where`, a `file:line`, and `why` a reviewer should read it first),
assumptions and open risks.
The task's `evidence` field names the file, relative to the worktree or absolute.
`cos evidence <task>` re-runs nothing;
it prints `ok` only when that file parses,
matches the task's PR and its current head (a SHA of 7 or more characters matches as a prefix),
every criterion passed,
it names its review places and the lead's transcript shows a fresh-context `Agent` call after that SHA was committed,
then a `brief check: <subagent_type> <file>:<line>` line (or `unverified: brief check: <why>` when it cannot read the transcript or the commit here),
one `consult: <teammate> <thread>: <outcome>` line per teammate consult the lead lists in `consults` (`unverified: consult: …`, with the outcome, when this machine's teammate log has no answer to the task on that thread),
one `review: <where>: <why>` line per place and one `unproven: <risk>` line per open risk;
else one line per problem.
The commit time is the mark because leads change code through Bash and scripts as often as through `Edit`: any change that reaches the head moves it, so a fix after the brief check needs another check, after each review round too.

**Local check.** A task's `check` field, set by `cos start --check "<cmd>"`, holds the repo's one CI check, such as `make test` in cos.
The lead commits, then runs `cos check` before every push, so CI need not run on each one: GitHub Actions minutes on a private repo run out.
`cos check` refuses a dirty worktree, runs the command from the worktree root and writes `.cos/check/<sha>.log`: a header with the `sha`, `tree`, `command`, `host` (`uname -srm`) and `started` time, the command's output, then `# exit: <n> wall_seconds: <s>`.
A check that moves `HEAD` or leaves the worktree dirty fails, since the SHA would not name what ran.
`cos evidence` refuses a PR head with no such log, a red one, or one for another command.
A passing log proves the check passed on the lead's machine, a Mac, not on CI's Linux: a Linux-only break still shows only where Linux runs.
In cos, `test.yml` runs `make test` on Linux only on demand: on a pull request when it gets the `ci` label (once per label; remove and add it to run again), on any branch by hand (`gh workflow run test.yml --ref <branch>`), and on main nightly when main moved since its last green run.
Label a pull request `ci` when it changes shell or process handling that may differ under Linux (dash as `/bin/sh`, GNU tools, `pgrep`, `kill`).
A pull request with no checks counts as green after the grace, as before.

Leads keep ownership of their PRs when follow-up requests arrive.
Their brief names the starting revision, review scope and verified test runner.
For new work whose shape is open, the chief sharpens the brief first (see `cos/agents/cos.md`'s Sharpen rule) and quotes the user's request under `User's words`.
Existing-PR maintenance reviews the assigned changes; a new feature reviews the full diff.
Detailed logs stay in evidence files, and messages carry decisions and changes.

For a shared failure, record its evidence and fix owner once in the ledger.
Affected leads compare their failing logs, reuse the diagnosis and keep doing independent work.
When a lead has nothing left until that fix lands, park it:

```sh
ledger set <lead> state=blocked wait_for=<fix-task>
```

`cos board` names the wait: `waiting on <task>`, `continue after <task>` once it is done, or `check dependency <task>` when it is missing, dropped or cyclic.
Nothing holds the lead's PR wakes meanwhile.
Once the dependency is done, the chief sets the lead active and tells it:

```sh
ledger set <lead> --if wait_for=<dep> --if state=blocked state=active wait_for=
```

`--if key=value` (repeatable; key is `state`, `lead`, `title` or a field; an empty value means unset) makes `ledger set` refuse with `condition_failed` unless every condition holds when it takes the lock, so a wait the lead changed first is never overwritten.
`after=<task>` only holds a PR out of `cos queue`'s ready items until that task is done or dropped; it does not park a lead.
A task without a PR must be marked done by its owner after verifying the result.

## Self-improvement

Leads and the chief record each correction as `ledger say <task> "lesson: …"`.
`cos retro [--since <time>]` prints one JSON line per closed task across every ledger (read-only;
it exits nonzero when a ledger cannot be read, and an unreadable `wakes.jsonl`, `actions.jsonl` or `outcomes.jsonl` costs one stderr line and that file's data): the cos release it ran on (`sha`, `cos-<version>`;
tasks started before cos carry a `~/.utils` short sha),
hours,
blocked transitions,
asks,
lessons (each `{seq, at, text, outcome}`: `fixed-by` a merged PR that holds code, or `watching`, with `failed_fix` and its `merged_at` when the cause came back on a task created after that merge; the cause distill gave it, the count of distinct tasks with that cause and the newest lesson time),
the wakes cos delivered (each with the lessons written after it and before the next wake) and PR counts (`pr_commits_after_open`, `pr_reviews`, `pr_review_comments`, null when `gh` fails).
`cos distill` runs on Saturday and Sunday from 10:00 on the orchestrator, through `cos serve`, which runs a failed day again an hour later, 3 runs a day at most.
It feeds the retros since its last good run (seven days back on the first run) to a headless Claude session on `cos prompt distill`,
which acts only on causes seen in several tasks and commits one `distill-*` branch per cause on this repo (`$COS_SRC`, default `~/Code/cos`) or `~/.claude`,
listed in `<date>.prs.jsonl`.
The session runs with `dontAsk` and an allowlist of commands without push or PR creation.
`cos distill` then pushes and opens the draft PRs itself: at most 3 per run, each at most 150 changed lines; it lists refused branches in the report.
A branch of a repo with no `origin` remote stays local and is listed as such.
You merge them.
The session names a cause per lesson in `<date>.causes.jsonl` (a slug, or `null` for a one-off);
`cos distill` checks each line against retro and appends a row to `~/.local/state/cos/distill/outcomes.jsonl`, the only record of lesson causes, which retro reads;
each PR it opens gets a row there on its cause (a branch with no cause is not opened), and its merge or close when GitHub shows it.
One run at a time per state: a second exits with a notice.
A run whose retro reads no closed task while a ledger's `events.jsonl` shows one closed since the cursor (done or dropped, and no request) fails with a notice naming them and keeps its cursor: an empty read there is a broken read, not an empty week.
A dry run prints that line and exits 1 too, with no notice and nothing written.
The report names each failed fix with its PR and the tasks created after its merge, and says how many of the window's lessons were left unassigned.
Reports and logs land in `~/.local/state/cos/distill/<date>.{md,log}`.
A run that starts the session ends with a macOS notification of the PR links.
Before retro runs,
distill syncs `actions.jsonl` and writes `<date>.actions.md`,
which the session quotes under "Repeated fixes (report only)": the coverage line (`actions: eligible n, attributed n, …`) and,
per flag,
each label on at least 3 distinct tasks across all retained rows,
with its rate on wakes without the flag.
In v1 it proposes no change from them.
Before the session,
and in a week with no closed task too,
distill runs `cos teammate tidy <name>` for each teammate `cos teammates --report` names (none on a dry run) and writes the window's report to `<date>.teammates.jsonl`,
which the session reports under "Teammates (report only)": numbers per role version,
lessons by cause,
and the `PROFILE.md` change for a cause in three lessons of one teammate.
A failed tidy or report is a line in the report, never a failed run.
`cos distill --dry-run` prints how many closed tasks retro read and one line per task (`<ledger> <task> <outcome> <title>`), then the prompt for the current window.

`cos improve` measures the attention agents cost you, by hand for now.
A typed turn is a human prompt as `cos cost` counts it, with `<system-reminder>` and `<reason-message>` blocks cut and an empty one dropped; peer prompts, WAKE packets, cos notices, task notifications and tool results are not turns.
A suggestion you accepted is a turn, also counted apart.
A lead's brief (any brief file a ledger task named, matched by text) and `cos revive`'s notice arrive as human prompts and are not turns.
A transcript that cannot be read is reported and the command exits 1, the rest still counted.
A turn or API call is product when its checkout's GitHub origin is in the product list and it ran off that origin's default branch (a worktree's own branch read as `cos cost` reads it); everything else, every repository's default branch and agent tooling included, is overhead.
The list is `${XDG_CONFIG_HOME:-~/.config}/cos/improve.json`, `{"product": ["<owner>/<repo>", ...], "tickets": ["<prefix>", ...]}`, default `Corgea/doghouse` and `Corgea/test-doghouse` and ticket prefix `COR`.
`cos improve metrics [--weeks <n>]` writes `metrics/<ISO week>.json` for the last n complete weeks (UTC, default 4): transcript coverage (`full`, `partial`, `none`, or `incomplete` when a transcript could not be read;
from the earliest call or transcript file kept, but no earlier than Claude Code's `cleanupPeriodDays`, default 30),
product and overhead turns,
accepted suggestions,
merged product changes and PRs,
product turns per change for the week and the 4 weeks to it (null unless transcripts cover all 4),
and the guardrails: product PRs reverted or hot-fixed within 14 days,
change-request rounds per merged product PR (distinct commits a review requested changes on),
and token units on product and overhead calls.
A change is one merged task: PRs join when they share a ticket key (a Linear issue link, or a key with a configured prefix leading the title or branch) or by a companion link, one PR's body naming exactly one PR in another repository that no other PR names (a revert links nothing);
a shared prerequisite joins nothing, and `ambiguous_links` counts such PRs.
A change lands in the week its last PR merged; a revert joins nothing.
Each week a run reads, the earlier weeks of a rolling total included, is saved in `metrics/measured.json`, so a rerun that sees less of a week than an earlier run measured whole keeps the earlier transcript measures and refreshes the GitHub ones.
Known limits: a hot-fix is a PR with hotfix in its title or branch that names the PR; turns typed to a chief on a default branch count as overhead even when they drive product work; a human message whose record also carries a WAKE or cos notice is lost with it.
More known limits, from the self-review: a brief edited or deleted after launch no longer marks its kickoff, and `cos start --recover`'s resume text is counted;
two tasks whose PRs link the same Linear issue join, and a companion link is judged within the PRs the search found, so `--weeks` can change it;
a closed worktree's turns are shown the main checkout's rules, and every batch sees the CLAUDE.md of every Claude home;
a subagent transcript is read only when its parent changed since the cutoff;
change-request rounds read a PR's first 100 such reviews.
`cos improve mine [--days <n>] [--max-budget-usd <usd>] [--batch <n>]` labels each typed turn of the last n days (default 14) not yet in `turns.jsonl`,
and each ledger lesson not yet in `lessons.jsonl`,
with one `claude -p` on Sonnet per batch of one repository's turns,
with no tools,
MCP servers,
user settings or hooks,
or saved session: a type (new-task, question, approval, correction, other),
and for a correction what the agent did,
what you wanted,
the rule broken (file:line in the CLAUDE.md and AGENTS.md shown to it, else none),
a theme and a draft replay case.
A repository's rule file counts only when it resolves inside the repository, and each checkout, a worktree included, gets its own batches and rules.
Only complete labels are kept, the rule `none` or a file:line within the rules shown; the rest are tried again next run.
It stops before a batch once less than a cent of the cap (default $5) is left, and after a call whose cost Claude did not report; a run over the cap or with such a call exits 1.
One run at a time: a second exits 1 before it spends anything.
It prints counts by type and theme (a theme the model proposed outside the list counted, not printed) and its cost; a rerun labels only new turns.
`cos improve sample [--seed <n>]` writes `sample-<date>.jsonl`,
50 turns the miner flagged as corrections and 50 it did not,
shuffled and showing only each turn's id,
the agent's last reply,
its text and an empty `label` for you to set,
with the miner's answers in `sample-<date>.key.jsonl` beside it;
it refuses with fewer than 50 of either and never writes over a sample or key that exists;
`cos improve score <file>` prints precision and recall on corrections, recall weighted by each stratum's size, and the gate: provisional until 50 rows of each stratum and every sampled row carry a label, then pass when both unrounded estimates reach 80%.
`cos serve` does not run it yet.

## Canary

`cos serve` on the orchestrator runs the installed `cos check` contract, `make test` as a lead's check runs it, on the cos repo's main every 15 minutes, once per installed cos version and main SHA, so a release or a main that breaks a lead's check shows before a lead hits it.
It keeps its own clone of `$COS_SRC` (default `~/Code/cos`, which it never writes in) in `<state root>/.canary/repo`,
fetches `main` from that repo's `origin`,
checks it out detached and clean (`git clean -ffdx`),
makes a fresh ledger in `.canary/ledger` with one task,
`canary` (`check=make test`, its worktree the clone),
and runs the installed `cos check canary`,
all within an hour.
`.canary/result.json` records `{version, sha, exit, log, at}`, and `.canary/logs/<version>-<sha7>.log` holds what `cos check` printed and the check's own log; a setup step that fails is recorded the same way with its output, and a failed fetch records no result.
A clone or fetch that fails writes its line to `.canary/unfetched` unless that file exists, so its mtime is the first failure, and a fetch removes it; `cos doctor` reports it once it is an hour old.
Each command a pass runs, `cos check` included, runs in its own process group, whose id and the pass's end are in `.canary/running` while it runs;
a `cos serve` restart mid-pass leaves the group running and the file behind, and each pass after skips, with one line, while that group lives, until a pass past that end kills the group and runs.
A version and SHA the record holds runs no more, passed or failed; delete `result.json` to run it again.
`cos doctor` on the orchestrator prints the last pass for the installed version, a failure as a problem naming its log, which `--alert` pops up once.
`cos machine --write --auto-canary off`, or `COS_AUTO_CANARY=0` in `cos serve`'s environment, stops it.

## Files

| File | Purpose |
|---|---|
| `cos/cli.py` | The `cos` command; `pr`, `watch`, `unwatch`, `ack`, `prompt`, `doctor`, `install-launchd`, `durable`, `update` |
| `cos/serve.py` | `cos serve`: the endpoint, the host, the doctor, distill and the canary as threads of the one process launchd keeps alive |
| `cos/canary.py` | The canary `cos serve` runs on the orchestrator: the installed `cos check` on the cos repo's main, and the record `cos doctor` reads |
| `cos/durable/` | The Restate endpoint `cos durable serve` runs, the package's one non-stdlib code: `objects.py` holds the `PR` (key: the canonical PR URL; its subscribe, wake order, report, failover, session, ack and end handlers), `Branch` (`o/r branch`) and `Poller` (GitHub owner) objects; `poller.py` the poll loop, `Branch.promote` and `Branch.get`; `owner.py` the `Owner` object, keyed by the session it reaches (its conversation), a lead's included: it takes `PR`'s wake offers, reports each delivery, sends its PRs' end notices, closes its lead task after one (`Owner.reap`), re-requests and ready pop-ups, and answers its session's Stop hook (`Owner.stop`); `app.py` holds the `Cos` service, serves them all and registers the deployment |
| `cos/bin/` | The tools, Bash scripts and two Python ones (`distill.py`, `revive.py`, for the system `python3`), run from the installed package; `actions.py` is what leads did after each wake, which distill imports; `prstate.py` is the PR state function and board renderer; `effects.py` holds the subprocess, git, ledger, Rex and Reason helpers and the WAKE packet's fallback; `board.py` is `cos board` and the read side's readers of Restate's `PR`, `Branch` and `Owner` state, which `cos queue` and `cos watches` share; `claim.py` is `cos claim-hook`, which sends each push to `Branch.subscribe` and asks `Owner.stop` at a stop; `terms.py` is `cos terms`, the one renderer of a chief's and a lead's terms, which `cos chief` imports and `cos start` runs; `cost.py` is `cos cost`; `audit.py` is `cos audit`, which reads transcripts with `actions.py`; `improve.py` is `cos improve`, which imports it; `ingress.py` is the stdlib client for restate-server's ingress (`COS_RESTATE_INGRESS`) and admin API (`COS_RESTATE_ADMIN`) |
| `cos/ledger/` | ledger: the `ledger` command and `cos ledger` (`cli.py`), the event fold (`model.py`) and the locked log (`store.py`) |
| `cos/agents/` | Prompts: `cos.md` (the chief), `lead.md` (each lead's terms, appended to its system prompt), `distill.md`, `teammate.md` (the contract every teammate's role follows), `teammate-profile.md` (the role `cos teammate new` writes), `teammate-tidy.md` (the prompt of `cos teammate tidy`) |
| `cos/teammate.py` | `cos teammate` and `cos teammates`: the answer loop behind a teammate's mailbox |
| `cos/launchd/` | The `com.0xjgv.cos` and `com.0xjgv.restate-server` launchd job templates |
| `docs/one-poller.md` | Design of the one poller on Restate: the `Ledger` and `Owner` objects that replaced the heartbeat |
| `docs/heartbeat-daemon.md` | Design of the retired heartbeat that outlived chiefs |
| `tests/` | Bash tests per tool, `test_cli.py` for the command, `test_ledger.py` for ledger, and `test_durable.py`, `test_durable_pr.py`, `test_durable_poller.py` and `test_durable_cutover.py` for the Restate objects through `durable_harness.py` (a real restate-server and `cos durable serve` on free ports); a `tests/<stem>.md` beside a test says what it covers |
| `scripts/package.sh`, `install.sh` | The release: wheel, installer and checksums; `cos/install.sh` links the installer into the wheel for `cos update` |
| `scripts/release.sh`, `.github/workflows/release.yml` | Tag and publish |
| `changes/`, `scripts/changelog.sh` | Each PR's changelog entry as its own file, which `sh scripts/changelog.sh X.Y.Z` folds into `CHANGELOG.md` at release; `scripts/release.sh` refuses while one is left |
| `scripts/reflow.py` | Puts each sentence of a Markdown file on its own line; `make test` runs its `--check` on `README.md`, `AGENTS.md`, `tests/*.md` and `changes/*.md` |
