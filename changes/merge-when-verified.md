You can approve a ready PR once, at the head you saw, to merge when verified: the decision dialog's `Merge when verified` option, `cos decide --standing <id>@<sha>` or `cos queue --serve`'s button.
cos then merges it by squash, with no further question, at a later head that only merges its base, once `cos check`, `cos evidence` with an independent review, resolved threads and mergeability all pass there again (`cos merge-verified`, run by `cos serve`);
any other commit or failed check hands the PR back to you in `cos queue` with its reason.
Only repos on this machine's merge list take one, and the list starts empty: you add a repo with `cos machine --write --merge-repos <owner>/<repo>`, which no agent may widen.
A Corgea repo, one whose owner or name is `corgea` in any case, is never listed nor merged this way.
