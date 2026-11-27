# One Owner per PR: design

Status: design for review. No code changes yet. Base at writing: main @ 6397568, after the one-poller stack (#101, #102, #105, #106, #107) and #109.

## Decision

- Every PR has an `Owner`. An `Owner` is a Restate virtual object keyed by one agent: a lead is `<ledger>/<task>`, and any other agent is its conversation (`claude-code:<uuid>`, `codex:<id>`). The agent that pushes a PR becomes one of its candidate Owners through the claim hook. `cos watch` adds one, and `cos watch --take` puts one first.
- `Lead` is renamed `Owner`. A lead is an `Owner` with a ledger task, and only such an `Owner` gets the tick supervision: resume, chase, reminders, wait release and Reason status. "Lead" stays the role word for a ledger task's agent.
- One wake path. `PR` alone decides who is next. `Owner` alone decides how to reach its agent. `PR` offers each due wake to one candidate at a time (`Owner.offer`), and the `Owner` reports what happened (`PR.report`). A failed delivery marks that candidate offline with its reason, and `PR` offers the wake to the next one. Nobody left sets `missed`, and the first candidate back takes it. These are today's rules for sessions, kept as they are.
- Leads join the same chain. A lead's entry is pinned at the front of its PR's chain, so a lead alone on its PR behaves as before. Sessions behind a lead get a wake only when the lead's session ends, its send fails or its resume fails.
- The `PR` object keeps the subscriber list, `take` and `decline`, the failover order, the ack timer, `missed`, the settle rule, `ended` and the prune. Its `leads` map is folded into the subscriber list. Delivery, re-requests, the ready notice and the end notice move to `Owner`.
- Migration on the mini is additive. A session's `Owner` key is its conversation, which is what every live subscriber entry already holds in `conv`. No `Lead` state exists there, so the service rename moves no state.

Runner-up: `PR` calls `Owner.deliver` and awaits the answer, which keeps today's synchronous loop. It loses because it holds the `PR` key while an `Owner` runs Reason sends or a 2-minute resume, and a gone lead's resume cannot finish inside the call anyway (section 4).

## 1. Why two wake paths exist

### Today

| Path | Who gets a read | Who delivers | Evidence |
|---|---|---|---|
| A PR with a bound lead | Each bound `Lead`, through `Lead.observe` | `Lead`: a Reason send to a live lead, or a resume at the next `Lead.check`. Never failed over. | `objects.py:421-427`, `lead.py:214-247`, `lead.py:487-504` |
| Every other PR | Nobody. `PR.observe` delivers itself. | `PR`: address lookup, send, ack timer, failover, `missed`, pop-ups | `objects.py:159-204`, `objects.py:440-461` |

While `leads` is non-empty, `PR.observe` runs no session delivery and no ready pop-up (`objects.py:437-439`), sends no re-request, and its end notice tells nobody (`objects.py:276`). A bind clears the sessions' `pending`, `missed` and `ready` (`objects.py:307-308`).

The two paths duplicate four mechanisms. Each has its own settle state and hurry (`objects.py:451-455`, `lead.py:223-231`), wake dedup (`delivered` at `objects.py:191`, `wake.key` at `lead.py:216-222`), re-request rule (`objects.py:248-260`, `lead.py:257-266`), and end notice (`objects.py:273-297`, `lead.py:339-393`).

### The case that started this

On the mini, the cos-corgea chief pushed Corgea/fusion#820 from its own conversation. The chief runs with `LEDGER_AS=driver`, so the claim hook sends no `lead` (`claim.py:202-207`). The push subscribed the branch, and `Branch.promote` moved the chief to the PR as a plain subscriber. The chief has no Reason address, so `deliver` marked it offline `gone` (`objects.py:171-174`), and `nobody` set `missed` (`objects.py:140-146`). The human saw empty `Lead` and `Ledger` tabs in the Restate UI and nothing for the chief. After this change the chief has an `Owner` object, `claude-code:faa3cf8f-…`, which shows the PRs it holds and their wakes.

## 2. Data shapes

### 2.1 Owner keys

| Agent | Key | Grammar |
|---|---|---|
| A lead | `<ledger>/<task>` | `LEAD_KEY`, `([\w.-]+)/([\w.-]+)` (`objects.py:24`), each part a `NAME` (`objects.py:23`) |
| A Claude Code session | `claude-code:<session id>` | `identities.OWNER`, `(claude-code\|codex):([^\s:]+)` (`identities.py:10`) |
| A Codex session | `codex:<thread id>` | same |

The two grammars cannot overlap. `NAME` has no `:`, and every conversation key holds one. A conversation id may hold `/`, as in `codex:a/b`, but that key also holds `:`, so `LEAD_KEY` refuses it. The key's grammar is the `Owner`'s kind. The kind is never stored, so a lead-kind `Owner` with a conversation key cannot exist.

`OWNER_KEY` is the union of the two grammars. `Owner.observe`, `offer`, `retire` and `get` accept both kinds. `Owner.check` and `Owner.stale` accept only the lead kind and refuse any other key with a `TerminalError`.

Three things are called "owner" today. This doc keeps them apart.

| Name | What it is | After |
|---|---|---|
| `PR` state `owner` | the conversation that holds the latest delivered wake (`objects.py:190`) | the `Owner` key that holds it |
| task field `owner` | the conversation that launched a lead, which resumes it (`lead.py:158`) | unchanged |
| `owner_of(key)` | the repo's login, the `Poller` key (`objects.py:76-77`) | renamed `login_of` in PR O1 |

### 2.2 `PR` state

**Subscriber entry.** Today: `{conv, address, worktree, via, status, since, push, offline, lead?}` (`objects.py:50-53`).

| Field | After | Notes |
|---|---|---|
| `owner` | **new.** The `Owner` key. It is the identity: `merge`, `decline`, `session` and the ack match on it. | A session's `owner` equals its `conv`. |
| `conv` | The latest conversation, or null for a lead bound by its ledger and not yet pushed. | The SessionEnd and SessionStart hooks still find entries by `conv` (`claim.py:157-168`). |
| `lead` | Deleted. A lead entry is one whose `owner` matches `LEAD_KEY`. | |
| `via` | `push`, `watch`, `unwatch` as today, plus `ledger` for a bound lead | |
| `status`, `offline.why` | as today, plus `offline.why: "resume failed"` for a lead | |
| `address`, `worktree`, `since`, `push` | unchanged | `address` stays for `PR.decide`'s fallback (`objects.py:267`). |

**Object state.**

| Field | Today | After |
|---|---|---|
| `subscribers` | session entries only | every candidate. Lead entries first, in bind order. |
| `leads` | `{"<ledger>/<task>": {via, since}}` | deleted. Folded into `subscribers`. |
| `owner` | a conversation | an `Owner` key |
| `pending` | `{key, to, at, gen}` | `{key, to, at, gen, phase}`. `phase` is `offered` while the `Owner` tries, `delivered` once it reports, `retry` after a failed Reason read. A missing `phase` reads as `delivered`. |
| `wake`, `missed`, `delivered`, `notified` | as today | unchanged. `delivered` values are `Owner` keys. |
| `settle` | sessions only, cleared when due (`objects.py:456`) | every PR. Kept until a wake is delivered, which is the `Lead` rule today (`lead.py:224-226`). |
| `no_checks`, `last`, `ready`, `decisions`, `ended`, `told` | as today | unchanged. `told` is keyed by `Owner` key. |
| `popped`, `rerequested` | the session ready pop-up and re-request marks | moved to the duty `Owner`'s `prs[pr]` |

### 2.3 `Owner` state

Today a `Lead` holds one PR's marks flat, with `of` naming the PR they belong to. A task that moves to another PR clears them (`lead.py:35`, `lead.py:561-564`). One `Owner` can hold several PRs, as the chief does, so the PR-scoped marks go into a map.

| Field | Kind | Type | Replaces |
|---|---|---|---|
| `prs` | both | `{pr_key: entry}` | `of` and the flat `PR_SCOPED` fields |
| `prs[pr].s`, `.cycle`, `.acted` | both | the last read forwarded, its cycle, the cycle acted on | `pr`, `pr_cycle`, `acted` |
| `prs[pr].offer` | both | `{key, gen, packet, next, at}` or null. A wake offered and not yet delivered or failed. | the `Lead`'s `settle.due` mark (`lead.py:224-226`, `lead.py:487-489`) |
| `prs[pr].wake` | both | `{key, id, open, at}`. `key` is the PR's `wake_key` alone, with no `@<task owner>` suffix. | `wake` (`lead.py:210`) |
| `prs[pr].ci` | both | the CI round, as today | `ci` |
| `prs[pr].rerequested`, `.ready` | both | per-head marks | `rerequested` and `ready`, and for sessions `PR.rerequested` and `PR.popped` |
| `prs[pr].evidence`, `.stalled`, `.end` | lead | as today | `evidence`, `stalled`, `end` |
| `task`, `dir`, `wait`, `seen`, `chase`, `resumed`, `reminded`, `alerts` | lead | as today, per task | unchanged |

A lead acts only on `prs[<its task's pr>]`, as it acts only on its task's PR today (`lead.py:557-558`, `lead.py:612-614`). `Owner.retire` with no argument clears everything when the task leaves the board (`lead.py:674-678`). `Owner.retire {pr}` drops one entry when `PR.prune` clears that PR, so a session `Owner` with no PR left holds no state.

### 2.4 One owner per piece of state

| State | Owner | Everyone else |
|---|---|---|
| The candidate order, `take`, `decline`, which candidate is offered the wake, the ack timer, `missed` and its pop-up | `PR` | An `Owner` learns its turn from `Owner.offer` and the name of the next candidate from the offer's `next`. |
| How to reach an agent: Reason lookup and send for a session, and send, resume or hold for a lead | `Owner` | `PR` sees only the reported result. |
| A PR's settled read and its no-checks clock | `PR` | The `Owner` reads them in the `s` it is sent. |
| Per-agent marks: outcome lines, CI rounds, re-requests, ready notice, evidence, stalled, end | `Owner` | `PR` keeps `told` only, to know when every candidate has heard the end. |
| Which ledger task leads a PR | `Ledger`, through `PR.bind` and `PR.unbind` | `PR` stores the lead entry. |

## 3. The wake chain

The chain is the subscriber list in walk order. This section is the contract. Every rule except the five marked **new** is today's rule, with its current home.

### 3.1 Walk order

When a wake is due, `PR` offers it to the first candidate in this order:

1. Each lead entry, in bind order, that is active or offline with a revivable reason. A lead entry is pinned: `--take` cannot move a session ahead of it. **New**, because leads are not in the chain today.
2. `PR.owner`, when it is a session entry and active. This is `candidates()` today (`objects.py:122-123`).
3. Every other entry in list order that is active, or offline with a revivable reason.

The revivable reasons are `gone`, `send failed`, `session ended` and `resume failed`. They are today's `revive` reasons (`objects.py:210`) plus `resume failed`. Declined entries and `no ack` entries are skipped. A `no ack` entry comes back only through its own push, a `take` or a SessionStart resume, as today.

Today `revive` looks up every offline entry before each wake and marks the live ones active, even the ones the wake never reaches (`objects.py:207-215`, `objects.py:457`). After the change, an offline entry is tried when the walk reaches it, and the `Owner`'s lookup decides. The wake goes to the same candidate. The difference is that an offline entry behind the one that took the wake stays offline in `cos watches` until a walk reaches it. **New.**

### 3.2 Delivery results

`Owner.offer` ends with one `PR.report`:

| Result | Session `Owner` | Lead `Owner` | `PR` then |
|---|---|---|---|
| `delivered` | Reason lookup found an address, and the send worked (`objects.py:175-183`). | The lead is live and the send worked, or a gone lead's resume carried the packet, or a release delivered it. | `owner`, `delivered[key]`, `pending.phase: delivered`, clears `missed`. It arms `PR.timeout` for a session entry only. |
| `failed`, `why` | `gone`: no address (`objects.py:171-174`). `send failed` (`objects.py:177-180`). | `send failed`: a live lead whose send failed, with `no-worker:` raised as today (`lead.py:241-243`). `resume failed`: a gone lead whose resume failed, with `no-worker:` (`lead.py:503-504`). | Marks the entry offline with `why`, and offers the wake to the next candidate. |
| `deferred` | never | The lead is gone and its next `Owner.check` resumes it, or its pane is unreadable (`owner:`, `vanished:`, `unread`), or its task waits on a dependency. This is today's "wake stays due" (`lead.py:232-234`, `lead.py:407-409`). | Keeps `pending.phase: offered`. No timer and no failover. |
| `unread` | The Reason `who` read failed (`objects.py:168-169`). | never | Changes nothing else and sets `phase: retry`. The next read offers again, and during a failover a retry timer does (`objects.py:201-204`). |

A report counts only when its `key`, `gen` and `owner` match `pending`. A late report for an older offer changes nothing, as `gen` guards `PR.timeout` today (`objects.py:187-189`, `objects.py:468-470`).

### 3.3 Every way a candidate stops holding a wake

| Cause | Today | After | Test today |
|---|---|---|---|
| The send fails | `deliver` marks `send failed` and tries the next (`objects.py:177-180`) | `Owner` reports `failed`, `PR` walks on. A lead too: **new**. | `test_a_failed_send_marks_offline_and_the_second_gets_it` |
| No live Reason address | `gone`, next (`objects.py:171-174`) | `Owner` reports `failed: gone`. A lead with no live pane is resumed instead and reports `deferred`. | `test_a_subscriber_with_no_live_session_is_offline_gone` |
| No ack within `COS_ACK_MIN` | `PR.timeout` marks `no ack` and fails over (`objects.py:464-474`) | unchanged, session entries only. A lead has no ack timer, as today. Its unanswered wake raises `unresolved:` at `COS_WAKE_STALE_MIN` (`lead.py:657-671`). | `test_an_unacked_wake_fails_over_after_the_timeout` |
| The session ends (SessionEnd hook) | `PR.session live:false` marks `session ended` and hands a pending wake on in the same call (`objects.py:497-506`) | unchanged, matched by `conv`. It applies to a lead entry that holds the conversation: the lead's pending wake goes to the next candidate. **New** for leads. | `test_an_ending_owner_hands_its_pending_wake_to_the_next_subscriber_at_once` |
| The resume fails | `Lead` alerts `no-worker:` and keeps the wake due (`lead.py:503-504`) | `Owner` reports `failed: resume failed` with the same alert, and `PR` walks on. **New.** | `test_a_failed_resume_alerts_and_a_due_wake_resumes_the_lead_with_its_packet` |
| Declined | `cos unwatch` (`objects.py:359-374`) | unchanged for session entries. A lead entry is never declined, so `cos unwatch <url>` from outside a session still leaves the lead its PR (`objects.py:365`). A lead leaves a PR through `PR.unbind`. | `test_cos_watch_and_unwatch_go_through_restate_and_toggle_back` |
| Unbound | `PR.unbind` drops the lead from `leads` (`objects.py:386-402`) | drops the lead entry. A push-made entry whose task never confirmed it becomes a session entry keyed by its `conv`, because today that pusher is already a session subscriber too (`objects.py:336-337`). A pending wake it held goes to the next candidate. | `test_a_push_binding_is_confirmed_by_its_task_or_unbound` |

### 3.4 Nobody left, and the first back

- **Nobody left.** The walk ends with no candidate. `PR` clears `owner` and `pending` and sets `missed`. It pops up the human once per head with a resume line for each offline session entry, newest push first (`objects.py:140-156`). Offline lead entries are left out of the pop-up. Their `Owner` has already raised `no-worker:` to the chief through its `Ledger`, as today.
- **A push back.** `PR.subscribe` from any candidate offers `missed` again (`objects.py:343`, `objects.py:352`). Unchanged.
- **A take.** `cos watch --take` makes the session `owner` and offers `missed` to it. Unchanged.
- **A session resume.** The SessionStart hook calls `PR.session live:true`, which assigns `missed` without a Reason send and returns the packet for the hook to print (`objects.py:486-496`, `claim.py:178-182`). `PR` then sends that `Owner` `Owner.offer` with `delivered: true`, so it records the wake and sends nothing. Unchanged for sessions.
- **A lead back.** **New.** Two cases, and only one may record a delivery it did not make.
  - **Resumed here.** Before a resume `Owner.check` reads `PR.get` (shared), so a resume of a lead whose PR holds `missed` carries that packet in its resume text, as the due packet rides the resume today (`lead.py:494-496`). After the resume succeeds, it sends `PR.session {owner, live: true, delivered: true}`, which assigns `missed` as delivered. The resume text was the delivery.
  - **Found live with no resume** (its pane reappears after a failed resume, or a person reopened it). `Owner.check` sends `PR.session {owner, live: true}` with no `delivered`. `PR` then offers `missed` through the normal `Owner.offer`: the `Owner` sends the packet over Reason and reports `delivered` or `failed`, and only a `delivered` report clears `missed`. A lead entry has no ack timer, so the report is the only thing that may clear it.
  - A session resume is unaffected: its SessionStart hook prints the packet `PR.session` returns, so its `delivered: true` stays.
- **Live owner kept.** A candidate that comes back does not take a PR whose `owner` is live and active (`objects.py:493-494`). A pinned lead that comes back gets the next wake, not the one a session already holds.

### 3.5 Mixed chains

| Chain | Event | Result |
|---|---|---|
| lead only | a due wake, lead live | The lead gets it, as today. |
| lead only | lead gone | `deferred`. The next `Owner.check` resumes it with the packet, as today. |
| lead only | the resume fails | `failed: resume failed`, then nobody. `missed` is set with no human pop-up and with `no-worker:` to the chief. The next successful resume takes `missed`. The observable result for a lead alone is today's. |
| lead, then session S (S pushed to the lead's branch, or ran `cos watch`) | lead live | The lead gets it. S gets nothing, as today. |
| lead, then S | the lead's SessionEnd with a wake pending | S gets the wake at once, with "Next if you don't answer: none." **New.** Today S gets nothing until the lead is resumed. |
| lead, then S | the lead's resume fails, or its send fails | S gets the wake. **New.** |
| lead, then S | the lead is back | The lead gets the next wake. S keeps the wake it holds until it acks or fails. |
| two leads from two ledgers | a due wake | The first lead in bind order gets it. The second gets every read, for its own end and close, but no wake unless the first fails. **Changed.** Today each bound `Lead` delivers on its own (`objects.py:425-427`). |
| sessions only | any | today's rules, unchanged |

## 4. How failover works once delivery lives in `Owner`

Judged by one question: does the chain stay exactly today's, with one place that owns "who is next"?

| | A. `PR` awaits `Owner.deliver` | B. `PR` offers, `Owner` reports (picked) | C. `Owner`s forward to each other | D. A `Wake` object per due wake |
|---|---|---|---|---|
| How | `deliver` (`objects.py:159-183`) stays a loop. Each `lookup` and `send` becomes `await ctx.object_call(Owner.deliver)`. | `PR` sends `Owner.offer` and returns. `Owner` sends `PR.report`. `PR` walks on, arms the ack timer, or sets `missed`. | `PR` sends the wake to the head `Owner`. On failure that `Owner` sends it to the next `Owner`, read from the offer or from `PR.get`. | `PR` creates a `Wake` keyed `<pr>:<wake_key>`, which walks the chain and owns its timers. |
| Who is next | `PR` | `PR` | `PR` for order, `take` and `decline`. Each `Owner` for forwarding. | `PR` for order. `Wake` for the walk. |
| Holds a key across effects | the `PR` key, through each Reason send (60 s timeouts) and any lead effect | only the `Owner`'s own key | the `Owner`'s | the `Wake`'s |
| A gone lead | Its resume runs on the next tick, outside the call. The call can only return "later", so A needs a report path anyway. | `deferred`, then a later report | as B | as B |
| Races | none inside the loop | A late report for an old offer. `gen` guards it, as it guards `PR.timeout` today. | A `decline` or `take` while a forward is in flight goes to a stale successor. | A new wake key while an old `Wake` walks. `PR` must cancel it. |
| Await rule (one-poller.md 3.3) | `PR` awaits `Owner`, so `Owner` may never await `PR`. That bans the shared `PR.get` read in 3.4. | No exclusive handler awaits another. `Owner` reads `PR.get`, which is shared. | as B | `PR` and `Wake` both write who holds the wake. |
| Verdict | Smallest diff. It breaks the lead case, and it holds every `PR` key behind an agent's effects. | **Pick.** One place owns order, ack and `missed`. One place owns reaching the agent. The wire protocol is two handlers. | Rejected. Two places own "who is next", and a forward in flight can skip a `take`. | Rejected. A third object for state `PR` already holds, and two writers of `owner`. |

B's cost is one extra hop per candidate, an `object_send` each way within the same server. A chain of three failures is six sends, not three. The latency is milliseconds against a 60 s poll. Inferred, not measured. The tests that assert a hand-off "in the same call" (`test_an_ending_owner_hands_its_pending_wake_to_the_next_subscriber_at_once`) change to wait for the send.

## 5. Handlers and idempotency keys

### 5.1 `PR`

| Handler | Change | Idempotency key of the sends it makes |
|---|---|---|
| `subscribe` E | The entry's `owner` is `<ledger>/<task>` when the push carries `lead`, else `conv`. A lead entry goes to the front, which today's `bind_lead` does by silencing the sessions (`objects.py:300-314`). | `Owner.offer`: `offer:<pr>:<wake_key>:<owner>:<gen>` |
| `decline` E | Session entries only. `conv: null` declines every session entry. | none |
| `bind`, `unbind` E | Write or drop a lead entry. `unbind` hands a pending wake on. | unchanged: `bind:<pr>:<ledger>/<task>:<slot>`, `unbind:…` |
| `observe` E | Grace, `last`, settle, then the walk. Sends `Owner.observe` to every lead entry and to the duty `Owner`. | `Owner.observe`: `oobserve:<owner>:<cycle>:<pr>` (was `lobserve:`). Hurry: unchanged. |
| `report` E **new** | `{owner, key, gen, result, why}` from `Owner.offer`, or `{owner, end: true, ok}` from an end notice | the next `Owner.offer`, and `PR.timeout`: `timeout:<pr>:<wake_key>:<owner>:<gen>` (unchanged) |
| `timeout` E | unchanged, session entries only | as today |
| `session` E | Takes `conv` (the hooks) or `owner` (`Owner.check`). With `live: true` it sends `Owner.offer` with `delivered: true`. | `offer:<pr>:<wake_key>:<owner>:<gen>:resumed` |
| `prune` E | Also sends `Owner.retire {pr}` to each entry. It is still held while a lead entry exists (`objects.py:513`). | `retire:<owner>:<pr>:<ended at>` |
| `decide` E, `get` S | unchanged. `decide` keeps its own lookup and send (`objects.py:263-270`), because `cos decide` prints who was told from the call's answer. | as today |

**Duty `Owner`.** The duty `Owner` does the PR's re-requests, ready notice and stalled notice. It is the first lead entry, else `PR.owner` when active, else the first active session entry. `Owner.observe` carries `duty: true` for it and `watched: true` when a non-declined `cos watch` entry exists (`ingress.py:103-104`).

**End.** On the first MERGED or CLOSED read, `PR` sends `Owner.observe` to every non-declined entry not yet in `told`. A lead entry counts as told once sent, because its `Owner` keeps acting on each later read until its task closes (`lead.py:339-393`). A session `Owner` reports `ok` after its send, or after a lookup that read Reason and found no address, which is today's "given up" (`objects.py:287-292`). `ended` and the prune follow once every entry is told.

### 5.2 `Owner`

| Handler | Kind | What | Key |
|---|---|---|---|
| `observe` E | both | Lead: today's `Lead.observe` on `prs[pr]`, with the settle moved to `PR`. Session: the end notice, and with `duty`, re-request and, with `watched`, the ready pop-up. | `oobserve:<owner>:<cycle>:<pr>` |
| `offer` E **new** | both | Stores `prs[pr].offer`, tries delivery (3.2), and sends `PR.report`. With `delivered: true` it records the wake and sends nothing. A session packet ends with today's footer (`objects.py:135-137`). A lead packet has no footer, as today. Either packet carries `round <k>` from the `Owner`'s CI round. | `report:<pr>:<wake_key>:<owner>:<gen>:<result>` |
| `check` E | lead | today's `Lead.check`. It also delivers a held offer: resumes a gone lead with it, or sends it once the pane is readable. When the lead is live again or resumed, it sends `PR.session {owner, live: true}`. | `check:<ledger>/<task>:<slot>` (unchanged) and `back:<pr>:<owner>:<slot>` |
| `stale` E | lead | unchanged. It alerts and fails nobody over. | `stale:<owner>:<wake id>` |
| `retire` E | both | No argument: clear everything (task left the board). `{pr}`: drop `prs[pr]`. | `retire:<ledger>/<task>:<slot>` (unchanged), `retire:<owner>:<pr>:<ended at>` |
| `get` S | both | unchanged | |

`Ledger` is unchanged but for the name of the handlers it sends (`ledger.py:13`, `ledger.py:183-188`). `Owner` calls `Ledger.log` and `Ledger.report` as `Lead` does (`lead.py:186-193`, `lead.py:581-593`). A session `Owner` has no ledger. Its escalation is the human's pop-up, which is today's re-request failure path (`objects.py:255-257`).

Await rule: no exclusive handler awaits another. `Owner.check` awaits `PR.get`, which is shared. `Branch.subscribe` awaiting `PR.subscribe` stays the one exclusive await (`objects.py:557`).

## 6. Behavior map

Homes: **PR** is `cos/durable/objects.py`. **Owner/s** is a session `Owner`, and **Owner/l** is a lead `Owner`, both in `cos/durable/owner.py` (today `lead.py`). **Ledger** is `cos/durable/ledger.py`. Test files keep their names but for `test_durable_lead.py`, which becomes `test_durable_owner.py`.

### `tests/test_durable_pr.py`

| # | Test | Lands in | Change |
|---|---|---|---|
| 1 | `test_the_first_subscriber_gets_one_send_naming_the_fallback` | PR walk, Owner/s send and footer | none. The footer's next comes from the offer's `next`. |
| 2 | `test_a_new_wake_key_goes_to_the_same_owner` | PR walk from `owner` | none |
| 3 | `test_a_failed_send_marks_offline_and_the_second_gets_it` | Owner/s `failed`, PR walks on | none. The second send comes one report later, so the test waits for it. |
| 4 | `test_a_failed_who_read_changes_nothing` | Owner/s `unread`, PR | none |
| 5 | `test_an_unacked_wake_fails_over_after_the_timeout` | PR `timeout` | none |
| 6 | `test_a_who_failure_during_failover_retries_instead_of_losing_the_wake` | PR retry timer on `unread` | none |
| 7 | `test_a_stale_push_does_not_ack` | PR `subscribe` | none |
| 8 | `test_a_malformed_wake_key_fails_terminally` | PR `observe` | none |
| 9 | `test_the_owner_pushing_acks_and_another_subscriber_does_not` | PR, matched on `owner` | none |
| 10 | `test_a_declined_owner_stays_declined_when_its_timeout_fires` | PR | none |
| 11 | `test_nobody_left_sets_missed_and_pops_up_once_per_head` | PR `nobody` | none. The pop-up lists session entries only. |
| 12 | `test_a_subscriber_with_no_live_session_is_offline_gone` | Owner/s `failed: gone` | none |
| 13 | `test_the_first_subscriber_back_gets_the_missed_packet` | PR `subscribe`, then the walk | none |
| 14 | `test_a_subscriber_seen_live_returns_without_taking_over` | PR walk (3.1) | **changed.** Owner and sends are the same. Subscriber 1 stays `offline` until a walk reaches it, where it is `active` today. |
| 15 | `test_an_ended_pr_tells_each_non_declined_subscriber_once` | PR end fan-out, Owner/s notice | none |
| 16 | `test_a_failed_end_notice_is_retried_for_that_subscriber_only` | Owner/s report, PR `told` | none |
| 17 | `test_a_bound_lead_silences_the_subscribers` | PR lead entry, Owner/l | **changed.** It becomes "a pinned lead takes the wake, ready, re-request and end duty, and the session behind gets the end notice only". It asserts `oobserve:` keys and no `leads` key. |
| 18 | `test_a_pr_that_ends_while_bound_tells_no_subscriber_after_the_unbind` | PR end | **changed.** The session entry hears the end once, with the lead. The unbind after it sends nothing. |
| 19 | `test_a_prune_keeps_a_bound_pr_until_its_last_lead_unbinds` | PR `prune` | none. A lead entry holds it in place of `leads`. |
| 20 | `test_a_reviewer_past_the_head_is_re_requested_once_per_head` | duty Owner/s | none |
| 21 | `test_a_failed_re_request_pops_up_once_and_is_not_retried_at_that_head` | duty Owner/s | none |
| 22 | `test_a_pr_with_no_flags_sends_nothing` | PR | none |
| 23 | `test_prune_clears_an_ended_pr_at_its_own_end_and_its_poller_key_and_keeps_a_live_one` | PR `prune`, `Owner.retire {pr}` | none. It also asserts that the `Owner` state is gone. |
| 24 | `test_a_reopened_pr_wakes_again_for_the_same_state` | PR | none |
| 25 | `test_a_pr_that_turns_healthy_before_the_timeout_does_not_fail_over` | PR | none |
| 26 | `test_an_end_notice_with_no_address_waits_for_a_successful_read` | Owner/s report not ok | none |
| 27 | `test_an_end_notice_with_no_session_and_no_address_is_given_up` | Owner/s report ok | none |
| 28 | `test_an_ending_owner_hands_its_pending_wake_to_the_next_subscriber_at_once` | PR `session`, the walk | none in effect. The second send comes after the call returns, so the test waits. |
| 29 | `test_an_ending_subscriber_that_is_not_the_owner_leaves_the_owner_its_wake` | PR `session` | none |
| 30 | `test_an_ending_owner_with_no_wake_pending_gives_up_the_pr` | PR `session` | none |
| 31 | `test_an_ended_session_seen_live_at_the_next_wake_is_revived` | PR walk offers the `session ended` entry, and Owner/s looks it up | none |
| 32 | `test_a_resumed_session_takes_the_wake_it_missed_without_a_reason_send` | PR `session`, `Owner.offer` with `delivered: true` | none. It also asserts the `Owner` recorded the wake. |
| 33 | `test_a_resume_leaves_a_live_owner_its_pr` | PR | none |
| 34 | `test_a_resume_leaves_a_missed_wake_to_the_session_that_took_the_pr` | PR | none |
| 35 | `test_a_declined_subscriber_ending_or_resuming_changes_nothing` | PR | none |
| 36 | `test_a_malformed_session_call_fails_terminally` | PR | none. It adds a malformed `owner`. |
| 37-41 | `SettleRuleTests` (`test_a_new_key_waits_for_one_confirming_read`, `test_another_key_needs_its_own_confirming_read_but_keeps_the_cap`, `test_pending_checks_hold_a_seen_key_until_the_cap`, `test_a_rollup_still_pending_counts_as_pending`, `test_a_conflict_alone_is_due_at_once`) | `prstate.wake_due` | none |
| 42 | `test_a_burst_across_two_reads_is_one_wake` | PR settle | none |
| 43 | `test_ci_failed_waits_for_running_checks_and_names_every_failure` | PR settle, Owner/s packet | none |
| 44 | `test_a_hung_check_holds_the_wake_only_until_the_cap` | PR settle | none |
| 45 | `test_a_conflict_alone_wakes_at_once` | PR settle | none |
| 46 | `test_a_new_key_held_to_settle_retires_the_pending_wake_so_its_timer_fails_nobody_over` | PR | none |
| 47 | `test_the_owners_push_on_a_promoted_branch_acks_its_wake_with_no_tick` | Branch, PR ack | none |
| 48 | `test_a_push_forwarded_to_an_open_pr_still_waits_on_the_branch_for_the_poller` | Branch | none |
| 49 | `test_a_push_after_the_pr_ended_stays_on_the_branch_for_its_next_pr` | Branch | none |
| 50 | `test_prune_clears_a_promoted_branch_a_week_after_its_last_push` | Branch | none |

### `tests/test_durable_decide.py`

| # | Test | Lands in | Change |
|---|---|---|---|
| 51 | `test_a_cos_watch_pr_pops_up_once_per_head_and_is_decided_once_per_head` | PR `ready` item and `decide`, and the pop-up from the duty Owner/s with `watched` | none |
| 52 | `test_a_pushed_pr_pops_up_only_once_its_session_runs_cos_watch` | `watched` from PR entries | none |
| 53 | `test_a_pr_with_no_checks_is_ready_after_the_grace_once_per_head` | PR grace | none |
| 54 | `test_decide_validates_and_a_reject_reaching_nobody_still_records` | PR `decide` | none |

### `tests/test_durable_cutover.py`

| # | Test | Lands in | Change |
|---|---|---|---|
| 55 | `test_a_push_hook_subscribes_its_branch_and_the_pr_wakes_the_pusher_whose_next_push_acks` | hook, Branch, PR, Owner/s | none. It also asserts `Owner/claude-code:s-1` holds the PR, which is the fusion#820 fix. |
| 56 | `test_cos_watch_and_unwatch_go_through_restate_and_toggle_back` | PR, `cos watch` | none |
| 57 | `test_unwatch_outside_a_session_declines_a_branch_subscriber_before_its_promotion` | Branch, PR | none |
| 58 | `test_a_merged_then_reopened_pr_wakes_its_owner` | PR, Owner/s | none |

### `tests/test_durable_lead.py`, renamed `tests/test_durable_owner.py`

| # | Test | Lands in | Change |
|---|---|---|---|
| 59 | `test_a_wake_goes_to_the_lead_alone_once_and_is_logged_with_its_conversation` | PR walk to the pinned lead, Owner/l `offer` | **changed.** `prs[pr].wake.key` is the `wake_key` with no `@<task owner>` suffix. |
| 60 | `test_cos_board_shows_the_lead_its_pr_and_its_wake_from_the_real_objects` | `board.py` reads `prs[pr]` | none in output |
| 61 | `test_a_failed_send_logs_nothing_and_alerts_then_the_next_read_delivers` | Owner/l `failed: send failed`, PR offers again at the next read | none in effect |
| 62 | `test_one_outcome_per_wake_at_the_first_changed_read_on_the_next_wake_and_on_merge` | Owner/l | none |
| 63 | `test_a_reviewer_past_the_head_is_re_requested_once_per_head_and_a_failure_alerts` | duty Owner/l | none |
| 64 | `test_ci_rounds_count_a_shared_failed_check_on_each_new_head_and_alert_at_three` | Owner/l | none |
| 65 | `test_the_ready_notice_waits_for_cos_evidence_at_the_head_then_tells_the_human_and_the_chief` | duty Owner/l | none |
| 66 | `test_the_lessons_ask_goes_once_per_ready_head_to_a_woken_lead_with_no_lesson` | Owner/l | none |
| 67 | `test_the_stalled_notice_goes_once_per_head_and_a_failed_one_alerts` | duty Owner/l | none |
| 68 | `test_a_head_with_no_checks_is_ready_only_after_the_no_checks_wait` | PR grace | none |
| 69 | `test_a_merged_pr_tells_the_lead_once_asks_the_ended_item_with_the_root_note_and_closes` | Owner/l end | none |
| 70 | `test_a_refused_close_alerts_and_tells_the_lead_why_once` | Owner/l end | none |
| 71 | `test_a_failed_ended_item_falls_back_to_the_humans_pop_up_and_the_close_waits_when_that_fails` | Owner/l end | none |
| 72 | `test_a_failed_who_holds_the_close_three_reads_then_tells_only_the_lead` | Owner/l end | none |
| 73 | `test_a_live_wake_refreshes_the_includes_only_for_a_clean_worktree_at_origin` | Owner/l `offer` | none |
| 74 | `test_a_read_before_the_task_row_waits_for_the_first_check` | Owner/l `deferred`, acted at the first check | none |
| 75 | `test_a_dependency_wait_holds_the_wake` | Owner/l `deferred` | none |
| 76 | `test_a_task_that_leaves_the_board_is_retired` | `Owner.retire` | none |
| 77 | `test_bad_input_fails_terminally` | Owner key grammar | **changed.** It adds a conversation key refused by `check` and `stale`. |
| 78 | `test_a_blocked_pane_alerts_waiting_in_one_tick_kept_through_a_failed_read` | Owner/l `check` | none |
| 79 | `test_each_live_leads_status_is_set_as_its_own_conversation_every_tick_and_none_once_gone` | Owner/l `check` | none |
| 80 | `test_a_pane_of_another_conversation_or_no_owner_alerts_owner_and_resumes_nothing` | Owner/l `deferred` | none |
| 81 | `test_a_gone_lead_is_resumed_once_as_its_owner_then_alerts_until_it_is_back` | Owner/l `check` | none |
| 82 | `test_a_failed_resume_alerts_and_a_due_wake_resumes_the_lead_with_its_packet` | Owner/l `failed: resume failed`, PR `missed`, the lead back (3.4) | **changed path.** The result for a lone lead is the same: alert, then a resume with the packet, logged `via: resume`. |
| 83 | `test_a_due_reminder_goes_once_to_a_live_lead_and_a_failed_send_alerts_and_retries` | Owner/l `check` | none |
| 84 | `test_a_due_reminder_rides_a_gone_leads_resume_once` | Owner/l `check` | none |
| 85 | `test_a_released_wait_sets_the_lead_active_before_its_wake_and_a_failed_delivery_parks_it_again` | Owner/l `check` delivers the held offer | none |
| 86 | `test_a_wait_the_lead_changed_first_is_left_alone_and_nothing_is_sent` | Owner/l | none |
| 87 | `test_a_gone_lead_whose_wait_is_released_is_resumed_with_the_release` | Owner/l | none |
| 88 | `test_a_dropped_dependency_alerts_and_sends_nothing` | Owner/l | none |
| 89 | `test_a_healthy_lead_is_left_alone_and_a_failed_rex_read_changes_nothing` | Owner/l | none |
| 90 | `test_a_silent_lead_is_chased_once_then_alerted_after_three_ignored_ticks_until_it_answers` | Owner/l | none |
| 91 | `test_a_failed_chase_alerts_silent` | Owner/l | none |
| 92 | `test_a_working_pane_is_not_chased_until_hung_and_an_unreadable_one_is` | Owner/l | none |
| 93 | `test_an_effect_longer_than_the_servers_timeouts_runs_once` | the `Owner` object's `abort_timeout` (`lead.py:25-26`) | none |
| 94 | `test_a_new_key_waits_for_one_confirming_read` (`LeadTimerTests`) | PR settle | **moved.** The lead gets no offer before the confirming read. |
| 95 | `test_a_delivered_wake_still_unresolved_after_the_stale_time_alerts_until_a_push` | Owner/l `stale` | none. No failover at the stale time. |
| 96 | `test_an_unresolved_wake_is_kept_through_ticks_with_no_read_and_cleared_when_the_pr_ends` | Owner/l | none |

### `tests/test_durable_ledger.py`

| # | Test | Lands in | Change |
|---|---|---|---|
| 97 | `test_a_tasks_pr_is_bound_within_one_tick_and_unbound_when_it_ends` | Ledger, PR lead entry | **changed.** It asserts the lead entry in place of `leads`. |
| 98 | `test_a_push_binding_is_confirmed_by_its_task_or_unbound` | Ledger, PR | **changed.** One entry per agent: the push-made lead entry, which becomes a session entry when unbound. |
| 99 | `test_a_ledger_directory_is_started_when_the_endpoint_starts` | Ledger | none |
| 100 | `test_log_appends_each_record_in_order_after_cutting_a_torn_tail` | Ledger `log` | none |
| 101 | `test_each_tick_prunes_an_idle_ledgers_wake_log` | Ledger | none |
| 102 | `test_bad_input_fails_terminally` | Ledger | none |
| 103 | `test_stop_cancels_the_scheduled_tick_and_a_start_resumes_the_slots` | Ledger | none |
| 104 | `test_a_paused_exclusive_invocation_holds_its_key` | Restate | none |
| 105-110 | `test_an_alert_is_asked_and_rung_once_answered_cleared_when_it_goes_and_asked_again_when_back`, `test_a_failed_ask_still_rings_then_is_retried_with_no_second_bell`, `test_a_failed_bell_is_retried`, `test_a_live_chief_is_rung_and_one_with_no_address_names_that_to_the_human`, `test_a_leads_item_waiting_on_the_driver_is_told_once`, `test_an_item_waiting_on_the_human_is_reminded_once_in_a_ledger_with_no_task` | Ledger, from Owner/l reports | none |
| 111 | `test_leads_that_vanish_together_are_alerted_and_not_resumed_until_rex_lists_them_again` | Ledger, Owner/l | none |
| 112 | `test_a_task_with_bad_data_gets_an_alert_and_no_check_while_the_rest_act` | Ledger | none |

### New tests

| Test | File | Pins |
|---|---|---|
| a pinned lead's SessionEnd hands its pending wake to the session behind at once | `test_durable_pr` | 3.3, 3.5 |
| a lead's failed resume or failed send hands the wake to the session behind | `test_durable_owner` | 3.2, 3.5 |
| a lead back takes `missed` through `PR.session {owner}`, and its resume carries the packet | `test_durable_owner` | 3.4 |
| `--take` cannot move a session ahead of a pinned lead, and `cos watch` names the lead first | `test_durable_cutover` | 3.1 |
| `cos unwatch <url>` from outside a session leaves the lead entry active | `test_durable_cutover` | 3.3 |
| an offline entry is revived when the walk reaches it | `test_durable_pr` | 3.1, replaces row 14's assertion |
| a session's settle is kept until delivery, so the read after a failed delivery is due at once | `test_durable_pr` | 2.2 |
| a late report for an older offer changes nothing | `test_durable_pr` | 3.2 |
| a session `Owner` holding two PRs keeps each PR's wake and marks apart | `test_durable_pr` | 2.3, the chief's case |
| a session packet carries `round <k>` from 2 | `test_durable_pr` | 6.1 |
| an entry with no `owner` and a `PR` with legacy `popped` or `rerequested` read as today and are rewritten on the next write | `test_durable_pr` | 8 |
| two leads from two ledgers: the first gets the wake, both get every read | `test_durable_owner` | 3.5 |

### 6.1 What a plain session gains or loses

| Behavior | Decision | Why |
|---|---|---|
| An `Owner` object that lists its PRs and wakes in the Restate UI | gains | It is what the human looked for on fusion#820. |
| `round <k>` in the packet from the second CI round | gains | The packet text exists (`effects.packet(s, ci)`, `lead.py:136-137`). It costs nothing and tells the agent it is looping. |
| The end notice on a PR where a lead is pinned | gains | It is one rule for every candidate. Today a bind silences it (`objects.py:276`). |
| Taking a lead's wake when the lead's session ends or its delivery fails | gains | The user's chain rule. The session pushed to or watched that PR, so it asked for its wakes. |
| The `ci-rounds:` alert, `unresolved:`, the stalled notice, outcome lines in `wakes.jsonl` | does not gain | Each needs a `Ledger` to report to or a chief to tell. A session has neither. A human pop-up per CI round would be noise. |
| The evidence gate and the lessons ask | does not gain | `cos evidence <task>` and `lesson:` lines need a ledger task (`lead.py:268-294`, `lead.py:321-325`). |
| Resume, chase, reminders, wait release, Reason status | does not gain | They need a pane, a task row and a tick. A session has no tick. |
| Being marked active at every wake while offline and live | loses | Revive moves into the walk (3.1). Only `cos watches` sees the difference. |

### 6.2 What a lead gains or loses

| Behavior | Decision |
|---|---|
| Its wake passes to a session behind it when its session ends, its send fails or its resume fails | gains (3.5) |
| A second lead of the same PR in another ledger gets the wake only when the first fails | changed (3.5). One wake owner per wake is the rule since #59. |
| A changed task `owner` field re-wakes the same `wake_key` | loses. Today the key carries `@<task owner>` (`lead.py:216`). The CI round still starts over for a new owner (`effects.ci_round`). No test covers the re-wake. |
| An ack timer | none, as today. Its no-ack signal stays `unresolved:`. |

## 7. The rename

"Lead" stays the role word: the agent a ledger task launched, `cos start <lead>`, `LEDGER_AS`, `leadpane.py`, `<ledger>-leads`, "leads working" on the board, the README's Leads section and the agent prompts. The object is `Owner`.

| Where | Today | After |
|---|---|---|
| Restate service | `restate.VirtualObject("Lead", …)` (`lead.py:26`) | `"Owner"` |
| Module | `cos/durable/lead.py` | `cos/durable/owner.py`. Imports in `objects.py:423`, `ledger.py:13`, `app.py:8,14`. |
| Key regex | `LEAD_KEY` (`objects.py:24`), `lead_key()` (`lead.py:144-148`) | `LEAD_KEY` stays for the lead kind. `OWNER_KEY` and `owner_key()` are new. |
| `PR` state | `leads`, `bind_lead()` (`objects.py:300-314`), the `led` argument of `end()` (`objects.py:273`) | lead entries in `subscribers`. `bind_lead` and `led` are deleted. |
| Idempotency prefix | `lobserve:` (`objects.py:427`) | `oobserve:` |
| Read side | `ingress.objects("PR", "Branch", "Lead", "Ledger")` and `kind == "Lead"` (`board.py:33`, `board.py:54-58`), and `lead.get("of")` (`board.py:66`) | `"Owner"`, and `prs[url]` |
| | `ingress.KEYS` holds `leads`, `of`, `wake`, `ci`, `evidence`, `rerequested` (`ingress.py:80-81`) | `prs` in place of `of`, `wake`, `ci`, `evidence` and `rerequested`, and no `leads` |
| | `cos pr` reads `("Lead", <ledger>/<task>)` (`cli.py:459`) | `("Owner", …)` and `prs[url]` |
| | `cos queue` reads `board.leads` (`review_queue.py:135`, `review_queue.py:166`) | `board.owners`, lead kind |
| | `cos watches` sets `woken` from `not state.get("leads")` (`watches.py:205`) | `woken` is the entry's place in the walk: first, or behind an offline one |
| | `cos watch` names the first active `conv` (`cli.py:509-513`) | the first entry in walk order, a lead's key included |
| `cos doctor` | paused-invocation check over `Poller`, `PR`, `Branch`, `Ledger`, `Lead` (`tests/test_cli.py:705`) | `Owner` in place of `Lead` |
| Tests | `test_durable_lead.py`, the `Lead` rows in `test_board.py:125-138`, `test_queue.py:150`, `test_cli.py:419`, `test_watches.py:232`, and the `Lead/` targets in `test_durable_pr.py:327` | `test_durable_owner.py`, `Owner` rows |
| Docs | `AGENTS.md` (the `test_durable_lead` and `test_durable_pr` entries, the One poller rule, the Rules line about `Ledger` and `Lead`), `README.md` (lines 97, 123, 183-190, 355-430, 491-535, 595-662, 720, 782), `CHANGELOG.md` | `Owner` where the object is meant. `docs/one-poller.md` keeps its text and gains a first line pointing here. |

## 8. Migration on the mini

The mini holds about 21 `PR`, 18 `Branch` and 3 `Poller` objects with live subscriber state, and no `Lead` or `Ledger` state.

| Option | What | Verdict |
|---|---|---|
| a. Read old entries in place | One function, `entries(state)`, reads an entry with no `owner` as a session entry with `owner = conv`. It reads a missing `pending.phase` as `delivered`. A legacy `popped` or `rerequested` key rides the next `Owner.observe` to the duty `Owner` and is cleared. Each handler writes the normalized list on its next write. | **Pick.** The mapping is the identity for every live entry, so nothing is guessed. Handlers that never write leave the old shape harmless. |
| b. `PR.upgrade` at endpoint start | `cos durable serve` sends one upgrade per `PR` with an old entry before `Poller.start` | It depends on per-key queue order against the first `observe`, and it adds a handler to delete later. |
| c. Clear and resubscribe | `restate kv clear` on every `PR` | It loses `cos watch` subscriptions, declines and the `missed` wake on fusion#820. |

What each existing piece of state does:

| State | After the install |
|---|---|
| `subscribers` entries `{conv, …}` | Read as session entries keyed by `conv`. Order, status and `offline` are unchanged. |
| `owner`, `pending.to`, `delivered` values | Already conversations, which are session `Owner` keys. |
| Scheduled `PR.timeout` sends, whose arg is the old `pending` | Still match, because `timeout` compares the arg as a subset of `pending` (`objects.py:468-469`) and `phase` is a new key. |
| `missed`, `notified`, `wake` | Unchanged. fusion#820's `missed` goes to the chief's `Owner` at its next push, `cos watch --take` or SessionStart resume. |
| `Branch` subscribers | Unchanged. `Branch.promote` hands them to `PR.subscribe`, which writes the new entry shape (`poller.py:113-117`). |
| `Poller` | Unchanged |
| The `Lead` service | No state, and no invocation should target it. Check with `SELECT id, status FROM sys_invocation WHERE target LIKE 'Lead/%' AND status != 'completed'` before the install, which must return no row. |

The service rename: `cos durable serve` registers with `force: true` (`ingress.register`). It is unproven whether restate-server 1.8.1 accepts a forced update that drops a service, or refuses it. PR O1 settles that with a harness case that registers a deployment with `Lead` and then one without it at the same URI. If 1.8.1 refuses, O1 adds the removal of the old deployment to `cos durable register` and to the install steps.

The normalize read is a `shortcut:` with a known limit. It is deleted in a follow-up once `SELECT COUNT(*) FROM state WHERE service_name = 'PR' AND key = 'subscribers' AND strpos(value_utf8, '"owner"') = 0` returns 0 on the mini.

Rollback after O5 is installed: first send `PR.unbind` for each lead entry, which the new code turns into session entries, then `cos update <previous tag>`. The old code reads `conv` and has no use for a lead entry with a null `conv`, so a downgrade with lead entries in place would make `lookup(None)` raise in `deliver` and pause that `PR`.

## 9. Stack

The rules of one-poller.md section 7 hold. Each PR branches from the one below and ends in a green `make test`. They merge in order once the top one is green. Nothing is installed until O5 merges.

| PR | Title | Change | Unit |
|---|---|---|---|
| O1 | `refactor(durable): rename the Lead object to Owner` | Rename only: service, module, imports, readers, `owner_of` to `login_of`, tests, docs. The key grammar still takes lead keys only. | `make test` with only renames, plus the forced re-registration case (section 8). `git grep -w Lead -- cos tests` finds no object name. |
| O2 | `refactor(durable): keep an Owner's PR marks per PR` | `prs[pr]` replaces `of` and the flat PR-scoped fields. `board.py`, `review_queue.py` and `cli.py` read `prs[url]`. | `test_durable_owner`, `test_board`, `test_queue`, `test_cli` with the new shape. Behavior unchanged. |
| O3 | `refactor(durable): one settle per PR` | `PR.observe` settles every read, a led one included, and forwards `due` to the `Owner`. Settle is kept until delivery. The `Owner`'s own settle and hurry are deleted. | Row 94 moved, and the new settle test |
| O4 | `feat(durable): PR offers each wake to its Owner` | Session delivery moves to `Owner.offer` and `PR.report`. Re-request, ready pop-up and end notice go to session `Owner`s. Revive moves into the walk. The `owner` field and `entries()` normalize land. Leads still use `leads`. | Rows 1-58 green, rows 14 and 28 adjusted, the new session tests |
| O5 | `feat(durable): leads join the wake chain` | `leads` is folded into pinned lead entries. `bind`, `unbind` and `decline` change. The lead `Owner` handles `offer`, `deferred`, `failed` and the way back. `cos watch` and `cos watches` read the walk. `bind_lead`, `led` and the `leads` fan-out are deleted. | Rows 17, 18, 59, 77, 82, 97 and 98 changed, the mixed-chain tests |

Why this order: O1 renames before any reshape, so the reshape diffs read clean. O2 and O3 are pure refactors that each change one shape under the existing tests. O4 moves sessions alone, which is the larger and better-tested half, while leads keep their path. O5 folds the second path in and deletes it in the same PR.

### Live check on the mini, after O5 is installed

Scenario "one owner". Before the install, save `cos watches --json` and the `PR` `subscribers` rows from the admin query. Pass when:

1. Every saved `PR` object still has its entries in the same order and status, and `cos doctor` reports no paused or backing-off invocation for 1 hour.
2. The chief pushes a commit to Corgea/fusion#820 or runs `cos watch <url> --take`. Within one poll, `Owner/claude-code:faa3cf8f-…` holds `prs[<fusion#820>]`. Its WAKE is either a Reason send to the chief, or, while the chief has no Reason address, `missed` with exactly one pop-up per head naming `claude --resume faa3cf8f-…`. A SessionStart resume of the chief prints the packet.
3. Over one day with at least one lead: a lead PR that gains flags has a `wake` line via `lead` in `wakes.jsonl` within 3 minutes of the read that settled it. No session behind a lead is messaged while the lead is live. A merged PR's task reaches `done` within 2 `Ledger` ticks with a successful `cos close`, as one-poller.md's live check requires.
4. Mixed-chain drill on a throwaway PR in a sandbox repo, with a scratch ledger task as its lead and a second session that ran `cos watch`. Make the PR's CI fail, then end the lead's Claude session before it pushes. The watching session gets the WAKE within 1 minute, and the lead, resumed by the next tick, gets the next wake.

Rollback: section 8.

## 10. Risks and what stays unproven

| Risk | Effect | Mitigation | Status |
|---|---|---|---|
| A paused invocation on an `Owner` key blocks every PR that agent holds | Today a pause blocks one `PR`, or one lead. The chief's `Owner` paused would stop wakes on every PR it pushed. | Handlers validate input with `TerminalError` before any write. `cos doctor --alert` reports pauses within 15 minutes. | Accepted. The blast radius grows from one PR to one agent. |
| The forced re-registration that drops `Lead` | If restate-server refuses it, `cos durable serve` fails to register and the endpoint stops waking anyone. | The O1 harness case decides before any install. | Unproven |
| A lead's wake passes to a session | A session that pushed a fix to a lead's branch becomes a fallback and can get a WAKE when the lead's session ends. Today it never does. | The pinned lead gets the next wake back. The session's packet names that it owns the wake. | By design (the user's rule), not yet tried live |
| A deferred lead offer holds the sessions behind it | A gone lead holds its wake until the next `Ledger` tick resumes it, at most 330 s. | Only a failed resume passes it on. | Accepted. It matches today's latency for a lead. |
| One extra hop per candidate | Each failover step is two `object_send`s. | No exclusive handler waits on them. | Inferred milliseconds, not measured |
| Reports and offers cross | A report for an old offer arrives after a new wake key. | `gen` in each report, checked against `pending`, as `PR.timeout` does today | A new test covers it |
| The normalize read stays too long | Old-shape entries linger in a `PR` that is never written. | The deletion condition in section 8 | Open until the follow-up |
| Rollback after O5 | Lead entries with a null `conv` pause `deliver` in the old code. | The unbind-first rollback in section 8 | Unproven. No drill planned before the live check. |
| Three meanings of "owner" | A reader confuses `PR.owner`, the task field and the repo login. | Section 2.1, and `owner_of` renamed `login_of` | Accepted |
| `PR.decide` still looks up and sends itself | A second place that sends to a candidate | It is a human's reject, not a wake. It walks the same order. | Accepted |

Open questions for the user:

1. Should a lead's unanswered wake ever pass to a session behind it at `COS_WAKE_STALE_MIN`? This design says no. The lead keeps it and raises `unresolved:`, as today.
2. The chief has no Reason address on the mini. Should a session `Owner` whose pushes carry `LEDGER_DIR`, as the chief's do, get a driver inbox item (`ledger ask`) before its wake goes to `missed`? This design says no: the chief's wake follows the session rules and pops up the human.

Not designed here:

- Codex sessions' hooks, so a Codex pusher is subscribed by its push (#84).
- Moving `PR.decide`'s reject delivery into `Owner`.
