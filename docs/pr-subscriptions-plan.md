# PR subscriptions: plan

Status: phases 1 to 3 are built on the `subs` branch (2026-11-25); phase 4 (leads) is not. Written before the build, so the sections below describe the design. Each decision has a tag. **Settled** means the user asked for it. **Proposed** means this plan suggests it. **Open** means it needs an answer before the build.

## Goal

Today three mechanisms decide who gets a PR's WAKE: the ledger task (cos leads and `cos watch` solo tasks), the push claim, and the "no owner" offer to a session on the branch. The first match wins, and when that one session is gone, nobody else is tried. This plan replaces push claims and solo tasks with one store: an ordered list of subscribers per PR. Each WAKE goes to one subscriber, and the next one is tried if delivery fails.

| Decision | Tag |
|---|---|
| Wake routing moves out of ledger tasks into its own store. | Settled |
| The store is JSON, guarded by a lock for both reads and writes. | Settled |
| A PR has an array of subscribers. | Settled |
| One subscriber acts on each WAKE. If the send to the first fails, it goes to the second, and so on. A subscriber whose send failed is marked `offline`, not removed, so its record stays. | Settled |
| Each subscriber records its Reason address. The address is used first, and the native conversation ID is the fallback. | Settled |
| `cos decide` records its decisions on subscribed PRs in `subscriptions.json`, through the subs interface. | Settled |
| The protocol loop (`docs/protocol-loop-design.md`) is a separate system. It uses this store to notify the right owner and is not changed by this plan. The subs interface stays general: any caller can subscribe a conversation to a PR. | Settled |
| The heartbeat stays the one GitHub poller. Subscriptions are a separate module and store, and the heartbeat calls them in its cycle. | Proposed |
| Leads move to subscriptions last, in their own PR (phase 4). | Proposed |

## What the code does today

Facts below come from the code and from local state, read on 2026-11-25.

- **Two hooks can race.** `cos/bin/claim.py` reads the claim, compares, then writes it with no lock. `prstate.save` swaps files atomically, so the file never corrupts, but with two concurrent hooks the last writer wins. That writer can be the older push.
- **`unwatch` silences everyone.** `cos unwatch` sets `declined` on the whole claim, so it stops wakes for every session.
- **Closing a session does nothing.** Nothing is written when a session ends. The heartbeat learns the session is gone only at its next wake, from `reason-network who`.
- **Dead claims pile up.** 6 of the 14 claims in `~/.local/state/cos/.sessions/claims` can never get a PR:
  - 2 are on `main`;
  - 2 are on `pr-assets/*` branches;
  - 2 point at local remotes (`live/origin`, `live2/origin`), which `proven()` accepts because its URL regex takes any `x/y` path.

  The heartbeat reads all 6 every cycle (shortcut at `heartbeat.py:1178`).
- **A strict loader is required.** `prstate.load` returns `{}` on a parse error. A writer that loads with it would wipe the store.
- **Addresses map 1:1 to conversations.** Reason's local `sessions` table (`~/.reason/network/network.db`) keys each session by `claude-code:<session_id>`, the same string cos stores as `conv`. All 115 rows map one name to one key. This suggests an address is stable for the life of a conversation and changes only when the conversation changes. (Inference: name reuse after a row is pruned is unverified.)
- **The Reason call is cheap.** `reason-network who --json` takes 28 ms, so the push hook can capture the address inline.
- **Solo tasks get more than claims do.** A `cos watch` PR gets the full lead treatment in `heartbeat.py` `act()`:
  - CI round counting and `ci-rounds:` alerts;
  - `unresolved:` escalation;
  - a `ready` item in `cos queue`, which `cos decide` can merge;
  - an inbox item when the session is gone.

  `review_queue.py`, `revive.py`, `identities.py` and `directory.py` branch on `kind=solo`. A push claim gets only the WAKE packet.

## Approaches weighed

| Approach | For | Against | Pick |
|---|---|---|---|
| A. A separate daemon with its own GitHub reads | Fully independent | A second poller doubles GitHub calls and duplicates the per-owner GraphQL batching. A second launchd job. | No |
| B. A separate dispatcher that reads the heartbeat's `pr-state.json` snapshots | No second poller | Its timing is coupled to the heartbeat's writes. Two processes take the lock. The heartbeat still needs the store to know what to read. | No |
| C. A subscriptions module and store (`cos/bin/subs.py`) that the heartbeat calls: `keys()` before the GitHub read, `dispatch(read)` after | One poller, one lock holder per cycle, a clean seam. It can become B later without changing the store. | Ties the module to the heartbeat's cycle | **Yes** |

