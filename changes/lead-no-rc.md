Leads run without Remote Control, every Claude Code session moves to a new version by itself, the chief included, and `cos restart-stale` sends one notice per session per version instead of one each hour.
`cos start` launches each Claude lead and role worker with `remoteControlAtStartup: false` in its `--settings`, which beats your own settings' `true`; the chief and `cos profile` keep yours.
`/restart` refuses a session with Remote Control connected, and that refusal never reached the transcript in time, so on 2026-12-03 each lead took 7 to 14 tries; the Remote Control disconnect dialog code is gone.
A lead you attach Remote Control to by hand (`/remote-control` in its pane) gets no key, and its chief is told once per version to disconnect it or restart it by hand.
A stale chief idle 2 minutes, and a chief's `cos restart-me`, now exit and resume in its pane with `cos chief --resume <id> 'cos: restarted onto <version>.'` (`; continue: <note>` for a request), the way `cos failover` moves a chief, which now shares that code;
its Remote Control comes back by itself on the same link, and each failure that leaves it down pops you up with the line to run by hand.
The chief's hourly Reason line asking it to disconnect Remote Control and restart itself is gone, and so is `cos failover`'s pop-up to reconnect Remote Control.
Only a newer installed version makes a session stale: `~/.local/bin/claude` flipped between 2.1.334 and 2.1.335 sixteen times that night, and each flip restarted every lead again and re-sent every notice.
A notice is now keyed by session, installed version and kind and survives such a flip; a session that was told under an older cos may be told once more after the update.
A worker whose folder is gone gets no key, and its chief is told once that it is orphaned and to close it; a worker held in a background shell for an hour has its chief told the oldest command it runs and that command's age.
