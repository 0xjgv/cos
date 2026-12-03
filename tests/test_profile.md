`tests/test_profile.py`: `cos/bin/profiles.py`: the harness grammar (short Claude names, efforts `low` to `ultra` for Claude and `none` to `ultra` for Codex, dx-go's errors, `agy` and `antigravity` refused with why),
a user profile winning a name clash,
the packaged `lead` for a launch that names no profile (`profiles.py resolve` with no name too) and `default` no profile,
`poteto` and `poteto-sol`,
names open tasks recorded,
resolving to `lead` (`poteto-sol` on `codex:gpt-6.2-sol:high` unless the task's harness wins, and a user profile of that name winning over the alias),
and the settings from `skills` (every other found skill off, `agent-browser` and `teammates` kept),
`skills_on` (each name on, alone and over the `skills` list, the packaged `lead`'s four wrapper skills on Claude),
`plugins` (true or false per installed plugin) and a `memory` key ignored,
a Claude launch's settings,
a lead's and `cos profile`'s alike (Claude Code's own memory off and edits denied under the state root's `memory/` and `profiles/*/memory/`, the root resolved through a link),
`permission_mode` (the key's value, empty when absent, `bypassPermissions` in the packaged `lead`, whose description and terms set no subagent model, leaving it to the user's `pstack-models.md`, and a mode outside `claude --permission-mode`'s choices refused, `profiles.py resolve` exiting 3 for it),
`inline` (`PLUGIN/` and absolute files in order, the packaged `lead`'s skill and adapter, a missing or relative file refused),
codex profiles refusing them.
An overlay beside `PROFILE.md` (`on-claude.md`, `on-codex.md`) for the launch's harness: its keys win over `PROFILE.md`'s and pass the same checks for that harness, its terms follow `PROFILE.md`'s, and its path is the output's `overlay` (empty with none);
an overlay may hold keys and no terms, while a `PROFILE.md` with none refuses;
a profile with overlays refuses a harness it has none for;
the packaged `lead` on Claude takes its Claude overlay,
and on Codex its Codex overlay: the enabled Codex plugin's reported version's cache as `PLUGIN`,
its skill and Codex adapter inlined,
terms that name no model (they serve every `codex:*` harness),
no Claude or lead settings and no permission mode,
a missing inlined file or a plugin not installed and enabled refused.
The limits: the packaged default refuses every model over `xhigh` and Fable over `high`,
naming the file and each rule broken (`*` only for a model no other pattern matches, else the strictest matching rule; Astra at `max` under the human's file),
a profile's harness included,
and a bare profile runs any model within them;
a user `limits.json` replaces it, a `none` cap parses and a model no pattern matches is uncapped;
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
A retired model (`claude-3-*`, `claude-2*`, `claude-instant-*`) raises `Unavailable` with the ask naming the task's `cos start --recover`, `profiles.py resolve` exiting 4, and a given harness's is checked before the profile is read, so a profile that is gone still raises it.
