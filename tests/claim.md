`tests/claim.sh`: `cos claim-hook` (`cos/bin/claim.py`) on a real repo,
a bare remote under a `github.com/` path and a scratch state root,
with a `reason-network` stub that no hook runs: `cd <wt> && git push origin <branch>` from another cwd and `git -C <wt> push` (the session id from the environment) each write the session's entry to the `o/r <branch>` row of `wakes.db` (repo lowercased from the push URL's path,
branch case kept) with the conversation,
the worktree,
`via: push`,
the push (sha and its reflog time) and where the session runs (`pane` from `REX_BLOCK`, empty without it; `cwd` the hook's);
a lead's push (`LEDGER_DIR` and `LEDGER_AS` set) subscribes its conversation as any session's does;
a second session's push adds its own entry after the first;
a push with `-c`, `-o` and a `HEAD:refs/heads/<branch>` refspec writes;
a push on the line after a heredoc commit whose body holds an apostrophe writes,
as does one on a later line of a `set -e` script,
after a comment with an apostrophe,
continued with a backslash-newline and piped to `tail`,
and one after a commit whose `$(cat <<'DOC' ...)` message says `cd`,
from the session's folder;
and `git stash push`,
a failed push after another session's push,
a failed push of a new branch,
a push whose reflog entry is older than 10 minutes,
another session's no-op or failed push of an already written commit,
malformed JSON,
a bad session id,
an unreadable cwd,
unbalanced quotes,
a `PreToolUse` or `PostToolUse` for a tool with no command (Codex's hooks match every tool),
a push to a non-GitHub remote (an ssh-alias `github.com-work` one writes),
`main` with no `origin/HEAD` and the branch `origin/HEAD` names leave `wakes.db` as it was,
while `main` writes once `origin/HEAD` names another;
a `wakes.db` that cannot be opened (a directory there) costs one `.sessions/hook.log` line naming the file and SQLite's cause, and exit 0;
a payload that is not JSON, the one that makes the hook raise, leaves the traceback in `.sessions/hook.log`, and the other bad payloads leave nothing there;
the hook prints nothing and never stores the command.
On rows seeded through `wakes.py`: a clean `SessionEnd` marks the session offline (`session ended`) where it is active,
and on each row where it is not declined gives up owning the PR,
so the PR it owns changes while its offline rows (owning and holding nothing),
its declined row and another conversation's stay as they were;
`SessionStart` with `source: resume` makes it active again with its pane and real cwd on each PR where it is active or offline (not declined, not another conversation's),
takes the missed wake nobody owns,
delivered and started,
and prints it as its WAKE packet,
the PR's URL added to the header an older cos stored without it and no next subscriber named,
under one header line;
`SessionEnd` records a clean end, its `reason`, in `.sessions/ended/<conversation>`, even when `wakes.db` cannot be opened, but not for `reason: other` (a hangup: a closed or killed pane), which leaves `wakes.db` as it was too, though the session owns a PR there;
`SessionStart` removes the record;
a session id holding a path stays one file under `.sessions/ended`;
`startup` and a bad session id change nothing;
a write lock another process holds on `wakes.db` ends the `SessionEnd` hook within 5 s, a bound a loaded machine keeps (its budget is 0.8 s), with one `database is locked` line and the rows unchanged;
a `wakes.db` that cannot be opened costs one `hook.log` line per hook naming the cause, no output and exit 0.
As a `Stop` hook,
on rows where a session owns a PR and holds its delivered wake,
not pushed since,
that the PR's last read flags: with `machine.json`'s `stop_gate` at `block`,
one `{"decision": "block", "reason"}` naming each owed wake the session's earlier `stops.jsonl` rows do not name (another session's rows name none of its own),
and one `blocked: true` row each,
with its `at`;
with the gate off, a session owing two wakes writes one `blocked: false` row each and prints nothing;
one owing nothing writes and prints nothing;
`stop_hook_active: true` and a bad session id write nothing, though the first owes a wake;
a `wakes.db` that cannot be opened costs one `hook.log` line, with no output, no row and exit 0.
Antigravity (agy) payloads (camelCase, `conversationId`, the command in `toolCall.args.CommandLine`): a `run_command` push writes `antigravity:<id>`'s entry to its branch's row, and one named by another tool writes nothing;
a push from a `cwd` outside any repository (an agy chief's `<ledger>/agy`, where agy runs its commands) writes nothing, and one that `cd`s into the repository writes that worktree;
`PreToolUse` prints `{"decision": "deny", "reason"}` for `gh pr merge`,
with a reason that starts "the human merges: cos queue" and names the inert commands a command that only names a merge may run,
a `gh api` PUT (`-X PUT`, `-XPUT` or `--method=put`) to `pulls/<n>/merge`,
`mergePullRequest` and the deploy scripts,
each of them with quoting in its own words too (`gh pr 'merge'`, `"merge"`, `mer''ge`, `mer\ge`, `'pr'`, `g""h`, `$'gh' pr $'merge'`, after a quoted flag value, inside `bash -c "..."` and in a heredoc a shell reads;
`-X 'PUT'`, to `merge-async` too, and a quoted method beside a quoted endpoint;
`merge""PullRequest`;
`'scripts/deploy_web'.py`, `deploy_"web".py`, `'python3'`, `bas'h'` and `all_wave_'deployments'.sh`),
an `enablePullRequestAutoMerge` or `enqueuePullRequest` mutation,
a `gh api` call of `repos/<owner>/<repo>/merges` (with `{owner}/{repo}` and `--method POST` too),
a PUT to `pulls/$n/merge` or `pulls/${n}/merge`,
and a deploy script a command's words run: after variable assignments (`AWS_PROFILE=prod python3 ...`, `A=1 B=2 ./all_wave_deployments.sh`, `bash -c 'A=1 python3 deploy_web.py'`, a value that quotes an apostrophe, a blank or a newline, a value that is a command substitution),
and after a wrapper (`nohup`, `timeout 60`, `sudo -u root`, `xargs`, `nice -n 5`, `nohup` before a quoted script name, `timeout 60` or `nohup sh` before a quoted folder that holds a space),
while their neighbours run: `gh issue create --title 'the pr' --body 'merge it'` (a quoted text of several words is one argument),
a GET of `pulls/<n>/merge`,
a PUT to `pulls/<n>/update-branch`,
`repos/o/r/contents/docs/merges.md`,
a `disablePullRequestAutoMerge` or `dequeuePullRequest` mutation,
a `grep`,
a commit message and an `echo` that only name the new forms,
`make 'A=1' deploy_web.py`,
`make A=1 deploy_web.py` and `ruff check 'scripts/deploy_web'.py`,
`timeout 60 pytest tests/deploy_web.py` and `sudo -u root cat deploy_web.py` (a wrapper before a command that runs no deploy script),
a commit message that names a deploy behind an assignment and a wrapper,
and `cat deploy_web.py` before 2000 nested `$(`,
which the guard cannot read and which holds only a script's name;
a 100 KB `echo` that names nothing (of `'/'`, of blank lines, of 6,250 deploy script names out of run position) is allowed within 5 s, spawn to exit, the hook killed at 5 s otherwise, where the first two took minutes while the deploy rule searched from each command start;
and `{"decision": "allow"}` for anything else, a payload with no tool call included, writing nothing;
`Stop` on a wake `antigravity:<id>` owes,
under the gate,
prints `{"decision": "continue", "reason"}`,
and a stop that continues,
the human canceled,
or that follows a refused one (`executionNum` 1 with `continuationActive: false`, as agy 1.5.21 sends it) prints and writes nothing,
its earlier row removed so the wake would be named again;
`SessionStart` with `COS_ROLE=chief` writes its conversation into `<LEDGER_DIR>/chief.json` only when the hook runs under a process the record holds, keeping the rest of the record.
A Claude Code chief's `SessionStart` after a `/clear` (source `clear`, a new session id) does the same, with the cleared conversation as `previous`, and leaves `wakes.db` as it was;
one from a session the chief starts from its shell (`claude -p`, or `claude --resume` of another conversation), whose nearest agent process is its own `claude`, leaves `chief.json` as it was.
A chief process not named as an agent, as an npm install's node wrapper, counts the agent below it as its own and records.
The guard also denies a deploy or `all_wave_deployments.sh` after `cd x &&`,
`;` or `(`,
run by `python3.12`,
`uv run --with x` or directly as `./scripts/deploy_web.py`,
by a python's path (`/usr/bin/python3`),
by a path holding a space (`python3 '/a b/deploy_x.py'`, run directly too),
or inside `sh -c` or `eval`.
It denies `gh pr merge` in a command that runs anything but an inert command: after assignments, leading blanks, `;`, `&&`, `||`, `then`, `if`, `!`, `timeout`, `sudo`, `nohup`, `env` or `xargs`, and as `find -exec`'s command.
It denies it inside `bash -c`, `sh -c`, `eval`, `builtin eval`, `env -S`, `watch` or `ssh host`.
It denies it after gh's flags (`-R`, `--repo=`, `--subject x`) or `pr`'s,
across a continued line,
in `gh pr comment --body`,
and in a shell reading a pipe,
a `<<<` string,
`<(...)` or a heredoc,
or `source` or `.` reading one,
a quoted backslash-newline before it included (bash keeps it in quotes, so a later shell runs the next line).
It denies it in a command substitution: bare,
in double quotes,
in backticks nested in backticks,
in gh's arguments,
as the program,
one whose quoted or escaped `)` does not close it,
one after a comment holding an apostrophe,
one in a heredoc whose word is unquoted (single-quoted there too),
one that spans lines (a `$(...)` or `<(...)`) while a heredoc waits for its body,
which bash reads after the next newline in the heredoc's own substitution (a pattern kill there too),
and the lines after a heredoc inside a multiline command substitution,
past its terminator;
and it lets a commit message heredoc in `$(...)` holding `1)`, an empty `<<''` word, or a heredoc in `<(...)` run;
and `git commit --patch` or `--interactive`, and `rg` with `--pre` after a `--`.
It denies a `mergePullRequest` mutation `gh api graphql` reads from a `<<<` string or a heredoc, an inert command made to run a program (`GIT_EDITOR='...' git commit`, `printf -v EDITOR`, `git grep -O`, `rg --pre`), and a merge followed by a comment of 1000 nested `$(`.
It denies a merge after a `<<` in single or double quotes (beside a quoted lone `<<`, in a double quote across lines that closes before the merge, in bash's `$'...'`, in a command substitution, or in an unquoted heredoc's substitution) whose word ends a later line, a heredoc after it included.
It denies a merge after a heredoc whose body ends at its whole word (`<<true:`, not `true`),
on the line after a comment that ends in a backslash,
in a command substitution past a `)` in a comment,
and as the command a redirection follows when shlex lexes it with an operator (`(<ls gh pr merge 7)`, a line that starts `<ls`).
It denies `git commit --edit`, `--ed` or `-em` and `git add` with `-e`, `--edit`, `-p`, `--patch`, `-i` or `--interactive`, which open an editor or a prompt, `git -C` or `-c` before a subcommand, `rg --pre=sh`, and a merge in an `if` or `while` body.
It lets a command whose commands are all inert name the merge or a deploy: `cat`, `git log --` and `echo` of the deploy names, `git commit -m`, `grep` (of `mergePullRequest` and the `gh api` merge too), `rg`, `ledger say`, `ledger ask`, `echo` and `git log --pretty=%s | grep`.
So too a command substitution or a `<<` in single quotes (`` ledger say x 'Document `gh pr merge 7` in the runbook' ``, `rg -F '$(gh pr merge 7)' tests`, `ledger say x 'Use <<EOF to document gh pr merge 7'`),
`$(date)` in `ledger say`,
and a quoted heredoc's body `cat` writes,
a substitution there included.
So too `git commit -F -` with an unquoted heredoc's body without a substitution and `git commit -m "$(cat <<'EOF' ...)"` as Claude Code writes a commit message.
So too one command of each of `cd`, `git add`, `status`, `diff`, `log`, `show` and `blame`, `head`, `tail`, `wc`, `egrep`, `fgrep`, `ls`, `true` and `:`.
So too `git --no-pager log` and `git -P log`,
a `grep` whose pattern is `--pre`,
and a `grep` in an `if` or `while` condition with an `echo` body,
a `--` before `rg`'s or `git commit`'s files,
a heredoc `cat` reads in a `( )` group,
and backticks nested in a double-quoted backtick body with an escaped `"`.
It lets a test script `bash` runs beside a `gh` that does not merge (`bash tests/claim.sh && gh pr checks 7`) and the human's `cos queue --next` and `cos decide` (which refuse inside an agent by themselves) run;
a second agy conversation under the chief moves the first to `previous`, and a claude chief's record (no `harness: agy`) is left alone.
The guard denies a pattern kill with its own reason,
which names `kill -- -<pgid>` and says to run a pid lookup and a kill apart: `pkill` and `killall` by any path and flags,
a `kill` in a command that runs `pgrep`,
`pidof` or `ps` (`kill $(pgrep -f x)`, `pgrep -f x | xargs kill`, `xargs -n 1`, `ps aux | grep x | awk '{print $2}' | xargs kill`, a quoted or backticked substitution, a `for` loop over one),
and a `kill` of pid `-1` or `0` (`kill -1`, `kill -9 -1`, `kill -- -1`, `kill -s KILL -1`, `kill 0`, `kill -- 0`).
It reads the command's words,
not its text: it denies them after an assignment,
`sudo -u`,
`sudo --user`,
`sudo -p`,
`timeout --signal`,
a redirection between a kill's arguments (`kill -9 2>/dev/null -1`),
`doas -u`,
`env`,
`timeout -s KILL 5`,
`nice -n 5`,
`setsid`,
`stdbuf -o L` or `-oL`,
`caffeinate -t 5`,
`nohup`,
`!`,
`exec`,
`command`,
`time`,
`then`,
`{`,
`&&` or a leading redirection (on a later line too),
inside `bash -c`,
`bash -o pipefail -c`,
`sh -c`,
`eval` or `env -S`,
on the line after a comment with an apostrophe or one that ends in a backslash,
before one (`pkill -f x  # it's done`),
after a `#` inside a word (`a#b`, `$#`) or a quoted one (`'#1'`),
after a quote that spans lines,
after `echo "a <<END"` whether a line `END` follows or not (a `<<` in quotes opens no heredoc),
and on a line that bash's `$'don\'t'` quoting keeps from lexing.
It lets `kill 1234`,
`kill -TERM 1234`,
`kill -- -5678`,
`kill $!`,
`kill -0 1234`,
`kill -1 1234` (signal 1),
`pgrep -fl 'cos verify'` and `ps -o pgid= -p 1` alone,
`command -v pkill`,
`echo hi > /tmp/pkill`,
`bash script.sh -c 'pkill -f x'` (an argument of a script),
`echo pkill`,
`grep -n pkill`,
`rg killall`,
a heredoc body holding `pkill -f x` and a commit message naming `pkill`,
on one line,
on several,
or on the line after a `$'don\'t'`,
run.
End to end, a fake session whose command line carries `cos verify` and a fake `cos verify` in its own process group both match `pgrep -f 'cos verify'`; the guard denies `pkill -f 'cos verify'`, and `kill -- -<pgid>`, the stop its reason names, ends the check while the session lives.
A Claude Code chief's `PreCompact` (`COS_ROLE=chief`, `LEDGER_DIR` set) prints the compaction instructions, under 10,000 characters, ending with plain `cos board` and `ledger inbox`, and leaves its `<LEDGER_DIR>/board-cursor/<hash>.json` in place;
a lead's (`COS_ROLE` unset or `lead`), a plain session's and a Codex or agy chief's print nothing;
none changes `wakes.db`, and no hook in the file runs `reason-network`.
A chief an older cos launched still passes `UserPromptSubmit`: under `COS_ROLE=chief` with `LEDGER_DIR` set and a stub `ledger` on PATH, the hook runs no `ledger`, prints nothing, leaves `wakes.db` as it was, runs no `reason-network` and exits 0.
