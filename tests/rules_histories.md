# rules_histories.py

Random histories of one PR's wakes on `tests/wake_harness.py`, with its clock and its fake sessions, each step checked against promises about `cos/bin/wakes.py`.
`tests/test_rules.py` (`HistoryTests`) runs a small fixed draw in `make test`; run a larger one by hand, in an environment of its own:

```
env -i PATH="$PATH" HOME="$(mktemp -d)" LANG=en_US.UTF-8 python3.13 -B tests/rules_histories.py . rules 20000
```

- The first argument is the cos checkout whose code runs, so one generator compares two: make an older one with `git archive <sha> | tar -x -C <empty dir>`.
- `rules`: every step, `cos set ... kinds` rules included, which start, end by removal and expire between any two others.
- `none`: every step but the rules.
  Two checkouts that behave alike, and store the same docs, print the same line: the count of histories and messages, and a hash of every message, replay and final doc.
- The last argument is how many seeds run, from 0.
  On a 12-core Mac 3000 take about 7 seconds, since `wakes.db`'s docs are kept in memory; `tests/test_wakes_store.py` covers the file itself.

It exits 1 when a history breaks a promise, and prints for each promise how many did, the first seed, and that history cut to the steps it needs, ready to write out as a test.

A history holds two kinds of event, up to three sessions and these steps: what GitHub shows changes (`flags`, `text`, `thread`, `sha`);
`base-moved` shows only with no other kind open, on a PR ready but for it, and a stub answers the base check;
a pass reads it (`read`, `blip`, a read that finds other kinds than the ones before and after it, or `settle`, which reads until the state is settled with every session reachable);
the clock moves (`wait`);
a session acks, pushes (forwarded by its branch, or carried by a subscribe), watches, watches with the next step before any pass (`join`), ends, dies with no hook, resumes, or gets sends that nothing says it read (`unread`);
a session acks, ends, resumes or watches while the next wake is on its way to another, or resumes elsewhere while it is on its way to where that session ran before, a send that then fails (`meanwhile`);
a rule is set or removed (`rule`).

The promises:

- `dropped`: no send, replay or pop-up names a kind a rule drops then.
- `state`, `text`, `popup`: a wake sent or replayed, and a pop-up, name what the PR's last read shows, a thread in that read's words.
- `once`: an event shown to a session is shown to nobody again, unless the next one asked for it, the first one ended, its ack delay passed or a rule changed what the PR shows.
  One case is let through, as on main: a session that resumes while the event is on its way to another is shown it too, and that other one can get it again once the first ends or lets its ack delay pass.
- `acked`: no event comes again after its ack, unless a rule changed what the PR shows.
- `late`: the last session shown the missed event can still ack it, unless another is offered one or the event is due again.
- `unseen`: an ack answers only an event that some session was shown since it was last due again: made new by a rule, or kept from a session by a rule or by a read of another state.
- `told`: a settled event was shown to somebody, or is missed or waits for its retry, and was shown since a rule's start or end made it new, or since a rule kept it from one that resumed.
- `back`: a session that resumes is shown the wake it missed or holds whenever the last read shows it, unless its process started with that wake.
- `reached`: each history ends with reads past every miss's hour, by which the wake the last read shows was acked, or shown to a session since it was last due again, when a live one that can be reached is subscribed;
  it may wait only for the next session in line, when it was tried on that one and nothing says it read it.
- `early`: a retry goes no sooner than its timer, unless a session asked for the wake, its target ended or the PR showed another state.
- `offline`: no session is marked offline for no ack of a wake it was not shown, or that the PR's last read no longer shows.
- `raised`: no step of a pass raised.

To add a step, write the `History` method of its name and give it a weight and its arguments in `STEPS`, or in `RULE` when mode `none` must not run it.
To add a promise, raise `Broken("<its name>", "<what broke>")` in `check`, which runs after every step, or in `shown`, which sees every wake tried.
