---
name: evidence-gate
description: Gate an Orca worker's "done" on `cos evidence`, with a review by another model family. Use as an Orca coordinator before you accept a worker's PR, or as an Orca worker whose spec names this skill, `LEDGER_DIR` and `LEDGER_AS`.
---

# Evidence gate

`cos evidence <task>` and `cos verify <task>` read one record, `ledger show --json <task>`, and from it the fields `pr`, `worktree`, `evidence`, `check`, `model` and `harness`. So the coordinator mirrors each gated Orca Task into a ledger task, and the worker proves its head against that task.

The gate is a convention the coordinator follows. Nothing in Orca stops a coordinator that skips `cos evidence`: a `worker_done` with `--outcome succeeded` settles the Task on the worker's word.

## Coordinator

Per gated Task, before you start its worker:

```sh
export LEDGER_DIR=${XDG_STATE_HOME:-$HOME/.local/state}/cos/orca-<repo>   # a ledger of its own, never a chief's cos-<repo>
mkdir -p "${LEDGER_DIR%/*}"                                               # ledger needs the parent to exist
ledger new --as driver <task> "<title>" &&                                # no --lead
ledger set --as driver <task> check="<the repo's one check, e.g. make test>" evidence=.cos/evidence.json model=<resolved model ID, e.g. claude-opus-5-5> harness=<claude|codex>:<model>
```

`ledger new` refuses a task that exists (`task_exists`), and the `&&` stops there: pick a new name, since `ledger set` would overwrite another Task's record. Carry `LEDGER_DIR` into every shell that runs `ledger` or `cos` for this Task.

`model` is the resolved ID the worker is launched with (`worker-start --model`): the review is judged against its family, the first `-` segment (`claude`, `gpt`, `gemini`). An alias such as `opus` names no family.

Start the worker with `orca orchestration worker-start`. Its spec names this skill, or carries the Worker section below for a worker that cannot load it by name (a Codex worker, say), and gives the two variables, `LEDGER_DIR=<the path above>` and `LEDGER_AS=<task>`. Then, from its receipt, whose `workspace` is `<repo id>::<path>`:

```sh
ledger set --as driver <task> state=active worktree="<the path after ::>"
```

`state=active` lets the task move to `done` later: a ledger task cannot go from `todo` to `done`.

On the worker's `worker_done`, run `cos evidence <task>` yourself, on the worker's machine with the worker's cos state root (`COS_STATE`, else `${XDG_STATE_HOME:-~/.local/state}/cos`): it reads that root's `cos verify` records and teammate log.

- Exit 0 lets the work proceed.
- Any other exit goes back to the worker with the stderr lines: `orca orchestration send --to dispatch:<id> --subject "cos evidence failed" --body "<the lines>"`.
- Two `unverified:` lines are expected for an Orca worker and are not failures: `unverified: brief check: no Claude Code transcript of <task>'s lead on this machine` and `unverified: rules: <task>'s terms predate the rules list`.

A later Task that must wait for the gate cannot depend on the worker's Task: Orca unblocks dependents as soon as a Task succeeds. Create a companion Task and make the dependents depend on it:

```sh
orca orchestration task-create --task-title "<task> gate" --spec "cos evidence <task> passes" --deps '["<worker task id>"]'
# after cos evidence <task>:
orca orchestration task-update --id <gate task id> --status <completed|failed> --result "<the cos evidence line>"
```

`cos queue` walks every ledger under the state root, this one included, so it can list the PR as ready before your gate ran; the asker reads its own ledger only. Either way, tell the human the PR URL, its head and the `cos evidence` result, and that the merge is theirs.

The worker's push subscribes its session to the PR's cos wakes. Keep the worker open until the PR merges or closes, or have it run `cos unwatch <PR URL>` in its own session before you release it. Never run `cos unwatch` from a shell cos cannot tie to a conversation: with none, it declines every subscriber to the PR.

After the merge: `ledger set --as driver <task> state=done`.

