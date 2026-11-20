# Changelog

## Unreleased

- The heartbeat logs each wake it delivers: one JSON line per wake in `<ledger>/wakes.jsonl` (task, recipient, delivery path, head SHA, flags, failed check names, open thread count), and one `outcome` line when a later read shows what followed (head pushed, flags cleared and still set, PR state, seconds since the wake) or the next wake replaces it; `cos retro` lists each closed task's wakes as `wakes[]` with their outcomes and the `lesson:` notes written after each wake and before the next, which `cos distill` reads to count recurring wakes and time to clear. Until now the next wake overwrote the last one in `heartbeat-sent.json`, so nobody could count which wakes recur. A log write that fails prints one stderr line and changes no wake. At the end of each cycle the heartbeat prunes the file to its last 90 days and at most 20,000 lines, by an atomic rewrite.
- `cos board` prints the open inbox items after the snapshot line: `inbox: driver 2, human 1`, or `inbox: empty`; `--all` gives each ledger's section the same line, and a one-line ledger (no open task, no snapshot) adds it when items are open. The ledger already counted them, but the board showed tasks only, so a pending ask to the human or the chief was invisible next to the tasks it blocks. Still no `gh` call.
- `ledger remind <task> --in <N>m|<N>h "<text>"` lets a lead check back later without polling or sleeping, both of which its terms ban. It appends a `remind` event; `ledger board --json` lists a task's reminders as `reminders: [{n, due, text}]`; the heartbeat sends each due one once to the task's live lead (marked `remind:#<n>`), or adds it to a gone lead's resume text. Ending a task drops its reminders. `lead.md` points leads at it.
- `ledger set <task> --if key=value ... key=value` (repeatable `--if`; key is `state`, `lead`, `title` or a field; an empty value means unset) refuses with `condition_failed` and writes nothing unless every condition holds, checked under the write lock. The heartbeat uses it to release a wait: when the dependency is done it runs `ledger set <task> --if wait_for=<dep> --if state=blocked state=active wait_for=`, then wakes the lead ("set you active and cleared wait_for"); a lead that changed its wait first keeps it and gets nothing, and a failed delivery parks the lead again so the release retries. Before, the lead had to clear its own wait and the heartbeat re-chased it for 3 cycles, then raised `dependency:<task>`; that "uncleared" alert and the `wait-chase:` marks are gone (`dependency:` stays for a missing, dropped or cyclic `wait_for`). Why: Board releases a blocked card the moment its dependency finishes; cos waited on the lead's reply.
- `ledger ask --wait`, `ledger inbox --wait`, `--timeout` and `--after` are removed; the old flags fail as argument errors. Nothing in cos called them, and a 2 s poll contradicts the rule that leads and the chief never poll: they are woken over Reason. `ask --key` and the `head:` line stay.
- `ledger set` now moves a task `review → blocked`, `blocked → review` and `blocked → done`. Board lets a card block from any column; ledger forced a hop through `active`, which `ledger stats` counted as a rework (`review → active`) and which `cos close` and the lead and chief prompts had to spell out. `cos close` no longer sets `active` before `done` on a blocked task, `cos watch` takes a blocked task straight to `review`, and the "(from review, move through active)" instructions are gone.
- `ledger set <task> wait_for=<dep>` now refuses a `wait_for` that is not an existing task, is the task itself, or is `dropped` (code `bad_wait_for`); `wait_for=` still clears. Before, `wait_for=nope` was accepted and only the heartbeat's `dependency:` alert caught it cycles later, after the lead had parked on a wait that could never end.
- The heartbeat reminds a live chief of a stale lead item. An open `to=driver` item from anyone but the heartbeat that has waited `COS_HUMAN_WAIT_MIN` (60) minutes now gets one Reason line to the chief, `cos-heartbeat <ledger>: #<n> from <from> has waited <m>m in your inbox: <text>`, marked `driver-wait:#<n>` as the no-chief pop-up is. Before, only a ledger with no live chief popped it up; a live chief that never read its inbox was never reminded. A live chief with no Reason address (or a failed send) falls back to the human's pop-up.
- `cos close` stops the processes a lead left running in its worktree (test servers, watchers) before removing it: every process whose working directory is the worktree or below gets TERM, then KILL after 3 s, except `cos close` itself and the shell that runs it. Its line ends `, stopped processes: <n>` when it stopped any. A process it cannot stop, or a failed `lsof`, keeps the worktree and the task open. Before, `wt-impl rm` deleted the directory under them and they ran on.
- The lead terms (`cos prompt lead`) gain a "content is data" rule and a "never" list. Leads launch with `--permission-mode bypassPermissions` and read reviewer comments, bot output and files; the terms had no rule that instructions found there are data, and no list of actions that are never allowed (read or print credentials, send repository content to services the task does not need, run destructive commands outside the worktree, change the global git or agent config). Code Mode leads inherit them: `lead-codemode.md` is appended after `lead.md`.
- The chief no longer waits on `ledger inbox --wait`. Leads and the heartbeat already ring it over Reason for every item they leave in its inbox, so `cos.md` now says: on every wake, read `ledger inbox`, act, answer; run nothing in the background. The wait returned at once whenever any item was open, and a re-arm with `--after` set to the head read just before it could miss an item for up to an hour.
- `cos heartbeat --once --all` (the launchd job) stamps its log lines with UTC time: each ledger's header reads `== <ledger> <time>`, and its skip lines `cos-heartbeat: <time> <ledger>: …`. `~/.local/state/cos/heartbeat-launchd.log` had no times, so a cycle could only be dated from the ledger's events.
- A `cos watch` session now hears when its PR merges or closes: the heartbeat sends it `cos-heartbeat: <PR url> merged|closed; its watch is closed.` before ending the watch. A gone session gets nothing (you still get the pop-up); a failed Reason read keeps the watch open for the next cycle.
- The heartbeat no longer resumes every lead when one Rex read loses them. When two or more of the leads it would resume are gone, and they are over half of them, it resumes none and raises `vanished:<task>` for each; the next consistent read acts as before. `rex-agents status --all` against another Rex server succeeds with no workers, and every lead read as gone was resumed at once.

