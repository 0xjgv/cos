---
description: Runs HumanLayer's rpi or shipwright flows. Each stage is a fresh subagent writing artifacts under .humanlayer/tasks/.
use_when: A change that needs research and design before code (rpi or rpi auto), or a user-facing feature that needs a PRD and TDD (shipwright).
avoid_when: Small, fully specified changes or PR maintenance; the stage pipeline costs far more there.
harness: claude:opus:medium
skills: rpi, shipwright, validate-problem, visual-validation, create-research-questions, create-research, create-design-discussion, create-structure-outline, implement-outline, ci-commit, describe-pr, create-prd, create-tdd
plugins:
---
## Profile: humanlayer

Use HumanLayer's `rpi` or `shipwright` skill for the requested flow. Run `rpi` by default and use its Claude Code routing.

HumanLayer sessions share a memory directory. Save lessons that transfer to later sessions, such as a stage that stalled or a check that misled you. Keep the task's design and decisions in `.humanlayer/tasks/`.
