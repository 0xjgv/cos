# One orchestrator on the mini

One Restate on the mini runs cos for every machine. It reads each PR that a session pushed or watched. For each change the PR needs, it sends one message to the session that owns the PR. The other machines run only hooks, CLIs and `cos serve --host-only`.

This page describes what shipped in #123, #124, #125 and #126 (main @ df533ab). The exact wake rules are in the README paragraph **Who gets a WAKE**, and the delivery table is in [`cos/bin/deliver.py`](../cos/bin/deliver.py).

## What runs where

| Machine | Runs | launchd |
|---|---|---|
| the mini, `0xjgv-mini` | `restate-server` 1.8.1, and `cos serve`: the endpoint, the host, `cos doctor --alert` every 900 s and the weekend `cos distill` | two LaunchDaemons with `UserName juan`: `com.0xjgv.restate-server`, `com.0xjgv.cos` |
| every other machine | the hooks, the CLIs, `cos serve --host-only`: the host and the doctor | one LaunchAgent, `com.0xjgv.cos` |

`cos durable serve` listens on `127.0.0.1:19080` on the mini, and only restate-server calls it. It serves four objects:

- `PR`: one per PR URL. It holds the subscribers in wake order, the last read, and the pending or missed wake.
- `Branch`: one per pushed branch until its PR opens. Then the `Poller` moves its subscribers to the `PR`.
- `Poller`: one per GitHub login. It reads each PR every 330 s (`COS_POLL_S`), and every 60 s while a check runs (`COS_POLL_HOT_S`).
- `Owner`: one per session, keyed by its conversation (`claude-code:<id>` or `codex:<id>`). It asks the session's machine to deliver each wake, waits on a Restate awakeable for the reply, and keeps the reply.

#123 deleted the `Ledger` object and lead supervision. A lead is a session, and its push subscribes it like any other session's. The `ledger` CLI and its files stay on each machine, and no Restate object reads them.

`tailscale serve` on the mini exposes the ingress and the admin API to the tailnet, with no other authentication. Each other machine points its shells there:

	COS_RESTATE_INGRESS=http://0xjgv-mini.tailee4231.ts.net:18080
	COS_RESTATE_ADMIN=http://0xjgv-mini.tailee4231.ts.net:19070

## How a wake reaches a session

```
  any machine                        the mini                         the owner's machine
  -----------                        --------                         -------------------
  git push -> cos claim-hook ------> Branch.subscribe
  cos watch -----------------------> PR.subscribe
  SessionStart, SessionEnd --------> PR.session
                                     Poller reads GitHub
                                     PR.observe: a settled wake key
                                     Owner.offer ---- Reason ------->  cos serve's host, session cos-actions
                                                     deliver           deliver.py reads local Rex and Reason
                                                                       live: reason-network send -> session
                                                                       gone: resume the session with the packet
                                     awakeable <----- ingress -------  reply {id, result, why}
                                     PR.report       POST /restate/awakeables/<id>/resolve
```

