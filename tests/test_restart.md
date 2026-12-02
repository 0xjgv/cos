`tests/test_restart.py`: `cos restart-stale` (`cos/bin/restart.py`) with Rex, rex-agents, the Claude Code session registry, Reason, the ledgers, the task a worker leads, its chief, the human's pop-up and the clock faked by a model of one Claude Code pane, so nothing real runs;
its transcript gains a `<command-name>` user line for each local command, as Claude Code 2.1.334 writes one.
The verdict: a session on the installed version is current, busy, shell and waiting wait and say why, an unknown status waits, idle with no time recorded waits, idle restarts only after 120 s, a chief is told and never restarted, and no installed version restarts nothing.
The prompt line is read between the screen's last two rules, and none shows while a permission or Remote Control dialog is open.
A dim suggestion on the prompt (a real 2.1.332 VT capture) reads as an empty prompt and a truecolor rule is not dim; cursor-forward is spaces, and private-mode and OSC sequences are dropped.
A process is alive by its pid and the start `cos chief` records (`identities.lstart`), not once it exited, and never for an empty start, which a chief that could not read `ps` at launch records.
A lead's registry under `COS_LEAD_CONFIG` is found, and so are a `~/.claude-<name>` lead's (holding `.claude.json`) registry and transcript when no variable names that dir.
A session registered under another account (`~/.claude-work` holding `.claude.json`) is found with no `CLAUDE_CONFIG_DIR` or `COS_LEAD_CONFIG`, and its transcript is that account's copy, not the older one `cos failover` left in `~/.claude`.
Typing: a dim suggestion is typed over;
`/restart` is typed after one idle check and entered after a second;
a busy session gets no key;
a permission dialog or a turn starting between the checks gets no Enter and no other key, and the dialog stays unanswered;
a prompt holding other text is not typed into;
its own text left by an earlier stop is entered, not typed again;
vim normal mode gets no key, and so does a vim prompt without Claude Code's `-- INSERT --` label (2.1.332 draws none in normal mode, where typed letters are commands), while a prompt without vim needs no label;
the label is read below the prompt only, so `-- INSERT --` quoted in the transcript is not the mode, and a `-- NORMAL --` label gets no key even when the settings do not say vim;
an unreadable VT capture gets no key;
a piece of its own text left in the prompt after a failed check is erased with Backspace, also once a short turn that started between the checks ends, and text that is not its own is never erased.
Restart: `/restart` is typed first, and only when Claude Code refuses it for Remote Control is Remote Control disconnected through its dialog (up to "Disconnect this session", Enter) and `/restart` typed again, landing on the installed version;
with Remote Control off, `/restart` is typed once;
the reply is read from the transcript, so a refusal wrapped in a narrow pane (inside a word too) is still read, and so is one that scrolls an identical old one off a full screen;
once the process runs the installed binary, a refusal its redrawn transcript shows is no reply, and only the registry counts;
a `/remote-control` an earlier pass left in the prompt is erased before `/restart`;
a build that answers `Unknown command: /restart` keeps Remote Control connected and its prompt empty;
a session launched with `--append-system-prompt-file`, which answers "Can't switch to the new version from inside this session" before any Remote Control check, keeps Remote Control connected and fails with no retry to make;
a Remote Control dialog without that choice, or with no cursor row, is closed with Esc and nothing restarts;
a Remote Control dialog that never shows (a turn started instead), or that a permission prompt replaces during navigation, gets no Esc;
a restart that never shows the installed version fails naming it, and so does one whose registry says the new version while lsof still shows the old binary.
The pass: `--auto` restarts an idle stale worker once, its try on disk before the first key;
a busy worker waits, then restarts once idle 120 s;
a failing restart gets at most 3 tries per version;
a session without `/restart` is reported and never tried again on that version;
a pass that typed no key uses no try;
a session now current leaves the record on the next pass;
`--dry-run` types nothing and writes no record;
`--name` limits the pass to one worker;
bad usage (`--name` with no worker, `--auto` with another flag) is refused and types nothing;
a pane not running Claude Code is skipped;
a chief from `chief.json` running a stale version is told once per version, at the conversation its registry names, and typed nothing.
The alert: a stale worker cos cannot restart is reported in one line that names it, its conversation, both versions, its ledger and why, to the chief of the task it leads, once per kind, and again on a new installed version;
with no task, or no chief reached, the human gets one pop-up;
a status shell held 3600 s alerts, and a shorter one sends nothing;
3 failed tries alert once with the last failure's why, and a session without `/restart` alerts once;
a session whose launch flags `/restart` cannot carry over alerts once, gets one `/restart` and never `/remote-control`;
when nobody is reached, nothing is recorded and the next pass tries again;
when a ledger board cannot be read, the human gets one pop-up, since no chief can be found without it;
a worker a pass misses (a failed pane read) keeps its record and is not alerted again when it is back, and its record goes once it is unseen 86400 s;
`--dry-run` sends nothing, and a `--name` pass alerts.
