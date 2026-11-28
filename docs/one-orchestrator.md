# One Restate, owners everywhere: design

Status: design for review. No code changes yet. Base at writing: main @ 34dee50, after the one-owner stack (#112 to #116).

## Decision

- One `restate-server` and one `cos durable serve` endpoint, both on the mini (`0xjgv-mini`). No other machine runs either. Every machine submits work through the mini's HTTP ingress from its hooks and CLIs, which is what `cos/bin/ingress.py` does today (`ingress.py:51-64`).
- "Lead" goes away as a concept. Every agent is an `Owner`, keyed by its conversation (`claude-code:<uuid>`, `codex:<id>`). A ledger task is optional intent attached to an `Owner`. The `<ledger>/<task>` key kind is deleted, and with it the `cos-corgea` collision between machines.
- A lead today fuses three things: an agent, a task and supervision. This design splits them. The agent is the `Owner`. The task is a row in a ledger that names the `Owner`. Supervision is one set of rules for every `Owner`, with resume on by default for an `Owner` that holds a task or that cos launched.
- Work that must happen on a machine runs on that machine through its Rex server, which already runs there and is reachable over the tailnet. The mini's endpoint calls `rex -S <host> run` (`effects.on`), and runs `rex-agents` on the host through it. Nothing else is installed on the other machines.
- Liveness comes from Rex: the pane exists and its program runs. Reason says only whether a conversation is reachable. cos never resumes on a Reason "gone" alone. A machine whose Rex does not answer is "unknown": its `Owner`s hold their wakes and nobody is resumed.
- The ledger keeps its v3 `events.jsonl` as the append-only record, single-homed on the mini. The one writer is the `Ledger` object. The `ledger` CLI becomes an ingress client, so every machine reads and writes the one ledger. The laptop's 7 ledgers move to the mini.
- The chief becomes the `Ledger`'s driver `Owner`. `Ledger` holds `driver: <conversation>`, and `cos chief` takes the role the way `cos watch --take` takes a PR. That replaces `chief.lock`. Alerts and driver asks walk a chain: the chief first, then the human's pop-up.
- The PR wake chain and the closed-session rules do not change. Section 6 lists them with their code.

Runner-up: a `cos durable serve` worker on each machine, registered with the mini's Restate under per-machine service names (approach C, section 3). It keeps more of today's code. It loses because it adds a second deployment per machine whose invocations pause after about an hour of sleep, and it keeps a ledger on each machine's disk, so the collision and the empty distill on the mini stay.

## 1. What runs where today

| Machine | Reason name | Rex tailnet node | Restate | Ledgers |
|---|---|---|---|---|
| the mini, headless, LaunchDaemons as `juan` | `0xjgv-mini` | `0xjgv-mini-rex.tailee4231.ts.net`, reachable | `restate-server` 1.8.1 and `cos durable serve`, deployment `dp_12wDXbv1pjtYHAE4tu3AusN` at `http://127.0.0.1:19080/` | `cos-corgea`, with no `events.jsonl` |
| the laptop, GUI, LaunchAgents | `0xjgv-2` | `0xjgv-rex.tailee4231.ts.net`, state `running`, `allow_tailnet_members: false`. `rex -S` from the mini timed out after 10 s | interim: its own `restate-server` and `cos durable serve`, deployment `dp_11T9h163rONWpFQeU4TW33r` | 7 ledgers, 2,693 events: `cos-corgea` 1520, `cos-cos` 486, `cos-exports` 206, `cos-Code` 190, `solo` 122, `cos-ub-cli` 107, `cos-utils` 62 |

All measured on 2026-11-28 with `rex whoami --json`, `reason-network who --json`, the admin `/deployments` and `/query` APIs, and `wc -l` on each `events.jsonl`. Reason's team also lists a third machine, `0xjgv-3`, offline, and `rex hosts` on the laptop lists `0xjgv-air-rex`. The design does not assume two machines.

The mini's Restate holds 6 `Owner`s (all `claude-code:` keys), 23 `PR`s with subscribers (19 declined, 3 offline, 1 active, no lead entry), 20 `Branch`es and 3 `Poller`s, and no `Ledger` state. The laptop's holds 7 `Ledger`s, 5 `Owner`s (4 `cos-corgea/<task>` leads and `claude-code:6abdeedd-…`), and 6 `PR`s with subscribers. Both machines are logged in to gh as `juangaitanv` and `0xjgv`, so the mini's `Poller` can read every laptop PR.

`tailscale serve` on the mini proxies `:18080` (ingress) and `:19070` (admin) to `127.0.0.1`, tailnet only, with no other authentication. The endpoint itself listens on `127.0.0.1:19080` (`app.py:23`, `ingress.py:28-29`).

Machine-local work in the durable objects today:

| Work | Where | What it touches |
|---|---|---|
| `ledger board`, inbox reads, `ledger ask`, `answer`, `set --if`, `say` | `ledger.py:34-64`, `owner.py:71-128` | the ledger directory on that machine's disk |
| `rex-agents status --all`, a pane's `program_status` | `ledger.py:47-48`, `effects.py:323-343` | that machine's Rex, through `REX_SERVER` |
| Resume | `effects.py:450-460` through `leadpane.py` | `rex-agents resume`, which reads its worker record from `$XDG_STATE_HOME/rex-agents/workers/<owner hash>/<name>.json` on the machine that runs it (`rex_agents/core.py:204`, `core.py:628-640`) |
| `wt-impl`, the root fast-forward, `cos close`, `cos evidence` | `effects.py:244-298`, `owner.py:76-101` | the repo checkouts and worktrees on that machine |
| `wakes.jsonl` | `ledger.py:43-44` | the ledger directory |
| Reason lookup, send and pop-up, `gh` re-requests | `objects.py:141-160` | any machine |

## 2. What Restate does, verified

The doc relies on these facts. "Measured" means a throwaway `restate-server` 1.8.1 on free ports in a temp dir, with endpoints on `restate-sdk` 1.4.2. The scripts and their output are in a comment on the PR that added this doc. The docs and source are restatedev's, at tag v1.8.1.

| Claim | Result | Source |
|---|---|---|
| A machine can submit work over HTTP | `POST /<Service>/<key>/<handler>` calls, `/send` sends, an `Idempotency-Key` header dedups. An unknown service answers 404 `service 'Nope' not found`. | measured; `ingress.py:51-64`; `claim.py:219` |
| One service name routes to one deployment | New invocations go to the highest revision. In-flight ones stay pinned to the deployment they started on. No per-key routing exists. | docs `services/versioning`: "Restate automatically routes new requests to the latest deployment"; source `schema/metadata/mod.rs` |
| A second deployment that registers a served name takes it | Without `force`, a new deployment serving `Local_0xjgv-mini` took its calls (`by: steal`). | measured |
| Deployments with distinct names coexist | `Glob` and `Local_0xjgv-mini` on one, `Local_0xjgv-2` on another, each routed to its own | measured |
| An unreachable deployment retries, then pauses | Default policy: 500 ms, factor 2, 60 s cap, 70 attempts, then `pause`. That is about 64 minutes (inferred from the policy). A paused invocation waits for `restate inv resume`. | `restate-server --dump-config`; docs `managing-invocations`: "When an invocation is paused, you can resume it manually" |
| Other deployments keep working meanwhile | With one endpoint killed, the other answered every call. A service policy of 3 attempts paused. One of 1,000,000 attempts kept backing off and completed when the endpoint came back. | measured |
| A send to an unregistered service blocks the sender | The calling invocation stayed `ready`, logging `failed precondition: the service handler Nope/work was not found`. It completed once `Nope` registered. | measured. The docs are silent, and a source reading predicted the sender unaffected. |
| Service names | `^([a-zA-Z]\|_[a-zA-Z0-9])[a-zA-Z0-9._-]*$`. `0xjgv-2` is refused, `Owner_0xjgv-2` accepted. | measured, from the server's discovery error |
| Request identity | An endpoint built with `identity_keys` answered 401 to unsigned `/discover` and `/invoke`, and 200 to calls the server signed. | measured; docs `services/security` |
| Remote endpoints speak h2c | The SDK serves cleartext HTTP/2. `use_http_11` works only in request-response mode. | `restate/serving.py:35-39`; docs `register-deployment` |
| A shared invoker limit | 24,000 concurrent invocations per node | `--dump-config`; v1.8.0 notes |

Only the first fact matters to the pick. The rest decide against approach C.

## 3. Approaches

| | A. Hooks plus central, no auto-restart | B. Hooks plus central, machine actions over Rex (picked) | C. A cos worker on each machine |
|---|---|---|---|
| What runs on a machine | hooks and CLIs | hooks and CLIs. The mini calls the machine's Rex. | hooks, CLIs, and a `cos durable serve` registered with the mini under `Ledger_<machine>` and `Owner_<machine>` |
| One orchestrator | yes | yes | one server, N endpoints |
| Auto-restart on every machine | no. A gone agent gets a pop-up with its resume line. | yes, through `rex-agents` run on the host by `effects.on` | yes, locally |
| A sleeping machine blocks nothing | yes | yes. A Rex call to a sleeping host fails within its timeout inside that `Owner`'s own `ctx.run`. No invocation backs off. | partly. Its invocations back off and pause after about an hour, and need a manual resume. A send to a machine whose services are not registered blocks the sending `PR` (measured). |
| Security exposure | ingress and admin on the tailnet, as today | as A, plus each machine's Rex server on the tailnet: a full shell for the tailnet login `juans.gaitan@gmail.com` | as A, plus each endpoint on the tailnet. Identity keys can lock it down (measured). |
| Ledgers | each machine's files can no longer be read by the mini | one ledger on the mini | stay per machine, so a key needs the machine and distill on the mini stays empty |
| Code | deletes the most: resume, chase, reminders, wait release | deletes the lead kind, `ledger_dirs`, `Ledger.pushed`, `chief.lock`, the ledger's flock store, and every interim job. Adds a ledger API, a Rex host on each machine effect, and the recipe capture. | deletes almost nothing. Adds a service factory, generic sends with per-machine names, per-machine registration, identity keys, a retry policy and doctor routing checks. |
| Verdict | Fails the ask: the user wants auto-restart everywhere. | **Pick.** | Runner-up |

Three more were weighed and dropped. Federated Restates, one per machine, is the interim, and the user rejected it. Routing one `Ledger` service by key to several deployments does not exist in Restate (section 2). A generic `Host_<machine>.exec` service that the central objects await is C with an extra hop, and an awaited call into a sleeping machine holds the caller's key.

## 4. Data shapes

### 4.1 Machine identity

A machine is named by two strings. They differ on the laptop: Reason calls it `0xjgv-2`, and its Rex node is `0xjgv-rex`.

```json
{"reason": "0xjgv-2", "rex": "https://0xjgv-rex.tailee4231.ts.net"}
```

`cos install-launchd` writes it to `$COS_STATE/machine.json` from `reason-network who --json` (`machine`) and `rex whoami --json` (`tailscale.https.url`). The hooks read the file, so they make no network call for it. `cos doctor` reports a file that disagrees with either source. A machine whose Rex has no tailnet URL writes `"rex": null`. Its `Owner`s get wakes and failover but no resume, and `cos doctor` names the gap.

### 4.2 `Owner`

Key: the conversation, `identities.OWNER` (`(claude-code|codex):([^\s:]+)`). One grammar, one kind. The `<ledger>/<task>` grammar (`ingress.py:95`, `LEAD_KEY` in `objects.py` and `owner.py`) is deleted.

| Field | Type | Written by |
|---|---|---|
| `machine` | 4.1, or null | the first submission that carries it: push, `cos watch`, SessionStart, `cos start` |
| `pane` | `{"session", "block"}` from the hook's `REX_SESSION` and `REX_BLOCK`, or null | the same |
| `recipe` | `{"name", "launcher", "harness", "cwd", "config_dir", "recorded"}`. `recorded` holds the rex-agents launch flags (`RECORDED`, `rex_agents/core.py:44-45`). `launcher` is the conversation that ran the launch. | `cos start`, or the SessionStart hook from the local rex-agents record |
| `resume` | `"auto"` or `"off"`. Default `auto` with a task or a recipe from `cos start`, else `off`. `cos watch --resume` sets `auto`. | as above |
| `task` | `{"ledger", "id"}` or null | `Ledger` when a task names this conversation |
| `prs`, `seen`, `chase`, `resumed`, `reminded`, `alerts` | as today (`one-owner.md` 2.3) | unchanged |

`claude --resume <id>` keeps the conversation id. On 2026-11-28 a resumed lead appended to its own `455c76ce….jsonl`, which was seen in a live session and not rerun for this doc. So the `Owner` key survives every restart. Codex resume is not verified.

### 4.3 Task

A task stays a ledger row: brief, `wait_for`, `after`, reminders, lifecycle, the evidence file and retro. It gains one field, `conv`, the conversation of the agent that works it. Three writers set `conv`:

| Writer | When |
|---|---|
| `cos start <task>` | It creates the task, picks a machine (default the caller's), runs `wt-impl` and `rex-agents launch` there through `effects.on`, and records the recipe. `conv` arrives with the worker's SessionStart, which carries `LEDGER` and `LEDGER_AS`. |
| `cos own <task>` | A running session adopts the task. `conv` is the caller's. |
| `ledger set <task> conv=` | A clear, which detaches the `Owner` |

Until `conv` arrives, `Ledger.tick` treats an active task as launching. After `COS_LAUNCH_MIN` (10 minutes) with no SessionStart it raises `no-worker:<task>`, as today for a launch that never registered. `claude --session-id <uuid>` would let `cos start` know `conv` before launch, but `rex-agents launch` has no flag for it (`rex-agents launch --help`). That is a follow-up in rex-agents.

### 4.4 `Ledger`

Key: the ledger's name, `[\w.-]+`, as today. Names are unique because one machine holds every ledger. `ledger new` refuses a name that exists.

| Field | Type | Notes |
|---|---|---|
| `seq` | int, the last appended event | the idempotency check for `append` |
| `view` | the dict `cos/ledger/model.py` `fold` returns | rebuilt by `fold` over the file at the first start, then kept by applying each event |
| `driver` | a conversation, or null | 7 |
| `alerts`, `driver_waits`, `reports`, `history`, `tasks`, `slot`, `due`, `next_id` | as today (`ledger.py`) | unchanged |
| `bound` | `{task: pr_key}` | now read from `view`, with no `ledger board` subprocess |
| `pushed` | deleted | A push names its conversation, and `view` maps it to its task at once. |

Handlers: `append` E (one event, or a batch, with `expect_seq` for `set --if` and `ask --key`), `board` S and `show` S (reads of `view`), `start`, `tick`, `report`, `log`, `stop` E and `get` S as today, `take` E (the chief, section 7), `import` E (migration only). `append` writes `events.jsonl` inside a `ctx.run` named `append:<seq>`. Before it writes, it reads the file's last line. When that line already holds `seq`, it skips the write, so a replay after a crash appends nothing twice. `fold` and the event schema are unchanged.

The `ledger` CLI keeps its verbs and output. It picks the ledger from `LEDGER` or, as today, the basename of `LEDGER_DIR`, so a running agent's environment keeps working after the move. Each read is a shared call and each write is one `append`. `store.py`'s flock (`store.py:19-26`) is deleted: per-key exclusivity is the lock, which the "six concurrent processes opening one item" case in `test_ledger` will prove.

### 4.5 `PR` entries

Unchanged but for two fields. `owner` is always a conversation. `pinned: true` marks an entry that `Ledger` bound for a task, and ranks it first in `walk` in place of `is_lead`'s grammar test (`ingress.py:111-125`). Every entry now has a `conv`, so `lead_entry`'s `conv: null` (`objects.py:80-82`) goes. The claim hook sends `task: {ledger, id}` in place of `lead` (`claim.py:202-217`) when `LEDGER_AS` names a task, so the push pins the entry before the next tick confirms it.

### 4.6 Who writes what

| State | Single writer | Everyone else |
|---|---|---|
| `events.jsonl` for a ledger | `Ledger.append` on the mini | the `ledger` CLI over ingress on any machine |
| Which conversation works a task | the task row's `conv` | `Owner.task` is a copy `Ledger` sends |
| The candidate order, ack and `missed` | `PR` | unchanged |
| Reaching an agent: Reason send, resume over Rex | `Owner` | unchanged |
| `wakes.jsonl` | `Ledger.log`, now on the mini | retro and distill read it there |

## 5. Machine actions over Rex

Each effect gets a host argument. `None` is the mini's own Rex through `REX_SERVER`. Every other host is `-S <rex url>`.

| Effect | Today | After |
|---|---|---|
| Pane state | `rex block call -s S -b B program_status` (`effects.py:332-343`) | the same, with `-S <host>`, on `Owner.pane` |
| Worker list | `rex-agents status --all` once per ledger tick (`ledger.py:160`) | `rex-agents status --all` run on the host by `effects.on`, once per machine per tick, by the `Ledger` tick for the machines its tasks run on |
| Resume | `rex-agents resume --name <lead>` as the task's owner, placed by `leadpane.py` (`effects.py:450-460`) | `rex-agents resume` run on the host by `effects.on`, as `recipe.launcher` (`env CLAUDE_CODE_SESSION_ID=<launcher> rex-agents resume --name <name> --task <text>`). The worker record stays on the host, where `launch` wrote it, so cos never writes rex-agents' format. Proved in section 14: `rex-agents --server <host>` fails, because rex-agents checks the record's cwd on the machine that runs it (`rex_agents/core.py:104-108`). |
| `wt-impl`, root fast-forward, include refresh, `cos close`'s worktree cleanup, `cos evidence` | subprocesses on the local disk (`effects.py:244-298`, `owner.py:76-101`) | `effects.on(host, cwd, argv)`: `rex -S <host> run --wait --keep-open --focus=false --shell=none -s cos-actions -c <cwd> --label cos:<id> --json -- <argv>`, then `rex capture` of that block, then a kill. Exit status from `--wait` (`rex run --help`). |
| `cos close`'s ledger half | `ledger` on the local disk | `Ledger.append`, central |
| Reason status as the conversation | `reason-network status` with the conversation's identity, locally (`effects.py:441-448`) | on the host through `effects.on`. From the mini it fails: `this session is not registered` (section 14). |
| Brief and terms files for `cos start` | written in the ledger's `briefs-<date>/` on the local disk | written into the target machine's worktree through `effects.on`, because `--append-system-prompt-file` names a path on the machine that launches |

`effects.on` creates its `cos-actions` session first when missing (`-s` needs an existing session), and trusts the exit status only when the creation JSON came back with `block_ids`: Rex's own errors exit 3 too, the same as a command's exit 3. `effects.on` runs every command through the machine's login environment, as `rex run` documents. Its `--timeout` bounds the connection: 10 s, then the effect returns a failed read, never an exception.

### 5.1 Liveness and resume

| Rex read of the pane | Reason for the conversation | `seen.where` | Resume |
|---|---|---|---|
| program running | any | `live` | no |
| block gone, or the shell idle with no program | no live session | `gone` | yes, once per rule below |
| block gone | a live session | `elsewhere` | no. Another process runs the conversation. `owner:<task>` alert, as today for another conversation's pane. |
| failed or timed out | any | `unknown` | no. The wake is held. |
| `machine.rex` is null | any | `unknown` | no |

Reason "gone" alone never resumes anything. On 2026-11-28 Reason reported a lead gone while its process ran, because the process had lost its MCP. That was seen in a live session, not reproduced for this doc. A resume on that signal would have opened a second process on the same conversation.

Resume is bounded. An `Owner` resumes only while `resume` is `auto` and it holds an open PR, an active task, or a ledger's driver role (`Ledger.driver`, section 7), so a chief with no PR and no task is resumed too; S4 tests that case. It resumes once per wake key, or once per `gone` transition with no wake due. That is today's "resumed once as its owner, then `no-worker:` until its pane is back" (`AGENTS.md`, `test_durable_owner`).

The vanished guard moves from ledger to machine. When a Rex read works but more than half of a machine's resumable `Owner`s, 2 at least, are gone in one tick, none is resumed and `vanished:<machine>` is raised (`effects.gone_together`, unchanged).

## 6. The wake chain and the closed-session rules stay as they are

| Rule | Code today | After |
|---|---|---|
| Walk order: pinned entries, then the active owner, then the rest | `ingress.py:115-125` | `pinned` in place of `is_lead`. Same order. |
| Revivable reasons and `no ack` | `ingress.py:96-98` | unchanged |
| A session entry gets an ack timer, a pinned one does not | `objects.py:241-244` | keyed on `pinned` in place of `LEAD_KEY` |
| `nobody` sets `missed` with one pop-up per head | `objects.py:196-213` | unchanged |
| SessionEnd marks `session ended` and hands the pending wake on | `PR.session`, `claim.py:171-176` | unchanged |
| SessionStart `resume` takes `missed` with no Reason send | `PR.session`, `claim.py:178-182` | unchanged |
| A pinned `Owner` whose pane is unreadable reports `deferred` | `one-owner.md` 3.2 | `unknown` maps to `deferred`. A sleeping machine holds a pinned wake. A session entry's ack timer still fails over. |

## 7. The chief

The chief becomes the `Owner` that drives a ledger.

- `Ledger.driver` holds its conversation. `cos chief` calls `Ledger.take`, which sets `driver`, the way `PR.subscribe` with `take` sets `owner`. `chief.lock` and its lease (`effects.py:131`, `leadpane.py:114-118`, `chiefaddr.py:87`) are deleted. `cos chief-address` reads `driver` and Reason.
- Alerts, driver-wait and human-wait reminders walk a chain: the driver's `Owner` over Reason, then the human's pop-up. That is today's fallback (`ledger.py:252-268`), written as a chain.
- The driver `Owner` gets `resume: auto` and is resumed like any `Owner`. Today a dead chief means pop-ups.
- The chief can run on any machine. `leadpane.py` places a launch beside the driver's pane on the driver's machine, read through that machine's Rex.

## 8. Network and security

| Link | Today | After |
|---|---|---|
| Restate ingress `:18080`, admin `:19070` | `tailscale serve` on the mini, tailnet only, no auth (measured) | unchanged. Every machine's hooks and CLIs use it. |
| `cos durable serve` | `127.0.0.1:19080` on each machine | the mini only, still `127.0.0.1` |
| Rex | the mini's node reachable. The laptop's is up but did not answer the mini. | each machine's node reachable from the mini |
| `restate-server` on the laptop | runs | stopped and disabled |

The exposure B adds is the laptop's Rex. Rex authenticates by Tailscale identity: from the laptop, `rex whoami -S mini` printed "you: juans.gaitan@gmail.com over tailscale via tailscale from 0xjgv, acting as juan". With `allow_tailnet_members: false`, only that login can connect. But any device logged in as that login gets a shell on every exposed Rex host. Today that set holds the mini. After the change it holds the laptop, so a compromised mini is a compromised laptop. A Tailscale ACL that lets only the mini's node reach `0xjgv-rex:443` narrows it. Whether to accept that is a user call (section 13).

The admin API on the tailnet lets any tailnet device register a deployment, and a registration takes a served name (measured). `cos doctor` on the mini checks that the deployment serving `PR`, `Branch`, `Poller`, `Owner` and `Ledger` has the URI `http://127.0.0.1:19080/`.

## 9. Failure semantics

| Event | Effect | Who notices |
|---|---|---|
| The laptop sleeps for 10 minutes | Each laptop `Owner`'s Rex reads fail within 10 s and read `unknown`. Their wakes are held. Session entries on the laptop fail over through `send failed` or the ack timer. No invocation backs off, because no deployment is unreachable. Mini `Owner`s, `PR`s and `Ledger`s run as before. | nobody, under 30 minutes |
| The laptop is away for hours | As above. On its return, the next tick reads its panes. A pane that slept is `live` and nothing resumes. A pane lost to a reboot resumes once. | the mini's `cos doctor --alert` raises `rex:0xjgv-2` once a machine with open tasks has had no Rex read for 30 minutes |
| One `Owner`'s invocation pauses | That conversation's `Owner` stops. Nothing else waits on it, because no exclusive handler awaits an `Owner`. | `cos doctor --alert` on the mini, as today |
| The mini is down | Everything stops: wakes, resumes, ledger writes. A `ledger` write fails with one line and exit 1. A push hook logs one `hook.log` line, and that push is never subscribed. | the laptop's `cos doctor --alert` and `mini-watch` |
| The laptop's Rex is down while the laptop is up | as a sleeping laptop | the mini's doctor, `rex:0xjgv-2` |

`cos doctor --alert` per machine:

| Machine | Checks |
|---|---|
| the mini | today's Restate checks, the deployment URI check (8), each `Ledger`'s `due`, `events.jsonl` writable, and each machine with open tasks read through Rex in the last 30 minutes |
| every other machine | the mini's ingress and admin answer, `machine.json` matches `reason-network` and `rex whoami`, its Rex tailnet node is on, and no `restate-server` or `cos-durable` job is loaded |

## 10. Behavior map

| Suite | Change |
|---|---|
| `tests/test_ledger.py` | Runs the CLI against `tests/durable_harness.py`. Every case keeps its assertion. The six-process `ask --key` case proves per-key exclusivity in place of flock. A torn tail and a sequence gap are checked by `Ledger.append`. |
| `tests/test_durable_ledger.py` | `bind` reads `view` with no `ledger board` stub. `Ledger.pushed` cases go. A launching task with no `conv` raises `no-worker:` after `COS_LAUNCH_MIN`. Alerts walk the driver chain. |
| `tests/test_durable_owner.py` | Keys become conversations. The stub `rex` and `rex-agents` log `-S <host>` and `--server <host>`. New: a failed Rex read never resumes, a Reason gone with a live pane never resumes, a gone block with a live Reason session raises `owner:`, a vanished machine resumes nobody, the resume record is written from `recipe`. |
| `tests/test_durable_pr.py`, `test_durable_cutover.py` | `pinned` replaces the `<ledger>/<task>` grammar. Every chain case keeps its assertion. |
| `tests/claim.sh` | `task` replaces `lead`. A push and `cos watch` carry `machine` and `pane`. SessionStart with `LEDGER_AS` sends `Ledger.append` for `conv` and the recipe. |
| `tests/cos-start.sh` | `cos start` launches through a stub `rex -S`. `--recover` resumes through `--server`. |
| `tests/test_chief.py` | `chief.lock` cases become `Ledger.take` cases. |
| `tests/test_board.py`, `test_queue.py`, `test_watches.py` | Ledger data comes from the stub admin `/query` in place of files. `cos watches` gains a machine column. |
| `tests/test_cli.py` | `install-launchd` installs `restate-server` and `cos-durable` only where `machine.json` names the orchestrator. Doctor checks per role. |
| `tests/test_effects.py` | `effects.on` with a stub `rex`. The root-hub cases keep their temp repos and run through `effects.on` with no host. |

| Reader | After |
|---|---|
| `cos board`, `--all` | one admin query for `Ledger.view`, `Owner` and `PR.last`. No ledger file. Pane state from `Owner.seen`. |
| `cos watches` | rows per conversation `Owner`, with its machine |
| `cos queue` | ledger items from `Ledger.view`, from any machine |
| claim hook | sends `machine`, `pane` and `task`. SessionStart for a task session sends its `conv` and recipe. SessionEnd and resume are unchanged. |
| `cos retro`, `cos distill` | read `events.jsonl` and `wakes.jsonl` on the mini, where every ledger now lives |

## 11. Migration from the interim

Run it once the stack in section 12 is merged, tagged and installed on both machines. Keep the laptop's copies until the live check passes.

1. Save the before state. On the laptop, run `cos watches --json` and save the admin query `SELECT service_name, service_key, key, value_utf8 FROM state`. Do the same on the mini.
2. Stop the laptop's endpoint, so its Restate stops acting: `launchctl bootout gui/501/com.0xjgv.cos-durable`.
3. Copy the 7 ledger directories to the mini with `rsync -a`. The mini's `cos-corgea` holds no `events.jsonl`, so move its `chief.lock`, `chief-address.json` and `pr-state.json` into `cos-corgea/.pre-merge/` first. Check that `wc -l events.jsonl` on the mini prints 1520, 486, 206, 190, 122, 107 and 62.
4. On the mini, run `cos ledger import <name>` for each ledger. It sends `Ledger.import`, which folds the file into `view` and sets `seq`. Check that `ledger board` on the mini matches the laptop's saved board for each ledger.
5. Turn on the laptop's Rex for the mini: `rex server tailscale on` on the laptop, then `rex hosts add laptop https://0xjgv-rex.tailee4231.ts.net` on the mini. Check that `rex -S laptop whoami` on the mini prints "acting as juan".
6. Write `machine.json` on both machines with `cos install-launchd`. Check that `cos doctor` on each prints its Reason and Rex names.
7. Attach the 4 laptop tasks (`juan-pause`, `doghouse-cor-2576-fp-poteto`, `doghouse-deps-page-speed`, `doghouse-ci-compare-like`) to their conversations. `scripts/migrate-interim.py` reads each worker record on the laptop, sets `conv` with `ledger set`, and sends the recipe. Check that each task's `Owner` shows `seen.where: live` within one tick.
8. Move the laptop's session subscriptions with the same script. For each active or offline entry on the laptop's 6 `PR`s, it sends `PR.subscribe` to the mini. Where the mini holds that conversation `declined` (the declines made today), it sends `take: true`, the only way to undo a decline (`objects.py:100-119`). `take` also moves the entry first and makes it the owner. Check that `cos watches --json` on the mini lists the 6 PRs with the laptop's owners and statuses.
9. Point the laptop at the mini. In `~/.zshenv`, set `COS_RESTATE_INGRESS=http://0xjgv-mini.tailee4231.ts.net:18080` and `COS_RESTATE_ADMIN=http://0xjgv-mini.tailee4231.ts.net:19070`. Run `cos install-launchd --refresh` so the laptop's doctor job gets them. Check that `cos durable status` on the laptop names the mini's deployment, `dp_12wDXbv1pjtYHAE4tu3AusN`.
10. Retire the laptop's Restate. `cos install-launchd --refresh` removes the `restate-server` and `cos-durable` jobs on a machine that is not the orchestrator. Keep `~/.local/state/cos/.restate` and `.restate.pre-mini-20261128093730` as history. Check that `launchctl print gui/501/com.0xjgv.restate-server` finds no job and nothing listens on the laptop's `:18080`.
11. After the live check passes, rename each laptop ledger directory to `<name>.pre-orchestrator`.

Rollback before step 11: reload the laptop's two jobs, restore `~/.zshenv`, and run `ledger set <task> conv=` on the mini for the 4 tasks. The laptop's ledgers and Restate state are untouched.

## 12. Stack

The rules of `one-poller.md` section 7 hold. Each PR branches from the one below and ends in a green `make test`. They merge in order once the top one is green. Nothing is installed until S5 merges.

| PR | Title | Change | Proof |
|---|---|---|---|
| S1 | `feat(ledger): one writer in Restate` | `Ledger.append`, `board`, `show`, `import`; the `ledger` CLI as an ingress client; `store.py`'s flock deleted | `test_ledger` through the harness, every case kept |
| S2 | `refactor(durable): owners keyed by conversation` | delete the `<ledger>/<task>` kind; `pinned`; the task's `conv`; `task` in the hook; `cos own`; `Ledger.pushed` deleted | `test_durable_owner`, `_ledger`, `_pr`, `_cutover`, `claim.sh` |
| S3 | `feat(durable): machine actions over Rex` | `machine.json`; a host on every machine effect; `effects.on`; the recipe at launch and subscribe; the liveness table; `cos start` launching through Rex | `test_effects`, `test_durable_owner`'s new cases, `cos-start.sh` |
| S4 | `feat(durable): the chief drives its ledger` | `Ledger.driver` and `take`; alerts through the chain; `chief.lock` deleted; the chief resumed | `test_chief`, `test_durable_ledger` alerts |
| S5 | `chore: retire the interim Restate` | `install-launchd` by role; doctor per role; `scripts/migrate-interim.py`; README and AGENTS.md | `test_cli`; the script in a dry run against the saved state |

S1 comes first because S2 to S4 read tasks from `view`. S2 deletes the old kind before S3 adds hosts, so S3's diff touches one key grammar. S5 deletes the migration script in a follow-up once step 11 is done.

### Live check, on both machines, after the migration

1. A laptop task's agent is resumed on the laptop by the mini. Close the agent's pane on the laptop. Within 2 `Ledger` ticks, a new pane on the laptop runs the same conversation id, and the mini's Restate shows one `effects.on` resume in that `Owner`'s journal.
2. A mini task's agent, the same on the mini.
3. The laptop asleep for 10 minutes blocks nothing on the mini. While it sleeps, a mini task's PR gets a WAKE, a mini `cos watch` session gets its WAKE, and `cos doctor` on the mini shows no paused or backing-off invocation. On wake, no laptop pane is resumed.
4. A laptop session's PR is woken over Reason. Push from a laptop session that has no task. Its PR's next settled read sends the WAKE to that session through Reason from the mini.

## 13. Risks, unproven, and the user's calls

| Risk | Effect | Mitigation | Status |
|---|---|---|---|
| The mini is the single point of failure for every machine | With the mini down, no machine gets wakes or ledger writes. | KeepAlive daemons, `mini-watch`, the laptop's doctor | Accepted by the pick of one orchestrator |
| Rex is a remote shell | A compromised mini controls the laptop. | the Tailscale ACL in section 8 | User call |
| Remote resume | `rex-agents --server` checks the cwd locally and fails. | run `rex-agents resume` on the host through `effects.on` | Proved laptop to mini (section 14); mini to laptop waits on the laptop's Rex |
| `effects.on` output | Rex errors and a command's exit 3 share exit 3. | check `block_ids` before trusting the status | Proved laptop to mini (section 14) |
| Reason status from the mini | It fails: `this session is not registered`. | run it through `effects.on` | Proved (section 14) |
| Address by conversation | `effects.conversation_address` resolves only sessions on the machine that runs it (`is_me`, `effects.py:478-489`), both ways. | the hooks resolve the session's own address on its machine and send it with each subscribe and SessionStart; the `Owner` uses the stored address when its lookup returns nothing | Proved (section 14); fix lands in S2 |
| The laptop's Rex on the tailnet | `0xjgv-rex` refuses TCP 443 even from the laptop; the mini reaches it by ping only. | the user's call (section 13, 4) | Blocks S3's live check 1 |
| Pop-ups come from the mini's Reason person | `popup` notifies `who.person` of the machine that runs it (`objects.py:150-154`). Laptop sessions' pop-ups now come from `juans-gaitan-0xjgv-mini`. | It matches the time before the interim, when the laptop used the mini's Restate. | Known |
| A push during a mini outage is lost | The hook logs and gives up. | A task's PR binds from the ledger on the next tick. An ad-hoc session's next push subscribes it. | Accepted |
| Codex agents have no hooks | No SessionStart or push submission, so no `pane` or `conv` arrives by itself. | `cos start` sets them for a Codex launch. | Open since #84 |
| Endpoint threads | Every Rex effect now runs on the mini's endpoint, which has min(32, CPUs + 4) threads (`one-poller.md` 8). | 10 s timeouts on reads. Long effects run only in their own `Owner`. | Inferred, not load-tested |
| Migration's `take` | It reorders a re-subscribed PR's entries. | Only the 4 declined-today PRs take it. | Known |

Recommendations that need the user's yes:

1. **What replaces ledger tasks and `cos start`.** Recommended: tasks stay as optional intent on an `Owner`. An `Owner` with a task gets resume, chase, reminders and wait release. An `Owner` without one gets wakes and failover, and is resumed only after `cos watch --resume`. `cos start <task>` stays the one way cos creates work. Hooks stay the way cos learns about work. `cos own <task>` lets a running session adopt a task. Needs the user's yes. Weighed: deleting tasks, which loses `wait_for`, the evidence gate and retro; and resume for every session, which reopens sessions a human closed on purpose.
2. **What the chief becomes.** Recommended: the driver `Owner` of its ledger (section 7), resumed like any `Owner`, on any machine. Needs the user's yes. Weighed: keeping `chief.lock`, which ties the chief to the machine that holds the ledger files; and no chief, with alerts going straight to the human.
3. **Ledger files.** Recommended: `events.jsonl` stays the record, single-homed on the mini, with `Ledger` as its one writer and the `ledger` CLI over ingress. Needs the user's yes. Weighed: task state only in Restate, which moves retro, distill and the inbox off files for no orchestrator need; and files on each machine reached through Rex, which keeps the collision and an empty distill on the mini.
4. **The laptop's Rex on the tailnet,** with or without an ACL that lets only the mini reach it. Needs the user's yes.
5. **A pinned `Owner` on a sleeping machine holds its wake,** and the sessions behind it wait, as a lead holds it today. The alternative is an ack timer for pinned entries that passes the wake on. Needs the user's yes.

Not designed here: GitHub webhooks, Codex hooks, a `--session-id` flag in rex-agents, and moving `PR.decide`'s reject delivery into `Owner`.

## 14. Proved on 2026-11-28, before the build

Two sessions ran these against the real machines, the laptop playing the orchestrator and the mini the target, since the mini cannot reach the laptop's Rex yet.

| Claim | Run | Result |
|---|---|---|
| The interim Restate is gone | `launchctl print` of the laptop's durable and restate-server jobs; `cos durable status` | both not found; cos reaches the mini's Restate |
| Address by conversation across machines | `effects.conversation_address(conv)` on each machine for a live session on each | resolves only on the session's own machine, both ways; `who --json` lists the other machine's sessions but carries no conversation id |
| Reason status from the mini | `reason-network status` as a laptop conversation | `this session is not registered` |
| Rex across machines | `rex -S` and `nc -z` 443 | laptop to mini works; mini to laptop fails; the laptop's `0xjgv-rex` refuses 443 even locally |
| `effects.on` | `rex -S <mini> run --wait --keep-open --shell=none -s cos-actions … --json -- git rev-parse --short HEAD`, then `rex capture -b` | exit 0, capture `648197d`, 0.2 s; `exit 3` returns 3 with stdout and stderr interleaved; a login shell finds `gh`, `wt-impl`, `ledger`; Rex's "session not found" also exits 3 |
| Remote resume, `rex-agents --server` | from the laptop with the worker record in a temp state dir | `Working directory does not exist`, exit 1, nothing launched |
| Remote resume, on the host | `effects.on` running `env CLAUDE_CODE_SESSION_ID=<launcher> rex-agents resume --name poc-worker --task …` on the mini | exit 0; rex-agents opened the worker in its own session; the mini confirmed the same conversation resumed and answered `resumed-from-laptop` |
