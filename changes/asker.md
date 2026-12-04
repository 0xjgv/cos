Your decisions reach you through the asker,
`cos asker`: a Claude Code session of its own per ledger,
on Sonnet with Remote Control on (named `<ledger> decisions`),
that asks each decision waiting on you,
an ask or a ready PR,
in Claude Code's question dialog,
one at a time and with no timeout,
so it shows on your phone too.
In Rex, `cos chief` opens it beside the chief, below the side pane, for a chief on any harness, unless the ledger's asker runs (`<ledger>/asker.json`); `cos asker` with `LEDGER_DIR` set starts it anywhere, and a second one is refused while the first runs.
While the chief runs in a Rex pane, `cos revive --auto` reopens the asker there once it is gone, a pane closed by hand included, with a lead's backoff and its pop-up after three reopens in an hour.
It loops on `cos asker --wait`, which blocks with no model turn until a decision waits that it has not asked and prints its question; its hooks let through only cos's questions, exactly as given, with no answers the model filled in, and record your answers as `cos decide` would.
An approve that merges (`cos decide`, `cos queue --next` and `--serve`, `cos side` and the asker) reads the PR's base and head on GitHub right before the merge,
with the merge method,
and records nothing when either is not the one cos read,
or when cos read no base at that head (a `cos watch` PR's base comes from its last read).
The chief no longer asks you anything: `cos chief` launches Claude Code with `AskUserQuestion` disallowed, so its turn, and every lead waiting on it, never waits on you, and your answer to its own task-less ask reaches it over Reason.
`cos chief`'s own options to Claude Code (that one, its settings and hooks, its terms) go before a `--` you pass, after which Claude Code reads no option.
`ledger decide --dialog` now records only from under the process `asker.json` records, not `chief.json`'s, and only while the asker's answer hook records that call; a tagged question in any other session is denied.
Gone with the chief's dialog: the decisions its prompt hook handed it, the hold while its leads waited on it, the `PermissionRequest` hook 0.16.0 added to close a dialog left unanswered after `COS_ASK_MIN` minutes, and `asks` in `chief.json`.
Gone too from 0.17.0: the chief's overdue questions (`COS_ASK_AFTER_MIN`), the doorbell beside a Claude Code chief (`COS_BELL_MIN`), `overdue` in `chief.json` and the `closes HH:MM` stamp on a chief's question;
`cos side` still lists every ledger's waiting decisions and marks one waiting 15 minutes or more.
The side pane decides whether or not an asker runs, so a dismissed or interrupted asker never leaves you without a way to decide.
A chief started before this build keeps its old hooks until its next `cos chief`: cos denies the questions it would ask, so its decisions wait for the asker; start one with `cos asker` meanwhile.
A chief dialog left open across the update records nothing when answered: answer or close open chief dialogs before updating, then restart the chief.
Stale sessions and Account failover do not move the asker; once it exits, `cos chief` and the reopen start it on the account it ran on, which `asker.json` records (with `CLAUDE_CONFIG_DIR` unset for the default account), whatever the chief's harness or the pane's shell sets.
