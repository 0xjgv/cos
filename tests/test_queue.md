`tests/test_queue.py`: `cos queue` ranking across ledgers (a prompt-waiting lead, asks oldest first, ready PRs, stalled PRs, each PR as its `PR` object's `last` from a stub admin `/query`;
a ready PR held by its after field alone listed last of the ready PRs with its `after`, which only a standing approval approves (`cos decide` and `--next`'s `a` refused before any `y`), and after nothing once that task's PR reads merged;
off the merge list, that refusal tells the human to approve it once that PR has merged and names no `--standing`;
an alert an earlier build asked the driver and the chief's items left out;
a live standing approval (at an older head or the one shown) listing its PR last as its ready item,
`merging` `not judged at <sha7> yet`,
until a `standing-lapsed:<seq>:` note ends it,
then `merging when verified: waits on <why>` from a `standing-waits:<seq>@<sha7>:` note at its head (the rendered line exact) and not judged again from a note of another head,
an approve and a second standing approve refused by `cos decide` and `--next`'s `a` with nothing recorded,
the chief never asking it,
the human's reject sending it back and ending the approval,
its next head a plain ready PR,
and a `standing` field set by `ledger set` making nothing merging;
a lapsed approval keeping its PR in `cos queue` with `approval lapsed: <why>` on its own line under the row (`lapsed` in `--json`), as a ready PR, then, not ready and flagged with a review thread, as a stalled one, until the human's reject takes it out, its next head a ready PR with no why;
a reject at the PR's head that predates the approval and its lapse leaving the lapsed PR listed, and a reject after the lapse taking it out;
an after= PR off the merge list, which offers no merge, left out of the chief's question while `cos queue` lists it;
a task whose history `ledger show` cannot read listed as a stalled PR, ready or not, flagged or not, its ask `its history could not be read: <line>`, with one stderr line, its standing approval unread, so not merging;
a ready PR off the merge list (`machine.json`'s `merge_repos` beside the ledgers, which names o/r in every case but this) offered Merge and Hold alone, `cos decide --standing` refused with `not_listed` and nothing written, and a standing approval recorded while it was listed making nothing merging;
and refused inside an agent with nothing written;
a ready PR marked held while its task's `held` field is its head or 7 or more characters of it (not 6, not empty), and not after a new head;
a ready PR whose task carries `review_waived` led by `[review waived: <reason>]` in its ask and its merge question, another ready PR not;
no prompt item and exit 1 when Rex fails;
with an unreachable admin API, the prompts and asks alone and exit 1) and its ids;
a `cos watch` PR's `watch:ready:<o/r#n>` item from a stub admin `/query` and ingress server (left out while an open ledger task holds the PR, so its `after` hold and decisions stand;
listed while its `PR` object holds `ready` and a `cos watch` subscriber that has not declined, not for one only pushed, not once an approve or reject is recorded at its head, a note leaving it);
`cos decide` for each kind and verdict (an ask answered and its answer sent to its live lead over Reason,
its option's text named,
a gone lead's resume text,
and a task-less ask's live chief,
a request's too (its ask listed and its decision recorded under the request's ID, its undelivered answer delivered by the next run),
found from `chief.json` and Claude Code's registry,
or for a Codex or agy chief from the conversation `chief.json` names;
with no live chief the driver's inbox item and exit 1;
a ready PR's approve and a stalled PR's approve told to the lead, an unreachable lead's item open with exit 1;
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
a `watch:ready:` approve merging then calling `PR.decide` keyed `decide:<url>:<sha>:approve`, a note keyed by its reason's digest, a reject naming who was told or exiting 1 when nobody was, a refused repeat, a failed merge calling nothing),
a ledger named `watch` deciding in its ledger,
a stale or unknown id (an earlier build's alert included),
a missing reason and an agent marker (`CLAUDECODE`) refused with nothing written;
`cos decide --standing` on several ids, each `<id>@<head>`, recording a standing approval at each one's head, PR and base with no merge, telling a reachable lead that a commit of its own ends it, refused on an ask and inside an agent;
refused with nothing written for an id that names no head,
`--sha` beside two ids,
a head of 7 or 39 characters or not hex (`--standing names the whole head you saw, 40 hex digits`),
or another whole head (`head is <sha7> now, not <shown> as shown`),
and `--sha <40-hex head>` with one id recording that head;
the after= refusal's hint naming the whole head (`cos decide --standing <id>@<40-hex head>`);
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
its Merge when verified (`standing: true`) recording a standing approval at the head, PR and base shown with no merge, a `standing` that is not a boolean, or no `pr` or `base`, refused (400), and another base, PR or a head of 7 characters refused (409) with nothing written;
its `/items` marking `when_verified` only the ready PRs whose repo is on the merge list, none once the list names another, and its page hiding the Merge when verified button for an item not so marked;
its board's card for a task with no lead (the chief's own) has worker `chief`, never `gone`, and `cos queue` lists no prompt of a pane named after such a task.
A decision on a task with no lead reaches the chief over Reason, as a task-less ask's does, never a lead named after the task; one left waiting while no chief is live reaches the chief on a later run, even once its task has a lead.
A reject of a PR tells whoever gets it, lead or chief, on first delivery or a retry, to say the lesson on the task by its id, not `"$LEDGER_AS"` (the chief's is `driver`).
The chief's questions to the human through `cos claim-hook --harness claude-code` in a chief's environment (`COS_ROLE=chief`, `LEDGER_DIR`, `LEDGER_AS`, `CLAUDECODE`): a typed prompt's note naming the ledger's asks then its ready PRs,
each question tagged `[cos <id>]` (no prompt or stalled item; with Restate down, the asks alone);
a cleared call's answers recorded as the human's (`via: dialog`) and told to each asker, an option's label approving with its option and Other text approving with the text, the chief's own (task-less) ask told in the hook's note, not over Reason, an unanswered question recording nothing;
a question the note did not give (another ledger's id, a relabelled option, swapped descriptions, multiSelect) denied;
no question handed while open inbox items from others (a lead's `DONE:`, heartbeat alerts; not the chief's own note) or a fresh rex-agents permission request under the chief's owner hash wait on the chief,
the note naming them,
a question asked on that turn denied,
and all of them handed on the next prompt whatever still waits (held one prompt at most) (a request file older than rex-agents' longest wait not counted);
each offered question naming, just before its tag, when cos closes it (`COS_ASK_MIN` after the note, at most 14 minutes, local time), and cleared when asked as given;
a question asked, or closed unanswered, not offered again on a later turn whose note names another close time;
a cleared question left unanswered closed by the `PermissionRequest` hook after `COS_ASK_MIN` with a deny, uncleared and recording nothing, refused if asked again on that turn and handed again on the next prompt;
an answer whose PostToolUse comes after the close recorded once, as the human's;
the hook's wait ending, with no output, once the human's answer is recorded;
a call whose answers are still being recorded left cleared;
the chief's own untagged question closed with its own message, the turn's cos questions still offered;
the wait ending, with no output, once the chief's registry entry goes from `waiting` to another status;
and no wait outside a chief;
a chief whose chief.json lacks `asks` (started before its hooks read the dialog) told nothing and recording nothing;
one whose chief.json has `asks` but not `overdue` (started before it asked overdue decisions) told nothing on a lead's message and asked on the human's prompt;
a merge the ledger would refuse (a call cleared before this build names no ids) refused before it merges, nothing recorded;
a PreToolUse whose input has `answers` denied, and its PostToolUse, one whose PreToolUse never ran and a second of a cleared one recording nothing;
a tagged call on a turn whose note offered nothing (a `<reason-message` prompt with nothing past `COS_ASK_AFTER_MIN`), on an earlier turn, or with no turn id (no `prompt_id`, a state file with no `turn`) denied and not cleared, an untagged one let through;
on a turn the human did not type (a lead's message, the doorbell's line), the decisions waiting `COS_ASK_AFTER_MIN` minutes alone (at 120, ask #15 at an hour left for the human's prompt), asked on that turn, recorded as the human's (`via: dialog`) and offered once;
none while something waits on the chief, a turn that spends no hold;
and one closed unanswered never offered on such a turn, a newly overdue one offered alone, until the human's next prompt.
a merge label merging at the head it names (7 characters),
refused with nothing recorded and no `gh pr merge` once the head moved,
Hold recording nothing,
Merge when verified recording a standing approval at the head its label names,
its PR and its base (`via: dialog`) with no merge,
and recording nothing once the PR's base is another than the question's text shows (`its base is release now, not main as shown`),
each question offered once a session (a held merge and asks already asked not offered on the next prompt, the PR at its next head offered again) and Other text sending the PR back;
a merge of a PR the chief held after the question was asked refused with nothing merged;
a ready PR's question naming the rules the brief check's file at its head (`<worktree>/.cos/brief-check/<head>.md`) marks UNASKED,
before the PR it shows: `Adds 1 rule the ticket did not ask for: <rule>.` with ` Its brief check is incomplete, so there may be more.` for one id on two lines (one with trailing blanks and a CR) beside an asked rule,
and for 5 the first 3 joined by `; `,
each on one line and cut to 80 characters,
a cut one ending in `…`,
then `(+2 more in the PR body)`,
an UNASKED line under `## Writers` not counted;
` No brief check names this head's rules.` when the lead's terms ask for brief checks and its worktree holds one that names another head, or none at all;
and a session with no `COS_ROLE` recording nothing.
The hooks run there as a chief's do, under `claude` with no terminal (the fixture `ps`'s `FAKE_PS_AGENT` and `FAKE_PS_TTY`), that `claude` the process `chief.json` records (this test's own pid, as `FAKE_PS_AGENT_PID`).
`questions()`'s shapes: Approve and Reject for no option,
a lone option recommended beside Reject,
the first 4 options with the first recommended and the rest listed in the text,
a repeated option id shown whole and,
picked,
delivering that option,
not the first with its id,
and a ready PR's Merge,
Merge when verified and Hold,
an after= PR's question naming the task it waits for and offering Merge when verified and Hold alone,
its text showing the PR,
base and whole head that approves,
and Merge when verified offered only for a ledger's ready PR whose repo the merge list beside its ledger names,
a label the merge pattern does not match.
A ready PR's question adds nothing for its rules when its task names no brief, or its terms predate the brief check's file (its evidence's `rules` and any brief check go unread), or the file at its head holds `(none)`, asked rules alone, or an UNASKED line only under `## Writers`.
`covering()` taking a live standing approval only for a PR whose repo the `machine.json` beside its ledger lists (owner and repo in any case, spaces around a comma),
never for no list,
another repo or an entry that is no <owner>/<repo>,
and never for a Corgea repo (owner or name corgea),
listed in any case.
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
