## Code Mode

You run in Claude Code's Code Mode: your tools are `REPL` and `Poll`, and you run shell commands as `$` calls inside REPL scripts. The terms above were written for Bash; where they differ, follow these.

- **Long commands.** Where the terms say to run a command in the background, start the command as a `$` you do not await, and end the script: `` $`<cmd>`.nothrow().then(o => log(o.exitCode, o.stdout.slice(-2000))) ``. Its exit arrives as late output and wakes you. Never poll it with model turns.
- **Your PR.** You do not poll it here either: `WAKE` messages arrive with the work. `` $`cos pr "$LEDGER_AS"` `` prints its live state when you need it.
- **Irreversible steps.** Read the result of a step before a script acts on it. A script that pushes, writes with `gh pr`, or sets a ledger state does nothing after a step whose result you have not seen.
