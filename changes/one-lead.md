Every lead is the poteto lead: `cos start` takes no `--profile` and refuses one, naming the change, and `cos profiles` and `cos terms --profile` are gone.
For a lean, bounded implementation that needs no PR of its own, a chief uses its harness's native subagents (Claude Code's Agent tool); a lead is for work that ends in a PR.
The tester and humanlayer profiles are deleted, and the lead's terms move to `cos/agents/poteto/` under the heading `## Poteto lead`.
`--harness` with `--why`, the limits, `--requires`, `--check`, `--code-mode` and `--account` work as before.
A task no longer records `profile=`, and `cos retro` drops its `profile` column.
An old task's `profile` field (`tester`, `humanlayer`, `poteto`, `poteto-auto`, `lead`) is ignored: `cos start --recover`, `cos revive` and `cos terms --hook` treat it as the poteto lead with the same settings and terms;
a `poteto-sol` task that recorded no harness now relaunches on the default `claude:opus:medium`.
A relaunch of a `poteto-auto` task (`cos start --recover` after its conversation is lost) runs the lead's `bypassPermissions`, not that profile's `permission_mode: auto`; a resume keeps the mode it launched with.
`cos profile [--harness <spec>]` takes no name and opens the poteto lead.
`~/.config/cos/profiles/`, the human's `poteto-auto` among them, stays on disk untouched, but cos no longer reads it.
