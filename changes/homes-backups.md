A copy of a Claude Code config dir such as `~/.claude-work.bak` is no account: cos reads only a `~/.claude-<name>` whose name `cos start --account` takes (`[a-z0-9][a-z0-9_-]*`).
Transcript lookup, resume, `cos cost`, `cos improve`, `cos restart-stale`, `cos watchdog`, `cos memory migrate`, `cos doctor` and `cos start` all skip it.
