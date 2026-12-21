A lead started without `--harness`, or a `cos profile` without one, in a repo no `leads.json` entry matches now runs on `claude:opus:low`, not `claude:opus:high`.
A task that recorded its effort keeps it: `cos start --recover` relaunches it and `cos revive` resumes it at that effort.
A `leads.json` entry and `--harness` still win, and a teammate's default and the chief's stay as they were.
To keep a repo's leads at high, name `claude:opus:high` for it in `leads.json`.
