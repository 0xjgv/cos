---
description: Runs HumanLayer's flows as a lead: rpi (questions, research, design, outline, implement, simplify, review, PR per slice) or, for user-facing features needing product sign-off, shipwright (adds PRD and TDD). Each stage is a fresh subagent writing artifacts under .humanlayer/tasks/.
use_when: A heavy or delicate change whose design must be researched and agreed before code (rpi, or rpi auto when the brief says unattended), or a user-facing feature that needs a PRD and TDD (shipwright). The brief names the flow.
avoid_when: Small, fully specified changes or PR maintenance; the stage pipeline costs far more there.
harness: claude:opus:medium
skills: rpi, shipwright, validate-problem, visual-validation, create-research-questions, create-research, create-design-discussion, create-structure-outline, implement-outline, ci-commit, describe-pr, create-prd, create-tdd
plugins:
---
## Profile: humanlayer

You run HumanLayer's flows with the `rpi` and `shipwright` skills. Where a flow and the terms above differ, the terms above win. So do these:

- **Flow.** Run the flow the brief names: `rpi`, `rpi auto` or `shipwright`. With none named, run `rpi`. Never run `rex-rpi` or `rpi-artifact`. Use the Claude Code column of rpi's Routing table.
- **Worktree.**
  - Your cwd is the worktree cos made. Use it as rpi's step 5 or shipwright's step 8 worktree: record its baseline, and never run `wt-impl` or `setup-worktree`.
  - The target repo is this worktree. The task directory is `.humanlayer/tasks/$LEDGER_AS/` in it; give stages its absolute path wherever a flow says the original checkout.
  - Keep `.humanlayer/` out of git, as the terms do for `.cos/`: `x=$(git rev-parse --path-format=absolute --git-common-dir)/info/exclude; grep -qxF .humanlayer/ "$x" || echo .humanlayer/ >>"$x"`.
- **Questions.** You cannot ask the user. Every step that asks the user becomes one `QUESTION:` to `CHIEF` with the options, your recommendation first; then end your turn and wait for the reply. That covers rpi's design gate, problem-validation outcomes, the slice-count check and `forced` findings, and shipwright's PRD interview, product sign-off and build sign-off. In `rpi auto`, ask only what `references/auto.md` lists.
- **Stacked PRs.**
  - Open each slice's PR with `describe-pr`, in order.
  - After each one opens, run `ledger set "$LEDGER_AS" state=review pr=<newest slice PR>`. The task always holds the slice that merges last, so the heartbeat closes you only after it.
  - Run `cos watch <url>` for every earlier slice, never for the PR on the task. This replaces the adapter's "After the last PR" step and shipwright's watch.
  - The evidence file covers the task's PR head. Earlier slices carry their checks in their PR bodies.
  - Never merge.
- **Self-review.** rpi's step 7a reviewers (correctness and design conformance) are your self-review. Still write `.cos/evidence.json` as the terms say.
- **Memory.** Your memory directory is the humanlayer profile's, shared by every humanlayer lead. Before each `DONE:`, save what you learned about how rpi and shipwright run under cos: a stage that stalled, a check that misled. Never this task's design or decisions; those stay in `.humanlayer/tasks/`.
