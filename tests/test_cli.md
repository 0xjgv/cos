`tests/test_cli.py`: the dispatcher,
`cos help` (the index by stage with every dispatched command and its tags,
no line over 80 columns and each row holding its command,
tags and every word of its summary in order,
`cos help <command>` with its usage and at least two hints,
the launch fields in `cos help start`,
how to set a comparison,
which mistakes qualify as improvement opportunities and how `--all` summarizes proposals in `cos help report`,
a script's usage line matching the script's own,
`cos set`,
`cos rules` and `cos update` printing on bad input the usage line their help and the README's command table show,
`cos help env`,
and no topic or `cos help env` naming Restate,
its ingress or admin API,
the orchestrator,
`cos durable` or a handler of the objects that ran on it),
`cos <command> -h` and `--help` alone printing `cos help <command>` for every command `cos help` lists but `ledger` and running no script or handler (`cos tell --help` sends nothing, and a list or a tuple of arguments alike),
while `cos tell x --help`,
`cos ledger -h` and `cos ledger --help` reach the command unchanged,
an unknown command (`bogus` and the removed `distill`, `improve`, `cost`, `retro` and `durable`) exiting 2 with the index,
`cos` and `ledger` as the installed commands,
`cos ledger` running ledger's `main`,
`cos board` running `board.py`,
`cos wakes` running `wakes.py`,
its `cos help` usage the script's own (`usage: cos wakes`),
`cos pr` from one GraphQL call and the PR's row in `<state root>/wakes.db` (a lead, a number, a PR URL, a PR URL in capitals or with no scheme, `GitHub.com/` and a trailing `/` too, and a PR URL with no ledger),
the row's acks answering the comments they name at the head,
a `bots` rule for the PR's repo,
and none for another,
counting the account it names as a review bot,
and with a wakes.db that does not read (a directory, or a file that is no database) no ack applied and one stderr line naming the file and the cause,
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
its `brief` holding the chief's Brief,
Sharpen and Start bullets word for word (by digest),
none of them left in `cos.md`,
which points at it,
a bad name or flag refused with the full usage line,
`cos profile` opening the poteto lead here with `COS_ROLE=profile` and `COS_PROFILE=lead`: on Claude with `bypassPermissions`,
every other skill off: the user's by their folders and each name `skills_off` lists,
but `code-review` and `simplify` left alone,
the claude.ai connectors off,
Claude Code's own memory off and edits denied under the state root's `memory/` and `profiles/*/memory/`,
making no memory folder,
terms under `## Poteto lead` with none of the lead-only terms,
the plugin's path filled in and its skill and Claude Code adapter inlined,
and `--harness` picking the model and effort;
`cos profile --harness codex:…` opening Codex with the lead's Codex terms, the plugin's path filled in and its skill and Codex adapter inlined;
a name,
a missing or empty `--harness` or another argument a usage error,
and an unknown harness refused,
`cos doctor`,
with or without `--alert` or `--help`,
refused exactly as a command cos never had (`cos nosuch`),
`cos help doctor` naming no command and `cos help` listing none,
`cos install-launchd` against a stub `launchctl` and a temp `/Library/LaunchDaemons` (every machine's `cos serve` job and no restate-server job,
whatever an old `machine.json` names or with none,
though restate-server is on PATH and COS_RESTATE_INGRESS in the shell: no `--host-only`,
no `RESTATE` variable and no `.restate` dir;
`com.0xjgv.cos` with PATH and REX_SERVER;
a loaded job with the same file not reloaded, an unloaded one reloaded, and `--refresh` restarting `com.0xjgv.cos` with `launchctl kickstart -k` at once;
a disabled job skipped and a failed bootstrap exiting 1;
a plain install and a `--refresh` each retiring an installed `com.0xjgv.cos-doctor`: a LaunchAgent booted out and its file removed, a LaunchDaemon's staged file removed and its bootout and rm printed for the admin;
a `--refresh` removing the retired distill,
heartbeat,
durable,
doctor and restate-server jobs (restate-server's loaded LaunchAgent booted out first once `wakes.db` holds its `("Cutover", "restate")` row, its state dir kept) and one this cos never shipped,
keeping another program's and a retired teammate host job another install runs,
and installing `com.0xjgv.cos` with PATH and REX_SERVER from the retired jobs (the distill job's PATH never winning, a durable job without REX_SERVER getting the heartbeat job's);
another cos's refresh calling no `launchctl`;
a loaded restate-server LaunchAgent kept while `wakes.db` holds no such row,
or cannot be read: its file left and no `bootout` of it,
the other jobs refreshed,
no `wakes.db` made,
and exit 1 with one stderr line naming why and the fix (`python3 scripts/restate_cutover.py` from a cos checkout, then `cos install-launchd --refresh`);
with the import there, the job kept too, with exit 1 and one line naming the cause, while `launchctl print` fails for it or its `bootout` fails and leaves it loaded;
`launchctl print` exiting 112 (no such domain) read as no job, as 113 is, and any other exit as unknown;
with no gui domain `com.0xjgv.cos` staged in `<state root>/boot/` as a daemon running as this user with its HOME,
USER and LOGNAME and the shell's SSH_AUTH_SOCK,
a staged retired job removed,
nothing written to `/Library/LaunchDaemons` and no launchctl call but `print`,
and the admin's commands printed in order (bootout and rm of each loaded retired daemon, cos-doctor's among them, and restate-server's once `wakes.db` holds its import, rm alone for a restate-server daemon not loaded, then bootout of a loaded changed one, install and bootstrap);
a `--refresh` from a shell whose SSH_AUTH_SOCK the unchanged `com.0xjgv.cos` daemon lacks SIGTERMing the pid `launchctl print` names and staging no such variable, a gui domain there since writing no LaunchAgent, and a changed one printing the commands instead;
a plain install from a shell with no SSH_AUTH_SOCK, and a `--refresh` from one with another, keeping the installed daemon's, with no admin commands),
`cos watch` against a scratch state root's wakes.db (the session's entry stored with its conversation,
Reason address,
cwd as its worktree,
`pane` (`REX_BLOCK`),
real `cwd` and `via` `watch`,
and a read due at once: this session first,
another session that took the PR first naming it,
`--take` putting this session first as the owner;
a session that declined refused with exit 1 until `--take`;
refusals with no conversation or Reason session writing no wakes.db) and `cos unwatch` (this session declined, though no entry held it, beside another left active;
already declined;
outside a session, each subscriber still on the PR's pushed branch (read with one `gh` call) declined, then everyone;
nobody active;
a failed `gh` read exit 1 with nothing written),
`cos ack` (the wake this session holds answered: its row in the PR's acks with the key, the conversation, the reason as every word after the URL and `ask`, the wake no longer pending;
its line for an ack, and for `--ask` before or after the reason with the pop-up sent (`reason-network send --notify` to `who`'s person, naming the session's address, the question and its resume line) or failed, a `/files` URL taken as the PR's;
with the pop-up's record failing after it went or failed, that line, with no ask another way, then one on stderr naming the cause and the pass's pop-up 10 minutes on, and exit 1;
with its send lock's folder not made (a file in its place), the ack's line alone, then one on stderr saying the question did not go, naming the cause and the pass's pop-up 10 minutes on, nothing sent, and exit 1;
exit 1 with nothing on stdout and nothing written when this session holds no delivered wake (its line naming the usual cause, a newer state of the PR that replaced the wake), and with no conversation id;
usage refused with no reason, a blank one, `--ask` and a URL alone, or an issue URL),
`cos watch`,
`cos unwatch` and `cos ack` each exiting 1 with `cos <command>: <wakes.db>: database is locked` and nothing written while another writer holds wakes.db past the 5 s timeout,
and with `unable to open database file` when wakes.db is a directory (`cos unwatch` outside a session failing on its read of the branch first),
`cos update` running the bundled installer with `COS_VERSION` (a release's, or `main`),
every `cos/bin/*.py` parsing as Python 3.9 (the system `python3` runs them).
`cos watch` from an agy session subscribes `antigravity:<id>` with the address Reason gives it when told its agent and conversation.
