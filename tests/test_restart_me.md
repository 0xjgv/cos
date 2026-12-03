`tests/test_restart_me.py`: `cos restart-me` (`cos/bin/restart.py`'s `me`) and the `cos restart-stale` pass that acts on its requests.
Everything outside is faked as `tests/test_restart.py` fakes it, plus the process tree, `rex whoami` and a config dir holding the session's registry entry and `settings.json`;
its pane model's registry gains a larger `startedAt` on each `/restart`, and its transcript a `<command-name>` user line for each local command.
Asking: a request is written with its whole shape (conversation, pid, the registry's `startedAt`, pane, note joined into one line, time, the transcript's size, tries, why, its config dir, and whether `COS_ROLE` is `chief`);
a chief is told it is exited and resumed in its pane with its note, its terms loaded anew;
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
so does `machine.json`'s `auto_restart` `off`, naming `cos machine --write --auto-restart on`, with or without `COS_AUTO_RESTART=1` in the caller's environment;
so do two arguments, a flag, `--force` with two arguments or twice, and a note over 500 characters.
The pass: a request from the ledger's chief gets `/exit`,
then `cd <cwd> && env CLAUDE_CONFIG_DIR=<dir> COS_CHIEF_PROMPT='cos: restarted onto <version>; continue: <note>' LEDGER_DIR=<ledger> cos chief --resume <id>` in its pane's shell,
and is done in that pass with no Reason line or pop-up,
and its next request is refused by the receipt;
a chief back on another version than the installed one is done, its output naming both, with no pop-up;
a busy chief with a request gets no key;
a request on the installed version restarts, and counts as restarted only once `startedAt` grows, never by version;
a busy session, or one idle under 5 s, waits and gets no key;
a prompt holding a human's draft is never typed into and uses no try;
a note Reason does not take keeps the request, is sent again on the next pass with no second `/restart`, and once 30 minutes have passed is given up with one pop-up;
with no note, the line says only that it restarted;
a restart that landed after its pass stopped waiting gets its note on the next pass, with no second `/restart`;
a refusal the transcript gains once the restart landed is no reply and gives nothing up;
a human's prompt from after the request drops it with no key and no alert, while a tool result, an assistant line, a Reason message (`isMeta`), a local command and its output, a background task's notice and a prompt stamped before the request leave it;
its own `/restart`, refused and recorded in the transcript, does not drop it, and the next pass restarts it;
a lead with Remote Control connected, or whose folder is gone, gets no key, and its request is given up at once, its task's chief told why;
a chief with Remote Control connected is exited and resumed the same way and never gets `/remote-control`;
a chief that asked with `COS_ROLE=chief` and that no `chief.json` names waits with no key, and is given up at 30 minutes with one pop-up;
a chief whose `chief.json` records no pane waits with no key;
a session launched with flags `/restart` cannot carry over gets one `/restart`, and its request is given up at once with one pop-up;
when that pop-up reaches nobody, the passes after alert again and type nothing, and the request goes once one is reached;
once a restart landed, a second request is refused naming its version, until the installed version or the session's `settings.json` changes, and the refusal names `cos restart-me --force`, which asks anyway;
a request `cos restart-me --force` writes while a pass sends the old one's note is kept for the next pass;
a session whose registry and transcript live in its own config dir, which the pass's environment does not name, is restarted, gets its note, and its next request is refused by the receipt;
a newer prompt in that transcript drops its request;
3 failed tries drop the request and pop up the human once;
a request older than 30 minutes is dropped and its task's chief told, and when nobody is reached it stays for the next pass;
a gone registry, or a registry naming another conversation, drops the request and types nothing;
`--dry-run` and `--name` for another worker type and write nothing, and `--name` with the worker's rex-agents name, not its registry's, restarts it;
and requests are answered even when `rex-agents status` fails.
