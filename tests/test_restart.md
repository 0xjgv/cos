`tests/test_restart.py`: `cos restart-stale` (`cos/bin/restart.py`) with Rex, rex-agents, the Claude Code session registry, Reason, the ledgers and the clock faked by a model of one Claude Code pane, so nothing real runs.
The verdict: a session on the installed version is current, busy, shell and waiting wait and say why, an unknown status waits, idle with no time recorded waits, idle restarts only after 120 s, a chief is told and never restarted, and no installed version restarts nothing.
The prompt line is read between the screen's last two rules, and none shows while a permission or Remote Control dialog is open.
A dim suggestion on the prompt (a real 2.1.332 VT capture) reads as an empty prompt and a truecolor rule is not dim; cursor-forward is spaces, and private-mode and OSC sequences are dropped.
A lead's registry under `COS_LEAD_CONFIG` is found.
Typing: a dim suggestion is typed over;
`/restart` is typed after one idle check and entered after a second;
a busy session gets no key;
a permission dialog or a turn starting between the checks gets no Enter and no other key, and the dialog stays unanswered;
a prompt holding other text is not typed into;
its own text left by an earlier stop is entered, not typed again;
vim normal mode gets no key;
an unreadable VT capture gets no key.
Restart: Remote Control is disconnected through its dialog (up to "Disconnect this session", Enter) before `/restart`, and the session lands on the installed version;
a Remote Control dialog without that choice, or with no cursor row, is closed with Esc and nothing restarts;
a Remote Control dialog that never shows (a turn started instead), or that a permission prompt replaces during navigation, gets no Esc;
a restart that never shows the installed version fails naming it, and so does one whose registry says the new version while lsof still shows the old binary.
The pass: `--auto` restarts an idle stale worker once, its try on disk before the first key;
a busy worker waits, then restarts once idle 120 s;
a failing restart gets at most 3 tries per version;
a pass that typed no key uses no try;
a session now current leaves the record on the next pass;
`--dry-run` types nothing and writes no record;
`--name` limits the pass to one worker;
bad usage (`--name` with no worker, `--auto` with another flag) is refused and types nothing;
a pane not running Claude Code is skipped;
a chief from `chief.json` running a stale version is told once per version, at the conversation its registry names, and typed nothing.