## Store

**Files.** The data lives in `<state root>/.sessions/subscriptions.json`. The lock is a separate file, `<state root>/.sessions/subscriptions.lock`. `os.replace` swaps the data file's inode, so a lock taken on the data file itself would lock nothing.

```json
{
 "v": 1,
 "prs": {
  "https://github.com/o/r/pull/12": {
   "repo": "o/r", "head_repo": "o/r", "branch": "feat", "number": 12, "state": "OPEN", "ended_at": null,
   "subscribers": [
    {"conv": "claude-code:9fb9…", "address": "juans-gaitan-0xjgv-2/cos-claude-10", "address_at": "…",
     "worktree": "/Users/juan/Code/cos", "via": "push", "status": "active",
     "since": "…", "push": {"sha": "…", "at": 1795607607},
     "offline": {"at": "…", "why": "send failed"}}
   ],
   "decisions": [
    {"id": "…", "verdict": "approve", "reason": "…", "sha": "…", "kind": "ready", "at": "…", "by": "human"}
   ]
  }
 },
 "branches": {
  "o/r feat": {"repo": "o/r", "branch": "feat", "expires": "…", "subscribers": ["…same shape…"]}
 }
}
```

- **`branches`** holds pushes that have no PR yet. The heartbeat promotes an entry to `prs` once a PR shows up for it (see Lifecycle).
- **Subscriber key** is `conv`. A conversation appears at most once per PR, so a lead's own push and its `cos start` subscription merge into one entry.
- **Array order is failover order.** The first subscriber is tried first. A new subscriber is appended to the end. (Proposed. The alternative is to try the last pusher first, since it is most likely the one still working.)
- **`status`** is `active`, `offline` or `declined`:
  - `offline` means its session ended, or a send to it failed. `offline.at` and `offline.why` keep the record of when and why.
  - `declined` means it ran `cos unwatch`.
- **`via`** is `push`, `pr-create`, `watch` or `start`.
- **`decisions`** holds `cos decide` verdicts for the PR, one per head commit (see Decide).

**Lock rules:**

1. Every read-modify-write runs under `LOCK_EX`: load strictly, apply a function, save atomically with `prstate.save`.
2. A plain read takes `LOCK_SH`.
3. Nobody holds the lock across a GitHub read or a Reason send. The heartbeat reads under `LOCK_SH`, does its network work, then applies its changes in one `LOCK_EX` update. That update re-reads the file and merges per subscriber, so a hook's write from mid-cycle survives.
4. Acquire with `LOCK_NB`, retrying every 50 ms, for at most 5 s in a hook and 30 s in the CLI. On timeout:
   - a hook appends one line to `.sessions/hook.log` and exits 0, so it never blocks the agent;
   - the CLI exits 1 with the reason.
5. The strict loader handles bad files:
   - a missing file reads as empty;
   - unreadable or invalid JSON refuses the write and raises the heartbeat alert `subscriptions:` with the path.

   No code path may replace a bad store with `{}`.

**Event log.** Subscribe, decline, offline, back-online, failover, decision, promote, end and prune events append to `.sessions/subscriptions.jsonl` under the same lock. `cos watches --serve` reads it for its feed; it reads the solo ledger's events today.

## Lifecycle

**Subscribe.** Each source adds or updates the caller's subscriber entry:

| Source | When | Writes |
|---|---|---|
| `cos claim-hook` on `PostToolUse` (`git push`) | Its push passes `proven()` | a subscriber in `branches[repo branch]` with `push.sha` and `push.at`, plus its address |
| `cos claim-hook` on `PostToolUse` (`gh pr create`) | The command's output contains a PR URL | a subscriber in `prs[url]` directly, `via: pr-create` (Proposed; must verify, see step 0) |
| `cos watch <url> [--take]` | Run by an agent | a subscriber in `prs[url]`, `via: watch` |
| `cos start` | A lead starts (phase 4) | the lead's conversation in `prs[url]`, `via: start` |

The push hook gets two new refusals:
- a remote that is not on `github.com`, which removes the junk claims seen above;
- the repo's default branch, read from `refs/remotes/<remote>/HEAD`.

**Each push is counted once.** The current rule stays: a push is claimed at most once, keyed by `(sha, pushed)`. It now applies per subscriber, not per branch. A second session's push adds a second subscriber and replaces nobody.

