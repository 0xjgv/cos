The `PR` object keeps one record per wake key in `wakes` (the last 20 read and the current one) in place of `pending`, `missed`, `delivered`, `wake` and `backoff`, and decides each event from its key's record alone, so no answered WAKE comes back and no unanswered one is lost.
A push of another head by a session a wake was sent to, made in a second after the send's, answers that wake whether or not the session read it, a push `Branch.promote` carries included, and makes the pusher the owner unless it declined or the current wake is offered to another session;
a push from before the send, or in its second, answers nothing, since a push's time is whole seconds.
An answered wake never comes again, and an unanswered one comes again when its key does, its ack delay counted from its first read, so a key that flips back and forth still fails over.
A late timer of a key the PR has moved past changes nothing, a late report nothing but a `delivered` one, which lets its session ack the wake, and `Owner.offer` drops an offer the PR answered or replaced while it was queued, whose key a read moved past, or whose session declined.
A late `delivered` report counts only when its `Owner` took the offer up no sooner than the wake first went to that session, both to the fraction of a second, so one from before a close and reopen lets no one ack the wake the reopened PR offers, though both fell in one second.
`Owner.offer` sends the packet, the read its CI round counts from, and the session's machine, pane and cwd as its read of the PR before the send holds them, so a read that rebuilt the packet or a resume that moved the session while the offer was queued counts.
That read is `PR.offering`, a shared handler that returns only what the offer reads, where it was the PR's whole state, which past Restate's 32 MiB message cap would leave the wake `offered` with no send, report or timer.
A read of the live offer's key keeps the packet it rebuilds before the read itself, so `Owner.offer` never finds that read with an older read's packet.
`cos ack` takes an ack from any session the current wake reached while it is unanswered, not only from its holder, a session whose delivery reported after another took the wake included.
`cos unwatch` hands a wake its session holds to the next candidate at once, as a clean session end does.
A session back live is offered afresh a wake it read before a read moved past it, once its key comes back, or while its key is back and settling.
A session back live while another holds its wake, or while the wake waits on a retry, is a candidate for it again: its read before no longer passes it over, though it still lets it ack;
so is one back from offline a second time, after the resume that printed it the wake, and one whose hook finds it active, a restart with no clean end, in another pane, machine or cwd, or where it was while it does not hold the wake.
A wake offered again to a session inside its ack delay keeps that deadline, though its delivery reports after it, while one offered after the delay ran out, or asked for with `cos watch --take`, gets a new one at its delivery, the session's earlier read still letting it ack meanwhile;
no offer the PR makes by itself (a read, a timer, a decline, a session's end, a failed delivery) goes to a session whose ack delay for that wake ran out or that left by a clean end,
and an ack or retry timer passes over the sessions tried before that left,
while one whose delivery failed or went unread is offered the wake again once its backoff is up or it is back.
A missed wake the PR has moved past no longer files a `cos watchdog` orphan item, and `cos watch --take` from a session already active on the PR gets the missed wake.
The pop-up for a wake no subscriber can take goes once per wake key, where it went once per head, and again for that key once the PR closes and reopens; an earlier build's mark of a head matches no key, so a wake missed at the upgrade can pop up once more.
A `git push --dry-run`, a prefix git takes for it (`--dr`, `--dry-ru`), `-n` or a short-option group holding `n` (`-vn`) no longer subscribes the session as a push, and a grouped `-o` (`-qo <option>`) takes its value.
As in git, the last of `--dry-run`, `--no-dry-run` and `-n` wins, so `git push -n --no-dry-run` subscribes, and a prefix of a value-taking option takes its value (`-n --push-opt --no-dry-run` is a dry run).
Each key keeps its own backoff, so a key that comes back is offered again only once its backoff for that session is up, where before it started over.
A candidate backed off from a wake is skipped for the next one not backed off, and among those one that missed the wake fewer times goes first, at a read and at a retry timer alike, so an unread subscriber whose backoff keeps running out no longer starves a live one;
the wake holds only when every candidate is backed off, and the packet's `Next if you don't answer` names the candidate that order puts next, a resumed holder's included.
An unread offer in a failover is retried once the first candidate the retry could take is out of its backoff and not passed over by then,
at once when one is,
else once each is out of its backoff,
when the wake goes missed,
where before it waited an ack delay,
and at an ack delay of 0 retried the same session at once without end.
A wake no session has read pops up the human once per wake key, with each subscriber's resume line, when an offer of it that goes unread backs its candidate off to the cap (an hour); its offers go on.
A missed wake is offered at each read to a subscriber that can take it, such as one whose backoff ran out, while the sessions that read it and timed out or ended count as tried; one whose delivery failed is offered it again once its backoff is up.
A key that comes back unanswered settles again before it goes,
whatever key came between,
an answered one included,
and after the PR closed and reopened,
with a packet built from the read that settles it and kept while the key and what the packet names (failed checks, threads, comments) stay,
so reads of a missed wake fetch no more CI logs,
while a check that fails another way on the same head gets a new packet;
`cos watch --take` waits for that read too, and the wake goes to the taker at it.
The deliver request carries a `wake` field,
`{pr, key, ack_s}`,
and the `cos teammate host` types a wake into a live Reason session at most once per ack delay (the orchestrator's `ack_s`,
else the host's `COS_ACK_S`,
else `COS_ACK_MIN`): a repeat of its wake key and packet text to the same Reason session and address within it replies `delivered` and sends nothing,
while another key or changed text is typed,
and a session that ended and came back is a new Reason session and gets it.
The host dedups nothing for a session Reason gives no `since`, at an `ack_s` of 0, which it accepts, or past a week, how long it keeps a mark.
A send Reason only queued for a session gone offline since `who` replies `failed` and marks nothing.
A host on an earlier build ignores the unknown `wake` key and types every request, so until each machine updates, a wake that comes back unanswered is typed again there.
A known limit, late by up to one ack delay: a PR closed and reopened inside the ack delay at the same head and flags brings its wake's packet back byte for byte, which the host does not type again into the same Reason session though it replies `delivered`;
that session's ack timer hands the wake to the next session, or with none left it goes missed and pops up the human.
While every other session's host never answers, though, that session's read keeps their unread offers from popping up the human: the wake is lost until one answers or that session resumes.
The PR's next handler, any but `PR.get`, builds `wakes` from an earlier build's fields and only then clears them, the same records whenever it runs: a `delivered` key is answered (`legacy`), and a `pending` or `missed` key is `stale` with its packet and no send, read or backoff;
so a PR holding a pending or missed wake at the upgrade has that wake offered once more, with a packet built from the read that settles its key, and an earlier build's offer or ack timer still on its way matches nothing, the next read offering the wake again.
A read of the PR merged or closed drops an earlier build's fields with its wakes,
and the read that finds a PR reopened (its last read merged or closed, however its end notices went) drops what the PR kept from before,
an earlier build's fields and `settle` too,
so its key settles anew and is offered again.
`cos durable status` counts the PRs that still hold each one (`PR pending`, `PR missed`, `PR delivered`, `PR wake`, `PR backoff`), in place of the `pending phase`, `pending tried` and `pending to` rows.
`PR.timeout` still accepts an earlier build's whole pending wake as its argument.
Known limits: a `delivered` report held up past its session's restart counts for the wake as it stands then, so that session can ack it before the new delivery reaches it;
and a session that reads a packet Reason only queued for it, while another session holds the wake, gets `acked: false` from `cos ack`.
A known limit, late or duplicate and never lost: a `cos watch --take` from the session a retry or an offer in flight already names sends it nothing new;
a retry timer that finds that session's earlier read past its ack delay passes it over, and with no one else the wake goes `missed` and pops up the human until the session resumes or takes again;
a retry that goes on to a session that never read the wake, its offers unread, pops up the human once its backoff reaches the cap;
an offer in flight keeps that read's deadline, so the ack timer its delivery arms can fire at once and hand the wake to the next session too.
A known limit, late without bound and never lost: a take made while the PR's last read holds no record of the wake's key (green, or the key's first read still settling) only makes the taker the owner, which an earlier take of that key (`taker`) or a later push that answers an older wake overrides;
the wake goes first to that session, a live one that then holds it, and to the later taker no sooner than that session's ack timer, which passes the later taker over when its own earlier read of the key ran out.
A known limit, duplicate and never lost: `Branch.promote` forwards each session's latest push only, so a push of another head and then one back to the wake's head, both before the PR's first promotion, answers nothing;
the PR is back at that head, at the wake's own key while its flags are the same, and its session's ack timer hands the wake to the next session too.
The latest push is one of the session's pushes, so forwarding it alone answers no wake the whole series would not: it can add a delivery, never lose one.
A known limit, stale and never lost: a `cos watch --take` that is a PR's first handler after the upgrade, while an earlier build's pending wake's key is due, gets the packet that build stored at once, which can name other failed checks than the last read;
should the taker not answer, the next read rebuilds the packet and the taker's ack timer hands the new one on, but an ack from the taker answers the key, so a check the old packet did not name wakes no one at that head.
