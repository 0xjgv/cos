`tests/test_restart_me.py`: `cos restart-me` (`cos/bin/restart.py`'s `me`) and the `cos restart-stale` pass that acts on its requests.
Everything outside is faked as `tests/test_restart.py` fakes it, plus the process tree, `rex whoami` and a config dir holding the session's registry entry and `settings.json`;
its pane model's registry gains a larger `startedAt` on each `/restart`, and its transcript a `<command-name>` user line for each local command.
Asking: a request is written with its whole shape (conversation, pid, the registry's `startedAt`, pane, note joined into one line, time, the transcript's size, tries, why, its config dir, and whether `COS_ROLE` is `chief`);
a chief is told it is exited and resumed in its pane with its note, its terms loaded anew;
`--fresh` with a handoff, from a chief (`COS_ROLE=chief`), writes the request with `"fresh": true` and the handoff as its note, and tells it `cos chief --fresh` starts it anew;
`--force` before or after `--fresh` is taken, and `--fresh` twice is refused;
a `--fresh` while a plain request is pending replaces it, and a second `--fresh` keeps the first handoff and says so;
a second while one is pending keeps the first and its note, writes nothing else and says so, and one left from before the session's last restart is replaced;
outside an agent session,
on Codex (naming `rex-agents resume --name <worker>` and `codex resume <id>`),
on agy (naming `rex-agents resume --name <worker>` from its rex-agents record, and `<this worker>` with no record),
with `COS_AUTO_RESTART=0`,
outside a Rex pane,
with no Claude Code process above it whose registry names its conversation,
or with another program in the pane's foreground,
it exits 2,
says why and writes nothing;
so does `machine.json`'s `auto_restart` `off`, naming `cos machine --write --auto-restart on`, with or without `COS_AUTO_RESTART=1` in the caller's environment;
so do two arguments, a flag, `--force` with two arguments or twice, and a note over 500 characters;
so does `--fresh` with no handoff or a blank one, from a session whose `COS_ROLE` is not `chief` (none, `lead`, a Codex worker), saying a lead's or worker's context is its task, and from a Codex or agy chief, saying a chief runs on Claude Code only.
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
a `--fresh` request from the ledger's chief,
launched with `--model opus` in a directory with a space and its transcript under its own config dir,
gets `/exit`,
then `cd '<cwd>' && env CLAUDE_CONFIG_DIR=<dir> COS_CHIEF_PROMPT='cos: fresh start; the conversation before this one is <id>, transcript <path>: search it with grep for an id when you need its detail, never read it whole. Handoff: <handoff>' LEDGER_DIR=<ledger> cos chief --model opus --fresh` in its pane's shell,
and is done once a Claude Code there runs the new conversation `chief.json` records,
with no Reason line or pop-up and nothing typed on the next pass;
with its transcript gone from disk, the prompt names the old conversation and the handoff alone;
a chief launched with `-r<id>` or `-r=<id>` beside `--model opus` gets a line that keeps `--model opus`, names no conversation and ends in `--fresh`;
a `/restart` in place between the ask and the pass sends no handoff over Reason, and the pass still starts the chief on a new conversation;
with a second live process on the chief's `chief.json`, a `--fresh` request gets no key, its chief stays running, and the request is given up with one pop-up naming that process's pid and pane, while a plain request is exited and resumed as before;
a fresh chief back on its old conversation, on a conversation `chief.json` does not record, or not back at all, takes the failure path: exit 1 and one pop-up naming it, its conversation and the exact line to run by hand, `--fresh` and the handoff in it;
a fresh chief whose process outlives its `/exit` gets nothing typed in its pane, and its one pop-up gives that line to run once its pane shows its shell;
after a fresh start, a plain request from the new conversation is refused by the receipt, and `--force` writes it under that conversation;
a session launched with flags `/restart` cannot carry over gets one `/restart`, and its request is given up at once with one pop-up;
when that pop-up reaches nobody, the passes after alert again and type nothing, and the request goes once one is reached;
once a restart landed, a second request is refused naming its version, until the installed version or the session's `settings.json` changes, and the refusal names `cos restart-me --force`, which asks anyway;
`--fresh` asks then too, a plain request after it is refused and leaves it pending, and `--force` with a note replaces it;
a request `cos restart-me --force` writes while a pass sends the old one's note is kept for the next pass;
a session whose registry and transcript live in its own config dir, which the pass's environment does not name, is restarted, gets its note, and its next request is refused by the receipt;
a newer prompt in that transcript drops its request;
3 failed tries drop the request and pop up the human once;
a request older than 30 minutes is dropped and its task's chief told, and when nobody is reached it stays for the next pass;
a gone registry, or a registry naming another conversation, drops the request and types nothing;
`--dry-run` and `--name` for another worker type and write nothing, and `--name` with the worker's rex-agents name, not its registry's, restarts it;
and requests are answered even when `rex-agents status` fails.
A pass killed while it reopens a chief,
by an exception no cos code catches at a named step,
then passes a minute apart (a fresh start, a plain request and a stale chief): killed once `/exit` was entered,
the next pass types the line once,
into the pane the record names even when `chief.json` names another,
and the chief is back on the conversation the line names with its handoff,
note or restart line as first prompt;
killed at each step of the reopen (each key, wait, shell read, write, removal and pop-up),
and at each step of the pass after one killed once `/exit` was entered,
the chief is back with no pop-up or the human was popped up with the prompt,
once,
or twice when the kill fell between a pop-up and the record's removal,
the line was sent at most once and the record is gone,
with a pane that shows its shell,
one that shows it two sleeps after the `/exit`,
one that shows none and one where the line brings no chief back;
a pass that was not killed leaves no record, nor does one whose `/exit` was refused before any key, killed at any step;
a pane with another program in front, one Rex cannot read, one with another Claude Code in it, and a record over 5 minutes old each get no key and one pop-up with the line, while a younger record gets the line typed, and a shell that shows only after the 5 minutes gets none;
a line Rex fails to type gets no Enter, and one pop-up;
a chief running again in another pane has the record removed with no key and no pop-up, also when its registry entry comes seconds after its `chief.json` one;
a line a killed pass already typed is not typed again: the next pass waits for the chief it starts, and one that does not come up gets one pop-up with the line;
a chief still exiting gets no key and no second `/exit`, and the next pass brings it back;
while another pass holds `chief.reopen.lock` nothing is typed and the record stays, and a second pass that starts as the first types the line types nothing;
a record cut in half, or holding `[]` or an object with the line alone, gets no key and one pop-up with its bytes and the line that resumes `chief.json`'s conversation in its directory and account;
a pass killed between a pop-up and the record's removal sends the same pop-up again, and no pass types the line once its shell shows;
with the disk full, a first record that cannot be written gets no key, not even the `/exit`'s text, and the human one pop-up with the line;
a line whose mark cannot be written is not typed, in that pass or in the next once there is space, and the human gets it;
a pop-up whose mark cannot be written leaves no record, so a kill right after it leaves nothing for a later pass to type;
a chief still exiting after 5 minutes, gone from the registry, gives one pop-up with the line to run once its shell shows;
a pop-up that reaches nobody keeps the record, and the next pass sends it again.
