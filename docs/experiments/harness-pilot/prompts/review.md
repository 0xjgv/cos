You are reviewing one change to a Git repository, before it merges. Find material defects in the change.

Your working directory is a fresh copy of the repository with two commits: BASE (`{BASE}`) and HEAD (`{HEAD}`).
The change under review is `git diff {BASE} {HEAD}`.
You may read any file in this directory and run read-only commands here (git log, git diff, git show, grep, cat, ls, sed -n, head, tail, wc, find).
Do not edit files, do not use the network, do not call `gh`, do not start subagents, and do not read any path outside this directory.

## The task's brief

{BRIEF}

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
