`tests/test_change.py`: a change's key and state, pure, with no `gh`.
`keys.change_key` and `change_ref`, the one parser of a change's key: a PR URL in each spelling a reader takes (capitals, a trailing `/`, a query, a fragment, one holding another PR's URL, a sub-path, leading zeros up to 20 digits) has one key, owner and repo in lowercase, with its parts;
a key an earlier build's parser took (an underscore or a dot in its owner, 20 digits) has its key still;
a compare key (`https://github.com/<owner>/<repo>/compare/<base>...<branch>#<ledger>/<task>`) is its own key, base and branch keeping their case, with its six parts, a nested ref git takes (`topic/sub.lockx`, `a/b.c/d`) included.
Both refuse a value that is no string, `http`, no scheme, a trailing space, PR 0, 21 digits, an owner outside `[\w.-]`, a `.` or `..` segment anywhere (`%2E%2e` too), and an issue, tree or GitLab URL.
They refuse a compare key that is not canonical (owner or repo in capitals), has no fragment or more after it, or names a task or ledger outside the ledger's names.
They refuse a base or branch with `..`,
a trailing `.`,
a character outside `[A-Za-z0-9._/-]`,
a `/`-separated part that is empty,
starts with `.` or `-`,
or ends in `.lock` (`topic/./sub`, `topic/.draft/sub`, `topic/archive.lock`, `-topic`, `feat/-x`),
or that is `HEAD` (`feat/HEAD` and `HEADx` kept).
They refuse, strict or not, a URL holding a backslash, which a browser reads as `/` (`/pull/12\..\13`), in its path, query or a compare key's ref.
With `strict`, `change_ref` takes a PR URL exactly as GitHub writes one and a compare key, and refuses every other spelling a reader takes (capitals in its scheme and host, a trailing `/`, a query, a fragment, a sub-path, a leading zero, an owner with an underscore or a dot).
`prstate.github_facts`, the GitHub source of a change's facts, returns exactly `FACTS` (the test PR 2's land source reuses) for an open, a merged and a bare open node, `number` None for one with none;
its thread,
reply and comment bodies are each the comment's first line that shows anything (`first_line`: a line ends at `\r`, a form feed or U+2028 as at `\n`),
with escape sequences and characters that do not print dropped,
whitespace runs one space,
cut to 200 characters,
AGENTS.md's escape-text value among the cases;
so `cos pr` (`show`), the WAKE packet and `cos board` (`board_rows`, the recent rows too) print a PR whose title, thread, reply and comment hold ESC, a bell, bidirectional marks, U+2028 and a `\r\n` exactly as they print its plain twin, whose lines the test spells out;
`prstate.check_facts`,
the one check of facts,
returns them as `FACTS` alone,
and refuses (`ValueError`) facts with no lifecycle (state None or not one of `PR_STATES`),
no head (sha None or empty),
a missing fact or no object,
so `github_facts` refuses a node with a head but no lifecycle,
or with an empty head;
facts carrying derived fields and other keys (`ready`, `flags`, an old `no_checks_since` on a head with checks, a `flags_since` with no flags, `read_at`, `viewer`) pass as the facts alone, and `derive` makes none of those fields from them;
the state holds each fact by its name;
`base_oid` is GitHub's `baseRefOid` and `base_sha` the base branch's head;
`changes_on_head` is one boolean, from each reviewer's latest opinion on the head, else the review decision, and drives `changes-requested`;
the status cos posts (a context named `cos`) counts toward no check nor `totalCount`: failing beside a passing check it leaves the rollup `SUCCESS`,
no failed check,
no `ci-failed` flag and the PR ready,
beside a running one `PENDING`,
while a failing `lint` status beside it,
or beside a passing `cos`,
still fails.
`prstate.derive(facts, prior, now)`, its prior `prstate.prior(last, no_checks)`, what the PR object keeps: a head with no checks waits `NO_CHECKS_S` from its first read so (no wait), still waits a second before, is ready at it, waits again at a new head, and a head with checks waits not;
the wait is the object's own whatever its last read (none, an earlier build's with no sha, a closed read of another head, a merged read), resuming at the open head it waited on, while a last read's `no_checks_since` is no wait and a wait on another head starts over;
a lifecycle-only last read (no sha) carries no `flags_since`;
only checks GitHub never started for billing (`BLOCKED`) count as none;
the grace is an open change's alone (merged and closed, past a wait on their head: `close`, not ready, and no `no_checks_since`);
the grace changes no `wake_key`, of a clean, a conflicting and a threaded head;
`flags_since` is kept while one head stays flagged, more flags included, and starts over at a new head, at flags new on a clean head and for an earlier build's read with none;
none with no flags.
Its `wake_key` (`WakeKey`): a failed check's key holds `/ci:` and 12 hex digits (its last part with no comment to answer),
the same for a read of the same failed run again,
another for a run that failed again at the same head (its job's URL new) and for a second check,
with no URL,
failing beside it;
a last read stored under the key an earlier build wrote for the same state (no `ci:` part) keeps that key on the upgrade's first read and each read after,
a run that fails again then takes a key in today's form,
a stored key of another state of the head is not kept,
nor one beside a lifecycle-only last read or one that is no string;
a clean, a threaded and a conflicting head with no failed check keep the keys every build wrote.
`change.read` gives the state the PR object's observe stores, but for its `read_at`, from the same facts, prior (last read and wait) and clock, `viewer` included, for a green, a no-checks, a conflicting and a merged PR, passing its `timeout` to `gh`;
a partial reply keeps each PR that parsed, None for a null one and for one `github_facts` cannot parse, which stderr names;
a PR whose error GitHub's reply names (its path starting at the PR's alias, the PR's rollup and threads null in a node that reads whole beside them, which read as facts are no flags and ready after the no-checks wait) is unread from `prstate.read`,
`prstate.states` and `change.read`,
with the first error's type and message as its cause,
while the PRs before and after it in the batch are read;
a repository and a PR GitHub cannot find (a null alias, a null `pullRequest`) are unread with their errors, a message cut at its first line;
a null `pullRequest`, a node that does not parse and a missing alias, of a PR and of a branch, each say why with no error naming them, and a branch with no open PR reads None with no failure;
an error that names no PR of the batch (no path, an empty one, the viewer's, an alias the batch has not) leaves the batch unread with its text in one call;
a batch that printed no GraphQL reply (a timeout, text that is no JSON, a REST error body, a JSON list), a rate limit by its type or by its message, and a reply whose `data` is null each leave it unread with the cause in one call, as does a `gh` that returns nothing;
a query GitHub refused whole (errors, no `data`) is read again one PR per call, the refused one unread with GitHub's message and the others read, and a single PR refused costs its one call;
`prstate.gh` through the real `cos-gh` and a stub `gh`: stdout for a call that works,
None for one that fails,
and with `check` a `Failed` saying `gh exited <status>: <the last line of its stderr>` (`no output` for none) with the stdout kept,
`gh timed out after <n> s`,
and `gh could not start: <the error>`;
under `LC_ALL=C` with Python's UTF-8 mode off, `prstate.gh` reads a stub `gh`'s UTF-8 `café` as `café`;
a node with a head but no lifecycle reads None from `prstate.states` and from `change.read`, which stderr names, the other keys kept;
`change.read` derives from a source's facts alone, so an old flag age or wait the source's facts carry on a clean head derives no `flags_since` or `no_checks_since`;
a branch's read takes the first of its PRs that reads open at a head, past one with no lifecycle, another state, an empty head or a head that is no string, and None when none does;
`prstate.states` reads a PR in capitals through the real `cos-gh` (a stub `gh` behind `COS_GH_BIN`) with its owner's account (`auth token --user o`), its state kept under the spelling asked;
as `cos.bin.prstate`, with an unrelated top-level `keys` module loaded, `prstate.states` still reads a PR;
a compare key reads None with nothing asked of GitHub, one whose branch spells a PR's URL too, and a failed read None;
a key is read by its kind as a whole: a PR URL in capitals asks for that PR, and a tree URL for its branch's open PRs whatever the branch holds;
its default clock is read once the facts are (a read that ends past the wait is ready), an explicit `now` kept.
`python3 change.py read` of a compare key or of no change key exits 1 with one stderr line saying which and prints nothing;
`prstate.log_tail`,
through a patched `gh` it calls with `check`: a failed job's log longer than its budget opens with `(<n> earlier lines cut; gh run view … prints them)` and keeps the last lines in the budget,
while a budget of one keeps the last line alone,
a log `gh` could not read is the one line `(log not read: <why>; run gh run view …)`,
its cause shown on one line with no escape sequence,
and a short or empty log comes back whole;
the WAKE packet spends one budget across its failed checks, the marker counted in it.
