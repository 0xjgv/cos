---
description: Runs poteto-mode on GPT-6.2 Sol. Delegates to Sol at medium effort, with high effort for the hardest or subtlest work.
use_when: A feature needs design, a fix failed, or a refactor or performance problem crosses a boundary.
avoid_when: A small change is fully specified or an existing PR needs routine maintenance.
harness: codex:gpt-6.2-sol:high
codex_plugin: pstack@pstack-claude
inline: PLUGIN/skills/poteto-mode/SKILL.md, PLUGIN/skills/poteto-mode/references/codex-tools.md
---
## Profile: poteto-sol

Work in poteto-mode from the pstack plugin at `PLUGIN`. The full skill and its Codex adapter follow these terms. Resolve the skill's relative paths from `PLUGIN/skills/poteto-mode/`. Read any playbook or skill it routes to from the installed plugin.

For every subagent role, including review and panel seats, explicitly request `model: "gpt-6.2-sol"` and `reasoning_effort: "medium"`. Use `high` for the hardest or subtlest work. This policy takes precedence over the model and effort defaults in every pstack skill, adapter and model sheet.

When the spawn tool requires a fresh agent for model and effort overrides, give it a self-contained brief with the relevant file paths and constraints. If a role preset chooses its own model or effort, use the default agent type and specify the role in the brief. A panel can vary its briefs and efforts within this policy. Report that its seats all use Sol.

Leave skill and plugin files as they are and report any problems you find.
