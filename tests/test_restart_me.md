`tests/test_restart_me.py`: `cos restart-me` (`cos/bin/restart.py`'s `me`) and the `cos restart-stale` pass that acts on its requests.
Everything outside is faked as `tests/test_restart.py` fakes it, plus the process tree and `rex whoami`; its pane model's registry gains a larger `startedAt` on each `/restart`.
Asking: a request is written with its whole shape (conversation, pid, the registry's `startedAt`, pane, note, time, tries, why), a second replaces it, and a note is joined into one line;
outside an agent session, on Codex, on agy, outside a Rex pane, with no Claude Code process above it whose registry names its conversation, or with another program in the pane's foreground, it exits 2, says why (Codex and agy with what to do instead) and writes nothing;
so do two arguments, a flag and a note over 500 characters.
The pass: a request restarts an idle chief, which the stale pass only tells, then types `cos: restarted onto <version>; continue: <note>` into its prompt and enters it;
a chief with a request waiting is not told to restart by hand;
a request on the installed version restarts, and counts as restarted only once `startedAt` grows, never by version;
a busy session, or one idle under 5 s, waits and gets no key;
a prompt holding a human's draft is never typed into and uses no try;
the note goes over Reason when the prompt holds the human's text once the session is back, and untyped when the line is too long for the prompt's one row;
with no note, the line says only that it restarted;
a restart that landed after its pass stopped waiting gets its note on the next pass, with no second `/restart`;
a refusal the transcript gains once the restart landed is no reply;
3 failed tries drop the request and pop up the human once;
a request older than 30 minutes is dropped and its task's chief told, and when nobody is reached it stays for the next pass;
a gone registry, or a registry naming another conversation, drops the request and types nothing;
`--dry-run` and `--name` for another worker type and write nothing;
and requests are answered even when `rex-agents status` fails.
