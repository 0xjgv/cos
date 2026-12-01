`cos audit <task | transcript.jsonl> <skill>...` reports which of the named skills a lead ran,
from its Claude Code transcripts on this machine,
subagents included: per skill each signal seen and its `file:line` (a `Skill` call, a read of its `SKILL.md`, or an `Agent` call to the agent it spawns, `comment-sicko` for `no-comments`),
else `none`,
and exits 1 when a named skill has none,
so a parent can check a lead without trusting its report.