**Promote.** At the start of each heartbeat cycle, the keys to read come from `prs` (open ones) and `branches` (as `…/tree/<branch>` keys). After the read, `watches.find_pr`'s rule picks each branch entry's PR: the PR whose head is at the subscriber's pushed SHA, else the newest open one. The branch entry's subscribers then merge into `prs[url]`. This keeps the existing guard against an older PR on a reused branch.

**Dispatch.** Each WAKE goes to one subscriber, the PR's **owner** (`prs[url].owner`, a conv). The owner is sticky: it keeps every WAKE until a send to it fails. For each open PR with flags:

1. **Skip if delivered.** The PR's `wake_key` is marked delivered when any subscriber got it, in the existing `Cycle` marks, keyed `(url, wake_key)`. A delivered key goes to nobody else.
2. **Try the owner first.** If the owner is `active` and live, send to it, and stop when the send succeeds. The first WAKE for a PR with no owner starts at the head of the array.
3. **On failure, walk the array in order**, skipping the failed owner. The first subscriber that receives the send becomes the new owner. For each subscriber tried:
   1. **Find the target.** If the stored address appears live in the cycle's one global `who --json` read (which already skips `agent: cli`), use it. Otherwise call `conversation_address(conv)`, and when it returns a different address, store the new one. One `who` per cycle replaces one call per subscriber, and the `conv` lookup covers an address that moved.
   2. **No live session:** mark the subscriber `offline` (`why: gone`) and try the next one.
   3. **Send the packet.** `reason-network send` exits 0: record the delivery (who got it, at what head) and stop. It exits non-zero: mark `offline` (`why: send failed`) and try the next one.
4. **A failed Reason read changes nothing.** If the global `who` read or a `conv` lookup fails, the PR is skipped this cycle and no subscriber is marked offline. A Reason outage must not take every subscriber offline.
5. **The packet names the fallback.** Its current text gains one line: `You own this wake. Next if you don't answer: <address>.` The last line stays `cos unwatch <url> stops these.`
6. **Nobody reachable.** If every subscriber is offline or declined, `owner` is cleared and the PR's `missed` is set to `{"key": <wake_key>, "packet": <text>}`. You get one pop-up per (PR, head), listing each offline subscriber's resume line (`cd <worktree> && claude --resume <id>`), newest first.

**Back online.** An offline subscriber becomes `active` again in either case:
- its stored address, or its `conv` lookup, shows a live session in a later cycle. That check costs nothing extra, because the global `who` read is already made;
- its `SessionStart` hook fires with `source: resume`.

If the PR still has a `missed` packet, the first subscriber back gets it and becomes owner.

**No takeover on return.** A subscriber that comes back while another owns the PR is set `active`, but it does not take over and gets nothing. The current owner keeps every WAKE until a send to it fails. Wakes are never spread across subscribers. Only `cos watch <url> --take` moves ownership on purpose.

**Other notices are broadcast.** The PR-ended line goes to every active subscriber. A WAKE asks one session to act; an end notice asks nobody to act.

In phases 1 to 3, a PR that a ledger task tracks is still skipped here, as claims are skipped today. Phase 4 removes that rule.

**Session end and start** (phase 2). `cos claim-hook` reads `hook_event_name`:
- `SessionEnd`: every subscriber with this `conv` becomes `offline` (`why: session ended`). Dispatch then skips it without spending a send on it.
- `SessionStart` with `source: resume`: those subscribers become `active` again, and their address is refreshed. For each of their PRs with a `missed` key, the hook prints the latest packet, which Claude Code adds to the resumed session's context. That PR then counts as delivered to this subscriber. This replaces the solo inbox item.

A crash or a killed Rex pane fires no `SessionEnd`, so the Reason check stays the source of truth. The hooks only make the common case cheaper and faster.

**Unwatch.** `cos unwatch <url>` sets only the caller's subscriber to `declined`. That caller's later pushes keep it declined, and the next subscriber in the order takes over the wakes. `cos unwatch <url> --all` declines every subscriber, for a human shell with no conversation.

**Take.** `cos watch <url> --take` moves the caller to the front of the array, so it gets the next WAKE first. Without `--take`, `cos watch` appends the caller to the end.

