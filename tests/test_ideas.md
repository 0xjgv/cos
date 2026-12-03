`tests/test_ideas.py`: the suggestion box (`cos flag --idea`, then `cos distill`'s triage in `cos/bin/ideas.py`), run from a package copy whose `review_queue.py` is a stub `cos queue --json`, on temp ledgers; the session, `cos teammates`, notices and `gh` are stubbed.
Two ideas from two sources that the session gives one cause fold into one row counting 2 sources, ranked above a row of 1, and each row gets one ask for the human (`idea-ask:<ledger>:<cause>`, options build, later and drop), its first line the counts and each idea on a line;
an empty week runs the session for ideas with no cause and hands it each idea with its source, evidence and status, and a rerun asks nothing again and starts no session.
An open idea with no cause filed before the window's start starts no session in an empty week, and the triage still asks about it as a row of its own.
distill records a causes line naming an idea as an `idea` row in `outcomes.jsonl` and refuses one naming an item that is no idea, and an idea's null cause, counting both in the report.
A run files at most 3 asks, the most sources plus tasks with lessons on the cause first, then the first filed, ideas filed in one second included, and the next run asks the rest;
none while `cos queue` holds `COS_QUEUE_MAX` items, when its output is no JSON list, or when the cap is malformed, each said in the report, and as many as a raised cap leaves, its list counted though it exits 1.
A row the human drops is settled: its idea answered with the reason, and the source's ledger told once by an item to driver from `ideas`;
the idea filed again with nothing new folds into the dropped row and is answered, with no ask, and filed with a new evidence path it is asked again, the ask saying why.
A run that fails once its session would start still triages: a session that exits 1, and a run with no cos source repo to run it in, each file their ask and exit 1; a triage that fails too goes in the log before the run's own error, which stands.
A row keeps its ask through a change of its idea's cause: an open ask on the idea's own row `idea-<seq>` is the open ask of the row the cause puts it in, with no second ask, and dropped, it stays dropped and is settled under a later cause.
A row approved to build answers its ideas, a later one from another source included, tells each source ledger, and is never asked again; a later idea of a source already told, settled on the same ask, is told by an item of its own.
An answer that is not the human's build, later or drop reads as later, with a note, and leaves the idea open.
A dry run over a state with no closed task prints the triage, the ask it would file, the row it would settle and the decided rows, and writes no ledger, no `outcomes.jsonl` row and no report.
