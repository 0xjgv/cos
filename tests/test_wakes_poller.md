# test_wakes_poller.py

Covers the read side of `cos/bin/wakes.py`'s pass (`wakes.tick`): GitHub read as `cos serve`'s loop reads it, through `prstate.read`, `cos-gh` and a stub `gh` that answers its batched GraphQL from fixtures (and GitHub's errors beside a reply, or gh's stderr), and the pass killed mid-wake.

- `PollerTests`: each due PR read once a pass and stored as `prstate.derive` makes it from `github_facts` with the viewer,
  a pass whose every read fails (it changes no doc but each key's next read, promotes no branch, runs no duty of a read, and says so on stderr with the cause),
  a `gh` that exits 1 with two stderr lines naming the last line as the cause on stderr (`gh exited 1: <the last line>`) and leaving each of two PRs and a pushed branch with only its next read moved on,
  no cause stored,
  no call reading a later key alone,
  nothing stored,
  until a read works;
  a PR whose node reads whole but for a null rollup that GitHub's error names left with no `last` in its doc, the other PR of the batch read, then read once the error is gone;
  a branch read in the same call as the pass's one PR, which GitHub's error names, promoted to its PR and that PR read, the PR the error names storing no `last`;
  a branch whose read step raises named on stderr by its own key, its next read a poll on, not the next pass;
  a failed read applied to a doc no longer due a read writing no row;
  a failed read of a PR whose stored `last` an earlier build wrote with no checks read again at the poll, with nothing on stderr;
  a branch promoted to the PR at its push,
  the new PR on a reused branch,
  a merged PR at its push,
  a branch pruned a week after its last push,
  an ended PR out of the reads once its end notice went,
  until a push or a subscribe brings it back,
  a closed PR whose end notice goes unknown at each read that finds it closed kept in the reads,
  so its read of a reopen with no push clears its end and wakes its subscriber,
  an ended PR out of the reads that a later `cos watch` brings back read once,
  telling that watcher nothing and closing it by none,
  then read no more,
  a PR of another repo whose head is the branch left unpromoted,
  a reused branch with no open PR not promoted to an older PR read open before this pass,
  a close left unknown asked again at its bound,
  and filing its item,
  though GitHub reopens the PR with no push or `cos watch` once its one subscriber was told,
  a `cos watch` after the end,
  while a read of another PR is out as GitHub reopens this one,
  reading it at the next pass and waking its subscriber,
  the watcher next,
  an ended PR whose repo turns unreadable after a push at its merged head pruned a week after its end,
  and one a `cos watch` put back in the reads pruned then too,
  though each read fails.
- `ProbeTests`: a quiet PR with a new comment, review, thread reply or `updatedAt`, read in full in the next pass and one beside it, unchanged, not;
  a new comment, or a thread reply, waking its session two passes on;
  both queries asking for the fields the probe compares, and the full one for each check's start, app, workflow and event;
  a held wake confirmed at the next pass after a probe that took 6 s, and 60 s after a confirming read that failed;
  a failed read of a changed PR leaving its own next read where it was;
  a probe that stalls on two owners ended at its one limit, the third's answer used;
  a PR whose full read is due not probed, nor an ended one;
  feedback that lands after a full read's answer found by a later probe, though a probe and a full read failed in between;
  a failed probe's one stderr line, its cause with no control character, and no doc changed;
  a PR GitHub names in an error left as it was while the changed one beside it is read;
  a `last` stored with no `mark` read once and waking nobody again;
  and a pushed branch of a changed PR's repo read in the same call, so a merge at its push takes its pusher on.
- `CadenceTests`: the hot delay (60 s) for a running check,
  an open PR's merge state GitHub is still computing (the read that then finds the conflict flags and wakes it),
  a fresh head,
  a fresh push or a wake held to settle,
  and the cold one for the rest,
  each read by a pass within `DRIFT_S` of its due and not before;
  a hot PR whose read takes 10 s read at each of three passes starting 0.3, 60.1 and 120.2 s in, its next read due from when its read began;
  a branch with a pending push 33 minutes old read in the same call as its repo's PR, which a later `cos watch` made due and which reads merged at that push, so the watcher gets the end notice in that pass, the pusher at the PR's next read, and the PR then ends and leaves the reads;
  a pusher moved onto a PR the same pass read merged and ended (its one watcher had declined) told nothing and closed by none at the PR's next read, which takes the PR out of the reads again;
  a pusher moved onto a PR that had ended, whose branch's read finds it open again, told no end and closed by none, that read changing no end and leaving the PR due, and the PR's own open read clearing the old end, its told and its closes;
  a closed PR whose branch's read finds it open at that head while its own read, at its cold delay, still says closed keeping its end, its read telling the pusher, added after the end, nothing, closing it by none and taking the PR out of the reads;
  a PR whose read finds it closed kept in the reads while its end notice goes unknown, then, after its subscriber's push, its read at its cold delay failing and telling nothing, its next read standing, so the next pass reads the PR open again and clears its end;
  an end notice answered unknown told nothing at a pass with no read and again at the PR's next read, which finds it closed, ends it and takes it out of the reads;
  a merged PR whose branch read still lists it open keeping its end;
  and a merge that makes its PR due at once (`review_queue.read_now`) while that PR's read is out keeping its next read due at once, for a PR already due at once too.
- `BaseTests`: a conflict wakes once per base head, a base that moves under a failed check wakes nobody, and a check GitHub never started wakes nobody while a real failure beside it does.
- `ReplacedRunTests`: a cancelled run with a newer run of the same check read as the newer one, passed (ready, nobody woken), neutral, running, queued with no start, failed or cancelled again, whichever GitHub lists first;
  a cancelled run read as failed when it is alone or beside an older run, one of the same second, another job, workflow, app or event, a job of its name in the same workflow run, or a skipped or stale run;
  one of no workflow (another app's, or an app GitHub does not name) never replaced;
  a real failure beside a newer passing run of its name read as failed, whatever its workflow or app;
  and a replaced run hiding neither a failure beside it nor one the read did not hold.
- `CrashTests`: a pass killed by a `BaseException`,
  as a kill ends it,
  between a wake's send and its record (the next pass sends it once more and records it),
  after the offer is written and before the send (the next pass sends it with no new read),
  and while the read's logs are read (the next tick reads it again and sends it);
  a wake a killed pass left unsent sent first by the next pass, before a newer read of its PR replaces it;
  a missed wake's pop-up a killed pass left unsent popped up first by the next pass, before a green read clears the missed wake;
  an ack question (`cos ack --ask`) and a reject (`cos decide`) a killed call left unsent sent once by the first pass 10 minutes after their record, and by no later one;
  and each of those the pass fails to send left unsent, not marked sent to none, and sent by a later pass;
  a reject left unsent whose every subscriber declined recorded told nobody (`""`) and owed no more;
  a write that fails for the lock (`wakes.Error`) ending the pass before another effect;
  and a step that fails (its deliver raising) whose write moving its next read on finds the lock held ending the pass too, with the step's failure on stderr.
