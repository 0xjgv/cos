`tests/test_side.py`: `cos side`, the chief's side pane.
Opening it, against a fake Rex (one session, one tab, its panes in a JSON file): `side.open_pane` splits the chief's pane to the right at 33%, labelled `cos-side:<ledger>`, unfocused, running `env -u <agent variables> cos side <ledger>`;
a second open reuses the live pane and splits nothing;
a pane with the label that shows only a shell (a husk) is closed and replaced, and another ledger's pane is left alone;
a chief pane Rex does not know raises `leadpane.Error` and splits nothing;
its label is no rex-agents worker's, so `cos restart-stale` finds no worker in a tab that holds it (the doorbell's block is checked in `tests/test_chief.py`).
Drawing it, as a function of the items and the terminal's size: the top item in full as `cos queue --next` shows it, the rest one line each, the line counting other ledgers' items, the open requests, never wider or taller than the terminal, and below 60 columns the counts and the top item only.
Running it on a pseudo-terminal,
on a scratch ledger whose chief is the test's own process (a stub `reason-network` that logs each send),
with stub `ledger` (the real CLI),
`rex-agents` and `rex`,
and Restate at a closed port: it refuses with exit 3 and records nothing when `LEDGER_AS`,
`CLAUDECODE`,
`CODEX_THREAD_ID`,
`ANTIGRAVITY_CONVERSATION_ID` or `COS_ROLE` is set;
an ask filed on its ledger, and one on another ledger (as the count line), shows within a quarter of the minute between Restate reads;
`r`, then a reason typed at its prompt, rejects the top ask through `cos decide`'s code: the decision event is the human's, the chief gets the answer over Reason, the pane shows the queue empty and stays open, and `q` closes it with exit 0.
