# Protocol loop: design

Status: draft for discussion, 2026-11-25. Nothing here is built. Each decision carries a tag: **Settled** means we agreed on it, **Proposed** means one of us suggested it, and **Open** means it needs an answer. Edit any section in place.

## The idea

A Linear ticket starts an agent session. Hooks steer the session until its PR merges. One file, `PROTOCOL.md`, holds every rule the session must meet and every point where a human must approve. No supervising session exists. The system stays out of the agent's work until a question, a permission, or a protocol gate needs attention.

## Goals and limits

| Decision | Tag |
|---|---|
| The system acts only on a question, a permission, or an unmet gate. A model does not watch healthy sessions. | Settled |
| Linear is the board and the source of dependencies between tickets. | Settled for now |
| Everything runs on one machine. | Settled for now |
| The design does not have to reuse the `cos` code. It can remove or replace any part of it. | Settled |
| Reason Network stays as the one way to wake a session. | Settled |
| A model coach runs only when a session is stuck. | Settled |
| No durable workflow engine. A poll and one stored row per ticket are enough. | Proposed |

The design does not cover delivery between machines, a replacement for Reason Network, or Codex sessions.

## What cos taught us

These counts come from 7 ledgers with 107 tasks and from 78 lead transcripts, read on 2026-11-24. The two scripts that produced them were throwaway and are not in the repo.

| Measurement | Value | What it means for the design |
|---|---|---|
| Times a lead ended a turn | 992, with a median of 7.5 per lead | A Stop hook fires often. It must decide in code, not with a model. |
| Real needs from leads | 22 questions and 7 failures | About 34 turn ends for each real need. |
| `AskUserQuestion` calls by leads | 0 | The lead terms told leads to message the chief instead. Without those terms, the tool becomes a usable trigger. This reading is an inference. |
| Questions that only the human could answer | About 14 of 22 | Most questions need no coach. They need a direct path to the human. This split is a hand classification of the first 260 characters of each question. |
| Design questions a coach could answer | About 6 of 22 | Too few to justify a model in the question path. |
| `DONE:` messages | 37 of 70 lead messages | The largest reason the chief woke. Code can check a done claim. |
| Heartbeat alerts and ended-lead items sent to the chief | 31 and 18 | Most are states that a gate can express. |

## How the loop works

One function answers one question: which gate is the first unmet gate for this ticket, and who owns it? This document calls the function `protocol next`. The name is a placeholder.

`protocol next` reads `PROTOCOL.md` and the live state of the worktree and the PR. It returns the gate, its owner, and the steer text. A gate has one of three owners:

- **agent**: the session can meet the gate by itself.
- **human**: a person must approve or unblock.
- **world**: the gate waits on something outside, such as a CI run or a review.

The loop has these steps:

1. A ticket becomes ready in Linear.
2. The waker creates the worktree and starts a session with the ticket as its brief.
3. The agent works. Each time it tries to stop, the Stop hook runs `protocol next`.
4. If the agent owns the first unmet gate, the hook blocks the stop and gives the steer text. Otherwise the hook lets the session stop. If a human owns the gate, the hook also notifies the human.
5. The waker polls GitHub. When the first unmet gate changes to one that the agent owns, the waker wakes the session through Reason Network.
6. When the PR merges, the waker removes the worktree and closes the session.

Three callers share `protocol next`:

| Caller | Runs when | Action |
|---|---|---|
| Stop hook | The agent tries to stop | Blocks with the steer text, or allows the stop |
| Waker | A poll shows a change | Wakes the session, or notifies the human |
| Reviver | The session is gone and the ticket is open | Resumes the session |

The waker and the reviver are one launchd job. A hook runs only inside a live session, so a stopped or dead session needs this job.

## The triggers

