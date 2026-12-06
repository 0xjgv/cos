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

`cos help <command>` prints each command's usage and every detail; the table says what each does.

| Command | What it does |
|---|---|
| `cos chief [--harness claude\|codex\|agy]` | Opens a chief of staff session on this repo's ledger |
| `cos memory migrate` | Folds each Claude Code account's memory of this repo into the chiefs' shared folder |
| `cos watch <PR url> [--take]` | Has Restate wake this session when its PR needs work |
| `cos unwatch <PR url>` | Declines the PR's wakes for this session |
| `cos ack [--ask] <PR url> <reason>` | Answers this session's wake with no push |
| `cos flag <ledger\|repo> "<issue>"` | Files a defect in another repo's chief's inbox and rings that chief; with `--idea`, an improvement idea in its [suggestion box](#suggestion-box), which rings no one |
| `cos tell "<message>"` | Sends a lead's message to its ledger's inbox and live chief |
| `cos claim-hook` | The hooks' command: subscribes a session to each branch it pushes, and refuses merges and deploys |
| `cos board [--live] [--all] [--delta]` | The board: each PR as Restate last read it, each lead's pane, the open requests; with `--delta`, only what changed since this conversation's last `--delta` read |
| `cos directory [target]` | Finds the owner and assignment history of a task, PR or lead |
| `cos queue [--json\|--next\|--serve]` | Everything that needs you across every ledger, ranked: a list, one item at a time, or a page |
| `cos decide <id> approve\|reject\|note` | Records your decision on a queue item, then acts on it |
| `cos side <ledger>` | The chief's side pane ([below](#the-side-pane)) |
| `cos asker` | The session that puts your decisions to you, on your phone too ([below](#the-asker)) |
| `cos watches [--json\|--serve]` | Every PR cos watches, its owner and its wakes |
| `cos pr <lead\|number\|PR url>` | One PR's live state from one GraphQL call |
| `cos start <lead> …` | Starts a lead: task, worktree, terms and launch in one rerunnable step |
| `cos close <task>` | Closes a lead whose PR merged or closed |
| `cos revive [--all] [--dry-run] \| --auto` | Reopens the leads a Rex kill or restart halted, and with `--auto` a dead chief its leads wrote to |
| `cos restart-stale [--dry-run] \| --auto` | Moves idle agent sessions onto the installed Claude Code |
| `cos restart-me ["<note>"]` | Has your own Claude Code session restarted in place, then continues from the note |
| `cos watchdog [--auto]` | Nudges a quiet lead with no PR, then tells its chief, then you |
| `cos failover [--dry-run] \| --auto` | Moves a lead, chief or asker whose Claude account hit its usage cap to the next account |
| `cos promises [--auto]` | Fires each held promise and blocked `wait_for` whose trigger holds, once, to its chief |
| `cos check [<task>]` | Runs a lead's check at its worktree's HEAD and logs it |
| `cos verify [<task>]` | Runs a lead's check on its HEAD merged onto the default branch's tip, in a clean worktree, audits its units by that tip's runner and records the verdict |
| `cos evidence [--strict <head> <PR URL> <base>] <task>` | Checks a lead's evidence file against its PR head |
| `cos audit <task> <skill>...` | Which of the named skills a lead ran, from its transcripts here |
| `cos retro` | One JSON line per closed task, for `cos distill` |
| `cos distill` | Weekend run that turns retros into draft PRs |
| `cos cost [--since <date>]` | What each PR cost in tokens and in your touches, from this machine's transcripts |
| `cos improve metrics\|mine\|sample\|score\|decisions` | Phase 0's turn metrics and correction miner, and how often you take the chief's recommendation ([Self-improvement](#self-improvement)) |
| `cos profile [--harness <spec>]` | Opens an interactive session as the poteto lead, here |
| `cos teammate new\|ask\|tidy\|host` | Creates a teammate, asks it one question now, tidies its memory, or answers other machines' questions ([Teammates](#teammates)) |
| `cos teammates [--all\|--report]` | The teammates you can ask from here, or each one's numbers |
| `cos machine [--write …]` | Prints or records this machine's name, Rex address, orchestrator and switches |
| `cos prompt <name>` | Prints a packaged prompt |
| `cos terms lead … \| --hook` | Prints a lead's terms; as a hook, points a session at its changed terms |
| `cos doctor [--alert]` | Checks this machine's cos setup |
| `cos install-launchd` | Installs the launchd jobs: `cos serve`, its doctor, and restate-server on the orchestrator |
| `cos serve [--host-only]` | The one long-running cos process, which launchd keeps alive |
| `cos durable serve\|register\|status\|ui` | Runs, registers, checks or opens the Restate endpoint that routes PR wakes |
| `cos ledger <verb>` | Runs [ledger](#ledger), the same as `ledger <verb>` |
| `cos help [<command>\|env]` | The commands by stage of work, one command's usage and details, or the environment |
| `cos version` | Prints the version and the commit the install was built from |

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
on `run_command`'s `PreToolUse` (it denies `gh pr merge` and the production deploys, "the human merges: cos queue …", and pattern kills, since under `--dangerously-skip-permissions` agy runs a command a hook only asks about) and `PostToolUse` (the push subscription),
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
| cos's hooks on a chief | every event, `PreCompact` too, in `--settings` (run twice where the user's settings run them too, which the hook takes) | every event, `-c hooks.<Event>=…` with `--dangerously-bypass-hook-trust` | the `cos-chief` plugin; agy has no `SessionEnd` |
| The chief's conversation | `--session-id` at launch | its `SessionStart` hook writes it into `chief.json`, at the human's first prompt | its `SessionStart` hook writes it into `chief.json`, at the human's first prompt |
| Mail while idle | Reason pushes it | Reason pushes it | `cos doorbell` rings |
| Clean exit (`cos revive`, wake hand-off) | `SessionEnd` with any reason but `other` | any `SessionEnd`: Codex fires it (reason `other`) on `/quit` and Ctrl-C, never on SIGTERM, SIGHUP or a closed pane | none |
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
A Claude Code chief's `PreCompact` hook prints the instructions for its compaction summary, which Claude Code takes from the stdout of a `PreCompact` hook that exits 0 (up to 10,000 characters).
They keep the summary to pointers: each open ask for the human, the action in flight, every task, request, PR, branch and SHA it names with a few words on its state, and each correction the human gave, in their words.
They drop briefs, the terms, memory notes, board and inbox listings, file contents and the output of any command the chief can run again, and end by naming plain `cos board` and `ledger inbox`.
In any other session, a lead's included, and on any harness but Claude Code, it prints nothing; a Codex or agy chief gets no `PreCompact` hook.
Claude Code attaches again, after each compaction, up to five files its Read tool opened, so the chief's terms have it read a brief with `cat`, and only when it judges that lead's DONE.
Codex runs a hook with `zsh -c`,
which reads `~/.zshenv` first,
so a `PATH` set there could pick another `cos`: a Codex chief's hook runs `PATH=<the launch's PATH> cos claim-hook --harness codex || true`,
still `cos` on `PATH`,
the one `cos chief` ran with,
and a Codex lead's names the `PATH` `cos start` gives the lead.
Claude Code and agy run a hook with `sh -c`, which reads no startup file (measured with a decoy `cos` first on a scratch `ZDOTDIR`'s `PATH`).
The `|| true` makes the guard fail open: a `cos` too old for `--harness` exits 2, which Claude Code and Codex read as a refusal of every shell command (a live Codex worker showed it).

The guard is cos's, on every harness: `cos claim-hook` on `PreToolUse` denies `gh pr merge`, a `gh api` merge and the production deploys with "the human merges: cos queue" and the inert commands that may name one, in that harness's reply shape.
It denies a pattern kill too (`pkill`, `killall`, a `kill` in a command that runs `pgrep`, `pidof` or `ps`, or a `kill` of pid `-1` or `0`), with the stop to use instead, since every agent session's command line carries cos's terms and so matches one.
A Claude Code chief therefore no longer holds a merge for your approval in its pane: approve it in `cos queue` or merge on GitHub.
Codex does not support a hook's `ask` (it runs the command), and agy under `--dangerously-skip-permissions` runs it too, so the guard denies everywhere.
`cos start` gives a Claude Code lead the guard in its `rex-agents launch --settings` (and warns that the lead runs unguarded when rex-agents has no `--settings`),
beside the hooks of the user's own settings,
and a Codex lead every hook through `rex-agents launch --config` (rex-agents#13),
its `--env` reaching the lead's tool shells as `shell_environment_policy.set`;
`cos start` refuses a Codex lead when `rex-agents launch --help` lists no `--config`.
A Code Mode lead (`--code-mode`) runs its shell inside the `REPL` tool, which the guard does not read, so only its terms keep it from merging too.
The guard refuses a command whose text names `gh pr merge` (`gh`'s or `pr`'s flags before `merge` too), a `gh api` merge (a PUT to `pulls/<n>/merge`, a `mergePullRequest` mutation) or a deploy script in run position, unless each command it runs is inert.
The inert commands are `grep`, `egrep`, `fgrep`, `rg` (without `--pre` or `--hostname-bin`), `ledger`, `cat`, `echo`, `head`, `tail`, `wc`, `date`, `true`, `:`, `cd`, `ls` and `git commit`, `log`, `show`, `diff`, `status`, `add` and `blame`.
A `git` one may follow `--no-pager` or `-P`, and `git commit` counts without `--edit`, `git add` without `--edit`, `--patch` or `--interactive`, which open an editor or a prompt.
Each counts only with no variable assignment or wrapper (`env`, `sudo`, `xargs`) before it, though a shell keyword (`if`, `then`, `do`) may come first and a lone `fi`, `done`, `esac` or `}` counts as inert, and a command substitution's commands count too.
So a `git commit -m`, a `grep`, a `ledger say` or a quoted heredoc written by `cat` that only names a merge runs, while `gh pr comment --body '...'` that names one is refused, as is `bash test.sh && git commit -m '...'`: run the two apart.
It refuses a command that names a merge and that it cannot read, one nested too deep say.
It does not follow a file such a command writes (a script, a git hook or config), which a later command that names nothing can run, and it reads quoting as Python's `shlex` does, so bash's `$'...'` can hide a command from it.
Merges need the human,
and the guard never blocks the human's path: it is a hook inside agent sessions,
so `gh pr merge`,
the GitHub page,
`cos decide` and `cos queue --next` run from the human's own shell pass through no hook,
and inside an agent `cos decide` and `cos queue --next` refuse by themselves (`review_queue.py`'s `AGENT_MARKERS`) while the guard lets their command line run.

### The asker

Your decisions come to you in Claude Code's own question dialog (`AskUserQuestion`), on your phone too, and the chief never waits on them.
In Rex, `cos chief` opens `cos asker` beside the chief, below the side pane in the tab's right third and half its rows (with no side pane, on the chief's right, a third of the tab), labelled `cos-asker:<ledger>` and unfocused, for a chief on any harness;
outside Rex, run `LEDGER_DIR=<ledger> cos asker` in a terminal of your own.
The asker is a Claude Code session of its own, on Sonnet with Remote Control on and named `<ledger> decisions`, so each dialog it opens shows in its pane and in the Claude app on your phone, and you answer it in either.
It runs in the chief's directory, which Claude Code already trusts (in a folder it does not, Claude Code stops at "Is this a project you trust?"), on the account `asker.json` records, else the chief's, with the ledger's `LEDGER_DIR`, `LEDGER_AS=driver` and `COS_ROLE=asker`.
`<ledger>/asker.json` records its process (pid and start time), conversation, Rex pane, directory and `CLAUDE_CONFIG_DIR` (null for the default account): a second `cos asker` is refused while that process runs, saying where it runs, and `cos chief` then opens no pane.
`cos asker` refuses to start when `ps` cannot read its own start time, since a record without one matches no process.
When `claude` fails to start, `cos asker` puts back the record it replaced, so a reopen keeps the account recorded there.
A Rex that cannot open the pane costs the chief a warning naming that command, never the chief.
While the chief runs in a Rex pane, `cos revive --auto` reopens the asker beside it once its process is gone, a pane you closed included, on the second minute's pass that finds it so (see Revive on demand).
After a third reopen in an hour it stops and pops you up once, naming the line that starts it by hand, until the asker runs again.
Stale sessions does not restart the asker: it stays on its Claude Code version until it exits.
Account failover stops one whose account hit its usage cap and opens a fresh one on the next account (see Account failover).
A reopen starts it on the account `asker.json` records (`CLAUDE_CONFIG_DIR` unset for the default account), the chief's for an asker from before it recorded one, or on the next account when `failover.json` holds that one capped.
Esc on a dialog in the asker's pane interrupts its turn, and with it the loop (measured on 2.1.335): the asker idles until you type anything in its pane, which starts the loop again.

Its prompt (`cos/agents/asker.md`) is a loop.
It runs `cos asker --wait` in the background and ends its turn, so it spends no model turn while nothing waits.
`cos asker --wait` blocks until the ledger holds a decision for you that this conversation has not asked: an ask to the human, or a ready PR neither held nor merging when verified (below), ranked as `cos queue` ranks them and read without Rex (with restate-server down, the asks alone).
It prints that one question and exits; the asker asks it exactly as printed, and runs the wait again once the dialog closes.
The wait stats the ledger's `events.jsonl` every 2 s and reads the queue again when it changed, and restate-server once a minute for a PR turned ready, so a new ask comes within seconds and a ready PR within a minute.
One dialog at a time, with no timeout: it stays open until you answer it, and the chief works on meanwhile, since the open dialog holds the asker's turn, not the chief's.
The chief cannot call `AskUserQuestion` (`cos chief` launches Claude Code with `--disallowedTools=AskUserQuestion`): it files each decision for you with `ledger ask --to human`, and your answer reaches it as a message from `cos decide`, as any answer does.

An ask shows its whole text and its options as filed, the pick of whoever filed it first and labelled `(Recommended)`, the rest of an option's text as its description; one with no options offers Approve and Reject, one with more than 4 names the rest in its text.
A ready PR offers `Merge #<n> @<sha7>`, `Merge when verified @<sha7>` (its repo on the merge list, below) and `Hold`, and its text shows the PR, base and whole head your answer acts on, `<PR URL> into <base> at <head>.`, and says that typing something sends it back with your words.
When the brief check at the PR's head marks rules UNASKED,
which no line of the ticket asks for (Rules list, under [Leads](#leads)),
the text names them before the PR,
`Adds <n> rules the ticket did not ask for: <r1>; <r2>; <r3> (+<k> more in the PR body).`,
each id once,
each cut to 80 characters with `…` marking a cut.
It reads `<worktree>/.cos/brief-check/<head>.md`, not the lead's evidence, so it shows the head's own rules in the check's words.
When the lead's terms ask for brief checks,
as `cos evidence` gates them,
but no file at this head lists its rules in a shape `cos evidence` takes (none there, or any reason the Rules list below names for `cos evidence` to refuse it),
the text says `No brief check names this head's rules.`,
or,
after the UNASKED rules that did parse,
`Its brief check is incomplete, so there may be more.`;
a lead started before the rules list has terms that ask for none, and its question says nothing of rules.
Each question's text ends with its queue id, `[cos <id>]`, since the dialog's header holds 12 characters.
The dialog's "Type something" is yours too: on an ask it approves with your text as the answer, so whoever asked gets your words (a note would reach no one); on a ready PR it sends the PR back with your text as the reason.
The asker's `PostToolUse` hook (`cos claim-hook`) reads your answers from Claude Code's record of the dialog (`tool_response.answers`) and decides each through `cos decide`'s code, as you, so whoever asked gets it exactly as from `cos decide`, the chief over Reason for its own task-less asks;
each answer to a ready PR (a merge, a Merge when verified or a send-back) records nothing once the question's `<PR URL> into <base> at <head>.` no longer matches the task's PR (a new PR at the same head included),
and a merge merges only at that head (`--match-head-commit`) and is refused when the chief held the PR meanwhile or when GitHub,
read right before the merge,
shows another base or head than the question (a PR retargeted before Restate read it);
Hold, or a question left unanswered, records nothing and the item stays in `cos queue`;
the asker asks each question once per conversation,
however many wait (`asked` in its state file, from the moment its dialog shows, so a dialog you dismiss is not asked again either, and a wait whose ledger read failed keeps them all),
so it comes back only as another question,
a ready PR at its next head,
a decision that left the queue and came back (a PR the chief held, then released),
or in a new asker.
Decide an item elsewhere (`cos queue --next`, `cos decide`) while its dialog is open and that dialog goes stale: an answer there records nothing, since the item has left the queue or is no longer one the asker asks (merging when verified, say).
The side pane decides these too, whether or not the asker runs ([The side pane](#the-side-pane)).

Merge when verified approves a PR once,
at the head the question shows,
and merges nothing then: a standing approval,
which `ledger decide --standing` records as yours alone,
as it records every decision ([Only the human decides](#only-the-human-decides)),
with that PR's URL (`--pr`),
its base branch (`--base`) and its whole head (`--sha`, 40 hex digits, never a ref that moves such as `HEAD`).
The question's text shows all three, `<PR URL> into <base> at <head>.`, and the asker's hook records your answer only while each is still the PR's: a base retargeted or a head pushed since the question was shown records nothing.
`cos decide --standing <id>@<sha>...`, or `--sha <sha>` with one id, gives one too, naming the whole head you saw, 40 hex digits: it refuses without one or with a prefix, and records nothing when the PR's head is another now.
So does the Merge when verified button of `cos queue --serve`, whose confirm names the URL, base and whole head the page shows, and which records nothing unless each is still the PR's.
A PR URL is exactly `https://github.com/<owner>/<repo>/pull/<n>`: `ledger set` and `ledger decide` refuse any other with `bad_pr` (a query, a fragment, a trailing slash or a second PR reference say),
and nothing offers,
judges or merges a PR by any other,
so the repo the merge list admits is the one every GitHub read and the merge name.
Only a PR whose repo is on the merge list takes one: `merge_repos` in the `machine.json` beside the ledger, `<owner>/<repo>` names joined by commas, which `cos machine --write --merge-repos <owner>/<repo>,...` writes and `off` empties.
That is the `machine.json` of the state root the ledger is found under: a ledger linked into it from elsewhere takes the root's list, never the one beside its target.
The list is empty until you write it, and it never admits a Corgea repo (owner or name `corgea`, in any case, as `Corgea/fusion` or `<you>/corgea`): a write that names one is refused with one line and writes nothing.
Only you add a repo to it: a write that adds one passes the same human check as a decision and, inside an agent, is refused with one line and writes nothing, while anyone may remove one or write `off`.
Off the list the question and `cos queue --serve` offer no Merge when verified,
`cos decide` points an after= PR at no `--standing`,
`ledger decide --standing` refuses with `not_listed`,
and a live approval whose repo leaves the list stops merging: `cos queue`,
`cos board` and `cos merge-verified` pass it by,
and the merger reads the list again right before it merges.
Removing a repo from the merge list pauses its approvals, and adding it back resumes them, each still re-verified at its head.
While it lives `cos queue` lists the PR last, as `merging when verified: waits on <why>`, what `cos merge-verified` last noted it waits on at the PR's head, or `merging when verified: not judged at <sha7> yet`, and `cos board` shows the same as the task's next.
Nothing asks you about it again: it takes no approve, from `cos decide`, `cos queue --next`, `cos side` or `cos queue --serve`, and the asker never asks it.
A reject of yours of the PR, from its ready row or its stalled one, ends it, and one of another of the task's items, or of another PR, does not: a decision is keyed by its PR's URL as GitHub matches it, the owner and repo in any case.
Its merge ends it too, so the task's next PR is yours to decide.
To withdraw it meanwhile, have the chief send the PR back as it sends back any ready PR (`ledger set <lead> held=<its head sha>`): held= at the head Restate last read lapses it.
A PR held by its after= field (an open task whose PR has not merged, or a name no task has, `-` among them) offers `Merge when verified @<sha7>` (on the merge list) and `Hold`, but no merge now; `cos decide` takes no other approve of it.
`cos queue`, the asker's question and `cos merge-verified` take that hold from one reading of after=.
Off the merge list it offers no merge at all, so the asker leaves it out of its questions until that PR merges, and `cos queue` still lists it.
`cos merge-verified --auto`,
which `cos serve` runs each minute on the orchestrator unless `cos machine --write --auto-merge off`,
merges the PR later at its head H' as Restate last read it,
once it is verified there: the PR ready and MERGEABLE,
the after= task's PR merged (an after= that names no task waits, saying so),
`cos verify`'s record at H' passing,
of the task's check field,
`cos evidence --strict <H'> <PR URL> <B>` passing,
judged by its exit alone,
on the read right before the merge (or beside another wait, so its lapse wins),
which judges exactly that head and PR (GitHub's head or the task's PR another fails first, and the merger waits),
takes a reviewer's answer (its independent review) at H' or at an earlier head H' keeps against B,
the base tip the merger fetched,
never the chief's `review_waived`,
so a waiver lapses the approval and you merge it yourself,
and H' keeping the approval at the approved head H.
H' keeps it when H is in H', each commit on H''s first-parent line back to H is a merge of two parents whose second is in the base B, and what H' lands on B is git's merge of H with B and nothing more.
B is the tip of the PR's base branch as fetched from GitHub.
What H' lands is its own tree when H' holds B, else `git merge-tree --write-tree`'s merge of H' with B; one that conflicts waits, since nothing lands until the lead merges the base.
So the merges since H are judged by what they land together, never one at a time: a base change the PR merged that a later base commit reverted lands nothing of its own.
A `merge` attribute committed in H,
B or what lands (a `.gitattributes` merge driver, `merge` set, or unset as the `binary` macro unsets it) on a path H or H' does not hold as B does voids,
`<path>: a committed merge attribute changes git's merge; merge it yourself`: GitHub's merge reads it,
and this judgment reads no attribute.
What lands holds each path `git merge-tree --write-tree H B` merges cleanly as merge-tree writes it, its blob and its mode, with no path more or fewer.
Its root tree is that of git's merge with each path git conflicts on as what lands holds it, so a tree that holds more or less than any file shows, an empty directory say, voids too.
Each path merge-tree reports conflicted is a text file (no NUL byte) of one regular mode (100644 or 100755) in H and B's one merge-base,
H,
B and what lands,
and what lands holds both sides' line edits from that merge-base,
applied together (git diff's histogram diff with no context, as merge-tree aligns lines, each option that shapes a hunk pinned).
Those edits may not overlap: both changing one base line, or both inserting at one place, voids, while edits to adjacent lines, which git calls a conflict, are both applied in base order, unless that runs a line one side left with no newline at its end into the next.
Anything else voids too, naming what lands and the path: a mode or type change, a file that is not text, a path one side deleted or both added, H and B with two merge-bases, or a conflict git reports of any kind but one in a file's lines, alone or beside a text conflict.
That last is read from the messages `git merge-tree -z --messages` reports: each must be `Auto-merging` or `CONFLICT (contents)` in a file merge-tree lists conflicted, so `CONFLICT(directory rename unclear split)`, for a directory renamed to more than one place, voids.
So a merge that resolves a conflict beside the PR's change by keeping both keeps the approval; one that resolves a conflict any other way, edits any path, or moves a line lapses it.
It fetches the PR's head (`refs/pull/<n>/head`) and its base branch from GitHub's own repo, `https://github.com/<owner>/<repo>.git`, as the owner's gh account, never from the lead's `origin`, which the lead may point anywhere.
They go into a bare repo of the verifier's own, `<state root>/.verify/<owner>/<repo>.git`, as `refs/cos/verify/<n>/head` and `base`, fetched with no system or global config and no hooks; the lead's repo is neither read nor written.
That repo holds only what git fetched from GitHub and hashed as it came, so its first fetch of a repo brings the history the PR's head and base reach, and each one after only what is new.
Git judges in it with no system,
global or lead config,
no system attributes file (`GIT_ATTR_NOSYSTEM`) and no `info/attributes`,
attributes coming from the empty tree,
so nothing the lead writes (a `.gitattributes`, `.git/info/attributes`, a `merge.<driver>` in its config) picks a merge driver or shapes a diff.
The `cos evidence --strict` it runs judges a review at an earlier head in that repo too (`COS_VERIFY_REPO`).
`cos merge-verified --covers <H> <H'> [--base <ref>]` runs that rule alone, from git alone, in the repo of the current directory (in a bare repo of its own whose objects are that repo's, deleted after), its base `origin/HEAD` unless `--base` names one;
it prints `keep: <H'> keeps the approval at <H>` and exits 0, or `void: <why>` and exits 1, or exits 2 on bad usage, a git failure or a merge of H' with the base that conflicts, and writes nothing in that repo.
`cos evidence` takes a reviewer's answer at an earlier head by the same rule.
Right before it merges it reads again, in this order: GitHub, `cos verify`'s record at H', `cos evidence --strict`, then the ledger, so nothing is read between that ledger read and the merge.
Once GitHub reads the PR at H' and its base's tip at B, the record and the evidence are judged before GitHub's readiness, so their lapse wins over GitHub reading the PR not ready or UNKNOWN.
On GitHub the PR must be open, ready and at H', in the repo approved, its base the one approved with its tip at B, with no merge queue on that base, neither GitHub's merge queue nor auto-merge holding it, the repo allowing a squash merge, and its review threads resolved on every page.
The record at H' must pass, of the check field it was judged by, and the evidence must pass as it is then, so a model or evidence changed since the judgment counts.
The ledger is read last: its board,
for the task's after= as `cos queue` resolves it,
then the task's fields and history in one `ledger show` read,
which must hold the task open,
its held=,
PR,
after=,
worktree,
evidence,
check,
model,
harness,
review_waived,
mode and lead_conversation fields and the approval (its repo still on the list) as judged.
It waits on any change but another base, open review threads or changes requested, more review thread pages than it reads, a merge queue or auto-merge, a repo with no squash merge, a record at H' now failed or of another command or head, or failing evidence, which lapse it;
so a check changed after the evidence passed waits, and the next run lapses it.
That read lapses it too when GitHub names the PR in another repo than the task's: GitHub follows a moved repo's old name, so a repo moved off the list, to Corgea say, is caught there.
That GitHub read is whole or it waits: a failed `gh` call, or an answer with errors, though it holds a ready PR.
It reads review threads past the first 100 a page at a time (`endCursor`),
each page's cursor new,
at most 11 pages: an open one on any page lapses the approval as one on the first does,
and so do more pages,
`more review threads than cos reads; check them yourself`,
while a page it cannot read or a cursor that does not advance waits,
and the sweep goes on to the next PR.
A PR with no checks reads ready on that GitHub read as Restate reads it: once Restate's `no_checks_since` at H' is 2 minutes old (`COS_NO_CHECKS_S`).
cos never submits a merge GitHub would make later: a base that merges through GitHub's merge queue lapses the approval, `its base <base> merges through GitHub's merge queue, which cos never submits to; merge #<n> yourself`.
It merges by squash alone, which lands git's merge of H' with B as one commit, whatever the repo's default: a merge commit lands H''s merges of the base as history, and a rebase replays its commits, so either can land other than what was judged.
A repo that allows no squash merge lapses the approval, naming its default, `the repo allows no squash merge, and cos merges by squash alone, never by a merge commit; merge it yourself` (or `never by rebase`).
It merges as `cos decide` does, by squash (`--squash`), at H' alone (`--match-head-commit`), then reads the PR again and, once GitHub reads it merged at H', tells the lead and you, naming H, H' and the merge method.
A merge GitHub takes but has not made,
as when its merge queue takes the PR,
ends the approval at once: once `gh pr merge` exits 0 it reads the PR once,
and unless GitHub reads it merged at H' it notes `standing-lapsed:<seq>: GitHub queued #<n> to merge at <sha7>; watch it or dequeue it`,
then asks you the same,
and the PR stays in `cos queue`.
No run waits on that or submits the merge again, and a PR GitHub reads in its merge queue or with auto-merge on, on the read right before the merge, lapses the same way, unmerged.
Open risk: GitHub's merge takes no base condition, so a base branch moved or retargeted between that last read and the merge lands H' on a base cos did not judge.
It waits, asking nothing, while checks run, GitHub reads the PR CONFLICTING or UNKNOWN (its lead merges the base), the after= PR is open, the evidence or `cos verify`'s record is not yet written at H' (or its run there is in progress), or a git, gh or ledger call fails, `cos evidence`'s included.
A fault of its own judging one PR, an error it did not expect, waits that PR alone, naming the error on one stderr line, and the sweep goes on to the next PR; the run exits 1.
Each wait notes on the task what it waits on, `standing-waits:<seq>@<sha7>: <why>`, when that changed since its latest such note: a failed call's note names what failed without the call's own words, which change from run to run and go to stderr alone.
The approval lapses when the task names another PR,
GitHub names it in another repo,
the PR another base,
on a commit of the lead's own,
a merge of anything but the base,
or anything landing but git's merge of H with the base,
a committed merge attribute on a path the merge touches,
an empty directory anywhere in what lands,
`an empty directory may not survive the squash; merge it yourself` (git's squash drops one, and whether GitHub's keeps it is unverified),
a task with no check field (nothing verifies it) or a `cos verify` record of another command or head,
failing evidence or check at H',
evidence that passes on a waiver alone,
the chief's held= at H',
open review threads or changes requested,
more review threads than it reads,
a merge queue on its base,
a repo that allows no squash merge,
or GitHub's merge queue or auto-merge holding the PR,
or a closed PR,
as Restate reads it or as GitHub reads it right before the merge (`its PR was closed`, though it reopens before Restate reads it closed, or `its PR was merged`, by another).
`cos merge-verified` first notes `standing-lapsed:<seq>: <why>` on the task, which ends the approval whatever fails next, then asks you why, naming the approved PR (key `standing-lapsed:<seq>`), then notes `standing-told:<seq>` once asked.
The PR is back in `cos queue`,
ready or not,
with `approval lapsed: <why>` on its own line under its row,
until you decide that PR after the lapse (a decision of another PR on the task counting for nothing),
a decision of yours from before it counting for nothing (`ledger decide` takes one again at a head of that approval's PR decided before the lapse),
or it closes;
when Restate holds no good read of the PR, or does not answer, it stays listed as a stalled PR, saying why.
A failed note lapses nothing, and the next run tries again; a failed ask prints one line to stderr, and each next run asks again from the note until one is asked, merging nothing meanwhile, from the ledger alone, with no read of the PR or Restate down.
A PR whose task's history cannot be read is listed as a stalled PR, `its history could not be read: <the PR>`, with a good read of it in Restate or none, never hidden.
`cos merge-verified --dry-run` reads all a run reads, the reads right before the merge included, prints each task's verdict, and why, and writes and merges nothing (no note, no ask), so an agent may run it too.
It refuses unless you run it, by the check `ledger decide` makes (no agent marker, no agent CLI above it, a terminal); `--auto`, which `cos serve` runs with no terminal, skips the terminal alone.
No agent records a standing approval.


Only your answer decides, never the model's, and only in the asker.
Claude Code lets a model pass `answers` in its own `AskUserQuestion` input,
which a `PreToolUse` hook sees and a human's answer never shows in (measured on 2.1.334, where the dialog still shows and your pick replaces the model's): the asker's `PreToolUse` hook denies a tagged question whose input carries `answers`,
and one that is not exactly the question of a decision waiting now (text, header, options and their descriptions, `multiSelect`);
it denies an untagged question too, whose answer nothing would record, with "the asker asks only the questions cos asker --wait prints, exactly as printed";
the `PostToolUse` hook records only a call its `PreToolUse` let through, so a failed `PreToolUse` hook records nothing.
A tagged question in any other session where the hook runs, a chief started before this build included, is denied with a note that the asker puts cos's decisions to you, while that session's own untagged questions go through; a chief started by this build cannot call `AskUserQuestion` at all.
The asker's hook also denies a tagged question unless it runs in the process `<ledger>/asker.json` records (not in a Claude Code session started inside it) and `ps` can read the process table: an answer from anywhere else could not record.
It denies one it cannot check too (an error reading the queue, taking `asker.json.lock` or writing its state), naming the error, since that answer could not record either.
A `/clear` in the asker starts a new conversation in that process: its next question moves `asker.json` to it, so its answers record.
The state is one file per asker conversation, `<ledger>/asks/<session id>.json`.
The hook's `ledger decide` runs inside the asker, so it records only an item that call asked, while its `PostToolUse` records it ([Only the human decides](#only-the-human-decides)).
A model that forges hook payloads by running `cos claim-hook` itself is not stopped.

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
keys sent to the side pane (`rex` send-key), or a request to a running `cos queue --serve` with its token read from the screen, act through your own process;
and an agent CLI that runs under another name (`node`) passes the name check, so only the terminal check stops it.
The asker's own model runs its tool shells under the asker too,
but never while a `PostToolUse` records (inferred from Claude Code running one tool and its hooks at a time, not measured),
so a call left cleared (the asker died, or you dismissed the dialog) records nothing from it,
nor does one a killed hook left answering in an earlier asker's conversation;
its `PreToolUse` hook also refuses a Bash command that names `ledger decide` or `cos decide`, though a model set on forging one still can (a script file that runs it).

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
The pane decides whether or not the ledger's asker runs ([The asker](#the-asker)), so a dialog you dismissed or an asker you interrupted never leaves you without a way to decide; a dialog on an item you decide here goes stale and records nothing when answered.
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
**Waiting on you** comes next, read-only: every ledger's decisions, cos watch's included (each ask and each ready PR not held), one row each with its age, ledger, kind's icon and short title, oldest first.
A row is marked `!`, and bold red on a terminal, once its decision has waited 15 minutes, and the header counts those.
It is a second view of what each ledger's asker asks, so a decision no asker asks still shows; it comes from the queue the pane reads already, so its ages move on each ledger event and at least once a minute.
It takes six rows at most, cut with a `… N more` row, and only the rows the merge order leaves.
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
  On claude it runs one `claude -p`, with `--add-dir` that repo, the profile's model and effort, `cos/agents/teammate.md` then the role as its appended system prompt, its auto-memory in its run's copy of `memory/` (see Run at once), `dontAsk` permissions and credential files denied.
  The teammate's own `.claude/settings.json` rides `--settings`, its grants added to those, because Claude Code ignores a project's settings in a dir nobody trusted, as a global teammate's is.
  The run gets the asker's environment without its agent session variables (`CLAUDECODE`, `CLAUDE_CODE_SESSION_ID`, `LEDGER_AS` and the like) and without a lead's `cos/shims` on `PATH`, whose `git` a codex teammate's fence denies.
  On codex it runs one `codex exec` with no user config, rules, apps, hooks or web search, and on agy one `agy -p --sandbox` as the agent `cos-teammate`, with no MCP tool, `command(...)` allow or `--dangerously-skip-permissions`.
  Each gets the contract, the role and its memory (where notes go, then `MEMORY.md`), and writes only its run's copy of `memory/`.
  Neither reads the repo itself: each reads a snapshot, a shallow clone of HEAD with the uncommitted changes to tracked files copied in and no remote, under `${COS_STATE:-~/.local/state/cos}/teammates/<name>/runs/<i>/snapshots/` and removed after the run.
  So it holds no older commit, stash, tag, remote URL or untracked file, and `git diff <base>...HEAD` there finds no base: give the teammate the diff of committed work.
  The prompt names each snapshot and the repo it copies, and the answer names the repo's paths; `snapshots` in `cos/teammate.py` says why.
  codex's fence (`codex_argv`) reads `/` but the credentials, each worktree, git dir and object store of the repo and each disk under `/Volumes`, and of your home only the snapshot, the teammate's folder and codex's own files.
  It writes only its run's copy of `memory/` and its run's own `tmp/`, its shell's `TMPDIR`, and reads no `memory/` but that copy, which passed the secret check: another run may merge into `memory/` meanwhile.
  agy's settings (`agy_argv`) allow reading the snapshots and reading and writing its run's copy of `memory/` and deny reading `memory/` itself and the credential paths;
  measured on agy 1.5.22, its tools write only its memory (on 1.5.24, its run's copy and not `memory/`), reach no network and read neither the repo nor the rest of your home.
  Before either starts, cos refuses, with one line and an `error` in the log, a repo whose HEAD or tracked changes hold a credential by its name (`.env*` but its templates, `*.pem`, `*.key`, `auth.json`, `.netrc` and the like) or its path (`.ssh/`, `.aws/`, `.config/`).
  Names match in any case.
  A repo's codex hooks, `.codex/hooks.json` and `.codex/hooks/`, are not refused by their path, since they hold that project's hooks; a file under `hooks/` is still refused by its name or path there, and the rest of `.codex/` (`config.toml`, `history.jsonl`) stays refused.
  It refuses a credential in the teammate's folder or its run's copy of `memory/`, a dir that is no git work tree's top, a repo with no commit and a HEAD that moved before the clone too: run that teammate on claude.
  On codex it refuses a path its fence cannot deny (one with a control or glob character) and an `mcp_servers` in `/etc/codex/config.toml` or `managed_config.toml`, which `--ignore-user-config` keeps.
  git runs with no global config, `--thread` resumes (`codex exec <options> resume <id>`, `agy --conversation <id>`), and neither prints a cost, so the log's `cost_usd` is null.
  It prints the final message, then `thread: <id>`, the run's session (Claude Code's session, Codex's thread or agy's conversation).
  `PROFILE.md` is read for each question.
  An answer takes minutes, 30 at most: an agent runs it in the background.
  An ask from a lead (`LEDGER_AS` and `LEDGER_DIR` set) records its wait in its own ledger while it runs, wherever the teammate answers: `$LEDGER_DIR/teammate-waits/<name>/<id>.json`, holding the lead (`LEDGER_AS`) and when it started, and nothing in the teammate's own state.
  An ask with either unset records nothing.
  The ask holds that file's lock for its whole life, so one that dies, `SIGKILL` included, leaves no live wait; the next ask on that teammate from that ledger removes such a file, and a staging file (`<id>.tmp`) no one holds that is over a minute old.
  For an hour from its start, the wait keeps `cos watchdog` and `cos doctor --alert` off the lead, and `cos board` shows it (see Lead watchdog).
  State is kept per name, so `ask` refuses (one line, nothing run) when this machine's log for the name belongs to another profile that still exists; when that profile is gone, the teammate moved, and the log follows it.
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

State lives in `${COS_STATE:-~/.local/state/cos}/teammates/<name>/`: `runs/<i>/` (one per slot, with its run's copy of `memory/`, its snapshots, codex's `tmp/` and agy's agent folder),
`runs/<i>.lock` (held by the slot's run and its harness),
`run.lock` (held while a run copies `memory/` and while it merges back),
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
ledger request --promise --when "login" -- "Docs"   # held until login ends, then fired to the chief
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
ledger fire req-4 --field when --armed 12 --as cos  # what cos promises --auto writes: req-4's FIRED item
                                                    # while set #12 still arms its when and it is due (see
                                                    # Promise triggers); else not_due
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
A second approve or reject of the same item at the same non-empty `--sha` is refused with `decided`, unless a standing approval of that item came after the first: once that lapses, cos queue lists the PR again, at whatever head it reads.
An open item N whose decision the ledger wrote without its answer,
stopping between the two,
takes no other: `--answer N` with another verdict or reason is refused with `decided`,
and the same decision again (every field it records but who and how) writes the answer and the `--tell` item it lost under that decision,
with no second one.
It refuses with `not_human` unless the human runs it ([Only the human decides](#only-the-human-decides)).
`--dialog <tool_use_id>` is the asker's dialog hook's alone: it records only an item that call asked, while it is cleared and answering in `<ledger>/asks/` for the conversation `asker.json` records, and only under a process `asker.json` records, with `via: dialog` (else `terminal`).
`--check` refuses or passes as the record would and writes nothing: `cos decide` runs it before it merges a ready PR, so a refused record never follows a merge.
`show` lists decisions in the task's history; they change no state.
`cos retro` reads them as each closed task's `decisions[]`.

Add `--json` to any command for machine output.
Logs from ledger 0.1 and 0.2 still load: tasks, leads, states, and requests carry over; proofs are dropped.

### Requests

A request is an ask you make of a chief, or a promise the chief makes you, kept as ledger task `req-<seq>` with no lead, so none lives only in the chief's context.
`ledger request [--promise] [--key K] -- <text>` files one with its text verbatim (`-` as the text reads it from stdin), its first line (80 characters at most) as its title, and `from: human`, or `from: chief` with `--promise`;
a key a request already has returns that request (`existing: true`) and writes nothing.
`--when "<terms>"` holds it until its trigger fires (see Promise triggers), and `ledger set <req> when="<terms>"` gives a request one, changes it, arms a fired one again or, with `when=`, clears it; both refuse a bad term and a task term that names no task here, or none in the ledger it names.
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
| `held` | as `pending`, while its `when` has not fired (see Promise triggers) | `cos` |
| `done` | a linked task finished and no child is open, or the chief closed it | none |
| `dropped` | the chief dropped it | none |

The chief writes only intake and close: `ledger set <req> state=done` for a prompt it answered or finished in the turn, and `state=dropped` with `ledger say <req> "<why>"` for one it will not do.
You reopen one with `ledger set <req> state=active`.
`ledger board` keeps requests out of `tasks`, which every reader takes for leads' work, and lists the open ones (all with `--all`) under `requests`, each with its `status`, `owner` (a list, empty once closed), `children` and, when it has one, `when` and `armed` (see Promise triggers);
`ledger stats` leaves them out, and `cos start`, `cos directory` and `cos retro` never take one for a lead's task.
`cos board` prints the open ones last, under `requests:`, grouped by owner, a `req-<n> <status> <title>` line each (a held one's ends `when <terms>`), cut to the terminal's width on your terminal and whole through a pipe or for a chief, which may run it on a terminal (agy does).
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

There is one kind of lead, the poteto lead: it runs pstack's poteto-mode under the terms in `cos/agents/poteto/`, on the harness `cos start --harness` picks (`cos help profile` has its shape).
A lead is for work that ends in a PR.
For a lean, bounded implementation that needs no PR of its own, a chief uses its harness's native subagents (Claude Code's Agent tool) instead.
`cos start` holds a new lead in two cases, and prints the promise to file; once the hold lifts, `cos promises --auto` (which `cos serve` runs) files a `FIRED` item for the chief, who reruns the line the promise holds.
While `COS_QUEUE_MAX` PRs (5) wait on you in `cos queue`, it prints `ledger request --promise --when 'queue<N' -- 'held: <the rerun line>'`.
While this machine's 1-minute load is at or over `COS_LOAD_MAX` (3) a core, where its lead would run, it prints the same promise with `load<N`, N the cap times the cores, since `cos check` starts to flake from about 4 a core.
`--recover` skips both; `--dry-run` checks the queue and the cap's value but reads no load.

A lead is a session like any other: its push (`cos claim-hook`) subscribes its conversation to its branch, and its PR wakes it as Who gets a WAKE says.
Four things supervise a lead.
`cos revive --auto` (see Revive on demand), on unless `cos machine --write --auto-revive off`, resumes a dead one only when there is work for it.
`cos watchdog --auto` (see Lead watchdog), on unless `cos machine --write --auto-watchdog off`, nudges a quiet one with no PR, then tells its chief, then pops you up.
`cos failover --auto` (see Account failover), on unless `cos machine --write --auto-failover off`, moves one whose Claude account hit its usage cap to the next account.
Auto-close closes it once its PR ends.
Past that, cos does not chase a quiet lead, release its wait or hold its PR from you until `cos evidence` passes.
The chief runs `cos evidence` by hand, `cos revive` for what `--auto` leaves, and `cos close` for what Auto-close leaves.
`cos close` stops what is left of the lead with TERM, then KILL, and never stops its own caller.
Each signal goes only to a pid that `ps`, read just before it, shows with the start it was found with, so a pid the system gave to another process since gets none.
That is the lead's Claude Code process, found by the registry entry (`<config>/sessions/<pid>.json`) that names the task's `lead_conversation` or a cwd in its worktree, with every descendant it has before its pane closes, since closing the pane leaves its children to PID 1.
It also stops each process whose cwd is in the worktree, and each whose cwd or command line names the lead's scratchpad, `<tmp>/claude-<uid>/<project>/<sessionId>`, such as a server or a `tail -F` loop the lead started there.
On a task already done or dropped, whose lead's pane may belong to a chief that is gone, it stops only those and leaves the state, so a lead left running is stopped by its task, whoever launched it; with nothing left it says so and exits 0.
There it matches by the worktree only once that folder is gone: one still there can be a later task's, or hold your editor.
A worktree field that names a repository's main checkout (its `.git` a directory) matches no process, since the chief and you work there.
Each session's `Owner` keeps its marks per PR in `prs[<url>]`: the offer in flight, the wake, the CI round, re-requests and ready pop-ups.
Each of its effects runs in a named journaled step, so a replay does not repeat it; a send whose process dies after delivery and before its journal entry repeats once.

**Board.** `LEDGER_DIR=<ledger> cos board` reads each PR as its `PR` object last read it, in one admin SQL query, and each lead's pane from Rex, with no GitHub call;
its first line gives the oldest PR read, then each open task whose PR was never read or not in two polls (`COS_POLL_S`, 330 s): `; <task> never read`, `; <task> not read <age>`.
It groups each open task under needs the human (ready to merge, held by `after=`, or waiting on review with the head's age, or a lead waiting on a prompt, its row ending `prompt: <text>`),
leads stuck (a lead with no PR and no dependency whose pane is idle, hung or in error: `next: lead idle`, `lead hung` or `lead error`),
leads working (a flag to fix, CI running, no PR yet) and quiet (waiting on a dependency, worker gone, read failed, or a PR that ended, `next: close`),
then the PRs merged or closed in the last 24 hours.
A lead whose `cos teammate ask` started under an hour ago shows `waiting on <teammate> since <HH:MM>Z (queue <n>)` after its pane's state, and its hung pane reads `working`, so it is not under leads stuck.
`<n>` counts the earlier recorded lead asks of that teammate still in flight in the ledgers under the same state root, each once, a ledger reached through a symlink too; an ask with no `LEDGER_AS` or `LEDGER_DIR` is not recorded, so none counts it.
`cos board --live` reads GitHub now, and writes nothing.

**Delta.** `cos board --delta` is a chief's wake read.
It prints the header lines and needs the human in full, then only the other rows that are new or changed since this conversation's last `--delta` read, each under its group or owner heading.
So a PR that merged or closed prints once, not for a day.
A task or request the last read showed that is gone now (done, dropped, or ended with no PR) is named once, on one line: `no longer open: <id>, <id>`, tasks first; a read that could not reach a kind's rows (Restate or Rex down) names none of that kind.
It ends with one line: `<n> tasks and <m> requests unchanged since <HH:MM>Z`.
A row is unchanged when its group (a request's owner) and its line are.
Its one write is the conversation's cursor,
`<ledger>/board-cursor/<hash of the conversation>.json`: every row the read reached,
written in one step,
and the ids of a kind it could not reach (Restate or Rex down) marked unread,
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

`PR.last` holds the state below and `read_at`, the read's UTC time.
Other tools read it through the admin SQL API:

| Field | Meaning |
|---|---|
| `state` | `OPEN`, `MERGED` or `CLOSED` |
| `number`, `title`, `url`, `branch`, `sha` | The PR and its full head SHA |
| `base`, `base_sha` | The base branch and its head's SHA (the PR's `baseRefOid` once the branch is deleted) |
| `mergeable`, `merge_state`, `review` | GitHub's mergeable, mergeStateStatus and reviewDecision (`NONE` when null) |
| `requested` | Logins and team slugs with a pending review request |
| `threads[]` | Unresolved threads: `id`, `path`, `line`, `author`, `body` (first line), `url`, `seen` (newest non-author comment id), `reply` (`<login>: <first line>` of it, or empty) |
| `checks` | `rollup` (GitHub's state, `NONE` while no check has registered on the head, or `BLOCKED` when its only red checks are ones GitHub Actions never started for billing and nothing is pending, `PENDING` while something is, GitHub's red state when the read holds fewer checks than the head has), `pass` (count), `failed[]` (`name`, `url`), `pending[]` (names), `blocked[]` (`name`, `url`, `why`: `billing`) |
| `no_checks_since` | While `rollup` is `NONE` or `BLOCKED`: when the `PR` object first read this head so, kept while each read since was `NONE` or `BLOCKED`. After 2 minutes with none (`COS_NO_CHECKS_S` seconds overrides it) the head counts as green, so a repo with no CI still reaches ready; the object keeps the wait per head in its `no_checks` state |
| `updated_at`, `committed_at` | The PR's last activity and its head commit's date |
| `head_repo`, `merged_by`, `merged_at`, `viewer` | The head branch's repo, who merged it and when (empty while open), and the login the read ran as |
| `diff` | `additions`, `deletions`, `files` (counts over the whole PR) and `top[]` (`path`, `additions`, `deletions`): the 5 most-changed of its first 100 files |
| `comments[]` | The unanswered PR conversation comment and review body (each the newest from someone but the PR's author, with text): `kind` (`comment` or `review`), `id`, `author`, `body` (first line), `url`, `bot`. Newer than the head commit and than the author's newest comment; a bot's conversation comment is left out |
| `flags` | Subset of `conflict`, `ci-failed`, `changes-requested`, `review-threads`, `pr-comments`, in that order |
| `ready` | Approved or no review required, checks green (or none, or `BLOCKED`, for 2 minutes), mergeable, no open threads |
| `next` | `close`, `lead fixing`, `CI running`, `no checks yet`, `CI blocked: billing` (a blocked head in its grace), `human merges` or `waiting on review` |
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
joined with the lead's Claude Code transcript (`<home>/projects/*/<conv>.jsonl` under `$CLAUDE_CONFIG_DIR` (else `~/.claude`), `$COS_LEAD_CONFIG`, `~/.claude` and each `~/.claude-<account>` holding `.claude.json`; the newest when several match; a missing one is looked for again each run).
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
`ci-failed` (a check failed;
not one GitHub Actions never started for the account's billing,
its one annotation "The job was not started because recent account payments have failed or your spending limit needs to be increased": that one reads `BLOCKED`,
wakes no lead,
gates the PR as one with no checks and shows as `CI blocked: billing` in `cos board` and `cos pr`,
and `cos doctor --alert` pops the human up once per GitHub owner,
until a job runs again),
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

Each (sha, flags, threads) wakes once: a push, a new flag, a new thread or a reviewer's answer in an open thread, a new PR comment or review body, or a new head of the base branch while the PR conflicts wakes again;
the lead's own reply does not, and a push or the lead's own PR comment ends a `pr-comments` flag.
Green checks, running checks, a pending review and a base that moved without conflict never wake a lead.

**CI rounds.** A `ci-failed` WAKE delivered on a new head whose failed checks share a name with the last counted round's is the next round; from round 2 the packet carries `round <k>: …` (reproduce locally before the next push).
A green read, another failing check or a new owner starts the count over; pending CI holds it; other flags never count.

**Who gets a WAKE.** Each PR's packet goes to one candidate at a time, in this order, with failover:

1. A subscriber in Restate's `PR` object, from `cos durable serve` (see `cos help durable`): the owner, else the first active subscriber, with failover, each reached by its own `Owner` object (key: its conversation), which holds every PR it was woken for.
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
A push of another head than the missed wake's from the session it was delivered to, as `cos claim-hook` sends it through the branch (not one `Branch.promote` carries, which may predate the wake), answers it too: `missed` and any offer of that wake to another subscriber are cleared.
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
a chief's `PreCompact` instructions (see Harnesses),
and on `PreToolUse` the guard's refusal (a merge, a deploy or a pattern kill),
and exits 0 on every error;
when restate-server fails it appends one line (time, conversation, then repo, branch and sha or the hook event, and the error) to `<state root>/.sessions/hook.log`.
A Codex session cos did not launch, which runs none of these hooks, subscribes with `cos watch`.

The session hooks keep a session's PRs in step with it.
When a session exits cleanly (any `SessionEnd` but Claude Code's reason `other`),
the hook finds each PR where it is an active subscriber (one admin query) and sends `PR.session` with `live: false`: the subscriber turns `offline` (`session ended`),
stops being the owner,
and a wake still waiting on its ack goes to the next active subscriber at once instead of after `COS_ACK_MIN` (with none left the wake is missed and the human gets the reopen pop-up).
An unclean end (reason `other`: a SIGTERM, which a restart or `pkill` sends first, or a closed pane) sends nothing, as a SIGKILL sends no `SessionEnd`.
`cos failover`'s SIGTERM is such an end, and it sends nothing either: the session it resumes on another account, in the same conversation, keeps its wakes as below, and a copy's branch takes them (see Account failover).
The session keeps its wakes: `cos revive --auto` resumes a lead that died so, and its resume gets its WAKE again (see Reboot), so no pop-up goes out while it comes back; a wake still unanswered `COS_ACK_MIN` after its delivery goes on, as after a SIGKILL.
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
The hook appends one row per owed wake to `<state root>/.sessions/stops.jsonl` (`{v, at, conv, pr, key, flags, blocked}`) once it has printed the reason, and those rows are its record of what it named: it sends `Owner.stop` the session's keys there (`{seen}`), and `Owner.stop` owes none of them.
With `machine.json`'s `stop_gate` at `block` on the orchestrator (`cos machine --write --stop-gate block`), `Owner.stop` also returns a two-line reason and the hook prints `{"decision": "block", "reason": …}`.
Claude Code then refuses that stop and hands the session the reason: it names each PR and its flags, says to stop again if the wake was handled on GitHub, and else to push once or `cos ack`.
The next stop carries `stop_hook_active`, and the hook sends nothing for it, so one wake key refuses one stop at most.
On agy (1.5.21) the hook answers `continue` rather than `block`, and agy's next stop says `continuationActive: false`, against its own docs, but `executionNum: 1`, the stops a hook continued this turn: the hook reads an `executionNum` above 0 as `stop_hook_active`.
Without `block` the hook only records, and that is the default.
`Owner.stop` reads `machine.json` at each stop that owes a wake, so a change needs no restart.
A reply or a resolved thread needs no push, and the last read keeps its flags until the next one, so the gate can refuse one stop it should allow.
The hook waits for `Owner.stop` 5 s from its start in all, under Codex's 10 s hook cap; an error costs one `hook.log` line, and the stop stands.
A hook that gave up waiting writes no row, so the next stop names that wake again; a lock per session (`.sessions/stops-<hash>.lock`) makes a second hook on the same stop wait for the first one's rows, within its own budget.
An earlier build's hook sends no `seen`, and `Owner.stop` marks each wake it names for it, as before.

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
`cos doctor` checks each account a lead can run on: no login, no `reason-network` or no `pstack` plugin is a problem, since a Claude lead is the poteto lead, which needs pstack.

**Root hub.** Leads work in worktrees; the repo's main checkout is the hub they draw from (teammates' `PROFILE.md`, `.worktreeinclude`, agent config).
When a lead's PR merges, the chief fast-forwards it, not cos.
Before `cos decide`'s reject resumes a gone lead, and before `cos start --recover` relaunches one, cos reruns `wt-impl <branch>` from the root, which recopies the include files the root updated since (a worktree copy edited after the root's stays) and fast-forwards the worktree to `origin/<branch>`.
A failed `wt-impl` costs one stderr line, never the resume.

`cos board` counts a lead live while a rex-agents pane of the conversation its task records as `owner` is open in any Rex session (`rex-agents status --all`), so the board reads the same from any shell.
A gone lead stays gone until there is work for it (see Revive on demand), or the chief runs `cos revive` or `cos start --recover`.

**Revive on demand.** A dead session comes back only when there is work for it, never after a clean exit, and never as a lead whose PR is merged or closed.
A lead whose task is still active, in review or blocked comes back once it died uncleanly (`cos revive --auto`, below), and a lead with an open PR on its PR's next WAKE too (`deliver`'s resume).
`cos start` sets a new task `active` once its launch succeeded, so a lead killed before its own first `ledger set` comes back too.
Every resume path,
`deliver`,
`cos revive` (`--auto` too),
`cos start --recover` and a queue reject,
asks one guard first (`effects.refusal`),
and `deliver`'s and a reject's resume ask it again after the worktree refresh: no resume when the task and its rex-agents record name different conversations or the task's is malformed,
the conversation exited cleanly,
it runs elsewhere on Reason,
or the lead's PR is merged or closed.
The PR is the task's `pr`, else the one GitHub has from the lead's repository's branch, open or at its pushed head (a lead opens it before recording it), read once per resume; a branch never pushed has none.
A PR or Reason that cannot be read refuses too, as `unknown`, so a WAKE is offered again rather than handed on.
rex-agents refuses to resume a worker while any pane carries its label (`already has a Rex pane`), the husk Rex restores after a reboot included, so `deliver`'s and a reject's resume close the lead's husk first, as `cos revive` does (`effects.resume_placed`).
A lead whose pane runs again, before the resume or when it fails, was reopened by another resume meanwhile: `deliver` answers `unknown`, so its WAKE is offered again and reaches it live, and `cos revive` reports it live; the same refusal while no pane of it runs fails.
`cos serve` runs `cos revive --auto` each minute on every machine;
`cos machine --write --auto-revive off` stops it there from its next minute with no restart (it can close a pane someone just started using and reads GitHub beside the Poller), and `COS_AUTO_REVIVE` at `1` or `0` in `cos serve`'s environment overrides `machine.json`;
it runs over the ledgers there: it resumes a lead whose task is `active`,
`review` or `blocked`,
with a PR or not,
that died uncleanly once it has been seen dead for 3 minutes (at once when it died with the machine: see Reboot),
placed as `cos revive` places it,
once a fresh read of its ledger still shows its task so and `effects.refusal` has no objection (read when a resume is due, so a merged, closed or unread PR, or an unread Reason, holds it back and spends no try).
A lead that died uncleanly is one whose pane is gone or a bare shell,
with no live Reason session elsewhere,
no process on the machine running its id as a whole argument,
and no clean end recorded (`cos claim-hook`'s `SessionEnd` with any reason but `other`, which a hangup gives, cleared by its next `SessionStart`).
Only a Claude Code session whose config runs `cos claim-hook` on `SessionEnd` and whose transcript was written since this `--auto` first ran on the machine (`.sessions/revive-all-leads-since`;
an earlier `--auto`, which resumed only active no-PR leads, made `revive-since`, which counts for nothing, so a lead that died before the upgrade stays down) is resumed: one that ended before then,
or under a config with no hook,
may have exited cleanly with no record,
and a Codex session,
which records a clean end (any `SessionEnd`, which Codex sends only on `/quit` and Ctrl-C) but whose transcript `--auto` does not read,
stays down until `cos revive`.
A lead killed before it wrote a transcript (no transcript of its Claude Code conversation in any config home or its task's `account`) has nothing to resume,
since `rex-agents resume` reopens it and claude exits at once: `--auto` relaunches it as `cos start --recover` does,
run as its task's owner once its husk is closed,
after the same 3-minute wait,
fresh ledger read and `effects.refusal`,
when its rex-agents record says it launched (`launched_at`, which a resume keeps) since `--auto` first ran,
and `cos start --recover` itself relaunches such a conversation rather than resume it.
After a resume, the next waits 1 minute, then 5; when a fourth would be due in an hour (15 minutes after the third), cos stops resuming that lead and pops you up once (each minute until the pop-up goes) until it is seen live again or someone runs `cos revive` by hand on it.
Each try is written down before its resume runs, so a crash in a pass repeats none; a death between a pop-up and its record repeats that pop-up once.
A relaunch keeps that backoff and cap by task, not conversation, since each relaunch is a new conversation, and its pop-up names `cos start --recover` for the lead's parent to run.
`--auto` reopens a dead chief only when its leads wrote to it since it died, the incident it exists for: a chief gone for hours while its leads' `DONE:` and `QUESTION:` waited, or when it died with the machine (see Reboot).
Each pass reads each ledger's `chief.json` and reopens its Claude Code chief when none of its recorded processes runs,
it left no clean-exit mark,
Reason lists no live session for its conversation and no process here runs it,
and `ledger inbox` holds an open item to `driver` from anyone else but the suggestion box (`ideas` on no task) filed since it died: in or after the second of its transcript's last write when `--auto` first saw it dead,
a time kept until it is seen live,
so a reopen that writes to the transcript and dies before it answers leaves that mail counting.
It runs `cd <cwd> && env CLAUDE_CONFIG_DIR=<the config chief.json records> COS_CHIEF_PROMPT="<why>" LEDGER_DIR=<ledger> cos chief <its flags> --resume <id>` (`env -u CLAUDE_CONFIG_DIR` for `~/.claude`),
the line `cos failover` types for a chief,
under `COS_CHIEF_REVIVE=1` in a new Rex session labeled with the ledger's name.
`cos chief` gives claude `COS_CHIEF_PROMPT` as its last argument and keeps it out of the flags `chief.json` records, so no later reopen replays it.
It waits 3 minutes after it first sees the chief so, and keeps a lead's backoff, cap and pop-up; the pop-up names that line.
`cos chief` checks `chief.json` under its lock, so the reopened chief never runs beside another: with `COS_CHIEF_REVIVE=1` it is refused even by a live process of its own conversation, which a `cos chief --resume` by hand would join.
A chief with no lead mail since it died stays down, however long ago that was, unless it died with the machine.
A Codex chief is left to `cos chief`, which resumes the last chief after any exit; `--auto` does not read its transcript.
So is a chief whose `chief.json` records no flags, from a cos before 0.15.0, whose clean exits may be unmarked.
`cos machine --write --auto-chief-revive off` stops this part alone; `--auto-revive off` stops both.
A pop-up sent overnight goes unseen until morning: the chief reopened this way is what reaches the leads' messages meanwhile.
A session Account failover closed on its account-copy dialog, on your wait, is held: `--auto` leaves it down until its account's reset, then brings it back at once on the account it left, clean exit and lead mail or not, told the cap reset.
A held lead's task has `held_until=<reset>` and resumes with its task's `account`, through `effects.refusal` with no objection to a clean exit, only while a fresh read of its task still holds the reset and account the pass read and its conversation runs neither here (ps) nor on Reason;
its hold is cleared once it resumed, or is seen running, with `--if` on the lead, owner, account and reset the pass read, so a hold set again meanwhile, for it or for another lead, stays.
A hold belongs to its assignment: a `ledger set` that gives the task another lead or owner drops its `held_until`, as it drops `lead_conversation`.
Before its reset `effects.refusal`, which every resume path asks, refuses it, a resume by name with no conversation known included, so a WAKE resumes it no earlier;
a held chief's `chief.json` has `held: {until, config}` and reopens on that config, and the record `cos chief` writes for it has no hold.
`--auto` also keeps each ledger's asker ([The asker](#the-asker)) beside its chief,
on any harness: while a process `chief.json` records runs,
in a Rex pane Rex still has,
and none `asker.json` records does,
the pass after the one that first saw it so opens the asker as `cos chief` does (`asker.open_pane`),
beside the first such process,
in the chief's directory on the Claude config `asker.json` records (`chief.json`'s for an asker from before it recorded one),
or,
while `.sessions/failover.json` holds that account capped,
on the next account it does not,
as Account failover picks it (all capped: the recorded one).
The pass between is for a pane `cos chief` just opened, which records its asker within seconds.
It keeps a lead's backoff, cap and pop-up, which names the line that starts the asker by hand, and `.sessions/asker-revives.json` is its record.
A `ps` it cannot read decides nothing, and a chief outside Rex gets no asker from it; `--auto-chief-revive off` leaves it on, `--auto-revive off` stops it.

**Reboot.** A restart is one more unclean death: it kills every session with no clean-exit mark.
On a machine where `cos serve`, restate-server, Rex and Reason run as LaunchDaemons (`cos install-launchd` installs the first two), they come back with the machine before anyone logs in.
Rex restores each pane as an empty shell, a husk, and reruns no command; only a pane with its own Rex resume record, such as a chief launched from a shell, gets `claude --resume` from Rex.
A tracked lead (above) that last wrote its transcript before the machine booted (`kern.boottime` on macOS, `btime` in `/proc/stat` on Linux) died with it: `cos revive --auto` resumes it at its first pass that reads Rex,
Reason,
the process table and its ledger,
with no 3-minute wait,
and tells it that the machine restarted and that any command it had running died with it;
`cos revive` by hand tells a lead that last wrote before the boot the same.
A lead the restart killed before it wrote a transcript is relaunched after the 3-minute wait, as above.
A chief died with the machine when it last wrote its transcript before the boot, an `--auto` pass before the boot saw it live, and none before the boot saw it dead (`chief-revives.json` keeps when a pass last saw it live and when one first saw it dead since).
Such a chief comes back without lead mail, told so too, while its ledger has a task active, in review or blocked, after the 3-minute wait, in which Rex may resume it in its restored pane: then it runs, and stays.
A chief seen dead before the boot, or never seen live, waits for lead mail as before, and so does one that ran after the boot and died since.
An `--auto` record from before the boot is dropped, so its tries and any stop count from the boot; a chief's sightings stay.
A pass that cannot read Rex, Reason, the process table or a ledger, as just after a boot, decides nothing and spends no try.
A WAKE delivered to a session that died before it answered comes back when the session resumes: its `SessionStart` hook prints the packet again and the ack timer starts over, unless the session started with that WAKE (`deliver`'s resume, or the hook already printed it).
The restart hands that WAKE to no one and pops up no one: its SIGTERM ends each Claude Code session with reason `other`, an unclean end, which keeps the session's wakes (session hooks, above).
With FileVault on, the machine waits at its unlock screen until someone types the password, unless it restarted with `sudo fdesetup authrestart`.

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
It fires no `SessionEnd`, so cos records no clean exit, `PR.session` never sees the session go offline, and `cos revive` sees it live throughout.
Keys typed into an open dialog answer it (Enter approves a permission prompt, Esc cancels the tool call and the turn),
so `/restart` is typed only after an idle check and entered only after a second one finds the session still idle with exactly `/restart` on its prompt,
and that prompt the last control on its screen: a `❯` row below it,
past its indent,
is a menu's cursor row,
where Enter would pick that row;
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
A chief in a Rex pane, from `<ledger>/chief.json`, is restarted too, once idle 2 minutes with an empty prompt, but by exit and resume, as Account failover moves one: its Remote Control is yours, and `/restart` refuses it.
It gets `/exit` only while its own process is its pane's foreground and registers the conversation the pass found,
checked before each key: a chief suspended under another program,
another Claude Code say,
gets no key,
nor does one a `/resume` switched to another conversation,
which `/exit` would end in place of the one the line resumes.
cos types `/exit`,
waits for its process to end and its pane to show its shell,
then types `cd <cwd> && env CLAUDE_CONFIG_DIR=<dir> COS_CHIEF_PROMPT='cos: restarted onto <version>.' LEDGER_DIR=<ledger> cos chief <its flags> --resume <id>` (`env -u CLAUDE_CONFIG_DIR` on the default account),
the line Account failover runs in a Rex session of its own,
and Enter.
It counts once a Claude Code process in that pane runs the same conversation, on any version: the installed one can flip while it starts, and the pass's output names one other than it.
That is a new process, so `cos chief` renders its terms anew, and Remote Control comes back by itself on the same link (`remoteControlAtStartup`; 7.2 seconds, measured on 2.1.335).
A chief that does not exit, whose pane shows no shell after `/exit`, or that is not back within 30 seconds pops you up with the line to run by hand.
A chief in no Rex pane is left alone, and one from cos 0.9.0 (`chief.lock`, no `chief.json`) is not found.
`cos restart-stale` and `cos failover` each reopen a chief only while they hold its ledger's `chief.reopen.lock`, so when one is reopening it the other sends it nothing and leaves it to its next pass.
Each try is written to `<state root>/.sessions/restarts.json` before any key is typed; a pass that typed no key (the session busy again, its prompt holding a human's draft) takes the try back.
A session gets at most 3 tries per installed version, 10 minutes apart on any version, then the pass names it each minute for a restart by hand; its record, with its tries and what was reported for each version, stays while the session is seen, current or not, and goes once it has been unseen a day.
A Reason message that lands in the second or so while a session re-execs can be lost: one of eleven in testing stayed `accepted` and never reached the session.
A lost WAKE is not dropped: with no ack within `COS_ACK_MIN` the PR offers it to the next subscriber, or with none keeps it as missed and pops you up (`PR.timeout`, `nobody`).
That timeout also marks the restarted lead, still running, offline (`no ack`), so the pop-up asks you to reopen a session that is live; the PR's next wake key reaches it again.

**Terms reload.** A restart keeps the appended system prompt the session launched with, as `/compact` does, so on its own it picks up no new lead terms or plugin path they name.
`cos chief` on Claude Code and `cos start` for a Claude lead with a terms file set `COS_TERMS`, the digest of the terms they launch with, and run `cos terms --hook || true` on each `SessionStart`.
The hook renders the session's terms as the installed cos would now: a chief's from `cos/agents/`, a lead's from its task's `parent`, `harness`, `worktree` and `mode` fields (`ledger show --json "$LEDGER_AS"`).
Matching `COS_TERMS`, it prints nothing.
Otherwise it writes them to `<state root>/.sessions/terms/<digest>.md` (in one step, and only when that file is missing or differs) and adds a short note to the session's context: read that file in full before anything else; it replaces the launch terms, and where they differ the file wins.
The note names the file rather than holding the terms, since Claude Code saves a hook's context over about 10 KB to a file and shows a 2 KB preview, and a lead's terms run about 36 KB (measured, Claude Code 2.1.334, where a session followed the note after `/restart` and after `/compact`).
It comes back after each restart or compaction until the session is launched anew; any failure (an unreadable task, a harness that no longer resolves) prints nothing and leaves the launch terms.
A session launched before this hook, a Codex or agy chief and a Codex lead have no reload: their terms change only with a fresh launch.

**Restart on request.** A Claude Code session asks for its own restart with `cos restart-me [--force] ["<note>"]`, run as a tool call, then ends its turn: after `cos update`, say, or once its hooks or plugins changed.
A restart loads the installed Claude Code binary, plugins, skills, settings files and hook code anew;
the appended system prompt (a lead's terms) is part of the command line `/restart` replays, so it stays as launched, and a session cos launched with `cos terms --hook` is pointed at the installed cos's terms when they changed (Terms reload);
a chief's exit and resume renders its terms anew.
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
A request whose session is gone, or whose registry names another conversation (after a `/clear`), is dropped; a pass that typed no key takes its try back; `--dry-run` writes nothing, and `--name` acts on that worker's request alone, found by its registry's name or its rex-agents pane.
The stale pass leaves a session with a request alone.
The pane stays shared: a keystroke, or a WAKE, that lands after the pass's last idle check and before its Enter still meets the `/restart`.
Sending the note over Reason leaves `/restart` the one thing typed, which narrows that window; it does not close it.

**Lead watchdog.** `cos watchdog --auto` chases a lead with no PR that has gone quiet: first one nudge to the lead, then a Reason message to its chief, then a pop-up to you.
`cos serve` runs it each minute on every machine unless `cos machine --write --auto-watchdog off` (read each minute, so with no restart) or `COS_AUTO_WATCHDOG=0` in its environment switches it off; `COS_AUTO_WATCHDOG=1` keeps it on whatever `machine.json` says.
It watches a lead whose task is `active` with no `pr` and no `wait_for`, with no open inbox item on its task, from it or to it, and no `cos teammate ask` in flight that started under an hour ago, whose conversation is known and did not exit cleanly, and that runs in one live pane on this machine.
Such an item means the lead waits on someone: an ask it filed, its question its chief passed on to you, or an answer not yet delivered.
So does a teammate ask (see Teammates): the lead sits in it with no write for as long as the teammate's queue and answer take, and `cos watchdog` alone prints `waiting on <teammate> since <HH:MM>Z (queue <n>)` for it.
An ask an hour old silences nothing, so a lead still waiting then is chased as any other.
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
`cos watchdog` alone prints each watched lead's state, for how long, and what `--auto` would do, then the subscribe or item each PR task would get; it writes and sends nothing.
`<state root>/.sessions/watchdog.json` holds each task's conversation, whether its lead was nudged, its open incident, and the last orphan item (see PR tasks) whose ring went out;
a send is recorded right after it goes, so a death between the two repeats that send once, and a task that ended, or whose ledger is gone, drops its record.
The thresholds come from one measured Claude Code 2.1.333 session: its registry read `busy` while a background subagent ran and `shell` while a background shell ran, never `idle`, so idle is real idle;
its status time and transcript stayed frozen for minutes in every state, so neither alone means stuck;
and Claude Code moved a foreground Bash call to the background at 180 s, freezing the transcript no longer (measured in a subagent, inferred for the main thread), so only a background shell or subagent should freeze it for 30 minutes.
Known gaps: that was one session on one model with a small context, so a long compaction on a large context is unmeasured, and a lead whose Claude Code runs from outside its native install root (`.../claude/versions/`) is not read.

**PR tasks.** Each `cos watchdog` pass, after its leads, reads each open PR task's `PR` object through the ingress (`PR.get` on `COS_RESTATE_INGRESS`), so it runs on every machine, not only the orchestrator whose admin API binds `127.0.0.1`;
a task whose read fails gets one line and the pass goes on to the next.
It covers each open task whose PR its `PR` object has not read merged or closed; one never read counts, so a PR that merged unseen is subscribed, then told of its end and reaped.
When that object lists no entry for the task's lead conversation, in any status, it subscribes the lead (`PR.subscribe`, `via: ledger`, after any session there), as `cos watch` would: its Reason address, worktree, this machine's person, its pane and its real cwd.
`PR.subscribe` takes a `via: ledger` subscribe only for a conversation it lists no entry for, so one sent from an older read never overwrites what a later push or `cos watch` wrote, its pane and cwd included; one with `take` (Account failover's) applies to a listed one too.
That covers a push `cos claim-hook` never saw: a `git push` the lead ran in the background fires its `PostToolUse` hook when it starts, before the push lands, so the hook finds no fresh push and subscribes nothing.
A lead that declined the PR stays declined.
A PR read open whose wake no live session takes is `missed` (no subscriber could take it), or flagged or ready to merge while the lead has no live pane (a wake delivered before the lead died stays delivered and never sets `missed`, and a ready head is no wake);
one that another active subscriber owns is not, since that session holds the wake, and neither is one whose lead has a `cos teammate ask` in flight that started under an hour ago.
For it the pass files one inbox item to the driver, keyed `orphan:` and 16 hex digits of the SHA-256 of the PR and wake key (a wake key can outrun the 128 characters an item key holds), and rings the chief with the same text.
The text names the PR, its flags or that it is ready to merge, the wake key, the task, the lead's resume line and `cos watch <PR> --take`.
A ring Reason fails goes again next pass, until Reason delivers it or finds none of the chief's conversations live, and the task's record keeps the item rung; an item answered first ends it too, read from `ledger show` since `ledger inbox` lists open items only.
A new wake key is told again.

**Promise triggers.** A promise the chief makes, such as "start X after Y merges", "release when the PRs are in", "rerun when load drops" or "check back at 15:00", is a request with a `when`, so cos keeps it with its trigger and the chief does not keep it in its context.
`ledger request --promise --when "<terms>" -- "<text>"` files one, and `ledger set <req> when="<terms>"` gives one to a request already filed, yours included (see Requests).
Its terms are separated by spaces, and all must hold: `<task>`, or `<ledger>/<task>` in another ledger beside this one (`cos-corgea/root-qa-teammate`, `cos-app.codex/qa`; its name up to 255 characters, as a directory's), done or dropped;
a PR URL that its `PR` object reads merged or closed (`PR.get` on `COS_RESTATE_INGRESS`, as PR tasks reads it),
kept as `https://github.com/<owner>/<repo>/pull/<n>` when pasted with a trailing `/`,
a sub-path (`/files`),
a query or a `#fragment`,
and refused with a `.` or `..` segment anywhere in its path (`/pull/12/../13`, `/o/../pull/12`),
which a browser would read as another PR or none;
a UTC time passed (`2026-12-03T15:00Z`, seconds optional);
`queue<N`, fewer than N PRs waiting on you (`cos queue`'s ready and stalled items, as `cos start` counts them against `COS_QUEUE_MAX`);
`leads<N`, fewer than N open tasks with a lead in the ledger, requests left out, as `ledger board --json` counts them in `leads`;
and `load<N`, this machine's 1-minute load average below N (as `cos start` holds a lead against `COS_LOAD_MAX`).
`cos/bin/when.py` holds the grammar, and `ledger` loads it by its path; it refuses a term on a task not in the ledger, on a ledger not beside it (beside its path as given, not where a symlink leads, where `cos promises` reads it), or on a task not in that ledger.
A PR term reads the PR's object, which exists only once a session subscribed to the PR and is pruned days after the PR ends, so a PR no lead pushed needs `cos watch <url>`: until then the term is unread, and the pass says so.
A request whose `when` has not fired since it was set reads `held`, owned by `cos`, on `cos board`, with `when <terms>` after its title, where it would read `pending` for the chief; an open ask or a live child task still comes first, and a done child still closes it.
`cos promises --auto` reads each held promise in every ledger here.
Once every term holds, it runs `ledger fire`, which files one item on the request for the driver, from `cos` and keyed `fired:<req>`: `FIRED req-<n>: <text> (when <terms>)`, the text cut at 2000 characters, which the ledger composes from the request as it writes.
Then it rings the ledger's live chief with that text at its address now, as `cos tell` does; with none the item waits in `ledger inbox`, which the chief reads at its next start.
The request then reads `waiting` on the driver until the chief answers the item, and `pending` for the chief after.
`ledger fire` checks and writes in one ledger write,
under the ledger's own lock: it files the item only while the set the pass judged still arms the request's `when`,
with no set of its `when` and no FIRED item since (the one `ledger fire` files, keyed `fired:<req>` from `cos` to the driver;
`ledger board --json` gives each request with a `when` and each task `armed`, the seq of the event that set its `when` or `wait_for`, `null` once it fired, and the pass passes it as `--armed`),
the request still reads `held`,
and each term the ledger judges itself (a task here, by its name or as `<this ledger>/<task>` by any name that finds its directory, `cos-app/build` for `cos-App` on a case-insensitive volume, and `leads<N`) still holds;
else it refuses with `not_due`, and the pass files and rings nothing.
The pass judges the other terms (a PR, a time, `queue<N`, `load<N`, another ledger's task), reading each at most once per ledger to find what is due, then reads them again for each due one just before its `ledger fire`, so a read an earlier fire waited past never fires a later one.
So a promise fires once each time its `when` is set, to the same terms too, however many passes run, and `ledger set <req> when="<terms>"` on a fired request arms it again.
Each `ledger` command the pass runs itself gives up after 20 seconds (the `ledger` reads `queue<N` makes through `cos queue` have no such limit),
and a ledger whose `ledger fire` fails fires nothing more that pass,
so a ledger whose lock another process holds costs the pass one wait,
fires at a later pass,
and the other ledgers fire now.
A term that cannot be read (Restate down, `cos queue` unread, another ledger missing) does not hold that pass, and the pass prints why; one ledger's failure never stops the others.
`queue<N` reads Restate's admin API, which answers on the orchestrator alone, so on any other machine it never holds.
Nothing of a promise lives outside its ledger, so a chief restart loses none, and the ring goes to the chief's conversation as it is when the promise fires.
A blocked task's `wait_for` fires the same way,
once each time its `wait_for` is set: a blocked task whose `wait_for` task is done,
as the ledger holds it when it writes,
gets one item keyed `fired:<task>`,
`FIRED <task>: <wait_for> is done; set <task> active, clear wait_for and tell its lead.`,
and the ring;
one whose `wait_for` task was dropped gets `FIRED <task>: <wait_for> was dropped; decide whether <task> still applies, and tell its lead.` instead.
A request's `when`, or a task's `wait_for`, set again closes the task's FIRED item still open (`superseded: <field> set again`), whose `clear wait_for` would erase the new wait;
clearing it, as the item asks, leaves the item to the chief's answer, and a `wait_for` set on a request, which fires on its `when` alone, leaves it and its arming too.
An open item keyed `fired:<task>` that is not on the task from `cos` to the driver (on another task, or a human's or chief's ask on it) is no FIRED item: a set leaves it open and it consumes no arming,
and while it is open a trigger otherwise due gets `key_conflict` from `ledger fire`,
and the pass prints `not fired: <why>` each pass until that item is answered and fires the ledger's others;
an open ask on a request itself makes the request `waiting`, so its `when` waits (`not_due`, printing nothing) until the ask is answered.
cos only tells the chief: starting the work stays the chief's.
`cos promises` alone prints each held promise and blocked task's `wait_for`, each term and whether it holds now, and what `--auto` would fire or that it fired already (`ledger board --json` gives a task whose `wait_for` fired since it was set `armed: null`); it writes and sends nothing.
`cos serve` runs `--auto` each minute on every machine, over its own ledgers, unless `cos machine --write --auto-promises off` (read each minute, so with no restart) or `COS_AUTO_PROMISES=0` in its environment switches it off.
Known gaps: a trigger is seen up to a minute late, and a ring Reason fails is not sent again: the item waits in the inbox.

**Stuck PRs and a late Poller.** `cos doctor` on the orchestrator reads every ledger's open tasks that name a PR, then their `PR` objects in one admin query.
`--alert` files what it finds for a chief, not for you, once per incident: `cos flag --key <key>` rings that chief, and `.doctor-alerted.json` keeps the key as it keeps a pop-up's until the problem clears.
An admin query that fails clears nothing: Restate's admin is the problem then, and the `poller-lag` and `stuck:` keys stay, so an incident still open when the admin answers again is not filed again.
An open PR read in full but not for two of the Poller's reads (2 × `COS_POLL_S`, 11 minutes) is late, as on `cos board`'s first line.
All late PRs make one problem keyed `poller-lag`, filed for the cos ledger's chief (`cos flag cos`, the ledger named `cos` or `cos-cos`, since `cos flag` refuses a repo two ledgers share); it names how many, the stalest and its age, and the 1-minute load average against the cores.
At or over the cores the machine is overloaded and reads queue behind it, so shed load first (fewer leads or checks); under them the Poller is not reading, so look in `cos doctor` for a paused or backing-off Poller invocation, then run `cos install-launchd --refresh`.
A PR never read in full is not late: no session has subscribed it yet.
`PR.last` holds `flags_since`, when its head was first read with flags, kept while that head keeps flags and reset by a new head.
A PR read open, and not late, is stuck when its flags have stood past its bound with no push since by any subscriber (`push.at`); a late read is the Poller's lag, not a stuck PR.
The bound is two of the Poller's reads plus the wall time of the `cos verify` run at its head (its record's `wall_s`; none counts 0), since its lead may sit in a run that long.
A PR whose lead has a `cos teammate ask` in flight that started under an hour ago is not stuck: the lead sits in that ask, queued behind the other asks on that teammate.
Each stuck PR is one problem per head, keyed `stuck:<hash of the PR and head>` and filed in its task's ledger.
It names the flags, the age, the bound and how it is made, and the lead's pane as `cos board` reads it from Rex (unknown when Rex does not answer).
It says what to do: the steps its WAKE named (a conflict: merge the base in), or, with no pane, resume the lead (`cos revive`) or reassign the task.

**Account failover.** When a running lead or chief hits its Claude account's usage cap, `cos failover --auto` moves it to your next Claude account and it carries on in the same conversation, with no one typing.
A ledger's asker in a Rex pane is not resumed,
since its conversation holds only the dialogs it put to you: once its status reads idle or shell (its `cos asker --wait` keeps a background shell),
and `asker.json` still records the asker the pass found (its pid, start and conversation),
that process is its pane's foreground and that pid is still that process,
read again just before the signal,
after cos saved the move,
it gets SIGTERM,
and a fresh asker opens beside its chief on the next account (`asker.open_pane`),
with no transcript copied and no ask.
Its chief is found as `cos revive --auto` finds it, on any harness: a live process `chief.json` records, in a pane Rex has.
It is moved once `asker.json` records the fresh asker on that account and Claude Code there registers its pid with the conversation `asker.json` records, within 30 s.
A signal that fails, or an asker replaced, a pid that runs another process or a pane with another process in front by then, records no move;
one that outlives the signal for 30 s, a pane Rex does not open, or a fresh asker that does not record itself on that account, or that Claude Code there does not register, in time pops you up, and while `asker.json` records another asker that still runs, cos opens none and says so.
An account is the default (no `CLAUDE_CONFIG_DIR`: `~/.claude`, its login in `~/.claude.json`) or each `~/.claude-*` directory holding a `.claude.json`, such as `~/.claude-work`; `CLAUDE_CONFIG_DIR=~/.claude` is another, unconfigured account, so cos never sets it.
A session is capped when the last reply in its transcript is Claude Code's usage-limit error (`apiError: usage_limit_reached`, its reset `apiErrorParams.rate_limit_info.resetsAt`), read from those fields and never the text; a per-minute 429 or a 529 is not, since Claude Code retries those itself.
At a safe point,
idle 2 minutes by its registry as in Stale sessions,
its prompt empty,
cos sends its process SIGTERM,
which types nothing,
so no dialog that opens meanwhile can take it (only while its prompt,
read again first,
is still empty,
and then,
read last,
that process is its pane's foreground,
still the one cos found,
and Claude Code still registers it,
idle,
with the conversation cos found,
so a `/resume` there since gets none),
then,
once strong evidence shows its end within 30 s (`ps` reading its pid gone or another process's start;
or,
while `ps` cannot be read,
its registry entry absent,
its `stat` raising `FileNotFoundError`,
and its pane on its shell or its block one Rex itself no longer finds,
by a not-found reply naming that block (any other error, a not-found naming another target, or a reply that is no JSON object tells nothing),
for a lead,
chief or asker alike,
never by a `rex-agents` listing,
which can lag Rex,
and a block Rex cannot read is neither,
both together),
only then marks its conversation as a clean exit marks it,
since SIGTERM's end is no clean one,
so `cos revive --auto` leaves it to the move;
it tells its PRs nothing,
as after an unclean exit,
so a wake it holds waits for the resumed session,
whose `SessionStart` hook gets it again in the same conversation (session hooks, above),
unless an earlier delivery already marked that wake started (the delivery resumed a session with it, or a session start printed it once): then that hook prints nothing and the wake keeps the acknowledgement timer that delivery armed;
or for the take of a copy's branch below, which is offered it, else its acknowledgement timeout hands it on;
then copies the transcript, and the directory of the same name beside it, into the next account that is not capped, under the same project directory;
the original stays as it was.
A registry entry gone alone, or a pane alone, is weak evidence, and a registry entry whose `stat` fails otherwise (a permission, a link loop) is unknown: neither shows its end;
`ps` reading its process still there shows it runs, whatever else shows, and cos reads `ps` once more after any other evidence, just before the mark, so `ps` reading it again vetoes the move: nothing is marked, copied or resumed, and you get one pop-up.
`ps` gets only what is left of the 30 s, its last read too, the 30 s are checked again just before the mark, and a sign read once they are up shows nothing, so nothing moves.
When no strong evidence shows its end within 30 s, cos marks, copies and resumes nothing and pops you up once; the cap stays recorded, so no pass stops it again for that cap.
A lead or chief whose prompt holds text,
a draft or the `continue` Claude Code may leave there once its usage-cap dialog closes,
which cos cannot tell apart,
or whose prompt cos cannot read,
gets no SIGTERM: you get one pop-up per cap naming its pane,
to send or clear what it holds,
which neither the pop-up nor the pass's output quotes,
and a later pass moves it once its prompt is empty.
A lead or chief whose copy would overwrite a file there that holds what the original does not,
its transcript or one in that directory (one that is the original's first bytes, as an earlier copy is, is overwritten; a file named as that directory is no part of the conversation and is never copied),
or whose transcript,
that directory or anything in it is a link,
which cos never follows,
or whose transcript is gone or not a regular file,
is not moved: it gets no SIGTERM,
and you get one pop-up per cap naming the file or the link.
cos checks again just before it copies,
then writes each file beside its place and puts it there only while that place is as the check found it: one absent is linked in only while still absent,
one there is replaced only while it keeps its size and is still the original's first bytes,
and one that is the original byte for byte is left as it is.
So a file written or grown there meanwhile is never overwritten: the copy stops and you get a pop-up; the known limits at the end of this section say where a concurrent writer still wins, since Claude Code takes no lock cos can hold.
cos reads a dialog only as the menu its pane's screen ends with: its heading, then each of its rows, with `❯` on one at most and nothing after them but its footer, each line read past its indent.
The copy dialog below ends with `Enter to confirm · Esc to exit`, the others with `Enter to confirm · Esc to cancel`.
An earlier menu above it, a heading that wrapped, a row missing or a second `❯` reads as no dialog, so it gets no key.
A capped session whose pane shows Claude Code's usage-cap dialog (`What do you want to do?`) gets Esc alone,
the dialog's cancel,
which stops and waits as `1. Stop and wait for limit to reset` does and picks no row,
whatever row its cursor is on and whatever order its rows are in,
while its pane's foreground is still that session's process and Claude Code registers it with the conversation cos found,
not waiting for a permission prompt (a key would answer one behind a stale frame of the dialog);
cos never moves that dialog's cursor, types no digit and never presses Enter there, so neither a stale frame, a cursor you moved, nor rows that reorder as the key lands can pick `Add funds`.
A digit would confirm whichever row holds its number at that instant, and with the feature flag `tengu_jade_anvil_4` on the extra-usage row comes first and the order can change while the dialog shows.
Claude Code 2.1.337's bundle binds Esc on that dialog to the dialog's own cancel, which logs and closes it as `Stop and wait` does, not to the picker inside it; a probe pane saw Esc take that path, from its Copy row, on the copy dialog below, which is built the same way.
Nothing ran live on the usage-cap dialog itself.
With `tengu_jade_anvil_4` on, its rows come in another order, which cos does not read as that dialog, so it gets no key.
Once a capture of its pane reads and shows the dialog gone the pass says it answered it, and its idle 2 minutes count from then, so a later pass moves it; a dialog still showing 30 s after the Esc, or a pane no capture reads by then, gets no further key that pass, and the pass says which.
A conversation that runs in more than one pane (a chief joined from two, its panes counted across every session the pass finds, a ledger and a link to it as one),
capped in any of them,
is not moved: each pane would resume it,
so you get one pop-up per cap naming its panes,
and once all but one are closed a pass moves it.
A resumed session is moved only once the Claude Code cos resumed runs on its new account,
its registry there idle,
busy or shell,
never waiting (on a dialog or a prompt, whatever an older frame shows),
with its prompt the last thing on its screen,
read from its pane for up to 30 s: below it only its footer,
each line blank or indented as Claude Code draws it,
one numbered status line (`1. Review queue · idle`) included,
since cos types nothing there,
but a `❯` row,
two or more numbered rows,
or a menu's footer (`Enter to confirm · Esc to cancel`) read as a menu,
there and in the draft check before the stop,
so a shell's echo or a menu's heading below a prompt an earlier screen left keeps it pending;
it is never moved while either copy dialog below shows;
cos reads its pane and registry so once more after it writes the move to the ledger, and again after it reads any transcript that read names, right before it says moved, which must show the same conversation running, so a dialog its process reopened meanwhile keeps it pending;
only then does a lead's task get its `failover:` line,
ending with its move's key (`move <hash of the cap's uuid and the session id>`),
kept in `failover.json` by the same save that ends the session's pending entry,
then sent each pass until the ledger takes it,
and dropped unsent once the ledger's events hold a line from `failover` on that task with that key,
so a move says it once and another move's line that reads alike is no receipt for it;
a pass that cannot read those events sends none.
That Claude Code is pinned by its pid and start,
with its pane,
only once ps reads it and Claude Code under the new account registers it with the conversation moved: a lead's pane is the one `rex-agents` lists for its lead,
never the one it left,
whose Claude Code registers that conversation or a copy's branch,
so a worker that only shares the lead's label and owner,
or one whose process or registry cannot be read,
is never taken,
and the session stays pending;
a chief's is found as below.
It is pending in `failover.json` from just before its resume launches, so a pass that dies after the launch, a resume whose reply is lost, or a chief that comes back after its 30 s, leaves it to a later pass, and each pass reads its pane again;
a session pending so is not moved again until that resolves.
A pane Rex cannot read, a process ps cannot read, one that runs none yet, or a shell in front of the pinned Claude Code while ps says it still runs decides nothing: its session stays pending, with no key, no hold and no answer to its ask.
A pane that runs another Claude Code than the pinned one is left alone once one pop-up told you, with no key and no ask.
One still pending a day after its resume pops you up once, naming it, its ledger and its ask, and cos stops watching it, unless a write it needs (`account=`, `held_until=`) failed that pass: what cos owes on your decision is kept until it is done.
Claude Code may show its account-copy dialog there instead, `This session belongs to another account`, or its confirmation, `Copy this session to <login>?`: copying a session shares its conversation's history, including the files Claude read, with the new account, which is yours to decide.
The pass then files one ask to you per ledger (`ledger ask - <text> --to human --as failover --key failover-copy:<hash of the sessions' ids, accounts and caps>`, options `wait` then `copy`, so the one `cos queue` recommends and Enter takes is `wait`;
sessions on two ledgers make two asks in one pass, each put to you by its own ledger's asker),
naming each session that showed it in that pass (a lead by name, task and PR, once its PR can be read, a chief as `<ledger> chief`),
once Claude Code under the new account registers its pinned process with the conversation moved,
which its copy dialog shows before any branch,
with its accounts and its reset,
saying that cos copies nothing: on `copy` it pops you up with each one's pane and the keys to press there,
and moves each once it runs there;
any other answer, a bare approve or a reject included, closes them until the account each left resets, and `cos revive` then resumes each there.
The pass says `<name>: waits on the human's copy decision (ask #<n>)`.
Each lead's task is read again just before the ask: one whose task has another lead or owner than at the move by then is dropped, asked nothing.
The asker puts it to you; while that ledger's asker is down, cannot be read, or runs on a capped account (the one `asker.json` records, else its chief's), each pass pops you up about an ask you have not decided, naming the ledger and the ask, until one pop-up went.
Only your own decision acts: an ask anyone else answers, the chief marking it a duplicate say, is filed once more for its sessions alone, then no more, and no key goes; a session that then runs on its new account is still moved.
Each pass reads your decision from the ledger.
cos presses no key for a copy.
On an approve with `copy`,
each session the ask named gets one pop-up while Claude Code registers its pinned process there with the conversation moved and then a fresh read of its pane shows its copy dialog or its confirmation,
the copy it asks for saved as expected only then,
and both read so again just before the pop-up,
so that copy's branch takes the task and PR: its name,
its task and the PR its ask named,
its ledger,
the account it goes to,
the ask,
its pane,
and the rows to pick there,
`Copy to ... and continue`,
then `Continue`;
a pop-up that fails is tried again on the next pass.
`ledger decide` closed the ask with your answer, so cos writes no answer to it.
Once the session runs there, as the new conversation Claude Code branches it into, the pass records the move as above, whether or not you decided first.
Claude Code may register the copy's session id late: a copied lead whose pane's Claude Code still registers the id it was copied from stays pending, for up to 2 minutes from the first pass that sees that copy run, each dialog its pane shows starting that over, then is moved as is.
A lead's task then follows that conversation, the first session id other than the one moved that the pinned Claude Code registers under the new account, read each pass and pinned then, nothing following while it still names the conversation moved.
A conversation other than the one moved is pinned,
or taken by a rebind,
only as a copy's branch,
the first one too: its transcript,
the one regular file of that name in any project directory under the new account (Claude Code may file a copy under another one than the moved transcript's),
counted by device and inode,
so a link to it or to its directory is that file again and a directory of that name is none,
two or more keeping it pending,
whichever holds the cap,
holds the cap record the move was for,
a JSON record whose uuid is the cap's and that reads as a usage cap,
as a copy's history does (a copy's branch ends with the cap it copied) and no other conversation's;
a line that only quotes that uuid is none, so a `/resume` of another task's conversation takes nothing.
Nor is one cos knows: one with a transcript in any project directory there before the move, or a branch pinned before, so an earlier copy takes nothing.
A lead whose new account's project directories cos cannot list gets no SIGTERM, and the pass says why.
While the transcript of a conversation it newly sees does not tell (none cos can read, an empty one, one whose last line has no newline yet, or a cap record whose uuid is no string), the move waits with no write, and so does a rebind.
The task follows whenever that id differs from the one moved or from the one its rex-agents record names,
set up when the move is first confirmed,
or,
for a copy's branch,
on the pass that first sees it run,
its ledger read or not,
for the conversation registered then,
and saved with it,
before `account=` is written,
so a failed write holds it back no more,
and neither a retry of that write nor a pass after one that died in it sets one up for a conversation the process ran since;
the read after that write pins again, so a copy Claude Code registered during the write is pinned before the pass says moved, and a copy dialog that read shows counts as an opening, saved before the pass goes on.
A later copy's branch replaces that pin and its rebind only once the moved conversation's own copy dialog opened since the last branch was pinned, Claude Code registering its pinned process there, one branch per opening; a usage-cap menu, or another conversation's dialog, is no opening.
A move that ends with a copy dialog opened since its last branch leaves its rebind expecting a copy: it waits while the registry names the conversation moved or the branch pinned,
or cannot be read,
taking nothing and dropping nothing,
takes the first branch it names that cos does not know,
and the task and PR follow that branch.
While the move is pending, a rebind waits on any change of conversation, which the move's pin decides.
While a later move of that session is pending and expects a copy, its earlier rebind takes nothing while the registry cannot be read or names the branch pinned.
After it, once that process registers another than the pinned one, or a first one that is no copy (a `/resume` there), the rebind stops, with no task write and no PR take, and you get one pop-up.
A later wait whose Esc went, or whose session had closed, stops that rebind before its hold, on the pass that holds it too.
For the PR its lead has (recorded on its task, else the one GitHub has from its branch, `effects.lead_pr`),
once its rex-agents record names that conversation,
the one tie between the copy and the worker cos resumed,
it takes the PR's wakes (`PR.subscribe` with `take`, which applies to a session the PR lists already),
read back from the PR's owner (`PR.get`),
so its WAKEs and the PR's end notice reach it;
the conversation it left gets no `PR.decline`: the take makes the new one the PR's owner.
Then it becomes the task's `lead_conversation` (`identities.remember_worker`, as `cos start` records it, only while that record still names it, with `owner` untouched), so `cos close` and `cos revive` find it.
Just before the first of those writes, cos reads that process's registry again: unless it shows that process running that conversation, nothing is written that pass, so a `/resume` meanwhile, an exit, or an entry cos cannot read writes nothing, and the rebind waits.
Before each step that writes, a retry included, its transcript is read again as above: while it shows no copy (a second file of its id there since, say), nothing is written.
Until all of that is done, `failover.json` keeps it under `rebind`, and each pass takes each step left and prints why it waits: a record rex-agents has not rewritten yet, a PR that cannot be read, a refusal from Restate or a take it did not apply, or a failed `ledger set`.
It is dropped once done, once the task closes, or once the task has another lead or owner than at the move, read again just before each take; a day after the move, still not done, it pops you up once, naming the task and what is stale, and cos keeps trying.
Any other decision, a bare approve or a reject included, gets Esc alone on each pass that finds either copy dialog, whatever row the cursor is on, drawn or not: on the confirmation Esc goes back to the copy dialog, which then gets Esc too, and on the copy dialog Esc exits Claude Code;
neither ever copies (seen on 2.1.337 in a probe pane, armed or not, from any row).
The session stays closed,
and `cos revive --auto` resumes it on the account it left once that resets,
a lead by its task's `held_until=<reset>` (with `account=` the account it left),
written only while its task has the lead and owner it had at the move,
a chief by `held` in its `chief.json`,
written only while that names the conversation cos moved (see Revive on demand);
a task given to another lead, or a ledger another chief conversation took, meanwhile gets no hold.
Before each Esc cos reads the pane, every half second for up to 30 s, until it shows the dialog the Esc goes to; a screen it cannot read shows nothing.
Then it checks the pinned Claude Code process is its pane's foreground and registered under the new account as Claude Code 2.1.337 registers one on either copy dialog: the conversation moved, `status: waiting`, `waitingFor: dialog open`.
One waiting for anything else, a permission prompt behind a stale screen say, gets no key and no ask.
Then it reads the pane again, which must still show that dialog, then sends the Esc, with nothing in between.
cos sends no other key to either copy dialog.
An Esc that stops short, a check failing or the pane not showing its dialog in time, sends no further key that pass, and the next pass tries again.
A session whose copy dialog showed and whose pane then runs no Claude Code is left alone,
unless the decision on its ask cannot be read,
when it waits for it,
and an ask still open once none of its sessions waits is answered with what cos did,
a line per session,
each kept in `failover.json` from the save that ends that session's pending entry and sent again each pass until the ledger takes it.
A `ledger set` a step needs that fails, `account=` on a move or `held_until=` on a wait, keeps the session pending, so the next pass tries it again; the pass says moved only once `account=` is set and a read after it still finds the session running there.
`account=` is written only while the task has the lead and owner it had at the move: a task given to another lead meanwhile is said moved, its task left as it was, with no take and no rebind.
A lead then resumes with `rex-agents resume --env CLAUDE_CONFIG_DIR=<dir>` (an empty value for the default, with no `CLAUDE_CONFIG_DIR` in rex-agents' own environment), and its task gets `account=<dir>` and a `failover:` line.
A chief gets `cd <cwd> && env CLAUDE_CONFIG_DIR=<dir> COS_CHIEF_PROMPT="<why>" LEDGER_DIR=<ledger> cos chief <its flags> --resume <id>` (`env -u CLAUDE_CONFIG_DIR` for the default) run as the command of a new Rex session labelled with its ledger's name,
in its directory (`rex new <its ledger's name> --interactive --keep-open -c <cwd> --json -- env COS_CHIEF_REVIVE=1 zsh -c <line>`, as `cos revive --auto` reopens a chief),
so nothing is typed into any pane and its old pane stays as it is,
under its ledger's `chief.reopen.lock`,
so `chief.json` records its new account and its new pane,
which cos then reads only from the one live process,
by pid and start,
that `chief.json` records in the Rex session the launch's `--json` reply named,
read in one inspection of that session (one that does not list its windows, their layers and their blocks, as lists of objects, each block with a non-empty id, decides nothing that pass, the windows it lists well included),
so a process recorded in a block outside it never counts,
whatever Rex reads of that block,
once it runs on that account and Claude Code there registers it with its conversation,
and only while that process is its pane's foreground,
so neither a chief restarted meanwhile elsewhere nor a second one joined in that session is read as the one reopened,
and a process `chief.json` records there that `ps` cannot read,
or one `ps` reads running that `chief.json` records with no start (`cos chief` records none when its own `ps` fails),
counts as one that may run,
so neither it nor one beside it is adopted until `ps` reads it against a recorded start,
while one `ps` reads gone drops out whatever start `chief.json` records;
its flags (`--model`, `--settings`, ...)
are those `chief.json` records, less the ones that name its conversation and `--` with what follows it; a chief launched before cos recorded them gets none.
`ledger say` takes only a task, so a chief's move is a line in the `cos serve` log, not on its ledger.
A lead resumes as `cos revive --auto` resumes one,
and cos closes its old pane only when it is a husk (a bare shell with no agent status records, as Rex leaves one after a restart),
as `cos revive` does: any other pane Rex still has once its process ended (another process in that block, or one Rex cannot read) stays as it is,
and you get one pop-up naming it,
by Rex's own read of that block once the resume ran,
whether it failed or not: still open (a husk its placement did not close too),
or that Rex cannot read it.
A resume `rex-agents` refuses while a pane it lists runs the lead counts only once cos finds the lead's new pane, never the one it left, whose label outlives it: until then it fails with the pop-up, and the lead stays pending, so a later pass that finds that pane moves it.
A session whose end nothing shows within 30 s of its SIGTERM, a transcript copy that fails, a Rex session Rex does not open, a chief not back within 30 s and a resume that fails each pop you up, with the exact command when one is left to run.
A lead runs without Remote Control (Stale sessions), and a chief's comes back by itself once it is resumed.
A session stays on its new account after the old one resets: a move rebuilds its prompt cache, so it moves again only when its new account caps.
The two accounts are different organizations, so Claude Code drops the earlier thinking on resume ("Claude can't use thinking from another organization") and the first turn after a move rebuilds the cache.
When every account is capped, nothing moves, and you get one pop-up per earliest reset, naming that reset, its account and how many sessions wait.
`cos serve` runs it each minute on every machine unless `cos machine --write --auto-failover off` (read each minute, so with no restart) or `COS_AUTO_FAILOVER=0` in its environment switches it off.
While `rex-agents status --all` fails, a pass reads no pane and exits 1, but still pops you up about an ask, sends the answers and `failover:` lines it keeps and, with `--dry-run`, previews.
`cos failover` alone runs one pass and prints it;
`--dry-run` reads its record and prints what it would do,
writing nothing: each capped session's move,
each pending session's next step by its ask (read from its ledger, its pane unread: on your copy, the pop-up it would send, or that it waits for your copy once that went, then the move once it runs there),
each rebind still to do,
each answer still to send that no pending session waits on,
and each `failover:` line the ledger's events do not hold yet,
or that the line would wait while those events cannot be read.
`<state root>/.sessions/failover.json` holds each capped account's reset,
the cap records cos acted on (a copy's branch ends with the same record, so it counts for no account),
the reset last popped up,
each session pending from its resume,
with when it resumed,
its ask,
whether its copy pop-up went,
whether a dialog opened since its resume and its copy dialog since its last branch,
the PR its ask named,
a chief's Rex session as its launch named it,
the block of the pane it left,
never read as its pane after (cos takes no step on an entry an earlier cos wrote without it: each pass says so in one line, and the day's pop-up lets it go),
the conversations a copy's branch may not be (one with a transcript in a project directory there before the move, or pinned before),
the answers and `failover:` lines still to send,
and the caps you were popped up about,
for a conversation's panes,
for a file its copy would overwrite,
or for what its prompt holds.
Known gaps: a session resumed on an account whose `settings.json` lacks Rex's SessionStart hook runs without `REX_BLOCK`, and a session under a config dir that is no account (a `COS_LEAD_CONFIG` outside `~/.claude-*`) is not watched.
Known limits, each its trigger and what you see:

- Another writer on the copy's files while it runs (a destination held open, replaced while cos compares it, a source rewritten in place, a link planted or swapped in): the moved session lacks the turns written meanwhile, or holds a file cos never compared.
  So does a copy's transcript replaced, or a second one of its id added, between the rebind's read of it and the write that read allowed (its PR take, its `lead_conversation`), or between that read's count of its file and its open: the write goes through on what the read showed.
- The usage-cap dialog's Esc, read from Claude Code's bundle and not run live there: if another live prompt takes it first (a survey question, say), the dialog stays and each pass says so;
  a frame of it left over a live prompt gives that prompt the Esc, which cancels what Esc cancels there (an automatic continue, say).
- A copy made entirely within cos's `account=` write, after an earlier copy's branch was pinned: cos never saw its dialog open, so its task and PR do not follow that copy, since adopting a copy unseen would also adopt a `/resume` of the earlier one.
- A copy whose lead's rex-agents record is rewritten late, or never: the PR's wakes, like its task, stay with the conversation it left until that record names the copy; a day after the move you get one pop-up naming the task.
- A fork made after the move that shares the lead's label and owner and whose history carries the cap record the move was for, while the lead cos resumed sits unlisted on its copy dialog: the fork can get `account=` and the "moved" line while the real lead waits on that dialog;
  the PR's wakes and `lead_conversation` wait for the lead's rex-agents record to name the conversation pinned.
- A `/resume` in the copy's process while a rebind's PR take looks up the copy's Reason address, after cos's last read of that process's registry: the take goes to the conversation the process left, and the task follows it there.
  A rewrite of the lead's rex-agents record while the rebind looks up its PR, after cos read that record: the PR's wakes move while `lead_conversation` does not, and the rebind waits on that record, with its pop-up a day after the move.
- A pending entry an earlier build of this branch wrote, with no `old` (no machine ran those builds): cos takes no step on it, but its saved rebind can still take the PR and write `lead_conversation`, and an open ask on it still gets its pop-up.
- A copy whose transcript drops the cap record's uuid, which the branch test assumes Claude Code keeps (the copies tested here keep it): the session is moved, and its task and PR stay with the conversation moved.
  So does a copy whose transcript, when cos reads it, ends on a whole line before the cap record.
- A reopened chief whose `cos chief` never records a live process for its conversation in `chief.json` on its new account,
  in the Rex session its launch named,
  one beside which `chief.json` records a second live process in that session,
  or one `ps` cannot read or that runs recorded with no start,
  whose process Claude Code there never registers with that conversation,
  or whose launch reply Rex lost: cos has no pane to read,
  so it stays pending until the day's pop-up.
- A chief you bring up by hand on its new account, as the pop-up says, after Rex refused its `rex new`: cos has no Rex session to read it in, so it is not adopted, its copy dialog gets no ask, and it stays pending until the day's pop-up.
- A Rex reply for the chief's pane that is JSON but no object (`[42]`, say), read as a capped asker moves: cos has stopped the asker, opens no fresh one, and the pass ends there with no pop-up, so the ledger has no asker;
  `cos revive --auto` reopens it beside its chief once Rex reads that pane as a session again (it meets the same reply until then), or run `cos asker` there by hand.
- An ask whose `ledger ask` committed but whose reply was lost, retried once its task names another PR: the ledger hands back the first ask, which names the first PR, and the pop-up on your copy names the later one.
- A cap record with no uuid, or one that is no string: a copy of its session is never confirmed as one, so it stays pending until the day's pop-up; two moves of one session on cap records with no uuid share one `failover:` line key, so the second move's line is never said.
- A session whose end no strong evidence shows within 30 s of its SIGTERM: cos never signals it again for that cap, since a SIGTERM each pass to a process that outlived one is worse;
  you get the one pop-up;
  a lead or chief that ended later is resumed by `cos revive --auto` on the account it hit, and moves on its next cap there, while an asker that ended later gets a fresh asker from `cos revive --auto` on the next account that is not capped.
- `cos machine --write --auto-revive off` (or `COS_AUTO_REVIVE=0`): failover's hold after your wait and the resume of a lead or chief whose end showed only after its 30 s both run through `cos revive --auto`,
  so such a session stays closed until you run `cos revive --auto` yourself (plain `cos revive` reopens no chief, and refuses a held lead until its reset),
  save a chief whose end showed late,
  which `cos revive --auto` reopens only once a lead wrote to it since: run `cos chief` in its repo,
  which resumes it on the account it ran on.
  With `cos machine --write --auto-chief-revive off`, auto-revive on or off, `cos revive --auto` reopens no chief at all, held or not, so such a chief stays closed until you reopen it: run `cos chief` in its repo for one whose end showed late;
  for one held after your wait,
  once its reset passed,
  run `CLAUDE_CONFIG_DIR=<dir> cos chief --resume <id>` there,
  with `<dir>` the `config` in its `chief.json`'s `held` (`env -u CLAUDE_CONFIG_DIR cos chief --resume <id>` when that is null, the default account),
  since bare `cos chief` resumes it on the account `chief.json` last recorded,
  the one you declined.
- A Rex read of a SIGTERM's end (its pane's shell, its block) still running when its 30 s are up: the pass, and the lock it holds, wait until Rex answers or its call times out, and its late answer counts for nothing; `ps` gets only what is left of the 30 s.
- Text typed into a capped session's prompt in the instant between cos's last read of it and its SIGTERM: it is lost with the session, and the resumed session's prompt is empty.
- The same conversation resumed in another pane between cos's SIGTERM and its own resume: cos still marks the conversation ended and resumes it on the next account, so two sessions run it until you close one.
- A dialog that changes between cos's last read and its Esc: the Esc lands on what is there then, which exits Claude Code or cancels; cos never sends Enter.
- A lead's old pane that Rex still has once its process ended and that is no husk (another process in that block, or one Rex cannot read): cos does not close it,
  and rex-agents refuses to resume a lead while a pane carries its label (`already has a Rex pane`),
  so you get the pop-up naming that pane with the line to run once you closed it,
  a resume rex-agents reads as live by that pane alone included;
  no pass takes that pane for the one the lead resumed in.
- A program that takes over a lead's husk pane between cos's read of it as a husk and its close inside rex-agents' placement: the pane closes with that program in it, as `cos revive --auto` closes a husk the same way (`effects.resume_placed`);
  passing no pane instead would fail every move whose old pane Rex left as a husk, since rex-agents refuses a resume beside its label.
- A resume whose reply `rex-agents` lost, which it then read as live, and whose new pane the listing right after does not show: you get the pop-up saying its resume failed, since cos could not verify the pane it resumed in, with the line to run, though it runs;
  it stays pending, and a later pass moves it.
- A dialog that opens in a pane after `cos restart-stale`,
  `restart-me` or the doorbell last read it,
  as on main: a chief's `/exit` and reopen line,
  a lead's `/restart`,
  and the doorbell's ring in an agy chief's pane that a Claude Code took over each still end with Enter,
  which that dialog's cursor row takes (`Add funds` on a usage-cap dialog, or `Continue` on a copy confirmation, when the cursor is there; failover types none of them: it stops a session by SIGTERM, and reopens a chief in a Rex session of its own).

**Lead activity.** `cos board` and `cos queue` read each live lead's pane state from Rex (`rex block call ... program_status`: the record the agent reports with OSC 7501), once per pane.
A working pane is hung when it has had no Rex status update for `COS_HUNG_MIN` minutes (30): its newest report, root or child, arrived that long ago.
A record's `updated_at` is when its last report arrived; it does not track progress.
`cos board` shows the state as `worker=<state>` and a waiting lead's prompt on its row; `cos queue` lists a lead whose pane waits on a prompt first.

**The inbox.** A lead sends each `QUESTION:`, `DONE:` or `FAILED:` with `cos tell`, which leaves it in `ledger inbox` (`ledger ask - "<lead>: <message>" --to driver`), so its parent, or a session that opens the ledger after it ends, reads it there.
`cos tell` then rings the ledger's live chief at the Reason address it has at that moment, never the address `cos start` gave the lead, so a parent that restarts with a new address still gets its leads' messages.
When no live chief is reached, the lead also sends the message to you with `notify: true`.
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
it names its review places,
the lead's transcript shows a fresh-context `Agent` call after that SHA was committed,
the evidence carries each rule the brief check marked UNASKED (Rules list, below) and the head had an independent review or the chief's waiver (below),
then a `brief check: <subagent_type> <file>:<line>` line (or `unverified: brief check: <why>` when it cannot read the transcript or the commit here),
an `independent review: <teammate> <thread> (<model>) at <sha7>` or `review waived by <actor>: <reason>` line,
one `consult: <teammate> <thread>: <outcome>` line per teammate consult the lead lists in `consults` (`unverified: consult: …`, with the outcome, when this machine's teammate log has no answer to the task on that thread),
a `rules: <n> asked, <m> unasked` line and one `unasked: <id> (<decision>): <rule>` line per UNASKED rule (or `unverified: rules: <task>'s terms predate the rules list`),
one `review: <where>: <why>` line per place and one `unproven: <risk>` line per open risk;
else one line per problem.
The commit time is the mark because leads change code through Bash and scripts as often as through `Edit`: any change that reaches the head moves it, so a fix after the brief check needs another check, after each review round too.

**Rules list.** A behaviour rule a lead invents must not reach your merge looking like the spec.
The brief check writes `.cos/brief-check/<head>.md` in the worktree at every head: a `# sha: <head>` line,
then `## Rules`,
one line per behaviour rule the PR's whole diff against its base adds or changes,
so a maintenance push keeps an earlier commit's rules,
`- R<n>: <rule> | asked by: "<the brief or ticket line>"` or `- R<n>: <rule> | UNASKED`;
`## Writers`, each writer of a stored field or state transition whose meaning changed;
and `## Deleting paths`, the inputs that reach each path that deletes or overwrites data, with `(none)` in a section that has nothing.
An `asked by` quotes the original brief or ticket, or a decision the chief or you gave, never the lead's own words, which a recovered brief carries too.
The lead carries each UNASKED rule into the evidence's `rules` by its id,
`{"id": "R2", "rule": "<text>", "decision": "<d>"}`,
its decision `asked <item>` (a product rule it asked its chief),
`assumption` (a mechanism choice, listed under its assumptions too) or `removed` (taken out of the diff, the brief check run again).
`cos evidence` fails when that file is missing at the head,
names another head,
lacks one of the three headers,
is not UTF-8,
holds a second `## Rules` heading,
opens with another one or follows Rules with one other than `## Writers` (headings read with trailing ASCII blanks stripped, in any locale),
holds no line under `## Rules`,
a Rules line of another shape (an `asked by` that quotes nothing, a control character but tab anywhere in it (a NUL or a terminal escape), or rule text or a citation with no visible character, such as blanks or a zero-width space alone) or one id on two lines,
and when the evidence's `rules` hold an id twice,
lack an UNASKED rule's id or mark it `removed` while the head's brief check still names it;
it matches by id, never by text, so a brief check that rewords a rule keeps its entry.
It reads the Writers and Deleting paths sections' headers alone, not what they say.
It holds a lead to the file and the evidence's `rules` only when its terms file, `<brief>.terms.md` as `cos start` writes it, names `.cos/brief-check/`; a lead started before the rules list passes with `unverified: rules: <task>'s terms predate the rules list`, whatever its evidence's `rules` hold.
The asker's merge question lists the UNASKED rules of the head's brief check ([The asker](#the-asker)).

**Independent review.** Every PR head needs a review by another model family than its lead's, which `cos evidence` reads from this machine's teammate log, not from the lead's word.
Only a reviewer reviews: a teammate named `reviewer` or `reviewer-<x>` (a codex lead asks `reviewer-claude`, say), so an answer from `design-advisor` or `optimizer` is no review.
A reviewer's `consults` entry counts when that teammate's `requests.jsonl` here holds an `answered` record on its thread from the task,
whose `model` is of another family than the task's,
and whose `head`,
the asker's worktree `HEAD` that `cos teammate ask` logs,
is the PR head or an earlier commit whose change the head keeps through merges of the PR's base commit (`baseRefOid`) alone.
A family is `claude`, `gpt` or `gemini`, a model ID's first `-` segment; a task whose `model` names none, as an alias such as `opus` does, takes its `harness`'s (`claude`, `codex` as `gpt`, and `agy` as `gemini` when it runs a gemini model); an unknown family on either side never counts.
An earlier commit counts by the rule a standing approval survives by ([The asker](#the-asker); `cos merge-verified --covers`): each commit after it on the head's first-parent line a merge whose second parent is in the base commit,
and what the head lands on the base commit git's merge of that earlier commit with it,
so a merge of the base keeps the review,
a conflict beside the change resolved keeping both included,
while a commit of the lead's own,
a merge that resolves a conflict any other way or edits anything else,
a merge of another branch and a rebase each need another,
as does a reviewed commit missing from the worktree.
A git failure judging it, a base commit missing from the worktree say, or a head whose merge with the base commit conflicts, fails the evidence with `independent review: could not judge the answer at <sha7>: <git's line>`, which `cos merge-verified` waits on rather than lapsing.
Run by `cos merge-verified`, it judges that rule in the merger's own repo of what it fetched from GitHub (`COS_VERIFY_REPO`), not the worktree's.
A teammate on another machine logs its answers there, so its consult stays unverified here and does not count; nor does a review the lead ran itself, or an answer logged before `model` and `head` were.
The chief waives the review for a small change, a doc-only one say, with `ledger set <task> review_waived="<reason>"`: `cos evidence` prints `review waived by driver: <reason>`, and `cos queue` and the merge question lead the PR's title with `[review waived: <reason>]`.
`cos evidence --strict <head> <PR URL> <base> <task>`, which `cos merge-verified` runs, takes no waiver: it passes only on a reviewer's answer, so the human, not cos, merges a PR whose review was waived.
It judges an answer at an earlier head against `<base>`, the 40-hex base tip the merger fetched, not GitHub's `baseRefOid`.
It judges only that whole head and PR: a task naming another PR, or GitHub reading another head, fails first with `pr: the task's is <url>, not <PR URL>` or `head: GitHub reads <sha>, not <head>`.
Evidence whose `sha` is short of that whole head, of any length, fails too, `sha: evidence at <sha>, not at the whole PR head <head>, which --strict takes alone`, so `cos merge-verified` lapses on it.
`cos evidence` reads the evidence file once and judges every field from that read, so a file replaced while it reads GitHub lends it nothing.
A waiver is refused when an actor other than `driver` set it last (`driver` is the ledger's actor when `LEDGER_AS` is unset, as `cos chief` leaves it unless its shell exports one, while a lead runs as its task, and `cos start` refuses a lead named `driver`) or its reason is blank.
Known limits: the ledger's actor is self-declared (`--as`), so a lead could forge the chief's waiver, as it could any ledger field;
a waiver covers the task, so every later head passes on it until the chief clears it;
`cos queue` labels any `review_waived` field, a lead's or a blank one too, and only `cos evidence` checks who set it and its reason;
a task named `driver` from before `cos start` refused the name could waive as the chief (no ledger on this machine holds one);
any local process can write the teammate log, which is cos's record, not the lead's evidence;
a reviewer that declines to review is still logged `answered`;
the logged `head` is the asker's checkout, not the copy or diff the reviewer read;
a PR retargeted to another base keeps a review of its exact head;
the merge replay runs any merge driver the lead's repo configures, as any git command in that worktree runs its config;
and a read-only object store refuses a clean base merge.

**Local check.** A task's `check` field, set by `cos start --check "<cmd>"`, holds the repo's one CI check, such as `make test` in cos.
The lead commits, then runs `cos verify` before every push, so CI need not run on each one: GitHub Actions minutes on a private repo run out.
`cos verify` is the installed cos and the runner at the tip of the default branch, never the lead's branch, so no commit of the lead's changes the code that judges its head.
The record it writes is a file the lead's own Unix user can write too (see the open risks).
It refuses a done or dropped task,
one with no check field and a dirty worktree,
fetches origin's default branch into a ref of its own as the base (writing no `FETCH_HEAD`),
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
checks that commit out with `git worktree add --detach` under `<state root>/verify/work/` for the check (and, when the base's tip has a `scripts/test.py`, that tip, the head's merge-base with it and the merged commit again, one checkout per commit, for the listings),
with hooks and sparse checkout off,
runs the check there as `cos check` does,
in its own process group,
and removes every checkout after.
No git command of its own,
nor `ledger show`,
nor the check,
sees the caller's repository-local git variables (git's own list, `git rev-parse --local-env-vars`: `GIT_DIR`, `GIT_INDEX_FILE`, `GIT_SHALLOW_FILE` and the like) or `GIT_NAMESPACE`,
and replace objects are off,
so the commit checked out is the SHA recorded.
So a head that passes alone fails when the tip's changes break it once merged, as when main gained a PR after the head last ran its check; a head whose merge with the tip conflicts fails with no check run, `conflicts with <default>@<sha7>: <paths>`.
The base tip's own `scripts/test.py`,
run from its checkout beside the modules it imports,
so a branch that forked before the runner took `--list` is audited all the same,
names the units before the check runs (`scripts/test.py --list --root <tree>`): those of the merge-base's tree are required,
so a unit main gained after the branch forked is not required (the merged tree holds it, so it runs all the same),
and those of the merged tree,
listed in a checkout of its own so that nothing discovery writes reaches the check's,
must each print an `ok` line in the run;
it lists the tip's own tree too.
A head fails when the check exits non-zero,
moves HEAD or changes a tracked file (a file it writes that git does not track is its output),
leaves a checkout whose HEAD or status git cannot read or cannot start on (`could not read the checkout after the check: <the error>`),
no unit ran while the merge-base requires some,
a listed unit has no `ok` line (not run or failed),
a required unit is gone while the head's diff from the merge-base leaves its file alone,
and the tip's diff does too or the tip still lists it (dropped; one the tip no longer lists, whose file the tip's diff alone touches, is the tip's to drop),
or the base's runner cannot list a tree (`the base's runner could not list the merge-base's units: <its last stderr line>`, or the head's, or the base's);
a required unit whose file the diff changes or deletes is removed in diff, which passes, and `cos queue` names it on the PR's row and in the merge question.
A test the run skips prints `ok` like one that passes, so the record counts the tests every runner summary in the run's output skipped (`skipped`) and never judges them;
`cos queue` shows the count on the PR's row and in the merge question, and `cos evidence` on its verify line, beside the units removed in diff.
A base tip with no `scripts/test.py`, or one whose runner predates `--list` (it exits 2, its last line argparse's `<prog>: error: unrecognized arguments: --list ...`, as every base before `cos verify`), judges by the exit alone (`units: null`);
any other refusal, such as a helper's of `--list-classes`, fails the head.
The verdict is `<state root>/verify/<sha>.json`: `sha`, `base`, `default_branch`, `merge_base`, `merged`, `verifier` (`<version>@<commit>`), `command`, `exit`, `verdict`, `why`, `units`, `skipped`, `wall_s`, `load`, `log` and `at`.
`sha` is the head, the record's key, `base` the tip, `default_branch` its name, and `merged` the commit the check ran on (null on a conflict).
Beside it are its run's log, `<sha>.<attempt>.log` (the UTC time and the pid), which only that record names, so no rerun writes over it, and a run that publishes no record deletes its own;
and `<sha>.running`, whose `flock` a run holds while it runs at that SHA;
a marker no run locks, as a killed run leaves it, is no run, and a SHA with no marker reads `no record`, since a run makes its marker before its record.
A record passes only while no run holds its marker (a rerun reads `running`, whatever the record says, until it ends),
read under a shared lock on the marker that no run can take meanwhile,
and only when it is a pass throughout: verdict `pass`,
exit 0,
no why (an empty one reads `failed`),
and no unit not run or dropped.
`cos queue` takes the notes it shows from that same read, and ends a ready PR's row with `verified on <default>@<sha7>`, the record's tip, then `, <n> behind` while the lead worktree's `origin/<default>` is n > 0 commits past it;
the merge question leaves that note out, since n moves as origin does and a question that changes is asked again.
Keyed by the SHA alone,
a push leaves the record behind: `cos evidence` refuses a PR head with no passing record of the task's check (`verify: <why>; run cos verify`),
`cos merge-verified` waits on none or a run in progress,
read by itself or on `cos evidence`'s verify line,
and lapses on a failed one or one of another command,
and `cos queue` lists a ready PR at such a head as stalled,
`not verified at <sha7>: <why>`,
so the chief never asks it.
`cos check` still runs the check in the worktree itself and writes `.cos/check/<sha>.log`, for development and the canary; nothing reads that log as evidence.
A passing record proves the check passed on the lead's machine, a Mac, not on CI's Linux: a Linux-only break still shows only where Linux runs.
Open risks: a head whose runner prints a fake `ok` line passes (the diff shows it);
the record is a file the lead's own Unix user can write, so a lead that forges one on purpose passes;
the base is origin in the lead's repo config, which the lead can point elsewhere;
the base is origin's default branch, so a stacked PR is audited against it, not against the PR's own base;
a repo with no `origin/HEAD` is audited against origin's `main`, and refused when origin has none;
the default branch is the clone's cached `origin/HEAD`, so a remote whose default branch changed since is audited against the old one while it still exists;
two forks that share a head SHA share its record, so a pass under one's base runner passes the other's PR too, and with different checks each run replaces the other's record;
a SIGKILLed run leaves its worktrees under `<state root>/verify/work/` and its check's process group running, which a rerun at that SHA does not wait for, and records and their logs are never pruned, a replaced record's log included;
a base tip whose `scripts/test.py` is not cos's runner and does not refuse `--list` as argparse does lists whatever it prints, or fails to list, so every head fails;
the base tip's runner names the units for every open head, so a change on main to how it names them fails each head whose own runner still names them the old way until that head merges main;
a check that leaves a process in the background is judged on the output written by the time the check itself exits, and what that process writes later lands in the log unjudged, so `ok` lines it prints late fail the head;
a replace ref in the lead's repo reaches a unit that runs git itself, since `scripts/test.py` passes a unit only `PATH`, `LANG`, `LC_ALL`, `TMPDIR` and `COS_REQUIRE_DURABLE` (its `PASSED`), not `GIT_NO_REPLACE_OBJECTS`;
a check that reapplies sparse checkout in the verification worktree narrows it again, since that worktree inherits the lead's `core.sparseCheckout`;
a check that needs a git config the caller passes in `GIT_CONFIG_COUNT` or `GIT_CONFIG_PARAMETERS` (`git -c`) runs without it, since git lists both as repository-local;
the merge onto the tip reads the lead repo's `info/attributes` and global attributes file beside the tip's `.gitattributes`, and runs any merge driver the lead's repo configures;
a chief and `cos revive --auto` on one machine with different `COS_STATE` roots open the asker on different roots, so an asker the revive reopens reads the records under the revive service's root, not the chief's (both default to the same root);
a record stays a pass once the tip moves on, so a head verified on an older tip shows only as `n behind`, counted against the lead clone's last fetch of origin, not origin itself;
the record is written on the machine that runs `cos verify`, so a lead on another machine than the chief's leaves its PR stalled in that chief's `cos queue`.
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
`after=<task>` only keeps a PR from merging now until that task's PR reads merged, or the task is done or dropped: `cos queue` lists it, offering only a standing approval ([The asker](#the-asker)); it does not park a lead.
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
`cos distill` runs on Saturday and Sunday from 10:00 on the orchestrator, through `cos serve`, which runs a failed day again an hour later, 3 runs a day at most, and runs `cos improve decisions` before each.
It feeds the retros since its last good run (seven days back on the first run) to a headless Claude session on `cos prompt distill`,
which acts only on causes seen in several tasks and prepares one `distill-*` worktree per cause on this repo (`$COS_SRC`, default `~/Code/cos`) or `~/.claude`,
listed in `<date>.prs.jsonl`.
The session runs with `dontAsk` and an allowlist of commands without commit, push or PR creation.
`cos distill` then commits the edits in each listed branch's worktree, its title the subject, and pushes and opens the draft PRs itself: at most 3 per run, each at most 150 changed lines;
it refuses a branch holding a path with a part named like a secret (`.env*`, `*.pem`, `*.key`, `id_*`, `*credentials*`, `*secret*`, `.npmrc`, `.netrc`) or a file over 1 MB, and lists refused branches in the report.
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
A run that starts the session ends with a macOS notification of the PR links, or, when it opened none of the branches listed, `distill prepared N, opened 0:` and why each was refused.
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

`cos improve` measures the attention agents cost you, by hand for now but for `decisions`, which `cos serve` also runs each weekend.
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
`cos improve decisions [--weeks <n>]` reads every ledger under the state root and reports how often you took the chief's recommendation: an ask's first option, the one its question marks Recommended, and a ready PR's merge.
It writes `decisions/<ISO week>.json` for the last n ISO weeks (UTC, default 4, the current one partial), one group per decision kind and ledger with the agreement and its Wilson 95% interval, and prints one line per group.
A row is your decision on an ask or a ready PR (a note is none), one per item and head, and one per key for an ask with a key, since a question asked again would leak its answer.
Its class is agreed, other (another option), free text (a reason no option names), rejected, or unclear; agreement leaves unclear out of the denominator.
A decision is unclear when its ask has no options (its question offers plain Approve and Reject and recommends neither), when it approves with no reason or with an option id two options share (`cos queue --next` sends the id alone), or when its ask is not found.
Beside the class, `reversed` marks a later decision on the same key with another answer (class or option), and `later_lesson` a `lesson:` said on the task after it.
`saved` counts the agreed asks, the interrupts a predictor at that agreement would have saved; a merge is protected: reported, never treated as permission.
A Hold in the asker's question records nothing, so the merge figures cover recorded merges and send-backs only.
Protection and a false approve's consequence follow the item kind, so an ask whose option itself merges counts as an ask.
`saved` counts decisions, not whole dialogs you could have skipped.
It also scores two predictors on one chronological split (the oldest 80% of rows train, the rest test) into `decisions/holdout.json`: the baseline always takes the recommendation,
and the bucket predictor takes it when you agreed in its kind and ledger,
or its kind when that has under 5 rows,
with a Wilson lower bound of at least 0.5.
Each prints its guesses, the correct ones, false approves by consequence (merge or ask) and the interrupts saved.
Then it runs the bucket predictor in shadow mode: it appends to `decisions/shadow.jsonl` a guess for each row not yet in it, learned only from the rows decided before its ask was asked, so the asks of one dialog share one guess state.
One run at a time: a second waits for the first.
Nothing reads that file to act, nothing is approved for you, and no permission changes.
`cos serve` runs it on the orchestrator before each weekend `cos distill` run, so the weekly report and the guesses need no one; a guess, once recorded for a predictor version, is never rewritten.

### Suggestion box

Friction an agent hits in another repo's tooling, or a change it would propose there, goes in that repo's suggestion box: `cos flag <repo> "<idea>" --idea --problem "<what it observed>" --evidence <path>`.
It files an open item to `ideas` in the repo's ledger (`ledger ask - --to ideas --as flag`), keyed `idea:<hash of the ledger, the sender, the idea and its evidence paths>`, and rings no one: `cos board` counts it on its inbox line, and nothing waits on the chief for it.
The same idea from another `<ledger>/<task>`, or with an evidence path it did not have, is an item of its own.
An idea needs `--problem` or `--evidence`, since the box takes what an agent observed, not a wish; a defect that breaks work now stays a plain flag, which rings the chief.
Its `--problem` takes one line, and no line of the idea may start with `problem: ` or `evidence: `, which mark those lines of the item.
An idea takes no `--key`, which would hide a later filing's source and evidence, and one whose item the triage would not read back as written (a newline in its sender's repo path, say) is refused.
No evidence path, a flag's included, may hold a newline once made absolute.
Each `cos distill` run triages the box (`cos/bin/ideas.py`), an empty week included and a run that fails once its session would start, on the causes recorded so far; a triage that fails then goes in the day's log, and the run's own failure stands with its one notice.
The session gives each idea with no cause a slug, reusing a lesson's or another idea's when the cause is the same, and distill records it as an `idea` row in `outcomes.jsonl`; an open idea with no cause filed since the window's start starts the session in a week with no closed task.
An idea is an item `cos flag --idea` wrote: to `ideas`, from `flag`, on no task, with an `IDEA` header, on a line the ledger committed; a question to a lead named `ideas` is not one.
Ideas fold into one row per ledger and cause.
One with no cause joins the row of the last earlier idea of its identity (its ledger, its sender and its words, whatever their case and spacing), else is a row of its own, `#<seq>`, which no cause slug can be.
Rows rank by their distinct sources (the `<ledger>/<task>` that filed each idea) plus the distinct tasks whose lessons carry the cause, then oldest first.
The ledgers alone hold the box's asks and your answers.
An ask's key names the ideas it covers: `idea-ask:<ledger>:<the ideas' numbers in order, each once, joined by +>`, `<ledger>` being the ledger's name when it is 1-64 of lowercase letters, digits, `.`, `_` and `-`, else `=` and its hash, as in `idea-outcome:` keys.
An ask covers as many of its row's ideas as fit both its key's 128 characters and the 4000 characters of a question `cos queue` shows whole, taken in turn: the new evidence first, then the open ideas, each newest first, then the answered ones;
it shows you those, and one it leaves out is judged as an idea filed after it.
A row whose first idea and its evidence alone pass those 4000 characters is not asked, and the report says so.
Only the box's own asks count: to you from the driver, on no task, with the options build, later and drop, keyed as the run writes it, naming only ideas filed before it; any other open ask on that prefix is ignored, and named in the report.
Your answer is the decision `cos decide` records on the ask, never an answer's author: build, later or drop, or a reject, which drops, its reason kept; any other decision reads as later with a note.
An ask whose decision was recorded without its answer is decided, and `ledger decide` refuses another decision on it.
The run gives the ledger's driver the decision by an item from `ideas` keyed `idea-decided:<ask>`, since `cos decide`'s own copy comes after the answer and was lost with it, then writes the answer from the decision, so `cos queue` shows the ask no more.
An ask answered with no decision of yours reads as later with a note, and only when no decision of yours reaches the row.
Your decision reaches an idea through its identity, so it holds for the same idea filed again with other evidence or under another cause, an idea the run settled with a row you decided included.
Only the run's own answer to an idea carries your decision so: one written after the decision, in the words the run writes for it.
A row's status is never stored: asked while an ask reaching one of its ideas waits on you, else your latest decision on the asks reaching its ideas (building, later or dropped), else proposed.
The box files at most 3 asks a week,
counting each it filed in the last 7 days in any ledger (distill runs Saturday and Sunday, and retries a failed day),
the highest ranked first,
on proposed rows and on later or dropped rows with new evidence (an open idea no ask covered, from a source or with an evidence path that none of the ideas you saw for it has: those the deciding ask showed you, and those of each ask you decided that reaches its identity),
and only as many as `cos queue`,
read under the run's own state root,
has room for under `COS_QUEUE_MAX` (5): none at the cap or when its output is no JSON list,
whatever its exit code.
The queue is counted once a run, so an ask someone else files during it can take the queue past the cap, as one during `cos start` can.
A row with an open ask gets no other, so two rows that each have an open ask and then merge under one cause wait on both, and your later decision is the row's.
A run asks once about an idea: a row that an ask filed in the same run reaches through an idea's identity waits on that ask, beside any it waited on already, neither asked nor settled.
Each ask holds the ideas it covers, one a line, their evidence paths (one holding a character a line would not show, a tab say, written as Python writes it), the row's counts and the report's path, with the options build, later and drop.
A row you answer build, or drop with no new evidence, is settled: for each open idea of it, its source ledger on this machine told by an item to driver from `ideas` keyed `idea-outcome:<ledger>:<idea>:<ask>`, which rings no one, then the idea answered with your decision.
An idea whose tell or answer fails stays open and the row is not counted settled; a later run tells and answers it then, and tells only when its source's ledger never held an item on that key, open or closed, so each source hears of each decision once.
A dropped idea filed again is answered with the drop, whatever row it lands in, unless it brings new evidence, which asks you again.
The run writes the whole backlog to `distill/<date>.suggestions.md`, an empty box's too, the open rows ranked, then the decided ones, the asks it filed and why fewer than 3, and links it from the day's report.
`cos distill --dry-run` prints that triage first, with the asks it would file, counting the room in `cos queue` the answers it would write make, and the rows it would settle, and files and writes none of it.

## Canary

`cos serve` on the orchestrator runs the installed `cos check` contract, `make test` as a lead's check runs it, on the cos repo's main every 15 minutes, once per installed cos version and main SHA, so a release or a main that breaks a lead's check shows before a lead hits it.
It keeps its own clone of `$COS_SRC` (default `~/Code/cos`, which it never writes in) in `<state root>/.canary/repo`,
fetches `main` from that repo's `origin`,
checks it out detached and clean (`git clean -ffdx`),
makes a fresh ledger in `.canary/ledger` with one task,
`canary` (`check=make test`, its worktree the clone),
and runs the installed `cos check canary`,
all within an hour with its reruns.
A failed test is not by itself a defect, so a failed check is triaged: each unit its log's last `FAILED:` line names (`scripts/test.py`'s) is rerun alone, one after another, through `make test UNITS=<unit>` in the clone, so `make test`'s environment applies;
each up to 3 times, stopping at its first pass;
a name that is not a unit's never reaches make, and a unit with no time left in the pass is not rerun.
`.canary/result.json` records `{version, sha, exit, log, at, load, triage}`.
`load` is the 1-minute load average when the check started,
and `triage` holds `{unit, load, exit, exits, log}` per failed unit: the load before its first rerun,
each rerun's exit in `exits` (null for a rerun that did not run its unit to the end: interrupted, or killed before scripts/test.py's `1 units, ` summary),
`exit` 0 when a rerun passed or the failing exit when all 3 ran and failed (else null),
and every rerun's output in `.canary/logs/<version>-<sha7>.<unit>.log` (all null and `exits` empty for a unit not rerun).
`.canary/logs/<version>-<sha7>.log` holds what `cos check` printed and the check's own log; a setup step that fails is recorded the same way with its output, and a failed fetch records no result.
A clone or fetch that fails writes its line to `.canary/unfetched` unless that file exists, so its mtime is the first failure, and a fetch removes it; `cos doctor` reports it once it is an hour old.
Each command a pass runs, `cos check` included, runs in its own process group, whose id and the pass's end are in `.canary/running` while it runs;
a `cos serve` restart mid-pass leaves the group running and the file behind, and each pass after skips, with one line, while that group lives, until a pass past that end kills the group and runs.
A version and SHA the record holds runs no more, passed or failed; delete `result.json` to run it again.
`cos doctor` on the orchestrator prints the last pass for the installed version.
A failure is a problem keyed `canary:<sha7>:<verdict>` that says what the triage found, so its reader need not open the log: a unit that fails alone 3 of 3 times is a defect (`defect`), named with the `make test UNITS=<unit>` line that reproduces it, its log and the last 20 lines of its output;
every unit passing one rerun alone is load or a flake (`load`), not a defect, with the pass's load, the cores, each rerun's load and the `rm` line that reruns the pass;
a unit with no verdict (not rerun, or no rerun passing and one not run to the end), or a check interrupted before it ran every unit, leaves it open (`unknown`), and so does a failure with no `FAILED:` line, which names its log.
A new verdict at the same SHA is a new key, so a pass rerun with `rm` that turns load into a defect is filed again.
`--alert` files it once for the cos ledger's chief, as Stuck PRs and a late Poller says, with `cos flag cos` and the pass's log as evidence; no main fetched for an hour is filed the same way, keyed `canary:unfetched`.
`cos machine --write --auto-canary off`, or `COS_AUTO_CANARY=0` in `cos serve`'s environment, stops it.

## Files

| File | Purpose |
|---|---|
| `cos/cli.py` | The `cos` command; `pr`, `watch`, `unwatch`, `ack`, `prompt`, `doctor`, `install-launchd`, `durable`, `update` |
| `cos/serve.py` | `cos serve`: the endpoint, the host, the doctor, distill and the canary as threads of the one process launchd keeps alive |
| `cos/canary.py` | The canary `cos serve` runs on the orchestrator: the installed `cos check` on the cos repo's main, each failed unit rerun alone, and the record `cos doctor` reads |
| `cos/durable/` | The Restate endpoint `cos durable serve` runs, the package's one non-stdlib code: `objects.py` holds the `PR` (key: the canonical PR URL; its subscribe, wake order, report, failover, session, ack and end handlers), `Branch` (`o/r branch`) and `Poller` (GitHub owner) objects; `poller.py` the poll loop, `Branch.promote` and `Branch.get`; `owner.py` the `Owner` object, keyed by the session it reaches (its conversation), a lead's included: it takes `PR`'s wake offers, reports each delivery, sends its PRs' end notices, closes its lead task after one (`Owner.reap`), re-requests and ready pop-ups, and answers its session's Stop hook (`Owner.stop`); `app.py` holds the `Cos` service, serves them all and registers the deployment |
| `cos/bin/` | The tools, Bash scripts and two Python ones (`distill.py`, `revive.py`, for the system `python3`), run from the installed package; `actions.py` is what leads did after each wake, which distill imports; `prstate.py` is the PR state function and board renderer; `effects.py` holds the subprocess, git, ledger, Rex and Reason helpers and the WAKE packet's fallback; `board.py` is `cos board` and the read side's readers of Restate's `PR`, `Branch` and `Owner` state, which `cos queue` and `cos watches` share; `claim.py` is `cos claim-hook`, which sends each push to `Branch.subscribe` and asks `Owner.stop` at a stop; `terms.py` is `cos terms`, the one renderer of a chief's and a lead's terms, which `cos chief` imports and `cos start` runs; `cost.py` is `cos cost`; `audit.py` is `cos audit`, which reads transcripts with `actions.py`; `improve.py` is `cos improve`, which imports it; `verify.py` is `cos verify` and the one reader of its records (`read`, through `judge` and `notes`), which `cos evidence`, `cos queue`, `cos merge-verified` and `cos doctor` use; `ingress.py` is the stdlib client for restate-server's ingress (`COS_RESTATE_INGRESS`) and admin API (`COS_RESTATE_ADMIN`) |
| `cos/ledger/` | ledger: the `ledger` command and `cos ledger` (`cli.py`), the event fold (`model.py`) and the locked log (`store.py`) |
| `cos/agents/` | Prompts: `cos.md` (the chief), `asker.md` (the asker's loop), `lead.md` (each lead's terms, appended to its system prompt), `distill.md`, `teammate.md` (the contract every teammate's role follows), `teammate-profile.md` (the role `cos teammate new` writes), `teammate-tidy.md` (the prompt of `cos teammate tidy`) |
| `cos/teammate.py` | `cos teammate` and `cos teammates`: the answer loop behind a teammate's mailbox |
| `cos/launchd/` | The `com.0xjgv.cos` and `com.0xjgv.restate-server` launchd job templates |
| `docs/one-poller.md` | Design of the one poller on Restate: the `Ledger` and `Owner` objects that replaced the heartbeat |
| `tests/` | Bash tests per tool, `test_cli.py` for the command, `test_ledger.py` for ledger, and `test_durable.py`, `test_durable_pr.py`, `test_durable_poller.py` and `test_durable_cutover.py` for the Restate objects through `durable_harness.py` (a real restate-server and `cos durable serve` on free ports); a `tests/<stem>.md` beside a test says what it covers |
| `scripts/package.sh`, `install.sh` | The release: wheel, installer and checksums; `cos/install.sh` links the installer into the wheel for `cos update` |
| `scripts/release.sh`, `.github/workflows/release.yml` | Tag and publish |
| `changes/`, `scripts/changelog.sh` | Each PR's changelog entry as its own file, which `sh scripts/changelog.sh X.Y.Z` folds into `CHANGELOG.md` at release; `scripts/release.sh` refuses while one is left |
| `scripts/reflow.py` | Puts each sentence of a Markdown file on its own line; `make test` runs its `--check` on `README.md`, `AGENTS.md`, `tests/*.md` and `changes/*.md` |
