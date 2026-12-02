# Cross-family review: does a second model family find defects a same-family reviewer misses?

Status: method and threshold fixed on 2026-12-02, before any reviewer ran.
Results are added below the line "Results" only after the runs; nothing above that line changes after the first review starts, except the corpus table, which is filled from ground truth written before any review, and the two dated, approved amendments.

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

Run on 2026-12-02 over all 19 diffs: 447 findings, every one graded by the Claude and the Codex adjudicators; 31 are set aside as unverifiable (below), leaving 416 in every reviewer count.
`cross-family-review.findings.jsonl` beside this file holds every finding with its reviewer, each adjudicator's grade, root and evidence, and the final grade; `cross-family-review.metrics.json` holds the per-diff counts the tables below sum.
API-equivalent spend was $141.60 at list prices (reviews $80.79, adjudication $60.82), under the approved $190; $51.60 of it is Gemini, including runs the quota cut off.

### What did not run as designed

- The Gemini reviewer ran on the pilot only (d03, d12): four held-out Gemini reviews were cut off by the quota after 11-12 minutes and dropped, six more and Gemini's full adjudications of d01-d11 were refused within seconds.
  So the held-out comparison has one cross-family reviewer, Codex, and the experiment cannot separate "a different family" from "Codex in particular" (see Limits).
- The Gemini quota ran out again during the tie-breaks.
  Gemini broke the ties on 11 of the 17 held-out diffs (d01, d02, d04-d11, d14: 110 disputed findings).
  On d13 and the clean controls c01-c05 (70 findings split on materiality) it did not run, and the scorer's two-vote rule applies (written before any tie-break ran): with two votes, a finding takes the lower of the two grades, and it matches a known defect only when both adjudicators map it there.
  On a disputed finding the median of three votes lies between the first two, whatever the third, so every result is also shown under two bounds that need no Gemini vote: `strict` (material only if both the Claude and the Codex adjudicator say so) and `lenient` (material if either does).
  No verdict changes between the bounds.
  The chief approved this fallback on 2026-12-02, after the quota ran out and before the results were written.
