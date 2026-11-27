# cos

The chief of staff's tools, as one installed package with two commands, `cos`
and `ledger`. A chief (`cos chief`,
also used by `ses cos` in `~/.utils`) drives leads, each a Claude session in its own worktree with one
PR, and keeps their state in a [ledger](#ledger) under
`${XDG_STATE_HOME:-~/.local/state}/cos/<session name>`. Moved out of `~/.utils`
at 5cda6bf so chiefs and leads run a versioned, checksummed release instead of
a live dotfiles checkout, like `s1r`.

## Install

cos is a private repo, so anonymous downloads fail. With [uv](https://docs.astral.sh/uv/)
and a `gh` logged in to an account that can read 0xjgv/cos, install the latest release:

```sh
gh release download -R 0xjgv/cos -p install.sh -O - | sh
```

When that account is not `gh`'s active one, the download fails with
`release not found`. Export its token first, so both the one-liner and the
installer's own downloads use it (`cos update` needs it too):

```sh
export GH_TOKEN=$(gh auth token -u 0xjgv)
gh release download -R 0xjgv/cos -p install.sh -O - | sh
```

The installer fetches `checksums.txt` and `cos-<version>-py3-none-any.whl` with
anonymous `curl`, then with `gh release download`, checks the wheel's SHA-256, keeps
it under `~/.local/share/cos/releases` (`COS_HOME`) and installs it with
`uv tool install` into `uv tool dir --bin` (`COS_BIN_DIR`), usually `~/.local/bin`.
uv fetches a Python 3.11 or later when none is installed, and the wheel's one
dependency, `restate-sdk[serve]`, from PyPI, so an install needs the network.
The durable jobs run restate-server, which comes from Homebrew:

```sh
brew install restatedev/tap/restate-server
```

Pin a release with `COS_VERSION`:

```sh
gh release download -R 0xjgv/cos -p install.sh -O - | COS_VERSION=v0.4.0 sh
```

Once installed, `cos update` runs the installer bundled with the installed version
for the latest release, and `cos update vX.Y.Z` installs that release. Either does
nothing when that version is already installed. Every install then runs
`cos install-launchd --refresh`: it stops this install's heartbeat loops and
retired commands (such as an old `cos teammate serve`), removes launchd jobs that
run this cos but that it no longer ships, and reloads only the jobs this cos
already has, with their own `PATH`, `REX_SERVER` and restate-server state dir. A job loaded with the same
file keeps running, and a job disabled in launchd stays off; the durable job is
restarted (`launchctl kickstart -k`) even then, so it serves the new code. A refresh
installs no job this cos did not have: after the first update that ships the
restate-server and durable jobs, the teammate host job or the doctor job, run `cos install-launchd` once. An install into other
directories (`COS_BIN_DIR`, `UV_TOOL_DIR`, `COS_HOME`) needs the same variables on
`cos update`. To uninstall, run
`uv tool uninstall cos`; `rm -rf ~/.local/share/cos` drops the kept wheels.
Releases are not signed: the checksums come from the same release as the wheel.

Build and install from this checkout:

```sh
make test      # every test
make package   # dist/: cos-<version>-py3-none-any.whl, install.sh, checksums.txt
make install   # installs dist/ with `uv tool install --force` into `uv tool dir --bin`
cos doctor     # check the machine
```

One install gives two commands from one wheel, `cos` and `ledger`, at one
version. It also uninstalls a standalone `ledger` uv tool if one is left: that
tool's record still claims the `ledger` command, so uninstalling it later would
delete cos's `ledger`. It links the `teammates` skill it ships into
`${CLAUDE_CONFIG_DIR:-~/.claude}/skills/teammates`, and into `$COS_LEAD_CONFIG`'s
when that is set, so Claude Code sessions and leads can load it, an up-to-date
rerun included. It renews a link into a cos install or a dangling one, leaves
your own directory or link there alone, and only warns when it cannot link.

`make install` honours `UV_TOOL_DIR`, `UV_TOOL_BIN_DIR`, `COS_HOME` and
`CLAUDE_CONFIG_DIR`, so a trial install can go to a throwaway directory. It points the installer's
`COS_DOWNLOAD_BASE` (the release base URL, or a directory holding the assets) at
`dist/`, and a directory is always installed, since a rebuilt wheel may keep its
version. The wheel's version is the latest `v*` tag reachable from HEAD (`make release`
tags the next one; there is no version commit): `cos start` records it on every task.

## Commands

| Command | What it does |
|---|---|
| `cos chief [<claude args>]` | Launches one interactive chief per ledger. On a conflict, prints the current owner's Rex location |
| `cos chief-address` | The live chief's Reason address. The chief's SessionStart hook records its Claude session in `$LEDGER_DIR/chief-address.json` (`cos start` records its address too); Reason resolves that session to its current address, which moves when the chief restarts. The record carries the chief's `chief.lock` lease token, so a record from an ended chief never resolves. Exits 1 with the reason when no chief is live or the lookup fails; the dead address is reported, never printed as live. Leads resolve the chief through it at send time |
| `cos heartbeat [--once] [<handled-line>]` | Watches the ledger board and wakes the chief only when it needs it |
| `cos heartbeat --once --all` | Checks ledgers with open tasks, inbox items, or PRs the directory still tracks. It batches GitHub reads by repo owner and holds a lease while updating each ledger. launchd runs it every 5½ minutes |
| `cos pace <6m..60m> [--for <dur>]` \| `cos pace off` | Slows this ledger (`$LEDGER_DIR`) under `cos heartbeat --once --all`: a full cycle at most every 6 to 60 minutes for up to 12h (8h by default), at once on a ledger event or due reminder; never a stop. See Pace below |
| `cos watch <PR url> [--take]` | From a plain agent session (no chief): subscribes this session (conversation, Reason address, cwd) in Restate's `PR` object for the PR (`PR.subscribe`, keyed `watch:<url>:<conv>:<take>:<id>`, a fresh id per run); `cos durable serve` wakes it when the PR needs work, after any session already subscribed. `--take` puts this session first and makes it the owner. Refused for a session that declined the PR, until `--take`. Exits 1 with the reason when restate-server fails |
| `cos unwatch <PR url>` | Declines the PR for this session (`PR.decline`, keyed `decline:<url>:<conv>:<id>`): its later pushes and watches stay declined until `cos watch --take`. Outside an agent session it declines every subscriber, those still on the PR's pushed branch too (one `gh` read finds the branch). Exits 1 with the reason when restate-server or that read fails (see Who gets a WAKE) |
| `cos claim-hook` | A Claude Code `PostToolUse` hook on `Bash`: subscribes the session that pushed a branch to that branch (`Branch.subscribe`), so its PR wakes that session first. As a `SessionEnd` and a `SessionStart` (`resume`) hook it takes the session off its PRs while it is closed (`PR.session`). See Who gets a WAKE |
| `cos board [--live]` | The board from Restate's last reads (`cos/bin/board.py`): each PR as its `PR` object last read it and each lead's pane as its `Lead` last read it, in one admin SQL query, no GitHub or Rex call and no write; `--live` reads the open tasks' PRs from GitHub and the panes from Rex instead, and writes nothing. Exits 1 when the ledger read fails, when Restate does not answer (one line; `--live` still prints the board without the wake marks), or, with `--live`, when Rex fails |
| `cos board --all [--live]` | Every chief's board on this machine: one section per ledger beside `$LEDGER_DIR` (else under `~/.local/state/cos`), from the same one admin query, no GitHub call and no write; `--live` reads GitHub and Rex for each ledger |
| `cos directory [target] [--all] [--archive] [--json]` | Finds task and PR owners, assignment history, and the ledger's chief. Reads local records and resolves addresses through Reason. Also lists the subscribers of Restate's `PR` objects for the matched PRs (all of them with no target), the owner marked; an admin API that does not answer shows as an `unreachable` error and leaves the exit status alone |
| `cos queue [--json]` | Everything that needs you across every ledger `cos board --all` walks, one ranked line each: leads waiting on a prompt first, then asks for `human` (and decision alerts no other item covers: `pr-ready`, `human-wait`, `waiting`) oldest first, then PRs ready to merge (once `cos evidence` passed at the head; a `cos watch` PR while its Restate `PR` object reads it approved or needing no review, green and mergeable at a head not yet decided, and a `cos watch` subscriber has not declined it, as `watch:ready:<o/r#n>`; a PR only pushed is not listed), then stalled PRs. Each line: rank, id (`<ledger>:<kind>:<task or #n>`), age, task, PR, the ask; under a ready PR, the evidence's review places and unproven risks. Reads the ledgers, Rex and, in one query, restate-server's admin SQL API (`COS_RESTATE_ADMIN`): each task's PR as its `PR` object last read it, its `Lead`'s last `cos evidence` run, and the `cos watch` PRs; when it does not answer, the ready, stalled and `cos watch` items are left out and it exits 1: no `gh` call, no write. The `solo` ledger is not read |
| `cos decide <id> approve\|reject\|note [--reason <text>]` | Records your decision on a queue item as a `decision` event in its ledger (`ledger decide`: item, verdict, reason, PR head sha, time, `by: human`), then acts: an ask or alert is answered with the verdict and reason; a ready PR's approve merges it first, as the repo owner's gh account with the repo's default merge method and only at the head the item shows (`--match-head-commit`; a failed merge records nothing); a stalled PR's approve prints the PR to merge on GitHub; a ready or stalled PR's reject sends the reason to the task's lead as the heartbeat delivers (live session, else its resume text; a lead it cannot reach gets an inbox item and `cos decide` exits 1 so you tell it); one approve or reject per item and PR head (`ledger decide` refuses a second under its lock), and either drops the PR from the queue until its head moves; a waiting prompt is recorded only and its pane printed (it never answers a prompt); `note` records only. A `watch:ready:` item writes no ledger: its approve merges the same way, then every verdict goes to the PR object's `PR.decide` (keyed `decide:<url>:<sha>:<verdict>`, a note's key ending in its reason's digest), which records it once per head (one approve or reject, each distinct note; a repeat changes nothing) and sends a reject's reason to the owner, else the next active subscriber (at the address Reason resolves, else the one stored); with none reached it exits 1 so you tell it. `reject` and `note` need `--reason`. An id not in the queue now is refused and nothing is written. Only the human decides: it refuses inside an agent (`LEDGER_AS`, `COS_CHIEF_TOKEN`, `CLAUDECODE` or `CODEX_THREAD_ID` set) |
| `cos queue --serve [--port N]` | The same queue as a page on 127.0.0.1 for batch review (`j`/`k` move, `a` approve, which asks before it merges a ready PR, `r` reject, `n` note, `1`-`9` an ask's option, a reason box; light and dark, phone width), each item with its PR's status and diff summary; `v` switches to a board of every open task across ledgers: needs you, lead working, waiting, done (24h), calling the same code as `cos decide`. Every request needs the random token printed in its URL and a local `Host`; a decision also needs a local `Origin` and a JSON body, else 403. A decision carries the head sha the page showed, and is refused (409, nothing recorded) when the item's head has moved since. `scripts/queue-demo.sh` builds a throwaway state root with one item of each kind to try it |
| `cos watches [--json]` | Every watched PR, one line each, and why: a ledger task, or a subscriber in Restate's `PR` object, or its `Branch` object before the PR opens (`restate:<how it subscribed>`, from `cos watch` or a push, read from the admin SQL API at `COS_RESTATE_ADMIN`; it marks the owner, shows each subscriber's subscription status and session liveness, and the pending wake, and links the object's invocation timeline in the Restate UI; an admin API that does not answer leaves those rows out, sets the JSON `restate` field to `unreachable: <reason>` and exits 1, as any failed read does). Each watcher's session: conversation, Reason address, live, gone or unknown (from `rex-agents status --all` for a lead's pane and `reason-network who` as the conversation, the heartbeat's reads; a failed read is unknown, never an error), worktree; the PR's checks, review, mergeable, flags and threads from its `PR` object's last read (none before the first read); a PR's subscribers are not woken, nor flagged, while a lead is bound to it (`PR.leads`); the last push; the last WAKE and its outcome; open alerts. A row is flagged when a session woken for an open PR is gone or unknown, or is a lead whose pane is live with no Reason session. A PR Restate holds ended is left out. No `gh` call, no write. Claim files, the heartbeat's old `watch:` marks and its old `.sessions/pr-state.json` and `.sessions/wakes.jsonl` are not read |
| `cos watches --serve [--port N]` | The same rows as a read-only page on 127.0.0.1, flagged rows first, with a feed of events newest first (wakes and outcomes from every `wakes.jsonl`, the heartbeat's inbox items such as `no-worker:` and `waiting:` alerts), filtered by PR, with each Restate PR's timeline linked; it refreshes every `COS_HEARTBEAT_INTERVAL` (330 s) and on its button. Every request needs the random token printed in its URL and a local `Host`, else 403; it takes no POST |
| `cos pr <lead\|number\|PR url>` | One PR's live state from one GraphQL call: head, mergeable, checks, review, open threads, ledger fields, flags and the last wake. Read-only |
| `cos start <lead> …` | Starts a lead: task, worktree, terms and launch in one rerunnable step, the lead a pane beside the chief's (see Lead panes), refused before any change while `COS_QUEUE_MAX` PRs (5) wait on you across every ledger (`cos queue`'s ready and stalled items; it names them and prints the rerun line, and an unreadable queue only warns), the terms as the lead's appended system prompt (`x.terms.md` beside brief `x.md`, or the end of the brief when rex-agents lacks `--append-system-prompt-file`); `--recover` relaunches a lead whose conversation is lost, after rerunning `wt-impl <branch>` from the root to refresh its worktree's include files (a failure only warns); `--code-mode` pilots Claude Code's Code Mode on one lead (`mode=codemode` on the task, kept by `--recover`, split out by `cos retro`; `--recover --code-mode` is refused); `--profile <name>` gives the lead a profile (see `cos profiles`): its terms added after the lead terms, its harness, and its skills, plugins and memory as Claude Code settings passed with `rex-agents launch --settings` (`profile=<name>` and `harness=<spec>` on the task, kept by `--recover`, split out by `cos retro`). The profile and its required plugins must be available. A Codex profile with inline files requires Rex support for `--append-system-prompt-file`. `--harness <harness:model[:effort]>` overrides the model and effort for one launch, with or without a profile. With an older rex-agents that lacks `--settings`, the lead keeps its own memory, skills and plugins, and cos start says so. A failed step says `start failed: <step>: <error>` on the task (`recover failed:` under `--recover`). `--recover` writes the brief `<brief>.recover-<n>.md` and says `recovered: <that brief>` on the task once launched; a rerun before that line rewrites the same brief. A terms file beside the brief that lacks the lead terms is refused, `--recover` included. The lead's PATH starts with `cos/shims`. Its `git` refuses a direct `git stash` (the stash is shared by every worktree of a repo); it does not see git found by absolute path, git aliases, hooks, `--autostash`, or a lead resumed from a record made before this shim. Its `gh` runs as the account that owns the `-R`/`--repo` or `GH_REPO` repo, else the worktree's `origin`; it runs plain `gh` for `gh auth`, under a set `GH_TOKEN` or `GITHUB_TOKEN`, or with no repo to read |
| `cos close <task>` | Closes a lead whose PR merged or closed, and sets its task `done` for a merge or `dropped` for a close. A worktree already gone is skipped, so a close that failed after removing it can run again. Refuses when the owner has more than one live worker named for the lead |
| `cos revive [--all] [--dry-run]` | Reopens the leads a Rex kill or restart halted, in `$LEDGER_DIR` or every ledger: closes each husk pane (Rex restores a pane with its label but a fresh shell, which reads as live), resumes each gone lead as its task's owner (past the heartbeat's `vanished:` hold), names a lost conversation's `cos start --recover` line, and prints `cos chief --resume <id>` for each ledger with no live chief. `--all` skips the `solo` ledger. Exits 1 when any action failed |
| `cos evidence <task>` | Checks a lead's evidence file against its PR head |
| `cos retro` | One JSON line per closed task, for `cos distill` |
| `cos distill` | Weekend run that turns retros into draft PRs |
| `cos profile <name>` | Opens an interactive Claude Code or Codex session in the current directory using the named profile. Run `cos profile poteto` for Claude Code or `cos profile poteto-sol` for GPT-6.2 Sol at high effort. |
| `cos profiles [--json]` | Lists user and packaged profiles by name, with their purpose and harness. A profile is a directory holding `PROFILE.md`, in `${XDG_CONFIG_HOME:-~/.config}/cos/profiles/<name>/` (tagged `(user)`, and it wins a name clash) or packaged in `cos/agents/profiles/<name>/`. `PROFILE.md` holds `key: value` frontmatter and terms shared by both launch commands. Put lead-only terms in `LEAD.md` beside it. cos fills in `PLUGIN` in both files and `CHIEF` when starting a lead. Fields: `description`, `use_when`, `avoid_when`; `harness` (`claude:<fable\|opus\|sonnet\|haiku\|claude-*>[:<effort>]` or `codex:<gpt-*>[:<effort>]`, effort low to max, default `claude:opus:medium`); `skills` (comma-separated; every other skill in the lead's `skills/` and the worktree's `.claude/skills/` is turned off, except `agent-browser` and `teammates`; absent keeps them all); `plugins` (comma-separated; every other installed plugin is turned off, `PLUGIN` is the first one's install path; absent keeps the user's); `memory` (absolute path or `./` path relative to a user profile's directory, such as `./memory`. Default `${COS_STATE:-~/.local/state/cos}/profiles/<name>/memory`. Both launch commands use the same directory); `permission_mode` (a `claude --permission-mode` value, such as `bypassPermissions`, that only `cos profile` passes; a lead always runs `bypassPermissions`; absent keeps Claude Code's default); `inline` (comma-separated files, absolute or under `PLUGIN/`, whose text both launch commands append after the terms, so it rides the system prompt and outlasts a context summary; a missing file refuses the launch). A Codex harness uses native settings for skills, plugins, memory, and permissions. Its optional `codex_plugin: <plugin>@<marketplace>` field requires that plugin to be installed and enabled and supplies the `PLUGIN` path for the terms and `inline`. `poteto` works in poteto-mode from the pstack plugin (`claude plugin marketplace add cursor/plugins`, then `claude plugin install pstack@cursor-plugins`), and `cos profile poteto` opens it with `permission_mode: bypassPermissions`. `poteto-sol` uses the installed and enabled `pstack@pstack-claude` plugin, inlines its Codex adapter after the skill, and delegates to Sol at medium effort, or high for the hardest work. `tester` proves behavior with tests seen to fail and evidence matched to each claim, and needs the wio plugin (`wio@wio`) installed; `humanlayer` runs the `rpi` or `shipwright` flow inside the lead's worktree, asking the chief at each gate, and needs those skills and their subskills in the lead's `skills/` |
| `cos teammate new <name> --description <text> [--harness <spec>] [--global]` | Writes `teammates/<name>/PROFILE.md` in the repo's main checkout (outside a repo, in the current dir) from the packaged template (`cos/agents/teammate-profile.md`), and nothing else; with `--global`, `${XDG_CONFIG_HOME:-~/.config}/cos/teammates/<name>/PROFILE.md` instead. Refuses, writing nothing, a bad or taken name, a description that is empty, multi-line or does not read back as given, and a harness that is not claude. See [Teammates](#teammates) |
| `cos teammate ask <name> [--thread <id>] <question>` | Answers one question now, in your shell: a `claude -p` as the nearest `teammates/<name>/PROFILE.md` at or above this repo (or dir), else the global one, prints its answer, then `thread: <id>`. `--thread <id>` continues that conversation within a day of its last answer; an unknown or older id answers fresh with a note on stderr. A question that starts `lesson:` is logged against the thread and never run. A failed run prints one line and exits 1. See [Teammates](#teammates) |
| `cos teammate host` | Answers the questions other Reason Network machines send to this machine's `teammates` session, one at a time, as the teammates whose `PROFILE.md` names this machine (`machine:`), and replies to each sender. `cos install-launchd` keeps it running. See [Teammates](#teammates) |
| `cos teammate tidy <name>` | From any directory, for a teammate that has answered on this machine: one run as the teammate (as an answer runs, under `run.lock`) with `cos/agents/teammate-tidy.md` and the lessons logged since the last tidy, to check each and tidy `memory/`. Prints its summary. With no pending lesson and `memory/MEMORY.md` at 200 lines or fewer it prints `nothing to tidy` and runs nothing. Only a good run moves its cursor (`tidy.json`). See [Teammates](#teammates) |
| `cos teammates [--json] [--all]` | Each teammate `cos teammate ask` reaches from this directory (see [Teammates](#teammates)), nearest first, then the global ones: name, description, scope (`global` or its dir). `--all` lists every teammate that has answered on this machine. Exits 1 when a record or its profile cannot be read |
| `cos teammates --report [--since <time>]` | One JSON line per teammate that has answered on this machine, from its `requests.jsonl` at or after `--since` (all without it): `requests`, `answered`, `errors`, `senders`, `cost_usd` (tidy runs included), `cost_per_answer`, `median_s`, `memory_lines`, `index_lines`, `versions` (per `role`: requests, errors, lessons) and `lessons` (each with the `role` of the answer it corrects). `cos distill` reads it. Exits 1 when a record cannot be read |
| `cos prompt <cos\|lead\|distill> [--chief ADDR]` | Prints a packaged prompt; `--chief` fills in `CHIEF` |
| `cos doctor` | Read-only check: cos and s1r versions, heartbeats per ledger, gh accounts, the heartbeat, restate-server, durable and doctor launchd jobs loaded, `restate-server` on PATH and its admin API answering, the registered `cos durable serve` answering its `/health`, each ledger with open tasks ticking (its `Ledger` tick due less than 3 ticks ago), no Restate invocation `paused` or `backing-off` (each one a problem line with its target, attempts, last failure and the `restate inv resume` and `kill` lines: it holds its object's key, so later calls to that PR or branch wait behind it), `rex`, `reason-network`, that `cos` and `ledger` on PATH are this install's. Exits 1 on a problem; warns about a heartbeat or process started by an old install's command, and about an old command still on PATH. `cos doctor --alert`, the doctor job's run, checks the Restate items alone (paused invocations, not backing-off ones) and pops you up once per problem (`reason-network send --notify`), again only after it cleared and came back; `.doctor-alerted.json` in the state root is all it writes |
| `cos install-launchd` | Installs the launchd jobs: `cos heartbeat --once --all` at login and every 5½ minutes (with the installing shell's `PATH` and `REX_SERVER`), the weekend `cos distill`, and two kept running from login: `restate-server` (the binary on PATH; state in `<state root>/.restate`, RocksDB capped at 256 MiB, ingress `127.0.0.1:18080`, admin `:19070`, node `:15122`) and `cos durable serve` (`127.0.0.1:19080`, with the heartbeat's `PATH`), `cos teammate host` (kept running from login, with the heartbeat's `PATH`; see [Teammates](#teammates)); and `cos doctor --alert` at login and every 15 minutes, the one job that watches Restate from outside it. First stops this install's heartbeat loops and retired commands and removes its retired jobs; leaves a loaded job with the same file running and a disabled one off. Without `restate-server` on PATH it skips that job and exits 1 |
| `cos durable serve [--port N]` | The Restate endpoint (`cos/durable/`) on 127.0.0.1 (port 19080): the `PR`, `Branch`, `Poller`, `Ledger` and `Lead` objects that route PR wakes. On start it registers itself with restate-server's admin API (retried for 60 s, else exit 1), sends `Poller.start` to each owner it knows and `Ledger.start` to each ledger directory under the state root (`cos chief` and `cos start` send `Ledger.start` too; a failed send is one stderr line). Each `Ledger` (key: the ledger directory's name) ticks every `COS_LEDGER_S` seconds (330) on a durable timer that schedules its next tick first: it reads `ledger board --all` and binds each open task's PR to its lead (`PR.bind`, so the poller reads it), unbinds it when the task ends, is dropped or moves to another PR (`PR.unbind`), confirms or unbinds a binding a lead's push made (`cos claim-hook` adds a lead's `LEDGER_DIR` and `LEDGER_AS` to its push, so its PR binds when its branch is promoted), and hands every PR the ledger ever recorded to its owner's `Poller` as a lifecycle key, read for its state alone until it merges and kept in the PR's `last`. Each tick also hands each open task's row to its `Lead` (key `<ledger>/<task>`, `Lead.check`) and retires the `Lead` of a task that left the board; it prunes the ledger's `wakes.jsonl` (90 days, 20,000 lines), which only `Ledger.log` writes. `Ledger.stop` cancels the scheduled tick. While a lead is bound to a PR (`leads` in its state), no subscriber gets its WAKE, failover, ready pop-up, re-request or end notice; `PR.observe` keeps each read in `last` and sends it to the lead's `Lead`, which acts on it once it holds the task row, as the heartbeat does for that lead: the WAKE (settled as below) with its `wakes.jsonl` lines, CI rounds, re-requests, the evidence gate and ready notice, the lessons ask, the stalled notice, `unresolved:` after `COS_WAKE_STALE_MIN`, and the end of its PR (the lead told, the root fast-forwarded, the `ended:` item, `cos close`). Its alerts go to `Ledger.report`, kept for the tick that will deliver them. A PR that ends while a lead is bound tells no subscriber, then or after the unbind, and its prune waits for the last lead's unbind. `PR.observe` holds a new wake key until a later read finds it again with no checks pending, so one burst of activity split across two reads sends one WAKE naming all of it and a failed check waits for the checks still running; a conflict alone goes at once, and a held wake goes `COS_SETTLE_MAX_MIN` minutes (10) after the hold began, however often its key changed, so a hung check or a stream of comments cannot hold it. It sends each WAKE to one subscriber (the PR's owner, else the first active one), names the next one in the packet, and fails over to it when the owner does not ack within `COS_ACK_MIN` minutes (15; `COS_ACK_S` seconds overrides it), its session ends or its send fails; a merged or closed PR gets one end notice per non-declined subscriber. It re-requests a reviewer as the heartbeat does (see Re-request). Each owner's `Poller` reads its subscribed PRs and pushed branches from GitHub every `COS_POLL_S` seconds (330), or every `COS_POLL_HOT_S` (60) while it holds a pushed branch with no PR yet, one of its PRs has checks running or a head committed in the last 30 minutes, or a PR holds a wake for its confirming read (`PR.observe` sends `Poller.hurry`), batched as the heartbeat reads, on a durable timer that a failed read never stops; it hands each PR's state to `PR.observe` and moves a branch's subscribers onto the PR at their newest push, else its open PR, never an older merged one; a PR that merged or closed before a read saw it open is matched at that push when the poller already reads it. The branch then keeps that PR's URL and also sends each later push straight to `PR.subscribe`, so the owner's push acks its wake with no poll in between; the push still waits on the branch for the poller to match to the PR at its sha, so a branch reused after a merge no read has seen yet finds its new PR. A branch is dropped 7 days after its last push. launchd runs it |
| `cos durable register [--port N]` | Registers the endpoint with restate-server's admin API (`COS_RESTATE_ADMIN`, default `http://127.0.0.1:19070`), as `serve` does on start. Exits 1 when the server refuses or does not answer |
| `cos durable ui` | Opens the Restate UI (the admin API's URL) in the browser and prints the URL. Exits 1 when the admin API does not answer, opening nothing |
| `cos durable status` | Whether restate-server's admin API answers, the deployment that serves `PR`, and how many `PR`, `Branch` and `Poller` objects hold state, from the admin SQL API. Exits 1 on a problem |
| `cos ledger <verb> [args]` | Runs [ledger](#ledger): the same code and output as `ledger <verb>` |
| `cos help [<command>\|env]` | The commands grouped by stage of work (set up, run, observe, steer, finish, learn, records), each tagged `[read]` or `[writes]`, and `[LEDGER_DIR]` when it acts on the ledger `$LEDGER_DIR` names. `cos help <command>` prints its usage and hints; `cos help env` the environment cos reads |
| `cos version` | Prints the version and the commit the install was built from, as `0.9.0 (16002b9)`. The commit ends in `-dirty` when the build had uncommitted changes |

Exit Claude or close only its Rex pane to release chief ownership. The
heartbeat belongs to the ledger, not the chief: launchd runs `cos heartbeat
--once --all` every 5½ minutes whether or not a chief is live. Leads and the
heartbeat ring the chief over Reason; it reads `ledger inbox` on each wake and
runs no wait of its own. Lead panes, worktrees and
ledger entries survive. Closing a whole Rex session closes the worker panes
it contains.

### Ownership directory

```sh
cos directory fix-build
cos directory --all https://github.com/owner/repo/pull/42
cos directory --all --archive fix-build --json
cos directory chief --all
```

The target matches an exact task ID, a current or historical lead name, or a
PR URL. Use `chief` to list chiefs. With no target the command lists the
working directory for the selected ledger. `--all` includes sibling ledgers
and keeps matches with the same lead name in distinct sections.

Each PR entry has its own assignment history. The lead's native conversation
and the conversation that assigned it are recorded separately. A lead
without a recorded conversation appears as unknown. A solo watcher (a task in the `solo` ledger,
which `cos watch` wrote before it moved to Restate) owns its own assignment. The ledger's chief can change while the assigning
conversation remains in the history.

The directory shows an address when Reason resolves the recorded conversation.
For a chief, the record must also match the active chief lease. Offline
conversations keep their IDs. An unavailable Reason read shows unknown.

The PR state is its Restate `PR` object's last read (`last`), with its timestamp
and age: every PR a ledger ever recorded is read for its state until it merges,
and a closed one is read again, so a reopen returns the PR and its history to
the working directory. Open and unread PRs stay in the working directory even if
their task ends. `--archive` selects PRs last read closed or merged. When
Restate does not answer, each PR's status is `unavailable`.

The directory also lists each matched PR's subscribers in Restate's `PR` object
(every PR with no target; `--archive` selects ended ones: Restate's `ended`, or a last read of closed or merged), with the subscription's
status and the owner marked, so a push claim's owner is visible; a Branch object
shows only with no target. An admin API that does not answer shows as an
error and leaves the exit status alone.

`--json` prints a `ledgers` array with each ledger's chief, entries, and
read errors, and a `restate` object with the `prs` and any `error`. Local read errors return status 1 with any results available.
The command makes no GitHub calls, sends no messages, and changes no ledger
files.

`cos start` records the launching conversation on the task (`owner=claude-code:<id>`
or `codex:<id>`). rex-agents lets only that conversation resume or close the
lead's worker, so `cos close` and the heartbeat act as it, even after that chief
is gone. A task with no owner field (started before it) is never resumed, woken
or closed by name: `cos close` refuses it and the heartbeat raises `owner:<task>`
until the chief sets it.

**Lead panes.** A lead opens as a pane in the chief's tab, beside the chief's pane: the block `cos chief`
recorded in `$LEDGER_DIR/chief.lock` (its `REX_BLOCK`), while that chief holds the lease. `cos start`,
`cos start --recover`, the heartbeat's resume and `cos revive` place leads through `cos/bin/leadpane.py`,
under the ledger's `leadpane.lock` (waited on for at most a minute), passing that pane to rex-agents as
`--session` and `--block`, so a resume from launchd, outside Rex, lands there too. rex-agents opens the pane:
the chief keeps 2/3 of the width for up to three leads and half from the fourth, and the leads fill balanced
columns of up to three on its right; after each open cos rebalances those columns, so a lead closed earlier
leaves no uneven cell (nothing re-flows on a close itself, and the chief's border never moves). Measured on a
281x71 tab, a lead pane is 94 columns wide for one to three leads and 69 for four to six, where a Claude Code
permission prompt reads whole. rex-agents grids only its caller's own workers in the area right of its
driver, so the chief's tab takes another lead only while it is the chief on the left and, on the right,
workers of the chief's own conversation (the one `chief-address.json` records under the lease's token),
fewer than six of them leads (a worker launched `--with` a lead does not count). Otherwise a launch opens in
its own tab of the chief's session (`--tab`). With no live chief, each lead opens in its own tab of the Rex
session `<ledger>-leads` (`--new-session`; one such session per chief conversation, as rex-agents shares a
session only within one; a ledger name too long for Rex's 64 characters is cut and keeps a digest). A resume
replays its launch's placement and takes neither flag, so a lead that does not fit the chief's tab, such as
an earlier chief's, resumes beside a shell cos opens in a new tab of its conversation's `<ledger>-leads`
session and closes once the resume returns, leaving the lead the tab. A lead launched before this change, or
by cos while no chief was live (`--new-session`) or past six (`--tab`), resumes where rex-agents recorded it:
rex-agents' resume has no placement override. A bare `rex-agents resume` cannot place a lead launched beside
the chief: use `cos start --recover` or `cos revive`.

## Teammates

A teammate is a long-lived expert agent that other agents ask with
`cos teammate ask`, with access they lack (a database, logs, a long memory of
one system). It runs once per question, in the asker's shell: there is no loop
to start, stop or restart after `cos update`. The asker decides whether a
question continues an earlier answer's thread; any other question starts clean,
so only its `memory/` carries over.

- Create: `cos teammate new <name> --description "<what it answers>"` in the
  repo writes `teammates/<name>/PROFILE.md` in its main checkout (outside a
  repo, in the current dir) from
  `cos/agents/teammate-profile.md` (`--harness` defaults to
  `claude:opus:medium`), and nothing else. The folder starts untracked: commit
  it to keep it. A teammate reads its repo (credentials denied), runs
  read-only shell commands there, and writes only `memory/`; anything more
  comes from its `.claude/settings.json`, which is the human's to add.
  `--global` writes `${XDG_CONFIG_HOME:-~/.config}/cos/teammates/<name>/PROFILE.md`
  instead, from any directory: a teammate for every session, with no repo
  added to its runs.
- Reach: `ask` runs the nearest `teammates/<name>` at or above the cwd's repo
  main checkout (outside a repo, the cwd), so a worktree outside the repo
  counts, else the global one. `~/Code/corgea/doghouse` reaches
  `~/Code/corgea` and `~/Code`; `~/Code/cos` does not reach `~/Code/corgea`,
  and `~/Code` does not reach the teammates under it.
- Define: `teammates/<name>/PROFILE.md` in any repo, frontmatter then the
  role. `description` (what it answers) is required; `harness` defaults to
  `claude:opus:medium`. Permissions and MCP servers stay in the files Claude
  Code reads beside it: `.claude/settings.json` and `.mcp.json`. Commit
  `memory/` beside it.
- Ask: `cos teammate ask <name> "<question>"` runs one `claude -p` in the
  teammate's directory, with `--add-dir` the repo that holds `teammates/`, the
  profile's model and effort, `cos/agents/teammate.md` then the role as its
  appended system prompt, its auto-memory in `memory/`, `dontAsk` permissions
  and credential files denied. The teammate's own `.claude/settings.json`
  rides `--settings`, its grants added to those, because Claude Code ignores a
  project's settings in a dir nobody trusted, as a global teammate's is. The run gets the asker's environment without
  its agent session variables (`CLAUDECODE`, `CLAUDE_CODE_SESSION_ID`,
  `LEDGER_AS`, `COS_CHIEF_TOKEN` and the like). It prints the final message,
  then `thread: <id>`, the run's session. `PROFILE.md` is read for each
  question. An answer takes minutes: an agent runs it in the background.
  State is kept per name, so `ask` refuses (one line, nothing run) when this
  machine's log for the name belongs to another profile that still exists;
  when that profile is gone, the teammate moved, and the log follows it.
- Continue: `ask --thread <id>` resumes that session when an answer on it was
  logged less than a day ago; if the resumed run fails, the question is
  answered fresh once. An unknown or older id answers fresh, with one note on
  stderr. The id is a session uuid only `ask` printed: holding it is what lets
  an asker continue.
- Correct: `ask <name> --thread <id> "lesson: <what was wrong> -> <what is
  right>"` logs it (`outcome: lesson`, the text, and `about`, the thread) and
  starts no run.
- Tidy: `cos teammate tidy <name>`, from any directory, runs the teammate once
  with `cos/agents/teammate-tidy.md` and the lessons logged since the last
  tidy, as quoted data: it checks each with its own access before it changes a
  note, drops what it cannot verify, merges and deletes notes, keeps
  `memory/MEMORY.md` an index under 200 lines, and prints a summary. With no
  pending lesson and a short index it prints `nothing to tidy` and runs
  nothing. The cursor (`tidy.json`, the lessons handled) moves only after a
  good run, to the count read before it. A tidy that overlaps another waits
  on `tidy.lock`, then finds those lessons handled.
- Report: `cos teammates --report [--since <time>]` prints one JSON line per
  teammate with its numbers per `role` version and its lessons. `cos distill`
  tidies each teammate, then hands the week's report to its session, which
  reports on it but changes nothing: a role lives in another repo.
- Find: `cos teammates` lists each teammate `ask` reaches from the current
  directory, with its scope and, when it has one, the machine it lives on.
  `--all` lists every one that has answered on this machine.
- Live on one machine: `machine: <name>` in `PROFILE.md` (a Reason Network
  machine name, as `reason-network team` prints it) keeps the teammate there.
  On that machine `ask` answers as above. On any other machine `ask` sends the
  question, its thread and the asker to that machine's `teammates` Reason
  session and prints the reply: the answer and `thread: <id>` on stdout, any
  note on stderr, its exit code. Nothing runs or is logged on the asking
  machine, so the teammate's access (an MCP server's credentials, a VPN) never
  leaves its machine. When Reason cannot say which machine this is, the
  machine is not on the team, the send fails or no reply comes within the
  answer timeout, `ask` refuses with one line and exits 1; it never falls back
  to running the teammate here. `cos teammate host`, which `cos install-launchd`
  keeps running, answers those questions one at a time as each teammate whose
  `PROFILE.md` names this machine and that has answered here (its
  `profile.json`), logged `from` the asker and its Reason address, and replies
  to the sender. A teammate without `machine:` answers wherever it is asked.
- Tell: the skill `cos/skills/teammates/` tells an agent to do that before it
  guesses. The install links it into Claude Code's skills (see [Install](#install));
  for Codex, link the installed copy into `~/.codex/skills/` yourself. A
  profile's `skills` list never turns it off.

State lives in `${COS_STATE:-~/.local/state/cos}/teammates/<name>/`:
`run.lock` (held around each model run, so two never write `memory/` at once),
`profile.json` (the profile it last answered from), `tidy.json` (the lessons
`tidy` has handled), `tidy.lock` (held for a whole tidy) and `requests.jsonl`
(one line per question: `from` (the asker's `LEDGER_AS`, else its cwd),
outcome, turnaround, cost, `role` (the first 12 hex of PROFILE.md's sha256 as
read for that answer), `session` and `thread` (the session it resumed, or
null); a lesson's line holds `lesson` and `about` instead). Teammates run on
Claude Code only for now; a `codex:` harness is refused.

## ledger

A per-repo record of work for a driver agent (chief of staff) and its leads:
tasks, who leads them, their state, messages, and one inbox. It records facts
and never acts: no launching, waking, or verifying agents. It ships with cos:
the same install puts `ledger` on PATH beside `cos`, and `cos ledger <verb>`
runs the same code. cos, its prompts and its leads call it as `ledger <verb>`.
`ledger version` prints the cos version; `ledger update` only says to
reinstall cos.

- Store: append-only `events.jsonl` under `git rev-parse --git-common-dir`/ledger, written under a lock. `LEDGER_DIR=/abs/dir` uses that directory instead, from any cwd; its parent must exist. A chief's ledger is `LEDGER_DIR=${XDG_STATE_HOME:-~/.local/state}/cos/<session name>`.
- Names: `--as <name>` or `LEDGER_AS`; the default is `driver`. Nothing checks them.
- Hook: `ledger _hook session-start` is a SessionStart hook that tells the agent named by `LEDGER_AS` its open tasks and how many inbox items wait for it. It never fails a session.
- States: `todo → active → review → done`, plus `blocked` (from `active` or `review`; it leaves to `active`, `review`, `done` or `dropped`) and `dropped`. `ledger set` refuses other moves; setting the current state again is allowed.
- Inbox: `ask` opens an item for a name (`driver` by default, `human` for you); `answer` closes it, and the answer shows once in the asker's inbox. Ending a task closes its items.

```sh
ledger new login "Fix login" --lead ana             # driver
ledger set login state=active branch=fix-login      # any field; key= clears it
ledger set login --if state=blocked state=active    # only if it holds now (else condition_failed)
ledger say login "root cause: stale cookie"         # message on the task
ledger ask login "Postgres or SQLite?"              # opens item #N; the answer arrives in your inbox
ledger ask - "Merge login?" --to human --option "merge: ship it" --option hold
ledger ask login "CI red on abc123" --key ci:login:abc123  # returns the open item with this key, if any
ledger remind login --in 30m "check the deploy"     # the heartbeat tells the lead once it is due
ledger answer 4 "merge"                             # --as human
ledger inbox [--for human | --all]                  # ends with "head: SEQ"
ledger board [--all]
ledger show login | ledger show 4
ledger stats [--where sha=abc123 ...]               # cycle time, time in state, reworks, blocks, answer waits
ledger recall [text] [--tag decision ...]           # tagged notes by task; default decision, lesson, assumption
ledger decide login reject --id cos-x:ready:login --kind ready --reason "split it" --sha <head> --as human
                                                    # what cos decide writes; --answer N also answers item N
ledger version                                      # the cos version
```

Tag a note that should outlive the task by starting it with `decision:`, `lesson:` or `assumption:`. `recall` reads only tagged notes, so untagged progress messages stay in `show` and out of recall.

`ask --key KEY` makes a retry safe: under the write lock, if an open item has the key, `ask` prints that item (`#4 asked driver (already open, key ...)`) instead of opening a new one and exits 0; `--json` adds `"existing": true` (`false` when it opened one). The open item must have the same task and recipient, else `ask` refuses with `key_conflict`. Once that item is answered or closed, the key opens a new item, so put recurrence in the key (a SHA, a date). Keys are opaque: 1-128 of `A-Z a-z 0-9 . _ : / @ # + = -`, starting with a letter or digit. `show #n` and `--json` include the key.

`remind TASK --in <N>m|<N>h TEXT` is how a lead checks back later without polling or sleeping. It appends a `remind` event (`due` is that long from now, UTC) and `board --json` lists the task's reminders as `reminders: [{n, due, text}]` (`n` is the event's seq; a sent one stays listed until the task ends, the heartbeat's `remind:#n` mark says it went out). Each heartbeat cycle sends every due reminder once to the task's live lead (`cos-heartbeat: reminder #n: <text>`), marking `remind:#n` in `heartbeat-sent.json`; a gone lead's due reminder rides its resume text. A reminder is dropped when its task ends; an ended task takes none. `remind` refuses an unknown task, a `--in` that is not `<N>m` or `<N>h` (N 1 to 99999, at most a year), and empty text. The heartbeat runs every 5½ minutes, so a reminder arrives up to one cycle late.

`decide TASK|- approve|reject|note --id ID --kind KIND` appends one `decision` event (`by: human`, `item`, `item_kind`, `verdict`, `reason`, `sha`; `n` with `--answer N`, which answers that open item under the same lock, so a closed one records nothing). `reject` and `note` need `--reason`. A second approve or reject of the same item at the same non-empty `--sha` is refused with `decided`. It refuses with `not_human` when `LEDGER_AS`, `COS_CHIEF_TOKEN`, `CLAUDECODE` or `CODEX_THREAD_ID` is set: only the human decides. `show` lists decisions in the task's history; they change no state. `cos retro` reads them as each closed task's `decisions[]`.

Add `--json` to any command for machine output. Logs from ledger 0.1 and 0.2 still load: tasks, leads, states, and requests carry over; proofs are dropped.

## Heartbeat

The heartbeat is the one poller of ledger tasks' PRs; `cos durable serve`
reads the PRs sessions subscribed to (see Who gets a WAKE). Leads do not watch their PRs and the chief
does not ask them for status. Every cycle (`COS_HEARTBEAT_INTERVAL`, 330
seconds) it reads every open task's PR (`cos/bin/prstate.py`), one
`gh api graphql` call per repo owner and 20 PRs (a PR whose read fails fails
alone; a call that fails whole is retried one PR per call), and derives each PR's state: head, mergeable, merge state,
review decision, requested reviewers, unresolved threads, check rollup, the
actionable flags and the next action. The same function backs `cos pr`. The
cycle itself runs in `cos/bin/heartbeat.py`: it reads `reason-network who` at
most once for all its messages, and `heartbeat-sent.json` once. It saves that
file atomically right after each send or resume, so a killed heartbeat does not
repeat one, and once at the end of the cycle for its other marks. A task (or
inbox item) with data it cannot read, such as a malformed timestamp, is skipped
with a `bad-data:<id>` alert; the rest of the cycle still acts. A failed ledger
or Rex read, or a snapshot it cannot write, skips the whole cycle. A failed PR
read skips that PR's work and keeps its task's alerts.

**Snapshot.** The cycle writes those states to `$LEDGER_DIR/pr-state.json`
with `checked_at`; `cos board` no longer reads it. `LEDGER_DIR=<ledger> cos board`
reads Restate instead, with no GitHub or Rex call: each PR as its `PR` object
last read it and each lead's pane as its `Lead` last read it, the oldest of
each on its first line. It groups each open task
under needs the human (ready to merge, held by `after=`, or waiting on review
with the head's age, or a lead waiting on a prompt, its row ending
`prompt: <text>`), leads working (woken and not pushed since, CI running,
no PR yet) and quiet (waiting on a dependency, worker gone, read failed), then
since last look: PRs that merged or closed and reviewers it re-requested in
the last 24 hours. `cos board --live` reads GitHub and Rex now, and writes nothing.

**Every chief.** `cos board --all` prints one section per ledger, a directory
with `events.jsonl`, in the parent of `$LEDGER_DIR` (else
`${COS_STATE:-${XDG_STATE_HOME:-~/.local/state}/cos}`): a `== <chief> (<ledger
dir>)` line, then that ledger's board, or `no ledgers under <dir>` when it
finds none. A ledger with no open task prints `no open tasks`. A ledger it
cannot read prints its error, the rest still print, and the command exits 1.
`cos board --all --live` reads GitHub and Rex for every ledger.

**Pace.** When everything open waits hours on review or on the human's merge,
or the human is asleep with nothing open, the chief can slow its own ledger:
`cos pace <every> [--for <duration>]`, `every` 6m to 60m, `--for` up to 12h
(8h by default), writes `$LEDGER_DIR/heartbeat-pace.json` (`{every_s, until,
last_full, head}`, epoch seconds). `cos heartbeat --once --all` then skips the
ledger, with one stderr line (`paced: next <HH:MM>`) and no GitHub read, until
`last_full + every_s`. A ledger event (the board's `head` seq moved: a lead's
say or set, an ask, an answer, the heartbeat's own writes included) or a due
reminder with no `remind:#<n>` mark runs it at once; each full cycle records
`last_full` and `head`. A cycle that leaves an alert held (failed work it retries
next cycle, a lead on a prompt, `owner:`, one kept through a failed PR read; a
`human-wait` the human was reminded of aside) or whose PR read failed records no `last_full`, so the ledger runs every launchd run until a
cycle is clean. An expired or unreadable file is removed with one stderr line,
and the ledger runs. `cos pace off` (or `normal`) removes it. Every change to
the file holds `heartbeat-pace.lock`, so `off` and a heartbeat's record never
undo each other. There is no stop: a lead idle on red CI or an
unseen review is the failure the heartbeat exists to prevent. Launchd runs every
5½ minutes, so the real gap rounds up to the next run after it is due. The
chase, stalled and human-wait timers read wall-clock times, so a paced ledger
never fires one early; one that came due while skipped fires on the next full
cycle, up to `every` late, and several may fire in that one cycle. Loop-mode
`cos heartbeat` ignores the pace, and so does Restate, which `cos board` reads.

`pr-state.json` (other tools may read it; `schema` changes only on an
incompatible change):

| Field | Meaning |
|---|---|
| `schema` | `1` |
| `checked_at` | UTC time of the cycle that wrote it, `YYYY-MM-DDTHH:MM:SSZ` |
| `cycle` | Id of that cycle; an entry is fresh when its `cycle` equals this |
| `prs.<task>` | One entry per task, open or ended in the last 7 days |
| `.task`, `.lead`, `.task_url` | The ledger task, its lead and its `pr` field |
| `.state` | `OPEN`, `MERGED` or `CLOSED` |
| `.number`, `.title`, `.url`, `.branch`, `.sha` | The PR and its full head SHA |
| `.base`, `.base_sha` | The base branch and its SHA |
| `.mergeable`, `.merge_state`, `.review` | GitHub's mergeable, mergeStateStatus and reviewDecision (`NONE` when null) |
| `.requested` | Logins and team slugs with a pending review request |
| `.threads[]` | Unresolved threads: `id`, `path`, `line`, `author`, `body` (first line), `url`, `seen` (newest non-author comment id), `reply` (`<login>: <first line>` of it, or empty) |
| `.checks` | `rollup` (GitHub's state, or `NONE` while no check has registered on the head), `pass` (count), `failed[]` (`name`, `url`), `pending[]` (names) |
| `.no_checks_since` | While `rollup` is `NONE`: when the heartbeat first saw this head with no checks. After 2 minutes with none (`COS_NO_CHECKS_S` seconds overrides it) the head counts as green, so a repo with no CI still reaches ready; a subscribed PR's `PR` object keeps the same wait per head in its `no_checks` state, timed by Restate |
| `.updated_at`, `.committed_at` | The PR's last activity and its head commit's date |
| `.head_repo`, `.merged_by`, `.merged_at`, `.viewer` | The head branch's repo, who merged it and when (empty while open), and the login the read ran as |
| `.diff` | `additions`, `deletions`, `files` (counts over the whole PR) and `top[]` (`path`, `additions`, `deletions`): the 5 most-changed of its first 100 files |
| `.comments[]` | The unanswered PR conversation comment and review body (each the newest from someone but the PR's author, with text): `kind` (`comment` or `review`), `id`, `author`, `body` (first line), `url`, `bot`. Newer than the head commit and than the author's newest comment; a bot's conversation comment is left out |
| `.flags` | Subset of `conflict`, `ci-failed`, `changes-requested`, `review-threads`, `pr-comments`, in that order |
| `.ready` | Approved or no review required, checks green (or none for 2 minutes), mergeable, no open threads |
| `.next` | `close`, `lead fixing`, `CI running`, `no checks yet`, `human merges` or `waiting on review` |
| `.rerequest` | Logins the heartbeat should re-request now |
| `.wake_key` | `<sha>/<flags>/<thread ids+seen>`, then `/<base sha>` while it conflicts, then `/c:<id>` and `/r:<id>` of `.comments`: what a wake was sent for |
| `.read_failed` | `true` when the last read failed; the rest is the previous good entry, under its old `cycle` |

Wakes and re-requests sent are kept in `$LEDGER_DIR/heartbeat-sent.json`
(`<pr url>:wake`, `<pr url>:woken-at`, `<pr url>:wake-open`,
`<pr url>:rerequested:<login>`).

Each delivered wake that changes a PR's `<pr url>:wake` mark also appends one
fsynced JSON line to `$LEDGER_DIR/wakes.jsonl`, and `<pr url>:wake-open` names
it and its delivery time (`<id> <epoch>`) until its outcome line is written: at the
first good read whose head, flags or PR state differ from the wake's, or when
the next wake for the PR replaces it. Only the heartbeat writes the file, and it
never reads it to decide a wake; before an outcome it checks the file for a
complete one on a whole line, so a wake gets one outcome even when a cycle dies
before saving its marks. A failed write is one stderr line; the wake stands, and
an outcome is retried each cycle until the next wake replaces it. The bound: after any cycle that runs for a ledger, its `wakes.jsonl` holds
no line older than 90 days and at most 20,000 lines, the oldest dropped first by
an atomic rewrite. A ledger with no open task or inbox item runs no cycle, so it
keeps its old lines until its next cycle: at most 20,000. `cos retro` lists
each closed task's wakes as `wakes[]` (`id`, `at`, `via`, `sha`, `flags`, `failed`,
and the outcome's `after_s`, `pushed`, `cleared`, `still`, `state`, null while
the wake has none, `lessons`: each `lesson:` note on the task written at or
after the wake and before the next one, and `actions`: what the lead did after it,
from `actions.jsonl`, or null).

`cos distill`, on each run under its lease, writes `$LEDGER_DIR/actions.jsonl`
(`cos/bin/actions.py`): one row per wake whose window has closed, joined with the
lead's Claude Code transcript (`~/.claude/projects/*/<conv>.jsonl`, or under `$CLAUDE_CONFIG_DIR` and
`$COS_LEAD_CONFIG`; the newest when several match; a missing one is looked for again each run). The window opens at
the first transcript record, in file order, holding the wake's `WAKE … · PR #<n> @ <sha7>`
line, and ends at the lead's next prompt that is not a task or heartbeat notification,
the next wake for the PR, or the task's close (`end`: `prompt`, `next-wake`, `close`).
Each tool call becomes labels from a fixed table (`git:merge`, `make:test`,
`edit:python-heredoc`, `edit:tool`, `bookkeeping`, `other`, …; reads none); a row keeps
labels, counts and `status` (`labelled`, `empty`, `unreceived`, `no-transcript`,
`unsupported` for Codex, and, not counted, `no-conv`, `excluded-via` for a wake not sent to
the lead or resumed, `two-prs` for each of two PRs' wakes sharing a window), never command text, paths or output. Rows carry the parser
version `v`; the last row per wake wins, and each sync prunes rows older than 90 days or past
20,000 lines; an expired row is never counted. A wake or ledger that fails to sync is skipped with a report line.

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
| `after_s` | Seconds since the wake was delivered (a later dependency release does not restart it), accurate to one cycle |
| `state`, `sha` | The PR's state (`OPEN`, `MERGED`, `CLOSED`) and head SHA at this read |
| `pushed` | Whether the head moved since the wake |
| `cleared`, `still` | The wake's flags no longer set (not flagged, not proven fixed) and still set |
| `next` | Only when a wake on the same head and flags replaced it (another thread, a reviewer's reply, a new owner) and that wake's line was written: its `id` |

**Wake rule.** The actionable flags are `conflict` (mergeable is
CONFLICTING), `ci-failed`, `changes-requested` (a review requested changes on
the current head), `review-threads` (unresolved threads) and `pr-comments` (a
PR conversation comment or a review body from someone but the PR's author that
the lead has not answered: it came after the head commit and after the
author's own newest comment; a bot's conversation comment, such as a coverage
report, never counts, a bot's review body does). When they are
non-empty and differ from the last wake for that head SHA, flags and set of open
threads, the heartbeat sends the lead's live Reason session one message, the
work packet:

```
WAKE conflict+ci-failed · PR #12 @ 03ffe30
conflict: feat conflicts with main @ 9c1d2e4
failed: tests https://github.com/o/r/actions/runs/1/job/2
  <the failed job's last log lines, 15 at most>
thread: a.py:3 alice: rename this https://github.com/o/r/pull/12#discussion_r1
do: merge main in and resolve the conflicts; fix the failed checks; reply to and resolve each thread; push once, then end your turn.
```

Each (sha, flags, threads) wakes once: a push, a new flag, a new thread or a
reviewer's answer in an open thread, or a new PR comment or review body wakes
again; the lead's own reply does not, and a push or the lead's own PR comment
ends a `pr-comments` flag. Green checks, running checks, a pending review and a base that
moved without conflict never wake a lead. A gone lead is resumed with the
packet (`rex-agents resume --task`). A failed send is retried next cycle and
reported as `no-worker:<lead>`.

**Escalation.** Waking never stops, but two patterns tell the chief (`ops:`
alerts, one inbox item each). `unresolved:<lead>@<sha7>`: a delivered WAKE is
still the PR's state (same head, flags and threads) `COS_WAKE_STALE_MIN`
minutes (120) after delivery, by wall time; it clears on a new key or the PR
ending. `ci-rounds:<lead>@<sha7>`: a `ci-failed` WAKE delivered to the lead on
a new head whose failed checks share a name with the last counted round's is
the next round; from round 2 the packet carries `round <k>: …` (reproduce
locally before the next push), and round 3 and each further red head raise
the alert. A green read, another failing check or a new owner starts the
count over; pending CI holds it; other flags never count. `cos board` adds
`ci round <k>` and `chief told: …` to the lead's `next:`.

**Evidence before ready.** A lead's ready notice waits on `cos evidence <task>`
passing at the PR head. The
heartbeat runs it once per head and evidence file (path and mtime), so a file
rewritten at the same head is checked again with no push. While it fails the
human is not told: the chief gets a `decision: evidence:<lead>` alert naming
the failing lines, the lead gets those lines once per head, and `cos board`
shows `human merges, evidence ✗`. When it passes the alert clears and the
ready notice goes out, ending with the evidence's review places and unproven
risks (`; review <file:line>: <why>`, `; unproven: <risk>`), which `cos queue`
also shows under the PR.

**Who gets a WAKE.** Each PR's packet goes to one session; the first match wins:

1. A ledger task, a cos lead's: its lead alone, from the heartbeat. The task's `Ledger` binds the lead to the PR, so
   `cos durable serve` wakes no subscriber of it.
2. A subscriber in Restate's `PR` object, from `cos durable serve` (see `cos durable serve` above): the
   owner, else the first active subscriber, with failover. `cos claim-hook` subscribes the session that
   pushes a branch, through `cd <dir> &&` or `git -C <dir>` too, when git shows the push (the
   remote-tracking ref's newest reflog entry is `update by push`, under 10 minutes old, at the pushed
   commit) to a GitHub remote (a `github.com` host, an ssh alias such as `github.com-work` and a port included) and the branch is not the default one (`<remote>/HEAD`, else `main` and
   `master`): it sends `Branch.subscribe` to restate-server's ingress with the push's `sha` and reflog
   time, keyed `sub:<repo>:<branch>:<conv>:<sha>:<pushed>`. Each push is subscribed once: the first hook
   to see a reflog entry marks it in `<state root>/.sessions/pushes`, so a later no-op or failed push of
   the same commit by another session sends nothing. The poller hands the branch's subscribers to the PR
   once it opens; each later push goes to that PR at once, so the owner's own push acks its pending wake. `cos watch <url>` subscribes a session
   directly, and `cos unwatch <url>` declines it for good: its later pushes and watches stay declined
   until `cos watch <url> --take`. The packet's last line is `cos unwatch <url> stops these.`
3. Neither: no session. A session on the PR's branch that never pushed it runs `cos watch <url>`.

When a PR ends, its lead gets one line, once; a lead whose
`cos close` refuses gets the reason once; and the human gets one pop-up,
`<task> merged|closed: <url>` once `cos close`
succeeds, unless the account the heartbeat reads GitHub as merged it in the
last 10 minutes. A subscribed PR's end notice comes from `cos durable serve`, and the poller keeps reading it
for 7 days, so a reopened PR wakes its subscribers again. When the poller reads a subscribed PR ready
to merge, you get one pop-up per head (``cos <o/r#n>: <title> <url> is ready to merge (review <decision>,
checks green|no checks); cos queue lists it``, `no checks` once a head has had none for 2 minutes) while a
`cos watch` subscriber has not declined it, and `cos queue` lists it; a PR only pushed gets neither. A failed `who` read wakes no session, with no alert; an ended PR's
close waits for a good read at most 3 cycles, then closes.

The hooks go in `~/.claude/settings.json` (Claude Code skips the `PostToolUse` one for a command
with no `git` part):

```json
{"hooks": {
  "PostToolUse": [{"matcher": "Bash", "hooks": [
    {"type": "command", "if": "Bash(git *)", "command": "cos claim-hook"}]}],
  "SessionStart": [{"matcher": "resume", "hooks": [{"type": "command", "command": "cos claim-hook"}]}],
  "SessionEnd": [{"hooks": [{"type": "command", "command": "cos claim-hook"}]}]}}
```

It reads the hook's `hook_event_name`, `session_id`, `source`, `cwd` and `tool_input.command`, never stores the
command, prints nothing but a resumed session's missed packets and exits 0 on every error; when restate-server
fails it appends one line (time, conversation, then repo, branch and sha or the hook event, and the error) to
`<state root>/.sessions/hook.log`. A Codex session subscribes with `cos watch`.

The session hooks keep a session's PRs in step with it. When a session ends, the hook finds each PR where it
is an active subscriber (one admin query) and sends `PR.session` with `live: false`: the subscriber turns
`offline` (`session ended`), stops being the owner, and a wake still waiting on its ack goes to the next active
subscriber at once instead of after `COS_ACK_MIN` (with none left the wake is missed and the human gets the
reopen pop-up). Claude Code gives a `SessionEnd` hook 1.5 s, so it gives up on restate-server 0.8 s after it starts.
When `claude --resume` reopens the session (same session id), each PR where it is offline gets `live: true`:
it is active again, a live owner keeps the PR, and with no owner a wake that went missed while it was closed
is printed into the resumed session's context, recorded as delivered to it, with `COS_ACK_MIN` to answer. A
session seen live at a later wake is active again too, so a resume whose hook failed still comes back. Branch
subscribers are left alone: a branch carries no wake, and the poller's hand-off adds them to the PR as active.

**Lessons.** When a PR first turns ready, its lead was woken on it and its
task holds no `lesson:` line, the lead is asked once per head to record them
before the merge closes it. The ready notice does not wait for it.

**Re-request.** When a reviewer's latest review commented or requested
changes on an older head, they have not approved, every thread that reviewer
opened is resolved, and no request is pending for them by name, the heartbeat re-requests them in one GitHub
call, once per (sha, reviewer). Leads never re-request. A failure is
`rerequest:<lead>` for the chief. `PR.observe` applies the same rule to a PR
watched through Restate, keeping the marks in the PR's `rerequested` state;
there a failure is one pop-up for you per (sha, reviewers).

**Root hub.** Leads work in worktrees; the repo's main checkout is the hub
they draw from (teammates' `PROFILE.md`, `.worktreeinclude`, agent config).
When a tracked PR merges, the heartbeat fast-forwards the main checkout of its
task's `repo` to origin's default branch (`origin/HEAD`, else `main`), once per
PR, with `git fetch` and `git merge --ff-only` only. It leaves the root alone
when it is on another branch, has tracked changes, has diverged from origin, or
the fetch or merge fails, and says why once in the chief's `ended:<task>` item
(in its fallback line when the item fails); untracked and ignored files stay,
and an ignored file that origin starts tracking fails the merge. Only a merge
triggers it: a merge is when cos changed the default branch, and the next one
catches up any other. Before it resumes a lead (and `cos start --recover`
before it relaunches one), it reruns `wt-impl <branch>` from the root, which
recopies the include files the root updated since (a worktree copy edited after
the root's stays) and fast-forwards the worktree to `origin/<branch>`. Before a
wake to a live lead it does so only when the worktree has no uncommitted change
and its HEAD is `origin/<branch>` as last fetched; a push between that check and
wt-impl's own fetch can still fast-forward a clean live worktree. A failed
`wt-impl` costs one stderr line, never the resume or the wake.

It also resumes a lead whose worker is gone (once, while its task is active,
review or blocked; a lead still gone after that raises `no-worker:<task>`),
chases a silent one once, after `COS_SILENT_MIN` minutes (90) active with no
ledger event (unless its
pane reports it waiting on a prompt, or working with a report in the last
`COS_HUNG_MIN` minutes, 30), tells you
once per head, with its checks and review state, when a PR with nothing for its
lead sat quiet `COS_STALLED_MIN` minutes (120) waiting on review, and
closes a lead whose PR merged or closed with `cos close <task>` (lead,
processes left running in its worktree, worktree, task; it refuses an open PR
or a dirty worktree). It tells you once
per push that a PR is ready for you to merge on GitHub once `cos evidence` passes at its head (and records it on the
task, `ready: #<n> @ <sha7>`, and tells the live chief) (a task with
`after=<task>` waits for that task to finish), and tells the chief only when
one of those fails or an ask waits on you and the reminder fails. A lead is
live while a rex-agents pane of the conversation its task records as `owner`
is open in any Rex session (`rex-agents status --all`), so the board reads the
same from any shell; its messages go to that worker's own conversation, which
Reason resolves to its live session. Each cycle it sets a live lead's Reason
status to `cos <task> (<state>): <title>`, so `reason-network who` shows its
ledger state. A task with no owner, or whose lead's name
is on another conversation's pane or on two of its owner's, gets an `owner:<task>` alert instead of a
resume, a chase or a wake; its PR's re-requests, ready notice and stalled notice go on. When two or more leads it would resume, over half of them,
leave `rex-agents status --all` in one cycle, it resumes none: each gets a
`vanished:<task>` alert until Rex lists them again. A read from the wrong Rex
server succeeds with no workers, and resuming every lead would duplicate them.

**Lead activity.** Each cycle reads every live lead's pane state from Rex
(`rex block call ... program_status`: the record the agent reports with OSC
7501), once per pane, and stores nothing. A pane blocked on any prompt raises
`waiting:<task>` (under `decision:`) on the first cycle that reads it, and is
not chased; a failed pane read keeps the alert. A working pane is not chased
either, unless it has had no Rex status update for `COS_HUNG_MIN` minutes (30):
its newest report, root or child, arrived that long ago. A record's `updated_at`
is when its last report arrived; a record's stamp does not track progress, so a
quiet record is no sign of trouble: such a lead gets the ordinary chase, with no
alert of its own. A state it cannot read is chased as before. `cos board` shows
the state as `worker=<state>` and a waiting lead's prompt on its row, the only
place the prompt shows, since the `waiting:` alert does not carry it.

**Alerts are messages.** The heartbeat never exits on an alert. Each alert new
since it last cleared gets one `ledger inbox` item for the chief (`ledger ask -
--to driver`, on no task, keyed by alert and occurrence when the ledger has
`ask --key`) and one doorbell line: to the live chief over Reason (`cos
chief-address`), else a pop-up for you that says whether the chief has no
Reason address (it holds `chief.lock`) or no chief is live. An alert that clears answers its item
`cleared`. Delivery is at least once: a heartbeat killed between a send and its
mark sends it again. With no chief live, an item a lead left for the chief (leads `ledger
ask - "<lead>: <message>" --to driver` before each `QUESTION:`, `DONE:` or
`FAILED:`) pops up for you after `COS_HUMAN_WAIT_MIN`. A chief that starts later
reads them with `ledger inbox`. Reason is the doorbell; the ledger is the
mailbox.

**Solo sessions.** A Claude or Codex session with no chief runs `cos watch <PR
url>` from its own shell: it becomes a subscriber of the PR's Restate object, with its
conversation, Reason address and directory, and `cos durable serve` wakes it as Who gets a WAKE says. With no
subscriber left to take a wake, you get one pop-up per head listing each subscriber's resume line
(`claude --resume <id>` or `codex resume <id>`). `cos unwatch <PR url>` declines it, and
another session takes it over with `cos watch <PR url> --take`. The `solo` ledger that `cos watch`
wrote before stays as history: `cos directory` shows its tasks, and with no open task it gives the
other commands nothing to act on.

PRs of a repo whose
owner is a logged-in gh account are read with that account's token
(`cos/bin/cos-gh`). It takes the owner from an https, scp-style or ssh-alias
(`git@github.com-work:<owner>/…`) GitHub URL.

A lead reports done as data: `.cos/evidence.json` in its worktree (format in
`cos prompt lead`) holds the PR, the head SHA it tested and, per done criterion,
the command, exit code, output tail and verdict, plus one to three `review`
places (`where`, a `file:line`, and `why` a reviewer should read it first),
assumptions and open risks. The task's `evidence` field names the file, relative
to the worktree or absolute. `cos evidence <task>` re-runs nothing; it prints `ok`
only when that file parses, matches the task's PR and its current head (a SHA of
7 or more characters matches as a prefix), every criterion passed and it names
its review places, then one `review: <where>: <why>` line per place and one
`unproven: <risk>` line per open risk; else one line per problem.

Leads keep ownership of their PRs when follow-up requests arrive. Their brief
names the starting revision, review scope and verified test runner. Existing-PR
maintenance reviews the assigned changes; a new feature reviews the full diff.
Detailed logs stay in evidence files, and messages carry decisions and changes.

Only one heartbeat may act on a ledger at a time.
`LEDGER_DIR=<ledger> cos heartbeat --owner` reports the lock status, supervisor
PID, session and start time. A second heartbeat fails before sending anything;
a different ledger is independent.

`cos heartbeat --once --all` takes each ledger's lease for its one cycle, without waiting:
a ledger whose lease is held is skipped that run. The lease uses Python 3's file locking and
survives a supervisor crash while its worker still runs. `--board` remains
available while a heartbeat runs.

For a shared failure, record its evidence and fix owner once in the ledger.
Affected leads compare their failing logs, reuse the diagnosis and keep doing
independent work. When a lead has nothing left until that fix lands, park it:

```sh
ledger set <lead> state=blocked wait_for=<fix-task>
```

`cos heartbeat` suppresses resumes, chases and PR notices for that task while its
dependency is open. Once the dependency is `done`, it runs
`ledger set <lead> --if wait_for=<dep> --if state=blocked state=active wait_for=`,
then wakes or resumes the lead. `--if key=value` (repeatable; key is `state`,
`lead`, `title` or a field; an empty value means unset) makes `ledger set` refuse
with `condition_failed` unless every condition holds when it takes the lock, so a
wait the lead changed first is never overwritten and nothing is sent. A failed
delivery parks the lead again and retries. Missing, dropped or cyclic
dependencies produce `dependency:<lead>` for the chief.
The `--board` output names the wait. `after=<task>` still only orders merge
notices; it does not park a lead. A task without a PR must be marked done by
its owner after verifying the result.

## Self-improvement

Leads and the chief record each correction as `ledger say <task> "lesson: …"`.
`cos retro [--since <time>]` prints one JSON line per closed task across every
ledger (read-only; it exits nonzero when a ledger cannot be read, and an
unreadable `wakes.jsonl`, `actions.jsonl` or `outcomes.jsonl` costs one stderr
line and that file's data): the cos release it ran on (`sha`, `cos-<version>`; tasks started before
cos carry a `~/.utils` short sha), hours, blocked transitions, asks, lessons
(each `{seq, at, text, outcome}`: `fixed-by` a merged PR that holds code, or
`watching`, with `failed_fix` and its `merged_at` when the cause came back on a task created after
that merge; the cause distill gave it, the
count of distinct tasks with that cause and the newest lesson time), the wakes the heartbeat delivered (each with the lessons written after it and
before the next wake) and PR counts (`pr_commits_after_open`, `pr_reviews`,
`pr_review_comments`, null when `gh` fails). `cos distill` runs on Saturday and Sunday
at 10:00 through launchd (`cos install-launchd` installs the job). It feeds the
retros since its last good run (seven days back on the first run) to a headless Claude session on
`cos prompt distill`, which acts only on causes seen in several tasks and
commits one `distill-*` branch per cause on this repo (`$COS_SRC`, default
`~/Code/cos`) or `~/.claude`, listed in `<date>.prs.jsonl`. The session runs
with `dontAsk` and an allowlist of commands without push or PR creation.
`cos distill` then pushes and opens the draft PRs itself: at most 3 per run,
each at most 150 changed lines; it lists refused branches in the report. A
branch of a repo with no `origin` remote stays local and is listed as such. You
merge them. The session names a cause per lesson in `<date>.causes.jsonl` (a
slug, or `null` for a one-off); `cos distill` checks each line against retro and
appends a row to `~/.local/state/cos/distill/outcomes.jsonl`, the only record of
lesson causes, which retro reads; each PR it opens gets a row there on its
cause (a branch with no cause is not opened), and its merge or close when
GitHub shows it. One run at a time per state: a second exits with a notice. The report names each failed fix with its PR and the tasks
created after its merge, and says how many of the window's lessons were left unassigned. Reports and logs land in `~/.local/state/cos/distill/<date>.{md,log}`. A run
that starts the session ends with a macOS notification of the PR links.
Before retro runs, distill syncs `actions.jsonl` and writes `<date>.actions.md`, which the
session quotes under "Repeated fixes (report only)": the coverage line (`actions: eligible n,
attributed n, …`) and, per flag, each label on at least 3 distinct tasks across all retained
rows, with its rate on wakes without the flag. In v1 it proposes no change from them.
Before the session, and in a week with no closed task too, distill runs
`cos teammate tidy <name>` for each teammate `cos teammates --report` names
(none on a dry run) and writes the window's
report to `<date>.teammates.jsonl`, which the session reports under "Teammates
(report only)": numbers per role version, lessons by cause, and the `PROFILE.md`
change for a cause in three lessons of one teammate. A failed tidy or report is
a line in the report, never a failed run.
`cos distill --dry-run` prints the prompt for the current window.

## Files

| File | Purpose |
|---|---|
| `cos/cli.py` | The `cos` command; `pr`, `watch`, `unwatch`, `chief-address`, `prompt`, `doctor`, `install-launchd`, `durable`, `update` |
| `cos/durable/` | The Restate endpoint `cos durable serve` runs, the package's one non-stdlib code: `objects.py` holds the `PR` (key: the canonical PR URL; its subscribe, bind, wake, failover, session and end handlers), `Branch` (`o/r branch`) and `Poller` (GitHub owner) objects; `poller.py` the poll loop, `Branch.promote` and `Branch.get`; `ledger.py` the `Ledger` (ledger directory name) object, its tick, lead bindings, alert delivery and `wakes.jsonl`; `lead.py` the `Lead` (`<ledger>/<task>`) object, what the heartbeat does for a lead: its PR's reads and each tick's supervision; `app.py` serves them and registers the deployment |
| `cos/bin/` | The tools, Bash scripts and two Python ones (`distill.py`, `revive.py`, for the system `python3`), run from the installed package; `actions.py` is what leads did after each wake, which distill imports; `prstate.py` is the PR state function, snapshot and board renderer; `board.py` is `cos board` and the read side's readers of Restate's `PR`, `Lead` and `Ledger` state, which `cos queue` and `cos watches` share; `heartbeat.py` is the heartbeat's cycle, loop and board, behind the `cos-heartbeat` entry that holds its lease (`cos-heartbeat-owner.py`); `chiefaddr.py` records and resolves the chief's address; `claim.py` is `cos claim-hook`, which sends each push to `Branch.subscribe`; `ingress.py` is the stdlib client for restate-server's ingress (`COS_RESTATE_INGRESS`) and admin API (`COS_RESTATE_ADMIN`) |
| `cos/ledger/` | ledger: the `ledger` command and `cos ledger` (`cli.py`), the event fold (`model.py`) and the locked log (`store.py`) |
| `cos/agents/` | Prompts: `cos.md` (the chief), `lead.md` (each lead's terms, appended to its system prompt), `distill.md`, `teammate.md` (the contract every teammate's role follows), `teammate-profile.md` (the role `cos teammate new` writes), `teammate-tidy.md` (the prompt of `cos teammate tidy`) |
| `cos/teammate.py` | `cos teammate` and `cos teammates`: the answer loop behind a teammate's mailbox |
| `cos/launchd/` | The distill, heartbeat, restate-server and durable launchd job templates |
| `docs/heartbeat-daemon.md` | Design of the heartbeat that outlives chiefs |
| `tests/` | Bash tests per tool, `test_cli.py` for the command, `test_ledger.py` for ledger, and `test_durable.py`, `test_durable_pr.py`, `test_durable_poller.py`, `test_durable_ledger.py` and `test_durable_cutover.py` for the Restate objects through `durable_harness.py` (a real restate-server and `cos durable serve` on free ports) |
| `scripts/package.sh`, `install.sh` | The release: wheel, installer and checksums; `cos/install.sh` links the installer into the wheel for `cos update` |
| `scripts/release.sh`, `.github/workflows/release.yml` | Tag and publish |
