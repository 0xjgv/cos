`cos check` refuses a worktree `git status` cannot read (a corrupt index, say), after git's own last line, where it used to run the check and log a pass on a tree it never read; a check that leaves the worktree unreadable keeps its log footed `# failed:` and exits 1.
A PR comment's first line and a PR's title reach `cos pr`,
the WAKE packet and `cos board` on one line with their escape sequences and every character that does not print dropped: a body's `\r`,
an ESC,
a bidirectional mark or U+2028 from anyone who can comment on the PR no longer reaches a lead's pane or context.
A comment's first line now ends at any line break (`\r`, a form feed, U+2028), is the first line that shows anything, and has each run of whitespace as one space; a title over 200 characters is cut to 200 on `cos pr` and `cos board`, as `cos queue` cuts it.
`ledger post` and the channel's reads decide what may not be shown by `str.isprintable`,
not by a list: U+061C,
a zero-width space or joiner (an emoji joined by U+200D too),
a soft hyphen,
a no-break space and a private-use character are now refused in a post,
with the character named,
and escaped in an older one.
A `events.jsonl` line that is JSON and no object (`[]`, `3`, `null`) is `corrupt_log` (`malformed line <n>`), no longer a traceback.
`cos start` no longer calls a task its own branch holder,
a worker's rex-agents record is its task's,
a chief's last conversation is resumed,
its asker stays where it is and the default Claude account is the default,
when `LEDGER_DIR` or `CLAUDE_CONFIG_DIR` names its folder in another case on a disk that folds case (a repo folder renamed in case only, a path typed by hand);
`cos memory migrate` no longer calls a link to the repo's memory folder a link elsewhere there.
`cos teammate host` asks a teammate only for a sender whose Reason person is a member of its machine's team (`reason-network team`, read at each question): any other sender, and every sender while the team cannot be read, gets the reason as the reply's error and nothing runs.
The request and the reply are unchanged, so an asker on the previous version prints the refusal as any teammate error, and a host on the previous version still answers every sender until it updates.
A codex or agy teammate is refused a repo that tracks an SSH key by its name (`id_rsa*`, `id_dsa*`, `id_ecdsa*`, `id_ed25519*`),
`.npmrc`,
`.pypirc`,
`.git-credentials`,
`*.p12`,
`*.tfstate`,
`*.tfstate.backup`,
or anything under `.kube/` or `.gnupg/` at its top,
and every teammate's reads of those in the home directory and its repos are denied;
the name decides, so a project's `.npmrc` with no token is refused too.
