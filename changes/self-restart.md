`cos restart-me ["<note>"]` lets a Claude Code session in a Rex pane have itself restarted in place: it writes a request and ends its turn,
the next `cos restart-stale` pass types `/restart` into its pane once it has been idle 5 seconds,
and the pass after sends `cos: restarted onto <version>; continue: <note>` over Reason,
never into the prompt.
It works on any version, a chief's session included, and counts the restart done once the registry's `startedAt` grows, which `/restart` rewrites on the same pid.
A restart loads the installed Claude Code, plugins, skills, settings files and hook code anew; the terms, passed inline at launch, stay as launched.
A second request while one is pending keeps the first;
a prompt that reaches the session first drops the request;
a restart that left nothing to reload refuses the next request until the installed version, its settings, its plugins or cos change, and `cos restart-me --force` asks anyway after a change it does not see (a hook script, a skill, a local plugin, a project's `.claude/settings`).
A lead's Remote Control is disconnected first; a chief's never is: it is asked once over Reason to disconnect it.
A session launched with `--append-system-prompt-file` (or another flag `/restart` cannot carry over) is given up at once, and the stale pass reports such a worker once and never tries it again on that version.
A request gets 3 tries and 30 minutes, then the chief of the task the session leads, else the human by pop-up, is told; the stale pass leaves a session with a request alone.
It refuses, with exit 2 and nothing written, outside a Claude Code session in a Rex pane (Codex and agy cannot restart in place: it names `cos chief --harness <codex|agy> --resume <id>` for a chief, else `rex-agents resume --name <worker>`), and while this machine's restart pass is off.
The chief and lead terms tell an agent to run it after `cos update` or once its hooks or plugins change.
