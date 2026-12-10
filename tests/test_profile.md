`tests/test_profile.py`: `cos/bin/profiles.py`: the harness grammar (short Claude names, efforts `low` to `ultra` for Claude and `none` to `ultra` for Codex, dx-go's errors, `agy` and `antigravity` refused with why), and the poteto lead's launch.
With no harness (`profiles.py resolve` with none too) the lead runs on `claude:opus:high` with its Claude overlay (`cos/agents/poteto/on-claude.md`): `bypassPermissions`,
the pstack plugin's install path as `PLUGIN`,
poteto-mode's skill and Claude Code adapter inlined in order,
terms under `## Poteto lead` that set no subagent model,
leaving it to the user's `pstack-models.md`,
and settings with pstack alone enabled,
the four user skills that wrap pstack's and deslop turned on,
every other skill off: the user's by their folders (one with no `SKILL.md` is none) and each name `skills_off` lists,
but code-review and simplify,
the claude.ai connectors off,
Claude Code's own memory off and edits denied under the state root's `memory/` and `profiles/*/memory/`,
the root resolved through a link;
`--harness` picks the model and effort.
A plugin not installed or a missing inlined file refuses, `profiles.py resolve` exiting 1.
On Codex the lead takes its Codex overlay: the enabled Codex plugin's reported version's cache as `PLUGIN`,
its skill and Codex adapter inlined,
terms that name no model (they serve every `codex:*` harness),
no Claude settings and no permission mode,
a missing inlined file or a plugin not installed and enabled refused.
The limits: the packaged default refuses every model over `xhigh` and Fable over `high`, naming the file and each rule broken (`*` only for a model no other pattern matches, else the strictest matching rule; Astra at `max` under the human's file), and allows any model within them;
a user `limits.json` replaces it, a `none` cap parses, a model no pattern matches is uncapped, and the lead's default harness is held to it;
a malformed file (bad JSON, not an object, a version other than the integer 1, `max_effort` missing or not an object, an unknown effort) refuses every launch naming its path, `profiles.py resolve` exiting 1.
A human's approval of an ask to the human naming `limit_override=<pattern>:<effort>` lets that task alone run a model the pattern matches up to that effort,
in place of the file's rules (Fable at `xhigh` runs with `claude-fable-*:xhigh` approved, and Fable at `max` is refused naming the approved override and printing the ask for `max`;
a grant of `max` holds for Fable alone, Opus still capped by `*:xhigh`, and the higher of two grants wins;
another task's refusal names that task);
a `limit_override` task field,
an ask with no decision,
a rejected one,
a decision on another item,
an approved ask to the chief,
an unknown or lower effort,
an approve with a reason (the asker's AskUserQuestion records typed text as one) and an approved ask with options (`cos queue` records picking one as an approve) allow nothing;
`--task -` reads the task from stdin, and empty stdin, a new task's `{"error": ...}` and a non-object are no task.
A retired model (`claude-3-*`, `claude-2*`, `claude-instant-*`) raises `Unavailable` with the ask naming the task's `cos start --recover`, `profiles.py resolve` exiting 4.
A lead with no harness runs on its repo's entry in `leads.json`: the first pattern that matches its `origin` remote's `<owner>/<repo>` in either case, `*` only for a repo no other pattern matches or one with no remote, `claude:opus:high` with no file or no match;
`--harness` wins over the file, the limits still apply, and a file that does not parse, has another version, or holds a value that is no harness spec refuses the launch.
An origin on no host (a path) matches only `*`, and a directory git cannot read the origin of refuses the launch, naming git's error.
