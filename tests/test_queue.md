`tests/test_queue.py`: `cos queue` ranking across ledgers (a prompt-waiting lead, asks oldest first, ready PRs, stalled PRs, each PR as its PR doc's `last`, seeded in `<state root>/wakes.db` as `cos serve`'s loop writes a doc, due its next poll;
a ready PR whose task holds `after` and `beside` from an earlier cos, its `after` PR still open, listed, asked and merged as any other;
an alert an earlier build asked the driver and the chief's items left out;
a decision event with `standing` true at a ready PR's head, with `standing-waits:` and `standing-lapsed:` notes on it, deciding no head: the PR listed as a plain ready item at its rank, and the human's reject taking it out;
a task whose history `ledger show` cannot read listed as a stalled PR, ready or not, flagged or not, its ask `its history could not be read: <line>`, with one stderr line;
and refused inside an agent with nothing written;
an approve of a ready PR refused, merging nothing, while its ledger's inbox cannot be read, though its board can;
a ready PR marked held while its task's `held` field is its head or 7 or more characters of it (not 6, not empty), and not after a new head;
a PR whose lead is woken for no more bot review listed stalled at once as `<n> bot review rounds, lead not woken: <line>`, and not at three rounds or with a conflict beside it;
a ready PR whose task has a `check`, `brief`, `needs_review` or `done_items` field listed stalled at once as `not verified at <sha7>: <its first problem>: <line>` while `verify.judge` does not verify its head, as `cos evidence` judges it, while a task with neither, and no evidence file, stays ready;
with a `check` field: no evidence fields,
then no `cos verify` record at its head (each record written beside the marker a run makes first),
a failed one (its first why, or `failed` when that is empty),
one for another command,
evidence at another head,
or a run in progress there though the record there passed;
ready once its evidence,
a reviewer's answer and a passing record are there,
its ask ending `; 1 criterion on the lead's word: c` (its evidence in the older shape, on a task with no `evidence_shape`),
its label kept whole in the ask and the listing when a 250-character title fills the ask's 200 characters and is cut,
and escaped (`caf\xe9`) when the listing runs with `LC_ALL=C` and Python's UTF-8 mode off,
stalled `fails: c (exit 0): true` when its one criterion says `pass: false`,
its merge question's title plain,
its judge posting no commit status (`gh` asked neither `auth status` nor for `statuses`);
with a `brief` and `needs_review`: ready once a reviewer's answer is logged at its head, and stalled as `independent review: ...` with the answer at another head or none;
with the `check` field set too, the record's problem first;
the chief's own task (made by the real `ledger new` with no `--lead`) with a `check` and a ready PR stalled as `not verified at <sha7>: not a lead's task`,
which `cos evidence` and `cos verify` refuse alike (`cos verify` writing no record),
and judged on its evidence (`no evidence file`) once `ledger set` gives it a lead;
judged by the one `ledger show` after the board,
its fields and history together: a show whose `pr` differs from the board's,
or whose state is done or dropped,
or whose fields differ on a task either read gives a `check`,
`brief`,
`needs_review` or `done_items`,
stalls it as `its task changed while it was read`,
whether a field is set between the two reads,
the show's `pr` is another PR's,
one `ledger set` moves it to another PR and clears its `check` and `brief`,
which would leave no gate and read as ready,
or the chief drops it,
while a task both reads see alike is ready,
and so is a task with no gate whose `progress` changes between the reads,
or that moves from active to review between them;
a pass that names its base and `default_branch` `main` ends the ask with `verified on main@<base7>, 2 behind` while the task's worktree, a repo of the test's own, has `origin/main` 2 commits past the base, and the merge question's title with no such note;
with `origin/main` at the base, or the worktree gone, `verified on main@<base7>` alone, and a record with no `default_branch`, from before cos verify merged onto the base, no such note;
a ready PR whose base moved over its file since `cos verify`, after a real pass, left out of the queue, listed again once its head's record is on the tip, and listed throughout when main changes another file;
listed with `; base check could not run: <cause>` in its ask and its merge question when the pass's fetch failed or,
with no result of the pass,
when the clone lacks the tip,
and left out once the clone holds it,
whatever the pass's failed result or another problem of its evidence,
and however long GitHub was quiet;
a ready PR approved after another PR landed on its file and before a pass read that,
refused with nothing recorded,
its lead woken at the next read,
and merged when that PR changed another file or the check cannot run,
each merge of one process fetching the base anew,
and a check that raises named on stderr and stopping no merge;
a ready PR's `media`, the captures its task's evidence file (its `evidence` field under its worktree, else `.cos/evidence.json` there) lists at its head (all of it or 7 characters, not 6, not an older head), as resolved paths in listed order, the first clip and the first 4 stills;
none once its head moves, nor for a task with no worktree;
none for a path outside `<worktree>/.cos/captures/` (named outright, by `..` or by a symlink in that folder),
a `.cos/captures` that is a symlink out of its worktree,
an extension its kind does not take,
a kind of neither,
a file over 32 MB,
a path that is no UTF-8 (skipped on a volume that refuses such a name),
or an entry of the wrong types or missing a field,
its siblings kept;
none at all for an evidence file that is no JSON, whose captures are no list, or that is a FIFO (answered at once) or over 1 MB, and the captures of one reached through a symlink, as `cos evidence` reads it;
a PR whose only red check GitHub never started for billing (`prstate.derive` of the node's facts, past its no-checks grace) listed ready, its status ok with `checks BLOCKED`;
no prompt item and exit 1 when Rex fails;
with a `wakes.db` that is no SQLite file, the prompts and asks alone, exit 1 and the one stderr line `cos queue: wakes.db not read: ready, stalled and cos watch PRs are not listed: <path>: file is not a database`) and its ids;
a `cos watch` PR's `watch:ready:<o/r#n>` item with `media` `[]` from its PR doc (left out while an open ledger task holds the PR, so its decisions stand, a queue of one ledger listing that ledger's items alone;
listed while its PR doc holds `ready` and a `cos watch` subscriber that has not declined, not for one only pushed, not once an approve or reject is recorded at its head, a note leaving it, `cos queue` writing nothing to `wakes.db`);
`cos decide` for each kind and verdict (an ask answered and its answer sent to its live lead over Reason,
its option's text named,
a gone lead's resume text,
and a task-less ask's live chief,
a request's too (its ask listed and its decision recorded under the request's ID, its undelivered answer delivered by the next run),
found from `chief.json` and Claude Code's registry,
or for a Codex or agy chief from the conversation `chief.json` names;
with no live chief the driver's inbox item and exit 1;
a ready PR's approve with no reason merged and recorded with no send and no delivery item, one with a reason told to the lead with the merge, and a stalled PR's approve told to the lead, an unreachable lead's item open with exit 1;
a merge leaving its PR's doc due a read at once (due 0),
from a due at its next poll,
its hurried count one more,
and nothing else in `wakes.db` changed,
marked (`wakes.hurry`) only once the ledger holds the decision and,
for an approve with a reason,
the lead's line went out (`decide` run with `wakes.hurry` wrapped to note, as it is called, the ledger's decisions, the lines sent, the records refused and the doc's verdicts),
and for a `cos watch` PR only once its doc holds the decision,
another repository's PR of that number still read open;
that mark made on every exit after a merge,
the exit 1 kept,
after the try that ends it: a ledger record refused after the merge (the stub `ledger decide --json` failing while `decide-fails` exists, its arguments logged to `refused`),
a reason for a lead no session of its reaches,
recorded and left waiting as an inbox item (the read of its PR that would find it merged, so the line moot, failing once while `read-fails-<owner>+<repo>+<n>` exists),
and a `cos watch` PR whose head another decision reached while it merged (a reject `wakes.decide` records from the stub `gh pr merge`'s `on-merge`),
`merged <url>, but <id> was decided at <sha7> already; nothing recorded`;
with `wakes.db`'s write lock held by another writer past the 5 s `wakes` waits, the merge still recorded with exit 0 and `wakes.db` unchanged;
a merge GitHub refuses (the stub `gh pr merge` exiting 1 while `merge-fails` exists) recording nothing,
keeping its item and marking no read due,
the PR open to the next read (`cos pr`),
since the stub answers the read after a merge only once a merge of that PR exited 0 (`merged-<owner>+<repo>+<n>`);
the delivery item filed in the decide write closed once sent,
one left by a crash between the record and the send delivered once by the next run,
an answer to the chief's task-less ask while its conversation has no Reason address,
`chief.json`'s `previous`,
its conversation before its `/clear`,
live at an address of its own,
both conversation ids as Claude Code writes them,
left open with nothing sent by `cos decide` and by the `cos queue --next` after it,
then sent once,
to the address its conversation gets,
by the next run and closed `delivered: sent to its session`,
and an earlier build's heartbeat `decision:` item left alone,
a ready PR approved with its URL and never merged,
a reject reaching a live lead over Reason or a gone lead in its resume text,
never a gone lead whose PR merged meanwhile (its item closed undelivered, saying so) or that exited cleanly,
and to a gone pane's session running elsewhere over Reason,
never reopening it when that send fails,
a lead with a malformed `lead_conversation` left an inbox item,
an unreachable lead left an inbox item with exit 1,
a decided PR out of the queue until its head moves,
a second approve or reject refused under the lock,
a reason starting with `-`,
a prompt and a note recorded only;
a `watch:ready:` id for a PR an open task holds refused as not in the queue,
with no `gh pr merge` and nothing written to `wakes.db`,
its task's item stalled since its head is not verified,
a `watch:ready:` id refused while another ledger cannot be read,
naming that ledger's problem line,
with no merge and nothing written to `wakes.db`,
while the asker of a ledger named `watch` still gets its asks;
a `watch:ready:` approve merging, then recording `approve` at its head in its PR doc's `decisions` (`recorded in <url>'s PR doc: approve <id>`), the ledger untouched and the item out of the queue;
a note recorded once per reason (a repeat `was decided at <sha7> already; nothing recorded`) and leaving the item listed;
a reject whose reason reaches no subscriber recorded with `told` null and exit 1, telling the human to tell it;
a failed merge writing nothing;
a reject's reason sent over Reason to the first active subscriber reached,
the owner first,
at the address Reason's `who` gives its conversation over the one it stored,
and an offline owner passed over for the next active subscriber,
at the address it stored when `who` gives none,
its `told` that address and its line `told <address>`;
a `watch:ready:` approve merging only into the base its PR doc's `last` read shows at the ready head: no `gh pr merge` and nothing written to `wakes.db` when GitHub shows another base at that head (`its base is release on GitHub, not main as shown`) or when `last` is at another head (`cannot check its base: none was read`),
and a merge once GitHub shows that base),
a change's compare key never reaching `gh pr merge`: a watched PR doc keyed by one lists no item,
and `merge` and a `watch:ready:` approve refuse one before any `gh` call,
as they refuse a PR URL with more to it than GitHub writes (a sub-path, a fragment holding another PR's URL, capitals in its scheme and host),
a ledger named `watch` deciding in its ledger,
writing nothing to `wakes.db`,
a stale or unknown id (an earlier build's alert included),
a missing reason and an agent marker (`CLAUDECODE`) refused with nothing written;
with `tests/fixtures/bin/ps` first on `PATH` (every case's), `codex` among its parents with the markers empty refused by `cos decide` and `claude` with them unset refused by `--next`, with nothing written, and the human's decision recorded with `via: terminal`;
`tests/test_human.py` runs every marker, parent and missing terminal through the check itself.
`cos queue --next` showing one item in full with the recommended option,
a reason typed on a skipped item left with it,
Enter taking it,
`a`,
`r` with its asked reason,
`s` and `q`,
then the next item,
a rerun starting at the first open item,
a ready PR merged only after `y`,
a held one's approve refused before its `y`,
and refusing inside an agent;
`cos queue --serve` refusing a request with no or a wrong token, a foreign Host, Origin or content type, or inside an agent, or a head of 6 characters, and recording a good one, its option's answer sent to the lead;
its `/media` sending a capture's bytes with its content type and a CSP that lets the page show it,
only for a path the last `/items` reply listed: 403 with no or a wrong token,
404 before any `/items`,
for another file in the captures folder,
a `..` path out of it,
the listed path with a trailing `/`,
and the listed path once a symlink or a FIFO replaces it (answered at once);
its board's card for a task with no lead (the chief's own) has worker `chief`, never `gone`, and `cos queue` lists no prompt of a pane named after such a task.
A decision on a task with no lead reaches the chief over Reason, as a task-less ask's does, never a lead named after the task; one left waiting while no chief is live reaches the chief on a later run, even once its task has a lead.
A reject of a PR tells whoever gets it, lead or chief, on first delivery or a retry, to say the lesson on the task by its id, not `"$LEDGER_AS"` (the chief's is `driver`).
Both messages show `lesson: [<class>] <what was wrong> -> <what was right>` so `cos report` can group the correction by class.
The asker's questions to the human through `cos claim-hook --harness claude-code` in the asker's environment (`COS_ROLE=asker`, `LEDGER_DIR`, `LEDGER_AS`, `CLAUDECODE`): its loop of `cos asker --wait`,
then the dialog's `PreToolUse` and `PostToolUse`,
handing the ledger's asks then its ready PRs one at a time and each once,
each question tagged `[cos <id>]` (no prompt or stalled item; with `wakes.db` unreadable, the asks alone);
a cleared call's answers recorded as the human's (`via: dialog`) and told to each asker, Other text approving an ask with the text and an option's label approving with its option, the chief's own (task-less) ask told to the chief over Reason, an unanswered question and Hold recording nothing;
a question not exactly as cos gave it (another ledger's id, a relabelled option, swapped descriptions, multiSelect, one decided meanwhile) denied;
a `PreToolUse` whose input has `answers` denied, and its `PostToolUse`, one whose `PreToolUse` never ran and a second of a cleared one recording nothing;
a dialog answered after its item was decided in a terminal recording nothing;
a merge answered on a question that is no longer the one its item asks,
new evidence at the same head changing its labels meanwhile (a criterion on the lead's word added, dropped, cut to a prefix of itself),
refused with `its question changed since it was asked`,
nothing merged or recorded,
and `cos asker --wait` offering the question again as it now reads;
a send-back typed on such a question still recorded with the human's words;
a dialog closed with no `PostToolUse` (dismissed) not handed again in that conversation, recording nothing, even from a late answer once the next dialog is cleared;
a Bash command in the asker that names `ledger decide` or `cos decide` denied, `cos asker --wait` let through, and in the chief a `ledger decide` left to the human check;
a tagged call in the chief (`COS_ROLE=chief`) or in a session with no `COS_ROLE` denied, naming `cos asker`, and recording nothing, an untagged one let through in both;
an untagged question in the asker (a waiting question with its `[cos <id>]` dropped) denied with `the asker asks only the questions cos asker --wait prints, exactly as printed`, its `PostToolUse` recording nothing, and the question handed again by `cos asker --wait`;
a merge label merging at the head it names (7 characters), refused with nothing recorded and no `gh pr merge` once the head moved, Hold recording nothing, and Other text sending the PR back at its next head, where it offers Merge and Hold;
a merge label recording nothing once the PR's base is another than the question's text shows (`its base is release now, not main as shown`);
a merge refused with nothing recorded and no `gh pr merge` when GitHub,
read right before it (the stub `gh`'s `github-<n>.json`, which each sync writes as the loop's read of the PR shows them),
shows another base (`its base is release on GitHub, not main as shown`) or head than the question while its PR doc still reads the old;
a merge the ledger would refuse (a call whose state names no ids) refused before it merges, nothing recorded, and its question handed again by `cos asker --wait`;
two `PostToolUse` runs at once on one call (cos's hook installed twice, both started while the test holds the call's state lock and released once each notes it waits on it) recording the answer once, the other saying and recording nothing, and leaving the call neither cleared nor answering;
an asker whose conversation changed (`/clear`) moving `asker.json` to the new one at its next cleared question, so its answer records;
a tagged question from outside the process `asker.json` records (another pid, a `claude` nested under the asker in a `ps` stub's table, or a `ps` that fails) denied as not the ledger's recorded asker,
`asker.json` unchanged and nothing recorded,
each telling the chief (one item for the conversation);
with a live chief,
a question cleared in the recorded asker filing no inbox item and ringing no one,
then two denied from that conversation once `asker.json` records another pid,
the first filing one open item to `driver` from `asker` (keyed `asker-unowned:claude-code:<session>`, naming that conversation and the recorded pid and conversation) and ringing the chief with how to close it,
the second filing and ringing nothing more,
each reason ending `told the chief (inbox #<n>)`;
a hook that reaches `asker.json` while the test holds `asker.json.lock` waiting until it is released, then reading the new asker's record written meanwhile, denied and leaving it;
a question whose check raises (`asker.json.lock` read-only) denied with `cos: cannot check this question (PermissionError: ...); nothing recorded`, and its answer recording nothing;
a call a killed `PostToolUse` left answering no longer answering once the next question is cleared;
a ledger whose folder name has a space (`team x`) handing `[cos team x:ask:#13]` and recording the answer `via: dialog`;
a question whose text holds `[cos ` before its tag, in a ledger whose folder name holds `[` (`a[b`), recording the answer under the tag's id;
a ready PR the human held, which the chief then held and released at the same head, handed again by the `cos asker --wait` that ran throughout, once that wait has read it gone;
past 100 asked (a seeded state of 104 waiting questions and one no longer waiting) the question no longer waiting dropped, the one left unasked handed next rather than an asked one again, and a question cleared with `wakes.db` unreadable keeping the asked ready PRs, so none is handed again;
an answer whose record raises (the state folder unlistable, so reading the queue raises `PermissionError`) saying `cos: <id>: PermissionError: ...; asked again while it still waits`, recording nothing, and handed again by `cos asker --wait`;
a merge of a PR the chief held after the question was asked refused with nothing merged;
a dialog's merge and send-back refused with nothing recorded and nothing merged once each task moved to another PR at the same head (`its PR is <new> now, not <old> as shown`), and the new PR's question then merging it;
a ready PR whose counted review holds `rules` an earlier cos logged and whose lead started before cos ran proofs (no `evidence_shape`): its question names no rule and `1 criterion on the lead's word: c.`,
and its ask,
which the listing,
`--next` and `--serve` show,
ends `; 1 criterion on the lead's word: c`;
a ready PR whose task has a brief,
a check and `evidence_shape=2`,
and whose record ran its one criterion with no proof red on the base,
listed stalled as `not verified at <sha7>: red-green: no proof went red on the base and green at the head; ...`,
then ready once the brief holds `red-green: none, a docs-only change`,
its item carrying that line as `labels` and its question naming it before the PR;
and a `ledger board` read that fails once (`board-fails`) while `wakes.db` reads keeping every question asked, so the next wait hands the next decision, not the first again.
The hooks run there as the asker's do, under `claude` with no terminal (the fixture `ps`'s `FAKE_PS_AGENT` and `FAKE_PS_TTY`), that `claude` the process `asker.json` records (this test's own pid, as `FAKE_PS_AGENT_PID`).
`questions()`'s shapes: Approve and Reject for no option,
a lone option recommended beside Reject,
the first 4 options with the first recommended and the rest listed in the text,
a repeated option id shown whole and,
picked,
delivering that option,
not the first with its id,
and a ready PR's Merge and Hold,
each ready PR's text showing the PR,
base and whole head its answer acts on,
and the head a merge label names,
as the merge pattern reads it.
A label that ends in a look-alike `<URL> into <base> at <head>` leaves the PR, base and head the dialog reads the question's own.
`--next`'s press recording, for two options that share an id, the option the human picked, not the first with its id, with or without a typed reason.
`keystroke()` on a pseudo-terminal leaving a pasted key's rest for the reason prompt.
Stubbed rex, rex-agents and reason-network, temp state roots.
`cos merge`, run under the chief `chief.json` records (this test's own pid, as the fixture `ps`'s `FAKE_PS_AGENT_PID`): a ready PR merged at its head with `--match-head-commit`, noted `chief merged: <url> @ <sha> (<method>)` on its task with no decision event, and due a read at once;
a merge whose note fails saying the merge stands and how to record it, never that it was not merged;
and each refusal with its cause, no `gh pr merge` call and the ledger's bytes unchanged: a `Corgea/x` and a `corgea/x` PR, with no `gh` call at all, and an `o/r` PR GitHub now has in `Corgea/x`;
a repo `merges.json` names in another case, and each malformed or unreadable `merges.json`, while one that names only other repos lets the merge through;
failing checks, pending checks, open threads, a held head, a head `cos verify` has not verified, and one the human rejected;
a head or base that moved on GitHub;
a caller with another `COS_ROLE` or none,
no `LEDGER_DIR`,
a ledger with no chief,
any process but a shell between the command and the chief's harness (on simulated tables, and on the system's `ps` through a real program named `node`),
a child of the recorded process that runs the recorded conversation too,
under a wrapper or not,
a recorded pid another process has now,
or no `chief.json`;
a `watch:ready:` PR and another ledger's, each naming the queue item the human merges;
an unreadable `wakes.db`, an unreadable ledger, and a URL not as GitHub writes a PR's (`/files`, a fragment);
a task the human rejected, the chief held, or that moved or ended, or, gated, changed any field or its lead, while GitHub was read, or that no longer reads;
a `merges.json`, or its folder, that links to nothing;
a base name with control and bidirectional characters printed escaped.
A PR `gh pr merge` only queued (it still reads open after) is said to be sent,
queued and not merged yet,
with no note,
one merged at another head is said so with both heads,
and an approve of the human's says the same and records nothing,
also when the state after reads closed or cannot be read,
and refuses a PR that is not open before the merge.
`Queue` holds what the queue lists, `Decide` what a decision records, merges and sends, `ChiefMerge` what `cos merge` does, and `Asker` the asker's pane, each a unit of its own on the machine `Machine` sets up.
