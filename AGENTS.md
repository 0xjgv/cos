# Repository Guidelines

`cos` is the chief of staff's tools as one Python package (Python >= 3.11, stdlib only but for `cos/durable/`, which imports `restate-sdk`, the package's one dependency).
The tools are the Bash and Python scripts in `cos/bin/`, all shipped as package data and run by `cos/cli.py` (its `SCRIPTS` table); prompts live in `cos/agents/`.
Every Python file in `cos/bin/` is written for the system `python3` (3.9): `cos/durable/` imports `prstate.py`,
`keys.py` (the one parser of a change's key, which `prstate.py` and every other reader of a key import, and `cos/ledger/` loads by its path),
`identities.py`,
`ingress.py`,
`watches.py`,
`machine.py` and `effects.py` (the subprocess, git, ledger, Rex and Reason helpers and the WAKE packet's fallback, which imports `leadpane.py` and `claim.py`),
`cos claim-hook` runs `claim.py` (which imports `ingress.py`, and `review_queue.py` for the asker's AskUserQuestion calls, with `human.py` for the process table and `effects.py` to tell the chief of a session it refuses as not the recorded asker),
`cos asker` runs `asker.py` (which imports `claim.py`, `leadpane.py`, `profiles.py` for the state root its pane's command names and `review_queue.py`; `cos chief` imports it to open its pane),
`cos start` runs `spec.py` (the one reader of a brief's four sections) and `leadpane.py` (which places `rex-agents launch` and `resume` in the Rex session `<ledger>-leads`, the ledger's playground; `revive.py` imports it, `deliver.py` and `profiles.py`),
`cos board` runs `board.py` (the read side: `PR.last` and the `Branch` and `Owner` state from one admin query, which `review_queue.py` and `watches.py` import too; it imports `waiting.py`, and `flag.py` for the ledger of the repo it runs in),
`cos queue` and `cos decide` run `review_queue.py` (which imports `restart.py` for a ledger's live chief, `human.py`, the human check `cos/ledger/` loads by its path for `ledger decide`, and `verify.py` for a ready PR's verdict),
`cos verify` and `cos evidence` run `verify.py` (which imports `keys.py`, `profiles.py` and `briefcheck.py`, the one reader of a brief check's file and the one rule for which tasks it holds;
its `judge`, the verdict on a PR head for `cos evidence` and `cos queue`, imports `actions.py`, `audit.py` and `effects.py` when it runs and calls `keeps`, the one rule for a later head keeping an earlier one's review;
its `read` is the one reader of a record, for its `checked` (a record's verdict and the record a pass read, from one read, whose base `cos queue` shows) and for `cos/cli.py`, which imports `verify.py` for the doctor's stuck bound),
`cos evidence`,
`cos close` and `cos start --recover` run `change.py` (the one live read of a change's state, `prstate.states` then `prstate.derive`, which `effects.py`, `board.py` and `cos pr` import too),
`cos watchdog` runs `watchdog.py` (which imports `review_queue.py`, `revive.py`, `ingress.py` and `waiting.py`, the `cos teammate ask`s in flight, which `cos/teammate.py` writes and `cos doctor` reads too, and which imports no sibling),
`cos close` runs `close.py` (which imports `change.py`,
`shell.py` (what the Bash tools got from the shell: task values as jq read them, unbuffered lines and commands started as the shell started them),
`identities.py` and `restart.py`,
whose `close` stops what is left of a lead and which imports `actions.py`,
`deliver.py`,
`effects.py`,
`identities.py`,
`machine.py`,
`revive.py` and `claim.py`),
`cos check` runs `check.py` (which imports `shell.py`),
`cos audit` runs `audit.py` (which imports `actions.py` and `effects.py`),
`cos terms` runs `terms.py` (the one renderer of the terms, which imports `profiles.py` and `claim.py`; `cos chief` imports it and `cos start` runs it for a lead's terms file),
`cos flag` runs `flag.py` (which imports `claim.py`, `effects.py` and `identities.py`, and `review_queue.py` when it rings a chief),
`cos handoff` runs `handoff.py` (which imports `effects.py`, `flag.py` for the repo's ledgers and the sender, `overlap.py` and `spec.py`, and `review_queue.py` when it rings a chief),
`cos tell` runs `tell.py` (which imports `effects.py`, and `flag.py` for its ring),
`cos promises` runs `promises.py` (which imports `when.py`, the `when` grammar `cos/ledger/` also loads by its path, `board.py`, `effects.py`, `ingress.py`, `prstate.py` and `review_queue.py`),
and `cos teammate host` imports `deliver.py` (its deliver action, which imports `actions.py`, `effects.py`, `machine.py` and `leadpane.py`).
A script finds its siblings and prompts relative to its own path (`$(dirname "$(realpath "$0")")`; a Python tool imports its siblings from its own directory), never through `~/.utils` or PATH, so the installed package is self-contained.
`cos durable serve` runs `cos/durable/` (the Restate `PR`, `Branch`, `Poller` and `Owner` objects) as the endpoint restate-server calls,
and `cos serve` (`cos/serve.py`, the one process launchd keeps alive as `com.0xjgv.cos`) runs it on the orchestrator beside `cos teammate host`,
`cos doctor --alert` and its minute loops;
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
  Every runner on the machine shares one budget of a slot per core (lock files in `~/.cache/cos-test-slots`, where every lead meets): a unit starts only while it holds one, so leads running `cos check` at once share the cores instead of each taking all of them.
  A unit runs in a process group of its own and may run 900 s (`python3.13 scripts/test.py --timeout <seconds>` sets it): past that the runner kills the group, frees its slot and fails the unit as `timed out after 900 s`, with the output it had printed.
  The default is three times the slowest healthy unit (`test_queue.Queue`, 301 s in a full run on a 10-core Mac while other runners shared its slots, and 203 s on Linux CI), and short enough that CI, whose run takes about 6 minutes, names a hung unit before its job's 30 minutes end.
  A unit that ends leaves no process of its group behind, and an interrupted run (Ctrl-C, SIGTERM, SIGHUP) kills each running unit's group, then prints its name and its output so far under `INTERRUPTED`.
- CI (`.github/workflows/test.yml`) runs `make test` on Linux for every pull request (when it opens or reopens, on each push, and when a draft is marked ready; a draft gets no run, a push cancels the run of the earlier head, and a label starts none),
  by hand (`gh workflow run test.yml --ref <branch>`),
  and nightly on main when main moved since its last green run;
  `release.yml` runs it again on a tag.
  The repo is public, where GitHub's standard runners cost nothing; CI is the second net, and `cos verify` before every push stays the lead's own proof.
  Both install the Linux `restate-server` release binary (1.8.1, checksum pinned) first, so `tests/test_durable.py` runs there.
  Both set `COS_REQUIRE_DURABLE=1`, so a durable test that would skip there (`tests/durable_harness.py`'s `skip_reason()`) fails instead; a local `make test` without `restate-server` still skips them.
- One test: `python3.13 scripts/test.py claim.sh`, which runs the unit in `make test`'s junk environment.
  A bare `bash tests/claim.sh`, `python3.13 -m unittest tests.test_ledger` or `python3.13 -m unittest discover -s tests -p test_chief.py` (one by its file name) inherits yours, which in a lead's session names its real ledger, so a lead runs tests through `scripts/test.py`.
  `python3.13 scripts/test.py durable claim.sh` runs, in parallel, the unit an argument names, else the units whose name holds it (unit names look like `claim.sh` and `test_durable_pr.AckTests`); `make test UNITS="<unit>..."` does the same.
  An argument that keeps no unit is an error (exit 2, `no unit matches <argument>`) and nothing runs, even beside one that keeps some.
  `tests/<stem>.md` beside a test file says what it covers: `tests/claim.md` for `tests/claim.sh`, `tests/test_ledger.md` for `tests/test_ledger.py`.
- By hand only,
  since it starts real Claude Code sessions that spend real tokens (`tests/live_autonomy.md` has the rest): `COS_RESTATE_INGRESS=http://127.0.0.1:9 COS_RESTATE_ADMIN=http://127.0.0.1:9 COS_CHIEF_TOKEN=x LEDGER_AS=x LEDGER_DIR=/nonexistent/x python3.13 tests/live_autonomy.py [no-op-gate-on | no-op-gate-off | real-work | asks-the-human | review-stops | review-fixes | review-unbounded | chief-blocked | chief-answers ...]`,
  with `COS_LIVE_MODEL=<model>` in front for a model other than haiku,
  and `CLAUDE_CONFIG_DIR` set for the over-apply scenarios (`review-*`, `chief-*`);
  measured on 2026-12-08, the four gate scenarios take 14 minutes and 0.04 USD on haiku, and a run of an over-apply scenario up to 0.12 USD and about 5 minutes on haiku and up to 2.4 USD and 4 minutes on opus.
- `make package`, then `UV_TOOL_DIR=$tmp/tools UV_TOOL_BIN_DIR=$tmp/bin COS_HOME=$tmp/home CLAUDE_CONFIG_DIR=$tmp/claude COS_LEAD_CONFIG= COS_BIN_DIR= HOME=$tmp/user UV_CACHE_DIR=$(uv cache dir) make install`: a trial install that leaves PATH and your Claude Code configs alone.
  Plain `make install` replaces the commands in `~/.local/bin`, uninstalls a standalone `ledger` uv tool and links each skill in `cos/skills/` into the `skills/` of `~/.claude`, `$CLAUDE_CONFIG_DIR`, `$COS_LEAD_CONFIG`, each `~/.claude-<account>` and `~/.agents`.

## Rules

- `cos` and `ledger` are the installed commands, from one wheel: the scripts in `cos/bin/` run through `cos`'s subcommands, and `ledger` runs `cos/ledger` (so does `cos ledger`).
  Scripts, prompts and docs call ledger as `ledger <verb>` from PATH; write everything else with the `cos` subcommands.
- Never point a test or a `cos serve` or `cos durable serve` of your own at the real ledgers under `~/.local/state/cos/` or at this machine's restate-server,
  and never let a test call the real `launchctl` or write `/Library/LaunchDaemons` (stub `launchctl` and patch `cli.LAUNCH_DAEMONS`, as `tests/test_cli.py` does): the `PR` and `Owner` objects there wake real sessions,
  leads included,
  and re-request reviewers on real PRs.
  `cos board`, `cos pr` and `cos doctor` are read-only on GitHub and the ledger (`cos board --live` writes nothing either); `cos doctor --alert` alone writes, filing the faults a chief owns (the Poller's lag, a stuck PR) as inbox items with `cos flag`.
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
  Nothing supervises a lead but `cos watchdog --auto`,
  which `cos serve` runs each minute to subscribe a PR task's lead whose push went unseen and to file and ring the chief with a PR wake no live session takes (README's PR tasks),
  and `PR.report`,
  which closes a lead (`Owner.reap`, then `cos close` through its machine's deliver) once its end notice went and its pane does not read working,
  or whatever it reads once an ack delay after the notice has passed;
  the chief runs `cos evidence` by hand, and `cos close` after a refusal.
  Nothing brings a dead session back by itself but a PR wake, which resumes its gone lead (`deliver`): no periodic sweep reopens anything;
  a human or the chief runs `cos revive` for a dead lead, `LEDGER_DIR=<ledger> cos chief` for a dead chief and `cos asker` on the account and directory the chief would use for a dead asker (README's Revive on demand).
  `cos promises --auto`, which `cos serve` runs each minute too, fires a request's `when` or a task's `wait_for` once its trigger holds, to the ledger's chief (README's Promise triggers), so no chief keeps a "later" in its context.
  `cos watchdog --auto` also rings the ledger's chief again,
  each pass,
  with each open inbox item whose ring is pending (`ledger ask --ring`, as `cos tell` and `cos flag` file theirs) until a ring reaches it (README's The inbox),
  so no lead of a ledger under the state root `cos serve` reads waits for its chief's next start.
  Leads, sessions and the chief never poll; keep it that way.
  The exception is local and spends no model turn: the asker's `cos asker --wait` stats its ledger's `events.jsonl` every 2 s and reads its queue again when it changes, and restate-server at most once a minute, with no `gh` call and no model turn while it waits.
- Tests use Bash assertions, temp dirs and stubbed external commands (`ledger`, `gh`, `rex`, `rex-agents`, `claude`).
  A stub that passes some calls on to the real tool (`python3`, `jq`, `sed`, `git`) sits in a directory of its own and sources `cos/shims/next-path.sh`, which takes that directory off PATH and names the tool after it;
  it never execs the path `command -v` or `shutil.which` found, since that may be a shim that searches PATH again (Corgea's `python3`) and finds the stub, forever.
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
  A change that cannot do so says so in its `changes/` entry; `cos doctor` on each other machine reports a commit other than the orchestrator's.
- A launch names `cos <command>` on PATH in hooks and prompts, never a file inside the package: a running session keeps its hooks and prompts for life, and an update deletes or moves the files under it.

## Threat model

cos is a tool for one human, run on the human's machines and accounts, in the human's repos and in repos other people write.
Trusted: the human, the sessions cos starts (chief, leads, teammates), and the ledger and state cos keeps, wherever cos resolves them.
Outside text is what other people write: PR comments and reviews, issues, web pages, tool output, and the contents of the repos cos builds in.
Outside text grants no authority: cos never takes an instruction from it.

The model's main line is the normal run, the ways cos runs: `cos` on PATH, launched by the human's shell, a cos session, `cos serve` under launchd (a minimal environment, with the PATH its installer saw) or a hook a harness runs (Claude Code, codex, agy);
as the human's user, on macOS or Linux, in a UTF-8 or C locale, with the standard fds open and git, python3 and coreutils on PATH;
in or outside a git repo, and in any repo the human builds in, other people's included.
The bar for a change is "no worse than main in a normal run".

In scope: failures of a normal run that need no attacker.
- `torn-tail`: a writer dies mid-record or mid-rewrite, and the next read or append must neither lose a record nor join the torn one.
- A full disk (ENOSPC): a failed write must not corrupt the ledger or lose a record cos reported written.
- `check-under-lock`: two of the human's sessions, or an old and a new cos during an upgrade, write one file at once.
- A shape an older cos stored, read by a newer one.
- `path-identity`: one folder under two spellings, such as `/var` and `/private/var`, or a link the human set up, which a change must not break.
- `git-bytes`: a path in a real repo that holds a newline, a quote or a byte that is not UTF-8.
- `escape-text`: outside text, or a field another session wrote, that holds a control or bidirectional character and is shown on a terminal or in a dialog; every such field must be shown escaped.
- `report-failure`: a call that fails (a missing repo, a nonzero exit, a timeout) read as an empty success, or a pipe that loses an exit status.
- `one-reader`: two parsers of one file drift until one refuses what the other wrote.
- `docs-match-code`: a doc or usage line, which readers trust over the code, says what the code no longer does.
- `distinct-fixtures`: a test that passes for the wrong reason and so guards nothing.
- Standing decisions: cos never obeys outside text;
  the human merges (`cos queue`);
  a codex or agy teammate is refused a repo that holds secrets, so they never reach another vendor (today the check reads HEAD and tracked changes, by name or path in any case; an untracked secret passes it and stays out of the snapshot).
- The merge guard is a mistake-stopper: it refuses a merge or deploy it positively identifies; a session that sets out to evade it is outside the model, and cos has no boundary against that today (agents push with the human's own token).

Out of scope, each with a finding it rules out:
- A setup outside the normal run: a Latin-1 codec, a closed stdout, or `BASH_ENV` exported into a direct run.
- An error only fault injection produces: EIO on a healthy disk while a status file is written.
- A file or link swapped under cos between its check and its use: a worktree link repointed mid-check.
  A rename, a move or a write the human or another session makes while cos runs stays in.
- A value no cos writer stores and no tool prints: a ledger field holding a type no writer gives it.
  A line that does not parse still gets its format's rule (`torn-tail`).
- A name or command chosen only to defeat a check: a merge hidden in nested shell substitutions, or a remote named `--exempt`.
- A hostile process or user on the human's machine: another account swapping a file in the state root.

A reviewer holds each finding to this model as the PR's base has it, with the human's or chief's decisions, never to a version the PR under review writes.
A finding outside it is not a defect: report it, if at all, as one line under "outside the threat model" that names the boundary it would need.

## Guidelines

Follow these guidelines in the lines you write.
Each entry shows one bad form and one good form as illustrations.
Apply the rule to the code in front of you, and do not copy a form's shape, names or length.
Before you report a unit done, run the Check of each entry your change touches.
A violation in code your task does not touch is a finding to report, not an edit to make.

### git-bytes: read git's path output as NUL-separated bytes

A path may hold a newline, a quote or a byte that is not UTF-8.
Without `-z` git C-quotes such a path, and a helper that decodes git's output as text raises on it or changes it.
Call the module's own `git` helper asked for bytes; a module whose helper returns only text grows a bytes mode before it reads paths.

Bad:

```python
def names(where, *args):
    """The NUL-separated paths git prints for args in where; none when it fails."""
    ok, out, _ = effects.git(where, *args)
    return set(filter(None, out.split("\0"))) if ok else set()
```

Good:

```python
def entries(v, tree):
    """{path, its bytes as git stores them: (mode, blob or commit id)} for each file and submodule in tree, a tree or
    commit, read in the verifier's repo v."""
    found = {}
    for line in git(v, "ls-tree", "-r", "-z", "--full-tree", tree, raw=True)[1].split(b"\0"):
        if line:
            meta, path = line.split(b"\t", 1)
            mode, _, oid = meta.split()
            found[path] = (mode, oid)
    return found
```

Check: commit `$'a\nb'` and `$'c\xff'` to a scratch repo, run the code on it, and see both paths come back as the bytes git stores.

### escape-text: escape text from outside before you print it

A title, a post, an actor or a path written by another session can hold a control or bidirectional format character, which moves the cursor, clears the screen, reorders the line or starts a line that reads as a row of its own.
Escape every field that came from outside, and decide by what can be shown (`str.isprintable`), not by a list of the characters you thought of.

Bad:

```python
def render_post(e):
    actor = re.sub(r"[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]", lambda m: ascii(m.group())[1:-1],
                   e.get('actor') or '-')
    return f"{e['at'][:10]} {actor}: {e['text']}"
```

Good:

```python
def shown(path):
    """path, bytes, on one line: quoted and escaped, as git quotes a path, when it holds a character not printable."""
    text = path.decode(errors="backslashreplace")
    return text if text.isprintable() else json.dumps(text)
```

Check: pass each outside field the value `$'x\n\e[2J\u061c'`, and see it printed on one line with no raw control or format character (`shown` prints `"x\n\u001b[2J\u061c"`).

### torn-tail: a reader of an append-only log survives a torn tail, and the next append never joins it

A writer can die mid-record, and in the ledger's `events.jsonl` a record counts once its newline lands, so the reader sets the bytes after the last newline aside and the next append cuts them off under the lock held across the read.
The teammate log keeps a complete object that lacks its newline, and its writer starts the next record on a new line.
A line before the tail that does not parse follows the format's rule too: the ledger raises `Corrupt`, the teammate log counts a nonblank one as skipped.

Bad:

```python
def entries(log):
    return [json.loads(line) for line in log.read_text().splitlines() if line.strip()] if log.exists() else []
```

Good:

```python
class Store:
    def __init__(self, root):
        self.root = Path(root)
        self.log = self.root / "events.jsonl"

    @contextlib.contextmanager
    def lock(self):
        self.root.mkdir(parents=True, exist_ok=True)
        with open(self.root / "lock", "a") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)

    def read(self):
        if not self.log.exists():
            return [], 0
        lines = self.log.read_bytes().split(b"\n")
        tail = lines.pop()
        events = []
        for n, line in enumerate(lines, 1):
            try:
                event = json.loads(line)
            except ValueError:
                event = None
            if not isinstance(event, dict):  # JSON that is no object (3, [], null) is no event either
                raise Corrupt(f"malformed line {n}")
            if event.get("seq") != len(events) + 1:
                raise Corrupt(f"sequence gap at line {n}")
            if event.get("v") != 3:
                raise Corrupt(f"line {n} (seq {event['seq']}) is not a v3 event")
            events.append(event)
        return events, len(tail)

    def append(self, events, torn, event):
        if torn:
            with open(self.log, "r+b") as fh:
                fh.truncate(self.log.stat().st_size - torn)
                os.fsync(fh.fileno())
            event = dict(event, repaired_torn_bytes=torn)
        event = {"seq": len(events) + 1, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **event}
        with open(self.log, "ab") as fh:
            fh.write(json.dumps(event, sort_keys=True).encode() + b"\n")
            fh.flush()
            os.fsync(fh.fileno())
        return event
```

```python
def write(store, actor, build):
    with store.lock():
        s, events, torn = load(store)
        fields = build(s)
        return None if fields is None else store.append(events, torn, {"v": 3, "actor": actor, **fields})
```

Check: end a scratch ledger with half a JSON object and no newline, then read, append and read again, and see every complete record and the new one come back;
then put a nonblank line that is not JSON before the last record, then one that is JSON and no object (`[]`), and see the reader raise `Corrupt` for each.

### check-under-lock: a check and the write it guards run under one lock

A value read before the lock is taken can be stale by the time the write lands, and a lock that no other writer of the file takes guards nothing.
Check the condition again inside the lock every writer of that file takes.

Bad:

```python
    with open(Path(ledger) / "deliver.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        shown = due(env, tid, field, value, key)
        if shown is None:
            return None
        message = text(shown)
        ok, out, err = effects.run("ledger", "ask", tid, message, "--to", "driver", "--as", "cos", "--json",
                                   "--key", key, env=env)
```

Good:

```python
def write(store, actor, build):
    with store.lock():
        s, events, torn = load(store)
        fields = build(s)
        return None if fields is None else store.append(events, torn, {"v": 3, "actor": actor, **fields})
```

```python
def cmd_answer(store, a):
    def build(s):
        item = item_of(s, a.item)
        need(item["status"] == "open", "item_closed", f"#{a.item} is {item['status']}: {item['answer']}")
        return {"kind": "answer", "item": a.item, "task": item["task"], "text": a.text}
    write(store, a.actor, build)
    return {"item": a.item}, f"#{a.item} answered"
```

Check: for each write you add, name the condition it depends on, and find that condition checked inside the lock every writer of the file takes (for the ledger, in the `build` that `write` runs).

### one-reader: one reader per file format

Two parsers of one file drift apart, and a file one of them accepts the other refuses.
Call the reader that exists and handle every result it returns; when there is none, write one module that every caller uses, Python by import and shell through its command line.

Bad:

```python
    try:
        lines = (Path(worktree) / ".cos/brief-check" / f"{item['sha']}.md").read_bytes().decode(errors="surrogateescape").split("\n")
    except (OSError, ValueError):
        return missing
    if lines[:1] != [f"# sha: {item['sha']}"]:
        return missing
```

Good:

```python
    brief_check = briefcheck.at_head(f.get("brief"), wt, head)
    if brief_check is None:
        brief_check, rules = [], [f"unverified: rules: {tid} has no brief"]
    else:
        listed = doc.get("rules", [])
        if not (isinstance(listed, list) and all(
                isinstance(r, dict) and all(isinstance(r.get(k), str) for k in ("id", "rule", "decision"))
                and RULE_ID.fullmatch(r["id"]) and DECISION.fullmatch(r["decision"]) for r in listed)):
            problems.append("rules: needs a list of {id, rule, decision}, each a string, its id R<n>, its decision "
                            "asked <item>, assumption or removed")
            listed = []
        ids = [r["id"] for r in listed]
        twice = sorted({i for i in ids if ids.count(i) > 1})
        if twice:
            problems.append(f"rules: the evidence's rules hold {', '.join(twice)} more than once")
        decisions, carried = {r["id"]: r["decision"] for r in reversed(listed)}, []  # an id's first entry
        for kind, *ev in brief_check:
            decision = decisions.get(ev[0]) if kind != "problem" else None
            if kind == "problem":
                problems.append(f"rules: {ev[0]}")
            elif decision == "removed":
                problems.append(f"rules: {ev[0]} is removed in the evidence, yet the brief check at {head[:7]} still "
                                "names it" + (f" UNASKED: {ev[1]}" if kind == "unasked" else ""))
            elif kind == "unasked" and decision:
                carried.append(f"unasked: {ev[0]} ({decision}): {ev[1]}")
            elif kind == "unasked":
                problems.append(f"rules: the evidence's rules lack UNASKED {ev[0]}: {ev[1]}")
        asked, unasked = (sum(kind == k for kind, *_ in brief_check) for k in ("asked", "unasked"))
        rules = [f"rules: {asked} asked, {unasked} unasked", *carried]
```

Check: `git grep -n '<the file name>' -- cos scripts`, and see every hit that reads the file go through the one reader (`verify.judge` reads `.cos/brief-check/<head>.md` through `briefcheck.at_head`).

### distinct-fixtures: give each input a test must tell apart its own value

A test passes for the wrong reason when two inputs the code must tell apart carry the same value, or when another rule already gives the answer the test expects.
Here the row meant for the hooks-path rule ended in `auth.json`, which the file-name rule refuses anyway; the fix ends it in `run.py`, which only the hooks-path rule refuses.

Bad:

```python
                             (".codex/hooks/x/.codex/hooks/y/auth.json", True)):  # \u017f, long s, casefolds to s
```

Good:

```python
    def test_a_codex_or_agy_teammate_is_refused_a_repo_that_holds_a_file_a_home_dir_deny_names(self):
        # A dotfiles repo: the ~/.netrc deny names a path in the home dir, so a file is refused by its name or its
        # path in the repo, committed or only staged.
        for path, commit in ((".netrc", True), ("fixtures/.netrc", True), (".ssh/config", True),
                             (".aws/credentials", False), (".codex/auth.json", True), (".env", True),
                             ("id_rsa.pem", False), (".config/gh/hosts.yml", True), (".codex/config.toml", True),
                             (".codex/history.jsonl", True), (".codex/hooks/.aws/credentials", True),
                             (".codex/hooks/AUTH.JSON", True), ("SECRETS/Prod.PEM", True),
                             (".codex/hooks/stop/.aws/credentials", True), (".codex/.env.example", True),
                             (".\u017fsh/config", True), (".env.d/setting", True),
                             (".codex/hooks/x/.codex/hooks/y/run.py", True),
                             (".env.EXAMPLE", True), (".codex/HOOKS.JSON", True), (".codex/HOOKS/x.sh", True),
                             (".codex/hooks/stop/.env.d/.env.sample", True), (".ssh/.env.example", True),  # \u017f, long s, casefolds to s
                             # Each of these by one rule alone: a key by its name outside .ssh/, a token file by its
                             # name, a key store and a state file by their suffix, a folder by its path from the top.
                             ("id_rsa", True), ("deploy/id_ed25519", True), ("keys/ID_ECDSA_SK", False),
                             ("old/id_dsa.bak", True), (".npmrc", True), ("ci/.pypirc", False),
                             (".git-credentials", True), ("keys/release.p12", True), ("infra/prod.tfstate", True),
                             ("infra/prod.tfstate.backup", True), (".kube/config", True),
                             (".gnupg/secring.gpg", False)):
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text("machine x login y password z\n")
            self.git("add", path, cwd=self.repo)
            if commit:
                self.git("commit", "-qm", path, cwd=self.repo)
            for spec, result in (("codex:gpt-6.2-astra:high", CODEX_RUN), ("agy:gemini-4-neon-xhigh", AGY_RUN)):
                with self.assertRaisesRegex(profiles.Error, f"would read {re.escape(str(self.repo / path))}"):
                    self.run_answer(spec, result, during=lambda args: self.fail(f"{args[0]} ran"))
            self.git("rm", "-q", "-f", "--", path, cwd=self.repo)
            if commit:
                self.git("commit", "-qm", f"no {path}", cwd=self.repo)
        self.assertEqual(self.run_answer("codex:gpt-6.2-astra:high", CODEX_RUN)[0][0], "ANSWER: 7")
```

Check: break the code so it reads the other input, or revert the rule under test, and see the test fail.

### docs-match-code: docs and help text say what the code does

README, `AGENTS.md`, `tests/*.md`, `cos help` and a script's usage line are read as the contract, and a reader trusts them over the code.
Change them in the commit that changes the behaviour, and let a test compare each literal usage or output line with what the code prints.

Bad:

```python
            "start <lead> --repo <dir> --branch <branch> --title <title> --brief <file> --done <text> "
            "[--profile <name>|default] [--harness <spec>] [--requires <skills>] [--check <cmd>] [--code-mode] [--dry-run]",
```

Good:

```python
    def test_bad_usage(self):
        for argv in (["--bogus"], ["--auto", "--auto"], ["x"]):
            with redirect_stderr(io.StringIO()) as err:
                self.assertEqual(watchdog.main(argv), 2, argv)
            self.assertEqual(err.getvalue(), "usage: cos watchdog [--auto]\n")
        self.assertEqual(self.sent(), [])
```

Check: for each command, flag or output you change, find every doc and usage line that names it, run the invocation each one shows, and see it do what the line says; a literal output example matches exactly.

### path-identity: compare paths by the file they name, not as typed

One folder has many spellings: `/var` and `/private/var`, a symlink, another case on a case-insensitive disk.
String equality, even of two `realpath` results, calls one folder two.

Bad:

```python
    top, _, gitdir = git(where, "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-common-dir") \
        .partition("\n")
    return os.path.realpath(top) == os.path.realpath(where) and os.path.realpath(gitdir.rstrip("\n")) == mine
```

Good:

```python
def same(a, b):
    """Whether paths a and b name one file, whatever their case or links."""
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False
```

Check: see a symlink and its target (`/var` and `/private/var` on macOS) count as one folder, two distinct folders as two, and on a case-insensitive disk one folder in two cases as one.

### report-failure: a failure is reported as a failure

A call that fails and returns what an empty result returns, or drops its cause, lets its caller report success or a failure nobody can act on.
Return or raise the failure with its cause, and tell it apart from a case the caller lets pass on purpose, as `patch_id` tells git failing apart from a diff that has no id.

Bad:

```python
def patch_id(wt, base, x):
    """The patch id of x's diff from its merge-base with base, else b""."""
    fork = subprocess.run(["git", "-C", wt, "merge-base", base, x], capture_output=True).stdout.strip()
    diff = subprocess.run(["git", "-C", wt, "diff", fork, x], capture_output=True).stdout
    return (subprocess.run(["git", "patch-id"], input=diff, capture_output=True).stdout.split() or [b""])[0]
```

Good:

```python
def patch_id(wt, base, x):
    """The id git patch-id --verbatim gives the diff (DIFF), run in an empty repo borrowing worktree wt's objects, from
    the one merge-base of base and x to x, as bytes: b"" for an empty diff, one that holds a NUL (patch-id reads no byte
    past it) or a count of merge-bases other than one; Refused when git fails."""
    plain = {**{k: v for k, v in env().items() if k not in ("GIT_DIFF_OPTS", "GIT_EXTERNAL_DIFF", "GIT_ATTR_SOURCE")},
             **QUIET}
    alone = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_ATTR_NOSYSTEM": "1"}  # no config

    def run(what, args, data=b"", where=wt, **more):
        try:
            done = subprocess.run([*GIT, "-C", where, *args], input=data, capture_output=True, env={**plain, **more},
                                  timeout=60)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise Refused(f"git {what}: {e}") from None
        if done.returncode:
            err = done.stderr.decode(errors="replace").strip().splitlines() or ["no output"]
            raise Refused(f"git {what} failed: {err[-1]}")
        return done.stdout

    forks = run("merge-base", ("merge-base", "--all", base, x)).split()
    if len(forks) != 1:
        return b""
    objects = os.fsdecode(run("rev-parse", ("rev-parse", "--path-format=absolute", "--git-path", "objects"))[:-1])
    with tempfile.TemporaryDirectory() as empty:  # an OSError of its own is the caller's to catch
        run("init", ("init", "-q", "--bare", "--template=", f"--object-format=sha{1 if len(base) == 40 else 256}", empty),
            **alone)
        diff = run("diff", (*DIFF, forks[0].decode(), x, "--"), where=empty, GIT_OBJECT_DIRECTORY=objects, **alone)
    return b"" if b"\0" in diff else (run("patch-id", ("patch-id", "--verbatim"), diff).split() or [b""])[0]
```

Check: make each call you added fail for real (a missing repo, a nonzero exit, a timeout) and see the caller report the failure with its cause;
for each case it lets pass on purpose,
assert the result where it is decided (`python3.13 scripts/test.py test_verify.PatchId` passes a base commit the repo lacks and sees `verify.Refused` name `git merge-base failed: fatal: Not a valid commit name <sha>`, while a base that holds the head, whose diff is empty, keeps nothing).
