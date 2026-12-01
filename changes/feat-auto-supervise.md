`cos serve` now runs `cos revive --auto` and `cos restart-stale --auto` each minute by default, on every machine; before, each ran only with `COS_AUTO_REVIVE=1` or `COS_AUTO_RESTART=1` in its environment, which `cos install-launchd` never set.
`cos machine --write --auto-revive off` or `--auto-restart off` turns one off on that machine, and `on` back on: `cos serve` reads `machine.json` each minute, so the switch needs no reinstall or restart.
`COS_AUTO_REVIVE` and `COS_AUTO_RESTART` still override, `1` on and `0` off.
`cos doctor` prints whether each runs and why.
