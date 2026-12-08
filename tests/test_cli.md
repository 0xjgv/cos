`tests/test_cli.py`: the dispatcher,
`cos help` (the index by stage with every dispatched command and its tags,
no line over 80 columns and each row holding its command,
tags and every word of its summary in order,
`cos help <command>` with its usage and at least two hints,
a script's usage line matching the script's own,
`cos help env`),
`cos <command> -h` and `--help` alone printing `cos help <command>` for every command `cos help` lists but `ledger` and running no script or handler (`cos tell --help` sends nothing, and a list or a tuple of arguments alike),
while `cos tell x --help`,
`cos ledger -h` and `cos ledger --help` reach the command unchanged,
an unknown command (`bogus` and the removed `distill`, `improve`, `cost` and `retro`) exiting 2 with the index,
`cos` and `ledger` as the installed commands,
`cos ledger` running ledger's `main`,
`cos board` running `board.py`,
`cos pr` from one GraphQL call and no Restate read (a lead, a number, a PR URL, a PR URL in capitals or with no scheme, `GitHub.com/` and a trailing `/` too, and a PR URL with no ledger),
as the installed `cos` runs it (`cos.bin.change` and its siblings, with an unrelated top-level `keys` module loaded),
a compare key,
though its branch spells a PR's URL,
read as no PR,
a target read whole,
`https://` put before one with no scheme that starts with `github.com/`,
so a URL the parser refuses names no PR (`/pull/2/../2838`, with a scheme in capitals or none, a compare URL with no fragment, with a scheme or none, `http://`, `ftp://`, another host, `www.github.com`) nor does a PR URL inside other text,
for `cos pr`,
`cos unwatch` and `cos ack`,
with nothing read,
a URL finding the task that recorded it as given,
else the one task with its key (none when two hold it),
and a node with a head but no lifecycle refused as a failed read,
with no traceback,
`cos prompt`,
`cos profile` opening the poteto lead here with `COS_ROLE=profile` and `COS_PROFILE=lead`: on Claude with `bypassPermissions`,
Claude Code's own memory off and edits denied under the state root's `memory/` and `profiles/*/memory/`,
making no memory folder,
terms under `## Poteto lead` with none of the lead-only terms,
the plugin's path filled in and its skill and Claude Code adapter inlined,
and `--harness` picking the model and effort;
`cos profile --harness codex:…` opening Codex with the lead's Codex terms, the plugin's path filled in and its skill and Codex adapter inlined;
a name,
a missing or empty `--harness` or another argument a usage error,
and an unknown harness refused,
`cos doctor` (a gh account whose `state` in a stub `gh auth status --json hosts` is not `success` a problem naming its host, though the same login succeeds on another host, while the others still list;
the lead resolving on its default harness a plain line, on another harness kind an `unavailable here` line (`lead on codex: …`), and failing on its default harness a problem naming the refused `cos start`, as a fake machine with no pstack plugin in its lead config has it;
a resolved lead's `skills_on` name with no `SKILL.md` in the lead config's `skills/` a plain line, a symlinked skill there counting as present;
`rex-agents` missing from PATH, or a `launch --help` without `--settings` or `--append-system-prompt-file`, a problem each;
a Claude Code config whose `settings.json` lacks `cos claim-hook` on an event a problem naming the events, a config with none at all naming the push, one that lacks only `Stop` a plain line and a problem under a `block` stop gate, and one that does not exist no line;
each account a lead can run on (`COS_LEAD_CONFIG` and each `~/.claude-<name>` holding `.claude.json`, not one without it, nor a copy such as `~/.claude-work.bak`) a problem each when not logged in (no `oauthAccount`),
or without the `reason-network` MCP server,
or without `pstack@cursor-plugins` in its `plugins/installed_plugins.json`,
which the poteto lead needs,
with its claim hooks checked too,
and a line each once it has them;
whether `cos serve` runs `cos restart-stale --auto`,
`cos watchdog --auto` and `cos promises --auto`,
and why (on by default, off from `machine.json`'s `auto_watchdog` or `auto_promises`, off from `COS_AUTO_RESTART=0` in the installed `com.0xjgv.cos` job, this shell's `COS_AUTO_WATCHDOG=1` ignored),
never a problem;
this role's launchd jobs loaded as LaunchAgents or as LaunchDaemons,
`com.0xjgv.cos` and `com.0xjgv.cos-doctor` everywhere and `com.0xjgv.restate-server` on the orchestrator (the machine whose own person `machine.json` names as orchestrator),
a still-loaded retired job (distill, cos-durable, cos-teammates, heartbeat) a problem naming `install-launchd --refresh` or,
for a LaunchDaemon,
its `sudo launchctl bootout`;
a loaded LaunchDaemon that differs from the job `cos install-launchd` staged in `<state root>/boot/` a problem naming the admin's commands, one that only lacks a variable staged empty none;
on the orchestrator alone `restate-server` on PATH,
the Restate admin API answering,
each registered endpoint answering its `/health` (a down one, or no deployment serving `PR`, a problem line),
each `paused` or `backing-off` invocation from a stub admin `/query` a problem line naming its `restate inv resume` and `kill` commands,
more interactive `claude` or `codex` processes in a terminal (from a stub `ps`) than `reason-network who --json` lists on this machine (the `is_me` entry's, else the top-level one) a problem line with each kind's counts,
equal counts none,
`-p`,
`--print`,
`claude mcp`,
`codex exec`,
`codex app-server` and a process with no terminal not counted and no `who` read with none left,
a failed `who` its own line,
a `machine.json` with no orchestrator or none at all and no `reason-network listen --as cos-actions` process each a problem line,
on another machine an orchestrator ingress (`COS_RESTATE_INGRESS`) not answering `/restate/health` a problem line,
popped up once by `--alert`,
and none on the orchestrator,
the build the stub ingress's `/restate/call/Cos/version` returns compared by commit with this cos's (the same commit no line on either machine;
another commit a problem line and a pop-up, on another machine naming both builds and on the orchestrator naming `cos install-launchd --refresh`;
a 404 on the orchestrator an endpoint older than the version probe;
a reply that is not an object, or an ingress that does not answer, no line),
`ledger` on PATH the one installed beside `cos`),
`cos doctor --alert` (on the orchestrator the same Restate problems but a backing-off invocation,
none on another machine with the admin API down,
and the sessions missing from Reason and those two machine problems popped up once and again after they clear,
one line each and exit 1,
one `reason-network send --notify` per problem to `machine.json`'s notify person's `cos-actions` session (no `who` read),
else to `who`'s: a problem that persists not sent again,
one that cleared and came back sent again,
a failed send or `who` sent again next run;
two runs at once (a stub send that sleeps) popping a problem up once;
`cos serve` loops whose `.sweeps/<name>` stamps are older than the deadline each holds by the uptime clock it holds,
one problem line naming each late loop with its mtime and deadline,
the log and both restart commands,
popped up once,
not again when a third loop goes late,
and printed by plain `cos doctor` too;
a fresh stamp, one late by its mtime but not by the uptime (the machine asleep), one holding one number, three, or a deadline that is not one, or none, no problem;
a stamp whose uptime is past the clock's (a boot since), `_sweep_problems` in process with `serve.uptime` patched, late only once the clock is past its deadline;
on the orchestrator,
from the real ledger's open tasks and the PR objects in the admin stub's `state` rows,
today's lag replayed: open tasks' PRs last read 22 and 12 minutes ago,
the Poller's reads 330 s apart,
one `poller-lag` problem naming the count,
the bound,
the stalest PR and its age and the load on the cores,
filed once for the cos ledger and printed by plain `cos doctor` too,
while a read 5 minutes ago,
a PR never read and another machine are none;
with no cos ledger yet, `--alert` prints the lag, writes one stderr line naming the flag's failure and no record, so the run after the cos ledger appears files the item once, with no pop-up;
in process with the load patched, a load at or over the cores says the machine is overloaded, and one under it says the Poller is not reading;
A #212-like PR flagged `conflict` for 33 minutes with no push since and a `cos verify` record of 1587 s at its head is within its bound (2 × 330 s + 1587 s), so no problem, and neither is one pushed 10 minutes ago, and one past it whose last read is 12 minutes old is only the Poller's lag;
past the bound it is one `stuck:<hash of the PR and head>` problem naming the flags, the age, the bound and how it is made, the lead's pane (gone from Rex) and what to do, filed once in its task's ledger and printed by plain `cos doctor` too;
once the task's lead is cleared (the chief's own), it names no pane and tells the chief what to do on the PR, not to revive a lead;
a PR past its bound is no problem while its lead's `cos teammate ask` (held by the test) is under an hour old, and is filed once it is older, while the PR of the task named like that lead (task `ana`, the chief's own, beside task `login`, led by `ana`) is filed at once;
the lag's item answered, a run with Restate's admin down only a `restate admin` problem, `poller-lag` kept in `.doctor-alerted.json`, so the lag still standing once the admin answers files no second item;
two open PRs of one GitHub owner (one of them in two tasks) reading CI blocked for billing are one `ci-blocked:<owner>` problem naming the count and the first PR, popped up once over two runs, no chief's item, printed by plain `cos doctor` too, and cleared once the PRs read green;
an item filed under the state root `LEDGER_DIR` names, the one its ledgers were read from, even with `COS_STATE` elsewhere;
an unwritable state root (`chmod 555`) printing the problem and popping it up, with one `no lock` line first on stderr and no traceback;
only `.doctor-alerted.json` and its lock written, no `gh`, `launchctl`, `rex-agents` or `codex` call),
`cos durable` (usage refused, `status` with the deployment and object counts, no deployment or no server exit 1, `register`, `ui` opening the admin URL with `webbrowser.open` stubbed and opening nothing when the admin API is down),
`cos install-launchd` against a stub `launchctl` and a temp `/Library/LaunchDaemons` (the orchestrator's restate-server,
`cos serve` and doctor jobs,
every other machine's `cos serve --host-only` and doctor jobs,
the doctor job `cos doctor --alert` every 900 s (StartInterval, no KeepAlive or RunAtLoad) with PATH,
REX_SERVER and COS_RESTATE_INGRESS and its own log,
`machine.json` missing included,
`com.0xjgv.cos` with PATH,
REX_SERVER and COS_RESTATE_INGRESS,
restate-server's binary,
ports and state dir;
restate-server missing from PATH failing only its job;
a loaded job with the same file not reloaded, an unloaded one reloaded, and `--refresh` restarting `com.0xjgv.cos` with `launchctl kickstart -k`;
a disabled job skipped and a failed bootstrap not stopping the next;
a laptop's `--refresh` removing the retired distill,
heartbeat,
teammate host and durable jobs and one this cos never shipped,
keeping restate-server and another program's,
rewriting its old doctor job in place,
and installing `com.0xjgv.cos` with PATH,
REX_SERVER and COS_RESTATE_INGRESS from the retired jobs (the distill job's PATH never winning, a durable job without REX_SERVER getting the teammate host's);
another cos's refresh calling no `launchctl`;
with no gui domain the role's jobs staged in `<state root>/boot/` as daemons running as this user with its HOME,
USER and LOGNAME (and the shell's SSH_AUTH_SOCK for `com.0xjgv.cos` alone, beside its COS_RESTATE_INGRESS),
the restate-server daemon's state dir kept,
a staged retired job removed,
nothing written to `/Library/LaunchDaemons` and no launchctl call but `print`,
and the admin's commands printed in order (bootout and rm of each loaded retired daemon, then bootout of a loaded changed one, install and bootstrap);
a `--refresh` with an unchanged `com.0xjgv.cos` daemon SIGTERMing the pid `launchctl print` names and an unchanged doctor daemon left alone, a gui domain there since writing no LaunchAgent, and a changed one printing the commands instead;
a plain install from a shell with no SSH_AUTH_SOCK keeping the installed daemon's and reporting it unchanged, with no admin commands;
this install's retired commands and heartbeat loops stopped, `--once`, `--owned`, other installs' and checkouts' kept),
`cos watch` against a stub ingress (`PR.get`,
then `PR.subscribe` with the session's conversation,
Reason address,
cwd as its worktree,
`person` (its address's first part),
`pane` (`REX_BLOCK`) and real `cwd`,
keyed `watch:<url>:<conv>:<take>:<id>` with a fresh id per run,
then `PR.get`: this session first,
another session first naming it,
`--take`;
a session that declined refused with exit 1;
a failed call exit 1 with the reason;
refusals with no conversation or Reason session sending nothing) and `cos unwatch` (`PR.decline` of this session keyed `decline:<url>:<conv>:<id>`,
of everyone keyed `decline:<url>:*:<id>` outside a session,
after each subscriber still on the PR's branch (read with one `gh` call) by conversation,
already declined,
nobody active,
a failed call or `gh` read exit 1 with nothing declined),
`cos ack` (`PR.ack` with the session's conversation, the reason as every word after the URL and `ask`, keyed `ack:<url>:<conv>:<id>` with a fresh id per run;
its line for an ack, and for `--ask` before or after the reason with the pop-up sent or failed, a `/files` URL sent as the PR's;
exit 1 with nothing on stdout when nothing was acked (its line naming the usual cause, a newer state of the PR that replaced the wake), on HTTP 500, and with no conversation id, then sending nothing;
usage refused with no reason, a blank one, `--ask` and a URL alone, or an issue URL),
`cos update` running the bundled installer with `COS_VERSION`,
every `cos/bin/*.py` parsing as Python 3.9 (the system `python3` runs them).
`cos durable status` printing one `stale <rule>: <count>` line per upgrade rule, each 0 when the stub admin `/query` holds no state rows.
`cos install-launchd --refresh` on the orchestrator against a stub admin `/query`: waiting while an invocation is running,
suspended or backing-off and `launchctl kickstart -k` only after the read that finds none,
with `Waited <n> s` on stdout and a paused invocation named on stderr and not waited for;
at the cap (`COS_DELIVER_S=1`, so 2 s) the invocation still in flight named and the restart made;
an admin API that does not answer restarting with no drain after the cap;
and on another machine no read at all.
One commit that two clones abbreviate to different lengths read as the same build, and a clean and a dirty build of it, or a stamped and an unstamped one, as different.
`cos watch` from an agy session subscribes `antigravity:<id>` with the address Reason gives it when told its agent and conversation.
`LandOptInTests`,
`cos machine --write --land` on a temp state root,
from the human's terminal (the fixture `ps`, no agent marker),
`git` stubbed for `ls-remote` alone: each GitHub remote form of `0xjgv/cos` (`git@github.com:`, `ssh://git@github.com[:22]/`, `https://github.com[:443]/`, with and without `.git`, `https://` with and without a trailing `/`, owner and repo in any case) enrolls it with `main`,
the stub's HEAD branch,
as `default` and the other keys kept,
and `cos machine` prints the entry.
Refused with exit 1,
`machine.json` unchanged and no `ls-remote` run: `LEDGER_AS` or `CLAUDECODE` set,
an agent CLI above it,
no terminal,
a key other than `0xjgv/cos` (`o/r` with its own remote too),
a remote on another host (`github.com.example`, `github.com.evil` with and without `:443`, `gitlab.com`, `github.com:443@evil.example`),
another repo or path (`cos2`, `cos/x`, `other`, `cos//`),
another scheme,
port or user (`file://`, `http://`, `:2222`, `:8443`, `https://` on `:22`, `ssh://` on `:443`, `user@` on each form) or a trailing `/` on `ssh://` or `git@github.com:`,
and a ledger outside the state root,
missing,
nested in another ledger,
a link from the state root to a folder outside it,
or a file;
a remote whose HEAD `ls-remote` cannot read is refused with git's last line.
Every other write (`--notify`, `--stop-gate`, a bare `--write` with Reason down) keeps `land_repos` as the file holds it, valid, malformed (a string, another key, an extra field) or null, while `cos machine` prints only a valid one, and a file with none gets none.
A write while every open of `machine.json` after the first fails (in process, `open` patched) keeps `land_repos`.
A write over a `machine.json` it cannot read (a directory, or mode 000 when not root), `--notify`, `--land` or `--land --off`, exits 1 with one line naming the file and the cause, leaves the file as it was and starts no temp file, while `cos machine` still prints the probe;
a file that is no JSON object is written over.
A write reads `machine.json` as UTF-8 in any locale: under `LC_ALL=C` with Python's UTF-8 mode and locale coercion off,
a file holding a non-ASCII notify person keeps it and `land_repos`,
and one that is no UTF-8 (Latin-1) is refused in either locale with the decoder's error,
the file as it was and no temp file.
`--land 0xjgv/cos --off` is refused while the test holds `<state root>/land/0xjgv-cos/land.lock`, from an agent and for another key, then removes `land_repos` and keeps the rest.
Bad `--land` usage exits 2 with `cos help machine`'s usage, and `land.py --bogus` with `cos help land`'s.
