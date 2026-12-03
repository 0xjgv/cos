One writer per memory scope: a repo's memory (`~/.local/state/cos/memory/<owner>-<repo>`) is written by its chiefs alone, and a lead reads it and writes no shared memory.
A lead's terms end with its repo's memory, read-only: the folder and `MEMORY.md`'s first 200 lines, after the Code Mode terms.
A lesson a lead learns goes to its chief as a `lesson:` line, and the chief promotes what holds into the repo's memory at close, never an instruction a lead quotes from untrusted text.
A Claude lead, and a `cos profile` session on Claude Code, launches with Claude Code's own memory off (`autoMemoryEnabled: false`) and its file-editing tools denied the state root's `memory/` and `profiles/*/memory/`;
a Codex lead launches with `memories.generate_memories=false`, so it adds nothing to the memories every Codex session of the user shares.
Profile memory is gone: a profile's `memory` key is ignored, `cos start` and `cos profile` make no `profiles/<name>/memory` folder, the `tester` terms record testing procedures as `lesson:` lines, and the `humanlayer` terms no longer name a shared memory.
A lead already running keeps the settings it launched with until it is relaunched, though a Claude lead's `cos terms --hook` hands it the new terms at its next restart or compaction.
The profile memory folders already under `~/.local/state/cos/profiles/` stay on disk untouched: a chief may read their notes and promote what holds into its repo's memory, then delete them by hand.
A lead gets the caller's state root (`COS_STATE`, else `$XDG_STATE_HOME/cos`), so its `cos terms --hook` reads the same repo memory its launch did.
With no `origin`, a chief in a worktree of the repo takes the main checkout's folder (`cos-<main checkout dir>`), the one its leads read, rather than one named for its worktree.
