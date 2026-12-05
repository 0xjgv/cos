`tests/test_queue.py`: `cos queue` ranking across ledgers (a prompt-waiting lead, asks oldest first, ready PRs, stalled PRs, each PR as its `PR` object's `last` from a stub admin `/query`;
a ready PR held by its after field alone listed last of the ready PRs with its `after`, which only a standing approval approves (`cos decide` and `--next`'s `a` refused before any `y`), and after nothing once that task's PR reads merged;
off the merge list, that refusal tells the human to approve it once that PR has merged and names no `--standing`;
an alert an earlier build asked the driver and the chief's items left out;
a live standing approval (at an older head or the one shown) listing its PR last as its ready item,
`merging` `not judged at <sha7> yet`,
until a `standing-lapsed:<seq>:` note ends it,
then `merging when verified: waits on <why>` from a `standing-waits:<seq>@<sha7>:` note at its head (the rendered line exact) and not judged again from a note of another head,
an approve and a second standing approve refused by `cos decide` and `--next`'s `a` with nothing recorded,
the asker never asking it,
the human's reject sending it back and ending the approval,
its next head a plain ready PR,
and a `standing` field set by `ledger set` making nothing merging;
a lapsed approval keeping its PR in `cos queue` with `approval lapsed: <why>` on its own line under the row (`lapsed` in `--json`), as a ready PR, then, not ready and flagged with a review thread, as a stalled one, until the human's reject takes it out, its next head a ready PR with no why;
a reject at the PR's head that predates the approval and its lapse leaving the lapsed PR listed, and a reject after the lapse taking it out;
an after= PR off the merge list, which offers no merge, left out of the asker's questions while `cos queue` lists it;
a task whose history `ledger show` cannot read listed as a stalled PR, ready or not, flagged or not, its ask `its history could not be read: <line>`, with one stderr line, its standing approval unread, so not merging;
a ready PR off the merge list (`machine.json`'s `merge_repos` beside the ledgers, which names o/r in every case but this) offered Merge and Hold alone, `cos decide --standing` refused with `not_listed` and nothing written, and a standing approval recorded while it was listed making nothing merging;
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
a PR whose only red check GitHub never started for billing (`prstate.derive` of the node, past its `no_checks` grace) listed ready, its status ok with `checks BLOCKED`;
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
a `watch:ready:` approve merging then calling `PR.decide` keyed `decide:<url>:<sha>:approve`, a note keyed by its reason's digest, a reject naming who was told or exiting 1 when nobody was, a refused repeat, a failed merge calling nothing;
a `watch:ready:` approve merging only into the base its `PR` object's `last` read shows at the ready head: no `gh pr merge` and no `PR.decide` when GitHub shows another base at that head (`its base is release on GitHub, not main as shown`) or when `last` is at another head (`cannot check its base: none was read`),
and a merge once GitHub shows that base),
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
a merge label merging at the head it names (7 characters), refused with nothing recorded and no `gh pr merge` once the head moved, Hold recording nothing, and Other text sending the PR back at its next head, where it offers Merge when verified too;
Merge when verified recording a standing approval at the head its label names, its PR and its base (`via: dialog`) with no merge, and recording nothing once the PR's base is another than the question's text shows (`its base is release now, not main as shown`);
a merge refused with nothing recorded and no `gh pr merge` when GitHub,
read right before it (the stub `gh`'s `github-<n>.json`, which each Restate sync writes as Restate reads the PR),
shows another base (`its base is release on GitHub, not main as shown`) or head than the question while Restate still reads the old;
a merge the ledger would refuse (a call whose state names no ids) refused before it merges, nothing recorded, and its question handed again by `cos asker --wait`;
two `PostToolUse` runs at once on one call (cos's hook installed twice, both started while the test holds the call's state lock and released once each notes it waits on it) recording the answer once, the other saying and recording nothing, and leaving the call neither cleared nor answering;
an asker whose conversation changed (`/clear`) moving `asker.json` to the new one at its next cleared question, so its answer records;
a tagged question from outside the process `asker.json` records (another pid, a `claude` nested under the asker in a `ps` stub's table, or a `ps` that fails) denied as not the ledger's recorded asker, `asker.json` unchanged and nothing recorded;
a hook that reaches `asker.json` while the test holds `asker.json.lock` waiting until it is released, then reading the new asker's record written meanwhile, denied and leaving it;
a question whose check raises (`asker.json.lock` read-only) denied with `cos: cannot check this question (PermissionError: ...); nothing recorded`, and its answer recording nothing;
a call a killed `PostToolUse` left answering no longer answering once the next question is cleared;
a ledger whose folder name has a space (`team x`) handing `[cos team x:ask:#13]` and recording the answer `via: dialog`;
a question whose text holds `[cos ` before its tag, in a ledger whose folder name holds `[` (`a[b`), recording the answer under the tag's id;
a ready PR the human held, which the chief then held and released at the same head, handed again by the `cos asker --wait` that ran throughout, once that wait has read it gone;
past 100 asked (a seeded state of 103 waiting questions and one no longer waiting) the question no longer waiting dropped, the one left unasked handed next rather than an asked one again, and a question cleared with Restate down keeping the asked ready PRs, so none is handed again;
an answer whose record raises (the state folder unlistable, so reading the queue raises `PermissionError`) saying `cos: <id>: PermissionError: ...; asked again while it still waits`, recording nothing, and handed again by `cos asker --wait`;
a merge of a PR the chief held after the question was asked refused with nothing merged;
a dialog's merge and send-back refused with nothing recorded and nothing merged once each task moved to another PR at the same head (`its PR is <new> now, not <old> as shown`), off the merge list too, and the new PR's question then merging it;
a send-back from a dialog left open while the PR was approved elsewhere to merge when verified refused as no question the asker asks now, the approval left standing;
and a `ledger board` read that fails once (`board-fails`) while Restate is up keeping every question asked, so the next wait hands the next decision, not the first again.
The hooks run there as the asker's do, under `claude` with no terminal (the fixture `ps`'s `FAKE_PS_AGENT` and `FAKE_PS_TTY`), that `claude` the process `asker.json` records (this test's own pid, as `FAKE_PS_AGENT_PID`).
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
each ready PR's text showing the PR,
base and whole head its answer acts on,
on the merge list or off it,
and Merge when verified offered only for a ledger's ready PR whose repo the merge list beside its ledger names,
a label the merge pattern does not match.
`covering()` taking a live standing approval only for a PR whose repo the `machine.json` beside its ledger lists (owner and repo in any case, spaces around a comma),
never for no list,
another repo or an entry that is no <owner>/<repo>,
and never for a Corgea repo (owner or name corgea),
listed in any case.
`--next`'s press recording, for two options that share an id, the option the human picked, not the first with its id, with or without a typed reason.
`keystroke()` on a pseudo-terminal leaving a pasted key's rest for the reason prompt.
Stubbed rex, rex-agents and reason-network, temp state roots.
