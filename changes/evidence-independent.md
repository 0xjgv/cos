`cos evidence` refuses a PR head with no independent review: a consult of a reviewer (a teammate named `reviewer` or `reviewer-<x>`) whose answer this machine's teammate log holds from the task,
by another model family than the lead's (`claude`, `gpt` or `gemini`; an unknown family on either side never counts),
at that head or at a commit making the same change to the PR's base commit (a clean base merge since, by `git patch-id`).
`cos teammate ask` now logs each answer's `model` and the asker's worktree `head` for it; an answer logged before this build, a teammate on another machine and a review the lead ran itself do not count.
The chief alone waives it with `ledger set <task> review_waived="<reason>"`, which `cos evidence` prints as `review waived by <actor>: <reason>` and `cos queue` and the merge question show as `[review waived: <reason>]` before the PR's title; a waiver any lead set last, or a blank one, is refused.
The lead terms ask `reviewer`, or a `reviewer-<x>` of another family, before `DONE:` on every PR, not only a risky one; `design-advisor` no longer reviews a diff for a lead of `reviewer`'s family.
