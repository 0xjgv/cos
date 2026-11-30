`tests/test_durable_decide.py`: the ready-to-merge path end to end through `tests/durable_harness.py` with a stub `gh` (the poller test's fixtures, plus the merge-method read and `gh pr merge`) and the harness's stub `reason-network`: `cos watch` on an approved,
green,
mergeable PR giving one `--notify` pop-up per head across ticks (to `machine.json`'s notify person's `cos-actions` session when it names another person) and a `watch:ready:` item in `cos queue`;
`cos decide … reject` recording the decision in `PR` state and sending the reason to the owner;
the same idempotency key returning the first answer with one invocation, an approve at that head refused by the handler, the item gone;
a new head sha popping up again and listing the item, whose approve merges at that head with `--match-head-commit` and records it;
`PR.decide` refusing a bad sha, verdict or blank note, a reject reaching nobody still recorded with `told: null`, a repeated note recorded once, a second reject at a head refused and one at a new head sent to the stored address of a subscriber Reason does not resolve;
a PR with no checks kept out until the no-checks wait (`COS_NO_CHECKS_S=2`) ends, then popping up once, its wait restarting with no `ready` at a new head;
a PR subscribed by a push alone neither popping up nor listed until that session runs `cos watch`, which records it `via: watch`.

A rejection for a subscriber in a Herdr terminal goes over Reason to its session's address, as any other's does, and nothing is typed into the terminal.