**Decide.** `cos decide` keeps its interface and its rules. For a subscribed PR, it writes through `subs.decide()`:
- the decision is appended to `prs[url].decisions` under `LOCK_EX`, with `id`, `verdict`, `reason`, `sha`, `kind`, `at` and `by: human`;
- a second approve or reject for the same PR and head is refused under the lock, as `ledger decide` refuses one today;
- a `decision` event goes to `subscriptions.jsonl`;
- `review_queue.decided()` reads `decisions` to drop the PR from the queue until its head moves.

A reject sends its reason to the first active subscriber, using the same failover as a WAKE. A PR a ledger task tracks still goes through `ledger decide`.

**End and prune.**
- **Merged or closed PR:** every subscriber that is not declined gets the existing one-line end notice once (`tell_ended` already accepts many recipients). You get one pop-up, unless you merged the PR yourself. Then the entry is marked ended.
- **Pruning:** ended entries are deleted after 7 days. `branches` entries are deleted at `expires`, which is 7 days after the last push (Proposed).
- **The `.sessions/claims/` directory** is deleted in phase 3, after the migration.

## What solo watches and claims keep

| Feature today | After |
|---|---|
| WAKE packet to the owner | To the first reachable subscriber in order. A failed send marks it offline and tries the next one. |
| One owner at a time (`--take`) | Kept. `--take` moves the caller to the front of the order. |
| CI round count, `ci-rounds:` alert | Kept, keyed by PR instead of task. The alert goes to you as a pop-up. |
| `unresolved:` escalation | Kept per PR, as a pop-up |
| `ready` item in `cos queue`, merged by `cos decide` | Kept. `review_queue.py` reads subscribed PRs, and `cos decide` records to `prs[url].decisions` through `subs.decide()`. |
| Inbox item when the session is gone | Replaced: the pop-up with the resume line, plus the missed packet replayed by `SessionStart` |
| `cos revive` skipping solo tasks | Nothing to skip: subscriptions are not Rex panes |
| "No owner" offer to a session on the branch | Unchanged. Its text still says `cos watch <url>` |

## Changes by file

| File | Change | Phase |
|---|---|---|
| `cos/bin/subs.py` (new) | Lock, strict load, atomic update, schema checks, `subscribe`, `decline`, `set_status`, `take`, `delivered`, `decide`, `promote`, `end`, `prune`, `keys()`, migration, event log | 1, 3 |
| `cos/bin/claim.py` | Write through `subs.subscribe`. Refuse non-GitHub remotes and the default branch. Capture the address. Dispatch on `hook_event_name`. Parse `gh pr create`. | 1, 2 |
| `cos/bin/heartbeat.py` | `Untracked.keys` reads subs. `act` walks the subscribers in order with failover. `wake_owner` becomes `wake_first`. `release` becomes `subs.end`. Address-first lookup. In phase 3: delete the `kind=solo` branches in `locate`, `reopen`, `reach` and `act`, and port CI rounds and escalation to the subscription path. | 1, 3 |
| `cos/cli.py` | `watch` and `unwatch` move to subs. `--take` now reorders, and `unwatch --all` is added. `_solo`, `_ledger` and `_release` are deleted. Help text changes. | 3 |
| `cos/bin/review_queue.py` `decide()` and `decided()` | A subscribed PR's decision goes through `subs.decide()`, and `decided()` reads `prs[url].decisions` | 3 |
| `cos/bin/watches.py` | Rows and feed come from subs and `subscriptions.jsonl`, not claims and the solo ledger | 1, 3 |
| `cos/directory.py` | Shows a PR's subscribers. This fixes the gap where push-claim owners are invisible. | 1 |
| `cos/bin/review_queue.py`, `revive.py`, `identities.py` | Remove the `kind=solo` branches; the queue reads subscribed PRs | 3 |
| `README.md`, `CHANGELOG.md` | Rewrite "Who gets a WAKE", the commands table, the hook JSON (add the `SessionStart` and `SessionEnd` entries) and the solo-sessions section | each |
| `cos/agents/*`, `skills/teammates/SKILL.md`, `~/.claude/CLAUDE.md` "cos" section | Check every `cos watch` and `--take` mention | 3 |
| `~/.claude/settings.json`, `~/.claude-work/settings.json` | Add the hook entries. These are manual: cos does not install hooks. | 2 |

## Migration

Migration runs once, under the lock, when `subscriptions.json` does not exist:
- each file in `.sessions/claims/` becomes a `branches` entry, and a declined claim becomes a declined subscriber;
- in phase 3, each open `solo` ledger task (`review`, `active` or `blocked`) becomes a `prs[url]` subscriber, `via: watch`.

