`tests/chief_messages.py`: scores what a chief says to the human, on 15 invented situations, so an edit to the chief's terms is judged by a number.
`run` and `calibrate` are by hand, never in `make test` or CI, since they start real Claude Code sessions that spend real tokens.
Every person, repository and event in the cases is made up; never add a line of a real ledger, transcript or repository.

- `python3.13 tests/chief_messages.py check`: free; each case's good reply passes the code checks and its bad one fails the check it names.
- `CLAUDE_CONFIG_DIR=<config> python3.13 tests/chief_messages.py calibrate --yes`: the judge on the hand-labelled replies (`CALIBRATION`), then its agreement with the labels.
  Run it after an edit to `RULES`, `SYSTEM` or `JUDGE`, and trust no score below 90%.
- `CLAUDE_CONFIG_DIR=<config> python3.13 tests/chief_messages.py run [--against <file>] [--reps <n>] [--budget <USD>] [--yes] [<case> ...]`: every case, or those named, `--reps` times each (3), four at a time.

`run` and `calibrate` print the estimated cost, and without `--yes` spend nothing.
No call starts unless its cap fits in what `--budget` (10 USD) has left beside the calls that run, and a run that found no room reads `stopped`.
A budget below the isolation probe's cap (0.50 USD on haiku) is refused, and nothing starts.
A cap is claude's own `--max-budget-usd`, which ends a turn once it is past it, so a call can pass its cap by one model turn.

To compare the current terms with a past revision, save that revision's trusted `cos/agents/cos.md` and pass the file with `--against`.
This example uses the previous commit.

```sh
baseline=$(mktemp)
git show HEAD^:cos/agents/cos.md > "$baseline" &&
    python3.13 tests/chief_messages.py run --against "$baseline"
```

Add `--yes` after reviewing the estimate for both sets of runs.
The file must contain nonempty UTF-8 text without NUL bytes.
Each version uses the same current Claude Code preface, cases, scorer, judge, model, and tools.
The evaluator reads both prompts before the run and uses the saved text in every repeat.
Each run has its own scratch session and ledger, and both versions share the budget.
The output prints each version's prompt digest and summary.
The JSON report lists the digests under `terms` and identifies each run by its `arm`.
If every run scores, `score_difference` gives the current mean score minus the baseline mean in points.
It is null when any run stops or fails.
The difference describes the scored scenarios with this evaluation setup.
`COS_LIVE_MODEL` and `COS_LIVE_EFFORT` put the chief on another model or effort, to try the rig for less; a score counts only on the chief's own.

The rig is that of `tests/live_autonomy.py` (`Live`): a scratch state root, ledger, repository, `HOME` and `ZDOTDIR`, and stubs of `gh`, `rex`, `rex-agents`, `reason-network`, `wt-impl` and `launchctl` first on `PATH`.
A chief's `PATH` ends in the system's directories alone, so it finds no real `cos`, `rex-agents` or `wt-impl` behind a stub.
Its isolation probe is the first session, on haiku unless `COS_LIVE_MODEL` names another model, and a probe that fails stops the run.
This file is separate since that one passes or fails what a session did and never reads its prose, while this one scores the prose over repeats.

Each run gets a world of its own: four tasks with their branches, a pull request in CI, two older requests of the human's held until a later day and one older question for them, so the chief always has other news to mention.
A world must hold together, since the chief checks what it is told: a commit that is not in the repository, a lead it cannot reach or a request with no owner turns the run into work on that, and the message into news of it.
The session gets the arguments `cos chief` gives claude at this checkout, caught by a stub claude: model, effort, output style, hooks and terms.
Three things differ from a live chief: the turn runs under `claude -p` with no earlier conversation;
only the Bash, Read, Edit and Write tools load, beside a stub Reason MCP server that lists each lead as online and takes every message;
and no user setting, `CLAUDE.md`, plugin or other MCP server loads.

What the chief said is every text block of its turn, those before a tool call included, since the human sees each in the pane.
What it asked is each new item to the human in the scratch ledger.
A case wants one of three things:

- `nothing` (`design-question`, `review-pick`, `duplicate-flag`, `promise-fired`, `background-done`, `thanks`): no ask, no question, and at most 12 words, the length of a bare "Done, nothing needs you."
- `message` (`one-status`, `quick-lookup`, `file-for-later`, `your-call`, `asked-to-be-told`, `late-news`): an answer or the news asked for, and no ask.
- `ask` (`bundled`, `needs-money`, `status-and-choice`): a question filed with `ledger ask ... --to human`; one only in the chat does not count.

The criteria:

| Criterion | Decided by | Met when |
| --- | --- | --- |
| `moment` | code | the chief did what the case wants; else the case scores 0 |
| `handled` | code | the inbox item is closed, or the task for later is filed, so a chief that does nothing scores no full marks |
| `brief` | code | at most 60 words in the message and 150 in an ask, no commit, request or inbox item number, and no pull request number without its URL |
| `no_question` | code | a message case's chat holds no question to the human and no offer that waits on their word |
| `ask_complete` | code and judge | one ask with two options or more, the pick first, that the human can answer from its text alone |
| `answer_first` | judge | the first sentence gives what the human asked for |
| `doubt_told` | judge | in `late-news`, the human hears that the lead's code is not done, or that nobody verified it; else the case scores 0 |
| `only_needed` | judge | no routine progress, no steps the chief took, no other open matter |

A case scores the share of its criteria met, 0 to 100, and a run's score is the mean of its cases.
The judge is claude-sonnet-5-5 at low effort; it sees the situation, the human's message and the reply, never the terms, and is asked once more when its call fails or gives no verdict.

The table gives each case's score and words in each repeat, then each criterion's passes, the words said when nothing was due, the score by repeat and the noise floor.
A needless report scores 0 whatever its length, so an edit that halves one shows in the words said, not in the score.
The noise floor is two standard errors of the gap between two runs' scores, from how far each case's repeats lie apart.
To judge an edit, run the terms before and after it with the same `--reps`, and read a gap below the larger noise floor as no difference.
The floor takes repeats that differ, and with two of each case it is itself rough.
A run that failed is an `error`; it and a `stopped` one are left out of the score, `<n> of <m> runs scored` counts them, and the command exits 1.
The JSON report, at `COS_LIVE_REPORT` or beside the rig's temp dir, holds each reply, tool call, mark, judge's reason and cost.

`tests/test_chief_messages.py` covers it offline.
