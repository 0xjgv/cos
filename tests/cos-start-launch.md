`tests/cos-start-launch.sh` (it sources `tests/cos-start.bash`): a lead's launch and its rerun.
A start reads a stub idle load on 4 cores (a dry run reads none), so this machine's load never holds it.
Each launch is placed in the playground `<ledger>-leads` and never aimed at a pane (stub `rex`): `--new-session <ledger>-leads` with no playground yet, even when the chief's own tab has room; `--with` a lead in a playground tab with room (281x71); and a 64-character ledger's leads label cut to 64.
`tests/test_leadpane.py` has the rest of the placement rule: a pane under 80x24, a playground no client has sized, a tab holding another pane, and the resize after a lead joins.
A start ends with one line that shows what it read in the brief, `no review: line` when it has none, and the `ledger set <lead> request=<req>` that links it to its request.
A failed launch reruns to one task, worktree and worker, naming the command and the rerun line (`cos start` when it ran as one), says the failure on the task and leaves it `todo` without `cos_build` or `terms_digest`.
After the launch, one ledger set makes the task `active`, records `cos_build` and `terms_digest` and clears the pending launch pair.
A rerun once its worker is gone points at `cos start --recover`.
If the checksum command fails in a dry run, the step names its error and the dry run leaves the task and terms file absent.
`--dry-run` runs no `rex`, changes nothing, and matches a real start (7 commands for task, worktree, fields, terms, prepare launch, launch and active), the terms file's digest included.
The task records the cos version as its sha and `evidence_shape=2`, the evidence shape its lead writes, and the caller as the lead's parent (`owner` its conversation, `parent` its Reason address) with no chief record written;
a second parent (`sid-b`) records its own address,
also in its `CHIEF`,
and a failed launch rerun from `sid-b` rewrites the terms with its address,
at the end of the brief too when rex-agents lacks `--append-system-prompt-file`,
starting on a line of their own after a brief that ends in `(none)` with no newline,
so the rerun reads the brief it first read.
A start with no Reason address and no pane launches in `<ledger>-leads` with one stderr line and a `CHIEF` of `none`, its terms sending each message through `cos tell`, which leaves it in the ledger inbox.
An agy chief (`ANTIGRAVITY_CONVERSATION_ID` set, no Claude Code session) records `owner=antigravity:<id>` and, from a `reason-network who` that finds it only with `REASON_NETWORK_AGENT=antigravity` and `REASON_NETWORK_SESSION`, its address as `parent` and the terms' parent.
A lead with a live worker is not started again, another conversation's live worker with the lead's name is refused, and an active task with no live worker points at `cos start --recover`.
A start on a task made with no lead (the chief's own) sets `lead=<lead>`, and a rerun on a task that names its lead sets none.
`COS_LEAD_CONFIG` is the launch's `CLAUDE_CONFIG_DIR` and the task's `account`.
`--account <name>` (`~/.claude-<name>` holding `.claude.json`) launches with `--env CLAUDE_CONFIG_DIR=<it>` over `COS_LEAD_CONFIG` and the caller's `CLAUDE_CONFIG_DIR`;
`--account default` launches with no `CLAUDE_CONFIG_DIR`, in its flags or rex-agents' environment;
no `--account` and no `COS_LEAD_CONFIG` takes the caller's `CLAUDE_CONFIG_DIR`;
each is recorded as `account=<dir>` or `account=default`.
An unknown account (a directory without `.claude.json` included, and a copy such as `~/.claude-work.bak`) is refused before any change, naming the accounts a name can pick (not `~/.claude-ı`, dotless i, which `re.I` takes for `i`), as is a malformed name.
A start runs the poteto lead: its `harness=`, `model=claude-opus-5-6` and `effort=low` fields and no `profile=`, `COS_PROFILE=lead`, its settings and the full terms file.
The terms go in `x.terms.md` beside brief `x.md`, the harness preface (`cos/agents/harness/claude-code.md`) first, passed as `--append-system-prompt-file` and rewritten whole on a rerun, with `COS_TERMS`, the terms file's digest, in the launch;
the repo's memory comes last (after the Code Mode terms, and not in a brief that holds the terms): the chiefs' folder `cos-<main checkout dir>` while the test repo has no origin, which no start makes;
a Claude lead's `--settings` hold cos's merge guard (`cos claim-hook --harness claude-code || true` on `PreToolUse`) and terms reload (`cos terms --hook || true` on `SessionStart`),
and the ledger session-start hook,
merged into the lead's,
and `remoteControlAtStartup: false`,
so a lead runs without Remote Control whatever the user's settings say.
No other task's lesson (this ledger, a sibling one, distill's outcomes) is in a fresh lead's brief or terms.
`--code-mode` records its mode field, sets the launch variable and appends the code-mode terms once, with `--dry-run` matching the start; a rerun without it clears the mode an earlier failed run recorded, since `cos terms --hook` renders from the task's fields.
`--requires` records its `requires=` field,
none without the flag,
and turns each skill it names on in the launch's settings,
`dataviz` over the profile's off (without the flag, the task's `requires=` read at launch; a failed read or merge stops the start, and under `--dry-run` writes nothing to the ledger),
and a malformed list is refused before any change;
`--check` records its `check=` field, none without the flag, and an empty, blank or multi-line command is refused before any change.
A brief's `repairs:` line goes on the task as its `repairs=` field and its `review:` line as `needs_review=`, none without one, and the number of its done criteria as `done_items=`.
The lead's terms go in once without the overlay's frontmatter, then its inlined files once and in order, its plugin's user-scope install path filled in; a plugin missing from the lead's Claude Code config is refused before any change.
The lead's settings (its skills turned on,
every name `skills_off` in `cos/agents/poteto/on-claude.md` lists turned off,
enabled plugins) and every Claude lead's (`disableClaudeAiConnectors: true`,
`autoMemoryEnabled: false`,
and `Edit(//<state root>/memory/**)` and `Edit(//<state root>/profiles/*/memory/**)` denied) pass as `--settings`,
with `ListAgents` among the disallowed tools,
never under `--dry-run`,
and a rex-agents with no `--settings` gets one line each for the skills and plugins and for the merge guard and memory,
and no flag.
No start makes a memory folder, the lead's old profile one or the repo's.
The stub `wt-impl` links a root `target/` into the worktree as `wt-impl` does: outside a Cargo repo the link stays, and in a Cargo repo the lead gets a `target/` directory of its own, and a file made in it is not in the root's.
