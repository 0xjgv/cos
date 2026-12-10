`tests/test_asker.py`: `cos asker` (`cos/bin/asker.py`) against a stub `claude` that reports its argv, environment, pid and cwd, and the source tree's `ledger`.
The asker is `claude --session-id <new> --model haiku --remote-control "<ledger> decisions"` with `cos/agents/asker.md` as its whole system prompt (`--system-prompt`, never `--append-system-prompt`), `--dangerously-skip-permissions` and the first prompt `Start the loop.`;
it loads only its loop's tools (`--tools Bash,AskUserQuestion`), no MCP server (`--strict-mcp-config` with no `--mcp-config`) and no user, project or local settings file (`--setting-sources ""`), and never `--bare`;
its `--settings` run `cos claim-hook --harness claude-code || true` (900-second timeout) on `PreToolUse` for `Bash|AskUserQuestion` and on `PostToolUse` for `AskUserQuestion`;
they also skip the bypass-permissions prompt and keep phone pushes on, with the advisor tool, auto-memory and the `cc-plugin-easel` plugin off, and set `disableAgentView`, so ← and `/background` cannot move the asker to the background;
its environment has `LEDGER_DIR`, `LEDGER_AS=driver` and `COS_ROLE=asker`, and none of the inherited `CLAUDECODE`, `CLAUDE_CODE_SESSION_ID`, Reason variables, `COS_PROFILE` or `COS_TERMS`;
`<ledger>/asker.json` records claude's own pid (exec keeps it) with its start time, the conversation, `REX_BLOCK`, the cwd and `CLAUDE_CONFIG_DIR` as `config` (null when it is unset or empty).
The pane command (`asker.command`) built by an opener whose state root is its `XDG_STATE_HOME`'s, run where `COS_STATE` names another, hands the asker the opener's as `COS_STATE`, so its queue reads the `cos verify` records the chief's does.
With `ps` failing it exits 1 with nothing launched or recorded, since a record with no start time matches no process.
With `claude`'s exec failing (`os.execvpe` patched to raise) it exits 1 naming the error and leaves `asker.json` as it was: none where there was none, and an earlier asker's record, its account included, byte for byte.
A second `cos asker` while the first (a held stub) runs exits 1, naming its pid, conversation and Rex pane, and leaves the record; once the first exits, a new one starts with a new conversation.
`cos asker --wait`,
with no PR doc in `wakes.db`,
prints the first ask to the human as one question,
skips the questions its conversation's `<ledger>/asks/<session>.json` lists as asked while another conversation still gets them,
and with all asked waits until a new ask lands in `events.jsonl`,
then prints it.
Five `events.jsonl` changes, then an ask, all within the minute, cost one `wakes.db` read (a counting `wakes.read` that raises `wakes.Error`), and the ask still prints.
A stray argument, a `LEDGER_DIR` that is no directory and `--wait` without `CLAUDE_CODE_SESSION_ID` exit 2 with nothing launched or recorded.
Opening its pane, against a fake Rex (one session, one tab, its panes in a JSON file): `asker.open_pane` splits the chief's pane to the right at 33%, `--cwd` the given directory, labelled `cos-asker:<ledger>`, unfocused, running `asker.command`;
a second open reuses the live pane and splits nothing;
`asker.stop` closes the stopped asker's recorded pane only while `asker.json` still names its processes: with another asker recorded meanwhile it closes nothing, returning when that one has exited and raising `leadpane.Error` while it runs;
an asker held mid-dialog on one account (its conversation's `asks` state shows the question cleared and asked) is stopped by `asker.open_pane` on another (SIGTERM, its pane closed, `moved`),
a new `cos asker` on that account then starts with a new conversation,
and `cos asker --wait` there prints the same question again;
a pane with the label that shows only a shell (a husk) is closed and replaced, and another ledger's pane is left alone;
a chief pane Rex does not know raises `leadpane.Error` and splits nothing;
its label lacks rex-agents' worker prefix, the only panes `cos restart-stale` types into.
