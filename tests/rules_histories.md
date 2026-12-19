# rules_histories.py

Random histories of one PR's wakes on `tests/wake_harness.py`, with its clock and its fake sessions, each step checked against promises about `cos/bin/wakes.py`.
`tests/test_rules.py` (`HistoryTests`) runs a small fixed draw in `make test`; run a larger one by hand, in an environment of its own:

```
env -i PATH="$PATH" HOME="$(mktemp -d)" LANG=en_US.UTF-8 python3.13 -B tests/rules_histories.py . rules 20000
```

- The first argument is the cos checkout whose code runs, so one generator compares two: make an older one with `git archive <sha> | tar -x -C <empty dir>`.
- `rules`: every step, `cos set ... kinds` rules included, which start, end by removal and expire between any two others.
- `none`: every step but the rules.
  Two checkouts that behave alike print the same line: the count of histories and messages, and a hash of every message, replay and final doc.
- The last argument is how many seeds run, from 0.
  On a 12-core Mac 3000 take about 7 seconds, since `wakes.db`'s docs are kept in memory; `tests/test_wakes_store.py` covers the file itself.

It exits 1 when a history breaks a promise, and prints for each promise how many did, the first seed, and that history cut to the steps it needs, ready to write out as a test.

A history holds two kinds of event, up to three sessions and these steps: what GitHub shows changes (`flags`, `text`, `thread`, `sha`);
a pass reads it (`read`, or `settle`, which reads until the state is settled with every session reachable);
the clock moves (`wait`);
a session acks, pushes (forwarded by its branch, or carried by a subscribe), watches, ends, dies with no hook or resumes;
a rule is set or removed (`rule`).

The promises:

- `dropped`: no send, replay or pop-up names a kind a rule drops then.
- `once`: an event shown to a session is shown to nobody again, unless the next one asked for it, the first one ended, its ack delay passed or a rule changed what the PR shows.
- `acked`: no event comes again after its ack, unless a rule changed what the PR shows.
- `told`: a settled event was shown to somebody or is the missed one, and shown since a rule's start or end made it new or kept its wake from a session.
  It does not follow a wake that went missed while it waited and was then replaced by another state's.
- `offline`: no session is marked offline for no ack of a wake that a rule kept from it when it resumed.
- `text`: a wake's thread has a text read since the last rule change or since a rule kept the wake from a session, once the PR was read since.
  With no rule, a wake sent again keeps its first text, which this allows.
- `raised`: no step of a pass raised.

To add a step, write the `History` method of its name and give it a weight and its arguments in `STEPS`, or in `RULE` when mode `none` must not run it.
To add a promise, raise `Broken("<its name>", "<what broke>")` in `check`, which runs after every step, or in `shown`, which sees every wake tried.
