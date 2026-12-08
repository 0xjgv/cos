`tests/readme.sh`: `README.md` against the CLI.
Every `cos <command>` that starts a backticked span, or follows a shell separator or `VAR=value` words in one, is a command in `cos help` (or `help`), and every `ledger <verb>` there is a verb of `ledger`'s parser.
Every command in `cos help` appears backticked as `cos <command>`, and every `ledger` verb appears as `ledger <verb>`.
The same check fails on a copy of the README with a made-up `cos frobnicate` added, and on one whose `cos overlap` is renamed away.
Flags, env vars and paths are not checked here.
