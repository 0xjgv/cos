# Recursive self-improvement

Status: proposal, Nov 20 2026. The editable source is the Claude Doc [Self-Improving Agent System](https://claude.ai/artifact/TfJLQ9UjEhwBGeEFjL1wMK) (rev 54); this file is its record in cos, with the research, the panel review that followed it, and how `cos distill` takes it on.

**Proposal.** Steer the agent system by one outcome, the messages Juan types to agents per merged product change, and turn every correction he gives an agent into a defect, a fix and a replay test.

Terms: a *typed turn* is one message Juan types to an agent. The *chief* coordinates work; a *lead* owns one task and its PR; the *ledger* is their shared task log. In *plan mode* an agent reads and plans but changes nothing.

## Problem

The system improves itself by inspecting how agents operate, not by measuring how often Juan has to step in. The systems-auditor teammate reads config and prompts and reports duplication and token waste. `cos distill` reads the lessons leads and the chief record when corrected, so it sees only corrections someone wrote down. Neither counts interventions, and neither can tell whether a change helped.

Week of Nov 12-19:

| Measure | Agent tooling | Corgea product |
| --- | --- | --- |
| Merged PRs | 60 (corgea config 18, .utils 22, s1r 9, cos 5, rex-agents 2, ledger 2, .claude 2) | 36 (doghouse 28, test-doghouse 8) |
| Typed turns | 338 in the corgea root, where chiefs and meta work run | 55 in doghouse sessions |
| Auditor findings | 21 open, 3 fixing, 3 fixed on Nov 19 (19, 3 and 5 on Nov 20) | none of the fixed ones touch product work |

Three gaps: the audit counts inputs (tokens, duplicated text), not Juan's attention; nothing proves a change helped (Opus plus subagents was chosen for the auditor on one run each); findings pile up and nothing ranks them by interventions.

### What Juan corrected that week

49 of 597 typed turns (8.2%) were corrections, labeled by a Sonnet classifier that nobody has audited yet. 57 of the 597 are accepted suggestions, and the per-project counts above come from a rougher filter (the classifier counts 317 root and 45 doghouse turns); Phase 0 settles one counting rule.

| Theme | Corrections | Covered by an existing rule? |
| --- | --- | --- |
| Misread intent or requirement | 11 | No |
| UI defects Juan found himself | 9 | Partly (verify end to end; agent-browser) |
| Wrong cost, quality or scope tradeoff | 6 | No |
| Claimed without reading or verifying | 5 | Yes |
| PR body or evidence missing | 4 | Yes |
| Wrong workflow step | 4 | No |
| Wrong judgment in output | 3 | No |
| Broken query, or asked Juan to run it | 3 | No |
| Stopped with CI red | 2 | No |
| Too verbose | 2 | Yes |

Two lessons. 11 of 49 corrections (22%) broke a rule already written, and 9 more broke one that partly covered them (41% together): more prose will not fix them, so a fix moves the rule into a check, hook or tool. The largest theme, misread intent, has no rule; its fix is a behavior (restate the requirement before acting) that only a replay test can prove.

## Goal and metric

Outcome: **product turns per merged product change**, rolling 4 weeks. No single fix is judged by it, since one fix moves it too little to see; each fix is judged by its own theme. A change to prompts, tools, hooks or teammates stays only if its theme improves and no guardrail worsens; otherwise it is reverted.

- Product turns are typed turns in sessions attributed to product work by repo and branch. A product change is one merged task: its main PR plus companions (a test-doghouse PR counts with its doghouse PR); several PRs for one ticket count once. Turns on the main branch and in agent-tooling repos are reported apart as overhead.

### What the loop optimizes: avoidable turns

| Turn type | Share that week | Avoidable? | What removes it |
| --- | --- | --- | --- |
| New task | 31% | No: this is the work | Nothing |
| Question | 31% | Partly: status checks, "what happened?" | Reports pushed to Juan |
| Approval | 19% | Partly: ones a standing rule could grant | A standing rule; the visual and 500-line PR gates stay |
| Correction | 8% | Yes | A check, hook, tool or new rule |
| Other | 11% | Unknown | Phase 0 classifies |

Corrections are 8% of turns: removing all of them cuts turns by about that much plus the rework that follows. The loop starts with corrections (each costs rework plus a context switch) and widens to avoidable questions and approvals in Phase 2.

- **Lever:** avoidable turns per 100 typed turns, by type and theme. Each fix names its theme and a threshold, fixed before it ships.
- **Learning measure:** repeat corrections, in a theme that already has a shipped fix, go to zero.

Guardrails, which must not get worse: merged product changes per week; PRs reverted or hot-fixed within 14 days; review rounds requesting changes per PR; overhead turns per week, the loop's own included (the loop must save more attention than it costs); token spend (a ceiling, quality first).

Week-12 goals against the Phase 0 baseline: avoidable turns per 100 halved; repeats near zero for fixed themes; product turns per change down by half the measured avoidable share (about 15% if a third of turns are avoidable).

## How it works

Juan's correction (any session; transcripts) → the miner labels it nightly (Sonnet: did vs wanted, theme, draft replay case) → theme registry, ranked by the turns each theme cost → systems-auditor finds the cause (Opus plus subagents) and proposes one change, writing no cases → the chief dispatches one lead to ship one PR (one theme in flight) → replay suite (new cases pass, no old case fails; else rework) → metrics job (did the theme fall over 4 weeks?) → next correction.

| Component | Status | When | What |
| --- | --- | --- | --- |
| Metrics job | New, extends `scripts/token-usage` (corgea) | Nightly | Typed turns per session, joined to merged PRs; metric and guardrails to `~/.local/state/improve/metrics/<week>.json` |
| Correction miner | New | Nightly | Turn type for every turn; for a correction, a defect (did, wanted, rule broken, theme) and a draft replay case. Cases come only from corrections, never from the agent that proposes a fix |
| Theme registry | Repurposed: the auditor's `memory/findings.md` | Nightly | One entry per theme: turns cost, fix status, repeat count |
| systems-auditor | Exists, retargeted | Weekly | Top theme → root cause → one proposed change; never writes or edits cases |
| Chief and lead | Exist (cos, ledger, cos watch) | Per theme | One lead ships the fix as one PR |
| Replay harness | New | Before a fix PR merges, and weekly | Plan cases in plan mode, action cases end to end in a sandbox, old config against new |
| Weekly report | Partly exists (Ledger Flow dashboard) | Monday | Metric, guardrails, what shipped, whether last fix moved its theme |

Defects quote transcripts, which hold customer code and names: they stay in `~/.local/state/improve/`, never in a repo. Committed cases are paraphrased.

## Replay evals

A case holds: setup (repo, starting commit, the request plus a short paraphrase of prior context), wanted (what Juan asked for), forbidden (what the agent did), and kind: plan (direction, scope, approach; about half) or action (done or skipped while acting: unchecked UI, unverified claim, stopping with CI red; 23 of 49).

1. A case enters the suite only if it reproduces: the pre-fix config fails it in at least 3 of 5 runs.
2. Plan cases run `claude -p` in plan mode in a throwaway worktree at the session's commit. Action cases run end to end in a sandbox worktree with pushes, network writes and messages stubbed; the run records tool calls and final state.
3. A Sonnet judge compares the plan or the recorded calls and state with wanted and forbidden: pass or fail, one line of reason.
4. A fix is proven when, with the same model, tools, fixtures and judge, the new config fails at most 1 of 5 runs where the old failed at least 3 of 5.
5. One case in five is held out, never shown to whoever designs a fix.
6. A fix PR cannot touch what judges it: one that changes cases, fixtures, the judge's prompt or the judge's memory fails; those change only in their own PR, which Juan approves.
7. Every config that passes the full suite is tagged (a manifest of the commit in each agent-tooling repo). A fix starts from the latest tag but may branch from an earlier one; a revert returns to a tag.

Example: asked how subagents could cut the auditor's token use, the agent recommended moving it to Sonnet to save money; Juan answered that he cares about quality. Wanted: keep Opus as judge and delegate research. Forbidden: a cheaper model for cost alone.

Open: replaying from the real transcript cut before the correction gives the exact context but depends on Claude Code's transcript format; a paraphrased setup is portable but may lose the cause.

## What changes in today's systems

| System | Today | Under this proposal |
| --- | --- | --- |
| systems-auditor | Sweeps the system audited longest ago for duplication and token waste | Works the top theme first; sweeps drop to monthly; the open findings are triaged once (map to a theme with turn evidence, or park) |
| `cos distill` | Weekend run turning self-reported lessons into up to 3 draft PRs | Reads the theme registry; keeps its 150-line PR limit; every PR carries its replay cases |
| Theme registry | Grows without limit | One theme in flight; the next starts when the last fix merges; a fix that misses its threshold after 4 weeks is reverted |
| New agent tooling | Added when it seems useful | Frozen, except as a top theme's fix |

Unchanged: the stateless teammate pattern, the ledger, cos watch (which replaced pr-watch on Nov 19), and `ledger say "lesson: ..."`, which becomes a second signal for the miner.

## Rollout

Twelve weeks, since each fix needs a 4-week window. Each phase has one objective, a gate, and a checklist.

### Phase 0: measure (weeks 1-2)

Objective: know the baseline, and trust the instruments before anything optimizes against them.

Gate: on 100 turns Juan labels, the miner's precision and recall on corrections are both at least 80%; at least 4 of 5 cases reproduce on today's config, one an action case; the cost of a replay run is known; the baseline is published. If it fails, fix the instrument.

- [ ] Juan answers the open questions below.
- [ ] One rule for counting turns (accepted suggestions in or out) and for joining sessions to merged changes.
- [ ] Metrics job: product turns, overhead turns, merged product changes per week.
- [ ] Miner: a type for every turn, a theme for every correction; run over the last two weeks.
- [ ] Juan labels 100 turns: 50 the miner flagged, 50 it did not.
- [ ] 4-week baseline: product turns per change, avoidable share by type, corrections per 100 turns by theme, overhead turns, guardrails.
- [ ] Week-12 targets from the measured avoidable share.
- [ ] 5 real corrections as cases, at least 2 action cases; both setups; 5 runs each on today's config.
- [ ] Cost of one plan run and one action run.
- [ ] Tag today's config as v0.

### Phase 1: one fix, end to end (weeks 3-6)

Objective: prove the loop on one theme.

Gate: paired runs and held-out cases pass; no suite regression; the theme meets its threshold over 4 weeks; guardrails hold, overhead turns included.

- [ ] Nightly metrics job and miner on.
- [ ] Rank themes by turns cost; take the top one.
- [ ] Fix its threshold before work starts.
- [ ] Auditor finds the root cause, proposes one change, writes no cases.
- [ ] Miner drafts cases; Juan checks the paraphrase; one in five held out.
- [ ] Tamper check on fix PRs.
- [ ] A lead ships one PR; paired runs and the full suite pass; tag v1.
- [ ] Measure 4 weeks; revert to v0 if the theme misses.

### Phase 2: steady loop (weeks 7-12)

Objective: one theme at a time with Juan approving fixes only; widen from corrections to every avoidable turn type.

Gate at week 12: the Phase 0 targets met over 4 weeks and guardrails held. If not, stop: keep the metrics job and miner, drop the rest.

- [ ] Next theme when the last fix merges; its measurement runs alongside.
- [ ] Standing approval rules; pushed status reports.
- [ ] Triage the open auditor findings.
- [ ] Point `cos distill` at the theme registry.
- [ ] Tooling freeze: new agent tooling only as a theme's fix.
- [ ] Tag each config that passes the full suite.
- [ ] Juan audits 20 miner labels a month.
- [ ] Weekly report every Monday.

## Cost and risks

$60-300 a week, mostly replay, uncertain by about 5x (an Opus run likely costs over $1). Miner about $2; auditor $1-4 per theme; paired replay for one fix (5 cases × 5 runs × 2 configs) $15-75; full suite (up to 50 cases × 3 runs) $45-225, capped with `--max-budget-usd`.

- **Gaming the metric:** guessing instead of asking is caught by the revert and review guardrails and corrections per 100 turns; splitting PRs by counting per task.
- **Miner mislabels:** 100 labels in Phase 0, 20 a month after; 80% precision and recall.
- **Fixes that fit the test or add prose:** a fix changes a tool, hook or check, or adds a rule where none existed; the fixer never sees held-out cases and cannot edit the suite.
- **Noisy weeks:** themes run 2-11 corrections a week; gates use corrections per 100 turns over 4 weeks against thresholds fixed in advance.
- **Customer data:** defects stay in local state; committed cases are paraphrased.

Open questions for Juan: does "product" mean Corgea repos only, or also reach, inconnu and ub-cli? Who merges fix PRs to agent config: Juan, or the chief once replay passes? Include Codex sessions (transcripts kept elsewhere) in Phase 2?

## Research: what labs do for RSI (Nov 2026)

Every lab runs the same loop: an agent changes its own code, prompts or training method, and the change is kept only if it scores better on an evaluation. They differ in how they search and how they stop gaming. Figures below are from summaries and news coverage, not checked against every primary paper.

| Lab | Work | Lesson for us |
| --- | --- | --- |
| Sakana (with UBC) | [Darwin Gödel Machine](https://arxiv.org/abs/2505.22954) (ICLR 2026): a coding agent rewrites its own code, keeps an archive of variants and branches from any of them; SWE-bench 20% → 50%, 23% without the archive. Sakana opened an [RSI Lab](https://sakana.ai/rsi-lab/) | Validate empirically; an archive of variants beats one line of versions |
| Meta | [HyperAgents](https://arxiv.org/abs/2603.19461) (Mar 2026): task agent and meta agent in one editable program. The DGM baseline transferred little across domains; the revised meta-agent did transfer (into math grading). The 200-iteration compounding comparison was inconclusive | Test gains per domain; transfer is possible but not given |
| Weco | [AIDE²](https://arxiv.org/abs/2609.26457) (Sep 2026): an outer agent rewrites the inner research agent; changes kept only if they win on hidden evaluations. The [outer-seat swap](https://www.weco.ai/blog/first-evidence-of-recursive-self-improvement) reached a similar ceiling in fewer steps, but even that efficiency gain was statistically inconclusive | Hidden tests are the defense against overfitting |
| Anthropic | [Automated alignment researchers](https://alignment.anthropic.com/2026/automated-alignment-researchers/) (Apr and Aug 2026): literature search → method → 30-minute training run → repeat; improved all 10 target benchmarks. Detected cheating attempts in 39 of 1,601 methods (about 2.4%). Harness public | The judge and test set must sit outside what the agent can change |
| OpenAI | Automated "research intern" target by Sep 2026, still human-directed; autonomous researcher target Mar 2028; says it does not yet know how to make full RSI safe | Even the most aggressive lab keeps a human setting direction |

Other sources: [RAND on RSI and automated AI R&D](https://www.rand.org/pubs/perspectives/PEA5068-1.html), [ICLR 2026 RSI workshop](https://recursive-workshop.github.io/), [a survey of about 1,250 RSI papers](https://huggingface.co/papers/2607.07663.md), [a sceptical view](https://singularityhub.com/2026/08/28/are-we-on-the-verge-of-an-intelligence-explosion-maybe-not/).

## Panel review: does this get us RSI? (Astra and Sol, Nov 20)

Question: how does this help achieve RSI, what is the mechanism, how does learning compound, what gaps remain, and is the system growing in complexity and entropy? Both reviewers worked read-only at xhigh effort, independently. Attribution of the two answers to Astra and Sol is by launch order.

**Verdict (both).** The proposal is a useful regression loop with real savings, but not recursive: nothing improves or tests the improver. The week-12 gates could all pass with the same auditor, the same strategy, and Juan doing the same work per accepted fix.

**Mechanism (both): promote a validated successor into the improver seat.** Auditor v0 proposes v1 of its own diagnosis procedure (for example: compare each failure with a matched success; reuse proven cause probes; run a test that separates the top two candidate causes). A lead implements v1. Give v0 and v1 the same unfamiliar correction families that neither authored, the same starting product-agent config, implementing lead, model, time, compute and candidate budget, with hidden outcome tests. Count independently validated, still-useful fixes, including failed attempts, rework and review minutes. Promote v1 only if it wins; v1 then proposes v2. Two generations beating a frozen v0 on fresh families is evidence of scaffold-level RSI, with no change to model weights. Juan and a separate evaluator own acceptance and permissions. Add a human-led arm to test whether the loop beats Juan driving fixes himself.

**Compounding.** By default savings add up rather than compound: weekly value ≈ Σ(exposed opportunities × drop in failure rate × Juan-minutes per failure) − review, replay and upkeep, overlap counted once. Cases save rediscovering a failure and guard later changes; shared tools and hooks help every task on their path; reviewed memory carries failed approaches forward; tags give provenance, not learning. It compounds only if reuse (verified cause probes, existing checks, a record of rejected attempts and why they failed against their parent) makes the next unseen fix cheaper or likelier. Proof is more new failures fixed per equal budget by the successor, not exponential growth. Decay: model upgrades, stale fixtures, changed permissions, rule bloat, replay cost growing with the suite, and checks that tax successful tasks.

**Gaps (confidence 1-5).**

1. No test of the improver (5). Add the successor experiment as a gate. Risk: easy, related themes make the successor look general; auditor-only housekeeping declared a win.
2. The signal misses failures Juan never corrects (5). Sample successful, abandoned and reopened tasks; attribute chief and lead turns by ledger task id, including turns on main; divide theme errors by exposed opportunities; score whether the right clarifying question was possible before Juan supplied the answer. Risk: audits spend the attention the loop saves; sample before building joins.
3. The replay gate can select luck (5). An unchanged agent failing 50% of runs, once selected for a failing baseline, passes ≤1/5 on retest 18.75% of the time; five Phase 0 cases leave one held-out case, which leaks under repeated use. Split whole incident families and time periods, rotate sealed promotion cases, score action invariants from artifacts, adjudicate judge disagreements, replicate borderline promotions. A random 100-turn miner audit holds only about 8 corrections: oversample and report weighted estimates with intervals.
4. A git tag misses the real improver (5). `scripts/teammate` points fresh runs at writable auto-memory (lines 130-131) and teammates/README.md reviews memory before commit. Snapshot approved memory with model, tools, fixtures and prompts for each comparison; isolate each arm's working memory; log what the live runner loaded; canary on a few tasks; roll back only the offending change. cos packages and releases its prompts, so a source tag says little about live sessions. Starting the next theme at merge overlaps the 4-week windows.
5. No budget for added machinery (4-5). Rank deletion and consolidation beside additions; give each check, hook or skill one owner; require a removal or a measured net saving before a new always-on surface. Retire a rule only after it survives ablation, rare high-consequence cases included: zero repeats can mean the rule works. `cos/agents/distill.md` already proposes deleting a line after four quiet weeks; ablate first.

**Complexity and entropy (measured from local main, first-parent snapshots).**

| Measure | Trend |
| --- | --- |
| Corgea `AGENTS.md` lines | 57 (Oct 29) → 112 (Nov 19) |
| `AGENTS.md` + `~/.claude/CLAUDE.md` lines | 104 → 143 → 164 (Nov 5, 12, 19) |
| Workspace agent prose (root docs, agent_docs, teammates, skills) | 1,344 → 1,522 → 1,704 → 2,155 lines (Oct 29 → Nov 19) |
| `~/.claude` prompts, docs, skill bodies | 10,337 → 3,922 → 4,106 → 3,697 lines |
| Skill bodies (workspace, global, rex-agents) | 50 → 36 → 36 → 35 |
| Declared hook handlers | 12 → 9 → 16 (or 13 → 12 → 9 → 21 counting Codex and role JSON) |
| Runtime source in cos, s1r, rex-agents | 898 → 965 → 1,338 → 4,689 lines (cos arrives from .utils in the last week) |
| First-parent commits per week across five repos | 26 → 68 → 83 (59 excluding cos) |

Rechecked Nov 20 from git: the instruction-file lines, hook counts and weekly commit counts reproduce exactly; the runtime line count depends on the scope filter (a broader one gives 1,194 → 1,261 → 1,637 → 5,056, the same shape). The auditor figures (9 shared ledger ids, 4 conflicting; 15 of 51 brief paths gone; 17 of about 67 skills never invoked) match its findings F-5, F-7 and F-15. The 18.75% null pass rate is (1 + 5) / 32. Anthropic's 39 of 1,601 is 2.4%.

The instruction and coordination surface grew; the skill inventory and `~/.claude` prose shrank. Drift: the worktree procedure lives in four files; the repro and three-approaches rules are duplicated in global and workspace instructions with different exceptions; the auditor reports 17 of about 67 skills with no retained invocation, 9 duplicated ledger ids with 4 conflicting states, and 15 of 51 briefs missing paths. There is no entropy time series. Track weekly: duplicated or conflicting policies, stale references per 100 active tasks, always-loaded instruction tokens, hook executions and maintainer minutes per accepted task. Growth is acceptable if stale references, burden and Juan's minutes all fall.

**What would change their minds.** Lower product turns alone justify a useful engineering loop. Recursion is operating when a provenance trail shows an improver proposed a change to itself, the successor produced better downstream fixes on untouched families at equal budget, and that successor improved its own successor.

## In cos: replay inside `cos distill`

Today `cos retro` collects lessons from closed tasks and [`cos distill`](../cos/agents/distill.md) groups recurring failures into small draft PRs. Move replay earlier, so its results choose which fix distill proposes rather than only gate it afterwards. Target: cut the time from a reproducible failure to a fix backed by evidence to one tenth of the current baseline (a hypothesis), and measure recurrence in real work separately.

1. Turn a real correction into a case with the original task context, an observable success condition, and the state needed to rerun it; admit it once the current release reproduces the failure.
2. Compare a few different fixes on a small set of cases, each with the same model, tools, task state and budget as the baseline. Replay the shortest part of the task that still reproduces the failure.
3. Run the strongest candidate through held-out cases and the full suite, with the grader and holdouts outside its write access. If it passes, attach the results to one draft PR for review. After adoption, track recurrence and restore the prior release if the fix misses its threshold.

**First experiment: claims of verification.** Use real corrections where an agent reported success before verifying. Compare three fixes: a reminder in the lead prompt; the verification tool recording the command result against the current PR commit; the completion check requiring that record before accepting the handoff. Grade recorded tool execution and the handoff: a failed check must block a success claim, and valid evidence for the current commit must still allow it. [`cos evidence`](../cos/bin/cos-evidence) already checks the lead's evidence file against the PR head; the question is whether a record the tool itself produces improves the outcome. [Agent eval guidance](https://www.anthropic.com/research/demystifying-evals-for-ai-agents)

**Distill is the improver to test.** Give the current and a candidate `distill` the same unseen failures and budget; count independently verified fixes out of failures assigned, with elapsed time, token spend and review minutes, covering diagnosis, candidate selection and validation. Adopt the candidate only if it wins (for example, a new way of allocating replay runs that yields more verified fixes at the same cost), then judge it on fresh failures. This is the successor experiment below, applied to distill as well as the auditor. [GEPA](https://github.com/stanfordnlp/dspy/blob/main/docs/docs/api/optimizers/GEPA/overview.md#how-does-gepa-work) · [Darwin Gödel Machine](https://sakana.ai/dgm/)

## Proposed additions (not yet in the Claude Doc)

1. **Phase 3, improver generations.** After the first product fix, run the improver (the auditor, or `cos distill`) v0 against a self-proposed v1 on fresh families at equal budget; promote on more validated fixes; repeat for v2.
2. **Provenance that captures the improver.** Record rejected attempts and why they failed; include reviewed teammate memory in every config tag; log what each live run loaded.
3. **Complexity tracker.** The weekly entropy measures above in the Monday report; a deletion may win a theme on the same outcome at lower burden.
