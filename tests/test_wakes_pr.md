# test_wakes_pr.py

Covers `cos/bin/wakes.py`: the wake rules a PR's doc keeps in `<state root>/wakes.db` and the pass that applies reads, timers and effects.
`tests/wake_harness.py` gives each test a scratch `COS_STATE`, a clock the test moves (`self.t`, passed to each pass as `lambda: self.t`; `run_pass` applies the reads a test gives, as `wakes.tick` applies what it read), and `Outside`, a fake of what a pass reaches.
`Outside` answers each deliver from the session's settings (live address, resumable, a forced result, a close result), logs each Reason send and pop-up as `send <to> <text>`, and logs each re-request's gh arguments.
A wait is a pass at a later clock (`later`).

- `WakeTextTests`: a wake's whole text as a literal (the PR's URL in the header alone, one footer line);
  the `next if you don't answer:` line there only when a next subscriber is;
  an item's URL under the PR's, its owner and repo in another case, cut to its `#<fragment>`, while a check's Actions URL, another repo's thread and PR 30312's thread print whole;
  and the packet of a state `prstate.packet` raises on, its PR's URL once and the same footer.
- `PRWakeTests`: who a wake goes to (the first subscriber, the owner again for a new key, the next after a failed send, an offline entry the walk reaches),
  the next subscriber the packet names,
  the URL cos holds a renamed repo's PR by,
  the last read and its no-checks wait,
  a check run again at the same head that fails again waking its owner once more,
  the packet naming the new run,
  while a read of the same failed run again sends nothing,
  a failed PR as an earlier build left it (its wake delivered and pending, its last read stored, all under a key with no `ci:` part) sent nothing on the upgrade's reads,
  its stored keys unchanged,
  then woken once in today's key form when its run fails again,
  a failed Rex or Reason read,
  a stale push,
  the watchdog's gap-only subscribe,
  a read whose facts derive nothing (its next read moves on and the pass reads the other PRs),
  the last 20 deliveries kept in the order they went,
  the end notice once per subscriber not declined,
  the PR out of the poll set once they were told,
  the cutover's end notice to an entry told already,
  on a PR whose other notice is still out,
  answered unknown,
  tried once a pass at its own time,
  and its close asked at that end,
  a pass whose read finds the PR open again sending neither the end notice it owed nor a close,
  a late end answer after a reopen,
  re-requests once per head,
  a failed re-request whose pop-up failed too asked again at the next read,
  the prune a week after the end,
  an ended PR that owes an ack question kept past that week until it pops up,
  then pruned with its send locks,
  and a reopen waking again,
  after an end whose every notice went unknown too.
- `BaseMovedTests`: a ready PR of a real repo (`wake_harness.Moving`: an origin, a clone that lacks its new tips, and the verify records) whose main changes a file it changes,
  flagged `base-moved` and its lead sent the whole wake text once,
  not again for a second pass or a tip that changes no shared file further,
  once more for one that does,
  and nothing for a push of a head verified on the tip,
  which reads ready;
  a re-check that passes at the same head after the ack delay, acked first, with no second send, hand-on or pop-up (and, not acked, handed on);
  no flag for no shared path, no record, a record with no `clone` or that failed, a stacked PR, or a PR waiting on review;
  a fetch that fails leaving the PR ready with its cause and tried again;
  a state an older cos stored sending nothing until a read;
  a shared change reverted and landed again waking again after each re-check, and a re-check begun before a tip its lead was told of sending nothing more;
  a comment answered while the base moved handed to nobody, nor replayed while that wake settles, and a base-moved wake handed to nobody once a review told of before holds again;
  a comment answered during the read that then finds the PR ready, its base checked in that read;
  a retargeted PR's live read with no flag;
  a `kinds` rule that drops the wake and leaves the PR not ready;
- `BackoffTests`, `BackoffFailoverTests`: an unreachable or unread target's doubling backoff from the hot delay to the cap, per wake key, reset by a push, a resume or an ack;
  an unread target holds the wake, a failed one is skipped, a failover reaches either, and the human gets one pop-up per head, one that fails tried once a pass.
- `AckTests`: the ack timer's failover and its retry when the deliver cannot be read, the owner's push answering, nobody left (missed, one pop-up per head), a late `cos ack`, and a push of another head answering the missed wake, whoever pushes it.
  That push sends the pusher nothing, makes it the owner unless it declined and hurries the PR's next read to now, while a push of the missed wake's own head gets its packet.