1. A hook or a CLI subscribes the session. `cos claim-hook` on a push, and `cos watch`, record where the session runs: its machine's Reason `person`, its Rex `pane` (`REX_BLOCK`) and its `cwd`.
2. The `Poller` reads the PR. `PR.observe` derives a wake key from the head sha, the flags and the open threads. It holds a new key until a later read confirms it with no check pending, for at most 10 minutes (`COS_SETTLE_MAX_MIN`).
3. The `PR` offers the wake to one candidate at a time, the owner first, else the first active subscriber. The candidate's `Owner` makes a Restate awakeable and sends `deliver` (`{id, conv, pane, cwd, packet, resume: true, reply: <the awakeable's id>}`) to `<person>/cos-actions`. It waits on the awakeable for 90 s (`COS_DELIVER_S`). The host resolves it with the reply through the mini's ingress (`COS_RESTATE_INGRESS`).
4. On the owner's machine, `deliver.py` reads the pane from local Rex and the conversation from local Reason:

	| Rex: the pane | Reason: the conversation | deliver does | reply |
	|---|---|---|---|
	| runs a program other than a shell | a live session | `reason-network send` | `delivered` |
	| runs a program other than a shell | no live session | nothing | `failed` |
	| none recorded | a live session | `reason-network send` | `delivered` |
	| none, gone or a bare shell | no live session | resumes it with the packet | `resumed` |
	| recorded, but gone or a bare shell | a live session | nothing | `failed` |

	If either read fails, deliver does nothing and replies `unknown`.

	A lead with a rex-agents record resumes through `rex-agents resume`. Any other Claude Code session resumes with `claude --resume` in a new tab of the Rex session `cos-sessions`. A Codex session with no record cannot resume, so it gets `failed`.
5. The `PR` acts on the reply:

	| Reply | Result |
	|---|---|
	| `delivered`, `resumed` | The candidate becomes the owner. If it does not push within 15 minutes (`COS_ACK_MIN`), it goes `offline` and the next candidate gets the wake. |
	| `failed` | The candidate goes `offline` (`deliver failed`), and the next candidate gets the wake at once. |
	| `unknown`, no reply in 90 s, or a reply to another id | The wake stays held, and the next read offers it again with a new id and a new awakeable. During a failover, a timer offers it again after 15 minutes. |

The host serves only the Reason person that `machine.json` names as `orchestrator`. It runs each request id once, and it keeps the reply in `<state root>/deliveries.json` for 7 days. A repeated id resolves the repeat's awakeable with the stored reply. A failed resolve costs one log line. A `SessionEnd` hook marks the session `offline` and passes its pending wake to the next candidate. A `SessionStart` resume hook marks it active again and prints any wake that it missed.

## Why it is built this way

- Reason resolves a conversation's address only on that session's own machine (measured on 2026-11-28, both ways). So the send must run on that machine.
- Rex is the proof that a session is alive, and it must be read where the session runs. The mini cannot reach the laptop's Rex (measured), and `rex-agents --server` refuses a cwd that it cannot see.
- The reply comes back through Restate, not Reason. A reply over Reason needs a session to receive it, and Reason refuses a send from a session to itself, so it cannot be the mini's own `cos-actions`. A per-attempt reply session left one idle session behind per attempt, and past 200 of them the laptop could no longer address a new one: its reply failed, the mini read `unknown`, and the same WAKE went out again every few minutes (measured on 2026-11-29). An awakeable needs no session, and its completion is durable in the `Owner`'s journal.
- The aim is one message per required change. Of 66 chief alerts since 2026-11-21, 59 cleared by themselves, so #123 removed those alerts. See [What cos sends](#what-cos-sends).

## What cos sends

| Message | To | When |
|---|---|---|
| WAKE packet | the owner | Once per settled wake key. From the second failed CI round, it carries `round <k>`. |
| End notice | each subscriber that did not decline | Once, when the PR merges or closes. |
| Missed pop-up | the `notify` person in `machine.json` | Once per head, when no subscriber can take the wake. It lists each subscriber's resume line. |
| Ready-to-merge pop-up | the `notify` person in `machine.json` | Once per head, for a PR that a `cos watch` session holds. `cos queue` lists it as `watch:ready:`. |
| Reviewer re-request | GitHub | Once per sha and reviewer, for a human who commented or requested changes on an older commit. A failed call costs one pop-up. |
| Reject | the owner | When the human runs `cos decide <id> reject`. |

#123 removed `unresolved:`, the CI-rounds alert, the lessons ask, the stalled notice and the ledger alerts.

## Set up a machine

On every machine, the mini included, name the orchestrator:

	cos machine --write --orchestrator juans-gaitan-0xjgv-mini

Install the hooks in `~/.claude/settings.json` as the README shows under **Who gets a WAKE**.

Run `cos install-launchd` on each machine. It installs the jobs for the machine's role: `machine.json` names the mini as `orchestrator`.

On the mini, the jobs are LaunchDaemons. The mini runs headless with FileVault on and no GUI login, so a LaunchAgent never loads there. With no GUI login, `cos install-launchd` stages the two daemons in `~/.local/state/cos/boot/` and prints the `sudo` commands an admin runs once. After that, `cos update` (or `make install`) restarts `cos serve` with no `sudo`: it stops the process, and launchd's `KeepAlive` starts the new code.

On the mini, name the laptop's person as `notify`, so pop-ups reach a screen:

	cos machine --write --notify juans-gaitan-0xjgv-2

Then set `COS_RESTATE_INGRESS` and `COS_RESTATE_ADMIN` in the shell profile, before `cos install-launchd`: launchd reads no shell profile, so `cos install-launchd` copies `COS_RESTATE_INGRESS` into the `com.0xjgv.cos` job, whose host resolves each reply there (`--refresh` keeps the job's own). The mini needs none: the default, `http://127.0.0.1:18080`, is its own ingress.

## See what it is doing

- `cos watches`: every watched PR on every machine, with its subscribers, owner and pending wake, and a link to each `Owner`'s invocations. It reads only Restate.
- `cos board`: one ledger's tasks, each with its PR from Restate and its pane from Rex.
- `cos pr <url>`: one PR, read from GitHub. It reads no Restate.
- `cos doctor`: the launchd jobs, the admin API, the endpoint's `/health`, paused invocations, the `orchestrator` in `machine.json`, the `cos-actions` listener, and sessions that Reason does not list.
- `cos durable ui`: the Restate UI. An `Owner`'s state holds the last reply for each PR as `prs[<pr>].delivery`. The `deliver` step in its journal holds the same reply.
- `cos serve`'s log on each machine, `~/.local/state/cos/cos-launchd.log`, has one `cos deliver: <id> <conv>: <result>: <why>` line per request, and on the mini the endpoint's requests too.

## Known limits

- A machine that never replies holds its sessions' wakes. Each read retries with a new id. The wake does not pass to the next candidate, and the human gets no pop-up.
- The end notice and the reject go from the mini to a Reason address. The mini can resolve only its own sessions, so a session on another machine that only pushed gets neither. A `cos watch` session stored its address and gets both.
- `cos serve` runs the doctor. If the process hangs without exiting, nothing reports it.
- Nothing writes `<ledger>/wakes.jsonl` now. `cos retro`, `cos distill` and `cos watches` read only its history.
