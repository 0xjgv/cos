`cos start` gives a lead started with no `--profile` the profile `COS_DEFAULT_PROFILE` names, so `COS_DEFAULT_PROFILE=poteto` makes poteto leads the default.
Unset or empty, nothing changes.
`--profile default` starts one plain lead, with no profile field on the task, and any other `--profile` or `--harness` still wins.
A value that names no profile refuses the start before any change, with the error an unknown `--profile` gives.
`--recover`, `cos revive` and a resume keep the task's recorded profile, none included, and never read the variable.
`cos help` lists the variable.
