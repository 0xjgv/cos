A ready PR's row on `cos queue --serve` shows its lead's captures: a thumbnail per still and a play control for the clip, served from the lead's worktree behind the page's token and Host checks.
A lead lists them in its evidence file as `captures: [{path, kind, sha}]` under `.cos/captures/`, and `cos queue --json` gives a ready item `media`, the entries at its PR head with absolute paths (at most 4 stills and 1 clip).
The page serves only a path its last item list named, so no other file on the machine is reachable through it.
