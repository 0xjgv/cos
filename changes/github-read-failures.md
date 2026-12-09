A failed or partial GitHub read is never stored as a PR's facts, a failure keeps its cause, and a CI run that fails again at the same head wakes its lead.
GitHub answers a query it could run in part with `data` and `errors`: a field it could not read is `null` in a PR that reads whole beside it.
The Poller read such a PR as having no checks and no threads, so it could reach `cos queue` as ready while red.
Now every PR or branch an error's `path` names is left unread for that read and keeps the facts of its last read, and the others of its batch are kept; an error that names none of them leaves the batch unread.
A batch of 20 that prints no JSON at all (a timeout, a `gh` that could not start, a refused connection), a REST error body (a dead login), a reply whose `data` is `null` or a rate limit is no longer read again one PR per call: over a read's 3 tries it costs 3 `gh` calls, where it cost 63.
One PR per call stays for a query GitHub refused before it ran (`errors` and no `data` member, as for a PR number that is no `Int`), which costs 21 calls a try as before; a reply with `data: null` cost 1 call before and still does.
`prstate.gh` raises `Failed` when asked (`check=True`): `gh timed out after <n> s`, `gh could not start: <error>`, or `gh exited <status>: <the last line of its stderr>`.
A read that read some of its keys is no longer tried again and thrown away because no PR among them was read: it is tried again only when it holds a PR and read no key at all, so a Poller whose one PR GitHub cannot find still promotes its pushed branches.
Each owner's `Poller` keeps `unread`, {key: {since, at, why}} for each PR and branch its last read left unread, cleared by a read that leaves none.
`cos doctor` and `cos doctor --alert` count a PR or pushed branch left unread for two of the Poller's reads (2 × `COS_POLL_S`) as late, one never read included, which no last read showed before, whether a task names it or not;
the `poller-lag` problem quotes the newest failed read with its key, age and cause, escaped, and says to fix that cause instead of restarting the Poller when a read failed in the last two polls.
A PR's wake key now holds its failed checks: `/ci:` and 12 hex digits of the SHA-256 of each one's name and URL, after a conflict's base and before the comment tokens.
A job run again has a new URL, so a run that fails again at the same head is a new key and a new wake, and a read of the same failed run again is not; `FRAGMENT` asks GitHub for nothing new.
A check whose URL does not change when it runs again (some third-party checks) still wakes once per head, as before.
A check that fails after the wake for another went out is a new key too, so its lead is woken once more, naming every failure; while checks still run, the settle hold counts a further failure as the same burst, as before.
On upgrade nothing is sent again: a state keeps the key its last read was stored with for as long as today's key of that stored read equals today's key of the new read,
so a PR that is `ci-failed` when the orchestrator updates keeps its earlier key,
and with it its `delivered`,
`pending`,
`missed`,
backoff,
acks and `cos watchdog` records,
until its head,
flags,
threads,
comments or failed checks change;
from then on its keys take the new form.
One case differs from the earlier build: such a PR whose state changes and then returns (a thread opened and resolved at the same head while the same run stays failed) is woken once for the returned state, whose key is new.
`PR.ack` rows written under either form answer their comments.
A `Poller.tick` in flight across an upgrade that did not drain replays its journaled read in the earlier shape, which the tick still takes; no handler changed its name or argument, and no stored subscriber entry changed.
