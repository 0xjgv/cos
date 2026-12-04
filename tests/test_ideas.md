`tests/test_ideas.py`: the suggestion box (`cos flag --idea`, then `cos distill`'s triage in `cos/bin/ideas.py`),
run from a package copy whose `review_queue.py` is a stub `cos queue --json` that logs the state root it reads,
on temp ledgers written by the real ledger,
whose `answer` to an item,
and `ask` in a ledger,
the test can make fail;
the session, `cos teammates`, notices and `gh` are stubbed, and the human's decisions are the real `ledger decide --answer` from a fake human terminal (`tests/fixtures/bin/ps`).
Two ideas from two sources that the session gives one cause fold into one row counting 2 sources,
ranked above a row of 1,
and each row gets one ask for the human (options build, later and drop),
keyed `idea-ask:<ledger>:<the idea seqs it covers, in order and each once, joined by +>`,
its first line the counts and each idea on a line;
an empty week runs the session for ideas with no cause and hands it each idea with its source, evidence and status, and a rerun asks nothing again and starts no session.
An open idea with no cause filed before the window's start starts no session in an empty week, and the triage still asks about it as a row of its own, `#<seq>`.
distill records a causes line naming an idea as an `idea` row in `outcomes.jsonl` and refuses one naming an item that is no idea, and an idea's null cause, counting both in the report.
The box files at most 3 asks a week, the most sources plus tasks with lessons on the cause first, then the first filed, ideas filed in one second included, the next day's run none, and a run a week on asks the rest;
none while `cos queue` holds `COS_QUEUE_MAX` items, items whose ids are no strings included, when its output is no JSON list, or when the cap is malformed, each said in the report, and as many as a raised cap leaves, its list counted though it exits 1;
`cos queue` is read under the triage's state root, not the root of a `LEDGER_DIR` set elsewhere.
A row the human drops is settled: its idea answered with the reason, and the source's ledger told by an item to driver from `ideas` keyed `idea-outcome:<ledger>:<idea>:<ask>`;
the idea filed again with nothing new folds into the dropped row and is answered, with no ask, and the same idea filed with a new evidence path is asked again, the ask covering every idea of the row and saying why.
The same idea, sender and evidence filed again after a drop, which the session gives no cause, joins the dropped row and is answered, with no ask.
An idea filed from another source while the row's ask waited files no second ask, and after the drop it is new evidence, which the drop never covered: the row is asked again and nothing is settled.
A row keeps its ask through a change of its idea's cause: the open ask on the idea's own row is the ask of the row the cause puts it in, with no second ask, and dropped, it stays dropped and is settled under a later cause.
An idea moved from one cause to another keeps the decision of the ask that covered it (later), whatever a later drop on its old cause's ask, which covered only another idea.
Two rows asked about apart that merge under one cause show both open asks and file no third; built on one ask, the row still waits on the other, its ideas open, and the other's later drop is the row's.
Two such rows, one ask built by the human and the other closed by the driver with a plain answer, are building, and both ideas answered so.
A dropped idea filed again asks no one and is answered with the drop when the session gives only the refile a cause, and when it brings fewer evidence paths, joining the dropped row.
An idea dropped with another, moved to a cause of its own, then filed again by its sender with the path the ask showed under the first cause, brings nothing new: no ask, and it is answered with the drop.
An idea from another source that its sender answered before a run read it is no new evidence for a dropped row.
An idea of the same sender with the evidence a drop showed joins the dropped row and is answered with the drop, and after it moves to a cause of its own, the same idea filed again takes that drop too, with no ask.
An idea dropped with one evidence path, then asked about and dropped again with another under a second cause, asks no one when filed again with the first: the human saw both.
One run files one ask for an idea filed under two causes, the second row shown waiting on it, and the drop answers both;
a row waiting on an ask that an ask filed this run reaches too shows both;
a row whose idea an ask filed that run reaches, with a new path under another cause, is not settled by the older drop, waits on that ask, and the human's build answers both.
Rows never share an ask: two causes past the key's length that share a prefix, a cause spelled like an uncaused idea's old label, and a ledger whose name holds a space each get their own.
A decision recorded without its answer (the ledger stopped between the two writes) decides the still-open ask: the row is settled, the ask answered from the decision, and another decision on it refused, before a run answers it and after a run fails to;
the run leaves the driver the decision by an item from `ideas` keyed `idea-decided:<ask>`, though the ask's answer fails, and once the driver closes it, the retry that answers the ask files no other;
a log holding `cos decide`'s own copy for the driver but not the answer gets no second copy.
A plain answer, though it names the human as its actor, is no decision, and a decision that is none of build, later or drop is not one either: each reads as later with a note naming it, and leaves the idea open.
A settle whose second answer fails tells about both ideas, answers the first only, says the failure, and counts no row settled; the retry answers the second and files no second tell, so each idea is told once.
A tell its source closed before a run answered the idea is not filed again; an idea whose answer failed after its source was told of a drop, asked about again and built, is told of the build on a key of its own and answered with it.
A settle whose tell fails leaves the idea open, says the failure and counts no row settled; the next run tells and answers it.
An idea whose sender's ledger is not on this machine is answered with the drop untold, the report saying so, and its row counted settled.
A settled idea with no cause is not counted among the open ideas with no cause.
Two ledgers, `team ledger` and one named as that name's hash, each tell one source about their idea #1 by keys of their own.
A row approved to build answers its ideas, a later one from another source included, tells each source ledger, and is never asked again; a later idea of a source already told is told by an item of its own.
Only a flag's taskless idea is in the box: a question with an IDEA header on the task of a lead named `ideas`, one from the driver and one with no header are not, and start no session.
A last line with no newline, which the ledger never committed, is no idea: no ask and no session.
An ask holds its ideas in its key, so a run that stopped right after the ledger took it loses nothing: `outcomes.jsonl` left holding only the causes, a retry files no second ask, and the human's drop settles the idea.
A row of 22 ideas in a ledger with a 64-character name, whose seqs overflow the ask's 128-character key, gets one ask covering the 21 newest, its key 128 long; dropped, the idea it left out, from a source it covered and with no evidence, is answered with the drop.
When the idea left out comes from a source of its own, the next ask covers it first, then the newest that fit, and its drop answers all 22.
A row of 12 ideas whose lines pass the 4000 characters `cos queue` shows of a question gets an ask covering the newest whose lines fit, under 4000 characters, with the evidence of those it covers and the report's path last; dropped, the next ask covers the ideas it left out.
A row whose first idea and its evidence alone pass 4000 characters is not asked, says so, and leaves the run's one slot to the next row.
An open ask on the box's key prefix whose key names no ideas is ignored and named in the report,
and so is one on a task,
one from a lead,
one with other options,
one naming ideas filed after it,
and one naming ideas filed before it out of order,
twice or zero-padded: each row gets an ask of its own.
Only settle's own answer carries the decision it names to an idea filed again: an idea answered from `ideas` naming the ask the human built in words of its own, in settle's words before the human decided, or in settle's words for a drop the human never gave, filed again, is asked about.
An evidence path holding a tab shows it escaped, as Python writes the path, in the ask and the report.
A run that fails once its session would start still triages: a session that exits 1, and a run with no cos source repo to run it in, each file their ask and exit 1;
a triage that fails too goes in the log before the run's own error, which stands;
a triage that fails after the run returned its failure adds no notice of its own.
A run with an empty box writes its report, saying so, and links it from the day's report.
A dry run over a state with no closed task prints the triage, the ask it would file, the row it would settle and the decided rows, and writes no ledger, no `outcomes.jsonl` row and no report;
at `COS_QUEUE_MAX` 1, with `cos queue` listing an ask decided but open, it counts the slot its answer would free and would ask.
A ledger the state root names more than once (a symlink beside it, or a symlink that is all that is left of a moved or renamed ledger) is one ledger: it gets one ask per idea,
keeps its decisions and causes under any of its names,
tells no source twice after a rename,
and a task filing through two names of its ledger is one source,
told in the ledger behind them.
