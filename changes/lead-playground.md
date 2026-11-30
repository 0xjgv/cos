Leads open in the ledger's playground, the Rex session `<ledger>-leads` (`cos-cos-leads` for `cos-cos`), never in the chief's tab.
Leads share a playground tab as rex-agents' equal grid (`rex-agents launch --with` a lead there) while every pane keeps at least 80x24 cells at the tab's size, read from the sizes a Rex client gave the tab's panes, else another playground tab's; a playground no client has shown takes a tab per lead.
the next lead opens a new tab of the playground (`--new-session`).
At 281x71 a tab holds six leads, at 200x55 four.
After each open cos evens out the tab's borders, since Rex does not rebalance on a close.
`cos revive`,
`cos start --recover`,
`cos decide`'s resume and `cos teammate host`'s `deliver` land a lead back in the playground by the same rule,
passing `rex-agents resume --with` or `--new-session`: this needs a rex-agents whose `resume` takes those placement flags,
and with an older one a resume through cos fails before anything runs (`cos revive` keeps the husk).
A ledger name that is not a valid Rex label, such as `team.alpha`, gets a valid playground label with a digest.
Removed: placement beside the parent's pane, `leadpane.py --beside`, the six-lead cap, `--tab` for leads, the scratch shell a resume opened beside, the rebalance of the chief's tab, and the task's `parent_pane` field, which `cos start` no longer records (one already on a task is ignored).
After you install it, a lead already open stays where it is; its next resume through cos moves it to the playground.
