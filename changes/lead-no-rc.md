Leads run without Remote Control, every Claude Code session moves to a new version by itself, the chief included, and `cos restart-stale` sends one notice per session per version instead of one each hour.
`cos start` launches each Claude lead and role worker with `remoteControlAtStartup: false` in its `--settings`, which beats your own settings' `true`; the chief and `cos profile` keep yours, and the chief's terms have it launch its own Claude role workers the same way.
`/restart` refuses a session with Remote Control connected, and that refusal never reached the transcript in time, so on 2026-12-03 each lead took 7 to 14 tries; the Remote Control disconnect dialog code is gone.
A lead you attach Remote Control to by hand (`/remote-control` in its pane) gets no key, and its chief is told once per version to disconnect it or restart it by hand.
A stale chief idle 2 minutes, and a chief's `cos restart-me`, now exit and resume in its pane with `COS_CHIEF_PROMPT='cos: restarted onto <version>.' cos chief --resume <id>` (`; continue: <note>` for a request), the way `cos failover` moves a chief, which now shares that code;
its Remote Control comes back by itself on the same link, and each failure that leaves it down pops you up with the line to run by hand.
It gets `/exit` only while its own process is its pane's foreground, it is back once its conversation runs in its pane on any version, its resume passes the options it launched with but not `--` and what follows it, and one whose `chief.json` records no pane waits.
The chief's hourly Reason line asking it to disconnect Remote Control and restart itself is gone, and so is `cos failover`'s pop-up to reconnect Remote Control.
Only a newer installed version makes a session stale: `~/.local/bin/claude` flipped between 2.1.334 and 2.1.335 sixteen times that night, and each flip restarted every lead again and re-sent every notice.
A notice is now keyed by session, installed version and kind, and a session's tries by session and installed version, 10 minutes apart on any version, so such a flip repeats neither; a session that was told under an older cos may be told once more after the update.
A worker whose folder is gone gets no key, and its chief is told once that it is orphaned and to close it with `cos close`; a worker held in a background shell for an hour has its chief told the oldest command it runs and that command's age.
`cos close <task>` on a task already done or dropped no longer refuses with "no open task": it stops what is left of its lead and leaves the state, whatever chief's rex-agents identity launched the lead's pane, and says when nothing runs (an unknown task now reads "no such task").
On any task it stops the lead's Claude Code process,
found by its registry entry naming the task's `lead_conversation` or a cwd in its worktree,
with every descendant it had before its pane closed,
and each process whose cwd or command line names the lead's scratchpad (`<tmp>/claude-<uid>/<project>/<sessionId>`),
such as a server or a `tail -F` loop that outlived the lead under PID 1.
On a done or dropped task it matches by the worktree only once that folder is gone, since one still there can be a later task's or hold your editor, and on any task each signal goes only to a pid `ps` shows with the start it was found with.
A refusal after a KILL now reads "processes <pids> still run after a KILL; its worktree stays".
A worktree field that names a repository's main checkout (its `.git` a directory) now matches no process, on any task, since the chief and you work there.
