# Herdr delivery

A temporary Unix socket stub exercises core discovery, stable remote routing, and terminal identity checks.
The tests cover live terminals without a Rex viewer, blocked foreground programs, and stale subscriptions.
They also cover lost replies, request replay after interruption, and terminal escape handling in a wake packet.
A successful native send counts as delivered even if Herdr observes no new agent turn.
The terminal's native harness must own the first conversation binding and any change to it.
A conversation change additionally requires SessionStart.
