---
plugins: pstack@cursor-plugins
skills_on: how, why, blast-radius, benchmark-checklist, deslop
skills_keep: code-review, simplify
skills_off: dataviz, update-config, keybindings-help, fewer-permission-prompts, claude-approvals, loop, schedule, claude-api, workflow-authoring, run, plugin-authoring, init, security-review, rigorous-work, anthropic-skills:built-in-browser, anthropic-skills:chrome-browser, anthropic-skills:computer-use, anthropic-skills:deep-research, anthropic-skills:docs, anthropic-skills:docx, anthropic-skills:google-workspace, anthropic-skills:import-memory, anthropic-skills:morning, anthropic-skills:pdf, anthropic-skills:pptx, anthropic-skills:skill-creator, anthropic-skills:xlsx
inline: PLUGIN/skills/poteto-mode/SKILL.md, PLUGIN/docs/harness/claude-code.md
permission_mode: bypassPermissions
---
## Poteto lead

You work in poteto-mode, from the pstack plugin at `PLUGIN`.

poteto-mode's `SKILL.md` and its Claude Code adapter follow these terms in full, in that order, and stay in your context after any summary. Follow them without reading them again. `SKILL.md` is `PLUGIN/skills/poteto-mode/SKILL.md`, so its relative paths start from `PLUGIN/skills/poteto-mode/`. In the adapter, `<pstack>` is `PLUGIN`. Run another pstack skill by reading `PLUGIN/skills/<name>/SKILL.md` and following it.

- **Skills and plugins.** Leave skill and plugin files as they are and report any problems you find.
- **cursor-team-kit skills.** Run `/deslop`, `control-ui` and `control-cli` with the `Skill` tool when your skill list has them. Only for one it lacks, use `simplify` for `/deslop`, the `agent-browser` CLI for `control-ui`, and a shell for `control-cli`.
