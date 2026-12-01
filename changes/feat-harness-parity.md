One contract for every harness: `cos chief --harness codex` runs the chief on Codex (`gpt-6.2-astra` at xhigh effort and low verbosity, the terms as developer instructions, cos's hooks on every event, all per session),
beside Claude Code and agy,
and `identities.HARNESSES` holds one record per harness that `tests/test_harness_contract.py` runs the contract over.
Every chief runs at its harness's highest effort with low verbosity, set per session: a Claude Code chief now passes `--effort xhigh`.
A Claude Code chief also gets every `cos claim-hook` event in its `--settings`, so its Stop gate and clean exit no longer depend on the user's own settings.
`cos/agents/cos.md` and `lead.md` name capabilities, not one harness's tools; each session gets them after its preface, `cos/agents/harness/<kind>.md`, a lead's terms file included.
The merge guard moves into cos: `cos claim-hook` on `PreToolUse` denies `gh pr merge`, a `gh api` merge and production deploys on every harness with "the human merges: cos queue", so a Claude Code chief no longer holds a merge for your approval in its pane;
approve it in `cos queue` or merge on GitHub.
`cos start` gives a Claude Code lead that guard in its `--settings`, and a Codex lead cos's hooks through `rex-agents launch --config` (rex-agents#13), so a Codex lead needs a rex-agents with it and no longer runs `cos watch` for its own PR.
A Codex chief trusts its repo and cwd for its session only (`-c projects=…`), so Codex shows no trust dialog and writes nothing to `~/.codex/config.toml`.
`cos claim-hook --harness <kind>` reads that harness's payload; a bare `cos claim-hook` reads Claude Code's or agy's as before.
The guard refuses `gh pr merge` anywhere in a command, as agy's did, now for every harness: a commit message that names it is refused too (use `git commit -F <file>`).
`cos cost`, `cos improve` and `cos audit` still read only Claude Code transcripts.
A Codex session's `SessionEnd`, which Codex fires only on `/quit` and Ctrl-C, marks a clean exit, so a WAKE's resume and `cos start --recover` leave a lead that quit on purpose alone; `cos revive --auto` still tracks only Claude Code sessions.
Merges need the human: the guard never blocks the human's own shell, where `gh pr merge`, `cos decide` and `cos queue --next` run through no hook.
`cos decide`'s answer to a task-less ask now reaches a Codex or agy chief, through the conversation `chief.json` names.
