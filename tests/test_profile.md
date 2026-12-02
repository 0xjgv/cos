`tests/test_profile.py`: `cos/bin/profiles.py`: the harness grammar (short Claude names, efforts `low` to `ultra` for Claude and `none` to `ultra` for Codex, dx-go's errors),
a user profile winning a name clash,
and the settings from `skills` (every other found skill off, `agent-browser` and `teammates` kept),
`skills_on` (each name on, alone and over the `skills` list, the packaged `poteto`'s four wrapper skills),
`plugins` (true or false per installed plugin) and `memory` (default and override),
`permission_mode` (the key's value,
empty when absent,
`bypassPermissions` in the packaged `poteto`,
whose description and terms set no subagent model,
leaving it to the user's `pstack-models.md`,
and a mode outside `claude --permission-mode`'s choices refused,
`profiles.py resolve` exiting 3 for it),
`inline` (`PLUGIN/` and absolute files in order, the packaged `poteto`'s skill and adapter, a missing or relative file refused),
codex profiles refusing them.
The limits: the packaged default refuses every model over `xhigh` and Fable over `high`, naming the file and each rule broken (`*` only for a model no other pattern matches, else the strictest matching rule; Astra at `max` under the human's file), a profile's harness included;
a user `limits.json` replaces it, a `none` cap parses and a model no pattern matches is uncapped;
a malformed file (bad JSON, not an object, a version other than the integer 1, `max_effort` missing or not an object, an unknown effort) refuses every launch naming its path, `profiles.py resolve` exiting 1.
A human's approval of an ask to the human naming `limit_override=<rule>` lifts that rule for that task alone (`*` then caps the model: Fable at `max` with only `claude-fable-*:high` lifted is refused for `*:xhigh`, naming the task in its ask line, and runs once both are lifted;
another task's refusal names that task);
a `limit_override` task field, an ask with no decision, a rejected one, a decision on another item, an approved ask to the chief and an approved ask with options (`cos queue` records picking one as an approve) lift nothing;
`--task -` reads the task from stdin, and empty stdin, a new task's `{"error": ...}` and a non-object are no task.
A retired model (`claude-3-*`, `claude-2*`, `claude-instant-*`) raises `Unavailable` with the ask naming the task's `cos start --recover`, `profiles.py resolve` exiting 4, and a given harness's is checked before the profile is read, so a profile that is gone still raises it.
