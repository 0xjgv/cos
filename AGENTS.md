# Repository Guidelines

`cos` is the chief of staff's tools as one Python package (Python >= 3.11, stdlib only but for `cos/durable/`, which imports `restate-sdk`, the package's one dependency).
The tools are the Bash and Python scripts in `cos/bin/`, all shipped as package data and run by `cos/cli.py` (its `SCRIPTS` table); prompts live in `cos/agents/`.
Every Python file in `cos/bin/` is written for the system `python3` (3.9): `cos/durable/` imports `prstate.py`,
`identities.py`,
`ingress.py`,
`watches.py`,
`machine.py` (which imports `human.py`, the check a write that widens the merge list passes) and `effects.py` (the subprocess, git, ledger, Rex and Reason helpers and the WAKE packet's fallback, which imports `leadpane.py` and `claim.py`),
`cos claim-hook` runs `claim.py` (which imports `ingress.py`, and `review_queue.py` for the asker's AskUserQuestion calls),
`cos asker` runs `asker.py` (which imports `claim.py`, `leadpane.py`, `profiles.py` for the state root its pane's command names, `review_queue.py` and `side.py`, whose pane it opens below; `cos chief` and `revive.py` import it to open its pane),
`cos start` runs `leadpane.py` (which places `rex-agents launch` and `resume` in the Rex session `<ledger>-leads`, the ledger's playground; `revive.py` imports it, `deliver.py` and `profiles.py`),
`cos board` runs `board.py` (the read side: `PR.last` and the `Branch` and `Owner` state from one admin query, which `review_queue.py` and `watches.py` import too; it imports `waiting.py`, and `review_queue.py` inside its call, for what a PR merging when verified waits on),
`cos queue` and `cos decide` run `review_queue.py` (which imports `restart.py` for a ledger's live chief,
`briefcheck.py`,
the one reader of a brief check's file that `cos evidence` runs too,
`human.py`,
the human check `cos/ledger/` loads by its path for `ledger decide`,
and `verify.py` for a ready PR's record),
`cos verify` runs `verify.py` (which imports `profiles.py`;
its `read` is the one reader of a record, for its `judge` (a record's verdict and the record a pass read, from one read, whose notes and base `cos queue` shows) and for `cos/cli.py`, which imports `verify.py` for the doctor's stuck bound;
`cos evidence` runs `judge` as `verify.py --judge`),
`cos merge-verified` runs `standing.py` (which imports `review_queue.py`, `board.py`, `effects.py`, `human.py`, `ingress.py`, `prstate.py` and `verify.py`; `cos evidence` runs its `--covers`, the one rule for a later head keeping an earlier one's approval or review),
`cos watchdog` runs `watchdog.py` (which imports `restart.py`, `review_queue.py`, `revive.py`, `ingress.py` and `waiting.py`, the `cos teammate ask`s in flight, which `cos/teammate.py` writes and `cos doctor` reads too, and which imports no sibling),
`cos failover` runs `failover.py` (which imports `actions.py` for the accounts, `restart.py`, `revive.py`, `deliver.py`, `effects.py` and `identities.py`),
`cos close` runs `restart.py`'s `close` for what is left of a lead (it imports `actions.py`, `deliver.py`, `effects.py`, `identities.py`, `machine.py`, `revive.py` and `claim.py`),
`cos side` runs `side.py` (which imports `review_queue.py` and `leadpane.py`; `cos chief` and `cos side --open` import it to open the pane),
`cos audit` runs `audit.py` (which imports `actions.py` and `effects.py`),
`cos cost` runs `cost.py` (which imports `actions.py`, `claim.py`, `effects.py`, `ingress.py` and `prstate.py`),
`cos improve` runs `improve.py` (which imports `cost.py`, `actions.py`, `claim.py`, `identities.py`, `prstate.py`, `review_queue.py` and `revive.py`),
`cos terms` runs `terms.py` (the one renderer of the terms, which imports `profiles.py` and `claim.py`; `cos chief` imports it and `cos start` runs it for a lead's terms file),
`cos doorbell` runs `doorbell.py` (which imports `claim.py`, `effects.py`, `ingress.py` and `restart.py`),
`cos flag` runs `flag.py` (which imports `claim.py`, `effects.py` and `identities.py`, and `review_queue.py` when it rings a chief),
`cos tell` runs `tell.py` (which imports `effects.py`, and `flag.py` for its ring),
`cos promises` runs `promises.py` (which imports `when.py`, the `when` grammar `cos/ledger/` also loads by its path, `board.py`, `claim.py`, `effects.py`, `flag.py` for its ring, `ingress.py`, `prstate.py` and `review_queue.py`),
`distill.py` imports `actions.py` and `ideas.py` (the suggestion box's triage, which imports `flag.py`),
and `cos teammate host` imports `deliver.py` (its deliver action, which imports `actions.py`, `effects.py`, `machine.py` and `leadpane.py`).
A script finds its siblings and prompts relative to its own path (`$(dirname "$(realpath "$0")")`; a Python tool imports its siblings from its own directory), never through `~/.utils` or PATH, so the installed package is self-contained.
`cos durable serve` runs `cos/durable/` (the Restate `PR`, `Branch`, `Poller` and `Owner` objects) as the endpoint restate-server calls,
and `cos serve` (`cos/serve.py`, the one process launchd keeps alive as `com.0xjgv.cos`) runs it on the orchestrator beside `cos teammate host`,
`cos doctor --alert`,
`cos revive --auto`,
the weekend `cos improve decisions` and `cos distill`,
and the canary (`cos/canary.py`, the installed `cos check` on the cos repo's main);
`cos/bin/ingress.py` is the stdlib client for restate-server's ingress and admin API, for the CLI and the hooks.

## Commands

- `make test`: every test.
  It is cos's `check` (`cos start --check "make test"`).
  It runs ruff, pinned in the `Makefile` and fetched by `uvx`, with the rules in `pyproject.toml`: pyflakes (`F`) and silent `except: pass` (`S110`), for Python 3.9.
  It runs `scripts/test.py`, which runs each `tests/*.sh` and each `TestCase` class in `tests/test_*.py` as its own process, one per core (`-j N` sets how many), and prints each failed unit's output at the end.
  A unit gets no variable of the runner's but `PATH`, `LANG`, `LC_ALL`, `TMPDIR` and `COS_REQUIRE_DURABLE` (its `PASSED`), so nothing a chief or lead exports reaches a test, while test discovery and each unit get it alike;
  `HOME` is a temp dir of the unit's own, with `PYTHONUSERBASE` and `UV_CACHE_DIR` still at the runner's, so `restate-sdk` stays in reach;
  and its `JUNK` sets `LEDGER_AS` and `LEDGER_DIR` to junk,
  so a test that forgets its ledger stub fails,
  `COS_ROLE` and `BUMP` to junk,
  `COS_RESTATE_INGRESS` and `COS_RESTATE_ADMIN` to a closed port,
  so no test reaches this machine's restate-server,
  and `REASON_NETWORK` to a path that does not exist,
  so a test that forgets its Reason stub sends nothing and never pops up the human.
  A variable a test needs goes in `PASSED` or `JUNK`, never through the runner's environment.
  Every runner on the machine shares one budget of a slot per core (lock files in `~/.cache/cos-test-slots`, where the canary and every lead meet): a unit starts only while it holds one, so leads running `cos check` at once share the cores instead of each taking all of them.
- CI (`.github/workflows/test.yml`) runs `make test` on Linux only on demand: on a pull request labeled `ci`, by hand (`gh workflow run test.yml --ref <branch>`), and nightly on main when main moved since its last green run; `release.yml` runs it again on a tag.
  Both install the Linux `restate-server` release binary (1.8.1, checksum pinned) first, so `tests/test_durable.py` runs there.
  Both set `COS_REQUIRE_DURABLE=1`, so a durable test that would skip there (`tests/durable_harness.py`'s `skip_reason()`) fails instead; a local `make test` without `restate-server` still skips them.
- One test: `python3.13 scripts/test.py claim.sh`, which runs the unit in `make test`'s junk environment.
  A bare `bash tests/claim.sh`, `python3.13 -m unittest tests.test_ledger` or `python3.13 -m unittest discover -s tests -p test_chief.py` (one by its file name) inherits yours, which in a lead's session names its real ledger, so a lead runs tests through `scripts/test.py`.
  `python3.13 scripts/test.py durable claim.sh` runs, in parallel, the unit an argument names, else the units whose name holds it (unit names look like `claim.sh` and `test_durable_pr.AckTests`); `make test UNITS="<unit>..."` does the same.
  `tests/<stem>.md` beside a test file says what it covers: `tests/claim.md` for `tests/claim.sh`, `tests/test_ledger.md` for `tests/test_ledger.py`.
- By hand only,
  since it starts real Claude Code sessions that spend real tokens (`tests/live_autonomy.md` has the rest): `COS_RESTATE_INGRESS=http://127.0.0.1:9 COS_RESTATE_ADMIN=http://127.0.0.1:9 COS_CHIEF_TOKEN=x LEDGER_AS=x LEDGER_DIR=/nonexistent/x python3.13 tests/live_autonomy.py [no-op-gate-on | no-op-gate-off | real-work | asks-the-human ...]`.
- `make package`, then `UV_TOOL_DIR=$tmp/tools UV_TOOL_BIN_DIR=$tmp/bin COS_HOME=$tmp/home CLAUDE_CONFIG_DIR=$tmp/claude make install`: a trial install that leaves PATH alone.
  Plain `make install` replaces the commands in `~/.local/bin`, uninstalls a standalone `ledger` uv tool and links each skill in `cos/skills/` into `~/.claude/skills/`.

## Rules

- `cos` and `ledger` are the installed commands, from one wheel: the scripts in `cos/bin/` run through `cos`'s subcommands, and `ledger` runs `cos/ledger` (so does `cos ledger`).
  Scripts, prompts and docs call ledger as `ledger <verb>` from PATH; write everything else with the `cos` subcommands.
- Never point a test or a `cos serve` or `cos durable serve` of your own at the real ledgers under `~/.local/state/cos/` or at this machine's restate-server,
  and never let a test call the real `launchctl` or write `/Library/LaunchDaemons` (stub `launchctl` and patch `cli.LAUNCH_DAEMONS`, as `tests/test_cli.py` does): the `PR` and `Owner` objects there wake real sessions,
  leads included,
  and re-request reviewers on real PRs.
  `cos board`, `cos pr` and `cos doctor` are read-only on GitHub and the ledger (`cos board --live` writes nothing either); `cos doctor --alert` alone writes, filing the faults a chief owns (the canary, the Poller's lag, a stuck PR) as inbox items with `cos flag`.
  `cos board --delta` writes one file, its conversation's cursor under the ledger dir (`<ledger>/board-cursor/<hash>.json`), and nothing else.
- A probe or live proof you run by hand inherits your session's environment, and a lead's names its real ledger (`LEDGER_DIR`, `LEDGER_AS`), so a script that runs `claim.py` or `cos chief` writes there.
  Point its `LEDGER_DIR` at a ledger and its `COS_STATE` at a state root,
  both under a scratch directory,
  unset `LEDGER_AS` and `COS_ROLE`,
  set `COS_RESTATE_INGRESS` and `COS_RESTATE_ADMIN` to `http://127.0.0.1:9` as `scripts/test.py` does,
  and send what it sends over Reason to a scratch session,
  never to the chief's address.
  A probe that starts sessions also gives them an empty `ZDOTDIR`, since `~/.zshenv` can export the production `COS_RESTATE_*`, as `tests/live_autonomy.py` does.
  It unsets `REX_BLOCK` too: with it, `cos chief` opens panes that read the production Restate addresses.
- One poller: `cos durable serve`'s `Poller` (`cos/durable/poller.py`, the state from `cos/bin/prstate.py`) reads the PRs and branches sessions subscribed to (`cos claim-hook`, `cos watch`); a lead is a session, subscribed by its push.
  `PR.observe` wakes a PR's subscribers one at a time through each one's own `Owner` (`Owner.offer`, answered by `PR.report`): `PR` alone picks who is next, the `Owner` alone reaches its session.
  Nothing supervises a lead but `cos revive --auto`,
  which `cos serve` runs each minute to resume a lead (active, review or blocked, with a PR or not) that died uncleanly,
  and a Claude Code chief that died uncleanly once a lead wrote to it since,
  or when it died with the machine,
  a lead that died with the machine at once (README's Revive on demand and Reboot),
  `cos watchdog --auto`,
  which it runs each minute to nudge a no-PR lead gone quiet,
  then tell its chief,
  then pop up the human (README's Lead watchdog),
  `cos failover --auto`,
  which it runs each minute to move a lead whose Claude account hit its usage cap to the next account (README's Account failover),
  and `PR.report`,
  which closes a lead (`Owner.reap`, then `cos close` through its machine's deliver) an ack delay after its end notice;
  the chief runs `cos evidence` by hand, and `cos close` after a refusal.
  `cos promises --auto`, which `cos serve` runs each minute too, fires a request's `when` or a task's `wait_for` once its trigger holds, to the ledger's chief (README's Promise triggers), so no chief keeps a "later" in its context.
  Leads, sessions and the chief never poll; keep it that way.
  The exceptions are local and spend no model turn: an agy chief's `cos doorbell` reads this machine's Reason every few seconds and types one line into the idle chief's pane when it holds mail, since Reason hands an Antigravity CLI session its mail only at its next turn;
  `cos side`, the chief's side pane, stats each ledger's `events.jsonl` once a second, reads the ledgers again when one changes, and reads Rex and restate-server's admin SQL API at most once a minute, with no `gh` call;
  and the asker's `cos asker --wait` stats its ledger's `events.jsonl` every 2 s and reads its queue again when it changes, and restate-server at most once a minute, with no `gh` call and no model turn while it waits.
- Tests use Bash assertions, temp dirs and stubbed external commands (`ledger`, `gh`, `rex`, `rex-agents`, `claude`).
  New behavior gets a case that fails without it.
  A new test file gets a `tests/<stem>.md` that says what it covers, kept current as the test changes.
- Markdown prose in `README.md`, `AGENTS.md`, `tests/*.md` and `changes/*.md` puts each sentence on its own line, and a sentence over 300 characters breaks again after each semicolon, else each comma, so two PRs that edit one paragraph touch different lines.
  `make test` fails on a file that does not, and `python3.13 scripts/reflow.py <file>` rewrites it.
- A PR's changelog entry is a new file, `changes/<slug>.md` with a slug no other PR uses (its branch name, say), holding the entry's prose without a leading `- `; never edit `CHANGELOG.md` in a PR.
  At release, `sh scripts/changelog.sh X.Y.Z` folds the fragments into `## X.Y.Z`, newest first, and deletes them; `make release` refuses while one is left.
- The release tag is the version: `make release` tags `vX.Y.Z` with no version commit, and `scripts/package.sh` stamps the latest reachable tag into the wheel's `__version__` (`0.0.0` in the source tree).
  `cos start` records it as the task's `sha`.
- Only `ingress.subscribers()` reads a stored subscriber entry (`cos durable status` reads them raw only to count what each rule changes); a new field needs a default in `DEFAULTS` or a rule in `UPGRADES`, and `tests/test_shapes.py` fails without one.
- A handler's sequence of `ctx` operations may change in a release, because the orchestrator's `cos install-launchd --refresh` drains Restate before it restarts `cos serve` (a LaunchDaemon whose file changed restarts through the admin's commands, which do not drain);
  a handler that a delayed send targets (`PR.timeout`, `PR.prune`, `Branch.prune`, `Poller.tick`, `Owner.reap`) keeps its name and accepts its old argument for 7 days.
- The orchestrator updates first, and a change to the deliver request or reply must still get a useful answer from the previous host, which ignores request keys it does not know.
  A change that cannot, as #134's reply channel could not, says so in its `changes/` entry; `cos doctor` on each other machine reports a commit other than the orchestrator's.
- A launch names `cos <command>` on PATH in hooks and prompts, never a file inside the package: a running session keeps its hooks and prompts for life, and an update deletes or moves the files under it (#132).
