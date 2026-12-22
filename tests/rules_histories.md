# rules_histories.py

Random histories of one PR's wakes on `tests/wake_harness.py`, with its clock and its fake sessions, each step checked against promises about `cos/bin/wakes.py`.
`tests/test_rules.py` (`HistoryTests`) runs a small fixed draw in `make test`; run a larger one by hand, in an environment of its own:

```
env -i PATH="$PATH" HOME="$(mktemp -d)" LANG=en_US.UTF-8 python3.13 -B tests/rules_histories.py . rules 20000
```

- The first argument is the cos checkout whose code runs, so one generator compares two: make an older one with `git archive <sha> | tar -x -C <empty dir>`.
- `rules`: every step, `cos set` rules included, `kinds` and `pause`, for the PR and for `*`, which start, end by removal and expire between any two others.
- `none`: every step but those of `RULE`: the rules, the PR's end and reopening, its reviews, `cos watchdog`, and the bot rounds.
  Two checkouts that behave alike, and store the same docs, print the same line: the count of histories and messages, and a hash of every message, replay and final doc.
- The last argument is how many seeds run, from 0.
  On a 12-core Mac 3000 take about 7 seconds, since `wakes.db`'s docs are kept in memory; `tests/test_wakes_store.py` covers the file itself.

It exits 1 when a history breaks a promise, and prints for each promise how many did, the first seed, and that history cut to the steps it needs, ready to write out as a test.

A history holds two kinds of event, up to three sessions and these steps: what GitHub shows changes (`flags`, `text`, `thread`, `sha`, and `running`, one check pending or none: a job of GitHub Actions or a review bot's);
`base-moved` shows only with no other kind open, on a PR ready but for it, and a stub answers the base check;
a pass reads it (`read`, `blip`, a read that finds other kinds than the ones before and after it, or `settle`, which reads until the state is settled with every session reachable and no check pending);
the clock moves (`wait`);
a session acks, pushes (forwarded by its branch, or carried by a subscribe), watches, watches with the next step before any pass (`join`), ends, dies with no hook, resumes, or gets sends that nothing says it read (`unread`);
a session acks, ends, resumes or watches while the next wake is on its way to another, or resumes elsewhere while it is on its way to where that session ran before, a send that then fails (`meanwhile`);
a `kinds` rule is set or removed (`rule`), or a `pause` (`pause`), or a pause set while the next message is on its way (`pausing`);
a session pushes another head through its branch while a read of the old one is out (`crossing`), or ends while the next read looks up its CI log, and time passes (`lookup`);
the PR merges, closes or reopens (`lifecycle`), is approved or owes a reviewer a re-request (`review`);
its thread is a review bot's, after so many rounds of it, or a person's (`rounds`);
`cos watchdog --auto` runs on its task, led by session 1 (`chief`).
While a pause rule is stored, a `wait` runs a pass a minute, as `cos serve` does.

The promises:

- `dropped`: no send, replay or pop-up names a kind a rule drops then.
- `state`, `text`, `popup`: a wake sent or replayed, and a pop-up, name what the PR's last read shows, a thread in that read's words.
- `paused`: no send, resume, replay, end notice, close, reviewer re-request, pop-up, or item or ring for the chief while a pause holds, by the rules' doc at that moment.
- `ended`: once every pause is removed, at the history's end, each session the PR's end found got its notice and its close, and an open PR's owed re-request and ready pop-up went; `once` holds each of them to one.
- `once`: an event shown to a session is shown to nobody again, unless the next one asked for it, the first one ended, its ack delay passed, counted from the last pass in a pause if one came after it was shown, or a rule changed what the PR shows.
  One case is let through, as on main: a session that resumes while the event is on its way to another is shown it too, and that other one can get it again once the first ends or lets its ack delay pass.
- `acked`: no event comes again after its ack, or after a push of another head answered it, unless a rule changed what the PR shows.
  One case is let through, which cos still has: a session that resumes under a rule or in a pause, and is shown nothing, then answers the wake by a push while a read of the old head is out, can get it once more.
- `late`: the last session shown the missed event can still ack it, unless another is offered one or the event is due again.
- `unseen`: an ack answers only an event that some session was shown since it was last due again: made new by a rule, or kept from a session by a rule or by a read of another state.
- `told`: a settled event was shown to somebody, or is missed or waits for its retry, and was shown since a rule's start or end made it new, or since a rule kept it from one that resumed.
- `back`: a session that resumes is shown the wake it missed or holds whenever the last read shows it, unless its process started with that wake.
- `reached`: each history ends with reads past every miss's hour, by which the wake the last read shows was acked, or shown to a session since it was last due again, when a live one that can be reached is subscribed;
  it may wait only for the next session in line, when it was tried on that one and nothing says it read it, or was handed on to that one and waits for its retry.
- `early`: a retry goes no sooner than its timer, unless a session asked for the wake, its target ended or the PR showed another state.
  One case is let through: a wake handed on that no session was delivered, whose target nothing says read it, goes to it again at each read.
- `offline`: no session is marked offline for no ack of a wake it was not shown, or that the PR's last read no longer shows, nor before a whole ack delay passed since it was shown, counted from the last pass in a pause if one came after.
- `alarm`: the pop-up and the chief's item that no session can take a missed wake go only while no live subscribed session that reads its sends can.
  A session the wake was tried on counts again only once it resumed between two sends, or the wake was offered to somebody since.
  Two cases are let through, which main has with no rule: a send of that wake was typed and nothing says it was read, which ends its offer with others in line; and a read since showed the PR in another state than the missed wake's.
  One is not, though main has it too: a session that resumes while its wake is on offer to another that then fails.
  It is rare, 2 histories of 60000 in mode `rules`.
- `unheard`: after a pass no pause held, somebody was told of a missed wake the last read shows that no session can take, if an offline one could be reopened for it.
- `raised`: no step of a pass raised.

To add a step, write the `History` method of its name and give it a weight and its arguments in `STEPS`, or in `RULE` when mode `none` must not run it, whose line is compared between two checkouts.
To add a promise, raise `Broken("<its name>", "<what broke>")` in `check`, which runs after every step, or in `shown`, which sees every wake tried.
