`tests/test_revive_auto.py`: `cos revive --auto` (`cos/bin/revive.py`) with Rex, rex-agents, Reason, the ledger, the process table, the lead's PR read (`effects.lead_pr`), the boot time and the clock patched, so nothing real runs.
A lead that died uncleanly is resumed once seen dead 3 minutes, not before;
one with a clean end recorded is never resumed until its next start removes the record;
a lead with an open PR is resumed in an active, review or blocked task, and never in a done, dropped or todo one;
a lead whose PR is merged, closed or unread is not resumed and spends no try, so its first resume once the PR reads open comes then and the next a minute later;
a lead live elsewhere on Reason, or with Reason unread, is not resumed, nor one whose process runs;
a lead that dies on every resume gets 3 resumes, 1 then 5 minutes apart, then one pop-up 15 minutes after the third, then nothing for two hours, until it is seen live and dies again, when it starts over;
a hand-run `cos revive` (`forget`) lifts the stop;
an unreadable pane, Reason or process table keeps the backoff and the stop;
a ledger that raises is one line, and the tries other ledgers made in that pass are kept;
every death waits the grace period, a later one after a resume too;
an untracked session is never resumed, and a dead one costs no Reason or `ps` read, while one cos stopped resuming is still looked at: seen live elsewhere on Reason, it starts over;
a PR that merges after the third resume stops nothing and pops up nobody;
a failed pop-up keeps the stop past the hour and is sent again each pass until it goes;
a try is on disk before its resume runs;
a lead whose task and rex-agents record name different conversations, or whose recorded one is malformed, is skipped and the ledger's next lead still resumes;
a task dropped during a pass, or whose lead the chief cleared or changed during it, or whose owner changed with the lead kept, is not resumed (a fresh read when the resume is due);
a pending pop-up is not sent once the lead's PR merged;
a stub `rex-agents status --all` slower than `effects.SUPERVISOR_S` leaves every pass blind (exit 1, nothing resumed) with `cos: rex-agents status --all timed out after <n> s` above the pass's own failure line, and one within it lets the pass resume the lead;
a lead that last wrote its transcript before the machine booted is resumed at the first pass, with no grace period, told the machine restarted, that what it had running died, and to check its worktree, `cos pr` and `ledger show`;
back since the boot, its next death waits the grace period with the usual text;
a hand-run `cos revive` gives a lead that last wrote before the boot that text, and one that wrote since the usual one;
a `revives.json` record from before the boot, stopped and popped after three tries, holds back nothing, and the boot's resume is its only try;
a record seen dead before the boot does not skip the grace period of a death after it;
`Held`: a lead whose task holds `held_until` 30 minutes on and `account=/cfg-src`,
with a clean end recorded,
is not resumed before then and is resumed at the reset with the held text on `/cfg-src`,
and its hold cleared while it still has that lead,
owner,
account and reset (`ledger set a --as revive --if lead=a --if owner=<chief> --if account=/cfg-src --if held_until=<reset> held_until=`),
against a fake `ledger set` that applies each `--if`;
one held on `account=default` resumes with an empty config;
one seen live has its hold cleared and is not resumed;
one whose conversation runs here outside its pane at the reset, with Reason offline, is not resumed and has its hold cleared;
one whose process ps cannot read at the reset waits, its hold kept;
one whose hold a fresh read finds extended, on another account, since its pass read it is neither resumed nor cleared;
one held again while its resume runs keeps the later hold, its clear refused;
and one given to another lead, owner and account while its resume runs, held by failover at the same reset, keeps that hold, its clear refused.
`Lost`, with `tracked()` run for real: a lead killed before Claude Code wrote its transcript, whose rex-agents record names its conversation and launched (`launched_at`) after this `--auto` first ran, is relaunched (`recover`, patched), not resumed, once seen dead 3 minutes, not before;
it stays down when its transcript is under its task's `account`,
a config cos does not search,
when it launched before the marker or its record has no launch time,
when its PR merged,
it exited cleanly,
it runs elsewhere on Reason or its process runs,
or when its transcript predates the marker,
and a transcript written since sends it down the resume path;
a lead that dies on every relaunch, each a new conversation, gets 3 relaunches in an hour, then one pop-up naming `cos start --recover`, until it is seen live and dies again, when it starts over after the grace period;
`recover` against a stub `cos-start` closes the lead's husk first,
then runs `cos-start --recover <lead>` with `LEDGER_DIR`,
as the task's owner,
without `LEDGER_AS` and with `COS_INVOKED_AS=cos start`,
and says `relaunched`,
or on a failure the failed step's line (not its command or rerun line),
and with a husk it cannot close says why and runs nothing;
`running` matches the id as a whole argument, not inside a path, and is unknown when `ps` fails;
`tracked()` on its own: when a Claude transcript written since `revive-all-leads-since`, which a first pass with nothing dead makes (an older `--auto`'s `revive-since`, from before the transcript, counts for nothing), under a config with the SessionEnd hook, was last written, else none, never Codex;
`effects.live_workers` against a stub `rex-agents` says why it read nothing: its exit status and one-line stderr, no worker list (what it printed), or the time it waited, and reads a list with nothing on stderr;
`booted()` is the boot time the OS reports (`sysctl kern.boottime`, or now less `/proc/uptime`) within 2 s, and none when it cannot be read;
`popup` notifies this machine's person and reports a failed send.
The chief pass runs with `chief.json`, the transcript and the clean-exit mark on disk, and `restart.alive`, the ledger inbox and `rex new` patched.
A Claude Code chief whose recorded process is dead,
with no clean-exit mark,
not live on Reason or in the process table,
and with an open item to `driver` from a lead filed in or after the second of its transcript's last write when first seen dead,
is reopened 3 minutes after it is first seen so,
by `rex new <ledger> --interactive --keep-open -c <cwd> --json -- env COS_CHIEF_REVIVE=1 zsh -c '<line>'`,
the line `cd <cwd> && env CLAUDE_CONFIG_DIR=<the config chief.json records> COS_CHIEF_PROMPT=<text> LEDGER_DIR=<ledger> cos chief <its flags> --resume <id>` (`env -u CLAUDE_CONFIG_DIR` for `~/.claude`),
a config `deliver.transcript_home` does not search included,
and its try is in `chief-revives.json`.
Each of these reopens nothing: no record,
a record with no `args` (a cos before 0.15.0),
a Codex or agy chief,
a search-term or null conversation,
a recorded process that runs,
a clean exit,
a live Reason session,
a process running its id,
an unread Reason or process table,
an unread inbox,
no transcript under its recorded config,
and mail that is answered,
to someone else,
from `driver`,
from `ideas` on no task (the suggestion box's) or from before the second of the transcript's last write.
Mail filed in the second the chief died counts, and keeps counting after a reopen writes to the transcript and dies before it answers; once the chief is seen live, its next death counts from that death's last write.
A chief that dies on every reopen gets 3 in an hour, then one pop-up naming the line, and an unread Reason or process table keeps that stop;
seen live by its recorded process or on Reason, a stopped chief starts over and waits the grace period again;
and `auto_chief_revive: off` in `machine.json` reopens nothing.
A chief `chief.json` records on `/cfg-to` and holds (`held`) until 10 minutes on with the config its transcript is under stays down through lead mail until then, and at the reset reopens at once on that config with the held text, though it then exited cleanly and has no mail.
With `auto_chief_revive: off`, the same held chief stays down 10 minutes past its reset.
`Boot`: the chief and three leads (active, in review with an open PR, and blocked) last wrote before the machine booted, with no lead mail, after passes that saw the chief live or dead (`restart`).
Seen live before the boot: passes that cannot read Rex, then Reason, then the process table resume nothing, reopen nothing, pop up nobody and record no try;
the first pass that reads them all resumes the three leads at once, each told the machine restarted, with one try made then, and the chief 3 minutes later, told so and to run `ledger board` and `ledger inbox`, with one try made then.
A chief Rex resumed in that wait (its id runs) is not reopened, nor once it dies after that without lead mail.
Seen dead before the boot, live then dead, or never seen, a chief stays down without lead mail, and comes back for it with the usual text.
A chief that died with the machine stays down while its ledger has no task active, in review or blocked, or cannot be read, then comes back once one is blocked.
The asker pass runs against `tests/test_side.py`'s stateful fake Rex, with `chief.json` and `asker.json` on disk and `restart.alive` and the asker's `ps` read patched; every other test sees the asker running.
A chief whose recorded process runs in a Rex pane Rex has,
with its asker down,
gets one asker pane on the second pass that sees it so: `rex split -b <the side pane> --split=below --ratio 50 --cwd <the chief's cwd> --label cos-asker:<ledger> ... -- env CLAUDE_CONFIG_DIR=<chief.json's config> COS_STATE=<its state root> LEDGER_DIR=<ledger> cos asker`,
its try in `asker-revives.json`;
while that pane runs and the asker has not recorded itself, the next pass reuses it and opens no second one;
a Codex chief, with no config and no side pane, gets it on the chief's right, a third of the tab, with `env -u CLAUDE_CONFIG_DIR`.
An `asker.json` that records a `config` wins over `chief.json`'s: a Codex chief's asker that ran on `/cfg-work` reopens there, and one that ran on the default account (`config: null`) reopens with `env -u CLAUDE_CONFIG_DIR` though `chief.json` records `/cfg`.
An asker whose recorded `/cfg-a` `failover.json` holds capped, beside a `/cfg-b` cap whose reset passed, opens on `/cfg-b`; one recorded on the default account, capped there, opens on `/cfg-a`, the next account; with every account capped it opens on the one it recorded.
With two live chief processes, the first outside Rex or in a pane Rex no longer has, the asker opens beside the second's pane; so it does when Rex answers JSON `null` for the first one's block.
Nothing opens, and no pop-up, for a running asker (with no Rex call at all), a dead chief, a chief outside Rex, a chief pane Rex no longer has, or a `ps` that cannot read the asker.
An asker closed after every reopen gets 3 in an hour, then one pop-up naming the `cd <cwd> && env CLAUDE_CONFIG_DIR=... COS_STATE=... LEDGER_DIR=... cos asker` line, then nothing for two hours; seen running, it starts over.
A stop from before the machine booted is lifted: the asker, first seen down since the boot, waits the grace again, then reopens.
With `auto_chief_revive: off` in `machine.json`, a live chief's asker that is down still gets one pane on the second pass.