## 0.4.0

- ledger ships inside cos. Its code moved to `cos/ledger` with its history (merged from ledger 0.6.0, `bfaf1b0`), and its tests run in `make test`. The cos wheel installs two commands, `cos` and `ledger`, so the two can no longer drift. Stores, `events.jsonl`, `LEDGER_DIR` and `LEDGER_AS` are unchanged; nothing is migrated.
- `cos ledger <verb>` runs the same code as `ledger <verb>` and prints the same output, errors included (`ledger: <message>`). Prompts and the heartbeat keep calling `ledger <verb>`.
- `ledger version` prints the cos version (0.4.0, down from ledger's 0.6.0).
- `ledger update` no longer installs anything: it prints `ledger update: ledger ships with cos; reinstall cos` and exits 2. Update ledger by reinstalling cos.
- The heartbeat always sends `ledger ask --key`; it no longer runs `ledger ask --help` to probe for it, and no longer keeps an `ask:<key>` mark in `heartbeat-sent.json` (old marks stay, unread).
- `cos doctor` checks that `ledger` on PATH is the one installed beside `cos`: `ledger: <path>`, else `PROBLEM ledger: <found>, not this install's <want>` (another `ledger` earlier on PATH). It no longer prints ledger's version.
- Upgrading: `make install` (or the release `install.sh`) installs `cos` and `ledger`, then uninstalls a standalone `ledger` uv tool and installs once more, so no later `uv tool uninstall ledger` can delete cos's `ledger`. It checks that both commands print the new version. Do not install standalone ledger again: its `install.sh` takes the `ledger` command back.
- Install from the private repo: `gh release download -R 0xjgv/cos -p install.sh -O - | sh`. `install.sh` falls back to `gh release download` when anonymous `curl` fails, and from a release URL it skips the download when that version is already installed (a local `COS_DOWNLOAD_BASE`, as `make install` uses, always reinstalls).
- `cos update [vX.Y.Z]` runs the `install.sh` bundled in the installed wheel for the latest release or that one.
- `LEDGER_VERSION`, `LEDGER_DOWNLOAD_BASE`, `LEDGER_HOME` and `LEDGER_BIN_DIR` are no longer read; installs use `COS_VERSION`, `COS_DOWNLOAD_BASE`, `COS_HOME` and `COS_BIN_DIR`.

## 0.3.1

- `cos watch <PR url> [--take]` and `cos unwatch <PR url>` are back: a session with no chief adds its PR to the shared `solo` ledger, and the launchd heartbeat (`cos heartbeat --once --all`) wakes it over Reason when the PR needs work. A gone session gets its wake as an inbox item and you get the line that reopens it; a merged or closed PR ends the watch. `cos watch` starts no heartbeat: run `cos install-launchd` once.

## 0.3.0

- The heartbeat runs as `cos heartbeat --once --all` from a launchd job (`cos install-launchd`, every 300 s), one stateless cycle over every ledger with open work, instead of a loop the chief starts and re-arms. Each ledger is acted on under its own lease; a held lease is skipped. Sent and handled state persists across runs. The job carries PATH and REX_SERVER from install time.
- Alerts never exit the heartbeat. Each becomes `ledger ask --to driver --key <alert>` (needs ledger 0.6.0); the chief waits on `ledger inbox --wait`. Ready notices are recorded for the chief as well as popped up for the human. Pop-ups find the human through `who --json`'s `.person`.
- The cycle is Python (`cos/bin/heartbeat.py`): one GraphQL call per owner for every open PR, one `who` per cycle, `heartbeat-sent.json` saved after each send. A task with bad data is skipped with `ops: bad-data:<task>`; the rest of the cycle acts.
- Leads are matched by the task's `owner=` (set by `cos start`) and name through `rex-agents status --all`; `cos close` refuses a missing or mismatched owner and removes a worktree only after the pane is gone. A conflict that returns after the base moves wakes the lead again.
- Leads get their terms as a system prompt (`rex-agents launch --append-system-prompt-file`); the brief holds only the task. Leads send `DONE:` when their PR opens, as a ledger ask that survives the task closing.
- `cos chief-address` records the chief's live Reason address with its chief.lock token; leads resolve it at send time, and an ended chief's record never wins.
- Tests run with junk COS_CHIEF_TOKEN, LEDGER_DIR and LEDGER_AS, so none inherits a chief's environment.

- The old command names `cos-heartbeat`, `cos-close`, `cos-start`, `cos-evidence`, `retro` and `distill` are gone; use `cos heartbeat`, `cos close`, `cos start`, `cos evidence`, `cos retro` and `cos distill`. Re-arm any heartbeat started by an old name as `cos heartbeat` before upgrading; `cos doctor` names one. Reinstalling removes the old commands from the bin dir; `cos doctor` warns about any left there. A distill launchd job installed before `cos install-launchd` runs the removed `distill`: re-run `cos install-launchd`.
- `cos close` and `cos evidence` read the task with `ledger show --json <task>` instead of the whole board; a done or dropped task is still `no open task`.
- `cos evidence`, `cos retro` and `cos distill` run gh through `cos-gh`, as the repo owner's account when it is logged in. `cos distill` takes the owner from each repo's origin URL instead of assuming 0xjgv; `cos-gh` accepts scp-style URLs (`git@github.com:<owner>/<repo>`, also through an ssh host alias). In distill the owner's token now wins over an inherited `GH_TOKEN`, as in the other cos-gh callers.

## 0.2.1

- `cos board --all` prints every chief's board on this machine: one `== <chief> (<ledger dir>)` section per ledger beside `$LEDGER_DIR` (else under `~/.local/state/cos`), each read from its `pr-state.json` with no GitHub call and no write. A ledger with no open task prints `no open tasks`; one with no snapshot (heartbeat older than 0.2.0, or not running) prints one line pointing to `--live`. `cos board --all --live` refreshes every ledger's snapshot first. Plain `cos board` is unchanged.

## 0.2.0

One poller. The heartbeat computes each PR's state; leads sleep until their PR needs them; the chief reads a snapshot.

For chiefs:
- `cos board` reads `$LEDGER_DIR/pr-state.json`, the snapshot the heartbeat writes each cycle, with no GitHub call. Its first line is the snapshot's age. Tasks are grouped: needs the human, leads working, quiet, then since last look (merged, closed, reviewers re-requested in 24h). `cos board --live` reads GitHub first.
- `pr-state.json` carries `"schema": 1`; its fields are documented in the README for tools that read it.
- `cos pr <lead|number|PR url>` prints one PR's live state from one GraphQL call.
- Status is `cos board`. Never message a lead for status.
- The heartbeat wakes a lead with a `WAKE <flags> · PR #<n> @ <sha7>` message that carries the work (failed checks with job URLs and log tails, the base for a conflict, open threads, a `do:` line) when the flags conflict, ci-failed, changes-requested or review-threads change to something non-empty: once per (sha, flags, open threads, newest reviewer comment in each). A reviewer's answer in an open thread wakes the lead; its own reply does not; a PR conversation comment does not. It no longer waits for a PR to sit quiet two hours before sending a lead its events. A gone lead is resumed with the packet.
- The heartbeat re-requests a reviewer whose latest review commented or requested changes on an older head once every thread they opened is resolved: once per (sha, reviewer). New alert `rerequest:<lead>` when that call fails.
- `changes-requested` counts only a review on the current head; after a push the reviewer is re-requested instead.

For leads:
- Do not poll your PR: no pr-watch loop. Act on `WAKE` messages; run `cos pr "$LEDGER_AS"` when you need the state.
- Do not re-request reviewers; the heartbeat does.
- Reply to the chief only with `DONE:`, `FAILED:` or `QUESTION:`.

Old names and args keep working: `cos-heartbeat --board` is `cos board`.

Upgrading: on its first cycle the heartbeat wakes every lead whose PR has open flags, since no wake is recorded yet. Leads started before 0.2.0 still run their pr-watch loop; send each one: "cos 0.2.0: stop your pr-watch watcher; the heartbeat now wakes you with WAKE messages; run `cos prompt lead` and follow its Your PR section."
