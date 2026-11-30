`tests/test_chief.py`: `cos chief`'s launch (claude with its model and name, `cos.md` appended and the caller's arguments, the default ledger `cos-<repo dir>` under `XDG_STATE_HOME`, `LEDGER_AS=driver`, `COS_ROLE=chief`, no `COS_PROFILE` and no hooks in its settings),
and `cos chief` sending nothing to a stub ingress.
One chief per ledger, with Reason's `who` stubbed and the chief's process real (a held stub claude, or the test's own pid with its start time or another): a new chief gets a `--session-id` and is recorded in `<ledger>/chief.json`;
a second chief is refused while the first runs, naming its pid, conversation, Reason address, Rex session and pane and resume lines with the ledger, and starts once it exits;
the refusal names the conversation from Claude Code's session record of the pid, as after `/clear`;
a program in an exited chief's old pane does not block;
`ps` failing warns and starts, leaving the record and without naming the override;
a shell in another time zone still sees the chief live;
`--resume` of the live chief's current conversation (after `/clear`, not the old one) joins its record, and the chief stays live until both processes exit;
`--resume` of an exited chief records it;
a cos 0.9.0 chief holding `chief.lock` refuses until it releases it;
anything else (another `--resume`, a repeated `--resume` whose last, `-rX` included, is another, `--continue`, the picker, `--name -p`, `-p`, no arguments) is refused while the chief runs, and a search-term `--resume` without Claude Code's session record does not join;
`--bg` and `--background` are refused;
`--help` or `-v` first neither checks nor records;
`--continue` after an exited chief starts unnamed, keeping the old conversation as previous;
a failed launch restores the record;
a malformed record does not block;
`--fork-session` gets its own `--session-id`, and a prompt after `--` is not read as options;
and the human's override starts a second chief that joins the live one's record.
