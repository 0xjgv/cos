A Claude lead and its subagents start with only the context their work uses: `cos start` turns off every skill but how,
why,
blast-radius,
benchmark-checklist,
deslop,
code-review,
simplify and those `--requires` names,
turns off the claude.ai connectors (`disableClaudeAiConnectors`) and disallows `ListAgents`.
On a haiku probe of this repo a lead's first call dropped from 55,016 to 45,364 tokens and a subagent's from 34,794 to 26,102.
