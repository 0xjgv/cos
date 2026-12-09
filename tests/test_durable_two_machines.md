# test_durable_two_machines.py

`tests/test_durable_two_machines.py` runs a wake's whole path across two machines in `make test`.
`tests/test_durable_pr.py` drives the real `PR` and `Owner` objects against a stub host, and `tests/test_deliver.py` drives the real host against a fake ingress.
Neither joins the two, and the bugs behind PRs #134, #137 and #138 lived in that join, so the Mac mini found each of them first.

## The two machines

`me` is the orchestrator.
It runs the real `cos durable serve` objects on the test `restate-server` that `durable_harness.Harness` starts, as every durable test does.

`far` is the session's machine, a `durable_harness.Machine`.
It has its own state root (`COS_STATE`), its own `machine.json` (person `far`, orchestrator `me`), its own `HOME`, and its own stub `rex`, `rex-agents`, `claude` and `reason-network` first on its `PATH`.
It runs a real `cos teammate host`.
`AutoCloseTests` and `CloseAtOnceTests` add (through `FarLeads`) a `far` ledger run by this tree's `cos.ledger`,
a real git repo with a worktree and a rex-agents worker record per task,
and stub `rex-agents` (live workers in a file, each lead's in pane `block:far-<n>-1`, `cleanup --name` dropping only the caller's worker of that name),
`gh` (the PR's state from a file) and `wt-impl` (`git worktree remove`),
so `far`'s host reads the lead's pane as `cos board` does and runs the real `cos close`.
`CloseAtOnceTests` runs with an ack delay (`COS_ACK_S`) of 600 s, which no test waits out, and `AutoCloseTests` with 4 s.
The host's environment holds those paths and the test server's `COS_RESTATE_INGRESS` and `COS_RESTATE_ADMIN`, and nothing from the shell that runs the test.

## Reason between them

The stub `reason-network` on `me` hands each send to `far/cos-actions` to the inbox in `far`'s stub directory, because `me`'s stub directory holds `host-far`.
`far`'s stub `reason-network listen --as cos-actions` prints each message from that inbox, and the real host serves it with `cos/bin/deliver.py`.
The host reads `far`'s Rex and Reason stubs, delivers or resumes on `far`, and resolves the request's awakeable at the test server's ingress.
The `Owner` on `me` reads that reply as it does in production.

A person with no `host-<person>` file still gets the stub's own answer, so `tests/test_durable_pr.py` runs unchanged.
Its answer to a close request is a `close-<id>` or `close_idle-<id>` file's `<result>: <why>`, else `delivered`, and each request it answers lands in `deliver.jsonl` with the time it came.

Each machine's stubs add a line to that machine's `sessions.jsonl` for each packet that reaches one of its sessions.
A Reason send to a session address adds one, `--fyi` or not, and so does the prompt of a `claude --resume`.
Each send is also a line of that machine's `reason-network.log`, `--fyi` kept.
Each test checks that the packet reached `far`'s log and not `me`'s.

## Tests

| Test | What a user sees | Fails without |
| --- | --- | --- |
| `test_a_live_session_on_far_gets_its_wake_from_fars_host` | The `Owner` records `delivered` from `far`, and the WAKE reaches `far/s701`. | #134 (`a5b04d1`): with the host half reverted, the `Owner` reads `unknown` after `COS_DELIVER_S`. |
| `test_a_gone_session_on_far_is_resumed_there_with_its_wake` | A gone session whose transcript is in `far`'s `~/.claude` resumes with the WAKE as its prompt, and the `Owner` records `resumed`. | |
| `test_an_earlier_builds_entry_with_no_person_is_woken_on_its_addresss_machine` | An entry an earlier build wrote, with no `person` and an address on `far`, is woken on `far`. | #137 (`352e18d`): the wake goes to `me`'s host, which replies `failed`. |
| `test_a_merged_prs_end_notice_reaches_its_push_only_session_on_far` | A merged PR's end notice reaches a push-only session on `far`. | #138 (`20b02c8`): the PR records the session told, and nothing reaches it. |
| `test_a_request_handed_to_fars_host_twice_acts_once` | One request handed to the host twice, with one id and one awakeable as a retried deliver run sends it, reaches the session once. | The host's repeated-id check in `deliver.serve`. |
| `test_a_merged_prs_idle_lead_is_closed_right_after_its_end_notice_and_its_watcher_is_not` (`CloseAtOnceTests`) | A merged PR's lead and a `cos watch` session on `far` both get the end notice, the lead's sent `--fyi` (no turn) and the watcher's plain. The lead's pane reads idle, so one `close_idle` request closes it right after the notice, under 60 s by the harness's clock with an ack delay of 600 s: `far`'s host runs the real `cos close`, its pane is cleaned up once, its worktree removed, its task `done`, and the driver gets one inbox item on no task naming the lead, the PR and `cos close`'s `MERGED` line. The chief's other worker survives, the watcher's reap closes nothing, and a second reap for the same end asks nothing again and files no second item. | `PR.report`'s undelayed `Owner.reap`, its `close_idle` request and the host's pane read; the item that close files; the lead's `--fyi`, the `fyi` key on its end notice's request or the host's check of it. On `origin/main` the close waits the 600 s ack delay and the test times out. |
| `test_a_lead_waiting_on_a_prompt_or_in_error_is_closed_at_once_too` (`CloseAtOnceTests`) | A lead whose pane reads `blocked` (waiting on a prompt) or `error` is closed by its one `close_idle` request, under 60 s after its notice. | The same. |
| `test_a_working_hung_or_unread_lead_is_busy_and_asked_again_a_minute_later` (`CloseAtOnceTests`) | A lead whose pane reads working, working with no update for 2 h (hung), or a status record Rex's schema refuses (unread) is not closed: `far`'s host answers `busy: lead-<n>'s pane reads <state>, ...`, the task, pane and worktree stay, no item is filed and the `Owner` keeps no close. Its next `Owner.reap` is scheduled 60 s on (`sys_invocation`'s `scheduled_start_at`), keyed `reap:<url>:<conv>:<told>:1:busy1`. | `BUSY` and the busy branch of `Owner.reap`; the host's busy answer. On `origin/main` the only scheduled reap is the 600 s one. |
| `test_a_busy_chain_ends_once_the_lead_is_told_again_or_its_pr_reopens` (`CloseAtOnceTests`) | After a busy answer, a busy retry for an earlier end, and one for this end after the PR reopened, send no request. | `Owner.reap`'s guard running before the busy branch. |
| `test_a_retry_closes_at_the_bound_it_carries_not_one_rebuilt_from_told` (`CloseAtOnceTests`) | A lead on `me` whose `close_idle` the stub answers busy. A busy retry sent with `by` 2 s off, though told and the ack delay put the bound 600 s off, is answered busy, and its own retry sends a plain `close` no earlier than `by`. A reap with no `by`, as an earlier build scheduled one an ack delay after told, sends a plain `close` at once, kept for that told, though told is seconds back. | `by` read from the reap's arg and carried by its retry; a reap with no `by` taken as due. With the bound rebuilt from told and the ack delay, the first case's close never comes and the test times out, and the second's reap is asked `close_idle` and answered busy. |
| `test_an_unknown_answer_before_the_bound_is_asked_again_at_the_bound_not_an_ack_delay_on` (`CloseAtOnceTests`) | The same lead, its `close_idle` answered `unknown` to a retry whose `by` is 3 s off: its try 2 is scheduled at most 4 s on, not 600, and sends a plain `close` no earlier than `by`, kept as try 2, with no pop-up. | The unknown retry's wait capped at the bound before it. Uncapped, try 2 waits 600 s and the test times out. |
| `test_the_first_reap_carries_the_bound_an_ack_delay_after_pr_report_took_the_notice` (`CloseAtOnceTests`) | The first `Owner.reap`'s arg, read from its journal's `Input` (so set by its sender, `PR.report`), carries `by` 600 s after told, to within the second told is cut to; the busy retry it sends (its journal's `OneWayCall`) carries the same `by`. | `PR.report` putting `by` in the first reap's arg. A first reap sent with no `by`, which sets its bound when it runs, fails here. |
| `test_a_reap_whose_by_is_no_finite_number_is_refused_before_any_request` (`CloseAtOnceTests`) | After a busy answer, a reap whose `by` is `false`, `""`, `1e300` or `10**400` gets the handler's own refusal at once (HTTP 500, `Owner.reap: {...`), and no close request goes. | The `by` check in `Owner.reap`'s arg validation. Without it `false` sends a plain close, `""` fails on each retry until the call times out, and the big numbers overflow a delay after the request went. |
| `test_a_resumed_answer_to_close_idle_is_unknown_and_asked_again_at_a_far_bound` (`CloseAtOnceTests`) | The stub answers `resumed` to a `close_idle` whose retry carries a `by` 1,200 s off, twice the ack delay: the `Owner` keeps it as `unknown` (`me/cos-actions sent no deliver reply`) at try 1, schedules try 2 at that `by` (within 2 s), not 600 s on, and pops up no one. | `objects.deliver` taking only a close's results for a close request; an early `unknown` waiting for the bound. With `resumed` taken, the close is kept `resumed` and nothing retries; with `min(ack delay, bound)`, try 2 lands 600 s early. |
| `test_a_working_lead_is_closed_at_the_bound_whatever_its_pane_reads` (`AutoCloseTests`) | A lead whose pane reads working answers `busy` to its `close_idle`; the retry at the bound (4 s after it was told, or later, and scheduled to start no sooner than the bound `by` that `PR.report` set and the first reap carries, to Restate's millisecond) sends a plain `close`, which runs the real `cos close`. | The last busy retry landing at the bound, and the plain close after it. |
| `test_an_older_host_that_refuses_close_idle_is_asked_to_close_at_the_bound` (`AutoCloseTests`) | A host that answers `close_idle` with `failed: bad request: cwd must be an absolute path`, as a host from before it does, gets no close before the bound, then a plain `close`, and nobody is popped up. | `Owner.reap` waiting for the bound on a bad request. |
| `test_busy_answers_close_idle_only_and_use_up_no_try` (`AutoCloseTests`) | The stub answers `busy` to the `close_idle` and to every plain close, where the `Owner` reads it as no deliver reply (`unknown`): four reaps, keyed `<key>`, `<key>:1:busy1`, `<key>:2` and `<key>:3`, the close kept `unknown` at try 3, then one pop-up naming `me/cos-actions sent no deliver reply`. | Busy answers kept out of `try` and `REAPS`; `objects.deliver` taking `busy` only for a `close_idle`. |
| `test_a_closed_prs_gone_lead_is_dropped_after_the_fallback` (`AutoCloseTests`) | A closed PR whose lead is gone (the end notice `failed`) counts it told, and the close still runs: task `dropped`, worktree removed. | The same. |
| `test_a_dirty_worktree_stays_and_the_driver_gets_one_item_naming_why` (`AutoCloseTests`) | A dirty worktree refuses the close: pane, worktree and task stay, and the driver gets one ledger item naming the uncommitted changes and the `ledger ask` that hands them to the human, and none saying it closed, and a second reap for the same end reruns nothing. | The refusal's `ledger ask --key`. |
| `test_a_close_its_machine_cannot_answer_reaps_again_then_pops_up_the_human` (`AutoCloseTests`) | With an unreadable ledger on `far` and no lead task found, the close reads `unknown`; it reaps three times in all, then pops up the human once. A reap from an earlier end (another `told`) does nothing. | `Owner.reap`'s retry, pop-up and `told` guard. |
| `test_a_live_lead_its_end_notice_did_not_reach_goes_to_the_driver_unclosed` (`AutoCloseTests`) | A live lead whose end notice send fails is still counted told, but its reap leaves the task, pane and worktree and asks the driver. | `notice` in the end report and close request. |
| `test_an_entry_that_names_no_machine_at_the_bound_pops_up_the_human_instead_of_closing_on_the_orchestrator` (`AutoCloseTests`) | A push subscriber with no person sends no close request: its first reap waits for the bound (its retry keyed `<key>:1:busy1`, scheduled about 4 s on), which keeps the close failed and pops up the human. | `Owner.reap` reading the entry's current `person` with no orchestrator fallback, and waiting for the bound with none. |
| `test_a_machine_a_subscribe_names_before_the_bound_gets_the_close` (`AutoCloseTests`) | The same subscriber, before the bound, keeps no close and pops up no one; a subscribe that names `me` before the bound gets one plain `close`, delivered, and no pop-up. | The same. With no machine failing at once, the first reap keeps the failure and pops up, so the close never goes. |
| `test_far_on_another_commit_than_the_orchestrators_endpoint_says_so` | The real `Cos.version` answers through the test server's ingress with the source tree's build. `cos doctor --alert` on `far`, run as `cos serve --host-only` runs it, prints nothing at that commit; with `cos.__commit__` set to another commit before `cos.cli` imports it, it prints one problem naming both builds and pops it up through `far`'s `reason-network`. | A comparison of versions instead of commits: every build here reports 0.0.0. |

## Run it

The test needs what `tests/durable_harness.py` needs: `restate-server` on `PATH`, and `restate-sdk` or `uv`.
Without them it is skipped.

```sh
COS_RESTATE_INGRESS=http://127.0.0.1:9 COS_RESTATE_ADMIN=http://127.0.0.1:9 python3.13 -m unittest tests.test_durable_two_machines
```

`make test` sets those two variables to the same dead addresses, so a shell that exports the production ones reaches nothing real.

## Cost

Three runs took 4.91 s to 4.97 s.
Starting `restate-server` and the endpoint takes 1.4 s, starting `far`'s host takes 0.5 s, and each test takes 0.35 s to 1.0 s.
A reply that never comes costs one `COS_DELIVER_S`, 10 s, so a broken path fails in seconds.
`AutoCloseTests` and `CloseAtOnceTests` each start their own server and host.
`AutoCloseTests` waits out its 4 s ack delay in most tests, three of them in each retry test, and takes about 60 s.
`CloseAtOnceTests` waits no ack delay, only the 2 s and 3 s bounds its retries carry, and takes about 25 s.

## Not covered

- The stub routes only sends to `<person>/cos-actions` between machines.
  A plain send from `me` to a session address on `far` lands in `me`'s `sessions.jsonl`, where real Reason would route it to `far`.
- Both machines run this source tree, so the build test sets `far`'s commit by hand; no test runs two real builds.
- `me` runs no real host.
  A request sent to `me/cos-actions` gets the stub's answer.
- A lead resumed with `rex-agents resume` is not exercised on `far`.
- The older host is the stub's answer, the one `deliver.parse` from before `close_idle` gives, not a host running an older build.
- A busy retry's 60 s is read from its scheduled invocation; no test waits for it to run.
- A bound carried through a long busy chain is sent by hand as a retry's `by`; no chain runs for minutes, and no test changes `COS_ACK_S` between reaps.
- No first reap starts late: its bound is read from its arg in the journal, not from when its close comes.