- `PRAckTests`: only the session holding a delivered wake acks it, once, with its optional pop-up, and bad arguments raise `ValueError` and write nothing;
  an ack whose pop-up's record fails returns the ack and the pop-up's outcome with the cause apart (`unmarked`);
  a pass while `cos ack` still pops its question up, past the 10 minutes a pass waits, popping up none (the question's send lock);
  an ack whose question a pass popped up while it waited for that lock, and whose row 20 later acks pushed out, reporting the pop-up went;
  and a question left unshown is kept past the last 20 acks until a pass pops it up.
- `SessionTests`: a clean SessionEnd hands the wake on,
  a resume takes a missed or unacked wake (the packet the hook prints),
  a new pane is recorded and kept by a later subscribe that read none,
  a take beats an offer still out,
  a late answer to an older offer changes nothing,
  one session's records on two PRs stay apart,
  the CI round shows from 2,
  and a resume cut short after its first PR's packet leaves the next PR's wake for the next resume.
- `LastReadTests`: with no rule set, a wake goes only while the last read shows it: one another state replaced is not popped up, shown at a resume or timed, and one shown at a resume has the thread's text as last read;
  one that the last read no longer showed, handed on while a read of another state is taken, goes to the next session once the PR shows it again.
  The session that missed a wake can still answer it, replaced or not, but not while any wake of the PR is out, nor once a rule or a newer read kept it from a session.
  The failed checks' logs are read once while the same runs stay failed, and all of them again while `gh` could not read one and the wake was offered to nobody.
  Nothing reads a closed PR's logs, and a log read before a rule that drops `ci-failed` is still there once the rule ends.
  A session that resumes before a pass sends its missed wake to another is shown it, and the other gets nothing.
  One that resumes while that send is out is shown it at once, by the first hook alone, and no session gets it again, whether the send is delivered, fails or stays unknown; one that resumes elsewhere while the wake is sent to where it ran is shown it at once too.
  A missed wake keeps a `packet`, and the doc a `wake` for the one missed or held, one shown at a resume included, which an older cos reads.
  A wake a session had is not sent again when that session ends as a read that no longer shows it is being stored.
- `DeliverTests`: the deliver request a wake and an end notice send,
  a resume for a gone session,
  a failed,
  unknown or busy answer,
  a failed Antigravity wake popped up in the same pass with its cause,
  with no resume line for an open pane,
  its cause and folder escaped,
  and an end notice that is retried or given up;
  a wake, end notice or close that does not deliver logging one stderr line naming its PR, session and cause, and the offline mark naming the cause;
  and an offer whose session unwatches, or another session takes, while a delivery runs, going to the next unsent or not at all.
- `RecheckTests`: each effect goes on its PR's doc read again just before it, and only while that doc still asks for it: a subscriber declined while another is told the end is told nothing and closed by none, and one declined while its own end notice is out is still told and closed;
  an end notice outstanding for a declined entry is retired unsent, but the cutover's, to an entry told already that declined since, goes and closes its task, leaving the PR ended at Restate's end;
  an end notice answered unknown while its one subscriber declines ends the PR at that answer, so a later `cos watch` is told nothing and closed by none;
  a lead declined while another lead's close is out still gets its close;
  a watcher declined while another PR's duties go gets no re-request and no ready pop-up;
  a newer read that is not stored runs none of the older read's duties;
  a re-request whose last subscriber declines while it fails pops up nothing and is asked again once a new subscriber's read is stored;
  and a missed wake answered while another PR's pop-up goes pops up nothing.
- `SettleRuleTests`, `AckRuleTests`: `prstate`'s settle and ack rules.
  Feedback waits for a pending check but for GitHub Actions' own, a failed check beside it or alone waits for those too, and a state that names no app is held by any, each until the cap.
  A check that fails as the others finish counts as the same burst, though which checks failed is in the key.
  An ack row answers a `ci-failed` key with its `ci:` part, after a conflict's base too, or one an earlier build wrote without it, but not a `ci:` part with no `ci-failed` flag, in capitals or before a conflict's base.
- `SettleTests`, `SettleAckTests`: the settle across reads, the settle kept after a failed send even while a check reruns, the hot delay for a held wake or a running check and the cold one for an idle PR, and a settling key retiring the pending wake;
  feedback sent while CI runs, after which checks that pass send nothing and two that fail one after the other send one wake naming both;
  a round whose comments come in two parts while a review bot's check runs sent as one wake naming both;
  and a `last` an earlier build stored, with no app named, held as its checks run, its delivered wake not sent again.
- `BranchPushTests`: a branch's pushes kept per conversation until a tree read promotes them to the PR, later pushes forwarded to it until it ends, and the branch pruned a week after its last push.
- `AckAnswersCommentsTests`: an ack answers the comments its key named at its head, so the PR reads ready and is a `cos queue` item; an ack that lands while a read's logs are read, outside the transaction, is read with that read.
- `StoreTests`: a write that raises writes nothing,
  a file that is no database raises `wakes.Error` naming it,
  a read of a file a first create left empty writes nothing and the next writer makes its shape,
  a pass over 50 idle PRs decodes each doc a few times,
  not each doc for each PR's steps,
  a second pass while one runs does nothing,
  and `tick` reads each due key once with one `github` call (`prstate.read`'s facts and causes).
