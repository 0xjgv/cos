`tests/test_queue.py`: `cos queue` ranking across ledgers (a prompt-waiting lead, asks oldest first, ready PRs, stalled PRs, each PR as its `PR` object's `last` from a stub admin `/query`;
a ready PR held by its after field alone listed last of the ready PRs with its `after`, which takes no approve (`cos decide` and `--next`'s `a` refused before any `y`, telling the human to approve it once that PR has merged), and after nothing once that task's PR reads merged;
an alert an earlier build asked the driver and the chief's items left out;
a decision event with `standing` true at a ready PR's head, with `standing-waits:` and `standing-lapsed:` notes on it, deciding no head: the PR listed as a plain ready item at its rank, and the human's reject taking it out;
an after= PR, which merges only once its after's PR has, left out of the asker's questions while `cos queue` lists it;
a task whose history `ledger show` cannot read listed as a stalled PR, ready or not, flagged or not, its ask `its history could not be read: <line>`, with one stderr line;
and refused inside an agent with nothing written;
a ready PR marked held while its task's `held` field is its head or 7 or more characters of it (not 6, not empty), and not after a new head;
a ready PR whose task carries `review_waived` led by `[review waived: <reason>]` in its ask and its merge question, another ready PR not;
a ready PR whose task has a `check` field listed stalled at once as `not verified at <sha7>: <why>: <line>` while `cos verify` has no record at its head (each record written beside the marker a run makes first),
a failed one (its first why, or `failed` when that is empty),
one for another command,
or a run in progress there though the record there passed;
ready once a passing record is there, its ask and its merge question's title ending `(removed in diff: <units>; <n> tests skipped)` when the record lists removed units and skipped tests;
in this process, with the record read first as such a pass and then as a failure with neither, the ready item's ask still ends with them, both taken from the one read that passed it;
a pass that names its base and `default_branch` `main` ends the ask with `verified on main@<base7>, 2 behind` after those notes while the task's worktree, a repo of the test's own, has `origin/main` 2 commits past the base, and the merge question's title with the notes alone;
with `origin/main` at the base, or the worktree gone, `verified on main@<base7>` alone, and a record with no `default_branch`, from before cos verify merged onto the base, no such note;
a ready PR whose task has no check field ready as before;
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
with an unreachable admin API, the prompts and asks alone and exit 1) and its ids;
a `cos watch` PR's `watch:ready:<o/r#n>` item with `media` `[]` from a stub admin `/query` and ingress server (left out while an open ledger task holds the PR, so its `after` hold and decisions stand;
listed while its `PR` object holds `ready` and a `cos watch` subscriber that has not declined, not for one only pushed, not once an approve or reject is recorded at its head, a note leaving it);
`cos decide` for each kind and verdict (an ask answered and its answer sent to its live lead over Reason,
its option's text named,
a gone lead's resume text,
and a task-less ask's live chief,
a request's too (its ask listed and its decision recorded under the request's ID, its undelivered answer delivered by the next run),
found from `chief.json` and Claude Code's registry,
or for a Codex or agy chief from the conversation `chief.json` names;
with no live chief the driver's inbox item and exit 1;
a ready PR's approve with no reason merged and recorded with no send and no delivery item, one with a reason told to the lead with the merge, and a stalled PR's approve told to the lead, an unreachable lead's item open with exit 1;
a merge followed by one `PR.observe` send for that PR to the Restate ingress,
keyed `observe:<url>:queue:<sha>` with cycle `queue:<sha>` and the PR read again right after the merge (`MERGED` at that head),
sent only once the ledger holds the decision and,
for an approve with a reason,
the lead's line went out (the fake Restate reads the ledger and the sends as the request arrives),
and for a `cos watch` PR only after `PR.decide`,
another repository's PR of that number still read open;
that read sent on every exit after a merge,
the exit 1 kept,
after the try that ends it: a ledger record refused after the merge (the stub `ledger decide --json` failing while `decide-fails` exists, its arguments logged to `refused`),
a reason for a lead no session of its reaches,
recorded and left waiting as an inbox item (the read of its PR that would find it merged, so the line moot, failing once while `read-fails-<owner>+<repo>+<n>` exists),
and a `cos watch` PR whose `PR.decide` answers `recorded: false`;
with a read GitHub answers malformed (a list for `data`) or no ingress to send it to, the merge still recorded with exit 0;
a merge GitHub refuses (the stub `gh pr merge` exiting 1 while `merge-fails` exists) recording nothing, keeping its item and sending no read, the PR open to the next read (`cos pr`), since the stub answers the read after a merge only once a merge of that PR exited 0 (`merged-<owner>+<repo>+<n>`);
the delivery item filed in the decide write closed once sent,
one left by a crash between the record and the send delivered once by the next run,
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
a `watch:ready:` approve merging then calling `PR.decide` keyed `decide:<url>:<sha>:approve`, a note keyed by its reason's digest, a reject naming who was told or exiting 1 when nobody was, a refused repeat, a failed merge calling nothing;
a `watch:ready:` approve merging only into the base its `PR` object's `last` read shows at the ready head: no `gh pr merge` and no `PR.decide` when GitHub shows another base at that head (`its base is release on GitHub, not main as shown`) or when `last` is at another head (`cannot check its base: none was read`),
and a merge once GitHub shows that base),
a change's compare key never reaching `gh pr merge`: a watched `PR` object keyed by one lists no item,
and `merge` and a `watch:ready:` approve refuse one before any `gh` call,
as they refuse a PR URL with more to it than GitHub writes (a sub-path, a fragment holding another PR's URL, capitals in its scheme and host),
a ledger named `watch` deciding in its ledger,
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
The asker's questions to the human through `cos claim-hook --harness claude-code` in the asker's environment (`COS_ROLE=asker`, `LEDGER_DIR`, `LEDGER_AS`, `CLAUDECODE`): its loop of `cos asker --wait`,
then the dialog's `PreToolUse` and `PostToolUse`,
handing the ledger's asks then its ready PRs one at a time and each once,
each question tagged `[cos <id>]` (no prompt or stalled item; with Restate down, the asks alone);
a cleared call's answers recorded as the human's (`via: dialog`) and told to each asker, Other text approving an ask with the text and an option's label approving with its option, the chief's own (task-less) ask told to the chief over Reason, an unanswered question and Hold recording nothing;
a question not exactly as cos gave it (another ledger's id, a relabelled option, swapped descriptions, multiSelect, one decided meanwhile) denied;
a `PreToolUse` whose input has `answers` denied, and its `PostToolUse`, one whose `PreToolUse` never ran and a second of a cleared one recording nothing;
a dialog answered after its item was decided in a terminal recording nothing;
a dialog closed with no `PostToolUse` (dismissed) not handed again in that conversation, recording nothing, even from a late answer once the next dialog is cleared;
a Bash command in the asker that names `ledger decide` or `cos decide` denied, `cos asker --wait` let through, and in the chief a `ledger decide` left to the human check;
a tagged call in the chief (`COS_ROLE=chief`) or in a session with no `COS_ROLE` denied, naming `cos asker`, and recording nothing, an untagged one let through in both, and the chief's prompt filed as a request with no decision handed to it;
an untagged question in the asker (a waiting question with its `[cos <id>]` dropped) denied with `the asker asks only the questions cos asker --wait prints, exactly as printed`, its `PostToolUse` recording nothing, and the question handed again by `cos asker --wait`;
a merge label merging at the head it names (7 characters), refused with nothing recorded and no `gh pr merge` once the head moved, Hold recording nothing, and Other text sending the PR back at its next head, where it offers Merge and Hold;
a merge label recording nothing once the PR's base is another than the question's text shows (`its base is release now, not main as shown`);
a merge refused with nothing recorded and no `gh pr merge` when GitHub,
read right before it (the stub `gh`'s `github-<n>.json`, which each Restate sync writes as Restate reads the PR),
shows another base (`its base is release on GitHub, not main as shown`) or head than the question while Restate still reads the old;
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
past 100 asked (a seeded state of 103 waiting questions and one no longer waiting) the question no longer waiting dropped, the one left unasked handed next rather than an asked one again, and a question cleared with Restate down keeping the asked ready PRs, so none is handed again;
an answer whose record raises (the state folder unlistable, so reading the queue raises `PermissionError`) saying `cos: <id>: PermissionError: ...; asked again while it still waits`, recording nothing, and handed again by `cos asker --wait`;
a merge of a PR the chief held after the question was asked refused with nothing merged;
a dialog's merge and send-back refused with nothing recorded and nothing merged once each task moved to another PR at the same head (`its PR is <new> now, not <old> as shown`), and the new PR's question then merging it;
a send-back from a dialog left open while the PR came to wait for another (after=) refused as no question the asker asks now, nothing recorded;
a ready PR's question naming the rules the brief check's file at its head (`<worktree>/.cos/brief-check/<head>.md`) marks UNASKED,
before the PR it shows: `Adds 1 rule the ticket did not ask for: <rule>.` with ` Its brief check is incomplete, so there may be more.` for one id on two lines (one with trailing blanks and a CR) beside an asked rule,
and for 5 the first 3 joined by `; `,
each on one line and cut to 80 characters,
a cut one ending in `…`,
then `(+2 more in the PR body)`,
an UNASKED line under `## Writers` not counted;
` No brief check names this head's rules.` when the lead's terms ask for brief checks and its worktree holds one that names another head, or none at all;
and a `ledger board` read that fails once (`board-fails`) while Restate is up keeping every question asked, so the next wait hands the next decision, not the first again.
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
A ready PR's question adds nothing for its rules when its task names no brief, or its terms predate the brief check's file (its evidence's `rules` and any brief check go unread), or the file at its head holds `(none)`, asked rules alone, or an UNASKED line only under `## Writers`.
`--next`'s press recording, for two options that share an id, the option the human picked, not the first with its id, with or without a typed reason.
`keystroke()` on a pseudo-terminal leaving a pasted key's rest for the reason prompt.
Stubbed rex, rex-agents and reason-network, temp state roots.
A gated lead's question says ` No brief check names this head's rules.` when the file at its head has an empty Rules section, a line of another shape (a lowercase `unasked`, an empty citation, a blank rule), a missing header or `(none)` beside a rule, or when its task names no worktree;
with a valid UNASKED rule beside a line of another shape, it names the rule and adds ` Its brief check is incomplete, so there may be more.`;
a brief path with a NUL reads no rules and still asks;
the terms marker is read as bytes, so terms that are not UTF-8 still gate.
A second `## Rules` line warns; one id on two Rules lines names the rule once and marks the count incomplete; a literal U+FFFD is a rule like any other.
A file whose first heading is not `## Rules` gets ` No brief check names this head's rules.` Headings are read stripped too: a `## Writers ` header counts, and `## Rules ` (or with a CR) beside another `## Rules` warns; a byte that is no UTF-8 under Writers marks the count incomplete.
It reads the file with `briefcheck.py`, as `cos evidence` does: a heading after Rules other than `## Writers` (`## Rules` with a no-break space, `## Writers` with a NUL) warns, and so does rule text that is only a no-break space or a zero-width space, or a citation that is a NUL alone;
an empty `worktree` warns too, never reading the chief's own directory, as does a terminal escape in a Rules line;
a `worktree` or `brief` that is no string warns for its own item and leaves the other items' questions be.
A rule that ends in a look-alike `<URL> into <base> at <head>` leaves the PR, base and head the dialog reads the question's own.
