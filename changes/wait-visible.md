A lead's `cos teammate ask` now records its wait while it runs (`<state root>/.teammate-waits/<teammate>/`, locked for the ask's life, so a dead ask silences nothing).
For an hour from its start, `cos watchdog` neither nudges that lead nor files its missed wake for the chief, and `cos doctor --alert` files no stuck PR for it, so leads queued behind a teammate's long review no longer raise false alarms.
`cos board` shows the wait on the lead's row, `waiting on <teammate> since <HH:MM>Z (queue <n>)`, and a lead waiting with a hung pane is no longer under leads stuck.