| Trigger | Hook | What happens | Model |
|---|---|---|---|
| Gate | Stop | `protocol next` blocks the stop or allows it. | No |
| Permission | PreToolUse on Bash | A command that `PROTOCOL.md` reserves for the human gets a prompt in the pane. The human is notified. | No |
| Question | PreToolUse on `AskUserQuestion` | A question that names a human rule goes to the pane, and the human is notified. Any other question is denied with the instruction to decide and to record the assumption in the PR. | No |
| Stuck | Waker | The agent's gate is still unmet after three wakes. A coach with fresh context reads the PR and can call a panel. If the coach cannot clear it, the human is notified. | Yes |

Hook facts that the design depends on, from the Claude Code hooks reference as read on 2026-11-24 with CLI 2.1.331. None was tested in a live session.

- The Stop hook input has `stop_hook_active`, `last_assistant_message`, `background_tasks`, and `session_crons`.
- Claude Code ends the turn after a Stop hook blocks eight times in a row. Any tool call resets the count.
- A PreToolUse hook that returns deny blocks the tool, including under `bypassPermissions`.
- A PreToolUse hook can answer `AskUserQuestion` by returning allow with `updatedInput`.
- A command hook has a default timeout of 600 seconds.
- An `asyncRewake` hook that exits with code 2 wakes an idle session.

## PROTOCOL.md

**Proposed.** The file is an ordered list of gates, followed by the permissions and the question rules. Each gate names its owner. A gate can name a check command. The check exits 0 when the gate is met, 1 when the agent must act, and 2 when the gate waits on the world.

The Stop hook and the waker read `PROTOCOL.md` from the default branch on `origin`. They never read it from the worktree. Otherwise an agent could weaken the protocol in its own PR.

This example shows the shape. The check commands are illustrative.

```markdown
# Protocol

## Gates

### plan-written
owner: agent
check: test -s .loop/plan.md
steer: Write the plan and the done criteria from the ticket.

### tests-pass
owner: agent
check: loop-check tests-at-head
steer: Run the tests. Fix a failure that does not also fail on origin/main.

### visual-approval
owner: human
when: loop-check diff-touches templates css
ask: Approve the screenshots in .loop/shots before the PR opens.

### pr-open
owner: agent
check: loop-check pr-exists

### mergeable
owner: agent
check: loop-check pr-no-conflicts
steer: Merge origin/main and resolve the conflicts.

### ci-green
owner: agent
check: loop-check ci
steer: Read the failing job log and fix it.

### threads-resolved
owner: agent
check: loop-check review-threads

### reviewers-rerequested
owner: agent
check: loop-check reviewers

### approved
owner: world
check: loop-check approved

### merge
owner: human

## Permissions

human-only:
	gh pr merge
	production deploy scripts
	git push --force

## Questions

human:
	a yes on a visual change
	a split of a PR over 500 changed lines
	a locked signing key or a missing credential
agent:
	every other question. Decide, then record the choice under Assumptions in the PR.
```

Two rules keep the checks cheap. A check that runs tests reads a record of the run at the current head SHA and does not run the tests again. The Stop hook caches each result by gate and head SHA.

## How a session is woken

Reason Network delivers a message to a Claude Code session through the session's own Unix socket. Claude Code names the socket in `CLAUDE_CODE_MESSAGING_SOCKET`. Reason's MCP server runs as a child of the session, inherits that variable, and posts a `{"type":"user",…}` frame to the socket. The frame arrives between tool calls and starts a turn when the session is idle. The source is Reason's `DESIGN.md` at v0.12.17, section "Getting messages into agents". The variable and the socket exist in a live session on this machine.

Reason does not remove duplicate wakes. In `cos`, the heartbeat does that with one mark per head SHA and flag set. `reason-network send` has no idempotency flag.

**Proposed.** The waker sends a wake that carries no event. The wake means "run `protocol next` now". The waker keeps one row per ticket:

```
ticket    the Linear ID
key       hash of the first unmet gate, the head SHA, and the check output
woken_at  time of the last wake
attempts  wakes sent for this key
```

- The waker sends a wake when the key changes and the agent owns the gate.
- Several events between two polls change the key once, so they produce one wake.
- When the key has not changed after a cooldown, the waker sends the wake again. After three attempts, the stuck path starts.
- A lost wake costs one cooldown. No queue has to survive a restart, because the next poll reads the same state from GitHub.

