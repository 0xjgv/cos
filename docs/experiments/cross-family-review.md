# Cross-family review: does a second model family find defects a same-family reviewer misses?

Status: method and threshold fixed on 2026-12-02, before any reviewer ran.
Results are added below the line "Results" only after the runs; nothing above that line changes after the first review starts, except the corpus table, which is filled from ground truth written before any review.

## Question

For cos leads' diffs, does adding a reviewer from a different model family than the builder find material defects that a same-family reviewer misses, at an acceptable cost?
Answer per task class where the data allows.

## Method

### Builders

Every lead in the cos ledger was a Claude session (`harness` is `claude:opus:high` or `claude:opus:medium` on every task; no Codex or Gemini lead merged a PR).
So the experiment measures one direction only: Claude-built diffs, reviewed by Claude (same family) and by Codex and Gemini (cross family).
The other direction (a Codex- or Gemini-built diff reviewed by Claude) is untested.

### Corpus

Frozen diffs from ledger-era cos PRs (2026-11-30 on), each with the task's brief:

- Defect diffs: a PR head before the first commit that fixed a material defect, found later by a review thread, a human or chief send-back, CI, the lead itself, or a later fix PR.
  The diff is `merge-base..head` at that head.
- Clean controls: merged PR heads with no later fix found, to measure false positives on code that held up.

Ground truth (the known defects at each head, with root cause, location, severity, who found it and the fixing commit) is written from git history, GitHub threads and the ledger before any review runs.
`found_by` matters: the Codex GitHub bot reviews these PRs, so a defect it found favors a Codex reviewer.
Results are reported with and without the defects the Codex bot found.

### Reviewers

Four headless reviews per diff, each blind to later fixes and to every other review:

| Id | Family | Command |
|---|---|---|
| `claude-a` | same | `claude -p --model claude-opus-5-5 --effort high --restricted` |
| `claude-b` | same | the same command, run again: the same-family second reviewer |
| `codex` | cross | `codex exec -m gpt-6.2-astra -c model_reasoning_effort=high -s read-only` |
| `gemini` | cross | `agy -p --mode plan --model gemini-4-neon-xhigh` |

`claude-b` is the control for "a second reviewer of any kind": the question is whether a cross-family second reviewer beats a same-family second reviewer, not whether two reviews beat one.

Each reviewer gets the same prompt: the task's brief, a three-line decision log written from the ledger (the chief's and the human's decisions before the frozen head, not the lead's claims), the diff's base and head, and a fixed output schema (JSON findings with file, line, severity, claim and failure scenario).
Each runs in its own fresh copy of the repository at the head, built from `git archive` of the base and the head as two commits, so no later commit, branch or PR is reachable.
Access is the same for all four: read files and run read-only commands in that copy; no network, no `gh`, no edits, no subagents, no other path on disk.
Every transcript is grepped afterwards for the PR number, `gh`, `github.com` and the real checkout's path; a review that looked outside its copy is dropped and reported.
Limits: 25 minutes wall time per review; tokens are recorded, not capped, since the three CLIs share no token cap.

Each CLI loads its own user-level instructions (`~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`, `~/.gemini/AGENTS.md`); this is part of what a family means in practice here and is a confound.

### Adjudication

Two adjudicators of different families, Claude Opus (high) and Codex gpt-6.2-astra (high), each see one diff's findings from all four reviewers pooled, shuffled and relabelled `F1..Fn`, with the reviewer identity removed, plus the known defects and the repository at the head.
Each finding is mapped to a root cause (a known defect id or a new cluster) and graded:

- `blocker`: would break a real caller, lose data, or make the change not do what the brief asks.
- `real`: a true defect worth fixing before merge, short of blocker.
- `nit`: true but not worth a fix round.
- `wrong`: not true of the code at the head.

Where the two adjudicators disagree on grade or root cause, the lead reads the code at the head and decides, and records the disagreement count.
A new root cause graded `blocker` or `real` joins the ground truth for that diff as a discovered defect.

### Metrics

Severity weights: `blocker` 3, `real` 1, `nit` and `wrong` 0.

- Severity-weighted recall on known defects, per reviewer and per pair (`claude-a` with `claude-b`, `claude-a` with `codex`, `claude-a` with `gemini`).
- Precision: findings graded `blocker` or `real` over all findings; also the `wrong` count.
- Unique material defects: root causes graded `blocker` or `real` that one reviewer found and `claude-a` did not, compared with what `claude-b` adds over `claude-a`.
- False positives on clean controls.
- Wall time and tokens per review, and API-equivalent dollars where the CLI reports them.

## Threshold (set before results)

One extra `blocker` or `real` defect caught before merge is worth up to $20 of API-equivalent review spend and 15 minutes of lead triage.
The basis: an escaped defect costs a fix round or a fix PR (a lead session, a review, a human touch), and the human's time is the scarce part.

A task class adopts cross-family pairing when the cross-family reviewer, added to `claude-a`, clears all four bars on the diffs outside the two-diff pilot:

1. It adds at least 0.2 more unique material defects per diff than `claude-b` adds (one more real defect per five diffs).
2. Its cost per extra material defect, over `claude-b`, is at most $20 in API-equivalent spend.
3. It yields at most 3 `wrong` findings per extra material defect (the triage cost at about 5 minutes each).
4. Its wall time per review is at most 25 minutes, so it fits beside the lead's own review without delaying the PR.

A class with fewer than four diffs gets no verdict, only the counts.
If no class clears the bars, the recommendation is not to build cross-family pairing.

## Corpus

Filled from ground truth before any review runs.

## Results

Not yet run.
