`tests/claim.sh`: `cos claim-hook` (`cos/bin/claim.py`) on a real repo,
a bare remote under a `github.com/` path and a stub ingress server: `cd <wt> && git push origin <branch>` from another cwd and `git -C <wt> push` (the session id from the environment) each send one `Branch.subscribe` to `o/r <branch>` (repo lowercased from the push URL's path,
branch case kept) with the conversation,
the worktree,
`via: push`,
the push (sha and its reflog time) and where the session runs (`person` from `machine.json`, with no `reason-network` run, else from `reason-network who`; `pane` from `REX_BLOCK`, empty without it; `cwd` the hook's),
keyed `sub:<repo>:<branch>:<conv>:<sha>:<pushed>`;
a lead's push (`LEDGER_DIR` and `LEDGER_AS` set) subscribes its conversation as any session's does;
a second session's push sends its own;
a push with `-c`, `-o` and a `HEAD:refs/heads/<branch>` refspec sends;
a push on the line after a heredoc commit whose body holds an apostrophe sends, as does one on a later line of a `set -e` script, after a comment with an apostrophe, continued with a backslash-newline and piped to `tail`;
and `git stash push`,
a failed push after another session's push,
a failed push of a new branch,
a push whose reflog entry is older than 10 minutes,
another session's no-op or failed push of an already sent commit,
malformed JSON,
a bad session id,
an unreadable cwd,
unbalanced quotes,
a push to a non-GitHub remote (an ssh-alias `github.com-work` one sends),
`main` with no `origin/HEAD` and the branch `origin/HEAD` names send nothing,
while `main` sends once `origin/HEAD` names another;
a refusing or unreachable restate-server costs one `.sessions/hook.log` line each and exit 0;
the hook prints nothing and never stores or sends the command.
Against a stub admin `/query` too: `SessionEnd` queries once (`strpos` on the conversation's JSON) and sends `PR.session` with `live: false`,
no idempotency key,
only to the PR where the session (an earlier build's lead entry holding its conversation included) is active (not offline, declined, another conversation or an unparsable row);
`SessionStart` with `source: resume` calls it with `live: true` and its `person`, `pane` and `cwd` on each PR where it (such a lead entry included) is active or offline and prints each returned packet under one header line;
`SessionEnd` records a clean end, its `reason`, in `.sessions/ended/<conversation>`, even with restate-server down, but not for `reason: other` (a hangup: a closed or killed pane), and `SessionStart` removes it;
a session id holding a path stays one file under `.sessions/ended`;
`startup` and a bad session id send nothing;
a hanging `/query` or send (30 s) ends the `SessionEnd` hook within 5 s, a bound a loaded machine keeps, with one `timed out` line;
a refusing or unreachable admin API costs one `hook.log` line, no output and exit 0.
As a `Stop` hook: one `Owner.stop` call (`/restate/call/Owner/<conv>/stop`, no body, no idempotency key);
a reply with a `reason` printing one `{"decision": "block", "reason"}` and writing one `blocked: true` row to `.sessions/stops.jsonl` with its `at`;
a reply owing two wakes with no reason writing one `blocked: false` row each and printing nothing;
a reply owing nothing writing and printing nothing;
`stop_hook_active: true` and a bad session id sending and writing nothing;
a hanging call (30 s) ending the hook within 5 s with one `timed out` line, and a refusing or unreachable restate-server one `hook.log` line each, with no output, no row and exit 0.
Antigravity (agy) payloads (camelCase, `conversationId`, the command in `toolCall.args.CommandLine`): a `run_command` push subscribes `antigravity:<id>`, and one named by another tool sends nothing;
a push from a `cwd` outside any repository (an agy chief's `<ledger>/agy`, where agy runs its commands) sends nothing, and one that `cd`s into the repository subscribes that worktree;
`PreToolUse` prints `{"decision": "deny", "reason": "the human merges: cos queue"}` for `gh pr merge`, a `gh api` PUT to `pulls/<n>/merge`, `mergePullRequest` and the deploy scripts, and `{"decision": "allow"}` for anything else, a payload with no tool call included, sending nothing;
a Claude Code `PreToolUse` (and a Codex one under `--harness codex`) prints `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "the human merges: cos queue"}}` for `gh pr merge` and nothing for `gh pr view`;
`Stop` calls `Owner.stop` on `antigravity:<id>` and prints `{"decision": "continue", "reason"}` for a reason, and a stop that continues, the human canceled, or that follows a refused one (`executionNum` 1 with `continuationActive: false`, as agy 1.5.21 sends it) sends nothing;
`SessionStart` with `COS_ROLE=chief` writes its conversation into `<LEDGER_DIR>/chief.json` only when the hook runs under a process the record holds, keeping the rest of the record.
A Claude Code chief's `SessionStart` after a `/clear` (source `clear`, a new session id) does the same, with the cleared conversation as `previous`, and sends nothing;
one from a session the chief starts from its shell (`claude -p`, or `claude --resume` of another conversation), whose nearest agent process is its own `claude`, leaves `chief.json` as it was.
A chief process not named as an agent, as an npm install's node wrapper, counts the agent below it as its own and records.
The guard also denies a deploy or `all_wave_deployments.sh` after `cd x &&`,
`;` or `(`,
run by `python3.12`,
`uv run --with x` or directly as `./scripts/deploy_web.py`,
denies `gh pr merge` anywhere in the command (after variable assignments, leading blanks, `then`, `if`, `!`, `timeout`, inside `bash -c '...'`, after gh's `-R` or `--repo=`, a commit message that names it included),
and lets `cat`,
`git log --` and `echo` of the deploy names a `grep` of `mergePullRequest`,
and the human's `cos queue --next` and `cos decide` (which refuse inside an agent by themselves) run;
a second agy conversation under the chief moves the first to `previous`, and a claude chief's record (no `harness: agy`) is left alone.
