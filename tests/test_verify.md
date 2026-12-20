`tests/test_verify.py`: `cos verify` and `cos evidence` (`cos/bin/verify.py`, run as cos runs it, under its shebang's `python3`, from a temp dir of the caller's own).
`Verify` runs `cos verify` on a scratch repo: a bare `origin` whose `main` holds this checkout's `scripts/test.py`,
a Makefile whose `test:` runs it,
`tests/a.sh` and `tests/test_b.py` with two `TestCase` classes,
the lead's worktree a clone on a branch,
`ledger` a stub showing task `a` (`check: make test`),
but none under a `GIT_DIR`,
where a ledger with no `LEDGER_DIR` is that other repo's,
`gh` a stub that reads no PR,
so no run posts a status,
`COS_STATE` and `HOME` in a temp dir;
it reads a record with `verify.checked` in this process.
A good head passes: its record at `<COS_STATE>/verify/<sha>.json` names that SHA, `origin/main`'s tip as the base and the merge-base, `main` as the default branch, the head itself as `merged` (it holds the tip), `0.0.0@` as the verifier, exit 0, no why, and `units` and `skipped` null;
its log, `<sha>.<UTC time>-<pid>.log`, holds the run's `ok` lines;
its worktrees and the `refs/cos-verify/` ref it fetched the base into are gone, the lead's worktree is clean and its fetch wrote the lead no `FETCH_HEAD`;
its `<sha>.running` marker stays;
`checked` passes that SHA and command, and says `no record` for a later commit and `for another command` for another command.
A unit the head breaks fails with `the check exited 2`.
The check runs on the head merged onto main's tip: with `tests/c.sh` new on main after the lead branched,
an unrelated head passes,
its record naming main's new tip as the base,
`main`,
the branch point as the merge-base and as `merged` a commit whose parents are the tip and the head,
in that order,
as GitHub merges the head into main;
`c.sh` ran, a rerun makes the same merge, and `checked` passes.
A head that adds `tests/d.sh`, which reads `tests/a.sh`'s text, fails once main changes that text, though each passes alone: `the check exited 2`; merged with main and fixed, it passes, `merged` the head.
A head and main that each append to `tests/test_b.py` conflict: the head fails `conflicts with main@<tip7>: tests/test_b.py` with no check run, its record's `merged`, `exit`, `log`, `units` and `skipped` null, no log written, and `checked` reads the conflict.
With `u.txt` set `merge=union` on both sides, main and the head each add a line after its first: a check that wants main's line before the head's, and the tip as `HEAD^1`, passes, `merged`'s parents the tip, then the head.
A head that alone marks `tests/test_b.py` `merge=union` in `.gitattributes`, each side appending to it, fails `conflicts with main@<tip7>: tests/test_b.py` all the same: the merge reads the tip's attributes, not the lead's checkout's.
The merge's author and committer date is a second after its newer parent's committer date: `2000000001` under a tip dated `2000000000` and a head dated now, then `2100000001` under a head dated `2100000000`.
A head that passed,
rerun once main edits `café.txt`'s one line,
which the head edited too,
fails under `LC_ALL=C` with Python's UTF-8 mode off (`PYTHONUTF8=0`),
whose ASCII cannot decode git's path bytes: its stdout escapes what that locale cannot print (`conflicts with main@<tip7>: caf\xe9.txt`),
its stderr is empty,
and its record and `checked` read `conflicts with main@<tip7>: café.txt`.
In that locale, a lead's worktree whose path git prints in bytes the locale cannot decode (`café` on macOS, `caf` and the byte `\xff` on Linux) passes, `.cos/` added to its own repo's `info/exclude`, and no folder beside it spelled another way appears.
A head that merged main's tip runs alone, `merged` the head; once main takes the head and moves on with `tests/d.sh`, what lands is main's tip, so the check runs there, `merged` the tip and `d.sh` in its log.
A check that rewrites a tracked file and then runs every unit fails `the check changed tracked files`; one that checks out `HEAD^` first fails `the check moved HEAD from <sha7> to <parent7>`.
A head that passed, rerun once its check puts the checkout on an orphan branch and fails, fails `the check exited 2` then `could not read the checkout after the check: git rev-parse --verify failed: fatal: Needed a single revision`, `checked` reading the failure and no worktree left.
A head that passed,
rerun once its check exits 2,
with the `git status` after the check failing to start (`EAGAIN`, injected into cos verify's own process),
fails `the check exited 2` then `could not read the checkout after the check: [Errno <EAGAIN>] Resource temporarily unavailable`,
`checked` reading the failure.
Run with `GIT_INDEX_FILE` naming a copy of the lead's index, a head passes and that index still reads the lead clean;
run with `GIT_DIR` naming another repo, which the `ledger` stub refuses, and a `GIT_SHALLOW_FILE` listing the head, which leaves its merge-base none, it passes;
with a replace object standing the head in for a commit whose `make test` fails, the head's own commit passes.
A lead whose sparse checkout leaves `tests/` out passes, its log holding an `ok` line for each of the 3 units.
A rerun at a passing SHA interrupted by `SIGTERM` while its check runs exits 130 with `interrupted; no record written`, leaves the passing record's log as it was, `checked` still passing, and no temp file, log of its own or worktree behind.
A rerun whose check takes the temp name the record is written through (`.<sha>.json.<its parent's pid>`) fails with `IsADirectoryError`, leaving the passing record's log as it was, no log of its own, and `checked` passing.
A run interrupted by `SIGTERM` right after it renames its record into place (injected into its own process) exits 130 and leaves the log its record names, `checked` passing.
`checked` passes a record only when it is a pass throughout: one edited to exit 2 or a `why` that is not a list reads `not a consistent pass`, a `why` reads its first, and a verdict `fail`, or a first why that is empty, reads `failed`.
A marker file no run locks is no run (`no record`), even one holding pid 1, a live pid this user cannot signal;
while this test holds the marker's `flock`, `checked` says `running` and a run refuses (`a run at <sha7> is in progress`, exit 2);
once it lets go, a run passes and leaves the marker unlocked, and once this test takes it again, `checked` says `running` though the record there passed;
a record copied to another SHA's name is `for another head`.
It refuses,
exit 2,
writing no record: a dirty worktree (an edited file, or a staged name that is not UTF-8 under `core.quotePath=false`; the lead's `.cos/evidence.json` is no dirt),
a task with an empty `check` field,
a done task,
a worktree that is gone,
an unknown task (`ledger show failed: Unknown task: b`, the ledger's message),
and two tasks (the usage line).
A `ledger show` that fails names its cause,
`ledger show failed: <why>`,
both in `cos verify` (exit 2) and in `cos evidence` (exit 1): the message of its JSON error on stderr,
where the ledger prints it (a corrupt log's, a control character in it escaped),
else on stdout,
else its stderr's last line,
else its exit,
the stubs printing an unknown task's error on stderr as the ledger does;
a task of no lead is refused,
each by one rule alone: the chief's own (`lead` null, as `ledger new` with no `--lead` makes it) as `not a lead's task`,
and a request the chief gave a lead (`fields.kind` `request`) as `a request, not a lead's task`,
with the check,
worktree and PR fields that would let it run (the chief's own task, run, would record a pass),
and `cos verify` writes no record;
`cos evidence` refuses each in the same words, while the task with its lead passes.
A head main already holds runs on main's tip: main takes the head, then adds a failing unit, and the record names the tip as `merged` and fails on that unit.
The proof cases run task `a` as `cos start` now makes it (`evidence_shape=2`, check `true`), its `evidence` field naming the lead's `.cos/evidence.json`, which lists the criteria at the head.
After the check, in the merged checkout (where `tests/c.sh`, new on main, is), each criterion runs and is recorded: its command, `tests` (`[]`), exit and its output's last 20 lines;
a criterion whose command is the check takes the check's run (`the check's run`, no second run in the log);
a claimed one (`run: false`) is copied with the lead's exit and output;
the log holds `### proof 1 at the head: <command>`, the command's newline escaped, and its output.
A proof that exits non-zero fails `proof 1 (exits): exited 3`;
one that names the lead's worktree fails unrun,
though it would pass,
`proof 2 (reads the lead's worktree): names the lead's worktree <wt>, which the merged checkout lacks: write it to run in a clean checkout, or mark it run: false`,
recorded with exit null,
tail `not run: it names the lead's worktree` and `wall_s` 0,
while one that names a sibling path it begins (`<wt>-old`) runs and passes;
one that names `.cos/` and fails adds ` (it names .cos/, which the merged checkout lacks: ...)`;
one that moves HEAD fails `proof 4 (moves) moved HEAD from <sha7> to <parent7>` and no later proof runs;
one that writes a tracked file fails `proof 1 (writes) changed tracked files`;
`checked` reads the first.
With `verify.PROOF_S` set to 1 in cos verify's own process, a proof that sleeps 60 s is ended and fails `proof 1 (slow): ran past 1 s`, its exit null and its tail what it printed, and a test that sleeps 60 s on the base alone fails `proof 1 (slow on the base): ran past 1 s on the base`.
Red-green: a proof whose test the head adds, which passes once the head's `feature.txt` is there, passes at the head and goes red on the merge-base with the head's test laid over, its record's `base` holding exit 1 and `no feature`, the log `### proof 1 on the base: <command>`;
a test path the PR leaves unchanged (`tests/test_b.py is unchanged in the PR`),
`../x` and `/etc/hosts` (`is no repo-relative path`) fail it,
and a proof that runs every test file fails `proof 3 (every test): passed on the base <fork7> with its tests laid over: a: ok again`,
its own changed test alone laid over its base,
not another proof's,
which fails there;
a base run that writes a tracked file fails `proof 1 (the feature) on the base changed tracked files`, and a launcher the head adds fails `proof 2 (launched): could not run on the base (exit 127): bash: run.sh: No such file or directory`;
a test path main added and the head deletes (`tests/café.sh`),
run with `LC_ALL=C` and Python's UTF-8 mode off,
where git's message about it cannot be decoded,
publishes `proof 1 (the feature): its tests could not be laid over the base: git checkout <sha> failed: error: pathspec 'tests/caf\ufffd\ufffd.sh' did not match any file(s) known to git`.
Of two red-green proofs, the second, run on its own base checkout, sees beside it the merged checkout and that checkout alone: the first's is gone.
A test path holding a newline, which the head adds, is laid over and goes red; one holding a newline and a byte that is no UTF-8 (`\udcff` in the JSON), which the PR does not change, fails `tests/x\x0a\udcff.sh is unchanged in the PR`.
With no evidence file a task with `evidence_shape=2` fails `evidence: no evidence file <path>; write it before cos verify` and runs nothing;
so it does with no `evidence` field, the file there, `evidence: no evidence field: ledger set a evidence=.cos/evidence.json, then cos verify`, and with the file written at the head's parent, `evidence: at <parent>, head <sha7>: write it for this head`;
a task with no `evidence_shape`, whose lead started before cos ran proofs, passes with `proofs` `[]` in both cases, and copies a criterion in the older shape (`exit_code`, `output_tail`, `pass`) as claimed once its field names the file at the head;
a check that fails runs no proof.
`Marker`, `verify.checked` and `verify.claim` in this process: the first `checked` at a SHA with no marker reads `no record`, with no record handed back, and never reads the record, though a run makes the marker and publishes a pass as it would read;
while `checked` reads a failed record, a run that tries to take the marker and publish a pass cannot, so `checked` reads the failure;
a reader's shared lock, let go 0.2 s later, does not refuse a run (`claim`) that starts meanwhile.
A record an earlier cos wrote, with `units` and `skipped`, still judges: a pass passes and `verify.read` hands back its fields, and a fail reads its first why.
`Evidence`,
`EvidenceRules` and `EvidenceGit` run `cos evidence a` (`COS_INVOKED_AS=cos evidence`) on task `a`: a claude lead's task in review,
with no brief,
its worktree `<tmp>/work tree`,
`evidence_shape=2`,
its evidence file there at the PR head,
listing `suite passes`,
a criterion cos verify runs,
and `syntax`,
claimed,
`ledger` a stub showing it,
and `gh` a stub that answers `cos-gh`'s token ask for owner `o`,
lists the logins `gh auth status --hostname github.com --json hosts` prints (`someone` alone by default, so no post is made),
logs each `api -X POST` with its `GH_TOKEN`,
and reads PR 1 open at that head on a base commit.
Each case asserts the exact stdout, stderr and exit: a pass with no check prints `ok a: 2 criteria at <sha> (2 on the lead's word)`, the review's line, each consult, the rules line, `2 criteria on the lead's word: suite passes; syntax`, each `review:` place and each `unproven:` risk, exit 0;
a refusal prints each problem as `cos-evidence: a: <problem>` on stderr, exit 1.
`Evidence`: a valid file passes, `gh` reading with the owner's token;
the commit status `cos` (`verify.post`) is posted only in a repo whose owner `gh auth status` lists logged in (`state` `success`),
in any case,
either way round (a login `O` for the URL's `o`, and GitHub's URL naming `O` for a login `o`),
with no call while `o` is listed in state `error`,
as `gh api -X POST repos/o/r/statuses/<head> -f state=success -f context=cos -f description=no check · 2 claimed · no review` with the owner's token,
printing `status: posted success: <description>` after the other lines;
the same verdict again posts nothing and prints nothing about it;
a fail posts `state=failure`, described `failed: <the first problem>` cut to 139 characters with `…`, the problem on stderr and exit 1 as before;
a post `gh` refuses (an HTTP 403) prints `status: not posted: gh exited 1: <gh's last line>`, exit 0, and the next judge posts it, gh's reply a byte that is no UTF-8, read under `LC_ALL=C`;
one head in two repos the human owns (`o/r`, `o/s`) posts in each;
a status file that is a directory posts nothing and prints `status: not posted: [Errno 21] ...`, and one gh posted but whose file cannot be written (`RLIMIT_FSIZE` 0 once gh posted, in cos evidence's own process) prints `status: posted success: <description> (not kept: [Errno 27] File too large)`;
a `gh auth status` that fails prints `status: not posted: gh auth status failed: <its last stderr line>`, a control character in it escaped, and JSON of another shape prints Python's error, with no post;
a description from outside text (an evidence `pr` holding ESC, a newline and U+061C) is posted and printed escaped on one line of 139 characters;
two judges run at once post once, the second waiting on the head's status file and reading the first's post;
each consult prints, one this machine's teammate log never answered for `a` (another outcome, another asker, another teammate, a path as its name) marked `unverified`, a remote asker's `a via <sender>` counted;
consults of another shape refused.
On a task with `needs_review`, a head with no reviewer's answer is refused with the `none at <head7>` line, and so is one by the lead's family, an asker other than `a`, a model of no family (`auto`) or a `design-advisor`;
an answer at another head in a worktree that is no repo is no verdict (`could not judge the answer at <at7>: git merge-base failed`);
a `reviewer` of another family at the head passes, `independent review: reviewer th-9 (gpt-6.2-astra) at <head7>`, a torn last log line leaving it readable;
the answer behind a UTF-8 BOM, a line `cos teammate` skips too, is no answer.
A model of no family takes its harness's (`claude:`, `codex:`, `agy:gemini` in each spelling), a `reviewer-claude` reviews a codex lead, and an `agy` harness of another model names no family.
A task with no `needs_review` requires no review, though its brief holds a `review:` line: a head with none prints `independent review: not required: no needs_review on the task` and posts `no review`;
with the field a head with none is refused with the `none` line, though the brief holds no such line or is gone.
A `review_waived` field an older cos stored, set by the chief or the lead or blank, changes neither verdict.
With `done_items=3`, or `done_items=1` and 2 required skills, 2 criteria are refused as `criteria: 2 in <file>, fewer than the 3 asked: ...`, though the brief lists one item; as many as asked pass, and so do more, though the brief lists three items, and a task with no `done_items` is not counted.
A `done_items` of 0 still counts the skills, and one that is no number is refused as `done_items is <value>, not a number`.
The evidence file is judged whole from one read: one swapped in while GitHub is read is judged alone (`stale`).
The evidence SHA is 7 or more characters of the head; a stale one prints `stale: evidence at <sha>, PR head <head>`, beside a review of another shape.
An absolute evidence path is read as is.
With a `check` field it needs `cos verify`'s pass at the head: no record,
a fail,
another command,
another head and a run in progress each refuse `verify: <why>; run cos verify`,
and a pass prints `ok a: 2 criteria at <sha> (1 run, 1 on the lead's word)`,
`verify: make test passed at <head7> (<record>)`,
`ran: suite passes: bash test/x.sh` and,
after the rules,
`1 criterion on the lead's word: syntax`;
a record whose run proofs are not the evidence's runnable criteria (another command, other tests, or none, as main's records hold) refuses `verify: the record at <head7> ran other criteria than <file> lists; run cos verify`, while such a record judges a task whose one criterion is claimed.
It refuses a review of another shape, a missing file, a file that is not one JSON object (cut short, or two objects), a file lacking a field, and evidence for another PR, and takes any spelling of the task PR's key;
it refuses an old bare PR number (`change: 1 is no change key`),
a PR it cannot read (`change: no read of <pr>`),
a task lacking `evidence` or with a `worktree` that is no string,
a done task (`no open task`),
an unknown task (`ledger show failed: Unknown task: a`),
and any argument list but one task (the usage line).
A claimed criterion whose own exit is 1 never fails: it reads on the lead's word, its text escaped (`syntax\x1b[2J`).
Each criterion fits one shape: today's (`exit_code`,
`output_tail`,
`pass`,
its exit `0.0` as main read it) is refused on a task with `evidence_shape=2` as `<file> lacks pr, sha, criteria[{criterion, command, optional tests} or {criterion, command, run: false, claimed: {exit, tail}}], assumptions or open_risks` and read as the lead's word on one without;
a blank criterion,
no command,
a blank command,
`tests` that is no list or holds an empty path,
`run: true`,
a claim with no `run: false` or `run: false` with no claim,
an exit that is a boolean or missing,
a malformed older entry,
one lacking `pass`,
and an entry that is no object are refused on both.
A lead started before cos ran proofs (no `evidence_shape`), with the older shape, a brief and a check, passes on a record as main wrote it (no `proofs`, and one with `units` and `skipped`): its criteria on the lead's word, then `red-green: not required: a was started before cos ran proofs`;
one whose `pass` is false fails `fails: syntax (exit 1): bash -n bin/x`, as main failed it;
the same file with `evidence_shape=2` is refused by the shape.
On a task with a brief and a check, a pass needs a proof red on the base and green at the head, `red-green: suite passes: exit 0 at the head, exit 1 on the base: bash test/x.sh`, or the brief's `red-green: none, <reason>` line under `## Done criteria`, printed after the lead's-word label;
with neither it refuses `red-green: no proof went red on the base and green at the head; ...`, and so it does for that line inside a fenced block or with a blank reason;
with no check no proof is required.
An evidence file over 1 MiB, or a directory in its place, is refused as `<file>: not a regular file of at most 1048576 bytes`, and a missing one as `no evidence file <file>`.
With its stdout a pipe whose read end is closed, `cos evidence` exits 1, its stderr the one line `[Errno 32] Broken pipe`, no traceback; with its stderr such a pipe, its usage line and a report of two problems each exit 1 with nothing on stdout, where a traceback's exit is 120.
`EvidenceRules`, for a task with `needs_review` and a brief: the rules are the rows (`{id, rule, kind}`) the counted review logged in the teammate log, the latest answer of a reviewer of another family that keeps the head.
A pass prints `rules: <n> asked, <n> unasked`, then `unasked: <id>: <rule>` for each unasked row in order, `unasked: <id> (deletes data): <rule>` for one that deletes data;
`(none)`, logged as no rows, prints `rules: 0 asked, 0 unasked`, and a rule holding a terminal escape or a bidirectional control prints escaped.
Of two answers at the head on the thread the later counts: by its log time, whatever its place in the log, else the later in the log; a later answer of `reviewer-gemini` on its own thread counts and names it, and a later answer by the lead's own family is no review, so the earlier one counts.
Of two threads of one reviewer answered in one second, the later line of its log counts, and of two reviewers' answers in one second, each the first line of its log, `reviewer-gemini`, whose name sorts last; each with the evidence's consults in both orders.
On a task with `needs_review` and a brief, an earlier answer at the head never counts past a later one at another commit that cannot be judged (the worktree is no repo): the evidence fails `could not judge the answer at 2222222: git merge-base failed`, and an answer at the head later still counts.
On a task with no brief,
whose rules hang on no answer,
the earlier answer at the head counts past a later one the PR's missing base commit leaves unjudged,
as before cos read rules,
while the same answers on a task with `needs_review` and a brief fail `could not judge the answer at 2222222: the PR names no base commit`.
A counted answer that logged no rules (one logged before cos read the section, or one with `rules_error`) is refused with exactly one line,
`rules: ask reviewer --thread th-9 per cos help teammate (new thread: full review, add to consults) to end its answer with <<<cos-rules>>>, ## Rules, ## Writers, ## Deleting paths and <<<end-cos-rules>>>; its answer at <head7> parsed none: <why>`,
its error escaped;
with no answer at all, the `none` line alone.
With no `needs_review` an answer still counts and prints its rules,
one that logged none passes with `unverified: rules: reviewer's answer at <head7> parsed none: <why>`,
its error escaped,
and one git cannot judge passes as `independent review: not required: ...; could not judge the answer at <sha7>: <why>`.
A task with no brief, a brief stored as a number or an empty one, prints `unverified: rules: a has no brief` whatever the review logged, while a brief of one newline holds the task to them.
A codex lead (`harness` `codex:gpt-6.2-astra`) reviewed by `claude-opus-5-5` fails with the one rules line while the answer logged none, and passes with the rows logged.
A lead started before the reviewer logged rules, with the evidence's old `rules` decisions and a brief check's file at the head (its folder's name built from parts, so a search for it finds no reader in cos), fails with the one rules line;
once it asks again on th-9 and the answer logs rows, it passes: its evidence file is read and judged, while that file's `rules` and the brief check's file are not read.
`EvidenceGit`, the worktree a repo: a fix-delta round's answer at the fixed head, listing R1 again and R2 the fix added, is counted and prints R2, and the full review's answer at the first head alone is no review of the fixed head;
the record `cos verify` writes at the head passes `cos evidence` end to end;
`cos verify` posts its judge's verdict (`status: posted success: check ok · 1 run · 1 claimed · no review`) only when GitHub reads the PR at the head it ran, nothing printed while it reads another head, and `cos evidence` after it, judging the same verdict, posts nothing more.
An answer at an earlier head stands while the head's change keeps its patch id against the PR's base commit: a merge since it of the PR's base commit, or of an older one, keeps, and so does an answer at the head itself;
a base line now inside the change's context (two lines below it, or a resolved conflict beside it),
an edit in the merge,
a changed space,
a conflict committed with its markers,
the lead's own edit (alone or under a base merge),
a base that holds the change,
a base the head never merged,
a merge of a branch the base lacks and an answer at a commit the head dropped each void it (the `none` line at the head);
a base commit the worktree lacks, and an answer at one, are no verdict (`git merge-base failed`).
In a python3 whose temp dir is a file,
so the patch id's scratch repo cannot be made,
an answer at an earlier head is unjudged and the verdict goes on: with no brief it passes,
naming the cause on the `not required` line,
with a brief that asks for a review it fails `could not judge the answer at <sha7>: [Errno 20] Not a directory`,
and a later answer at the head stands.
`Moved`,
`verify.moved` in this process on a real repo (`wake_harness.Moving`): the paths both sides change (a deleted one too) and the base's newest commit to a file of the head's,
one that puts a file back included,
the same for a tip that changes none further and from a later base,
the paths kept when that commit cannot be asked,
its fetch making no ref nor tag;
none for a tip older than the record's base;
paths holding a newline, a quote and a byte that is not UTF-8, compared as bytes and shown escaped on one line;
no rule for the record's own base, another branch, a failed record or one with no `clone`;
each source that fails named with its cause and no path (no tip from GitHub, the clone gone, a tip not in the clone with no fetch, a fetch that fails over ssh or hangs, tried once a process, a head the clone lacks);
a PR's own result taken for the same commits alone, and a failed one tried again;
and in `EvidenceGit`, `cos evidence` refusing a head whose base moved over its file, passing it with no shared path, once verified on the tip, and with the label when the fetch fails;
`PatchId`, `verify.keeps` in this process on commits made with plumbing: a base change far from the change keeps;
one inside the change's 3 lines of context voids though git merges it cleanly;
the lead's edit voids, and so does a re-indent of the change's line (`git patch-id --verbatim`; `--stable` keeps it);
a path is its bytes, one holding a newline and one holding `\xff` keeping through a base merge, and the same edit to a path one byte off voiding;
once the base holds the head only an answer at that head stands;
an answer at no commit voids, and a base that is none, empty or no commit is no verdict (`verify.Refused`).
In a blobless partial clone the diff fails as no verdict and fetches nothing, the clone's packs unchanged.
A binary file diffs as a binary patch, since `git patch-id` reads a text line only up to a NUL: a one-pixel PPM image the change edits keeps through a far base merge, and the lead's later edit of its last byte, after a NUL, voids.
A text diff that holds a NUL has no id and keeps nothing: a file whose first NUL comes past byte 8000, which git diffs as text, voids even a far merge and the lead's edit after the NUL.
The diff runs in an empty repo,
so neither the repo's own `info/attributes` (`p diff`) nor a diff driver its config names (`p diff=images` with `diff.images.binary` false) makes an image text: a PGM image whose NUL lies outside the hunks,
its edited row moved to another row of the same bytes by the lead's later commit,
voids.
No tree and no attributes file changes the verdict: `f -diff`,
`f binary` or `p diff`,
committed in the base and also in the repo's uncommitted `.gitattributes`,
in the tree `attr.tree` names,
in the file `core.attributesFile` names or in `$XDG_CONFIG_HOME/git/attributes`,
leaves a far base merge kept and the image's edit void,
as in a repo with none;
an empty `.git/info/attributes`, or one saying `f diff`, keeps the far merge too.
A caller's `GIT_ATTR_SOURCE` naming a branch the repo lacks does not reach git, which would fail.
The diff reads the repo's objects through `GIT_OBJECT_DIRECTORY`, not an alternates file: a repo whose path holds a newline keeps a far base merge, and so does the sixth of a chain of `git clone --shared` clones, at git's limit of alternates.
The repo's own `git merge-base` and `git rev-parse` keep the caller's git config: with a stub `git` that reads the repo as another user's (`GIT_TEST_ASSUME_DIFFERENT_OWNER`) wherever `-C` names it,
a global config holding `safe.directory = *` keeps a far merge,
and one without it fails `git merge-base failed` (`verify.Refused`).
A global `init.defaultBranch` git refuses as a branch name leaves a far base merge kept: the scratch repo's `git init` reads no config of the caller's.
A SHA-256 repo keeps a far base merge too, skipped only where git says it does not know the object format; any other failure of its `git init` fails the test with git's stderr.
