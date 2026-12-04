Asks to one teammate now run at once, up to 4 per machine, where each used to wait out the whole run before it.
Each run works on its own copy of the teammate's `memory/` in its slot's `runs/<i>/` of its state folder, and when it ends, answered or not, what it changed merges back into `memory/` under `run.lock`, with `git merge-file --union` when another run changed the same note meanwhile.
A killed `cos teammate ask` leaves its slot to its harness until that ends; the next run in the slot then empties its dir, the killed run's notes unsaved.
A claude teammate's own settings can no longer grant it an `Edit` of `memory/` itself.
The teammate prompts name its memory directory, the copy its run gives it, rather than `memory/`.
