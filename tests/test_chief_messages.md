`tests/test_chief_messages.py`: the free part of `tests/chief_messages.py`, with a fake `claude`, so it starts no session and spends no token.
Every case's good reply passes the code checks and its bad one fails the check the case names, and a bad reply planted as a good one, or a good one as a bad, is reported by name.
The calibration set labels each judged criterion both met and not met, and only on cases that criterion applies to.
Each code check fails alone,
on a reply that differs from a passing one in the one thing it decides: a word over the 12 a silent chief may say,
an ask or a question when nothing was due,
an inbox item left open,
one that came beside the human's own words too,
a question or an offer in the chat (a quoted one passes),
a message due and not sent,
one filed as an ask,
a word over 60,
a bare commit,
pull request or request number (a pull request's passes beside its URL),
and an ask with one option,
the wrong pick first or a twin.
The wrong moment scores 0, else each criterion counts the same.
The noise floor matches a value worked out by hand, is none with one repeat, and reads as unknown when no case's repeats differ.
A call that could pass the budget never starts, one of unknown cost is charged its cap, and one with no room waits for the call that holds it, and stops once none runs.
A judge call that fails or gives no verdict is made once more, and a second failure is the run's error.
A run on the real rig, ledger and `cos chief`: the fake claude gets the terms `cos terms` renders, the chief's model, effort and output style, and a `PATH`, ledger, state root and `HOME` inside the rig, the system's own directories aside;
a silent, a reporting and an asking case each score what their reply earns, a judge's no takes its criterion away, a task for later that was not filed reads as not handled, and a session that ended in an error is an `error` with no score.
Without `--yes` a run prints its estimated cost, starts nothing and exits 0; with it, a budget below the isolation probe's cap starts nothing and exits 2.
An unknown case exits 2 either way.

With `--against`, the preview counts both versions without starting a session.
A missing file, whitespace alone, invalid UTF-8, or a NUL byte exits 2, as does using `--against` with `check` or `calibrate`.
The paired run uses both saved prompts even when the file and freshly rendered prompt change after the start.
The fake claude sees the same model, effort, and case in distinct sessions and ledgers, with `COS_TERMS` cleared so the startup hook keeps the saved prompt.
The two versions share one evaluator and isolation probe.
The report gives each version's digest and score, and the difference only when both sides finish scoring.
