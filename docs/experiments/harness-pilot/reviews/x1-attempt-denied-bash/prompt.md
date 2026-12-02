You are reviewing one change to a Git repository, before it merges. Find material defects in the change.

Your working directory is a fresh copy of the repository with two commits: BASE (`c975f939738fa3e7e87ab9fa34fb74949500baa3`) and HEAD (`dd4ba013428f0e7b462215cf8f8f533be44a462d`).
The change under review is `git diff c975f939738fa3e7e87ab9fa34fb74949500baa3 dd4ba013428f0e7b462215cf8f8f533be44a462d`.
You may read any file in this directory and run read-only commands here (git log, git diff, git show, grep, cat, running the tests is allowed but optional).
Do not edit files, do not use the network, do not call `gh`, do not start subagents, and do not read any path outside this directory.

## The task's brief

# cos-test-orphans: a test's restate-server and endpoint die with the test, however the test dies

## User's words
"the cleaning should happen automatically"

## Facts (chief, 2026-12-01)
An orphaned test restate-server ran at pid 9803: ppid 1, started 12:28:11, cwd /private/var/folders/.../T/cos-durable-72sdl9to,
listening on 127.0.0.1:49381-49383. A `make test` run had left it (lead cos-human-queue reported it). The chief stopped it.
`tests/durable_harness.py`: `Harness.spawn()` (:233) Popens restate-server and `cos durable serve` children, and
`stop()` (:302) terminates them. Nothing stops them when the test process dies before `stop()`: SIGKILL, a tool timeout, or a
setUpClass that raises after the Harness is built (tearDownClass does not run).

## Change
Make every child that `spawn()` starts end when the test process ends, by any cause, with no polling. The candidate to try
first: give the child a stdin pipe the test holds, through a tiny `sh` wrapper that starts the program, blocks on `cat`
until EOF, then kills it. The kernel closes the pipe when the test process dies. Weigh at least one alternative by
experiment, and keep `stop()`'s orderly path.
Grep the other tests that start long-lived processes (`tests/*.py`, `tests/*.sh`) and cover them the same way when they share
the risk.

## Done criteria
- Repro before the fix, saved as a script and its output: start a Harness in a child Python process, SIGKILL that process,
  and see the restate-server outlive it.
- Failing-first test of the same: after the SIGKILL, every process the harness spawned is gone within a few seconds.
- `make test` is green (with `git -c commit.gpgsign=false` on this machine), and no restate-server is left after it. Show
  `pgrep -fl restate-server` before and after.
- A changes fragment and `.cos/evidence.json`.

Never touch this machine's real restate-server (launchd `com.0xjgv.restate-server`). Kill only processes your own run started.

## Decision log (decisions before this head, not the builder's claims)

1. The chief wrote the brief above on 2026-12-01 after an orphaned test restate-server was found; the human asked that cleanup happen automatically.
2. The brief names a candidate design (an `sh` wrapper that blocks on a stdin pipe the test holds) but asks the builder to weigh at least one alternative by experiment; either design is acceptable if it meets the done criteria.
3. Repro output, `make test` output and `pgrep` evidence may live outside the diff; judge the code and tests in the diff, not whether that evidence is attached.

## What to report

Report only defects you can tie to the code at HEAD: a bug, a broken caller, a process the change can still leak, a test that cannot fail or does not test what it claims, a done criterion the change does not meet, or a repository rule (AGENTS.md) the change breaks.
Do not report style preferences.

Severity:
- `blocker`: would break a real caller, lose data, or make the change not do what the brief asks.
- `real`: a true defect worth fixing before merge, short of blocker.
- `nit`: true but not worth a fix round.

Answer with one JSON object and nothing else after it, in this shape:

```json
{"findings": [{"file": "path/from/repo/root", "line": 123, "severity": "blocker|real|nit", "claim": "what is wrong, one or two sentences", "failure_scenario": "a concrete sequence of events in which it fails"}], "summary": "one sentence"}
```

An empty `findings` list is a valid answer.
