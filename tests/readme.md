`tests/readme.sh`: `README.md` against the CLI.
It reads the README's code: each inline backticked span and each line of a fenced block.
Every `cos <command>` that starts a piece of code,
or follows a shell separator or `VAR=value` words in one,
is a command in `cos help` (or `help`, `-h`, `--help`, `--version`),
and every `ledger <verb>` there is a verb of `ledger`'s parser (or `_hook`, `-h`, `--help`),
matched as the token after it (``[^\s;|&)\\`<]+``) with one trailing `:` removed,
so `cos pr2`,
`cos pr.x` and `cos board>out.txt` (token `board>out.txt`) are unknown,
while `cos pr:` passes as `pr`;
quotes are not parsed.
Every command in `cos help` and every `ledger` verb appears in that code.
The same check fails on a copy of the README with a made-up `cos frobnicate` added, and on one where every mention of the CLI's first command is renamed away.
Flags, env vars and paths are not checked here.
