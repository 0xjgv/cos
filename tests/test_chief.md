`tests/test_chief.py`: `cos chief`'s launch (claude with its model,
`--model fable --effort high` and name,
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
and the ledger session-start hook for channel context,
`PreCompact` among those events,
its appended prompt `cos terms`' chief render and `COS_TERMS` its digest,
over an inherited one,
and no `asks` in its `chief.json`),
and `cos chief` sending nothing to a stub ingress.
Each test runs with `HOME` in its temp dir and no `COS_STATE` or `XDG_STATE_HOME` of its own, since a chief makes its repo's memory folder under the state root.
A Claude chief's `--settings` names `autoMemoryDirectory` `<COS_STATE>/memory/o-r` for a repo whose `origin` is `git@github.com:o/r.git`, `https://github.com/o/r` or `ssh://git@github.com:22/o/r.git/`, and `<COS_STATE>/memory/cos-<repo dir>` for a repo with no remote, and the folder exists;
a chief in a linked worktree of a repo with no `origin` names `<COS_STATE>/memory/cos-<main checkout dir>`, the folder its leads read, not one named for its worktree.
One chief per ledger,
with Reason's `who` stubbed and the chief's process real (a held stub claude, or the test's own pid with its start time or another): a new chief gets a `--session-id` and is recorded in `<ledger>/chief.json`,
with its own flags as `args` and its process (pid and start) as `conv_by`;
a second chief is refused while the first runs, naming its pid, conversation, Reason address, Rex session and pane and resume lines with the ledger, and `--fresh` starts anew once it exits;
the refusal names the conversation from Claude Code's session record of the pid, as after `/clear`, and the record then names it, with that process as `conv_by` and the one it left as `cleared`, owned by that process (its pid and start), which named it, which a joining process drops;
a record whose conversation no process named (no `conv_by`, or none), or another process or the same pid with another start named, gets no `cleared` from that repair, and the process as `conv_by`;
of a record with two processes, the one that ran its conversation exited, the repair records the other's conversation and no `cleared`;
of a record whose two processes both run (the test's own and its parent, each with its own pid and start), the repair to the conversation one's session record names records no `cleared` and drops the one the record held;
a repair that prunes an exited process drops `cleared` and `conv_by`, whether they named that process or the live one;
two held chiefs on `a`, the first moving to `b` and exiting while the second's session record is missing: the repair prunes it and keeps `b` with no `conv_by` and no `cleared`;
once the second names `a`, by its session record, which a repair reads, or by its hook, the record names `a` with the second as `conv_by` and no `cleared`, and a `cos tell` sends nothing to `b`, live elsewhere;
its next `/clear` records `a` as `cleared`, owned by it, and a `cos tell` reaches it there;
a held chief started on conversation id `old` and told `clear <new>` rewrites its session record (with its pid, as Claude Code's) and runs the `SessionStart` hooks from the `--settings` cos chief passed with a `/clear` payload through stub `cos` and `ledger` commands on this tree,
so `chief.json` names `new`,
and `old` as `previous` and as `cleared`,
owned by the stub claude's pid and start;
then `cos tell` from a lead reaches it at the address Reason (stubbed, logging each send) still keys to `old`,
one send to `new`'s address once Reason lists both,
at different addresses,
and none,
with no error,
once Reason lists neither: the tests' ledger lies outside the state root,
which `cos watchdog --auto` reads alone,
so each such `cos tell` here says its item waits in the inbox for its chief's next start;
once it exits, a `cos chief --fresh` records `new` as `previous` and no `cleared`, and a `cos tell` sends nothing to `new` though Reason lists it live (an earlier chief's conversation may run elsewhere);
a `cleared` of `Billing` or `Billing review` (a `--resume` search term, no conversation id) gets no Reason lookup, no send and no error, though Reason lists it live and the process it names runs;
two held chiefs with their own pids and starts: one that clears `a` to `b` owns `cleared`, which a second joining `b` drops;
written back, as an earlier build's join kept it, it gets no `cos tell` to `a`, live at its own address, as the record lists two live processes;
of two sharing `a`, the second exited but still listed, the first clearing to `b` records no `cleared`, and a `cos tell` sends nothing to `a`, live at its own address;
a program in an exited chief's old pane does not block, and the start names the `cos chief --resume` lines of its conversation and the previous one;
`ps` failing warns and starts, leaving the record and without naming the override;
a shell in another time zone still sees the chief live;
`--resume` of the live chief's current conversation (after `/clear`, not the old one) joins its record, and the chief stays live until both processes exit;
`--resume` of an exited chief records it;
a reopen by hand of the recorded chief's conversation passes its recorded `--model` and `--effort` after cos's and before the caller's flags,
and no other recorded flag nor its first prompt,
a caller's `--effort` replaces the recorded one and keeps its model,
a reopen adds no second copy of either,
a `--resume` of another conversation or `--fresh` keeps none,
a record whose `args` hold a non-string keeps none,
and the caller's flags reach claude as given,
in their order;
with no conversation named,
a chief that exited is resumed with `--resume <conv>`,
saying so and not that a new chief starts,
whether it exited uncleanly or its `SessionEnd` hook left the clean-exit mark,
while a Claude chief that died before its first turn,
with no transcript to resume,
starts a new conversation;
`--fresh` starts a new conversation and reaches neither claude nor the record;
`--resume`, `-r`, `--resume=`, `--session-id` or `--continue` keep the conversation they name;
a chief whose record has no `args` (a cos before 0.15.0) is resumed;
a record naming `harness: codex` or `agy`,
as an earlier cos wrote it,
refuses a new chief while it is live,
and once it has exited is never resumed,
though a transcript of its conversation exists: a new chief starts,
recording no harness and no previous,
and a `--resume` of its conversation then resumes;
an exited chief with no conversation recorded names `claude --resume` to list it;
a last chief whose `chief.json` names another account than the caller's (work to the default account, the default to work) is not resumed: a new chief starts on the caller's `CLAUDE_CONFIG_DIR`,
untouched in claude's environment (the stub writes it to `env.json`) and in the new record,
with one line naming the old chief's account and its reopen line (`env -u CLAUDE_CONFIG_DIR` for the default account),
and its asker opens there too;
on the caller's own account it is resumed, saying so;
a chief on the default account, with `CLAUDE_CONFIG_DIR` unset or `~/.claude`, records no config, and a record that holds `~/.claude` names no `CLAUDE_CONFIG_DIR` in its reopen lines;
`COS_CHIEF_PROMPT` is claude's last argument, never in the recorded `args` or claude's environment;
with `--fresh` after the chief's flags, as `cos restart-me --fresh` types it, it is the last argument too, and the record names the new `--session-id` conversation, the old one as `previous`, and the flags without `--fresh`;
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
`cos chief` opens the asker on its own pane's right,
a third of the tab (`rex split -b <REX_BLOCK> --split=right --ratio 33`,
on `tests/test_asker.py`'s stateful fake Rex,
`--cwd` the chief's directory,
labelled `cos-asker:<ledger>`,
running `env CLAUDE_CONFIG_DIR=<the chief's> COS_STATE=<the chief's state root> LEDGER_DIR=<ledger> cos asker`,
with `env -u CLAUDE_CONFIG_DIR` instead when the chief has none set),
and records its own pane,
not the asker's;
no asker opens while the ledger's `asker.json` names a live process (a detached `sleep` with its start time, which is still running after) on the chief's account (its path with a trailing slash too, `~/.claude` for a default-account chief), with no `config` recorded or one that is no path;
a dead asker opens on the chief's account whatever `asker.json` records (work to personal, `null` to personal, work to the default account, none recorded to personal);
a live one on another account (a detached `sleep` recorded with its start time) stays while its `asks` state shows an answer being recorded,
printing the line that moves it,
then is killed,
its recorded pane closed,
and a new one opens on the chief's right on the chief's account,
with one line naming both accounts;
outside Rex, or with `--help` first, none opens;
a Rex that cannot open it costs a warning naming `cd <the chief's directory> && env CLAUDE_CONFIG_DIR=<the chief's> COS_STATE=<its state root> LEDGER_DIR=<ledger> cos asker`, and the chief starts.
`--harness`, with any value or none, and `--no-side`, anywhere before `--` (after `--fresh` too), each exit 2 with one line, making no ledger and opening no pane, while either after `--` reaches claude.
A `chief.json` a Codex or agy chief wrote gets no claude reopen line, live or exited; while it runs, its Reason address is looked up as that harness's; `--resume` of its conversation exits 2 with one line and the record as it was, live or exited.
With no `LEDGER_DIR` and `COS_STATE` set, in a repo whose `cos-<repo dir>` a Codex or agy chief recorded first, the chief takes `cos-<repo dir>.claude`, saying so, and leaves that record as it was;
a ledger holding only a cos 0.9 `chief.json` or `chief.lock`, or tasks and no record, is the chief's own.
A chief whose memory folder cannot be made (the state root a file) warns and starts with no `autoMemoryDirectory`.
