A Claude Code chief or lead that cos launched comes back on the installed cos's terms after `cos restart-me` (Claude Code's `/restart`) or `/compact`, in the same conversation and pane.
Both replay the terms appended at launch,
so `cos chief` and `cos start` now set `COS_TERMS`,
the digest of those terms,
and run the new `cos terms --hook` on `SessionStart`: when the terms the installed cos renders for the session differ (a chief's from `cos/agents/`, a lead's from its task's fields),
it writes them to `<state root>/.sessions/terms/<digest>.md` and tells the session to read that file in full,
since it replaces the launch terms.
`cos terms lead` prints a lead's terms, and `cos start` writes the terms file with it, whole on each run; `cos chief` renders its terms through the same code.
A session launched before this release reloads its terms only with a fresh launch, and a Codex or agy chief and a Codex lead have no reload.
