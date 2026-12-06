`tests/test_restart.py`: `cos restart-stale` (`cos/bin/restart.py`) with Rex, rex-agents, the Claude Code session registry, Reason, the ledgers, the task a worker leads, its chief, the human's pop-up and the clock faked by a model of one Claude Code pane, so nothing real runs;
its transcript gains a `<command-name>` user line for each local command, as Claude Code 2.1.334 writes one.
The verdict: a session on the installed version is current,
busy,
shell and waiting wait and say why,
an unknown status waits,
idle with no time recorded waits,
idle restarts only after 120 s,
a chief does the same,
no installed version restarts nothing,
and only a newer installed version restarts: an older one (a flip back),
the same one or the same unnumbered one is current,
and an unnumbered one that differs restarts.
The prompt line is read between the screen's last two rules, and none shows while a permission dialog is open, or while a numbered menu shows below it, its cursor row drawn or not.
A dim suggestion on the prompt (a real 2.1.332 VT capture) reads as an empty prompt and a truecolor rule is not dim; cursor-forward is spaces, and private-mode and OSC sequences are dropped.
A process is alive by its pid and the start `cos chief` records (`identities.lstart`), not once it exited, and never for an empty start, which a chief that could not read `ps` at launch records.
A lead's registry under `COS_LEAD_CONFIG` is found, and so are a `~/.claude-<name>` lead's (holding `.claude.json`) registry and transcript when no variable names that dir.
A session registered under another account (`~/.claude-work` holding `.claude.json`) is found with no `CLAUDE_CONFIG_DIR` or `COS_LEAD_CONFIG`, and its transcript is that account's copy, not the older one `cos failover` left in `~/.claude`.
Typing: a dim suggestion is typed over;
`/restart` is typed after one idle check and entered after a second;
a busy session gets no key;
a permission dialog or a turn starting between the checks gets no Enter and no other key, and the dialog stays unanswered;
a usage menu that opens below the prompt holding `/exit`, its cursor on `Add funds`, gets no Enter, and the reason given says no prompt shows as the last control on its screen;
a prompt holding other text is not typed into;
its own text left by an earlier stop is entered, not typed again;
vim normal mode gets no key, and so does a vim prompt without Claude Code's `-- INSERT --` label (2.1.332 draws none in normal mode, where typed letters are commands), while a prompt without vim needs no label;
the label is read below the prompt only, so `-- INSERT --` quoted in the transcript is not the mode, and a `-- NORMAL --` label gets no key even when the settings do not say vim;
an unreadable VT capture gets no key;
a piece of its own text left in the prompt after a failed check is erased with Backspace, also once a short turn that started between the checks ends, and text that is not its own is never erased.
Restart: `/restart` is typed once and lands on the installed version;
once the process runs the installed binary, a refusal its redrawn screen shows is no reply, and only the registry counts;
a build that answers `Unknown command: /restart` keeps its prompt empty and fails with no retry to make;
a session launched with `--append-system-prompt-file`, which answers "Can't switch to the new version from inside this session", fails with no retry to make;
a restart that never shows the installed version fails naming it, and so does one whose registry says the new version while lsof still shows the old binary.
The pass: `--auto` restarts an idle stale worker once, its try on disk before the first key;
a busy worker waits, then restarts once idle 120 s;
a failing restart gets at most 3 tries per version;
under an installed version flipping between 2.1.334 and 2.1.335 each pass, a failing restart gets 3 tries per version, any two of them 600 s apart, and one alert per version;
a session without `/restart` is reported and never tried again on that version;
a pass that typed no key uses no try;
an installed version flipping back and forth between two restarts a session once;
`--dry-run` types nothing and writes no record;
`--name` limits the pass to one worker;
bad usage (`--name` with no worker, `--auto` with another flag) is refused and types nothing;
a pane not running Claude Code is skipped.
The chief (the pane's session, named by `chief.json` with its recorded flags): a stale chief gets `/exit`,
then its pane's shell gets `cd <cwd> && env CLAUDE_CONFIG_DIR=<dir> COS_CHIEF_PROMPT='cos: restarted onto <version>.' LEDGER_DIR=<ledger> cos chief --model opus --resume <id>` and Enter,
and it is back on the installed version with the same conversation under a new pid,
with no Reason line,
alert or pop-up,
and nothing typed on the next pass;
a chief on the default account gets `env -u CLAUDE_CONFIG_DIR` instead;
a second reopen, from the flags `cos chief` recorded off the first one's line, types neither the first one's note nor a second `--resume`;
`--` and what follows it are not passed again;
a chief with Remote Control connected is reopened and never gets `/remote-control`;
a chief back on its conversation on another version than the installed one (a flip while it started) counts as restarted, its output naming both, with no pop-up;
a Claude Code on another conversation in its pane is not it coming back: the human gets the by-hand pop-up;
a chief waiting on the human (`AskUserQuestion`) or with a draft in its prompt gets no key;
a chief a `/resume` switched to another conversation once the pass found it gets no key, and one switched between its `/exit` and the Enter gets no Enter;
a chief whose registry read fails before a key gets none, though the next read finds it idle on another conversation, before its `/exit` and between its `/exit` and the Enter alike;
a suspended chief with another Claude Code in front of it in its pane gets no key, though its registry says idle and a prompt shows;
a chief whose pane shows no shell after `/exit` gets nothing typed, and the human one pop-up naming it, both versions and the exact line to run;
a chief whose status stays shell 3600 s waits and alerts nobody, since the hung-shell notice is a worker's;
a chief another pass is reopening (its ledger's `chief.reopen.lock` held, as `cos failover` holds it) gets no key and no pop-up, and is reopened on the next pass;
a chief in no Rex pane is left alone.
The alert: a stale worker cos cannot restart is reported in one line that names it, its conversation, both versions, its ledger and why, to the chief of the task it leads, once per kind, and again on a new installed version;
a long shell is told once per installed version across 2.1.334 and 2.1.335 flipping back and forth;
a long shell names the oldest command its Claude Code runs in Claude Code's Bash wrapper (`... && eval '<command>' < /dev/null ...`, its quotes unescaped), cut to 120 characters, with its age from `ps`, past an older MCP server and another session's shell;
a lead with Remote Control attached by hand gets no key and its chief one line naming `/remote-control in its pane`, again on a new installed version;
a lead whose folder (its registry's `cwd`) is gone gets no key and its chief one line saying it is orphaned and to close it with `cos close`, and once the folder is there it restarts;
a lead with Remote Control whose folder is gone is told it is orphaned, not to disconnect;
with no task, or no chief reached, the human gets one pop-up;
a status shell held 3600 s alerts, and a shorter one sends nothing;
3 failed tries alert once with the last failure's why, and a session without `/restart` alerts once;
a session whose launch flags `/restart` cannot carry over alerts once and gets one `/restart`;
when nobody is reached, nothing is recorded and the next pass tries again;
when a ledger board cannot be read, the human gets one pop-up, since no chief can be found without it;
a worker a pass misses (a failed pane read) keeps its record and is not alerted again when it is back, and its record goes once it is unseen 86400 s;
a session current after a flip back keeps its record, so the flip forward alerts nothing again;
a session current for over 86400 s, seen each pass, keeps its record through one missed pass;
`--dry-run` sends nothing, and a `--name` pass alerts.