Old files stay readable for one release, and nothing reads them after the switch. Running the migration twice is a no-op.

## Success criteria (each one a test seen to fail first)

1. **The lock holds under concurrency.** 20 parallel hook processes subscribe 20 conversations to one PR, and all 20 entries are present. Without the lock, the test loses entries.
2. **One subscriber acts, the next is the fallback.** Two sessions push the same branch, so the PR has 2 subscribers in push order. Use a fake binary, as in `tests/cos-heartbeat.sh`.
   - Both live: one cycle makes exactly 1 `reason-network send`, to the first subscriber, and the packet names the second as the fallback.
   - The send to the first exits non-zero: the first is marked `offline` with `why: send failed` and is still in the array, and the same cycle sends to the second.
   - A later cycle at the same head sends nothing.
2b. **A Reason outage marks no one offline.** With `who` failing, a cycle sends nothing and changes no status.
2c. **Recovery.** An offline subscriber seen live in a later cycle becomes `active` again. Everyone offline: one pop-up per head and `missed` set. The first subscriber back gets the missed packet. A subscriber that comes back while another owns the PR stays out: the owner gets the next WAKE.
3. **No-ops change nothing.** A no-op or failed push adds no subscriber and changes no `push`. This test exists today, and it now runs per subscriber.
4. **Bad remotes are refused.** A push to the default branch or a non-GitHub remote writes nothing.
5. **Unwatch is per subscriber.** After A runs `cos unwatch`, only A is declined: B gets the next wake. A's later push leaves A declined. With `cos watch --take`, B moves ahead of A.
6. **Session end is honoured.** After `SessionEnd`, A is `offline` (`why: session ended`), and the next wake goes to B without trying A. With A the only subscriber, you get one pop-up with A's resume line and `missed` is set.
6b. **Decisions persist.** `cos decide <id> approve` on a subscribed PR appends one entry to `decisions`. A second approve at the same head is refused, the PR leaves `cos queue` until its head moves, and a reject's reason reaches the first active subscriber.
7. **Resume replays the wake.** `SessionStart` with `source: resume` sets A active again and prints the missed packet.
8. **A moved address is followed.** The stored address is not live, the `conv` lookup returns a new one, the store is updated, and the send goes to the new address. The same `wake_key` is not resent.
9. **Branch reuse is handled.** A branch entry with an older merged PR on the same branch promotes to the new PR, not the old one.
10. **Endings are clean.** A merged PR sends one end notice per subscriber and marks the entry ended, and the entry is pruned after 7 days. A branch entry with no PR is pruned at `expires`.
11. **A corrupt store is safe.** The heartbeat raises `subscriptions:`, every writer refuses, and the file is unchanged.
12. **Migration is complete and idempotent.** The 14 current claim files and the open solo tasks import into the expected entries, and a second run changes nothing.
13. **The views agree.** `cos watches --json` and `cos directory <url>` list the same subscribers as the store.

## Phases (one PR each)

0. **Spike, not merged.** Settle the facts in "Verify first".
1. **Store and claims.** Add `subs.py`, the lock and the migration of claims. The push hook writes subscriptions; the heartbeat reads them and wakes the first reachable subscriber. `watches` and `directory` read them. Solo tasks are untouched. Criteria 1–5, 8–13 (2, 2b, 2c included).
2. **Session hooks.** `SessionEnd`, `SessionStart` resume, missed-packet replay and `gh pr create`. Criteria 6, 7.
3. **Solo off the ledger.** `cos watch` and `unwatch` move to subs, solo features are ported, open solo tasks are migrated, and every `kind=solo` path is deleted, and `cos decide` writes to `decisions`. Delete `.sessions/claims/`. Criterion 6b.
4. **Leads.** `cos start` subscribes the lead, and the heartbeat's "ledger task wins" rule goes. The ledger keeps task state, evidence and `rex-agents` resume; only wake routing moves. This is a separate decision once phases 1 to 3 have run for a while.

## Verify first (phase 0)

Each item below is unproven. Its answer can change the design.

1. **Does a resumed conversation keep its Reason address?** Start a session, note its address, exit, run `claude --resume <id>`, and compare. Also check whether `--resume` keeps `session_id`. (Inferred yes from the 1:1 `sessions` table.)
2. **Can Reason reuse a name for a different conversation after its row is pruned?** If it can, the address-first lookup needs a check against `conv`.
3. **What happens to `reason-network send` to an offline address?**
   - If Reason queues the message and delivers it when the conversation resumes, dispatch can send to offline subscribers directly, and the `missed` replay goes away.
   - If not, the send fails or is lost.