## Worker

In order, from your worktree:

1. Export the two variables your spec gives, `export LEDGER_DIR=<path> LEDGER_AS=<task>`, in every shell that runs `cos` or `ledger`: without `LEDGER_AS`, `cos verify` has no task and `cos teammate ask` logs the answer for no task, so `cos evidence` cannot credit it. Use `command cos` if `cos` is a shell function.
2. Commit.
3. Run `cos verify` (it adds `.cos/` to the repo's `info/exclude`, so the evidence stays out of git; it takes minutes: run it in the background, and edit nothing in the worktree while it runs). It runs the task's `check` on your HEAD merged onto the default branch's tip, in a clean worktree, and records the verdict at that head. Push only a head it passed. A commit after it starts needs its own run.
4. Open the PR, then `ledger set <task> pr=<PR URL>`.
5. Ask a reviewer of another model family than yours: a teammate named `reviewer` or `reviewer-<x>` (`cos teammates` lists them; the `harness` line of its `PROFILE.md` names its model). Commit first, then from your worktree: `cos teammate ask reviewer "<question>"`. The question carries the PR diff at your head (`git diff <base>...HEAD`, saved to a file and passed as `"$(cat <file>)"`), leaving out every credential file the diff touches (a deleted or changed `.env` carries its values), generated files and lockfiles (summarise a dependency change instead), and naming the paths left out; split a large diff into rounds on one thread, and smaller again on `E2BIG` (the question, the environment and the reviewer's launch share one argument limit); and the task as first written, word for word, not your own verdict or the evidence, so the reviewer judges the code against what was asked. It asks the reviewer to name each behaviour rule the task does not ask for; for each stored field or state transition whose meaning changed, every writer and what it now does; and for each path that deletes or overwrites data, the inputs that reach it. Fix or answer with evidence each finding of major severity or above. A fix you commit needs another round on the same thread: `cos teammate ask reviewer --thread <id> "<the fix delta>"`. A review you run yourself (`codex exec`, a subagent) does not count, nor does a teammate that `cos teammates` lists as living on another machine: `cos evidence` reads this machine's teammate log. With no reviewer of another family on this machine, send the coordinator an escalation instead of a `worker_done`.
6. Write `.cos/evidence.json`:

   ```json
   {"pr": "<PR URL>", "sha": "<full 40-character PR head>",
    "criteria": [{"criterion": "<done criterion, as the task words it>", "command": "<command you ran>",
      "exit_code": 0, "output_tail": "<last lines of its output>", "pass": true}],
    "review": [{"where": "<file:line>", "why": "<what a reviewer should check there>"}],
    "consults": [{"teammate": "reviewer", "thread": "<thread id it printed>", "question": "<one line>",
      "outcome": "<what you changed, or why you declined>"}],
    "assumptions": ["<choice that affects scope, compatibility or safety>"],
    "open_risks": ["<what remains unproven>"]}
   ```

   One `criteria` entry per done criterion, in the task's order; a criterion that is not a test takes the command that shows it, and `pass` says whether the output meets it. `review` names the 1 to 3 places where a wrong line would cost the most. `consults` cites each teammate thread you asked, the reviewer's included. After every push, rerun what the push could change and rewrite the file, so `sha` stays the PR head.
7. Run `cos evidence <task>` until it exits 0, fixing each line it reports.
8. Send `worker_done` with the evidence as its report and the head SHA in its subject, using the `--from`, `--task-id` and `--dispatch-id` your Orca preamble gives:

   ```sh
   orca orchestration send --from <your terminal handle> --type worker_done --subject "evidence passed at <40-char head>" --body "<what you did, what you found, what is left>" --task-id <task id> --dispatch-id <dispatch id> --outcome succeeded --report-path "<worktree>/.cos/evidence.json"
   ```

   Do not add `--payload`: `worker_done` refuses it beside `--report-path` (`invalid_argument: Use either --payload or structured payload flags, not both.`).

Never merge the PR.