The socket is not a documented Claude Code interface as far as we know. If an update breaks it, the fallback is an `asyncRewake` hook.

## Where each fact lives

| Fact | Source |
|---|---|
| The work to do | The Linear ticket |
| Dependencies between tickets | Linear's blocked-by relations. To verify. |
| The state of the work | The GitHub PR |
| The rules | `PROTOCOL.md` on the default branch |
| Which session owns a ticket | The branch name holds the Linear ID. Reason's directory lists sessions by repo and branch. |
| Wake history | One local row per ticket |
| What happened | An append-only log of gate, action, and time. Nothing reads the log to make a decision. |

## Human approval

**Proposed.** A human gate or a human-only command produces a prompt in the session's pane. The answer typed at that prompt is the approval. The notification is a Reason pop-up from `reason-network send --notify`. Reason limits pop-ups to one per sender per minute and drops them for messages older than 15 minutes.

Reason's `ask_user` is the alternative. It returns an approval that the human's machine signs, and an agent cannot write one. It waits ten minutes at most.

One weakness remains. Any agent that can run `rex` can send keys to another session's pane.

## What this removes from cos

| Part of cos | Replacement |
|---|---|
| The chief session | None. The waker does intake. |
| The ledger as a message bus | State read from Linear and GitHub, plus one row per ticket |
| `QUESTION:`, `DONE:`, and `FAILED:` messages | Gates and the `AskUserQuestion` hook |
| The inbox and the alert types | The first unmet gate and the stuck path |
| `cos evidence` | A gate check |
| `cos queue` | A Linear view and pane prompts |
| The chief address, leases, push claims, and the directory | The branch name and Reason's directory |
| The Hatchet plan | Shelved |

The design keeps Reason Network, `rex-agents`, `wt-impl`, the user-level hook that holds `gh pr merge`, and profiles.

## Risks

| Risk | Answer |
|---|---|
| Checks run on every stop, and stops are frequent. | Cache by gate and head SHA. Keep each check to one read. |
| An agent edits `PROTOCOL.md`. | Read the file from the default branch only. |
| The wake depends on a private socket. | Retry after the cooldown. Fall back to `asyncRewake`. |
| The Stop hook blocks in a loop. | Honor `stop_hook_active`. Block once per gate and head SHA. |
| A gate has no check command. | Such a gate needs a model or a human. Keep these few. |
| A CI failure also fails on the default branch. | The check returns "wait", so no session tries to fix it. One ticket owns the fix. |
| Before the PR exists, the state is in the worktree. | Gates before `pr-open` read local files. The waker cannot see them from GitHub alone. |
| The proof that a human approved is weak. | Open. See question 3. |
| Hooks run only where the configuration installs them. | Claude Code sessions only at first. |

## Open questions

1. What marks a Linear ticket as ready for an agent: a label, an assignee, or a state?
2. How does the waker read Linear? `wt-impl` only matches branch names and makes no Linear API call, so no Linear access exists in the current tools.
3. Which proof of human approval do we want: the pane prompt or the signed `ask_user` answer?
4. How many sessions run at once?
5. Where do lessons go? One option is a PR against `PROTOCOL.md` for each correction.
6. Does each repo have its own `PROTOCOL.md`, or do repos add to one shared file?
7. Is a poll every 5½ minutes fast enough, or do we want GitHub webhooks?
8. What does the stuck coach receive, and which tools does it get besides the panel?
9. What is the system called?

## First experiment

**Proposed.** One repo, one ticket, and five gates: `tests-pass`, `pr-open`, `mergeable`, `ci-green`, and `threads-resolved`. Build `protocol next`, the Stop hook, and a launchd poll that wakes through `reason-network send`. Record for the ticket how many stops the hook blocked, how many wakes the waker sent, and how many times a human acted. The `cos` baseline is 22 questions across 107 tasks and a median of 7.5 turn ends per lead.
