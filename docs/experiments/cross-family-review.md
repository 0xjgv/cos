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
`found_by_family` matters: a known defect was first spotted by some model (the Codex GitHub bot, a lead's Claude `/code-review`, a dx panel of two Codex reviewers and one Claude reviewer), and a defect that one family already found favors a reviewer of that family.
So recall is also reported per stratum: defects first found by Claude, by Codex, and by neither (live operation, the human, tests).
Four known defects depend on facts outside the repository (how a given Claude Code or agy version behaves, what zsh reads at start); they are tagged `outside` and recall is reported with and without them.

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

Where the two adjudicators disagree on grade or root cause, the lead reads the code at the head and decides, and records the disagreement count (replaced after the pilot; see the amendment below).
A new root cause graded `blocker` or `real` joins the ground truth for that diff as a discovered defect.

### Amendment after the pilot, before the held-out run

The pilot's two adjudicators disagreed on whether a finding is material on 27 of 69 findings, and each leaned toward its own family's findings: the Codex adjudicator passed three Codex findings that the Claude adjudicator called wrong, and the reverse held for three Claude findings.
Resolving some 200 such ties by hand would have let a Claude lead decide them.
So, approved by the human on 2026-12-02 before any held-out review ran, a third adjudicator, Gemini (`gemini-4-neon-xhigh`), grades every diff with the same prompt.
A finding is material when two of the three adjudicators grade it `blocker` or `real`; it matches a known defect when two of three map it there; its severity is the median grade.
New root causes are clustered by one adjudicator per diff, rotating among the three families.
The lead spot-checks 20 random final grades against the code and reports the agreement.

### Second amendment: Gemini quota, before any held-out result was read

The Gemini subscription's five-hour quota ran out during the held-out run (agy: "Individual quota reached"), with 31% of the weekly quota left; finishing the design as written needed about 32 more Gemini runs.
Approved by the human through the chief on 2026-12-02:

- The Gemini reviewer stays pilot-only (d03, d12), with no verdict; four held-out Gemini reviews were cut off by the quota and are dropped.
  The held-out comparison is Claude against Codex only.
- Gemini breaks ties only: it grades the held-out findings on which the Claude and Codex adjudicators disagree on materiality or on the known defect, with the same prompt.
  Under a 2-of-3 majority the third vote decides only those findings, so the verdict rule is unchanged.
  Where the first two agree, the severity is the lower of their two grades.
- New root causes are clustered by the Claude or the Codex adjudicator, alternating by diff.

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
The pilot diffs are d03 and d12, chosen before any review for their median size; they count in the raw tables but not toward the four bars.
If no class clears the bars, the recommendation is not to build cross-family pairing.

## Corpus

19 frozen diffs from cos PRs #151-#189: 14 with 48 known defects (3 blockers), and 5 clean controls.
Every builder was a Claude lead.
Known defects by the family that first spotted them: Claude 24, Codex 17 (10 by the Codex GitHub bot, 7 by dx's Codex reviewers), neither 7 (live operation 4, the human 1, tests 1, mixed 1).
By class: feature 13 diffs, bug-fix 5, test 1; no refactor or prompt-only diff qualified.
Each head's brief was last written before the head's commit, so no brief carries a later fix.
`cross-family-review.corpus.json` beside this file holds every known defect with its root cause, location, finder and fixing commit.

| Id | PR | Class | Head | Lines +/- | Known defects | Blocker | Found by family | Outside-facts |
|---|---|---|---|---|---|---|---|---|
| d01 | #185 | bug-fix | `cbbdabd` | +638/-182 | 5 | 0 | claude | 0 |
| d02 | #189 | feature | `1bf7ded` | +433/-103 | 5 | 1 | claude, codex, human | 0 |
| d03 | #187 | feature | `261cbbd` | +296/-12 | 4 | 0 | claude, codex | 0 |
| d04 | #167 | feature | `cf1392c` | +897/-10 | 5 | 0 | codex, operation | 2 |
| d05 | #171 | bug-fix | `711ded9` | +247/-32 | 2 | 0 | codex | 0 |
| d06 | #180 | feature | `63a28ae` | +827/-123 | 3 | 1 | claude, codex | 1 |
| d07 | #170 | feature | `5280935` | +929/-74 | 3 | 0 | claude, codex, tests | 1 |
| d08 | #158 | feature | `7b848b5` | +278/-17 | 3 | 0 | claude, codex | 0 |
| d09 | #176 | bug-fix | `a03ba2e` | +86/-9 | 1 | 0 | claude | 0 |
| d10 | #157 | feature | `ec0fd0c` | +418/-22 | 5 | 1 | codex | 0 |
| d11 | #161 | feature | `bddddc7` | +78/-11 | 3 | 0 | codex, mixed | 0 |
| d12 | #183 | feature | `581b3a2` | +680/-49 | 3 | 0 | claude | 0 |
| d13 | #188 | feature | `6fd8d0b` | +834/-61 | 5 | 0 | claude | 0 |
| d14 | #154 | bug-fix | `4d8d64d` | +34/-4 | 1 | 0 | claude | 0 |
| c01 | #182 | feature | `1c8d0d0` | +337/-10 | 0 | 0 | - | 0 |
| c02 | #178 | feature | `37015f7` | +177/-17 | 0 | 0 | - | 0 |
| c03 | #184 | bug-fix | `b17701e` | +139/-20 | 0 | 0 | - | 0 |
| c04 | #177 | test | `11023d7` | +117/-10 | 0 | 0 | - | 0 |
| c05 | #151 | feature | `0298723` | +54/-7 | 0 | 0 | - | 0 |

Candidates were rejected for size (over about 1500 lines), no brief, no clean single head, or a fix already in the first commit.

## Results

Not yet run.
