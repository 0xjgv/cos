`tests/test_restart_me.py`: `cos restart-me` (`cos/bin/restart.py`'s `me`) and the `cos restart-stale` pass that acts on its requests.
Everything outside is faked as `tests/test_restart.py` fakes it, plus the process tree, `rex whoami` and a config dir holding the session's registry entry and `settings.json`;
its pane model's registry gains a larger `startedAt` on each `/restart`, and its transcript a `<command-name>` user line for each local command.
Asking: a request is written with its whole shape (conversation, pid, the registry's `startedAt`, pane, note joined into one line, time, the transcript's size, tries, why, told);
a second while one is pending keeps the first and its note, writes nothing else and says so, and one left from before the session's last restart is replaced;
outside an agent session,
on Codex (naming `cos chief --harness codex --resume <id>` for a chief, else `rex-agents resume --name <worker>` and `codex resume <id>`),
on agy (naming `cos chief --harness agy --resume <id>` for a chief, `rex-agents resume --name <worker>` from its rex-agents record for a worker, and `<this worker>` with no record),
with `COS_AUTO_RESTART=0`,
outside a Rex pane,
with no Claude Code process above it whose registry names its conversation,
or with another program in the pane's foreground,
it exits 2,
says why and writes nothing;
so does `machine.json`'s `auto_restart` `off`, naming `cos machine --write --auto-restart on`, unless `COS_AUTO_RESTART=1` turns it on;
so do two arguments, a flag and a note over 500 characters.
The pass: a request restarts an idle chief, which the stale pass only tells, and the pass after sends `cos: restarted onto <version>; continue: <note>` over Reason, with nothing typed but `/restart`;
a chief with a request waiting is not told to restart by hand;
a request on the installed version restarts, and counts as restarted only once `startedAt` grows, never by version;
a busy session, or one idle under 5 s, waits and gets no key;
a prompt holding a human's draft is never typed into and uses no try;
a note Reason does not take keeps the request, is sent again on the next pass with no second `/restart`, and once 30 minutes have passed is given up with one pop-up;
with no note, the line says only that it restarted;
a restart that landed after its pass stopped waiting gets its note on the next pass, with no second `/restart`;
a refusal the transcript gains once the restart landed is no reply;
a human's prompt from after the request drops it with no key and no alert, while a tool result, an assistant line, a Reason message (`isMeta`), a local command and its output, a background task's notice and a prompt stamped before the request leave it;
its own `/restart`, refused and recorded in the transcript, does not drop it, and the next pass restarts it;
a lead with Remote Control connected has it disconnected and restarts;
a chief with Remote Control connected gets one Reason line asking it to disconnect, no key, then restarts once the human has disconnected it, and a chief whose `/restart` is refused for Remote Control its registry did not show is not disconnected;
a session launched with flags `/restart` cannot carry over gets one `/restart`, and its request is given up at once with one pop-up;
once a restart landed, a second request is refused naming its version, until the installed version or the session's `settings.json` changes;
3 failed tries drop the request and pop up the human once;
a request older than 30 minutes is dropped and its task's chief told, and when nobody is reached it stays for the next pass;
a gone registry, or a registry naming another conversation, drops the request and types nothing;
`--dry-run` and `--name` for another worker type and write nothing;
and requests are answered even when `rex-agents status` fails.
