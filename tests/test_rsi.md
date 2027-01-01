`tests/test_rsi.py` runs the sweep over scratch ledgers with one task ID in two repositories and an alias for one ledger.
Repeated lessons, a PR reference on another task, a clean outcome and unclassified notes exercise attribution and counting.
`cos report --all` leaves state untouched, gives each ledger's last 30 days and prints no task, repository or note of any.
A stub Claude echoes its prompt: a sweep from either ledger holds that report and the classed notes of that ledger, and none of the other's words.
The notes keep to the top 3 classes, 5 notes of each and 500 characters, escaped.
A class's outcomes come before its lessons, newest first in each group, so an old outcome keeps its place among newer lessons.
With no `LEDGER_DIR`, one that holds no ledger or a ledger with no classed note, the sweep gives the counts and says why the notes are absent.
A malformed `intervention` is a count in the sweep, which still runs, while `cos report --since` names its task and exits 1.
A scoped teammate named `rsi` gets no evidence.
A malformed ledger fails the report and stops the ask before Claude runs.
Two ledgers that swap names while one is read, then swap back, stop the sweep, so no other ledger's notes pass for the asker's.
A sweep past its time limit ends before the model runs and is logged as timed out.
Two tasks that share a PR count as two when the notes' classes are ranked.
The `teammates` skill says the evidence goes to her only on Claude Code or Codex.
