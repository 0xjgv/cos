`tests/test_change.py`: a change's key and state, pure, with no `gh` and no Restate.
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
`changes_on_head` is one boolean, from each reviewer's latest opinion on the head, else the review decision, and drives `changes-requested`.
`prstate.derive(facts, prior, now)`, its prior `prstate.prior(last, no_checks)`, what the PR object keeps: a head with no checks waits `NO_CHECKS_S` from its first read so (no wait), still waits a second before, is ready at it, waits again at a new head, and a head with checks waits not;
the wait is the object's own whatever its last read (none, an earlier build's with no sha, a closed read of another head, a merged read), resuming at the open head it waited on, while a last read's `no_checks_since` is no wait and a wait on another head starts over;
a lifecycle-only last read (no sha) carries no `flags_since`;
only checks GitHub never started for billing (`BLOCKED`) count as none;
the grace is an open change's alone (merged and closed, past a wait on their head: `close`, not ready, and no `no_checks_since`);
the grace changes no `wake_key`, of a clean, a conflicting and a threaded head;
`flags_since` is kept while one head stays flagged, more flags included, and starts over at a new head, at flags new on a clean head and for an earlier build's read with none;
none with no flags.
`change.read` gives the state the PR object's observe stores, but for its `read_at`, from the same facts, prior (last read and wait) and clock, `viewer` included, for a green, a no-checks, a conflicting and a merged PR, passing its `timeout` to `gh`;
a partial reply keeps each PR that parsed, None for a null one and for one `github_facts` cannot parse, which stderr names;
a node with a head but no lifecycle reads None from `prstate.states` and from `change.read`, which stderr names, the other keys kept;
`change.read` derives from a source's facts alone, so an old flag age or wait the source's facts carry on a clean head derives no `flags_since` or `no_checks_since`;
a branch's read takes the first of its PRs that reads open at a head, past one with no lifecycle, another state, an empty head or a head that is no string, and None when none does;
`prstate.states` reads a PR in capitals through the real `cos-gh` (a stub `gh` behind `COS_GH_BIN`) with its owner's account (`auth token --user o`), its state kept under the spelling asked;
as `cos.bin.prstate`, with an unrelated top-level `keys` module loaded, `prstate.states` still reads a PR;
a batch of a PR and a compare key whose `land` cannot load, or whose `land.facts` raises, reads the PR and None for the compare key, named on stderr with the cause (`prstate: <key>: <error>`);
with no repo enrolled, a compare key reads None with nothing asked of GitHub, one whose branch spells a PR's URL too, each named on stderr, and a failed read None;
a key is read by its kind as a whole: a PR URL in capitals asks for that PR, and a tree URL for its branch's open PRs whatever the branch holds;
its default clock is read once the facts are (a read that ends past the wait is ready), an explicit `now` kept.
`python3 change.py read` of no change key exits 1 with one stderr line saying so, and of a compare key with no repo enrolled exits 1, its stderr naming why `land.facts` read none, then `change: no read of <key>`, both printing nothing;
`python3 change.py key` prints a URL's change key, and exits 1 with one stderr line for no change key, malformed `COS_NO_CHECKS_S`, `COS_POLL_S` and `COS_SETTLE_MAX_MIN` included.
`Read` runs with a state root and home of its own, empty, and no `LEDGER_DIR`;
`CallerState` runs its two unenrolled compare-key cases under a caller whose state root, named by `COS_STATE` and then by `LEDGER_DIR`'s parent as a lead's is, enrolls the cos repo with the ledger the key names: both pass and that state root gains no `land/`.
`LandRead`: a compare key read in this process through `land.facts`, against `tests/test_land.py`'s fixture (a bare remote enrolled by a `file://` URL in a temp `machine.json`, the ledger shim), each read adding nothing to the stub `gh`'s log while `prstate.gh` fails the test if called.
Its facts: `OPEN` at the branch's tip, `number` null, the key as `url`, the default branch's tip as `base_sha` and `base_oid`, `0xjgv/cos`, the task's title, `REVIEW_REQUIRED` and never ready, its diff and its committer date.
An approved head in `main` with a newer tip on its branch reads `OPEN`, and `MERGED` once that tip is in `main`, `merged_at` and `merged_by` empty.
A head `cos land` pushed reads `MERGED` by `cos land` at its `land_<q>` write, one another session pushed (`landed <H>`) merged by nobody, and a dropped task's tip `CLOSED` until it is in `main`.
Over a conflicting and a clean change, with no record of the task's check, a failing one and a passing one, `conflict` and `ci-failed` are the only flags: `EXPECTED` with no record (`CI running`, and no grace past `NO_CHECKS_S`), `FAILURE` and `SUCCESS`.
A read that fails is None, named on stderr, and spares the other keys: a missing branch, a key of another base, ledger or repo, a failed fetch, a remote that hangs past `change.read`'s timeout (1 s, ended in under 30), an unreadable ledger, an unreadable remote and no repo enrolled.
With no clone, a read while a pass holds the land lock is None and installs nothing, the next installs it, and no read leaves a ref of its own.
A read where git cannot say whether the tip is in the default branch (`merge-base --is-ancestor` exiting 128) or whether the clone holds a commit (`cat-file` exiting 128) is None, named on stderr with git's error, never `OPEN`.
As `cos.bin.prstate`, with `cos/bin` on no path the caller set, `change.read` reads a compare key, and `cos pr <task>` prints its task's land change.
The live read (`change.read`) and the durable one (`prstate.states`' facts derived as `PR.observe` derives them) give one state from the same facts, prior and clock, for a clean, a conflicting and a merged change, and `python3 change.py read <compare key>` prints a clean change's state.
