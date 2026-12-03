A conflicting PR's lead now gets a new WAKE when a poll finds the base branch at a new head, and its packet's `conflict:` line names that head.
Base moves between two polls make one wake.
With another flag beside the conflict, the wake still waits to settle (a second read at the same key, or 10 minutes), so a base head that only one poll saw gets no wake of its own and the wake names the newest head.
GitHub keeps a conflicting PR's `baseRefOid` at its last test merge, so the wake key never changed as the base moved and the lead was woken once, however far the base went.
`PR.last`'s `base_sha` is now the base branch's head (`baseRef`), or the PR's `baseRefOid` once the base branch is deleted.
A base that moves while the PR does not conflict still wakes nobody.
A conflicting PR whose wake no live session takes is told to the chief again at each new base head too, since the watchdog tells each new wake key once.
At deploy, each PR that conflicts then, with a base that moved since GitHub's last test merge, gets one fresh WAKE, since its key's base sha moves from that held `baseRefOid` to the base's head; that one wake is intended.