- The ledger records the second amendment's approval from the chief, not a separate human decision.
- The Corpus section counts the one `mixed` defect inside "neither 7"; both families flagged it, so the tables below give it its own column and "neither" holds 6.
- d09's Gemini tie-break ended its JSON with a trailing comma (`}, ]`); the scorer drops trailing commas and parses it, the only repaired output.
- The leak audit was narrower than the method says: it searched the tool-call inputs only (not whole transcripts, where the repository's own text matches) for `gh pr`, `gh api`, `gh issue`, `github.com`, `curl`, `git fetch` and the real checkout's path.
  A later search of the same inputs for the corpus's PR numbers (#151-#189) found only reviewers' probes with a fake `o/r/pull/184` URL, on d02.
  Every hit is benign: the reviewers' own probes of the repository's merge-command parsing (`claim.py`) with fake `github.com/o/r` URLs, or a `grep` for `gh pr create` in the repository's prompts.
  No review was dropped for it.
- 31 findings (claude-a 10, claude-b 11, codex 10) claim that artifacts the lead keeps out of git are missing: `.cos/evidence.json`, `.cos/` state tables, saved scratch scripts and their outputs.
  A `git archive` checkout cannot show those either way, so the claims are unverifiable, and they are left out of every count; the adjudicators had graded 14 of them material under the strict bound, 9 as `blocker`.
  Three of them (d14) also rest on d14's brief, which is its task's brief for a Restate audit, while the frozen PR is a claim-hook fix the lead shipped from the same task.
  Of the five diffs with strictly material ones, d04, d05, d07 and d14 had one from each reviewer and d09 one from each Claude run, so the r3 and strict unique counts did not move (lenient lost one or two) and no verdict changed.
  The list is `UNVERIFIABLE` in the scorer and `"grade": "unverifiable"` in the findings file (PR #198 review).
- No review hit the 25-minute limit; the longest was Gemini's at 19 minutes, the longest Codex review 946 s.

### Held-out defect diffs

12 diffs, 47 severity-weighted known defects (43 without the four `outside` ones).
Grades are the 2-of-3 majority (`r3`); known-defect recall is identical under both bounds.

| Reviewer | Findings | Material (strict-lenient) | Nit | Wrong | Precision (strict-lenient) | Recall | Recall excl. outside | USD | Wall median s |
|---|---|---|---|---|---|---|---|---|---|
| claude-a | 61 | 43 (35-52) | 14 | 4 | 0.70 (0.57-0.85) | 19/47 | 19/43 | 11.33 | 174 |
| claude-b | 62 | 43 (36-54) | 14 | 5 | 0.69 (0.58-0.87) | 19/47 | 19/43 | 11.32 | 151 |
| codex | 146 | 100 (58-141) | 42 | 4 | 0.68 (0.40-0.97) | 28/47 | 28/43 | 19.49 | 528 |

Codex found more known defects alone (28 against 19 severity-weighted; 24 against 17 defects) and wrote more than twice the findings, at about the same precision under the majority.
The bounds differ most on Codex: on the 17 held-out diffs the Codex adjudicator graded 190 of 196 Codex findings material, the Claude adjudicator 67 (see Adjudicator lean).

### Recall by who first found each defect

The corpus holds only defects someone found, and the finder was often a Codex reviewer (the GitHub bot or dx's Codex panel), so a Codex reviewer may re-find what a Codex reviewer found before.
Recall is therefore split by the family that first found each known defect, and defects found by neither family (live operation, the human, tests) are counted apart.

| Pair | All | Excl. outside | First found by Claude (20) | First found by Codex (20) | Found by neither family (6) | Mixed (1, d11-k3: flagged by dx's Claude reviewer and both its Codex reviewers) |
|---|---|---|---|---|---|---|
| claude-a alone | 19/47 | 19/43 | 6/20 | 10/20 | 2/6 | 1/1 |
| claude-b alone | 19/47 | 19/43 | 5/20 | 12/20 | 2/6 | 0/1 |
| codex alone | 28/47 | 28/43 | 6/20 | 19/20 | 2/6 | 1/1 |
| claude-a + claude-b | 24/47 | 24/43 | 8/20 | 13/20 | 2/6 | 1/1 |
| claude-a + codex | 30/47 | 30/43 | 8/20 | 19/20 | 2/6 | 1/1 |

The whole known-defect gain of the cross-family pair is in the Codex-found stratum: 19 of 20 against 13.
On defects Claude first found, Codex adds as much as a second Claude run (8 of 20 either way), and on defects found by neither family no reviewer adds anything (2 of 6, the same two defects for all three).
Claude reviewers do not re-find Claude-found defects better than Codex does (6, 5 and 6 of 20), which is consistent with a one-way bias toward Codex; at that low recall it says little, and the data cannot exclude Codex simply being better on the Codex-found stratum.

14 known defects (16 weighted, one blocker) were found by no reviewer in this experiment: d01-k3, d01-k5, d02-k1 (blocker), d02-k3, d04-k3, d04-k4, d04-k5, d06-k3, d07-k1, d07-k3, d09-k1, d10-k5, d13-k1, d13-k5.
Four are the `outside` defects; the other ten could be seen in the diff.
Nine of the 14 were first found by Claude (a lead's own review, the chief, another lead's probe), three by live operation, one by tests, one by Codex.

This is the main threat to validity: the known-defect result cannot tell "Codex finds more" from "Codex re-finds what Codex found", and defects nobody found are absent from the corpus.
The evidence free of that selection is the new root causes below, graded material by the adjudicators rather than taken from history, and never checked against later history.

### Clean controls

5 diffs that held up after merge.

| Reviewer | Findings | Material (strict-lenient) | Nit | Wrong | USD | Wall median s |
|---|---|---|---|---|---|---|
| claude-a | 16 | 5 (5-14) | 8 | 3 | 4.20 | 164 |
| claude-b | 16 | 8 (8-14) | 6 | 2 | 3.86 | 156 |
| codex | 50 | 9 (9-49) | 39 | 2 | 6.65 | 787 |

Codex wrote three times the findings on code that held up, 39 of them nits; few were `wrong`.
The material findings on clean controls are unverified latent defects or adjudicator leniency; nothing in the history confirms them.

### Pilot (d03, d12): all four reviewers, no verdict

| Reviewer | Findings | Material | Wrong | Precision | Recall | USD | Wall median s |
|---|---|---|---|---|---|---|---|
| claude-a | 12 | 7 | 2 | 0.58 | 3/7 | 1.70 | 168 |
| claude-b | 10 | 5 | 1 | 0.50 | 3/7 | 2.04 | 201 |
| codex | 28 | 17 | 2 | 0.61 | 6/7 | 3.40 | 418 |
| gemini | 15 | 13 | 0 | 0.87 | 5/7 | 6.91 | 1121 |

Gemini had the best precision and no `wrong` finding on two diffs, at twice Codex's cost and nearly three times its wall time.
Two diffs are too few for a verdict.

### Bars (held-out, 17 diffs)

Unique material root causes over `claude-a`, known and new, under the majority and both bounds.
Bar 3 counts `wrong` under the majority grade in every column.

| Class | Diffs | Grading | claude-b unique | codex unique | Bar 1: extra per diff (>= 0.2) | Bar 2: USD per extra (<= 20) | Bar 3: wrong per extra (<= 3) | Bar 4: median wall s (<= 1500) | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| all | 17 | r3 | 23 | 73 | 2.94 | 0.22 | 0.12 | 670 | pass |
| all | 17 | strict | 18 | 35 | 1.00 | 0.64 | 0.35 | 670 | pass |
| all | 17 | lenient | 34 | 148 | 6.71 | 0.10 | 0.05 | 670 | pass |
| bug-fix | 5 | r3 | 8 | 22 | 2.80 | 0.16 | 0.00 | 540 | pass |
| bug-fix | 5 | strict | 5 | 11 | 1.20 | 0.38 | 0.00 | 540 | pass |
| bug-fix | 5 | lenient | 10 | 35 | 5.00 | 0.09 | 0.00 | 540 | pass |
| feature | 11 | r3 | 14 | 50 | 3.27 | 0.22 | 0.14 | 671 | pass |
| feature | 11 | strict | 12 | 23 | 1.00 | 0.73 | 0.45 | 671 | pass |
| feature | 11 | lenient | 22 | 106 | 7.64 | 0.10 | 0.06 | 671 | pass |
| test | 1 | r3 | 1 | 1 | 0.00 | - | - | 917 | no verdict |

Codex clears every bar for bug-fix and feature under all three gradings.
The strict column counts a Codex root cause only when the Claude adjudicator, which graded Codex findings material least often, also did; Codex still adds one more material root cause per diff than a second Claude run, five times bar 1.
Other gradings, computed after the fact, also pass bar 1: new root causes only, strict (all 0.76 per diff, bug-fix 0.80, feature 0.82); the Claude adjudicator alone (all 0.88, bug-fix 0.80, feature 1.00).
Bar 1 is driven partly by volume: Codex writes twice the findings, and more findings reach more root causes.
Bar 2 is far from binding: Codex costs $0.64 more per diff than a Claude review at list price.
Bars 2 and 3 do not price nits: Codex writes 3.5 nits per held-out defect diff (a Claude review 1.2) and 8 per clean control (Claude 1-2).
Priced like a `wrong` finding, nits would sink feature on bar 3: strict (nit + wrong) per extra defect is 5.82 for feature (4.09 net of `claude-b`'s own) and 2.50 for bug-fix (1.50 net).

### Tokens and time

| Reviewer | Runs | Input tokens (cached) | Output tokens | Wall median s | Wall total s |
|---|---|---|---|---|---|
| claude-a | 19 | 17.0M (16.0M cache read) | 284K | 164 | 3206 |
| claude-b | 19 | 17.1M (16.1M cache read) | 287K | 156 | 3095 |
| codex | 19 | 24.7M (22.8M cached) | 130K (56K reasoning) | 540 | 11549 |
| gemini | 2 | 14.8M (14.1M cache read) | 192K (+172K thinking) | 1121 | 2241 |

Adjudication: Claude 19 runs, $10.14, median 96 s; Codex 19 runs, $15.87, median 226 s; Gemini 2 full pilot runs and 11 tie-breaks, $29.21, median 13 minutes, plus $5.60 for three tie-breaks the quota cut off (c01, c02, d13).

### Adjudicator lean

The pilot's own-family lean holds for both adjudicators, by similar margins: the Claude adjudicator graded its own family's findings material 0.25 more often than Codex's, the Codex adjudicator 0.20 more often for its own.
On the 203 Claude or Codex findings where the Claude and the Codex adjudicators split on materiality (207 with four of Gemini's pilot findings), the Codex adjudicator said material on 189: all 142 splits on Codex findings and 47 of 61 on Claude findings.
So the Codex adjudicator calls findings material more often across the board, most of all its own family's; the Claude adjudicator less often, least of all on Codex's.
Gemini, on the splits it voted on, called material 46 of 91 Codex findings (an even split, so the data cannot say which adjudicator is miscalibrated) and 15 of 42 Claude findings, backing the Claude adjudicator's material calls on Claude findings 3 times in 12.
Because the Claude adjudicator leans against Codex, the strict bound is conservative for Codex.

| Adjudicator | Graded material: Claude findings | Codex findings | Gemini findings (pilot) | Agrees with the final grade on materiality |
|---|---|---|---|---|
| Claude | 120/198 = 0.61 | 84/234 = 0.36 | 10/15 = 0.67 | 345/416 = 0.83 |
| Codex | 153/198 = 0.77 | 226/234 = 0.97 | 14/15 = 0.93 | 289/416 = 0.69 |
| Gemini (pilot: all findings) | 12/24 = 0.50 | 17/30 = 0.57 | 14/15 = 0.93 | - |

The material shares and split counts cover all 447 graded findings, the unverifiable ones included, since they measure the adjudicators; the agreement column covers the 416 counted.
In the pilot, where all three graded every finding, each of Codex and Gemini graded its own family's findings highest; Claude graded Gemini's highest, then its own, then Codex's.
The Claude adjudicator's higher agreement with the final grade partly reflects the fallback: on the 67 counted split findings with no Gemini vote, the final grade is the lower one, usually Claude's.

Two-adjudicator result beside the 2-of-3 one: known-defect recall does not move, precision and unique root causes move within the strict-lenient bounds above, and the verdict is the same under all three.

### Spot check

20 final grades drawn at random (seed 20261202; 6 from the pilot) were graded again, blind to reviewer and to every vote, by a fresh Claude subagent of the lead reading the code at each head, and run where it could (the d06 merge-guard regex).

- One sampled finding (c04 F16) is now unverifiable; the spot check had called it `wrong` for that reason. The rest are over the other 19.
- Known-defect mapping: 19 of 19 agree (5 map to a known defect, 14 to none).
- Material or not: 15 of 19 agree (0.79); exact grade: 12 of 19.
- Three of the four material disagreements are Codex findings that the Claude adjudicator called `nit`, the Codex adjudicator `blocker`, and Gemini's tie-break `real` (d01, d04, d05); the spot check called all three `nit`, with the Claude adjudicator.
  The fourth is a `claude-b` finding both adjudicators called `blocker` and the spot check `nit` (d05).

The sample held 7 Codex findings: the majority called 3 material, the spot check none.
The spot check is itself a Claude reading, so it cannot settle the lean; it does say the majority grade may overstate Codex's material count, which is why the recommendation rests on the strict bound.
It sampled none of the 67 held-out Codex findings material under the strict bound, so it says nothing about them.
`cross-family-review.spotcheck.json` beside this file holds each sampled finding's final grade, votes and the spot check's grade and evidence.

### Limits

- One direction only: Claude-built diffs; a Codex- or Gemini-built diff reviewed by Claude is untested.
- One cross-family reviewer on held-out diffs: whether the gain comes from a different family or from Codex's own habits (more findings, a different prompt reading, `~/.codex/AGENTS.md`) is unanswered, and so is whether Gemini as a held-out reviewer clears the bars or adds anything beyond Codex.
- Corpus selection, above: known defects lean toward what Codex already finds.
- 17 held-out diffs: two classes with a verdict-sized sample (bug-fix 5, feature 11), one test diff, no refactor or prompt-only diff.
- One run per reviewer per diff: `claude-a` against `claude-b` shows Claude's run-to-run variance, Codex's is unknown.
- The baseline is a headless `claude -p` review with a fixed prompt, not the lead's in-session review the recommendation adds Codex beside.
- Bar 3 does not price nits; priced like `wrong` findings they would fail feature (above).
- Adjudicators are models, and new root causes were never checked against later history; the lead's spot check is a Claude subagent's reading and covered none of the strictly material Codex findings.

## Recommendation

- **bug-fix (5 held-out diffs): add a Codex review.**
  Run `codex exec -s read-only` (high effort) beside the lead's Claude review before the PR opens; it clears all four bars under every grading, by six times bar 1 when both adjudicators must agree, and stays under bar 3 even with nits priced in.
- **feature (11): add a Codex review, with its nits filtered.**
  It clears all four pre-set bars under every grading, by five times bar 1 when both adjudicators must agree; but with nits priced like `wrong` findings it fails bar 3, so pass the lead only Codex findings of major severity or above, and measure that filter before relying on it.
- For both, expect about 2.5 times a Claude review's findings, 41% of them nits (78% on clean code), and about 11 minutes of wall time (median 670 s, at most 16 minutes).
  The evidence rests on new root causes both adjudicators graded material, at 0.76 more per diff than a second Claude run, not on known defects, where the gain is confined to the Codex-found stratum.
  This tests Codex, not cross-family review in general.
- **test (1 diff), refactor and prompt-only (none): no verdict.**
- **Gemini: no verdict**; a held-out Gemini run needs a weekly quota of its own, about 2 Gemini runs per diff.
