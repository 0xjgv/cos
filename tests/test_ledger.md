`tests/test_ledger.py`: ledger's verbs run through `cos.ledger.cli.main` in a fresh interpreter on a temp repo: task lifecycle and checked transitions,
`wait_for` naming a live other task,
field clears,
`set --if` (conditions on state, lead, title and fields, an empty value as unset, a failed one writing nothing),
inbox routing and answers returned once,
the `head:` line,
the removed `--wait`,
`--timeout` and `--after` refused,
a task blocked from review and unblocked back to review leaving `reworks` at 0,
`LEDGER_DIR` (bad dirs refused),
bad names,
a torn tail repaired and a sequence gap refused,
the SessionStart hook,
`stats` (requests left out),
`recall` of tagged notes,
`ask --key` (an open item reused, conflicts refused, six concurrent processes opening one item),
an event that is not v3 refused with its line and seq,
the removed `remind` refused as an unknown verb,
an old `remind` event in the log still loading (no `reminders` on the board, `show` rendering it),
`decide` (`--tell` opening the asker's item keyed `decision:<id>#<seq>` in the same write, refused alone or with a bad name;
a `decision` event with `by: human` and `via: terminal` that moves no state, `--answer` answering its item under the same lock, a closed item, a missing reason, an unknown task and any agent marker (`ANTIGRAVITY_CONVERSATION_ID` and `COS_ROLE` too) refused with nothing written, `show` rendering it;
with `tests/fixtures/bin/ps` first on `PATH`, `claude`, `codex` or `agy` among its parents with the markers unset or empty, or no terminal, refused with `not_human` and nothing written, the Claude desktop app (`Claude`) not;
`--dialog <tool_use_id>`, under `claude` with no terminal and the chief's markers set, recording with `via: dialog` only an item a call cleared in `<ledger>/asks/` asked (a torn state file skipped), and only under the `claude` `chief.json` records;
refusing without naming the flag another call, an empty one or none, an item the call did not ask, no `chief.json`, and a caller under another `claude` (a lead's, the fixture's `FAKE_PS_AGENT_PID`);
`--standing` refused with `not_human` for a lead (`LEDGER_AS`),
no terminal or a `claude` parent,
refused with `bad_standing` but on an approve of a ready item with a 40-hex `--sha` (not `HEAD`, 7 characters or upper case),
`--pr` and a `--base` that is not empty,
`--base` refused without `--standing` and `--pr` on an ask,
recorded as `standing: true` with its `pr` and `base` and shown as `decision approve standing`,
and holding no head: a plain approve at its head records,
and a second standing one there is `decided`;
a head decided before a standing approval refused still, and before that approval's lapse (`standing-lapsed:<seq>:`) taking one decision more, then `decided`;
a PR's decisions keyed by its task and URL from its ready row or its stalled one (a stalled row's reject at a head deciding its ready row there),
a lapse reopening the stalled row's head,
another PR's decisions its own,
its owner and repo in capitals naming the same PR (`decided`),
and a lapse of another PR's approval reopening none of its heads;
a PR URL with a query, a fragment holding another PR's URL, a path past the number, a trailing slash, `http` or a leading zero refused by `ledger decide --standing` and `ledger set` with `bad_pr` and nothing written, and `https://github.com/o/r/pull/1` or an empty one set;
refused with `not_listed` and nothing written for a PR whose repo the `machine.json` beside the ledger does not list (none written, another repo) and for a Corgea repo (owner or name corgea, `juangaitanv/corgea` and `Corgea/fusion` among them) listed in any case,
and recorded once it lists the repo in another case),
and `ledger update` pointing at cos.
Requests: `ledger request` files task `req-<seq>` with no lead, its text verbatim in `text`, its first line cut to 80 characters as the title and `from: human`, or `from: chief` with `--promise`;
`-` as the text reads it from stdin, whole past any argv limit (2.7 MB);
empty text and a hand-made `req-<n>` ID are refused;
`--key` returns the request that already has the key, closed or not, with `existing: true`, and six concurrent processes with one key file one;
`set <task> request=<R>` is refused unless R is another task filed by `ledger request`,
neither done nor dropped (until reopened),
and the task is no request,
`wait_for=<R>` is refused,
`kind=request` is set only by `ledger request` and kept,
and a request moves todo to done directly but never to review.
A request's status and owners are derived, never written.
An explicit close stands with no owner, then an open ask waits on whom it asks, then a live child works for its lead (its ID without one), then a reopened request or one with no done child task is the chief's (an answered ask alone hands it back), else it is done.
`ledger board` keeps requests out of `tasks` and lists the open ones (all with `--all`) under `requests`, each `owner` a list, and in a `requests:` block grouped by owner.
