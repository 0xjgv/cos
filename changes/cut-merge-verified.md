Merge when verified is gone: the human's standing approval of a ready PR and `cos merge-verified`, which merged it later at a head that only merged its base, are removed, since it never merged a PR, no ledger holds a standing decision and no machine lists a merge repo.
`cos serve` no longer runs `cos merge-verified --auto` on the orchestrator, and `cos doctor` no longer lists that loop.
`cos decide --standing`, `ledger decide --standing` and `--base`, `cos evidence --strict`, and `cos machine --write --merge-repos` and `--auto-merge` are refused as unknown options, and `COS_AUTO_MERGE` is no longer read;
the queue lists no PR as merging when verified or its approval as lapsed, and neither `cos queue --serve` nor the asker offers Merge when verified.
A ready PR held by its after= field is listed as before, takes no approve, and the asker leaves it out until the PR it waits on has merged.
`cos/bin/covers.py <H> <H'> [--base <ref>]` keeps the rule by which `cos evidence` takes a reviewer's answer at an earlier head, with the same output and exit codes, and imports only `effects.py` beside the stdlib.
A ledger that still holds a decision event with `standing` true, or a `standing-lapsed:` note, loads and is decided on as before, and that event decides no head.
A `machine.json` that still holds `merge_repos` or `auto_merge` reads as before, and the next `cos machine --write` drops the keys.
`cos serve` removes the `.sweeps/merge-verified` stamp at start, so `cos doctor` does not report the removed loop as late.
Files a past run left under `<state root>/.verify/` are no longer read or written, and nothing deletes them.
