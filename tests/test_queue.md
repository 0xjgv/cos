`tests/test_queue.py`: `cos queue` ranking across ledgers (a prompt-waiting lead, asks oldest first, ready PRs, stalled PRs, each PR as its `PR` object's `last` from a stub admin `/query`;
a ready PR held by its after field alone, an alert an earlier build asked the driver and the chief's items left out;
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
`cos queue --serve` refusing a request with no or a wrong token, a foreign Host, Origin or content type, or inside an agent, or a head of 6 characters, and recording a good one, its option's answer sent to the lead.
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
a tagged call in the chief (`COS_ROLE=chief`) or in a session with no `COS_ROLE` denied, naming `cos asker`, and recording nothing, an untagged one let through, and the chief's prompt filed as a request with no decision handed to it;
a merge label merging at the head it names (7 characters), refused with nothing recorded and no `gh pr merge` once the head moved, Hold recording nothing, and Other text sending the PR back at its next head;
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
past 100 asked (a seeded state of 102 waiting questions and one no longer waiting) the question no longer waiting dropped, the one left unasked handed next rather than an asked one again, and a question cleared with Restate down keeping the asked ready PRs, so none is handed again;
an answer whose record raises (the state folder unlistable, so reading the queue raises `PermissionError`) saying `cos: <id>: PermissionError: ...; asked again while it still waits`, recording nothing, and handed again by `cos asker --wait`;
and a merge of a PR the chief held after the question was asked refused with nothing merged.
The hooks run there as the asker's do, under `claude` with no terminal (the fixture `ps`'s `FAKE_PS_AGENT` and `FAKE_PS_TTY`), that `claude` the process `asker.json` records (this test's own pid, as `FAKE_PS_AGENT_PID`).
`questions()`'s shapes: Approve and Reject for no option,
a lone option recommended beside Reject,
the first 4 options with the first recommended and the rest listed in the text,
a repeated option id shown whole and,
picked,
delivering that option,
not the first with its id,
and a ready PR's Merge and Hold.
`--next`'s press recording, for two options that share an id, the option the human picked, not the first with its id, with or without a typed reason.
`keystroke()` on a pseudo-terminal leaving a pasted key's rest for the reason prompt.
Stubbed rex, rex-agents and reason-network, temp state roots.
