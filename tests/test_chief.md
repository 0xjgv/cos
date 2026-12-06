`tests/test_chief.py`: `cos chief`'s launch (claude with its model,
`--effort xhigh` and name,
its harness preface and `cos.md` appended and the caller's arguments,
`--disallowedTools=AskUserQuestion`,
so it cannot open a dialog,
the default ledger `cos-<repo dir>` under `XDG_STATE_HOME`,
`LEDGER_AS=driver`,
`COS_ROLE=chief`,
no `COS_PROFILE` and `cos claim-hook --harness claude-code || true` on every event it reads in its settings,
the tool events matching `Bash`,
a second `SessionStart` hook,
`cos terms --hook || true` with a 30-second timeout,
`PreCompact` among those events,
its appended prompt `cos terms`' chief render and `COS_TERMS` its digest,
over an inherited one,
and no `asks` in its `chief.json`),
and `cos chief` sending nothing to a stub ingress.
Each test runs with `HOME` in its temp dir and no `COS_STATE` or `XDG_STATE_HOME` of its own, since a chief makes its repo's memory folder under the state root.
A Claude chief's `--settings` names `autoMemoryDirectory` `<COS_STATE>/memory/o-r` for a repo whose `origin` is `git@github.com:o/r.git`, `https://github.com/o/r` or `ssh://git@github.com:22/o/r.git/`, and `<COS_STATE>/memory/cos-<repo dir>` for a repo with no remote, and the folder exists;
A chief in a linked worktree of a repo with no `origin` names `<COS_STATE>/memory/cos-<main checkout dir>`, the folder its leads read, not one named for its worktree.
a Codex chief's `developer_instructions` and an agy chief's agent file name that folder and say `MEMORY.md is empty`, then, once it has a line, hold that line.
One chief per ledger, with Reason's `who` stubbed and the chief's process real (a held stub claude, or the test's own pid with its start time or another): a new chief gets a `--session-id` and is recorded in `<ledger>/chief.json`, with its own flags as `args`;
a second chief is refused while the first runs, naming its pid, conversation, Reason address, Rex session and pane and resume lines with the ledger, and `--fresh` starts anew once it exits;
the refusal names the conversation from Claude Code's session record of the pid, as after `/clear`;
a program in an exited chief's old pane does not block;
a process `chief.json` records with no start, whose pid now runs another Claude Code conversation, is no chief: beside the recorded chief its check keeps that chief's conversation, `--resume` of the other conversation is refused, and `cos side --open` splits beside the recorded chief's pane;
`ps` failing warns and starts, leaving the record and without naming the override;
a shell in another time zone still sees the chief live;
`--resume` of the live chief's current conversation (after `/clear`, not the old one) joins its record, and the chief stays live until both processes exit;
`--resume` of an exited chief records it;
with no conversation named,
a chief that exited is resumed with `--resume <conv>`,
saying so and not that a new chief starts,
whether it exited uncleanly or its `SessionEnd` hook left the clean-exit mark,
while a Claude chief that died before its first turn,
with no transcript to resume,
starts a new conversation;
`--fresh` starts a new conversation and reaches neither claude nor the record;
`--resume`, `-r`, `--resume=`, `--session-id` or `--continue` keep the conversation they name;
a Codex chief that exited, even cleanly, is resumed as `codex resume <conv>`;
an exited agy chief starts anew, and a chief whose record has no `args` (a cos before 0.15.0) is resumed;
a resume runs on the Claude account `chief.json` records, saying so, with its `CLAUDE_CONFIG_DIR` (none for `~/.claude`) in claude's environment (the stub writes it to `env.json`) and in the new record;
a chief on the default account, with `CLAUDE_CONFIG_DIR` unset or `~/.claude`, records no config, and a record that holds `~/.claude` names no `CLAUDE_CONFIG_DIR` in its reopen lines;
under `COS_CHIEF_REVIVE=1`, `cos revive --auto`'s reopen, a `--resume` that would join the live chief exits 1 with the record unchanged, and the variable never reaches claude;
`COS_CHIEF_PROMPT` is claude's last argument, never in the recorded `args` or claude's environment;
a cos 0.9.0 chief holding `chief.lock` refuses until it releases it;
anything else (another `--resume`, a repeated `--resume` whose last, `-rX` included, is another, `--continue`, the picker, `--name -p`, `-p`, no arguments) is refused while the chief runs, and a search-term `--resume` without Claude Code's session record does not join;
`--bg` and `--background` are refused, while a `--background` after `--` launches as the prompt;
`--help` or `-v` first neither checks nor records;
`--continue` after an exited chief starts unnamed, keeping the old conversation as previous;
a failed launch restores the record;
a malformed record does not block;
`--fork-session` gets its own `--session-id`,
and a prompt after `--` is not read as options,
while every option cos gives claude (`--session-id`, `--settings`, `--append-system-prompt`, `--dangerously-skip-permissions`, `--disallowedTools=AskUserQuestion`) comes before that `--`,
the prompt stays last and `args` records the caller's own;
and the human's override starts a second chief that joins the live one's record.
In Rex (a stub `rex` that logs each call),
`cos chief` opens the side pane on its own pane's right,
a third of the tab (`rex split -b <REX_BLOCK> --split=right --ratio 33 ... -- ... cos side <ledger>`),
and the asker below the side pane,
half its column (`-b <the side pane> --split=below --ratio 50`,
on `tests/test_side.py`'s stateful fake Rex,
`--cwd` the chief's directory,
labelled `cos-asker:<ledger>`,
running `env CLAUDE_CONFIG_DIR=<the chief's> COS_STATE=<the chief's state root> LEDGER_DIR=<ledger> cos asker`,
with `env -u CLAUDE_CONFIG_DIR` instead when the chief has none set),
and records its own pane,
not theirs;
`--no-side` before `--` skips the side pane alone and is not passed on, while one after `--` is, last, and the asker then opens on the chief's right, a third of the tab;
no asker opens while the ledger's `asker.json` names a live process (the test's own pid with its start time);
a chief on one account opens a dead asker on the `config` its `asker.json` records, `env -u CLAUDE_CONFIG_DIR` for `null`;
outside Rex, or with `--help` first, none opens;
a Rex that cannot open them costs a warning each, the asker's naming `LEDGER_DIR=<ledger> cos asker`, and the chief starts;
an agy chief's doorbell rings the chief's pane, never the side or asker pane.
`cos side --open` runs against `tests/test_side.py`'s stateful fake Rex and a live chief record (the test's own pid with its start time) whose pane is `block:chief`.
It finds the ledger by name under `COS_STATE` with no `LEDGER_DIR`, by an absolute directory over another `LEDGER_DIR`, by `./ledger`, by `LEDGER_DIR`, and with neither by the repo's `cos-<repo dir>`;
each time it splits `block:chief` unfocused with `cos side <resolved ledger>` and prints `cos side: opened <block> beside <ledger>'s chief (block:chief)`.
A live pane with the ledger's label is reused with no split, and a husk is closed and replaced.
Two arguments or a flag exit 2 with its usage.
It exits 1 with nothing on stdout and no split,
its `cos side:` line naming the fix,
for a ledger that does not exist and one with no `chief.json` (`cos chief`),
an exited chief (`cos chief --resume` of its conversation and the previous one),
a chief with no pane recorded (outside Rex: `cos side <ledger>` and the resume line),
a pane Rex does not have (Rex's error, the pane may be gone, the same fixes),
and `ps` failing.
`cos chief --harness agy` runs agy (a stub) with `--add-dir <ledger>/agy --agent cos-chief --model gemini-4-neon-xhigh --dangerously-skip-permissions` before the caller's arguments,
and no `CLAUDECODE`,
`CLAUDE_CODE_SESSION_ID`,
`CODEX_THREAD_ID`,
`ANTIGRAVITY_CONVERSATION_ID`,
`REASON_NETWORK_AGENT`,
`REASON_NETWORK_SESSION`,
`COS_PROFILE` or an inherited `COS_TERMS` in its environment;
`<ledger>/agy/.agents` holds the `cos-chief` agent (frontmatter, an agy preface, `cos.md`) and the `cos-chief` plugin whose hooks run `cos claim-hook --harness antigravity || true` on `SessionStart`, `PreInvocation`, `Stop` and `run_command`'s `PreToolUse` and `PostToolUse`;
Reason's MCP server and hooks come from a stub `reason-network setup --no-service` run under a temporary HOME, and are left out, with no setup run, when the user's `~/.gemini/config/mcp_config.json` already has `reason-network`;
the record holds `harness: agy`, no conversation for a new chief and no Claude config, and `--resume`, `--conversation` or `-r` records the conversation and opens with one `-i` turn, unless the caller passed its own, so Reason lists the chief;
a live agy chief refuses another, naming `cos chief --harness agy --resume <id>` and `agy --conversation <id>`;
and `--harness` with anything but claude or agy exits 2.
An agy chief in a Rex pane starts `cos doorbell` for its pid and pane, logging to `<ledger>/agy/doorbell.log`, which exits once agy does; with no pane there is none.
The agy argv carries `--settings '{"verbosity": "low"}'`, merged into a caller's inline `--settings` object (its keys win) as one flag, while a settings file path passes after it as given.
Reason's setup runs with only PATH and the temporary HOME, no `CLAUDE_CONFIG_DIR`, `CODEX_HOME` or `XDG_CONFIG_HOME`; the doorbell is `cos` from PATH; and an exited agy chief with no recorded conversation names `agy conversations list`.
A `--settings` object naming `editorMode` hands that mode to the doorbell as `COS_AGY_EDITOR`.
With no `LEDGER_DIR` and `COS_STATE` set,
`cos-<repo dir>` is the ledger of the harness that recorded it first: while a Claude chief holds it,
an agy chief starts on `cos-<repo dir>.agy`,
saying so,
and records `harness: agy` there,
a second Claude chief is refused,
and once the Claude chief exits each harness keeps its ledger;
in a repo an agy chief recorded first, a Claude chief takes `cos-<repo dir>.claude`;
and a ledger holding only a cos 0.9 `chief.json` or `chief.lock`, or tasks and no record, counts as a Claude chief's, so an agy chief takes `cos-<repo dir>.agy`.
A chief whose memory folder cannot be made (the state root a file) warns and starts with no `autoMemoryDirectory`.
