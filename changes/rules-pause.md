`cos set <scope> pause on [--for <duration>]` pauses a PR, a repo, an owner or every PR: until it ends, cos sends no wake, resume, replay, end notice, close, reviewer re-request, pop-up or chief's item about them by itself.
`cos decide`, `cos ack`, `cos watch` and a push work as ever, and the PR is still read, so `cos queue` and `cos board` stay current.
Once the pause ends, what is still due goes once, and a session that holds a wake has a whole ack delay again, unless no pass ran its timers in the pause (one a few minutes long during a slow pass, or one with `cos serve` off).
`pause off` at a narrower scope exempts it from a wider pause.
A wake handed on and not yet sent is no longer lost when one read in between shows the PR in another state.
Neither the human nor the chief hears that no session can take a wake while one is being offered it.
