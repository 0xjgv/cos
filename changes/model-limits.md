`cos start` records each lead's model ID and effort on its task (`model=`, `effort=`), and `cos start --recover` relaunches on them rather than on the harness's alias.
`--harness` needs `--why "<reason>"`, recorded as `why=`.
A limits file you own, `${XDG_CONFIG_HOME:-~/.config}/cos/limits.json` (`{"version": 1, "max_effort": {"<model pattern>": "<effort>"}}`), caps the effort per model for `cos start` and `cos profile`;
with no file the default caps Fable at `high` and every model at `xhigh`, and a malformed file refuses every launch.
Only your approval of an ask with no options naming `limit_override=<pattern>:<effort>` allows more, for that task alone and up to that effort, in place of the file's rules for a model the pattern matches.
A retired model (`claude-2*`, `claude-instant-*`, `claude-3-*`) stops `cos start --recover` and `cos revive` before any resume, and they ask you which harness to relaunch the lead on.
A lead whose rex-agents record runs another model or effort than its task's is never resumed, since a resume reruns the record's: `cos start --recover` relaunches it on the task's, and `cos revive` names that line.
Efforts now run from `none` to `ultra`, and `none` and `minimal` are Codex's alone.
