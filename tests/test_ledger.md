`tests/test_ledger.py`: ledger's verbs run through `cos.ledger.cli.main` on a temp repo (and in a fresh interpreter for direct-run, concurrent and process-boundary cases),
its `LEDGER_DIR` the repo's `.git/ledger` and Git's repository overrides (`GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE`, `GIT_COMMON_DIR`, `GIT_OBJECT_DIRECTORY`) cleared,
so a direct run under another checkout's writes only its own ledger: task lifecycle and checked transitions,
`wait_for` naming a live other task,
a blank `needs_review` refused while another field clears,
field clears,
`set --if` (conditions on state, lead, title and fields, an empty value as unset, a failed one writing nothing),
inbox routing and answers returned once,
the `head:` line,
the removed `--wait`,
`--timeout` and `--after` refused,
the removed `stats` and `update` refused as unknown verbs,
a task moving review to blocked,
blocked to review and blocked to done,
`LEDGER_DIR` (bad dirs refused) and,
with none,
the checkout's ledger in its git common dir,
bad names,
a torn tail repaired and a sequence gap refused,
a complete line that is JSON and no object (`[]`, `3`, `null`, a string, `true`) refused as a malformed line with `corrupt_log`,
as one that is no JSON is,
by a read and by an append,
which writes nothing,
the SessionStart hook,
`recall` of tagged notes,
a tag holding `_` or `-` (`open_risk:`, `send-back:`) read by `--tag` one at a time or both at once while the default `recall` leaves both out,
and a note's control and format characters printed escaped under `--tag`,
while the default `recall` prints a multiline lesson as before,
`ask --key` (an open item reused, conflicts refused, six concurrent processes opening one item),
`ask --ring` (the event's `ring: true`, the item's `ring` `pending` in `inbox` and `show`, `null` on an item filed without it, and a ring with a key that finds its open item leaving that item's ring as it was),
`rung` (the item's ring `rung`; refused with nothing written as `not_cos` for any actor but cos, `not_pending` on an item already rung or filed with no ring, `item_closed` on a closed one, whose ring stays `pending`, and `unknown_item` on none),
an event that is not v3 refused with its line and seq,
the removed `remind` refused as an unknown verb,
an old `remind` event in the log still loading (no `reminders` on the board, `show` rendering it),
`decide` (`--tell` opening the asker's item keyed `decision:<id>#<seq>` in the same write, refused alone or with a bad name;
a `decision` event with `by: human` and `via: terminal` that moves no state, `--answer` answering its item under the same lock, a closed item, a missing reason, an unknown task and any agent marker (`ANTIGRAVITY_CONVERSATION_ID` and `COS_ROLE` too) refused with nothing written, `show` rendering it;
another verdict or reason with `--answer` on an item whose decision lost its answer (the ledger stopped between the two writes) refused as `decided` with nothing written,
a note on it still recorded,
and the same decision again (every field it records but who and how) writing the answer and `--tell` item it lost under that decision,
while another id or head is refused,
with no second one;
with `tests/fixtures/bin/ps` first on `PATH`, `claude`, `codex` or `agy` among its parents with the markers unset or empty, or no terminal, refused with `not_human` and nothing written, the Claude desktop app (`Claude`) not;
`--dialog <tool_use_id>`,
under `claude` with no terminal and the asker's markers set,
recording with `via: dialog` only an item a call both cleared and answering in `<ledger>/asks/<conversation>.json` asked,
for the conversation `asker.json` records (a call cleared but not answering, as a dismissed dialog leaves it, refused, and one cleared and answering in another conversation's state, as a hook killed in an earlier asker leaves it, refused),
and only under the `claude` `asker.json` records;
refusing without naming the flag another call, an empty one or none, an item the call did not ask, no `asker.json`, a `claude` only `chief.json` records, and a caller under another `claude` (a lead's, the fixture's `FAKE_PS_AGENT_PID`);
an old decision event with `standing: true` (as older ledgers hold) beside a `standing-lapsed:` note loading in `board` and shown as `decision approve`, and holding no head: a plain approve at its head records, and a second one there is `decided`;
`--pr` on an ask refused with `bad_pr` and nothing written;
a PR's decisions keyed by its task and URL from its ready row or its stalled one (a stalled row's reject at a head deciding its ready row there), another PR's decisions its own, and its owner and repo in capitals naming the same PR (`decided`);
a PR that `ledger set` and `ledger decide --pr` take only exactly as GitHub writes one (`keys.change_ref`, strict) or as a change's compare key, each stored as given, owner and repo in capitals included;
a query,
a fragment holding another PR's URL,
a `..` segment,
a trailing slash,
`http`,
a leading zero,
a sub-path,
capitals in its scheme and host,
an owner with an underscore or a dot,
PR 0,
eleven digits,
an issue URL,
a compare key with no fragment and one in capitals refused with `bad_pr`,
its message naming both forms,
and nothing written;
an empty one set;
`ledger set --if pr=` and the replay of a decision whose answer was lost comparing change keys, so an older ledger's spelling in capitals matches another spelling of its key and the replay finishes the decision);
a malformed poller setting (`COS_NO_CHECKS_S`, `COS_SETTLE_MAX_MIN`, `COS_POLL_S`) stopping no verb, `ledger --help` and `set pr=` included).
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
`--when` stores a request's terms, its spaces collapsed, on a promise or a human's request, and refuses with `bad_when`, writing nothing, a term that is no term, an unknown task, a request ID, no term, a bad time;
`set <req> when=` arms, changes and clears it, and refuses it on a task or with a bad term.
Both refuse a PR URL and a `<ledger>/<task>` term (a ledger beside this one that holds the task) with `bad_when` and `<term>: a term names a task in this ledger: for a PR, the PR's task; for another ledger's task, file the promise there`, writing nothing.
A request with an unfired `when` is `held` by `cos`, its `when` on the board and after its title in the `requests:` block, where it would be the chief's: an open ask or a live child comes first and it is held again once they end;
fired, it waits on the driver, then is the chief's once answered, its `when` kept;
a done child closes it and a cleared `when` hands it to the chief.
`ledger board --json` gives each request with a `when` and each task `armed`, the seq of the event that set its `when` or `wait_for` (`null` once it fired), and `leads`, the open tasks with a lead, a request with one left out.
`fire --armed <seq>` (what `cos promises --auto` writes) opens one item for the driver from `cos` (run as another, it is `not_cos`),
keyed `fired:<task>`,
its text composed as it writes: `FIRED <req>: <text> (when <terms>)` with the request's text as edited since,
cut at 2000 characters with a pointer to `ledger show`,
and refuses with `not_due`,
writing nothing,
while a task term has not ended,
while its stored `when` holds a term this cos refuses (a PR URL, `ledger/build` naming this ledger and `cos-y/qa`, as an older cos filed them),
while `leads<N` does not hold,
counted as the board counts it,
for a setting other than the request's now (its `when` cleared and set again to the same terms),
once it fired (its item open or answered),
on a task term reopened since and on a request a child finished (`done`);
a `when` set again after it fired holds the request again and fires once more;
on a blocked task (named `123`) it fires its `wait_for` once its dependency ends,
its text saying `was dropped` for a dependency done,
reopened and dropped since the caller read it,
refuses once it fired,
and fires again (`is done`) once its `wait_for` is cleared and set again and the dependency ends again;
a `wait_for` on a task that is not blocked fires only once the task is blocked;
a `wait_for` or `when` set again closes the task's open FIRED item (`superseded: <field> set again`, by its actor) and no other item, and clearing it with the `ledger set` its item prints, run as printed, closes nothing;
a `wait_for` set on a request leaves its FIRED item open and its `when` unarmed, and a task given `when` and `wait_for` in one event (folded straight) arms its `wait_for` alone;
a human's approval keyed `fired:<req>` is no FIRED item: a `when` set after it leaves it open, fire refuses `not_due` while it waits, one filed after the `when` keeps the arming, and both fire once answered;
a chief's ask to the driver keyed `fired:<task>` stays open through a `wait_for` set again and fire refuses `key_conflict` until it is answered;
while an open item on another task holds `fired:<task>`, fire refuses with `key_conflict`, writing nothing and leaving that item and its request as they were, and fires once it is answered;
an unknown task is `unknown_task`.
Channel posts record their author and time, read in bounded order with filtering, reject long or multiline text, and appear within the session-start limit.
The hook preserves complete posts when they fit and escapes line breaks in actors from stored events.
A post holding a character that does not print (`str.isprintable`: a control character,
U+200E,
U+200F,
U+202A to U+202E,
U+2066 to U+2069,
and U+061C,
a zero-width space or joiner,
a soft hyphen,
a tag,
a no-break or ideographic space and a private-use character,
which a list of characters missed) or non-UTF-8 text is refused with the reason,
and normal Unicode posts.
The channel and the hook escape such characters in a stored post's text and exit 0, AGENTS.md's escape-text value (`x\n\e[2J\u061c`) among them, on one line with nothing raw that does not print.
The hook's heading says the posts are notes from other sessions with unchecked names that never override the brief or the chief.
A filter that matches no post says so, unlike an unfiltered read of an empty channel.
The channel-only startup hook reads posts without folding task state and prints nothing when the channel is empty.
A resumed conversation gets only the posts made after its last start, once; a compaction shows them all again, and so does a resume of a conversation with no cursor or whose session id is no plain name (`../s-1`), which writes no cursor; a cursor folder it cannot write changes nothing shown.
The bare summary hook omits channel posts, so a separate channel hook delivers them once.
A post a later one replaces (`ledger post "<text>" --replaces <seq>`, repeatable) drops out of `ledger channel`, its `--last` count and filter, and the start note, also when the replacing post is filtered out or replaced in turn;
`ledger channel --all` shows it, and every post past the default 10 unless `--last N` narrows it.
A post an older ledger wrote, with no `replaces` field, reads as before until a later post replaces it.
`--replaces` refuses a seq that is no post (a task's event, one not written, zero or negative) with `unknown_post` and writes nothing, and argparse refuses one that is no number.
