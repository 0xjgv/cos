`cos side` lists the ledger's open PRs in the suggested merge order under the to-do: ready PRs first,
then the rest after the tasks they wait on (`after=`, `wait_for`),
each with its status (`ready`, `held`, `checks running`, `failing`, `conflict`, `changes requested`, `after <task>`, `waiting on <task>`, `sent back` and the rest).
It reads only the ledger's board and the Restate read the pane makes already, with no `gh` call, and each PR number is an OSC 8 link on a terminal.