4. **Do the hook events behave as assumed?** Claude Code's `SessionEnd` input (`session_id`, `reason`), `SessionStart`'s `source: resume`, and whether `SessionStart` stdout reaches the session's context.
5. **Does a Bash `PostToolUse` hook see stdout?** It must, through `tool_response`, to read the URL that `gh pr create` prints.
6. **Does Codex have session hooks?** If not, Codex keeps `cos watch`, and the heartbeat's Reason check alone detects its end.

## Open

- **Failover order.** Is it array order (first subscriber first, as this plan has it) or most recent pusher first?
- **Prune windows.** 7 days for ended PRs and for branch entries with no PR.

## Hook facts (Claude Code docs, checked 2026-11-25)

- **`SessionEnd`** has a 1.5 s budget by default, so its lock wait is at most 1 s. Its `reason` is one of `clear`, `resume`, `logout`, `prompt_input_exit` or `other`. The docs don't say whether it fires on a crash or kill, so the heartbeat's Reason check stays the source of truth.
- **`SessionStart`** with `source: resume`: plain stdout is added to the session's context. `claude --resume` keeps the same `session_id`; `--fork-session` makes a new one (`source: fork`).
- **`hook_event_name`** is in every hook input.
- **Bash `PostToolUse` input** carries `tool_response`. Its fields are probably `stdout`, `stderr` and `interrupted`, but that is unconfirmed: log one real payload.
- **`"if": "Bash(git *)"`** does not match `gh`. Catching `gh pr create` needs a second handler:

```json
{"hooks": {
 "PostToolUse": [{"matcher": "Bash", "hooks": [
   {"type": "command", "if": "Bash(git *)", "command": "cos claim-hook"},
   {"type": "command", "if": "Bash(gh *)", "command": "cos claim-hook"}]}],
 "SessionStart": [{"hooks": [{"type": "command", "command": "cos claim-hook"}]}],
 "SessionEnd": [{"hooks": [{"type": "command", "command": "cos claim-hook"}]}]}}
```

## `cos/bin/subs.py` interface (frozen for the build)

```python
class Corrupt(Exception)   # unreadable or invalid store: never overwritten
class Busy(Exception)      # lock not acquired within `wait`
def store(root=None) -> Path                  # <state_root>/.sessions/subscriptions.json (+ .lock, .jsonl siblings)
def read(root=None) -> dict                   # LOCK_SH, strict; a missing file reads as empty()
def update(fn, root=None, wait=5.0)           # LOCK_EX: strict load -> fn(state) -> prstate.save; returns fn's value
def empty() -> dict                           # {"v":1,"prs":{},"branches":{},"migrated":{}}
def log(state, event)                         # queues an event; update() appends queued events to subscriptions.jsonl
def subscriber(conv, address, worktree, via, push=None) -> dict
def add_branch(state, repo, branch, sub) -> bool        # dedupe by conv; each (sha, pushed) counted once per subscriber; declined stays declined
def add_pr(state, url, sub, take=False) -> bool         # append; take=True moves the caller to the front and makes it owner
def promote(state, repo, branch, url, fields)           # merge branch subscribers into prs[url]
def owner(state, url) -> str | None
def set_owner(state, url, conv)
def set_status(state, conv, status, why=None, url=None) # active|offline|declined; offline records {"at","why"}
def decline(state, url, conv=None)                      # conv=None declines everyone
def decide(state, url, record) -> bool                  # False if an approve/reject already exists at record["sha"]
def decisions(state, url) -> list
def end(state, url, pr_state)
def prune(state, now)                                   # ended entries after 7 days, branch entries past "expires"
def keys(state) -> list[str]                            # open PR URLs + https://github.com/<repo>/tree/<branch>
def migrate_claims(state, root)                         # once, recorded in state["migrated"]["claims"]
def migrate_solo(state, tasks)                          # once, recorded in state["migrated"]["solo"]
```

Schema additions beyond the Store section: `prs[url].owner` (a conv or null) and `prs[url].missed` (`{"key", "packet"}` or null).

**Lock waits:** 1 s in `SessionEnd`, 5 s in the other hooks, 30 s in the CLI.

## Not covered

Cross-machine subscribers: the "no owner" offer is still limited to this machine. PRs from forks: the existing shortcut stays. Installing hooks from cos.
