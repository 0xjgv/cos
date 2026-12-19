A ready PR whose head `cos verify` passed is checked again once the default branch changes a file the PR changes, so two PRs that each passed alone and share a file no longer merge one after the other untested.
`cos evidence` refuses such a head as `base moved: ...`, naming the files; `cos serve`'s pass flags the PR `base-moved`, so it is not ready and `cos queue` leaves it out, and its lead gets one wake, and one more only when a later tip changes a shared file again.
The lead runs `cos verify` at the same head, which checks it merged onto the new tip; a pass needs no push, so the PR keeps its CI run, approvals and review.
`cos decide` checks once more right before it merges, so a PR whose base moved a minute ago, before the pass read it, is refused with nothing recorded; a merge made on github.com itself is outside the check.
A check that cannot run (a fetch or git that fails) leaves the PR ready and is named, `base check could not run: <cause>`, in `cos evidence`, the queue's row and the merge question.
A `cos verify` record holds `clone`, the repo's git dir; a head verified before this update has none and gets this check from its next `cos verify` on.
