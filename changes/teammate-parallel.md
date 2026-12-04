Asks to one teammate now run at once, up to 4 per machine, where each used to wait out the whole run before it.
Each run works on its own copy of the teammate's `memory/` in `runs/<id>/` of its state folder, and when it ends, answered or not, what it changed merges back into `memory/` under `run.lock`, with `git merge-file --union` when another run changed the same note meanwhile.
A killed run's dir goes at the next run's start, its notes unsaved.
The teammate prompts name its memory directory, the copy its run gives it, rather than `memory/`.
