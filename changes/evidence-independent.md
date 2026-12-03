`cos evidence` refuses a PR head with no independent review: a consult of a reviewer (a teammate named `reviewer` or `reviewer-<x>`) whose answer this machine's teammate log holds from the task,
by another model family than the lead's (`claude`, `gpt` or `gemini`; an unknown family on either side never counts),
at that head or at an earlier one followed only by clean merges of the PR's base commit (each tree the one `git merge-tree` gives, so an edit or a resolved conflict in a merge, or a rebase, needs another review).
`cos teammate ask` now logs each answer's `model` and the asker's worktree `head` for it; an answer logged before this build, a teammate on another machine and a review the lead ran itself do not count.
The chief alone waives it with `ledger set <task> review_waived="<reason>"`, which `cos evidence` prints as `review waived by driver: <reason>` and `cos queue` and the merge question show as `[review waived: <reason>]` before the PR's title;
a waiver an actor other than `driver` (the chief's and the human's) set last, or a blank one, is refused.
The lead terms ask `reviewer`, or a `reviewer-<x>` of another family, before `DONE:` on every PR, not only a risky one; `design-advisor` no longer reviews a diff for a lead of `reviewer`'s family.
Each machine that runs leads needs a local `reviewer`: `cos teammate new reviewer --global` writes the packaged role (Codex),
and a lead whose family is `reviewer`'s (a Codex lead, with the packaged role) needs a `reviewer-<x>` of another family,
made with `cos teammate new reviewer-<x> --global --description "<text>" --harness claude:<model>:<effort>`.
A teammate log record cut short no longer hides the answer written after it: `cos teammate ask` starts a new line after it, and `cos evidence` skips it.
