`cos restart-me ["<note>"]` lets a Claude Code session in a Rex pane have itself restarted in place: it writes a request and ends its turn,
and the next `cos restart-stale` pass types `/restart` into its pane once it has been idle 5 seconds,
then types `cos: restarted onto <version>; continue: <note>` into its prompt,
or sends that line over Reason when it cannot.
It works on any version, a chief's session included, and counts the restart done once the registry's `startedAt` grows, which `/restart` rewrites on the same pid.
A request gets 3 tries within 30 minutes, then the chief of the task the session leads, else the human by pop-up, is told; the stale pass leaves a session with a request alone.
It refuses, with exit 2 and nothing written, outside a Claude Code session in a Rex pane: Codex and agy cannot restart in place.
The chief and lead terms tell an agent to run it after `cos update` or once its hooks or plugins change.
