cos ships no `cos doctor`: the command and its `--alert`, the loop `cos serve` ran for it every 15 minutes and the `com.0xjgv.cos-doctor` launchd job are gone, so cos files no inbox item and pops up nothing for a lag, a stuck PR or a setup check.
`cos install-launchd`, which every install and update runs, retires an installed `com.0xjgv.cos-doctor` as it retires the other old jobs: a LaunchAgent is booted out and its file removed, and a LaunchDaemon gets the admin's `sudo` lines.
`cos serve` writes no `.sweeps` stamps and no start into `serve.lock`, a wakes pass stamps no `("Loop", "pass")` row, and a PR or branch doc keeps no `unread` cause or `flags_since`, which only the doctor read;
files an older cos left (`.doctor-alerted.json`, `.sweeps/`, `doctor-launchd.log`) stay where they are.
`cos board` shows each task's PR as the loop last read it, `cos pr <url>` a PR's live state, `cos wakes` one pass by hand and `~/.local/state/cos/cos-launchd.log` what `cos serve` logged.
