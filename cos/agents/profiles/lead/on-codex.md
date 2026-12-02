---
use_when: Only when the human asks for a build on another model family; the default builder is claude:opus:medium. Never by default: no Codex lead has run on a real ledger, and a stopped pilot (docs/experiments/harness-pilot.md) measured one Codex build, not quality.
gaps: cos evidence reports its brief check unverified (run the brief check yourself); cos revive --auto skips the lead (revive it by hand: cos revive, or cos start --recover once its conversation is lost); the lead runs on the account in cos start's CODEX_HOME (export CODEX_HOME for the personal account before cos start)
codex_plugin: pstack@pstack-claude
inline: PLUGIN/skills/poteto-mode/SKILL.md, PLUGIN/skills/poteto-mode/references/codex-tools.md
---

Work in poteto-mode from the pstack plugin at `PLUGIN`. The full skill and its Codex adapter follow these terms. Resolve the skill's relative paths from `PLUGIN/skills/poteto-mode/`. Read any playbook or skill it routes to from the installed plugin.

For every subagent role, including review and panel seats, explicitly request your own model, the one your harness runs, and `reasoning_effort: "medium"`. Use `high` for the hardest or subtlest work. This policy takes precedence over the model and effort defaults in every pstack skill, adapter and model sheet.

When the spawn tool requires a fresh agent for model and effort overrides, give it a self-contained brief with the relevant file paths and constraints. If a role preset chooses its own model or effort, use the default agent type and specify the role in the brief. A panel can vary its briefs and efforts within this policy. Report that its seats all use that model.

Leave skill and plugin files as they are and report any problems you find.
