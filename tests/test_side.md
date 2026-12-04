`tests/test_side.py`: `cos side`, the chief's side pane.
Opening it, against a fake Rex (one session, one tab, its panes in a JSON file): `side.open_pane` splits the chief's pane to the right at 33%, labelled `cos-side:<ledger>`, unfocused, running `env -u <agent variables> cos side <ledger>`;
a second open reuses the live pane and splits nothing;
a pane with the label that shows only a shell (a husk) is closed and replaced, and another ledger's pane is left alone;
a chief pane Rex does not know raises `leadpane.Error` and splits nothing;
its label lacks rex-agents' worker prefix, the only panes `cos restart-stale` types into (the doorbell's block is checked in `tests/test_chief.py`).
On a Claude Code chief's ledger (`chief.json` with `asks`): `side.todo_layout` draws the to-do,
a rule,
the line counting this ledger's decisions (a held PR and one merging when verified not among them) and the rest in `cos queue`,
the problems and `q quit`,
never more rows than the pane has,
and `No decision waits` with none;
`side.decisions` keeps every ledger's decisions (asks and ready PRs not held, cos watch's included, no prompt), oldest first and one of unknown age last.
`side.todo_layout` draws them above that line under `WAITING ON YOU (N)`, read-only, each with its age, ledger, icon and short title, and `None here` in the line when only other ledgers' wait.
One past `COS_ASK_AFTER_MIN` gets `!`, counted in the header, and bold red with `links` set (15 minutes when unset or not a number; at 1 a 5-minute one is marked); on short panes it keeps the oldest with a `… N more` row and never draws more rows or columns than the pane has.
On a Codex chief's pane the same list shows between the merge order and the next row, at 80 and 40 columns, and on short panes the selected ask's options still show.
The pane on a Claude Code chief's ledger lists its ask and another ledger's, each with its ledger and age, `!` and bold red under `COS_ASK_AFTER_MIN=0`, and `a`, Enter, `1`, `r` and `j` record nothing.
The other cases run on a Codex chief's ledger (`harness: codex`), whose pane decides.
Drawing it, as a function of the items, the selected one, whether `?` shows the keys and the terminal's size: the to-do first and always open (a line counting each owner's requests, then the request lines, or the placeholder alone), with no `t` on the pane;
with four asks of four options each,
every option and the next row drawn at 80x12 and 40x12 and the options hidden at 107x9 and 40x7 (`side.layout` says so) with no next row,
the notice above the keys at 80x6,
107x9,
40x6 and 40x7 and no Enter or `1-N pick` among them,
below 60 columns the question drawn whenever its options are,
a long option wrapped under its own text with no `…` and counted hidden when the rows cannot hold it,
the question's text and the list giving way before the to-do at 80x14;
a list cut to one row showing the selected row alone, and at two rows with a `+N more` row;
on a 24-row pane with 20 requests the to-do cut to a third of the rows with a `… 15 more` row, the selected row and its options still drawn, and on a pane of 5, 6 or 8 rows the to-do giving up its rows to the selected row;
a row naming the selected item's recommended action and its key (an ask with and without options, a ready PR, a held one, one merging when verified, a prompt, a stalled PR, none);
one row per item with its kind's icon, short title, age and task, `▶` on the selected one and `⏸ held` in place of a held PR's task;
a task too wide for the row cut to leave the title 10 columns;
a long list windowed around the selection with a `+N more` row;
on a pane of 5, 6 or 8 rows (two problems at 8) the selected third row drawn;
the line counting other ledgers' items;
the selected item in full below the list (its short title, id, task, PR, status and diff, whole text (all of it when the title is cut to the width), options with `★` and `(recommended)` on the first, a wrapped option hanging under its own text, a prompt's focus line);
the key line on the last row, in words, only the keys the selected item takes (an ask with two options, three, none; a ready PR; a held one; one merging when verified; a prompt; a stalled PR; none selected), `j/k move` with two items, and broken between keys at 40 columns;
`?` showing every key (Enter, 1-9, a, r, n, /, s, j/k, q) in place of the selected item at 100 and 40 columns, and at 80x24 and 40x24 with ten asks and twenty requests;
never wider or taller than the terminal;
at 72 and 40 columns no line cut inside a word (each word before a `…` is a word of the pane drawn uncut), the to-do's long request title and the key table included;
the problems, the last key's result and the key help winning the rows;
and below 60 columns the to-do's count line, the next row in two rows at most, the counts and the selected item's title and options.
The merge order (`side.merge_order`, from a fixture board and Restate read): ready PRs first,
then the rest by PR number,
each after the listed task it waits on (`after=`, `wait_for`),
an `after=` ending once that task's PR reads merged though the task is still open,
a held PR `held`,
one the human rejected at its head and PR `sent back` and ranked with those not ready,
an unread one `not read`,
a merged one dropped,
and with no Restate read the same order by dependencies;
a PR after a task with no PR that waits on another PR placed after that PR, a `wait_for` counted only while its task is blocked, a `pr` with escapes after a PR URL, an int `pr`, a task with no id, an int `held` and `checks` of `None` left out without a crash;
each status word from a fixture `PR.last` (`checks running`, `conflict` over `failing`, `changes requested`, `in review`, `ready`);
drawn between the to-do and needs you at 80 columns as position, number, title and status to the right edge, with `… 2 more` past five rows, and no escape unless `links` is set, then each PR number an OSC 8 link and the rows otherwise the same;
below 60 columns the number and status only;
at 80x24, 80x16, 80x12, 40x20 and 40x10 with a three-option ask, every option drawn, the section at most five rows and its `… N more` row when cut, never taller than the pane;
on a Claude Code chief's pane, under the to-do and its rule.
The open requests come from `board.requests_lines` given the ledger's board, uncut, `no open requests` when it returns none and a read failure named.
After a refresh the selection follows its item where it moved, then its id to a new head, else stays at its place.
Reading a key through a pipe: an escape sequence (an arrow, an SS3 arrow, Shift+Up, F5) is one key whole, two arrows in one read are two keys, and a lone ESC and an Alt key are one each.
Refreshing it,
with `review_queue.queue` stubbed: a pass is held by the item's instance (its id, head and time),
so a ready PR skipped at one head shows again at the next though no refresh missed it,
and a pass is forgotten once the queue no longer lists the item,
and each lead pane's records are cached across refreshes.
Running it on a pseudo-terminal,
on a scratch ledger whose chief is the test's own process (a stub `reason-network` that logs each send),
with stub `ledger` (the real CLI),
`rex-agents` and `rex`,
`tests/fixtures/bin/ps` showing a human's terminal,
and Restate at a closed port: it refuses with exit 3 and records nothing when an agent marker (`CLAUDECODE`) is set,
`tests/test_human.py` running every marker through the check;
an ask filed on its ledger, and one on another ledger beside it (as the count line), shows within a quarter of the minute between Restate reads, with `COS_STATE` pointing elsewhere;
a key pressed as a refresh brings an item to the selection is not applied, and says so (with a 10 s grace, run as `side.py` itself, so a loaded machine cannot outrun it, then ended by SIGUSR1 so the test does not wait it out);
the waits allow 60 s and return once their check passes.
The cases that only wait the grace out run `side.py` itself with a 0.2 s grace, under the `python3` its `#!` line finds on PATH, as `cos side` runs it.
Shift+Up and F5 on an ask with five options decide nothing, leave the selection and say so, and a `k` after them moves it;
`r`, then a reason typed at its prompt, rejects the selected ask through `cos decide`'s code: the decision event is the human's, the chief gets the answer over Reason, the pane shows nothing waiting and stays open, and `q` closes it with exit 0;
`j` and the arrow keys (CSI and SS3) move the selection, a key then acts on the selected (second) ask, the item at its place is selected next, `?` shows every key, and the next key (an `a`) only closes them: the selected item shows again and nothing is decided;
then `t` decides nothing and says it does nothing here, pointing at `?`;
with a stub Restate admin answering one `PR.last` and a stub `gh` that leaves a mark if called,
a task with that PR shows as ` 1 #11 … ready` under `MERGE ORDER (1)`,
its number an OSC 8 link in the terminal's bytes,
then after `ledger decide c reject` at its head shows `sent back` within a quarter of the minute,
and `gh` is never called;
at 107x9 an ask with four options shows `options hidden: enlarge the pane`, and `1`, Enter and `a` decide nothing and say so.
