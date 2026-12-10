import contextlib
import fcntl
import hashlib
import json
import os
import platform
import plistlib
import pwd
import re
import shlex
import shutil
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

from . import __commit__, __version__
from . import serve as serve_loop
from . import teammate as teammate_loop
from .bin import change, keys, prstate, waiting
from .bin import profiles as profile_config
from .bin import identities
from . import memory as chief_memory
from .chief import launch as launch_chief, repo
from .directory import main as directory
from .ledger.cli import main as ledger_main

PKG = Path(__file__).resolve().parent
SCRIPTS = {"close": "close.py", "start": "cos-start", "verify": "verify.py",
           "evidence": "verify.py", "revive": "revive.py",
           "restart-stale": "restart.py", "watchdog": "watchdog.py",
           "asker": "asker.py",
           "claim-hook": "claim.py", "machine": "machine.py",
           "audit": "audit.py", "terms": "terms.py", "flag": "flag.py", "tell": "tell.py",
           "promises": "promises.py", "overlap": "overlap.py", "handoff": "handoff.py", "wakes": "wakes.py",
           "report": "report.py"}
# The names an old install put on PATH for a command whose script has another name now.
OLD_SCRIPTS = {"close": "cos-close", "evidence": "cos-evidence"}
PROMPTS = ("cos", "brief", "lead", "lead-codemode")
COS_LABEL = "com.0xjgv.cos"
DOCTOR_JOB = ("com.0xjgv.cos-doctor", "cos doctor --alert every 15 minutes, outside cos serve, so a hung or dead cos "
                                      "serve is seen")
JOBS = (DOCTOR_JOB, (COS_LABEL, "cos serve: the wakes loop, the host, doctor and minute loops"))
LAUNCH_DAEMONS = Path("/Library/LaunchDaemons")
# --alert calls no launchctl, so a hint that restarts cos serve names both domains: a LaunchAgent, or an admin's
# LaunchDaemon.
KICK = (f"`launchctl kickstart -k gui/{os.getuid()}/{COS_LABEL}` "
        f"(a LaunchDaemon: `sudo launchctl kickstart -k system/{COS_LABEL}`)")
# Long-running commands cos no longer ships, as their first two arguments. Retiring one, add it
# here so `cos install-launchd` (every install and update runs it) stops what an old install left running.
RETIRED_COMMANDS = (("teammate", "serve"),)
RESTATE_LABEL = "com.0xjgv.restate-server"
RETIRED_LABELS = ("com.0xjgv.distill", "com.0xjgv.cos-heartbeat", "com.0xjgv.cos-teammates", "com.0xjgv.cos-durable",
                  RESTATE_LABEL)
# The help, one entry per command under the stage of work it serves:
# (name, arguments shown in the index, summary, tags, usage lines, hints).
# Tags: r reports only, w changes something, L acts on the ledger LEDGER_DIR names.
HELP = (
    ("SET UP", (
        ("doctor", "[--alert]", "check this machine's cos setup", "r", ("doctor [--alert]",), (
            "run it after every install or update; it prints the cos and s1r versions, and whether `cos serve` runs "
            "`cos restart-stale --auto`, `cos watchdog --auto` "
            "and `cos promises --auto`, and why: "
            "COS_AUTO_RESTART, COS_AUTO_WATCHDOG or COS_AUTO_PROMISES "
            "in its installed com.0xjgv.cos "
            "job, else machine.json, else on",
            "each open inbox item whose ring to its chief is pending (`cos tell` and `cos flag` items no chief took "
            "yet), in each ledger here, as `<ledger>: inbox #<n> not rung yet (filed <age> ago)`, and a ledger whose "
            "inbox it cannot read as `<ledger>: ledger inbox failed: <cause>`; neither is a problem",
            "exits 1 on a problem: a missing rex, reason-network or gh login, a Claude Code config with no "
            "reason-network MCP server, an unloaded or retired job, a `cos serve` loop late past its deadline, more "
            "Claude Code or Codex sessions running here than `reason-network who` lists on this machine, no "
            "`reason-network listen --as cos-actions` here, a wakes.db that does not read, a wakes loop that finished "
            "no pass for 2 × COS_POLL_S or a PR stuck in it, an open task's PR the loop has not read for two of its "
            "reads, a PR or branch its reads have left unread that long, a PR whose flags have stood with no push "
            "past its bound",
            "gh: an account whose login gh reports as anything but `success` on a host is a problem naming the host, "
            "`gh auth status` and `gh auth login`",
            "jobs: com.0xjgv.cos and com.0xjgv.cos-doctor, loaded as LaunchAgents or LaunchDaemons; a retired job "
            "still loaded (com.0xjgv.restate-server among them) names its removal: `cos install-launchd --refresh` "
            "for a LaunchAgent, the admin's `sudo launchctl bootout` for a LaunchDaemon, after the cutover for a "
            "restate-server LaunchDaemon whose state wakes.db holds no import of",
            "the wakes loop (`cos help wakes`): a <state root>/wakes.db that does not read is a problem naming the "
            "file and the cause (wakes); no pass finished (its (\"Loop\", \"pass\") row) for 2 × COS_POLL_S while a "
            "PR or branch waits on a read is one (loop-lag), counted, on a clock that stops in sleep, from the later "
            "of that pass and cos serve's start; while the loop passes, each PR or branch whose next read, or a PR "
            "whose ack or retry timer or a send or close it owes (an offer, an end notice, a close, an ack's question "
            "or a reject, but one whose send lock another process holds while it sends), was that far past due when "
            "the last pass began is one (loop-stuck:<hash of its kind and key>): a step of it fails each pass, and "
            "`cos wakes` prints it",
            "every ledger's open tasks with a PR against their rows in wakes.db, and each PR or pushed branch the "
            "loop reads whose doc keeps an `unread`: PRs not read in full for two reads (2 × COS_POLL_S), and PRs "
            "and pushed branches the loop's reads have left unread that long, one never read included, are one "
            "poller-lag problem naming the stalest, the newest failed read with its age and its cause (gh's or "
            "GitHub's text, shown escaped) and the load on the cores (at or over them: shed load; under: fix what "
            "a recent failure names, else look at the loop); a PR read on time whose flags "
            "have stood with no push for 2 × COS_POLL_S plus the wall time of the `cos verify` run at its head is "
            "stuck, named with its lead's pane and what to do, unless its lead has waited under an hour on a `cos "
            "teammate ask`",
            "no `reason-network listen --as cos-actions` here is a problem: a pop-up another machine sends here (its "
            "machine.json's notify names this machine's person) rides to that session, which `cos serve`'s host "
            "runs",
            "the shell's Claude Code config ($CLAUDE_CONFIG_DIR/.claude.json, else ~/.claude.json), when it exists, "
            "needs the reason-network MCP server: without it a session has no Reason address, so no WAKE reaches it; "
            "run `reason-network setup` from that shell",
            "what a lead launch needs: the poteto lead resolving on its default harness (a problem when it does "
            "not, since every `cos start` without `--harness` runs it and refuses), each `skills_on` name with a "
            "SKILL.md in the lead config's skills/ and the lead on each other harness kind (else a plain line), and "
            "rex-agents on PATH with `launch --help` naming `--settings` and `--append-system-prompt-file`",
            "each Claude Code config cos launches into (CLAUDE_CONFIG_DIR else ~/.claude, COS_LEAD_CONFIG and each "
            "~/.claude-* holding .claude.json), when it exists, runs `cos claim-hook` on each event README's hooks "
            "block names (a missing Stop is a plain line unless machine.json's stop_gate is block); each but the "
            "first is an account a lead can run on (README's Lead accounts), a problem when not logged in (no "
            "oauthAccount in its .claude.json), or without the reason-network MCP server or the pstack@cursor-plugins "
            "plugin a Claude lead needs",
            "a session Reason does not list cannot be woken, since cos sends every WAKE over Reason: in it run `/mcp` "
            "and reconnect reason-network, or restart it; `reason-network doctor` checks the daemon; `claude -p`, "
            "`codex exec`, `claude mcp` and daemons with no terminal are not sessions",
            "it checks that `cos` and `ledger` on PATH are this install's, and warns about a process that runs a cos "
            "script from outside this install and about an old command still on PATH",
            "`--alert`, which `cos serve` runs every 15 minutes, checks wakes.db and its loop (wakes, loop-lag, "
            "loop-stuck:<hash>), "
            "the GitHub owners whose open PRs read CI blocked: billing (ci-blocked:<owner>, one per "
            "owner, however many PRs), "
            "the sessions missing from Reason and the cos-actions listener, and pops you up (`reason-network send "
            "--notify` to machine.json's notify person, else this machine's) "
            "once per problem, again only once it has cleared and come back",
            "the loop's lag on the open tasks' PRs and stuck PRs are a chief's to act on, so `--alert` files each "
            "once, with `cos "
            "flag`, in a chief's inbox (the cos ledger's, `cos flag cos`, for the loop's lag, the task's "
            "ledger's for a stuck PR), keyed poller-lag or "
            "stuck:<hash of the PR and head>, instead of popping you up; a wakes.db that does not read keeps the "
            "poller-lag, stuck, ci-blocked and loop- keys",
            "`--alert` writes only <state root>/.doctor-alerted.json, under a lock beside it, since "
            "com.0xjgv.cos-doctor runs it too, and those inbox items",
            "the com.0xjgv.cos-doctor job runs `--alert` every 15 minutes outside `cos serve`, so a hung or dead "
            "`cos serve` is seen: each `cos serve` loop stamps <state root>/.sweeps/<name> at start and after each "
            "pass, and one older than the deadline it holds is a problem, its age on a clock that stops in sleep and "
            "restarts at boot (counted from the boot when the machine booted since)",
            "both forms report the late loops as one problem naming the `launchctl kickstart -k` line for both "
            "domains, so one hung `cos serve` pops up once")),
        ("machine", "[--write [--notify|--stop-gate|--auto-restart|--auto-watchdog|"
                    "--auto-promises <value>]...]",
         "print this machine's name and Rex address", "w",
         ("machine [--write [--notify <person>] [--stop-gate block|off] "
          "[--auto-restart on|off] [--auto-watchdog on|off] [--auto-promises on|off]]",), (
            "prints this machine's Reason name, Rex tailnet URL, notify person, stop gate and auto "
            "switches from <state root>/machine.json, else as probed (reason-network who, rex whoami)",
            "`--write` records the probe in <state root>/machine.json, which the hooks and `cos serve` read "
            "with no network call, and keeps the notify person, stop gate and auto switches",
            "`--notify <person>` names the Reason person that gets the human's pop-ups and `cos doctor --alert`'s "
            "(the laptop's, on a machine with no screen), sent to that person's cos-actions session since Reason "
            "takes a bare person only as your own name; a later `--write` keeps it. With none, this machine's own",
            "`--stop-gate block` has the Stop hook of a session here refuse its stop once while it holds a "
            "wake it has not answered; `off`, as with none, only records it in .sessions/stops.jsonl. A later "
            "`--write` keeps it, and the next stop reads it, with no restart (README's Stop gate)",
            "`--auto-restart off`, `--auto-watchdog off` and "
            "`--auto-promises off` (machine.json's auto_restart, auto_watchdog and "
            "auto_promises) stop `cos serve` running `cos restart-stale --auto`, "
            "`cos watchdog --auto` and `cos promises --auto` here from its next minute, with "
            "no restart; `on`, as with none, runs them. COS_AUTO_RESTART, COS_AUTO_WATCHDOG "
            "or COS_AUTO_PROMISES at 1 or 0 in `cos serve`'s environment overrides its switch")),
        ("install-launchd", "[--refresh]", "install the launchd jobs: cos serve and its doctor",
         "w", ("install-launchd [--refresh]",), (
            "macOS only, each job kept running from login: com.0xjgv.cos keeps `cos serve` running, with this shell's "
            "PATH and REX_SERVER, since its parts run gh, rex and reason-network; com.0xjgv.cos-doctor runs "
            "`cos doctor --alert` every 15 minutes outside it, with the same environment, logging to "
            "~/.local/state/cos/doctor-launchd.log",
            "run it again when PATH or REX_SERVER changes: com.0xjgv.cos and "
            "com.0xjgv.cos-doctor keep this shell's values",
            "first stops this install's heartbeat loops and retired commands, and boots out and removes each job "
            "file that runs this cos and is not one of these (com.0xjgv.distill, cos-durable, cos-teammates and "
            "cos-heartbeat), and restate-server's whatever it runs, whose state dir stays; "
            "a job loaded with the same file keeps running, a disabled one stays off",
            "a loaded restate-server stays while <state root>/wakes.db holds no import of its state: the other jobs "
            "are refreshed and it exits 1 naming the fix, `python3 scripts/restate_cutover.py` from a cos checkout, "
            "then `cos install-launchd --refresh`; it stays too, with exit 1 and the cause, while `launchctl` cannot "
            "say whether it runs or its bootout leaves it loaded",
            "`--refresh` (run by every install and update) does nothing unless a job here runs this cos; then it "
            "installs the jobs with their PATH and REX_SERVER, and restarts `cos serve` on the new code",
            "with no screen login (no gui/<uid> domain, as on the mini) no LaunchAgent loads, so it writes the jobs "
            "as LaunchDaemons that run as you (UserName, with your HOME) to <state root>/boot/, changes nothing else, "
            "and prints the commands an admin runs once: `launchctl bootout` of each retired daemon joined by `&&` "
            "to the `rm` of its file (the `rm` alone when launchd says it has no such job), then `install` and `launchctl bootstrap` of each new or changed one; after that, "
            "`--refresh` restarts `cos serve` with no sudo while its daemon file is unchanged")),
        ("serve", "[--host-only]", "run cos's long-running work: what launchd keeps alive", "w",
         ("serve [--host-only]",), (
            "its parts run in threads: `cos teammate host`, `cos doctor --alert` "
            "a minute after start, once its other parts are up, and every 15 minutes, `cos wakes` (the wakes loop, "
            "`cos help wakes`) each minute after that first wait, and "
            "`cos restart-stale --auto`, `cos watchdog --auto` and `cos promises --auto` "
            "each minute after it unless switched off, a switch read anew each minute (see "
            "`cos machine`; README's Stale sessions, PR tasks and Promise triggers)",
            "`--host-only` is accepted and changes nothing",
            "each loop stamps <state root>/.sweeps/<name> at start and after each pass, switched off or on: its "
            "deadline in seconds (900; the doctor's 2700) and the uptime at the pass, on a clock "
            "that stops in sleep and restarts at boot (macOS CLOCK_UPTIME_RAW, else CLOCK_MONOTONIC); "
            "`cos doctor` reports one late past its deadline",
            "exits 1 when any part stops, so launchd (com.0xjgv.cos) starts it again, at most every 10 s; launchd "
            "leaves one that "
            "hangs alone, so com.0xjgv.cos-doctor checks the stamps from outside; `cos install-launchd` installs "
            "both jobs",
            "logs to ~/.local/state/cos/cos-launchd.log")),
        ("wakes", "", "run one pass of the loop that wakes sessions for their PRs", "w", ("wakes",), (
            "`cos serve` runs it each minute; by hand it runs one pass and prints each step that fails, naming its "
            "PR or branch",
            "this machine's wakes live in <state root>/wakes.db (SQLite; the state root COS_STATE, else "
            "$XDG_STATE_HOME/cos, else ~/.local/state/cos, whatever LEDGER_DIR names), written by the hooks of the "
            "sessions here, `cos watch`, `cos unwatch`, `cos ack`, `cos decide` and each pass; a pass holds "
            "<state root>/wakes.lock, so a second one at once does nothing and says so, and stamps its start and end "
            "in the file's (\"Loop\", \"pass\") row, which `cos doctor` reads",
            "a pass reads from GitHub each PR and pushed branch whose read is due, 20 PRs to a `gh api graphql` "
            "call: every COS_POLL_S seconds (330), or COS_POLL_HOT_S (60) while a PR has checks running, a head "
            "committed in the last 30 minutes or a wake waiting for its confirming read, or while a branch was "
            "pushed in the last 30 minutes with no PR yet; a failed read moves that key's next read on",
            "a read that fails is never stored: a PR or branch GitHub's reply names in an error, or whose batch "
            "printed no reply, is left unread for that read with what its doc last read standing, and its doc keeps "
            "`unread` with since when, when and why (gh timed out, could not start, or its exit status and the last "
            "line of its stderr; else GitHub's error) until a read of it works; a branch left unread moves to no PR "
            "that pass; a batch that failed whole is read again one key per call only when GitHub refused the query "
            "before running it, not for a rate limit; a pass that reads no key of a read holding a PR says so on "
            "stderr",
            "a read holds a new wake key until a later read finds it again with no checks pending, so one burst "
            "split across two reads sends one WAKE naming all of it and a failed check waits for the checks still "
            "running; a conflict alone goes at once, and a held wake goes COS_SETTLE_MAX_MIN minutes (10) after the "
            "hold began however often its key changed, so a hung check or a stream of comments cannot hold it",
            "a wake goes to one subscriber at a time: the owner while active, then the rest in order, an offline one "
            "included unless it declined; the pass delivers the packet (`round <k>` from the second CI round on the "
            "same checks), naming the next subscriber, through this machine's deliver (`cos help teammate`), and "
            "records its answer: delivered (for delivered or resumed); failed, which marks the subscriber offline "
            "(`deliver failed: <why>`) and offers the wake to the next; or unread (`unknown`), which leaves it to the "
            "next read; an offer, end notice or close that does not deliver prints a line naming its PR, session "
            "and cause",
            "a read offers a wake to a subscriber whose offer of it went failed or unread again no sooner than "
            "COS_POLL_HOT_S seconds later, doubling with each miss up to an hour: meanwhile the walk passes over one "
            "whose offer failed and holds the wake for one whose offer went unread (a failover does not hold); that "
            "subscriber's push, `cos watch`, live session start, delivery or ack, or a new wake key, starts it over",
            "a delivered wake fails over at the first pass after its owner did not ack within COS_ACK_MIN minutes "
            "(15; COS_ACK_S seconds overrides it), or at the next pass after its session ended; a wake no subscriber "
            "can take pops you up once per head with each offline subscriber's resume line",
            "a merged or closed PR gets one end notice per non-declined subscriber, delivered as a wake is but never "
            "resuming a gone session, and one added once each was told or had declined gets none; a notice "
            "answered `unknown` goes again at the PR's next read that finds it merged or closed, but the cutover's "
            "notice to a subscriber told before the cutover, whose close the import carried unfinished, goes again "
            "at each pass; when a pass reads a PR, it applies that read before it sends the PR's end notices and "
            "closes",
            "right after a subscriber is told, the pass closes the task it leads on the PR (`cos help close`): "
            "until an ack delay has passed only once its pane reads its turn is over, then whatever it reads; an "
            "`unknown` answer is asked again, three times in all, then pops you up to run `cos close` by hand, "
            "whether or not that subscriber declined the PR since",
            "the PR leaves the reads once every such subscriber is told or has declined, so a reopen while a notice "
            "is out is read; its row goes a week after that end, whatever its reads, once no ack question or reject "
            "it holds is left to send and no close is left to run or pop up; "
            "a push reads it again through its branch, and so does `cos watch`, so a reopened PR wakes again, but a "
            "reopen with neither goes unseen",
            "the PR's duty subscriber (its owner while active, else the first active one, else the first not declined) "
            "has the pass re-request a reviewer past the head (README's Re-request; a failed one pops you up) and pop "
            "you up once per head for a ready PR while a `cos watch` subscriber has not declined it",
            "a pushed branch's read moves its subscribers onto the PR at their newest push, else its open PR, never "
            "an older merged one, and leaves that PR due a read, which tells them an end not yet recorded or "
            "reopens it: the branch's read changes no end; the branch then sends each later push straight to that "
            "PR, so the owner's push acks its wake with no read between, and its row goes 7 days after its last "
            "push",
            "exits 1 when wakes.db cannot be opened or read, or is locked past 5 s, naming the file and the cause; "
            "else 0, a pass another one held included")),
        ("update", "[vX.Y.Z]", "install the latest release, or that one", "w", ("update [vX.Y.Z]",), (
            "`cos update` installs the latest release; `cos update v0.6.0` pins or rolls back",
            "does nothing when that version is already installed; needs a gh login that can read the repo",
            "after installing, runs `cos install-launchd --refresh`")),
        ("version", "", "print the cos version and the commit it was built from", "r", ("version",), (
            "as `0.9.0 (16002b9)`; the commit ends in -dirty when the build had uncommitted changes",
            "`cos --version` prints the same",
            "`cos doctor` prints it with the install path")),
    )),
    ("RUN", (
        ("chief", "[<claude args>]", "open a chief of staff session on this repo's ledger",
         "w", ("chief [<claude args>]",), (
            "run it in the repo: it sets LEDGER_DIR (~/.local/state/cos/cos-<repo dir> when unset), LEDGER_AS=driver "
            "and COS_ROLE=chief for its session",
            "one chief per ledger: <ledger>/chief.json records the chief's processes (pid and start time), "
            "conversation, Rex pane, directory and its own flags; a second is refused while that process runs, "
            "printing its conversation (as Claude Code's own session record has it, after any /clear), Reason "
            "address, Rex session and pane and the resume lines; a chief that exited does not block (it prints "
            "`cos chief --resume <id>` to reopen it), nor does `--resume` of the recorded chief",
            "with no conversation named, the ledger's last chief is resumed once it has exited, cleanly or not, "
            "when the caller runs on the Claude account it ran on; on another account a new chief starts on the "
            "caller's, printing the line that resumes the old one on its own; `--fresh` starts a new conversation "
            "instead; a chief.json from a Codex or agy chief is never resumed",
            "the chief's SessionStart hook keeps chief.json's conversation current after a /clear or /resume; a "
            "session the chief starts from its shell (`claude -p`, `claude --resume`) leaves it as it was",
            "when a Codex or agy chief recorded cos-<repo dir> first, the chief takes cos-<repo dir>.claude "
            "(README's Two chiefs for one repo)",
            "arguments go to claude: `cos chief --resume <id>` reopens a chief; `--harness` and `--no-side` "
            "before `--` are refused, and so is `--resume` of a Codex or agy chief's conversation",
            "COS_CHIEF_FORCE=1 starts a chief anyway; past a live chief it joins that chief's record, and the "
            "ledger stays held until both exit",
            "in Rex it opens `cos asker` on the chief's right, a third of its tab, on the chief's account, unless "
            "the ledger's asker runs there; one running on another account is stopped and opened again on the "
            "chief's, unless its hook may be recording an answer, when it stays and cos chief prints the line that "
            "moves it; a pane Rex cannot open costs a warning naming the line that starts it, never the chief",
            "its memory is the repo's ~/.local/state/cos/memory/<owner>-<repo> (its origin remote, else "
            "cos-<main checkout dir>, so a chief in any worktree of the repo and its leads share it), shared by "
            "every chief of the repo on any Claude Code account, as its autoMemoryDirectory",
            "chiefs alone write it: a lead reads it at the end of its terms and sends a lesson as a `lesson:` line, "
            "which its chief promotes into it")),
        ("memory", "migrate [--config <dir>]... | prune <file>... --why <reason>", "fold each Claude Code account's "
         "memory of this repo into the chiefs' shared folder, or remove notes from it", "w",
         ("memory migrate [--config <dir>]...", "memory prune <file>... --why <reason>"), (
            "every chief of a repo shares ~/.local/state/cos/memory/<owner>-<repo> (its origin remote, else "
            "cos-<main checkout dir>); run this once in the repo, by hand: nothing migrates on its own",
            "it copies each config dir's projects/<main checkout's path, each character but a letter or digit a "
            "dash>/memory there ($CLAUDE_CONFIG_DIR, COS_LEAD_CONFIG, ~/.claude and each ~/.claude-<account> "
            "with projects/, not a backup such as ~/.claude-work.bak, or each `--config <dir>`), renames it "
            "memory.pre-cos and links its path to the folder",
            "a file that differs from one already there is kept beside it as <name>.<config dir><ext>, said in the "
            "output, and MEMORY.md gains the lines it lacks, pointing at that copy; nothing is deleted",
            "a second run prints `nothing to migrate`; exits 1 when a copy fails, leaving that folder as it was",
            "prune removes each named fact file of the folder and the MEMORY.md line that indexes it (whose first link "
            "names it), under a lock migrate and every prune take, posting the reason with `ledger post` first, so a "
            "reason the ledger refuses changes nothing; it refuses, "
            "changing nothing, a name that is no plain file in the folder, and while another chief of the repo is "
            "live, since a chief appends to MEMORY.md with its own file tools, which take no lock")),
        ("start", "<lead> <flags>", "start a lead: task, worktree, terms and launch", "wL", (
            "start <lead> --repo <dir> --branch <branch> --title <title> --brief <file> --done <text> "
            "[--harness <spec> --why <reason>] [--account <name>|default] [--requires <skills>] [--check <cmd>] "
            "[--code-mode] [--after <task>] [--beside <task>]... [--dry-run]",
            "start --recover <lead> [--account <name>|default] [--dry-run]"), (
            "task, worktree, terms and launch in one step, safe to run again; `--dry-run` shows what a start would do; a start that launches (not `--dry-run` or `--recover`) ends with the `ledger set <lead> request=<req>` that links it to its request",
            "refused before any change, `--dry-run` included, for a brief without `## Goal`, `## Done criteria` (list "
            "items, each with `proof:` and its text), `## Open choices` (`(none)` alone, or items each with `default:` "
            "and its text and `decides:` lead, chief or human) and `## Scope` with a `files:` line (each repo-relative "
            "file or directory the lead changes, split by spaces or commas, continued on indented lines up to a "
            "fence, outside a fenced block; none absolute, `.`, with `..` or a glob or placeholder character `*?<>`, "
            "while `[id]` names a route), or whose `## Scope` has a `repairs:` line naming no PR URL or two `repairs:` lines: a line per "
            "problem, then the template; `--recover` relaunches a task whatever its brief holds",
            "a `## Scope` line `repairs: <PR URL>`, outside a fenced block, names the merged PR the work repairs; "
            "the task records it as `repairs=`",
            "refused before any change, `--dry-run` included (a lead with a live worker of yours is started already, "
            "skips it and records neither flag, saying so), while an open task of the repo on the ledger shares a "
            "path with the brief's `files:` (a directory covers what lies under it), as declared in its brief, "
            "committed on its branch or uncommitted in its worktree, until each task is answered, or while a git read "
            "of the repo or such a task's work fails; it prints the lines `cos overlap` prints, one per task with the "
            "shared paths and their sources, refused or not",
            "`--after <task>` orders the lead's merge after that task's PR (after=<task>, as `ledger set` records it; "
            "one task, so order after the one that merges last); `--beside <task>`, repeatable, runs it beside the task "
            "(beside=<task>[,<task>] on the new task, which `ledger show` prints); a rerun keeps both fields and the "
            "newest answer wins, so `--after` takes its task out of beside= and `--beside` clears an after= of its "
            "task, and only a field that changes is written; only the lead's answers count, so answer a task whose "
            "own after= names the lead with `--beside`; a name that is no task name or no open task that shares a "
            "path (a done or dropped one's included), one task under both, or an after= that leads back to the lead "
            "through the open tasks' after= fields (none of those PRs could merge first), is refused; `--recover` "
            "checks nothing and takes neither",
            "an `other:` line, a worktree on a branch no task of the repo names, is printed and needs no answer; one "
            "git cannot read, and an open task whose repo is a folder git cannot read, are left out with a warning, "
            "never a refusal",
            "the lead is a pane in the ledger's playground, the Rex session <ledger>-leads (README's Lead panes), its "
            "terms its appended system prompt: x.terms.md beside brief x.md, or the end of the brief when rex-agents "
            "lacks --append-system-prompt-file; a terms file beside the brief that lacks the lead terms is refused, "
            "`--recover` included",
            "refused before any change while an open task in any ledger (another chief's included) holds the branch "
            "in that repo, naming the task and its ledger, since wt-impl would put both leads in one worktree; a "
            "ledger it cannot read refuses too",
            "refused before any change while COS_QUEUE_MAX PRs (5) wait on the human across every ledger "
            "(`cos queue`'s ready and stalled items): it names them and prints the rerun line; an unreadable queue "
            "only warns",
            "refused before any change while COS_LEADS_MAX tasks with a lead (5) are open in its ledger, the leads "
            "`ledger board --json` counts, less the lead's own task: it names them and prints the promise on "
            "leads<N; an unreadable count only warns",
            "refused before any change while this machine's 1-minute load is at or over COS_LOAD_MAX (3) a core: it "
            "names the load and prints the promise on load<N, N the cap times the cores; an unreadable load only "
            "warns, and --dry-run reads none",
            "refused before any change for a request's ID (req-<n>): start a task, then `ledger set <task> "
            "request=<req>`",
            "every lead is the poteto lead (`cos help profile` has its shape): its terms for its harness after the "
            "lead terms, and on Claude Code its skills and plugins as settings through `rex-agents launch "
            "--settings`; its plugin must be installed, and on Codex it needs Rex's --append-system-prompt-file",
            "`--profile` refuses, naming the change: for lean, bounded work that needs no PR of its own, the chief "
            "uses its harness's native subagents, not a lead",
            "a Claude lead runs bypassPermissions; another mode is recorded as "
            "permission=<mode> on the task from the worker's rex-agents record once it launches, and cleared when a "
            "relaunch runs bypassPermissions",
            "`--harness <harness:model[:effort]> --why <reason>` overrides the model and effort for one launch and "
            "picks the lead's terms for its harness kind, within the limits in ~/.config/cos/limits.json: "
            "harness=<spec> on the task, kept by `--recover`, and the reason, one line, as "
            "why=<reason>; refused with `--recover`",
            "a Codex lead (`--harness codex:<gpt-*>`) builds only when the human asks for another model family, never "
            "by default, since no Codex lead has run on a real ledger (docs/experiments/harness-conformance.md); it "
            "lacks part of the lead contract, with the chief's workaround: it runs on the account in `cos start`'s "
            "CODEX_HOME (export CODEX_HOME for the personal account before `cos start`)",
            "every start records the resolved model ID and effort as model= and effort= on the task, and `--recover` "
            "relaunches on them rather than on the harness's alias, which may since name another model (a task with "
            "none recorded relaunches on its harness, and records them)",
            "a launch over the limits is refused before any change; a retired recorded model stops `--recover` before "
            "the refresh and any resume; a rex-agents record on another model or effort than the task's is "
            "relaunched on the task's, never resumed (README's Model limits)",
            "`--account <name>` runs a Claude lead on ~/.claude-<name>, `default` on ~/.claude; none: $COS_LEAD_CONFIG, "
            "else $CLAUDE_CONFIG_DIR, else default; account=<dir> or account=default on the task, which "
            "`--recover` keeps; `--recover --account` naming another moves the lead there as a new conversation, "
            "and records it once launched (README's Lead accounts)",
            "`--requires a,b` records skills the lead must run on its PR diff (requires=<skills> on the task, kept by "
            "a rerun without the flag, refused when malformed and with `--recover`) and turns them on in a Claude "
            "lead's settings; the lead terms tell it to read the field, run each skill and add a `skill <name>` "
            "criterion to its evidence",
            "a Claude lead launches with `--disallowed-tools Artifact Workflow ScheduleWakeup AskUserQuestion "
            "SendFeedback ListAgents` and, with `--settings`, no claude.ai connectors (`disableClaudeAiConnectors`)",
            "`--check <cmd>` records the repo's one CI check (check=<cmd> on the task, refused empty and with "
            "`--recover`), which the lead runs with `cos verify` before each push "
            "and `cos evidence` requires at the PR head (README's Local check)",
            "`--code-mode` pilots Claude Code's Code Mode on one lead: mode=codemode on the task, kept by "
            "`--recover`; `--recover --code-mode` is refused",
            "`--recover <lead>` relaunches a lead whose conversation is lost (one killed before its first transcript "
            "included), refused while rex-agents lists a pane of that name, the husk Rex restores included: close "
            "the one `cos revive --dry-run` names first (to move a lead to another account, its owner runs "
            "`rex-agents cleanup --name <lead>`); it runs after rerunning `wt-impl <branch>` from "
            "the root to refresh its worktree's include files (a failure only warns), as the poteto lead whatever "
            "`profile` field an older task records",
            "`--recover` writes the brief <brief>.recover-<n>.md and says `recovered: <that brief>` on the task once "
            "launched; a rerun before that line rewrites the same brief",
            "a failed step says `start failed: <step>: <error>` on the task (`recover failed:` under `--recover`); "
            "with an older rex-agents that lacks --settings a Claude lead keeps its own skills and plugins and writes "
            "Claude Code's own memory, and `cos start` says so; the channel startup hook is absent too",
            "a lead reads its repo's memory, the chiefs' folder (`cos chief`), at the end of its terms: the folder "
            "and MEMORY.md's first 200 lines as they stood at launch (`cos terms --hook` hands a Claude lead a newer "
            "index at its next restart or compaction)",
            "it writes no shared memory: its terms forbid it, a Claude lead's settings (a `cos profile` session's "
            "too) turn Claude Code's own memory off (autoMemoryEnabled: false) and deny its file-editing tools any "
            "path under the state root's memory/ and profiles/*/memory/ (a shell command is not stopped), and a "
            "Codex lead runs with memories.generate_memories=false, so it adds nothing to the memories every Codex "
            "session of the user shares; the lead gets the caller's state root (COS_STATE)",
            "the lead's PATH starts with cos/shims: its git refuses a direct `git stash` but `git stash list`, since the "
            "stash is shared by every worktree of a repo, and says how to see a test fail before a fix instead, but "
            "does not see git by absolute path, git aliases, hooks, --autostash, "
            "or a lead resumed from a record made before this shim; its gh runs as the account that owns the "
            "-R/--repo or GH_REPO repo, else the worktree's origin, and plain gh for `gh auth`, under a set GH_TOKEN "
            "or GITHUB_TOKEN, or with no repo to read")),
        ("overlap", "[--repo <dir>] --brief <file> | <path>...", "which open work of a repo touches a brief's files",
         "r", ("overlap [--repo <dir>] --brief <file>", "overlap [--repo <dir>] <path>..."), (
            "the lookup `cos start` refuses on, from any session, before you write or start a brief: the brief's "
            "`files:` line, or repo-relative paths read as that line's words, against each open task of the repo "
            "(its brief's `files:`, its branch's commits since the default branch or every file of its tip when the "
            "two share no history (none in a shallow clone), and the uncommitted files of its worktree when that is "
            "registered on its branch, less those a merge in progress there brings in unchanged) and each worktree on "
            "a branch no task of the repo names (`other:`); a task whose repo is no folder of this repository is not "
            "read",
            "a line per task or other that shares a path, `<task>: <path> (<sources>), ...`; a directory covers what "
            "lies under it, and a path that exists nowhere yet matches as text; with `--brief` the task whose brief "
            "is that file, or a `.recover-<n>.md` brief written from it, is left out",
            "the ledger: the one whose chief.json cwd shares --repo's main checkout (default: the current directory), "
            "as `cos flag` resolves a directory, whatever LEDGER_DIR says; git and the ledger only, no fetch, nothing "
            "written",
            "exits 0 with no line, 1 with one (task or `other:`), 2 for a usage error, a bad path, a brief with no "
            "`files:` line, no ledger or several, a board it cannot read or a failed git read of the repo or a task's "
            "work; an open task whose repo is a folder git cannot read, a worktree no task names that git cannot "
            "read or reads as another repository, and a branch with no merge base in a shallow clone, print a warning "
            "on stderr and are left out",
            "it finds two tasks that edit one file, not two that change one behaviour from different files")),
        ("profile", "[--harness <spec>]", "open an interactive session as the poteto lead, here", "w",
         ("profile [--harness <spec>]",), (
            "`cos profile` opens claude or codex in this directory, as the poteto lead on its default harness "
            "(leads.json's for this repo, else claude:opus:high): its terms for that harness, the files they inline and, on Claude Code, its "
            "settings, but no chief, no ledger and none of the lead-only terms (lead.md, LEAD.md)",
            "`--harness <spec>` runs it on another harness: `cos profile --harness codex:gpt-6.2-sol:high` for "
            "GPT-6.2 Sol at high effort, within the model limits (README's Model limits)",
            "the poteto lead's files are cos/agents/poteto/: on-claude.md and on-codex.md, each `key: value` "
            "frontmatter then that harness's terms, and LEAD.md, the lead-only terms `cos start` adds after them; "
            "cos fills in PLUGIN in them, and CHIEF in LEAD.md",
            "on Claude Code it works in poteto-mode from the pstack plugin (`claude plugin marketplace add "
            "cursor/plugins`, then `claude plugin install pstack@cursor-plugins`): every other installed plugin "
            "turned off, bypassPermissions, poteto-mode's SKILL.md and its Claude Code adapter inlined after the "
            "terms, how, why, blast-radius and benchmark-checklist turned on, user skills that wrap the pstack "
            "skills of those names, so a user who keeps them off in skillOverrides has them in lead sessions and "
            "leads alone, and deslop too; every other skill off but code-review and simplify: the user's by their "
            "folders, the bundled and claude.ai ones by on-claude.md's skills_off names",
            "on Codex it uses the installed and enabled pstack@pstack-claude plugin, inlines its Codex adapter after "
            "the skill, and delegates to its own model at medium effort, or high for the hardest work")),
        ("teammate", "new|ask|tidy <name> | host", "create a teammate, or ask it one question now", "w",
         ("teammate new <name> [--description <text>] [--harness <spec>] [--global]",
          "teammate ask <name> [--thread <id>] <question>", "teammate tidy <name>", "teammate host"), (
            "`new`, in the repo: writes teammates/<name>/PROFILE.md in the main checkout, from a worktree too "
            "(outside a repo, in this dir), from the packaged template (cos/agents/teammate-profile.md) and nothing "
            "else; a commit keeps it",
            "with no `--description`, `new` writes the packaged role of that name: design-advisor, optimizer or "
            "reviewer, `--harness` replacing its own and dropping its `thread_effort`",
            "`--harness` is claude:<model>[:<effort>], codex:<model>[:<effort>] or agy:<model>[:<effort>], within "
            "your limits; a codex or agy teammate cannot keep a .mcp.json or .claude/settings.json",
            "`--global` puts it in ${XDG_CONFIG_HOME:-~/.config}/cos/teammates/<name>, for every dir",
            "`new` refuses, writing nothing, a bad or taken name, a description that is empty, multi-line or does not "
            "read back as given, and a harness it cannot run or that is over your limits",
            "`ask` runs the teammate's harness once as the nearest teammates/<name> at or above this repo or dir, else "
            "the global one, and prints its answer, then `thread: <id>`; it takes minutes, so run it in the "
            "background; a failed run prints one line and exits 1 (README's Teammates); a `reviewer` or `reviewer-<x>` "
            "teammate's answer logs its `## Rules` rows, or what kept them from parsing, which it prints on stderr too; "
            "the question ends with the run's clock (29 minutes, and the UTC time it ends), so it answers by then; a "
            "profile's `thread_effort: <effort>` runs a `--thread` continuation at that effort",
            "a question to a reviewer that carries a brief or ticket asks it to end with a line `<<<cos-rules>>>`, three "
            "sections, in order, then a line `<<<end-cos-rules>>>` as its last, each marker once, whole and "
            "unindented; cos reads only what sits between them, `## Rules` first and no other Rules heading after it: "
            "`## Rules`, every behaviour rule the whole PR adds or changes, on every round (a fix-delta round too), each "
            "rule a Writers or Deleting paths entry names among them, one plain row a line, `- R<n>: <rule> | asked by: "
            "\"<the brief line that asks for it>\"`, `- R<n>: <rule> | UNASKED` (no brief or ticket line, nor a decision "
            "the question marks as the chief's or the human's, asks for it) or `- R<n>: <rule> | UNASKED, deletes data` "
            "(it deletes or overwrites stored data, or lets an existing path that deletes or overwrites data run where "
            "it did not or run again; list that path under Deleting paths), or `(none)` alone, and nothing else (no "
            "bold), each id once and at most R9999, at most 200 rows, each rule at most 300 characters; an `asked by` "
            "covers only the cases its line names, so split a rule that goes further (more callers, statuses or inputs) "
            "and mark the rest UNASKED; `## Writers`, every writer (file:line) of each stored field or state transition "
            "whose meaning changed, including jobs, crons, migrations and every caller of a changed function, and what "
            "it now does; `## Deleting paths`, the inputs that reach each path that deletes or overwrites data, naming "
            "each actor and status, never \"everything else\"",
            "`--thread <id>` continues that conversation within a day of its last answer; an unknown or older id "
            "answers fresh with a note on stderr; without it the question "
            "starts clean. A question that starts `lesson:` corrects the thread's answer: logged, never run",
            "`tidy`, from any directory, for a teammate that has answered on this machine: one run as the teammate "
            "(as an answer runs, under run.lock) with cos/agents/teammate-tidy.md and the lessons logged since the "
            "last tidy, to check each (a global teammate reading the worktrees they were asked from) and tidy "
            "memory/; prints its summary, or `nothing to tidy`, running nothing, with no pending lesson and "
            "memory/MEMORY.md at 200 lines or fewer",
            "`tidy` on codex or agy skips a lesson from a repo it may not snapshot, with a stderr line, and the rest "
            "still go; only a good run, or one left with nothing to run once every lesson was skipped, moves its "
            "cursor (tidy.json)",
            "`machine: <name>` in PROFILE.md keeps a teammate on that Reason Network machine: `ask` from any other "
            "machine sends the question there and prints the reply, so its access never leaves its machine",
            "`account: <name>|default` in PROFILE.md runs a claude teammate on that Claude Code account of the machine "
            "that answers (~/.claude-<name> holding .claude.json; default is ~/.claude), whatever CLAUDE_CONFIG_DIR "
            "the asker or `cos serve` has; without it, theirs. A name that is not [a-z0-9][a-z0-9_-]*, a blank one "
            "or any on a codex or agy teammate is refused wherever the profile is read, and one the answering machine "
            "lacks before its harness starts; each refusal lists the accounts of the machine that refuses it",
            "`host` answers those questions on the teammate's machine, sent to its `teammates` session, one at a "
            "time, as each teammate whose PROFILE.md names this machine, and replies to each sender; `cos serve` "
            "runs it, and com.0xjgv.cos keeps that running with PATH and REX_SERVER",
            "`host` asks a teammate only for a sender whose Reason person is on this machine's team "
            "(`reason-network team`, read at each question); any other, and anyone while the team cannot be read, "
            "gets the reason as the reply's error and nothing runs",
            "`host` also listens as cos-actions in its own thread, where the human's pop-ups from a machine whose "
            "machine.json's notify names this machine's person land, and logs each message, acting on none",
            "deliver, which the wakes loop (`cos help wakes`) runs here for each wake, end notice and close, finds "
            "the session on this machine and answers delivered, resumed, failed or unknown",
            "deliver: a session whose Rex pane runs a program gets it over Reason (`delivered`); one with no pane "
            "here, or a bare shell there, and no live Reason session is resumed with it when resume is true "
            "(`resumed`): a lead with a rex-agents record by `rex-agents resume` as its ledger task's owner, placed "
            "as `cos start --recover` places it, never one whose task's PR is merged or closed (`failed`, or "
            "`unknown` while the PR cannot be read), any other Claude Code session by `claude --resume <id>` in a "
            "new tab of the Rex session cos-sessions",
            "deliver: a live Reason session with no pane here is `failed`; so is a pane that runs a program with no "
            "live Reason session for its conversation, after its packet goes to the ledger inbox of the open task "
            "the session leads (`--to` its lead, keyed by the packet, so a retried WAKE reuses the item) and you get "
            "one pop-up a week per conversation to run `/mcp` in that pane and reconnect reason-network; a Rex or "
            "Reason read that fails is `unknown`, with nothing done",
            "deliver keeps a close's result a week per PR, conversation and end, and the pop-up for a session off "
            "Reason a week per conversation, in <state root>/deliveries.json")),
        ("teammates", "[--json|--all|--report]", "list the teammates you can ask from here", "r",
         ("teammates [--json] [--all]", "teammates --report [--since <YYYY-MM-DDTHH:MM:SSZ>]"), (
            "each teammate `cos teammate ask` reaches: those in teammates/ at or above this repo (or dir), nearest "
            "first, then the global ones; a nearer one hides a farther one of the same name; name, description, "
            "scope (global or its dir), and the machine it lives on and its account when its PROFILE.md names them",
            "after them, three lines on how to ask one, follow up on its answer (`--thread <id>`) and correct it "
            "(`lesson:`); none with no teammate in reach, `--all` or `--json`",
            "`--all` lists every teammate that has answered on this machine, with its scope",
            "`--json` prints the same list for scripts; exits 1 when a record or its profile cannot be read",
            "`--report` prints one JSON line per teammate that has answered on this machine, from its requests.jsonl "
            "at or after `--since` (all without it): requests, answered, errors, senders, cost_usd (tidy runs "
            "included), cost_per_answer, median_s, memory_lines, index_lines, versions (per role: requests, errors, "
            "lessons), lessons (each with the role of the answer it corrects) and skipped (the log's non-blank lines, in any "
            "window, that hold no JSON object, such as a record a killed ask cut short); exits "
            "1 when a profile, a log or a memory file cannot be read")),
        ("prompt", "<name> [--chief ADDR]", "print a packaged prompt", "r",
         ("prompt <cos|brief|lead|lead-codemode> [--chief ADDR]",), (
            "`cos prompt lead --chief <Reason address>` fills in CHIEF, the lead's parent",
            "without `--chief` it prints the prompt as packaged")),
        ("terms", "lead --parent <addr> [...] | --hook", "print a lead's terms; reload changed terms in a session", "w",
         ("terms lead --parent <addr> [--harness <spec>] [--worktree <dir>] [--code-mode]",
          "terms --hook"), (
            "`lead` prints the terms `cos start` writes to <brief>.terms.md (cos/bin/terms.py, their one renderer): "
            "harness preface, lead.md, the poteto lead's terms for the harness (its overlay's, then LEAD.md) and "
            "inline files, the Code Mode terms, with CHIEF the parent's address (`--parent ''` names `none`) and "
            "PLUGIN the lead's plugin directory",
            "`lead` exits 2 on a usage error, 1 when the lead does not resolve on the harness",
            "`--hook` is the SessionStart hook `cos chief` and `cos start` give a Claude Code chief or lead, not a "
            "command to type: when the terms the installed cos renders differ from those the session launched on "
            "(COS_TERMS, their digest), it writes them to <state root>/.sessions/terms/<digest>.md and tells the "
            "session to read that file, since /restart and /compact keep the launch terms (README's Terms reload)",
            "the hook prints nothing and exits 0 on any failure")),
    )),
    ("OBSERVE", (
        ("board", "[--live] [--all] [--delta]", "print the board from the wakes loop's last reads", "rL",
         ("board [--live] [--all] [--delta]",), (
            "no GitHub call and no write but --delta's cursor: each PR as cos serve's loop last read it, from this "
            "machine's wakes.db, each lead's pane from Rex",
            "`--delta` prints the header lines and needs the human in full, then only the rows that changed since "
            "this conversation's last --delta read, the ids no longer open and a count of the rows left out; it "
            "writes that conversation's cursor, <ledger>/board-cursor/<hash>.json, and its first read prints the "
            "whole board, as does a read with no single conversation id in the shell, which writes none",
            "last, the ledger's open requests by owner (README's Requests), from the ledger alone, printed even when "
            "wakes.db or Rex cannot be read",
            "exits 1 when the ledger read or Rex fails, or when wakes.db cannot be read (one line, `cos board: "
            "<wakes.db>: <cause>`, after the requests; `--live` still prints the board)",
            "`--live` reads the open tasks' PRs from GitHub and Rex now instead, and writes nothing",
            "without LEDGER_DIR, all but `--delta` read the one ledger whose chief works in this repo, else exit 2 "
            "naming the ledgers; `--all` prints a section per ledger in the state root, from the same one query")),
        ("report", "[--since <days>]", "how the leads of this ledger did in the last days", "rL",
         ("report [--since <days>]",), (
            "for the ledger LEDGER_DIR names and the last <days> days (7 by default): the tasks whose PR merged, and "
            "each done task whose merge time its history cannot give; "
            "reviewer asks per merged task (median, max, the three highest), an ask a line of a `reviewer` or "
            "`reviewer-<x>` teammate's log here from the task (or `<task> via <machine>`) whose outcome is not "
            "`lesson`, with `(<n> logs unread)` after the label when some log cannot be read and `not counted, <n> "
            "logs unread` with no counts when none can (`not counted, its folder unread` when the teammates folder "
            "cannot be listed); tokens per merged task from its lead transcript and "
            "subagents here, or `not in reach`; lessons recorded, and each class (`lesson: [<class>] ...`, or an `outcome:` "
            "class but `clean`) seen on "
            "two or more tasks, with those lessons; per origin, the findings a lead left open (`open_risk: "
            "[<origin>] ...`) and the chief sent back (`send-back: [<origin>] ...`), with the count of no or an "
            "unknown origin; and, from the whole ledger whatever the window, each task with "
            "`repairs` (a brief's `repairs: <PR URL>` line), the PR it repairs, the task that built it and that "
            "task's `open_risk` notes; then, per owner/repo, every task done with a PR whatever the window, as `escaped` "
            "(an `outcome: [<class>] <key> ...` note on it, a classed note anywhere keyed by its PR URL, or a task "
            "whose `repairs` names its PR), `to judge` (a later commit on the clone's default branch that reverts or "
            "names its PR and no `outcome:` note on it keys by that sha), `none found` or `not on main` (`not scanned` when no clone can be read), and each PR "
            "no task holds that a classed note keys by its URL; the scan reads the local clone a task's `repo` "
            "names when its origin is that repo, and never fetches",
            "calls no model and no network and writes nothing; a source it cannot read is named with its cause and "
            "it exits 1, a usage error 2")),
        ("queue", "[--json] [--next] [--serve]", "what needs you across every ledger, ranked", "w",
         ("queue [--json]", "queue --next", "queue --serve [--port N]"), (
            "every ledger `cos board --all` walks, one ranked line each: leads waiting on a prompt first, then asks "
            "for `human` oldest first, then PRs ready to merge, then stalled PRs",
            "a PR whose task's history cannot be read is listed as stalled, `its history could not be read: ...`, "
            "with a read of the PR or none",
            "ready to merge: not one held by its `after` field; a `cos watch` PR while its PR doc reads it "
            "approved or needing no review, green and mergeable at a head not yet decided, and at least one "
            "`cos watch` subscriber has not declined it, as watch:ready:<o/r#n>; a PR only pushed is not listed",
            "a ready PR whose task has a check or brief is stalled, `not verified at <sha7>: <its first reason>`, "
            "while `cos evidence` refuses its head; any ready PR, as `its task changed while it was read`, when its "
            "task's stored pr changed or it ended between the board's read and ledger show, or its fields changed "
            "while either read gives it a check or brief; a ready PR carries the UNASKED rules of the review "
            "`cos evidence` counts, `deletes data` first, and its labels (`cos help evidence`), which end its ask, "
            "each after `; `, past the cut that keeps an ask short, and follow the rules in the merge question",
            "each line: rank, id (<ledger>:<kind>:<task or #n>, the id `cos decide` takes), age, task, PR, the ask",
            "reads the ledgers, Rex and, in one read, this machine's wakes.db: each task's PR as cos serve's loop "
            "last read it, and the `cos watch` PRs; when wakes.db cannot be read, the ready, stalled and `cos watch` "
            "items are left out, a `cos queue: wakes.db not read: ...` line names why and it exits 1; no gh call; "
            "plain and `--json` write nothing; the solo ledger is not read",
            "`--next` shows one item at a time: the first in full (task, PR, its status and diff, the whole ask, its "
            "options with the recommended one first), then one keystroke: 1-9 approves with that option, Enter with "
            "the recommended one, `a` approves (a ready PR after a `y`; one its chief sent back, held, never), `r` "
            "rejects and `n` notes (each asks its reason), `/` types a reason first, `s` skips the item for this run, "
            "`q` quits",
            "`--next` decides through the same code as `cos decide`, then shows the next item; it keeps nothing but "
            "its skips, so a rerun starts at the first open item; it refuses inside an agent, as `cos decide` does",
            "`--serve` opens the same queue as a page on 127.0.0.1 for batch review (j/k move, `a` approve, which "
            "asks before it merges a ready PR, `r` reject, `n` note, 1-9 an ask's option, a reason box; light and "
            "dark, phone width), each item with its PR's status and diff summary; `v` switches to a board of every "
            "open task across ledgers: needs you, lead working, waiting, done (24h); "
            "its decisions go through the same code as `cos decide`",
            "`--serve`: every request needs the random token printed in its URL and a local Host; a decision also "
            "needs a local Origin and a JSON body, else 403; a decision carries the head sha the page showed, and is "
            "refused (409, nothing recorded) when the item's head has moved since",
            "a ready item carries `media`, the captures its lead's evidence file lists at the PR head "
            "(`captures: [{path, kind: still|clip, sha}]`, under `.cos/captures/`, at most 4 stills and 1 clip), "
            "with absolute paths; `--serve` shows them as a thumbnail and a play control on the row and serves "
            "only a path its last item list named, behind the same token and Host checks")),
        ("watches", "[--json] [--serve]", "every PR cos watches, its owner and its wakes", "r",
         ("watches [--json]", "watches --serve [--port N]"), (
            "one row per PR, and why: a ledger task, or a subscriber in its PR doc, or its branch's doc before the "
            "PR opens (how it subscribed, from `cos watch` or a push), from one read of this machine's wakes.db; it "
            "marks the owner, shows each subscriber's subscription status, session liveness and the pending wake",
            "a wakes.db that cannot be read leaves those rows out, sets the JSON `wakes` field to "
            "`unread: <reason>` and exits 1, as any failed read does",
            "each watcher's session: conversation, Reason address, live, gone or unknown (from "
            "`rex-agents status --all` for a lead's pane and `reason-network who` for the conversation; a failed "
            "read is unknown, never an error), worktree",
            "the PR's checks, review, mergeable, flags and threads from its PR doc's last read (none before the "
            "first read); the last push; the last WAKE in wakes.jsonl and its outcome, and open alerts, both left "
            "by earlier builds",
            "a row is flagged when a session woken for its PR, open or unread, is gone or unknown, or is a lead whose "
            "pane is live with no Reason session, and `never read` or `not read <age>` when a ledger task or a "
            "subscriber that has not declined follows it and its PR doc's last read is missing or two polls "
            "(COS_POLL_S, 330 s) old (an earlier build's lifecycle-only read that found it merged or closed ends "
            "it, as any read does); "
            "a pushed branch with no PR wakes no one, so its row is never flagged; a PR its doc holds ended is left "
            "out; no gh call, no write",
            "claim files, the heartbeat's old watch: marks and its old .sessions/pr-state.json and "
            ".sessions/wakes.jsonl are not read",
            "`--serve` opens the same rows as a read-only page on 127.0.0.1, flagged rows first, with a feed of "
            "events newest first (wakes and outcomes from every wakes.jsonl and the inbox items cos opened as "
            "heartbeat, both left by earlier builds), filtered by PR; it "
            "refreshes every COS_POLL_S seconds (330) and on its button",
            "`--serve`: every request needs the random token printed in its URL and a local Host, else 403; it "
            "takes no POST")),
        ("pr", "<lead|number|PR url>", "print one PR's live state", "rL", ("pr <lead|number|PR url>",), (
            "head, mergeable, checks, review, open threads, ledger fields and flags from one GraphQL call, derived "
            "with what this machine's wakes.db keeps of the PR as the wakes loop derives its own: comments an ack "
            "answered show as `comments acked: <reason>` and set no flag; a wakes.db that does not read it says so "
            "on stderr and applies none",
            "a PR URL works without LEDGER_DIR; a lead or a number is looked up in the ledger")),
        ("directory", "[target]", "find a task, PR or lead from recorded ownership", "r",
         ("directory [target] [--all] [--archive] [--json]",), (
            "task and PR owners and assignment history, from local records, with addresses resolved through Reason",
            "`cos directory <PR url>` names its owner; the target is a task ID, a lead name or a PR URL",
            "`--all` searches every ledger; `--archive` shows only PRs last confirmed closed or merged",
            "it also lists the subscribers of the matched PRs' docs in this machine's wakes.db (all of them with no "
            "target), the owner marked; a wakes.db that cannot be read shows as an error naming the file and its "
            "cause, leaves each PR's status `unavailable` and leaves the exit status alone")),
    )),
    ("STEER", (
        ("decide", "<id> approve|reject|note",
         "record your decision on a queue item, then act",
         "w", ("decide <id> approve|reject|note [--reason <text>]",), (
            "a ready PR held by its after= field (its question names the task it waits for) takes no approve until "
            "that task's PR has merged",
            '`cos decide <id> reject --reason "<why>"`: the id comes from `cos queue`; `reject` and `note` need '
            "`--reason`; an id not in the queue now is refused and nothing is written",
            "records your decision as a decision event in the item's ledger (`ledger decide`: item, verdict, reason, "
            "PR head sha, time, by: human), then acts: an ask is answered with the verdict and reason; a ready PR's "
            "approve merges it first, as the repo owner's gh login when gh holds one, else gh's current one, with the "
            "repo's default merge method and only "
            "at the head the item shows (--match-head-commit; a failed merge records nothing); a stalled PR's "
            "approve prints the PR to merge on GitHub",
            "every approve or reject of an ask, a ready PR or a stalled PR then tells the asker in one line (the "
            "item, the verdict, the option's text, the reason; a PR's reject asks for changes): an ask's asker is "
            "its task's lead, or the ledger's chief (from chief.json's live process) for a task-less ask, and a "
            "PR's is its task's lead; a ready PR's approve with no reason tells no one, since the PR's end notice "
            "tells its lead it merged",
            "the same `ledger decide` write files that line as an inbox item for the asker, keyed "
            "decision:<id>#<seq>; `cos decide` sends it to the asker's live session over Reason, else reopens a gone "
            "lead with it, and closes the item once it arrives",
            "an answer that can no longer help (the lead's task ended, its PR merged or closed) closes its item "
            "undelivered and says so; an asker it cannot reach keeps the item, `cos board` shows it, and "
            "`cos decide` exits 1 so you tell it",
            "`cos decide`, `cos queue --next` and `cos queue --serve` first retry each such item an earlier run left "
            "open, a crash between the record and the send included; a send holds the ledger's deliver.lock and "
            "goes only while its item is open, so two runs never send it at once, but one whose item then fails to "
            "close goes again",
            "one approve or reject per item and PR head (`ledger decide` refuses a second under its lock), and either "
            "drops the PR from the queue until its head moves; a waiting prompt is recorded only and its pane "
            "printed (it never answers a prompt); `note` records only",
            "a watch:ready: item writes no ledger: its approve merges the same way, then every verdict is recorded in "
            "the PR's doc in this machine's wakes.db (a wakes.db that cannot be written records nothing and exits 1), "
            "once per head (one approve or reject, each distinct note; a repeat changes nothing) "
            "and a reject's reason goes to the owner, else the next active subscriber (each while still active, at "
            "the address Reason resolves, else the one its PR doc holds then); with none reached and that recorded it "
            "exits 1 so you tell it, and when that record fails it exits 1 naming the cause, and the loop tries it "
            "again 10 minutes on; when wakes.db fails after the reject is recorded and before it went, it exits 1 "
            "naming the cause, and cos serve's loop sends it 10 minutes on; when the record of who was told fails "
            "after it went, it exits 1 naming who and the cause, and the loop sends it again 10 minutes on; when a "
            "pass took the reject while it waited and the PR's doc keeps its record no more, it exits 1 saying who "
            "was told is unknown, and sends nothing",
            "only the human decides: it refuses unless you run it in your own terminal (README's Only the human "
            "decides)")),
        ("watch", "<PR url> [--take]", "have the wakes loop wake this session for its PR", "w",
         ("watch <PR url> [--take]",), (
            "run it from the agent session that owns the PR: it needs no chief",
            "subscribes this session (conversation, Reason address, cwd and Rex pane) to the PR in this machine's "
            "wakes.db, after any session already there; the wakes loop (`cos help wakes`) wakes it when the PR needs "
            "work, and reads a PR it has not read yet, or one that ended, at its next pass; "
            "`--take` puts it first and makes it the owner",
            "refused for a session that declined the PR, until `--take`; exits 1 with the reason when wakes.db "
            "cannot be written")),
        ("unwatch", "<PR url>", "decline the PR's wakes for this session", "w", ("unwatch <PR url>",), (
            "for good: this session's later pushes and watches leave it declined, until `cos watch --take`",
            "outside an agent session it declines every subscriber, those still on the PR's pushed branch too (one "
            "gh read finds the branch)",
            "exits 1 with the reason when wakes.db cannot be written or that read fails (README's Who gets a WAKE)")),
        ("ack", "[--ask] <PR url> <reason>", "answer this session's wake with no push", "w",
         ("ack [--ask] <PR url> <reason>",), (
            "run it from the session a WAKE reached when the wake needs no push: a review with nothing to fix, a check "
            "main fails too, a thread that waits on your human",
            "it answers the wake in this machine's wakes.db; the reason is every word after the URL",
            "the ack timer then marks no session `no ack` and pops nobody up; the session stays the owner, and the "
            "same state does not wake it again, a new one does",
            "it answers the PR comments and review bodies the wake named, at that head: they set no `pr-comments` "
            "flag, so a PR flagged by them alone reads ready once review, checks and mergeable allow; a later "
            "comment, a new head or any other flag still counts, and a wake with other flags beside them comes once "
            "more with those alone, unless the PR still keeps a delivery of that state's wake (its last 20)",
            "`--ask` also pops your human up once with the reason as its question and the session's resume line",
            "exits 1 when this session holds no delivered wake on the PR, or wakes.db cannot be written, and "
            "outside an agent session, where it sends nothing (README's Answering without a push); with `--ask` "
            "also when the pop-up could not be tried or its outcome cannot be recorded, which cos serve's loop then "
            "pops up 10 minutes on")),
        ("flag", '<ledger|repo> "<issue>"', "file a defect in another repo's chief's inbox and ring that chief", "w",
         ('flag <ledger|repo> "<issue>" [--evidence <path>]... [--key <key>]',), (
            "from any agent on this machine, for a defect it found in another repo's code, cos's own included",
            "the target: a ledger's name under the state root, `cos-<target>`, a directory (the ledger whose chief's "
            "chief.json cwd shares its main checkout) or owner/repo or a GitHub URL (the one whose chief's origin "
            "it is); several or none is refused (exit 2), since a ledger lives on its chief's machine",
            "files `ledger ask - --to driver --as flag --ring` there, an open inbox item naming you (ledger, LEDGER_AS, "
            "conversation, repo, branch, commit) and each evidence path, keyed by `--key`, else flag:<hash of the "
            "ledger and the issue>: the same issue flagged again, by anyone, finds the open item and rings no one",
            "a new item rings the ledger's live chief at its current Reason address (review_queue.ring_item), never "
            "a session name; with none reached it prints the lines `cos tell` does, and each `cos watchdog --auto` "
            "pass rings that chief with it until one is reached, once",
            "exits 1 when the ledger refuses the write")),
        ("handoff", "<brief> | --where <name>", "hand a thread's brief to its repo's chief as a request and ring that "
         "chief", "w",
         ("handoff <brief> [--repo <dir>] [--evidence <path>]...", "handoff --where <name> [--repo <dir>]"), (
            "from a session outside any lead (a thread), once your human asked for the hand-off: the command cannot "
            "tell whether they did, so the handoff skill carries that rule",
            "the ledger: the one whose chief.json cwd shares --repo's main checkout (default: the current directory), "
            "as `cos flag` resolves a directory, whatever LEDGER_DIR says, one whose chief `cos chief` registered "
            "before its first write included",
            "`--where <name>` prints where to write first, `<ledger>/briefs/<name>.md` and "
            "`<ledger>/briefs/evidence/<name>/`, then spec.py's template of a brief, and writes nothing; it refuses a "
            "name whose brief exists, so no thread writes over another's, and an evidence folder that, made real, lies "
            "outside `<ledger>/briefs/` (a link to a scratchpad)",
            "refused before any write: --repo that is no git repo or whose main checkout git cannot read, a repo "
            "several ledgers share, a brief or evidence path that is missing, holds a newline or no UTF-8 or, made "
            "real, lies outside `<ledger>/briefs/`, a brief in a subfolder of it or not named `*.md` (its stem keys "
            "the request), evidence with no folder, where the chief and you write answers (default: "
            "`<ledger>/briefs/evidence/<brief stem>/` when it exists), and a brief out of spec.py's shape, with "
            "spec.py's lines and template",
            "runs `cos overlap`'s lookup on the brief's `files:` line against every open task, one started from this "
            "brief included, and prints each hit as `overlap: <line>`; a hit "
            "never refuses, since the chief answers it at `cos start`, and a lookup that fails goes into the request",
            "files `ledger request --as handoff --key handoff:<brief stem>` (`handoff#<hash>` for a stem past 112 characters or holding a character no key can) naming the brief, its evidence, you (as "
            "`cos flag` names a sender) and the overlap lines; a second run finds that request and rings no one",
            "a new request rings the ledger's live chief at its current Reason address (review_queue.send_chief); "
            "with none it waits on the ledger's board for the chief's next start",
            "exits 0 filed or found, 1 when the ledger refuses the write, 2 refused, 3 when the repo has no ledger on "
            "this machine: then build the change in this session")),
        ("tell", '"<message>"', "send a lead's message to its ledger's inbox and live chief", "wL",
         ('tell "<message>"',), (
            "a lead's every `DONE:`, `FAILED:` and `QUESTION:`, from its own shell: files `ledger ask - "
            "\"$LEDGER_AS: <message>\" --to driver --ring`, which stays open after the lead's task ends",
            "then rings the ledger's live chief at its current Reason address, as `cos flag` does, so a chief that "
            "restarted under a new address still gets it, and Reason names the lead as the sender (a retry that "
            "`cos serve` runs does not come from the lead)",
            "prints `no live chief reached` when no chief took it, a send Reason only queued for an offline chief "
            "included, `Reason failed` when Reason could not be read or its send failed, or `ledger show #<n> "
            "failed`, then `so the next cos watchdog --auto pass that reads this ledger rings its chief`: each such "
            "pass rings the chief with it until one is reached, once; the lead terms then also send it to the human",
            "`rang its chief, but ledger rung <n> failed` means the chief got it and the next pass may send it again",
            "exits 1 when the ledger refuses the item, 2 with no message or no LEDGER_DIR and LEDGER_AS")),
        ("claim-hook", "[--harness <kind>]", "subscribe this session to each branch it pushes", "w",
         ("claim-hook [--harness claude-code|codex|antigravity]",), (
            "a Claude Code PostToolUse hook on Bash, which writes the push to its branch's row in wakes.db, not a "
            "command to type: the README has the "
            "settings; "
            "`--harness` names the harness whose payload it reads, as the hooks `cos chief` and `cos start` pass do",
            "as a PreToolUse hook it denies `gh pr merge`, a merge API call and production deploys in an agent "
            "session: the human merges (cos queue; README's Harnesses)",
            "it denies a pattern kill too (`pkill`, `killall`, a `kill` in a command that runs `pgrep`, `pidof` or "
            "`ps`, a `kill` of pid -1 or 0): every agent session's command line carries cos's terms, so one matches "
            "them all",
            "the branch's PR then wakes this session first (README's Who gets a WAKE); not for a non-GitHub remote "
            "or the default branch",
            "as a SessionEnd hook it takes the session off its PRs and hands a wake it holds on, which the wakes "
            "loop's next pass offers; as a SessionStart resume hook it puts it back and prints a wake it missed; "
            "both through wakes.db, with no network call, beside the end record below and a chief's chief.json",
            "SessionEnd records a clean end in .sessions/ended/<conversation> (its reason; a hangup's `other`, from a "
            "closed or killed pane, is not clean), which the next SessionStart removes, so `cos revive` "
            "never resumes it",
            "as a Stop hook it records each wake the session leaves unanswered in .sessions/stops.jsonl, and with "
            "`cos machine --write --stop-gate block` on this machine refuses that stop once ("
            "README's Stop gate)",
            "as the asker's AskUserQuestion hooks it lets a cos question through only as `cos asker --wait` gave it "
            "and records your answers; in any other session it denies a cos question (README's The asker)",
            "a cos question it denies in a session started as the asker (COS_ROLE=asker) that it cannot confirm is "
            "the process <ledger>/asker.json records files one open inbox item for the chief per conversation, "
            "naming why (`ledger ask --as asker`, keyed `asker-unowned:<conversation>`), rung when new, since that "
            "session's decisions do not reach you",
            "when wakes.db cannot be opened or stays locked past the hook's budget (SessionEnd's 0.8 s, else 5 s) it "
            "appends one line naming the file and the cause to .sessions/hook.log and exits 0, and when it "
            "raises it appends the traceback there and exits 0")),
        ("asker", "[--wait]", "the session that puts your decisions to you, on your phone too", "wL",
         ("asker [--wait]",), (
            "opened by `cos chief` in Rex on the chief's right, a third of its tab, when it starts a chief; once it "
            "exits, nothing reopens it: run `cd <chief.json's cwd> && env CLAUDE_CONFIG_DIR=<chief.json's config> "
            "COS_STATE=<the chief's state root> LEDGER_DIR=<ledger> cos asker` (`env -u CLAUDE_CONFIG_DIR` for a "
            "null config) in a Rex pane beside the chief, so it runs on the chief's account; `cos chief` moves a "
            "live asker on another account to its own: a Claude Code session "
            "on Haiku with Remote Control on, named `<ledger> decisions`, so you answer from the Claude app too; it "
            "loads its own prompt in place of Claude Code's, no user, project or local settings file or their plugins, "
            "no MCP server, skill or memory, and of the tools Bash and AskUserQuestion alone; `disableAgentView` "
            "keeps ← and /background from moving it to the background, where Claude Code 2.1.337 would fork a copy "
            "whose dialogs cos claim-hook refuses",
            "one per ledger: <ledger>/asker.json records its pid and start time, conversation, Rex pane and directory; "
            "a second is refused while that process runs, saying where it runs; a session started as the asker that "
            "is not that process has its cos questions refused, and the chief gets one inbox item per such "
            "conversation (cos help claim-hook)",
            "it asks one decision at a time (an ask, or a ready PR not held) in Claude Code's question dialog, with "
            "no timeout; the chief never asks and never waits on you (README's The asker)",
            "`--wait`, run by the asker itself, blocks until a decision waits that it has not asked, then prints its "
            "question; it stats events.jsonl every 2 s and reads wakes.db at most once a minute, with no model turn")),
    )),
    ("FINISH", (
        ("verify", "[<task>]", "run a lead's check on its HEAD merged onto the default branch and record the verdict",
         "wL",
         ("verify [<task>]",), (
            "runs the task's `check` field as `bash -o pipefail -c \"<check>\"` from the checkout's root, stdin "
            "/dev/null, by default $LEDGER_AS's, on its worktree's HEAD "
            "merged onto the tip of origin's default branch, fetched as the base, checked out under "
            "<state root>/verify/work/; a merge that conflicts fails with no check run; refuses a done or dropped "
            "task, a request or the chief's own task, one with no check field, and a dirty worktree: commit first",
            "a check that exits non-zero, moves HEAD, changes tracked files or leaves a HEAD git cannot read fails",
            "once the check passes, each criterion's `command` in the lead's evidence file (its `evidence` field), "
            "written at the head, runs there in order, the same way, ended past 600 s, but one equal to the check, "
            "which takes its run, and one marked `run: false`; a proof fails as `proof <n> (<criterion>): <why>` as "
            "the check would or past 600 s, one naming the lead's worktree unrun, and none runs after one that moved "
            "HEAD or changed tracked files",
            "a passing proof with `tests`, each a repo-relative path the PR changes, runs again on the merge-base with "
            "the head's version of them alone laid over, and fails unless it exits there other than 0, 126 or 127 "
            "within 600 s",
            "on a task `cos start` set `evidence_shape=2` on, no `evidence` field, an evidence file it cannot read or "
            "of a shape `cos evidence` refuses, or one at another sha fails as `evidence: <the problem>`",
            "writes <state root>/verify/<sha>.json (and its log, <sha>.<attempt>.log), the verdict `cos evidence` and "
            "`cos queue` read at the PR head, with each proof's exit, output tail and wall seconds, at the head and on "
            "the base, and `wall_s` for the whole run (README's Local check)",
            "prints `verify: pass|fail at <sha7> in <n>s: <record>` and each reason, then, when the task's PR head is "
            "that sha, posts the verdict as `cos evidence` does; exits 0 on a pass, 1 on a fail, 2 when it refuses")),
        ("evidence", "<task>",
         "check a lead's evidence file against its PR head",
         "wL", ("evidence <task>",), (
            "run it before you approve: it fails on a stale SHA, a check with no passing `cos verify` record at the "
            "PR head, no red-green proof or no review place",
            "each criterion is `{criterion, command, tests}` (`tests` optional), a proof `cos verify` runs, or "
            "`{criterion, command, run: false, claimed: {exit, tail}}`, one it cannot run, with the lead's exit and "
            "output; else it fails as `<file> lacks pr, sha, criteria[...], assumptions or open_risks`; on a task `cos "
            "start` did not set `evidence_shape=2` on, the older `{criterion, command, exit_code, output_tail, pass}` "
            "reads as claimed, and one whose pass is false fails as `fails: <criterion> (exit <exit_code>): <command>`",
            "on a pass it prints `ok <task>: <n> criteria at <sha> (<r> run, <g> red-green, <c> on the lead's word)`, "
            "naming only the parts not 0, and after the verify line `ran: <criterion>: <command>` per proof, or "
            "`red-green: <criterion>: exit 0 at the head, exit <code> on the base: <command>`",
            "after the rules it prints the labels `cos queue` shows: `1 criterion on the lead's word: <criterion>` or "
            "`<k> criteria on the lead's word: <c1>; <c2>` for each criterion marked `run: false`, or each on a task "
            "with no check; `red-green: none, <reason>` when the brief's reason stands in for a proof; and `red-green: "
            "not required: <task> was started before cos ran proofs` on an older task with a brief and a check and no "
            "red-green proof",
            "on a task with a brief and a check it fails as `red-green: no proof went red on the base and green at the "
            "head; ...` unless one did or a line `red-green: none, <reason>` under the brief's `## Done criteria` "
            "gives the reason; an older task needs neither",
            "on a task with a brief, its rules are the rows `cos teammate ask` logged from the `## Rules` section (the "
            "format `cos help teammate` gives) of the answer it counts as the independent review; on a pass it prints "
            "`rules: <n> asked, <m> unasked`, then `unasked: <id>: <rule>`, or `unasked: <id> (deletes data): <rule>`, "
            "per UNASKED rule; a counted answer that logged none fails as `rules: ask <teammate> --thread <thread> per "
            "cos help teammate (new thread: full review, add to consults) to end its answer with <<<cos-rules>>>, "
            "## Rules, ## Writers, ## Deleting paths and <<<end-cos-rules>>>; its answer at <sha7> parsed none: "
            "<why>`; with the chief's waiver and no such rows it prints `unverified: rules: review waived`; a "
            "task with no brief prints `unverified: rules: <task> has no brief` and does not fail; the evidence "
            "file's `rules`, if any, is not read",
            "on a pass it prints the places to review first and what the lead left unproven",
            "with a `check` field it fails unless `cos verify`'s record at the PR head "
            "(<state root>/verify/<head>.json) passed that command and ran the file's criteria, and prints `verify: "
            "<cmd> passed at <sha7> (<record>)` after `ok` (README's Local check)",
            "each entry of the evidence file's optional `consults` list, {teammate, thread, question, outcome}, prints "
            "`consult: <teammate> <thread>: <outcome>`, or `unverified: consult: <teammate> <thread>: <outcome> (no "
            "answer to <task> on that thread in this machine's teammate log)` when that teammate's requests.jsonl "
            "here has no answer on that thread logged from the task (`<task> via <sender>` for a teammate hosted "
            "here), so a lead cannot cite another lead's thread (a teammate on another machine logs there); a "
            "malformed list fails",
            "it fails without an independent review: a consult of a reviewer (a teammate named reviewer or "
            "reviewer-<x>) whose answer that log holds from the task, by another model family (claude, gpt or gemini) "
            "than the task's `model`, else its `harness`'s, at the PR head or at an earlier commit whose diff on the "
            "PR's base commit has the head's `git patch-id --verbatim`, not empty, neither diff holding a NUL "
            "(README's Independent review), the latest such answer by its log time counting, printed as "
            "`independent review: <teammate> <thread> (<model>) at <sha7>`; git failing on that judgment fails as "
            "`independent review: could not judge the answer at <sha7>: <why>`, and on a task with a brief no earlier "
            "answer counts past one it could not judge, while on one without, an earlier answer at the head still does",
            "or the chief's waiver, `ledger set <task> review_waived=\"<reason>\"`, printed as `review waived by "
            "driver: <reason>`; a waiver an actor other than driver set last, or a blank one, fails",
            "it refuses the chief's own task (`not a lead's task`) and a request, and needs the fields pr, worktree "
            "and evidence; it reads the evidence file once, judging every field from that read; `cos queue` stalls a "
            "ready PR on the same verdict (verify.judge)",
            "it posts its verdict as the PR head's commit status `cos`, `success` or `failure`, described in one line "
            "(as `check ok · 1 red-green · 1 run · review gpt`, or `failed: <the first problem>`), once per verdict, "
            "repo and head, in a repo whose owner is a login `gh auth status` lists here; it prints `status: posted "
            "<state>: <description>` or `status: not posted: <why>`, as `gh auth status failed: <why>` in any repo, "
            "changing neither the verdict nor the exit; only in a repo whose owner is no login listed, and from `cos "
            "queue`, nothing posts or prints")),
        ("audit", "<task|transcript.jsonl> <skill>...", "which named skills a lead ran, from its transcripts here",
         "rL", ("audit <task | transcript.jsonl> <skill>...",), (
            "reads the task's lead conversation and its subagents' "
            "transcripts",
            "per skill, each signal and its file:line: a Skill call naming it, a Read of (or a Bash command naming) "
            "a path ending <name>/SKILL.md, or an Agent call to the "
            "agent it spawns (comment-sicko for no-comments); else `none`",
            "a signal shows what the session did, not that it followed the skill",
            "exits 1 when a named skill has no signal, so a caller can gate on it, 2 when the transcript is not on "
            "this machine")),
        ("close", "<task>", "close a lead whose PR merged or closed", "wL", ("close <task>",), (
            "the wakes loop (`cos help wakes`) runs it right after the lead's end notice when the lead's pane, as "
            "`cos board` reads it, does not read working; for a working, hung or unreadable pane deliver "
            "answers busy and is asked again every 60 s until COS_ACK_MIN minutes (15) after the notice, when it runs whatever the pane "
            "reads (README's Auto-close)",
            "sets the task done for a merge, dropped for a close; refuses an open PR, or a dirty worktree with the `ledger ask` that hands it to the human, and when "
            "the owner has more than one live worker named for the lead",
            "stops what is left of the lead, TERM then KILL, never its own caller: its Claude Code process (the "
            "registry entry, <config>/sessions/<pid>.json, that names the task's lead_conversation or a cwd in its "
            "worktree) with every descendant, read before its pane closes; each process whose cwd is in the "
            "worktree; and each whose cwd or command line names the lead's scratchpad, "
            "<tmp>/claude-<uid>/<project>/<sessionId>",
            "each signal goes only to a pid ps shows, just before, with the start it was found with",
            "on a done or dropped task it only stops those, by the worktree only once that folder is gone, leaving the "
            "state, and says when nothing runs",
            "safe to run again after a close that failed halfway: a worktree already gone is skipped")),
        ("revive", "[--all] [--dry-run]", "reopen the leads a Rex kill or restart halted", "wL",
         ("revive [--all] [--dry-run]",), (
            "`cos revive --dry-run` shows what it would reopen; `--all` covers every ledger but the solo one",
            "it closes each husk pane (Rex restores a pane with its label but a fresh shell, which reads as live), "
            "resumes each gone lead as its task's owner, and names a lost conversation's `cos start --recover` line",
            "a lead reopens in its playground, Rex session <ledger>-leads: a tab with room, else a new one",
            "it skips, naming why, each lead the resume guard refuses (README's Revive on demand): a PR merged or "
            "closed (it prints the cos close line), a clean exit, a session running elsewhere on Reason, a task and "
            "rex-agents record naming different conversations",
            "it fails a lead whose PR or Reason cannot be read; one whose recorded model is retired, asking you which "
            "harness to relaunch it on; and one whose rex-agents record runs another model or effort than its "
            "task's, naming its `cos start --recover` line; it closes the last two's husk panes so that relaunch "
            "finds no live worker (README's Model limits)",
            "a lead killed before it wrote a transcript is a lost conversation: `--dry-run` prints the `husk: rex "
            "--autostart=false block close ...` line for its restored pane; run it, then `cos start --recover <task>` "
            "from the chief that owns the task, since that refuses a lead rex-agents still lists",
            "exits 1 when any action failed; no periodic sweep runs it: a PR wake resumes the gone lead it is for "
            "(README's Revive on demand), and any other lead that died stays down until you or the chief run it")),
        ("restart-stale", "[--dry-run] [--name <worker>] | --auto", "move idle agent sessions onto the installed Claude Code",
         "wL", ("restart-stale [--dry-run] [--name <worker>]", "restart-stale --auto"), (
            "a rex-agents worker on this machine whose Claude Code is older than the version ~/.local/bin/claude links "
            "to, and idle 120 s, gets /restart typed into its prompt: same process, pane and conversation, on the "
            "installed version (README's Stale sessions)",
            "`--dry-run` says what it would do and types nothing; `--name` takes one worker",
            "leads run without Remote Control, which /restart refuses: a worker with it attached by hand "
            "(/remote-control in its pane), or whose folder is gone, gets no key",
            "a stale chief in a Rex pane, idle 120 s, exits and comes back with `cos chief --resume` typed into its "
            "pane's shell, its Remote Control back by itself on the same link; a failure pops you up with that line",
            "a busy, shell or waiting session waits",
            "a worker it cannot restart is reported once per session and installed version to its task's chief, else "
            "to you; a hung background shell is named, with its age",
            "`--auto`, which `cos serve` runs each minute on every machine unless "
            "`cos machine --write --auto-restart off` or COS_AUTO_RESTART=0 in its environment, makes the same pass "
            "over every worker, at most 3 tries per session and installed version, 10 minutes apart on any version; "
            "<state root>/.sessions/restarts.json is its record",
            "each pass first acts on the `cos restart-me` requests, and leaves a session that has one to it")),
        ("restart-me", '[--force] ["<note>"] | --fresh "<handoff>"',
         "have your own Claude Code session restarted in place, then continue from note",
         "w", ('restart-me [--force] ["<note>"]', 'restart-me --fresh "<handoff>"'), (
            "run it as a tool call from a Claude Code session in a Rex pane, then end your turn: once the session "
            "has been idle 5 s, "
            "the next `cos restart-stale` pass types /restart into its pane, and the pass after sends `cos: restarted "
            "onto <version>; continue: <note>` over Reason, never into the prompt; a chief is exited and resumed with "
            "that line as its first prompt instead",
            "the same process, pane and conversation, with the installed Claude Code, plugins, skills, settings files "
            "and hook code loaded anew; the appended system prompt (the terms) stays as launched, but a session "
            "`cos chief` or `cos start` launched with `cos terms --hook` is pointed at the installed cos's terms when "
            "they changed (README's Terms reload); a chief too, on any version",
            "the request is <state root>/.sessions/restart-me/<sessionId>.json; a second while one is pending keeps "
            "the first; a prompt that reaches the session first drops it",
            "a lead with Remote Control attached by hand, or whose folder is gone, is not restarted: its chief is told",
            "refused (exit 2), with nothing written, outside a Claude Code session in a Rex pane (Codex and agy have no "
            "in-place restart: it names their command), with `cos machine --write --auto-restart off`, and while "
            "nothing its last restart loaded has changed (README's Restart on request)",
            "`--force` skips that last check, after a change it does not see: a hook script, a skill, a local plugin, "
            "a project's .claude/settings",
            "`--fresh \"<handoff>\"`, a chief's alone (refused elsewhere, and with no handoff), skips it too: the pass "
            "exits the chief and runs `cos chief --fresh` in its pane, a new conversation whose first prompt names the "
            "old one and its transcript, then the handoff; use it at a milestone, with no action in flight; while "
            "another process holds its ledger, the pass types nothing and pops you up naming it",
            "3 failed tries, a launch /restart cannot carry over, or 30 minutes, drop the request and tell the chief "
            "of the task the session leads, else you by pop-up",
            "a keystroke or WAKE landing between the last idle check and the Enter still meets the /restart: "
            "the window is narrowed, not closed")),
        ("watchdog", "[--auto]", "keep each PR task's lead on its wakes, and bring the chief a wake no session takes "
         "or a message whose ring missed it", "w", ("watchdog [--auto]",), (
            "`cos watchdog` prints, for each open task with a PR in every ledger here, the subscribe or the item for "
            "its chief that `--auto` would send, and each inbox item whose ring is pending; it writes and sends "
            "nothing (README's PR tasks)",
            "a task whose PR's doc in this machine's wakes.db does not list its lead (an unseen push) subscribes its "
            "lead; a wakes.db that cannot be read prints `<ledger>: PR checks failed: <cause>` and checks none of "
            "that ledger's PRs this pass; "
            "a PR read open whose flagged wake no live session takes (missed, or a flagged head with its lead's "
            "pane gone and no other active owner; not while the PR reads ready to merge with no flags, which cos "
            "queue holds) files one orphan:<hash> item per wake key for the chief and rings "
            "it until Reason delivers it or finds no live chief (README's PR tasks)",
            "an open inbox item whose ring is pending (`ledger ask --ring`, as `cos tell` and `cos flag` file theirs, "
            "and no live chief reached since) rings the ledger's chief again with its text until one is reached "
            "(`ledger rung`) or the item closes (README's The inbox)",
            "it nudges no lead and tells no one of a quiet lead",
            "`--auto`, which `cos serve` runs each minute on every machine unless "
            "`cos machine --write --auto-watchdog off` or COS_AUTO_WATCHDOG=0 in its environment, keeps its "
            "record in <state root>/.sessions/watchdog.json")),
        ("promises", "[--auto]", "fire each held promise and wait_for whose trigger holds, once, to its chief", "w",
         ("promises [--auto]",), (
            "`cos promises` prints each held promise (a request filed with `ledger request --when`, or given one with "
            "`ledger set <req> when=`) and each task's wait_for, in every ledger here, with each term and whether it "
            "holds now; it writes and sends nothing (README's Promise triggers)",
            "terms, all of which must hold: <task> done or dropped (for a PR, its task), a UTC time passed, "
            "queue<N (cos queue's ready and stalled items), leads<N (open tasks with a lead in the ledger), load<N (this machine's 1-minute load average); "
            "one it cannot read does not hold this pass",
            "`--auto` files one `FIRED` inbox item for the driver, keyed fired:<req> (fired:<task>, for a done wait_for naming `ledger set <task> --if wait_for=<wait_for> --if state=blocked state=active wait_for=`), with `ledger "
            "fire`, which writes it only while the trigger is still due and unfired since it was set, then rings the "
            "ledger's live chief once; with none it waits in the inbox",
            "`--auto` runs in `cos serve` each minute on every machine unless `cos machine --write --auto-promises "
            "off` or COS_AUTO_PROMISES=0 in its environment")),
    )),
    ("RECORDS", (
        ("ledger", "<verb> [args]", "run ledger: the same command as `ledger <verb>`", "wL",
         ("ledger <verb> [args]",), (
            "`cos ledger -h` lists the verbs",
            "without LEDGER_DIR it uses the ledger of the git repo you are in")),
    )),
)
COMMANDS = {entry[0]: entry for _, group in HELP for entry in group}
ENV = """the environment cos reads
  LEDGER_DIR              the ledger a [LEDGER_DIR] command acts on. `cos chief` sets it for its session
                          (default ${XDG_STATE_HOME:-~/.local/state}/cos/cos-<repo dir>). Unset: ledger uses the
                          git repo's own ledger; `cos start` refuses
  LEDGER_AS               who you are in the ledger: `driver` for a lead's parent, the lead's name for a lead
  COS_ROLE, COS_PROFILE   cos sets them for the session it launches, for a statusline or hook to read:
                          COS_ROLE is chief, lead or profile; COS_PROFILE is `lead` for a lead and a
                          `cos profile` session, unset for the chief
  COS_STATE               the state root (default ${XDG_STATE_HOME:-~/.local/state}/cos): the ledgers
                          `cos queue` and `cos board --all` walk, each repo's memory,
                          each teammate's log (teammates/<name>: profile.json, requests.jsonl),
                          and this machine's wakes.db, which a LEDGER_DIR elsewhere does not move
  XDG_CONFIG_HOME        your model limits live in ${XDG_CONFIG_HOME:-~/.config}/cos/limits.json, lead
                          harnesses per repo in leads.json beside it, global
                          teammates in ${XDG_CONFIG_HOME:-~/.config}/cos/teammates
  COS_LEAD_CONFIG         the Claude Code config directory for leads and `cos profile`
                          (default $CLAUDE_CONFIG_DIR, then ~/.claude); `cos start --account` overrides it
  REASON_NETWORK          the reason-network command (default ~/.reason/bin/reason-network)
  REX_SERVER              `cos install-launchd` copies it, with PATH, into the com.0xjgv.cos and cos-doctor jobs
  COS_POLL_S              seconds between the wakes loop's GitHub reads of a PR (330)
  COS_POLL_HOT_S          the same while a PR has checks running, a fresh head or a wake to confirm (60)
  COS_SETTLE_MAX_MIN      minutes a wake waits for its confirming read at most (10)
  COS_ACK_MIN, COS_ACK_S  minutes (15), or seconds, a delivered wake waits for its owner's push or ack
  COS_QUEUE_MAX           `cos start` refuses a new lead while this many PRs (5) wait on you in `cos queue`
  COS_LEADS_MAX           `cos start` refuses a new lead while this many tasks with a lead (5) are open in its ledger
  COS_LOAD_MAX            `cos start` refuses a new lead while the 1-minute load is at or over this much a core (3)
  COS_CHIEF_FORCE         1: `cos chief` starts even while the ledger's recorded chief is live
  COS_HUNG_MIN            minutes with no Rex status update before `cos board` calls a working pane hung (30)
  COS_STALLED_MIN         minutes with no GitHub activity before `cos queue` lists an open PR stalled (120)"""


def tags(marks):
    return ["[read]" if "r" in marks else "[writes]"] + ["[LEDGER_DIR]"] * ("L" in marks)


def usage(name):
    return "usage: cos " + "\n       cos ".join(COMMANDS[name][4])


def wrapped(head, text):
    """head, then text wrapped to 80 columns under it, each later line indented to head's width."""
    return textwrap.wrap(text, 80, initial_indent=head, subsequent_indent=" " * len(head),
                         break_long_words=False, break_on_hyphens=False)


def index():
    width = max(map(len, COMMANDS)) + 2
    lines = ["usage: cos <command> [args]",
             "       cos help <command>   its usage and hints",
             "       cos help env         the environment cos reads",
             "",
             "[read]        reports only, or refreshes its own snapshot",
             "[writes]      changes a ledger, a file, a session or GitHub",
             *wrapped("[LEDGER_DIR]  ", "acts on the ledger $LEDGER_DIR names: run it in a chief's or a lead's shell")]
    for stage, group in HELP:
        lines += ["", stage]
        for name, _, summary, marks, _, _ in group:
            access, *ledger = tags(marks)
            lines += wrapped(f"  {name:<{width}}{access:<10}", "  ".join([summary, *ledger]))
    return "\n".join(lines)


def show_help(args):
    if not args:
        print(index())
    elif args == ["env"]:
        print(ENV)
    elif len(args) == 1 and args[0] in COMMANDS:
        _, _, summary, marks, _, hints = COMMANDS[args[0]]
        print("\n".join([usage(args[0]), "", "  ".join([summary, *tags(marks)]), *(f"  - {hint}" for hint in hints)]))
    else:
        print(f"cos help: no command {' '.join(args)}; `cos help` lists them", file=sys.stderr)
        return 2
    return 0


def run(script, args, invoked_as):
    path = PKG / "bin" / script
    os.environ["COS_INVOKED_AS"] = invoked_as
    os.execv(path, [str(path), *args])


def prompt(args):
    if len(args) not in (1, 3) or args[0] not in PROMPTS or (len(args) == 3 and args[1] != "--chief"):
        print(usage("prompt"), file=sys.stderr)
        return 2
    text = (PKG / "agents" / f"{args[0]}.md").read_text()
    sys.stdout.write(text.replace("CHIEF", args[2]) if len(args) == 3 else text)
    return 0


def memory(args):
    given = args[2::2]
    if args[:1] == ["migrate"] and args[1::2] == ["--config"] * len(given):
        return chief_memory.migrate(repo()[0], given or chief_memory.configs())
    if args[:1] == ["prune"] and len(args) >= 4 and args[-2] == "--why" and args[-1].strip() \
            and "--why" not in args[1:-2]:
        return chief_memory.prune(repo()[0], args[1:-2], args[-1])
    print(usage("memory"), file=sys.stderr)
    return 2


def launch_profile(args):
    if args and (len(args) != 2 or args[0] != "--harness" or not args[1]):
        print(usage("profile"), file=sys.stderr)
        return 2
    try:
        spec = profile_config.resolve(args[1] if args else None, worktree=os.getcwd())
        terms = spec["terms"].replace("PLUGIN", spec["plugin_dir"])
        terms += "".join("\n" + Path(file).read_text() for file in spec["inline"])
        kind = spec["kind"]
        env = os.environ.copy()
        for key in ("LEDGER_AS", "LEDGER_DIR", "REX_AGENTS_RECORD"):
            env.pop(key, None)
        env.update(COS_ROLE="profile", COS_PROFILE="lead")
        teammate_loop.without_shims(env)
        executable = shutil.which(kind, path=env.get("PATH"))
        if executable is None:
            raise profile_config.Error(f"{kind} is required on PATH")
        command = [executable, "--model", spec["model"]]
        if kind == "claude":
            if env.get("COS_LEAD_CONFIG"):
                env["CLAUDE_CONFIG_DIR"] = env["COS_LEAD_CONFIG"]
            command.extend(["--effort", spec["effort"]])
            if spec["permission_mode"]:
                command.extend(["--permission-mode", spec["permission_mode"]])
            command.extend(["--settings", json.dumps(spec["settings"]), f"--append-system-prompt={terms}"])
        else:
            # TOML basic strings follow JSON escaping and also forbid raw DEL.
            instructions = json.dumps(terms, ensure_ascii=False).replace("\x7f", "\\u007f")
            command.extend(["-c", f'model_reasoning_effort="{spec["effort"]}"',
                            "-c", f"developer_instructions={instructions}"])
        os.execvpe(executable, command, env)
    except (profile_config.Error, OSError, ValueError) as e:
        print(f"cos profile: {e}", file=sys.stderr)
        return 1


def teammate(args):
    if args[:1] == ["new"] and len(args) > 1:
        opts, rest = {}, args[2:]
        while rest:
            if rest[0] == "--global" and "--global" not in opts:
                opts["--global"], rest = True, rest[1:]
            elif rest[0] in ("--description", "--harness") and len(rest) > 1 and rest[0] not in opts:
                opts[rest[0]], rest = rest[1], rest[2:]
            else:
                break
        if not rest and ("--description" in opts or args[1] in {p.stem for p in teammate_loop.ROLES.glob("*.md")}):
            return teammate_loop.new(args[1], opts.get("--description"), opts.get("--harness"), "--global" in opts)
    if args[:1] == ["ask"] and len(args) > 2 and profile_config.NAME.fullmatch(args[1]):
        thread, rest = (args[3], args[4:]) if args[2] == "--thread" and len(args) > 3 else (None, args[2:])
        question = " ".join(rest).strip()
        if question:
            return teammate_loop.ask(args[1], question, thread)
    if args == ["host"]:
        return teammate_loop.host()
    if len(args) != 2 or args[0] != "tidy" or not profile_config.NAME.fullmatch(args[1]):
        print(usage("teammate"), file=sys.stderr)
        return 2
    return teammate_loop.tidy(args[1])


# What `cos teammates` prints after the teammates this cwd reaches, so the list alone says how to use one.
HOW_TO_ASK = ('ask one: cos teammate ask <name> "<question>" (one self-contained question; an answer takes minutes, '
              "so run it in the background)\n"
              'follow up: cos teammate ask <name> --thread <id> "<question>" (the id its answer printed, within a day)\n'
              'correct it: cos teammate ask <name> --thread <id> "lesson: <what was wrong> -> <what is right>"')


def teammates(args):
    if args[:1] == ["--report"] and (len(args) == 1 or len(args) == 3 and args[1] == "--since"
                                     and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", args[2])):
        found, rc = teammate_loop.report(args[2] if args[1:] else "")
        for t in found:
            print(json.dumps(t))
        return rc
    if not set(args) <= {"--json", "--all"} or len(set(args)) != len(args):
        print(usage("teammates"), file=sys.stderr)
        return 2
    found, rc = teammate_loop.listing("--all" in args)
    if "--json" in args:
        print(json.dumps(found))
        return rc
    for t in found:
        print(f"{t['name']}: {t['description']}")
        print(f"  scope: {t['scope']}")
        if t["machine"]:
            print(f"  lives on: {t['machine']}")
        if t["account"]:  # role() refuses an account that is no account name, so it prints as it is
            print(f"  account: {t['account']}")
    if found and "--all" not in args:  # --all lists teammates this cwd may not reach
        print(f"\n{HOW_TO_ASK}")
    return rc


def pr(args):
    if len(args) != 1:
        print(usage("pr"), file=sys.stderr)
        return 2
    target, task = args[0], None
    url = _pr(target) or ""
    ledger_dir = os.environ.get("LEDGER_DIR")
    if ledger_dir:
        try:
            done = subprocess.run(["ledger", "board", "--all", "--json"], capture_output=True, text=True, timeout=20)
            tasks = json.loads(done.stdout)["tasks"] if done.returncode == 0 else []
        except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
            tasks = []
        pr_of = lambda t: (t.get("fields") or {}).get("pr") or ""
        if url:
            # The task that recorded the PR as given, else the one task whose PR has its key.
            same = [t for t in tasks if keys.change_key(pr_of(t)) == url]
            found = [t for t in tasks if pr_of(t) == target] or (same if len(same) == 1 else [])
        else:
            found = [t for t in tasks if target in (t.get("id"), t.get("lead"))
                     or (target.isdigit() and pr_of(t).endswith(f"/pull/{target}"))]
        if len(found) > 1 and not url:
            print(f"cos pr: {target} matches {', '.join(t['id'] for t in found)}; pass the PR URL", file=sys.stderr)
            return 2
        if found:
            task, url = found[0], url or pr_of(found[0])
    if not url:
        where = f"no task {target} with a PR in {ledger_dir}" if ledger_dir else "LEDGER_DIR is not set"
        print(f"cos pr: {where}; pass the PR URL", file=sys.stderr)
        return 2
    wakes = _wakes()
    try:
        o = wakes.read().get(("PR", keys.change_key(url))) if keys.is_pr(url) else None
    except wakes.Error as exc:
        o = None
        print(f"cos pr: no stored read, so no ack or no-checks wait applies: {exc}", file=sys.stderr)
    s = change.read([url], {url: prstate.object_prior(o)})[url]
    if s is None:
        print(f"cos pr: gh read of {url} failed", file=sys.stderr)
        return 1
    print(prstate.show(s, task))
    return 0


def _conv():
    return identities.current()


def _wakes():
    """cos/bin/wakes.py, the one reader and writer of this machine's wakes.db, which imports its siblings from there."""
    sys.path.insert(0, str(PKG / "bin"))  # for the siblings a pass's effects import
    from .bin import wakes
    return wakes


def _pr(target):
    """target's PR key: target whole as keys.change_ref reads it, a target with no scheme (<letters>://) that starts with
    github.com/ or www.github.com/ (any case) read with https:// before it; None for a compare key, a URL the parser
    refuses and any other target."""
    if not re.match(r"[A-Za-z]+://", target):
        target = "https://" + target if target.lower().startswith(("github.com/", "www.github.com/")) else ""
    return keys.change_key(target) if keys.is_pr(target) else None


def watch(args):
    url = _pr(args[0]) if args else None
    if len(args) not in (1, 2) or args[1:] not in ([], ["--take"]) or not url:
        print(usage("watch"), file=sys.stderr)
        return 2
    conv, take = _conv(), "--take" in args
    reason = Path(os.environ.get("REASON_NETWORK") or Path.home() / ".reason/bin/reason-network")
    try:
        who = subprocess.run([str(reason), "who", "--json"], capture_output=True, text=True, timeout=20,
                             env=identities.as_conversation(conv) if conv else None).stdout
        address = next(s["address"] for s in json.loads(who)["sessions"] if s.get("is_me"))
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError, StopIteration):
        address = ""
    if not (conv and isinstance(address, str) and address):
        print("cos watch: no Reason session or conversation id for this shell; "
              "run it from the agent session that owns the PR", file=sys.stderr)
        return 1
    # Where the session runs, where the loop's deliver finds it.
    sub = {"conv": conv, "address": address, "worktree": os.getcwd(), "via": "watch",
           "pane": os.environ.get("REX_BLOCK") or "", "cwd": os.path.realpath(os.getcwd())}
    wakes = _wakes()
    try:
        wakes.subscribe(url, sub, take=take)
        doc = wakes.read().get(("PR", url)) or {}
    except wakes.Error as e:
        print(f"cos watch: {e}", file=sys.stderr)
        return 1
    subs = wakes.subscribers(doc)
    if any(s["conv"] == conv and s["status"] == "declined" for s in subs):
        print(f"cos watch: this session declined {url} with cos unwatch; cos watch {url} --take watches it again",
              file=sys.stderr)
        return 1
    first = next(iter(wakes.walk(subs, doc.get("owner"))), {"conv": conv})
    print(f"watching {url}: " + ("this session gets its wakes" if first["conv"] == conv else
                                f"{first.get('address') or first['conv']} gets its wakes first, this session when "
                                "it does not answer; --take puts this session first"))
    return 0


def unwatch(args):
    url = _pr(args[0]) if len(args) == 1 else None
    if not url:
        print(usage("unwatch"), file=sys.stderr)
        return 2
    conv = _conv() or None
    s = None if conv else prstate.state(url)
    if not (conv or s):
        print(f"cos unwatch: gh read of {url} failed, so its pushed branch's subscribers stay; nothing declined",
              file=sys.stderr)
        return 1
    owner, repo, _ = keys.change_ref(url)[1]
    branch = s and f"{(s.get('head_repo') or f'{owner}/{repo}').lower()} {s['branch']}"
    wakes = _wakes()
    try:
        pending = [x["conv"] for x in wakes.subscribers(wakes.read().get(("Branch", branch)) or {})] if branch else []
        changed = [wakes.decline(url, c)["changed"] for c in [*pending, conv]]
    except wakes.Error as e:
        print(f"cos unwatch: {e}", file=sys.stderr)
        return 1
    print(f"declined {url} for {'this session' if conv else 'every subscriber'}: later pushes and watches stay "
          f"declined until cos watch {url} --take" if any(changed) else
          f"cos unwatch: this session already declined {url}" if conv else
          f"cos unwatch: {url} has no active subscriber to decline")
    return 0


def ack(args):
    rest = [a for a in args if a != "--ask"]
    url, reason = (_pr(rest[0]), " ".join(rest[1:]).strip()) if len(rest) > 1 else (None, "")
    if not (url and reason):
        print(usage("ack"), file=sys.stderr)
        return 2
    conv = _conv()
    if not conv:
        print("cos ack: no conversation id for this shell; run it from the agent session the WAKE reached",
              file=sys.stderr)
        return 1
    wakes = _wakes()
    try:
        got = wakes.ack(url, conv, reason, "--ask" in args)
    except wakes.Error as e:
        print(f"cos ack: {e}", file=sys.stderr)
        return 1
    if not got.get("acked"):
        print(f"cos ack: this session holds no delivered wake on {url}, so nothing was acked; most often a newer state "
              "of the PR replaced that wake, and a new WAKE follows if it needs this session", file=sys.stderr)
        return 1
    asked = {True: "; your human got the question",
             False: "; the pop-up to your human failed" + ("" if got.get("unmarked") else ", so ask them another way")
             }.get(got.get("popped"), "")
    print(f"acked the wake on {url}: the same state does not wake this session again{asked}")
    if got.get("unsent"):
        print(f"cos ack: the question did not go to your human ({got['unsent']}), so cos serve's loop pops your human "
              f"up with it {wakes.CLAIM_S // 60} minutes on", file=sys.stderr)
        return 1
    if got.get("unmarked"):
        print(f"cos ack: whether the pop-up went is not recorded ({got['unmarked']}), so cos serve's loop pops your "
              f"human up with the question again {wakes.CLAIM_S // 60} minutes on", file=sys.stderr)
        return 1
    return 0


def update(args):
    if len(args) > 1 or (args and not re.fullmatch(r"v?[0-9]+\.[0-9]+\.[0-9]+", args[0])):
        print(usage("update"), file=sys.stderr)
        return 2
    env = dict(os.environ)
    env.pop("COS_VERSION", None)
    if args:
        env["COS_VERSION"] = "v" + args[0].lstrip("v")
    return subprocess.run(["sh", str(PKG / "install.sh")], env=env).returncode


def _output(*command):
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return (done.stdout + done.stderr).strip() if done.returncode == 0 else None


def _processes():
    """(pid, tty, argv) per process; tty is `??` (Linux `?`) for none."""
    out = _output("ps", "-axww", "-o", "pid=,tty=,command=") or ""
    procs = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0].isdigit():
            procs.append((int(parts[0]), parts[1], parts[2:]))
    return procs


def _loop_problems():
    """What this machine's wakes.db says of the loop (`cos wakes`, which `cos serve` runs each minute), as {key: text}:
    the file unread (wakes); no pass finished, its ("Loop", "pass") stamp, for 2 x COS_POLL_S while a key waits on
    one (loop-lag); and, while the loop passes, each PR or branch whose next read, or a PR whose ack or retry timer or
    an effect it owes (wakes.owed: a send or a close) but a send another process holds the lock of
    (wakes.sent_elsewhere), which the pass leaves to it, was that far past due when the last pass began (its start, else
    its at as an older cos stamped it), so that pass was to run it (loop-stuck:<hash of its kind and key>), a step of it
    failing each pass, the oldest of its deadlines but 0. A key written due at 0, never
    read yet, counts toward the lag alone: the next pass reads it, and it hides no other deadline of its key; a missed
    wake's pop-up, owed at 0 too, counts as its PR's next read. The lag counts by
    serve.uptime(), as _sweep_problems does, from the later of the last pass and cos serve's start (its serve.lock), so
    neither a sleep nor a restart is a lag before the next pass; a stamp from before a boot counts from the boot."""
    wakes = _wakes()
    try:
        docs = wakes.read()
    except wakes.Error as e:
        return {"wakes": f"wakes.db does not read ({e}), so no wake goes out here and each hook logs its write to "
                         ".sessions/hook.log; `cos wakes` runs one pass and names the cause"}
    now, bound = time.time(), 2 * prstate.POLL_S
    dues = {}
    for (kind, key), doc in docs.items():
        pending = doc.get("pending") or {}
        found = [("next read", doc["due"])] if "due" in doc and (kind == "PR" or doc.get("subscribers")) else []
        if kind == "PR" and pending.get("phase") in ("delivered", "retry"):
            found.append((f"{'ack' if pending['phase'] == 'delivered' else 'retry'} timer", pending["due"]))
        if kind == "PR":
            found += [(what, due) for what, due, job in wakes.owed(doc) if due and not wakes.sent_elsewhere(key, job)]
        if kind in ("PR", "Branch") and found:
            dues[(kind, key)] = min(found, key=lambda what: (not what[1], what[1]))  # a 0 only when all are
    stamp, up = docs.get(("Loop", "pass")) or {}, serve_loop.uptime()
    try:
        started = float((profile_config.state_root() / "serve.lock").read_text())
    except (OSError, ValueError):
        started = 0
    at = stamp.get("at")
    began = stamp.get("start", at)
    if up - max(x if isinstance(x, (int, float)) and x <= up else 0 for x in (stamp.get("up"), started)) > bound:
        if not dues:
            return {}
        last = f"its last {prstate.ago(now - at)} ago" if isinstance(at, (int, float)) else "none yet"
        return {"loop-lag": f"the wakes loop finished no pass for 2 x COS_POLL_S ({prstate.ago(bound)}; {last}) while "
                            f"{len(dues)} PR or branch read{'s wait' if len(dues) > 1 else ' waits'}, so no wake goes "
                            "out here: `cos wakes` runs one pass and prints why it stops; `cos serve` runs it each "
                            f"minute, and {KICK} restarts it"}
    return {"loop-stuck:" + hashlib.sha256(f"{kind} {key}".encode()).hexdigest()[:16]: (
        f"{kind} {_shown(key)}: its {what} was due {prstate.ago(now - due)} ago while the wakes loop passes, so a step "
        "of it fails each pass: `cos wakes` prints it, and `cos serve` logs it to ~/.local/state/cos/cos-launchd.log")
        for (kind, key), (what, due) in sorted(dues.items()) if due and began and began - due > bound}


def _reason(*command):
    """reason-network's stdout, or None when it fails."""
    reason = os.environ.get("REASON_NETWORK") or str(Path.home() / ".reason/bin/reason-network")
    try:
        done = subprocess.run([reason, *command], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


# Each agent command's Reason kind, its subcommands that start no session, and its flags that start none: Claude's
# `-p`/`--print` (cos's teammate asks among them); Codex's `-p` is `--profile`, an interactive session.
# A process with no terminal is a daemon (`codex app-server`).
AGENTS = {"claude": ("claude-code", {"mcp"}, {"-p", "--print"}),
          "codex": ("codex", {"exec", "e", "mcp", "mcp-server", "app-server"}, set())}


def _session_problems(procs):
    """Interactive Claude Code and Codex sessions on this machine beyond those Reason Network lists here, as
    {key: text}: cos sends every WAKE over Reason, so a session it does not list cannot be woken."""
    running = {"claude-code": 0, "codex": 0}
    for _, tty, argv in procs:
        kind, subcommands, batch = AGENTS.get(Path(argv[0]).name, (None, set(), set()))
        if kind and not tty.startswith("?") and not set(argv[1:2]) & subcommands and not batch & set(argv):
            running[kind] += 1
    if not any(running.values()):
        return {}
    try:
        who = json.loads(_reason("who", "--json"))
        sessions = [s for s in who["sessions"] if isinstance(s, dict)]
        here = next((s.get("machine") for s in sessions if s.get("is_me") is True), who.get("machine"))
    except (TypeError, ValueError, KeyError, AttributeError):
        return {"reason-who": "reason-network who --json failed, so no agent session here is known to be on "
                              "Reason Network; `reason-network doctor` checks the daemon"}
    short = []
    for kind, count in running.items():
        listed = sum(s.get("machine") == here and s.get("agent") == kind for s in sessions)
        if count > listed:
            short.append(f"{count} {kind} running, {listed} on Reason")
    if not short:
        return {}
    return {"reason-sessions": f"agent sessions here missing from Reason Network ({'; '.join(short)}): cos sends "
                               "every WAKE over Reason, so they cannot be woken; in each session run `/mcp` and "
                               "reconnect reason-network, or restart the session; `reason-network doctor` checks "
                               "the daemon"}


def _notify_to():
    return serve_loop.machine().notify_to()


def _machine_problems(procs):
    """No `reason-network listen --as cos-actions` running, as {key: text}: the human's pop-ups another machine sends
    here (its machine.json's notify names this machine's person) ride to that session, which `cos teammate host`
    runs."""
    if any(Path(argv[0]).name == "reason-network" and argv[1:4] == ["listen", "--as", "cos-actions"]
           for _, _, argv in procs):
        return {}
    return {"cos-actions": ("no `reason-network listen --as cos-actions` runs here, so a pop-up another machine sends "
                            "here does not land: `cos serve` runs it; `cos install-launchd` loads its job, and "
                            f"`launchctl kickstart -k gui/{os.getuid()}/{COS_LABEL}` restarts it")}


def _sweep_problems():
    """The `cos serve` loops late, as one problem {"sweep": text}, since one hung cos serve stalls them all: a loop is
    late when its <state root>/.sweeps/<name> stamp (`serve.stamp`) is older than the deadline it holds by
    `serve.uptime()`, which stops while the machine sleeps and restarts at boot, since a machine asleep or off runs no
    loop. A stamp that holds no deadline and uptime is skipped, and no stamp (cos serve never ran here) is no
    problem."""
    late, now = [], serve_loop.uptime()
    for found in sorted((profile_config.state_root() / ".sweeps").glob("*")):
        try:
            deadline, at = found.read_text().split()
            deadline, at, done = int(deadline), float(at), found.stat().st_mtime
        except (OSError, ValueError):
            continue
        # An uptime past now's means a boot since the stamp: count from the boot.
        if (now - at if at <= now else now) > deadline:
            late.append(f"{found.name} (last pass {time.strftime('%Y-%m-%d %H:%M', time.localtime(done))}, "
                        f"deadline {deadline} s)")
    if not late:
        return {}
    loops = " and ".join([", ".join(late[:-1]), late[-1]] if len(late) > 1 else late)
    return {"sweep": f"cos serve is hung or down here: its loop{'s' if len(late) > 1 else ''} {loops} "
                     f"{'are' if len(late) > 1 else 'is'} late; its log is ~/.local/state/cos/cos-launchd.log; "
                     f"restart it with {KICK}"}


def _pr_problems():
    """What wakes.db (each PR's last read and its subscribers) says about the open tasks' PRs in every ledger here, as
    (problems for a chief, problems for the human): {key: (flag target, text)} for the loop behind on them or on a key
    its reads leave unread (poller-lag, for the cos ledger's chief) and each PR whose flags stand with no push past its
    bound, its lead not waiting on a teammate's answer (stuck:<hash of the PR and head>, for its task's chief), and
    {key: text} for GitHub Actions starting no job on an owner's PRs (ci-blocked:<owner>). None when wakes.db does not
    read, which _loop_problems names: this run read no PR."""
    wakes = _wakes()
    import board
    import effects
    tasks = []
    for ledger in effects.ledgers()[1]:
        found = effects.read_board(dict(os.environ, LEDGER_DIR=ledger))
        for t, *_ in effects.open_rows(found) if found else []:
            if keys.change_key((t.get("fields") or {}).get("pr")):
                tasks.append((ledger, t))
    try:
        objects = wakes.read()
    except wakes.Error:
        return None
    reads, now = [(ledger, t, board.last(objects, t["fields"]["pr"])) for ledger, t in tasks], time.time()
    return {**_poller_lag(reads, objects, now), **_stuck(reads, objects, now)}, _ci_blocked(reads)


def _ci_blocked(reads):
    """One problem per GitHub owner whose open PRs' last reads hold a check GitHub never started for the account's
    billing (prstate.BILLING), keyed ci-blocked:<owner>: the account is the human's to fix, and no lead can."""
    owners = {}
    for _, t, s in reads:
        if (s or {}).get("state") == "OPEN" and prstate.blocked(s):
            url = keys.change_key(s.get("url")) or keys.change_key(t["fields"]["pr"])
            urls = owners.setdefault(keys.change_ref(url)[1][0], [])
            urls += [] if url in urls else [url]
    return {f"ci-blocked:{owner}": (
        f"GitHub Actions starts no job on {owner}'s PRs (CI blocked: billing, \"recent account payments have failed or "
        f"your spending limit needs to be increased\"); {len(urls)} open PR{'s' if len(urls) > 1 else ''} read it, "
        f"first {urls[0]}; cos wakes no lead for it; fix {owner}'s billing on GitHub (Billing & plans) to run CI again")
        for owner, urls in sorted(owners.items())}


def _shown(text):
    """text, which came from outside, on one line: quoted and escaped, as JSON, when it holds a character that is not
    printable (a control or bidirectional format character)."""
    text = str(text)
    return text if text.isprintable() else json.dumps(text)


def _poller_lag(reads, docs, now):
    """The loop behind, as one problem for the cos ledger's chief: each open task's PR read in full but not for two
    COS_POLL_S (prstate.stale), and each PR or pushed branch the loop reads (docs: wakes.read()) whose doc's unread
    says its reads have left it unread that long, one never read included, which no last read shows. It names the
    stalest, quotes the newest failed read of a key the loop reads, with its age and its cause, which is outside text
    and so shown escaped, and says why by the load: over the cores, the machine; else the failure while the loop still
    reads, else the loop. A PR no one has subscribed has no doc and is not counted."""
    late, failed, bound = {}, [], 2 * prstate.POLL_S
    for _, t, s in reads:
        at = prstate.epoch((s or {}).get("read_at") or "")
        if at is not None and prstate.stale(s, now):
            late[keys.change_key(t["fields"]["pr"])] = (at, "was read {} ago")
    tree = _wakes().tree
    for (kind, key), doc in docs.items():
        e = doc.get("unread")
        if kind not in ("PR", "Branch") or "due" not in doc or kind == "Branch" and not doc.get("subscribers") \
                or not isinstance(e, dict):
            continue
        key = key if kind == "PR" else tree(key)
        since, at = prstate.epoch(e.get("since")), prstate.epoch(e.get("at"))
        if at is not None:
            failed.append((at, key, e.get("why")))
        if since is not None and now - since >= bound:
            late.setdefault(key, (since, "has gone unread for {}"))
    if not late:
        return {}
    url, (at, stalest) = min(late.items(), key=lambda read: read[1][0])
    load, cores = _load(), os.cpu_count() or 1
    quote, failing = "", False
    if failed:
        failed_at, key, cause = max(failed, key=lambda f: f[0])
        quote = (f"the loop's last failed read, of {_shown(key)} {prstate.ago(now - failed_at)} ago: "
                 f"{_shown(cause or 'no cause kept')}; ")
        failing = now - failed_at < bound
    why = (f"the machine is overloaded (load {load} on {cores} cores): reads queue behind it; shed load (fewer "
           "leads or checks) first; reads still behind once load is under the cores are the loop's: look for its "
           "lag or a stuck PR (`cos doctor`)" if load >= cores else
           "the loop reads and its reads fail: fix what the failure names (`gh auth status` shows a dead login, and "
           f"a rate limit ends by itself) (load {load} on {cores} cores)" if failing else
           "the loop is not reading them: look for its lag "
           "or a stuck PR (`cos doctor`); with neither, `cos wakes` runs one pass and prints each read or step that "
           f"fails (load {load} on {cores} cores)")
    branches = sum(1 for key in late if prstate.TREE.fullmatch(key))
    counted = ((len(late) - branches, "open PR", "s"), (branches, "pushed branch", "es"))
    what = " and ".join(f"{n} {name}{more if n > 1 else ''}" for n, name, more in counted if n)
    return {"poller-lag": ("cos", (
        f"the wakes loop is behind: {what} unread for two of its reads "
        f"({prstate.ago(2 * prstate.POLL_S)}: 2 × COS_POLL_S {prstate.POLL_S} s) or more; the stalest, {_shown(url)}, "
        f"{stalest.format(prstate.ago(now - at))}; {quote}{why}"))}


def _load():
    """This machine's load average over the last minute."""
    return round(os.getloadavg()[0], 2)


def _check_seconds(sha):
    """The wall seconds of the `cos verify` run at sha (its record's wall_s), else 0."""
    import verify
    wall = (verify.read(sha) or {}).get("wall_s")
    return wall if isinstance(wall, int) and wall > 0 else 0


def _stuck(reads, objects, now):
    """Each open task's PR read open whose flags have stood, with no push since (its subscribers' newest), past two
    COS_POLL_S plus the wall time of the `cos verify` run at its head, as a problem for its ledger's chief naming the
    lead's pane (Rex, read once and only for a stuck PR, as `cos board` reads it) and what to do. A read that is not
    current (prstate.stale) is none: the loop's lag says so, and only a fresh read past the bound confirms the flags.
    Nor is a PR whose lead has a `cos teammate ask` in flight under waiting.WAIT_S: it sits in that ask, as many minutes
    as the teammate's queue takes."""
    wakes = _wakes()
    import board
    import effects
    found, workers = {}, False
    for ledger, t, s in reads:
        since = prstate.epoch((s or {}).get("flags_since") or "")
        if not s or s.get("state") != "OPEN" or not s.get("flags") or since is None or prstate.stale(s, now):
            continue
        url = t["fields"]["pr"]
        pushes = [p["push"]["at"] for p in wakes.subscribers(objects.get(("PR", keys.change_key(url))) or {})
                  if p["push"]]
        check = _check_seconds(s["sha"])
        age, bound = now - max([since, *pushes]), 2 * prstate.POLL_S + check
        if age <= bound or prstate.has_lead(t) and waiting.current(waiting.live(Path(ledger).parent), ledger,
                                                                   t["lead"], now):
            continue
        workers = effects.live_workers() if workers is False else workers
        _, mine = effects.lead_panes(t, workers or [])
        records = effects.pane_records(mine[0]) if len(mine) == 1 else None
        pane = "unknown (Rex did not answer)" if workers is None else "gone (no Rex pane)" if not mine else \
            "up, its state unread" if records is None else board.pane_line(effects.classify(records, now))
        todo = "; ".join(prstate.todo(s))
        do = f"resume the lead (`cos revive`) or reassign {t['id']}, then have it {todo}" if workers is not None \
            and not mine else f"tell the lead to {todo}, then push: it got one WAKE for this head"
        measured = f"plus {check} s, the `cos verify` run at {s['sha'][:7]}" if check else "and no `cos verify` record"
        found[_stuck_key(url, s["sha"])] = (Path(ledger).name, (
            f"PR {url} ({t['id']}) is flagged {'+'.join(s['flags'])} with no push for {prstate.ago(age)}, past its "
            f"bound of {prstate.ago(bound)} (2 reads of {prstate.POLL_S} s {measured}); "
            + (f"lead {t['lead']}'s pane: {pane}; do: {do}" if prstate.has_lead(t) else
               f"no lead, the chief owns it; do: {todo}, then push")))
    return found


def _stuck_key(url, sha):
    """stuck:<hash of the PR and its head>: an item key holds 128 characters, which a long owner and repo outgrow."""
    return "stuck:" + hashlib.sha256(f"{keys.change_key(url)} {sha}".encode()).hexdigest()[:16]


def _flag(target, text, key):
    """`cos flag` of text, keyed key, into the inbox of target's chief, as cos-doctor, run in / so target names a
    ledger, never a directory in this cwd (the cos repo holds cos/); LEDGER_DIR stays, so flag finds ledgers under the
    state root doctor read them from: None once the item is filed or found open, else why not."""
    argv = [str(PKG / "bin" / "flag.py"), target, text, "--key", key]
    try:
        done = subprocess.run(argv, env=dict(os.environ, LEDGER_AS="cos-doctor"), capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=120, cwd="/")
    except (OSError, subprocess.TimeoutExpired) as e:
        return str(e)
    return None if done.returncode == 0 else done.stderr.strip() or f"exit {done.returncode}"


def _alert(problems, routed, unread=()):
    """One line per problem. A problem the chief owns (routed: {key: (target, text)}) is filed
    once, with `cos flag`, in the inbox of the chief of target's ledger, which rings that chief; each other one pops up
    the human once, sent to the person machine.json names as notify (its cos-actions session), else to this
    machine's own. .doctor-alerted.json under the state root keeps the keys filed or popped up: a problem that clears
    leaves it, so its return files or pops up again, and a failed one is never kept, so the next run tries again; a
    key that starts with one of unread, a problem this run could not read, stays. cos
    serve's doctor and the com.0xjgv.cos-doctor job both run this, so a lock beside the record holds its read to its
    write: two runs at once file or pop a problem up once. A lock it cannot take (an unwritable state root) costs one
    line, not the problems."""
    record = profile_config.state_root() / ".doctor-alerted.json"
    with contextlib.ExitStack() as held:
        try:
            record.parent.mkdir(parents=True, exist_ok=True)
            fcntl.flock(held.enter_context(record.with_suffix(".lock").open("a")), fcntl.LOCK_EX)
        except OSError as e:
            # The problems still print, and pop up, unlocked: two runs at once may pop one up twice.
            print(f"cos doctor --alert: no lock ({e}); going on without it", file=sys.stderr)
        try:
            alerted = {key for key in json.loads(record.read_text()) if isinstance(key, str)}
        except (OSError, ValueError, TypeError):
            alerted = set()
        try:
            person = (_notify_to() or json.loads(_reason("who", "--json")).get("person")) \
                if set(problems) - alerted else None
        except (TypeError, ValueError, AttributeError):
            person = None
        kept = {key for key in alerted if key in problems or key in routed or key.startswith(unread)}
        for key, text in problems.items():
            print(f"PROBLEM {text}")
            if key in alerted:
                continue
            if isinstance(person, str) and person \
                    and _reason("send", "--notify", person, f"cos doctor: {text}") is not None:
                kept.add(key)
            else:
                print(f"cos doctor --alert: no pop-up for {key}; the next run tries again", file=sys.stderr)
        for key, (target, text) in routed.items():
            print(f"PROBLEM {text}")
            if key in alerted:
                continue
            why = _flag(target, text, key)
            if why is None:
                kept.add(key)
            else:
                print(f"cos doctor --alert: no inbox item for {key} ({why}); the next run tries again", file=sys.stderr)
        if kept != alerted:
            tmp = record.with_name(record.name + ".tmp")
            try:
                tmp.write_text(json.dumps(sorted(kept)) + "\n")
                os.replace(tmp, record)
            except OSError as e:
                print(f"cos doctor --alert: {e}", file=sys.stderr)
    return 1 if problems or routed else 0


def _launchd_domain(label):
    """Where launchd has label loaded: gui (a LaunchAgent `cos install-launchd` wrote), system (a LaunchDaemon an
    admin installed, as on a machine that runs cos with no screen login), or None."""
    for domain in (f"gui/{os.getuid()}", "system"):
        if _output("launchctl", "print", f"{domain}/{label}") is not None:
            return domain.split("/")[0]
    return None


CLAIM_HOOK_EVENTS = ("PostToolUse", "SessionStart", "SessionEnd", "Stop")
PSTACK = "pstack@cursor-plugins"  # the plugin the poteto lead runs on Claude Code


def _account_lines(config):
    """(text, problem) per line on the Claude Code account config: its login, Reason and pstack, which a lead there
    needs."""
    def read(path):
        try:
            found = json.loads(path.read_text())
        except (OSError, ValueError):
            return {}
        return found if isinstance(found, dict) else {}

    state, q = read(config / ".claude.json"), shlex.quote(str(config))
    servers, plugins = state.get("mcpServers"), read(config / "plugins/installed_plugins.json").get("plugins")
    checks = ((state.get("oauthAccount"), "logged in",
               f"not logged in, so a lead there stops at its first turn; run `CLAUDE_CONFIG_DIR={q} claude` and /login"),
              (isinstance(servers, dict) and "reason-network" in servers, "on Reason Network",
               "no reason-network MCP server, so cos cannot wake a lead there; run "
               f"`CLAUDE_CONFIG_DIR={q} reason-network setup`"),
              (isinstance(plugins, dict) and PSTACK in plugins, f"{PSTACK} installed",
               f"no {PSTACK} plugin, so `cos start` refuses a Claude lead there; run "
               f"`CLAUDE_CONFIG_DIR={q} claude plugin install {PSTACK}`"))
    return [(f"account {config}: {good if ok else bad}", not ok) for ok, good, bad in checks]


def _launch_lines():
    """(text, problem) per line on what a lead launch needs: the poteto lead on its default harness and on each other
    harness kind, rex-agents and the claim hooks."""
    out, seen, want = [], "", profile_config.LEAD_HARNESS
    skills = profile_config.config_dir() / "skills"
    try:
        specs = profile_config.lead_harnesses()
    except profile_config.Error as e:
        specs = {}
        out.append((f"leads.json: {e}", True))
    # A repo's entry is checked as a launch checks it; the default's line below covers its own.
    for pattern, entry in specs.items():
        try:
            got = profile_config.parse_harness(entry)
            if profile_config.retired(got["model"]):
                raise profile_config.Error(f"{got['model']} is retired")
            profile_config.check_limits(got["model"], got["effort"], None)
        except (profile_config.Error, OSError, ValueError) as e:
            out.append((f"leads.json {pattern}: {e}; every `cos start` in its repos without --harness refuses", True))
    try:
        want = specs.get("*", want)
        spec = profile_config.resolve(want)
    except (profile_config.Error, OSError, ValueError) as e:
        spec, seen = None, str(e)
        out.append((f"lead on {want}: {e}; every `cos start` without --harness runs it, so "
                    "each refuses", True))
    else:
        out.append((f"lead: resolves on {spec['harness']}", False))
        missing = [skill for skill, on in spec["settings"].get("skillOverrides", {}).items()
                   if on == "on" and not (skills / skill / "SKILL.md").is_file()]
        if missing:
            out.append((f"lead: skills_on names no skill in {skills}: {', '.join(missing)}", False))
    # A `cos start --harness` of another kind: what it would refuse. The default harness's own refusal is not repeated.
    for kind in profile_config.KINDS:
        if spec and kind == spec["kind"]:
            continue
        try:
            profile_config.fit(kind)
        except (profile_config.Error, OSError, ValueError) as e:
            if str(e) != seen:
                out.append((f"lead on {kind}: {e} (unavailable here)", False))

    if not shutil.which("rex-agents"):
        out.append(("rex-agents: not on PATH, so `cos start` cannot launch a lead", True))
    else:
        launch = _output("rex-agents", "launch", "--help") or ""
        lacks = {"--settings": "a Claude lead keeps its own skills and plugins, not the poteto lead's, and writes "
                               "its own memory",
                 "--append-system-prompt-file": "a lead's terms go at the end of its brief, and a Codex lead refuses "
                                                "to start"}
        gaps = [flag for flag in lacks if flag not in launch]
        out += [(f"rex-agents launch lacks {flag}: {lacks[flag]}; update rex-agents", True) for flag in gaps]
        if not gaps:
            out.append((f"rex-agents launch: {', '.join(lacks)}", False))

    # Besides this shell's config, each account a lead can run on: COS_LEAD_CONFIG and each of actions.accounts(),
    # which cos start --account <name> takes.
    sys.path.insert(0, str(PKG / "bin"))
    import actions
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    lead = os.environ.get("COS_LEAD_CONFIG")
    accounts = ([Path(lead)] if lead else []) + [Path(d) for d in actions.accounts()]
    for config in dict.fromkeys([home, *accounts]):
        if not config.is_dir():
            continue
        if config != home:
            out += _account_lines(config)
        settings = config / "settings.json"
        try:
            hooks = json.loads(settings.read_text()).get("hooks") or {}
        except (OSError, ValueError, AttributeError):
            hooks = {}
        # shortcut: a match anywhere in the event's entries counts; parse the hook entries if a near miss shows up.
        missing = [event for event in CLAIM_HOOK_EVENTS
                   if not isinstance(hooks, dict) or "cos claim-hook" not in json.dumps(hooks.get(event))]
        if not missing:
            out.append((f"claim hooks {settings}: {', '.join(CLAIM_HOOK_EVENTS)}", False))
            continue
        if missing == ["Stop"] and (serve_loop.machine().read() or {}).get("stop_gate") != "block":
            out.append((f"claim hooks {settings}: {', '.join(CLAIM_HOOK_EVENTS[:3])}; none on Stop, so the stop gate "
                        "misses sessions there", False))
            continue
        then = "a push from a session there subscribes it to nothing" if "PostToolUse" in missing else \
            "cos does not see them from sessions there"
        out.append((f"claim hooks {settings}: no `cos claim-hook` on {', '.join(missing)}, so {then}; README's hooks "
                    "block lists them", True))
    return out


def _pending_rings():
    """A line for each open inbox item whose ring to its chief is pending (`ledger ask --ring`, as cos tell and cos
    flag file theirs, with no chief reached since) in each ledger here, so a message that waits for its chief stays in
    view, and one with its cause for a ledger whose inbox cannot be read."""
    sys.path.insert(0, str(PKG / "bin"))
    import effects
    lines = []
    for ledger in effects.ledgers()[1]:
        name = Path(ledger).name
        ok, out, err = effects.run("ledger", "inbox", "--all", "--json", env=dict(os.environ, LEDGER_DIR=ledger))
        try:
            inbox = json.loads(out) if ok else None
        except ValueError:
            inbox = None
        if inbox is None:
            lines.append(f"{name}: ledger inbox failed: {(err.strip().splitlines() or ['no output'])[-1]}")
            continue
        lines += [f"{name}: inbox #{i['n']} not rung yet (filed {prstate.ago(time.time() - prstate.epoch(i['at']))} "
                  f"ago)" for i in inbox if i.get("ring") == "pending"]
    return lines


def doctor(args):
    if args not in ([], ["--alert"]):
        print(usage("doctor"), file=sys.stderr)
        return 2
    if args:
        procs, prs, loop = _processes(), _pr_problems(), _loop_problems()
        routed, human = prs or ({}, {})
        # A key this run could not read stays in the record, so an item answered meanwhile is not filed again.
        unread = (("poller-lag", "stuck:", "ci-blocked:") if prs is None else ()) \
            + (("loop-",) if "wakes" in loop else ())
        return _alert({**loop, **_session_problems(procs), **_machine_problems(procs), **_sweep_problems(), **human},
                      routed, unread)
    problems = []

    def line(text, problem=False):
        print(("PROBLEM " if problem else "") + text)
        if problem:
            problems.append(text)

    def on_path(name, want, other):
        found = shutil.which(name)
        if found and os.path.realpath(found) == want:
            line(f"{name}: {found}")
        else:
            line(f"{name}: {found or 'not on PATH'}, {other} {want}", problem=True)

    installed = os.path.realpath(sys.argv[0])
    line(f"cos {__version__} ({PKG})")
    on_path("ledger", os.path.join(os.path.dirname(installed), "ledger"), "not this install's")
    s1r = _output("s1r", "version")
    line(f"s1r {s1r}" if s1r else "s1r: not installed")

    names = {*SCRIPTS.values(), *OLD_SCRIPTS.values()}
    procs = _processes()
    for pid, _, argv in procs:
        script = next((a for a in argv[:2] if "/" in a and Path(a).name in names), None)
        if script and not os.path.realpath(script).startswith(str(PKG) + os.sep):
            print(f"warning: pid {pid} runs {Path(script).name} from outside cos: {' '.join(argv)}")

    # shortcut: a gh too old for --json falls back to the text, which exits 1, and so reads as no accounts, when
    # any login failed; drop the fallback once every machine's gh has --json.
    try:
        hosts = json.loads(_output("gh", "auth", "status", "--json", "hosts"))["hosts"]
        logins = [(host, a["login"], a.get("state")) for host, found in hosts.items() for a in found]
    except (TypeError, ValueError, KeyError, AttributeError):
        logins = [("", name, "success") for name in re.findall(r"account (\S+)", _output("gh", "auth", "status") or "")]
    accounts = list(dict.fromkeys(account for _, account, _ in logins))
    line(f"gh accounts: {', '.join(accounts)}" if accounts else "gh accounts: none logged in", problem=not accounts)
    for host, account, state in logins:
        if state != "success":
            line(f"gh account {account} on {host}: gh reports its login as {state}; `gh auth status` says why, and "
                 "`gh auth login` renews a dead token", problem=True)
    if shutil.which("launchctl"):
        for label, _ in JOBS:
            domain = _launchd_domain(label)
            line(f"launchd {label}: loaded" + (" (system)" if domain == "system" else "") if domain else
                 f"launchd {label}: not loaded; run `cos install-launchd`", problem=not domain)
            daemon, boot = LAUNCH_DAEMONS / f"{label}.plist", profile_config.state_root() / "boot"
            staged = _plist(boot / f"{label}.plist")
            if domain == "system" and staged and _unset_dropped(_plist(daemon)) != _unset_dropped(staged):
                line(f"launchd {label}: {daemon} differs from the job `cos install-launchd` staged in {boot}; "
                     "as an admin, run the commands `cos install-launchd` prints", problem=True)
        for label in RETIRED_LABELS:
            domain = _launchd_domain(label)
            if domain == "gui":
                line(f"launchd {label}: loaded, but cos no longer ships it; run `cos install-launchd --refresh`",
                     problem=True)
            elif domain == "system":
                kept = label == RESTATE_LABEL and _unimported_restate(domain)
                line(f"launchd {label}: loaded as a LaunchDaemon, but cos no longer ships it; " + (kept or "as an admin, "
                     f"run `sudo launchctl bootout system/{label}` and remove /Library/LaunchDaemons/{label}.plist"),
                     problem=True)
    # cos serve's environment is its installed job's, not this shell's.
    job = _plist(Path.home() / f"Library/LaunchAgents/{COS_LABEL}.plist") or _plist(LAUNCH_DAEMONS / f"{COS_LABEL}.plist")
    serve_env = (job or {}).get("EnvironmentVariables") or {}
    loops = {"auto_restart": "cos restart-stale --auto",
             "auto_watchdog": "cos watchdog --auto", "auto_promises": "cos promises --auto"}
    for key, what in loops.items():
        on, why = serve_loop.supervised(key, serve_env)
        line(f"cos serve runs {what}: {'on' if on else 'off'} ({why})")
    for text in _pending_rings():
        line(text)
    rex = shutil.which("rex")
    line(f"rex: {rex}" if rex else "rex: not on PATH", problem=not rex)
    reason = Path.home() / ".reason/bin/reason-network"
    ok = os.access(reason, os.X_OK)
    line(f"reason-network: {reason}" if ok else f"reason-network: missing {reason}", problem=not ok)
    # A session gets a Reason address, which every WAKE is sent to, only from the MCP server in its config.
    claude = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home()) / ".claude.json"
    try:
        servers = json.loads(claude.read_text()).get("mcpServers") or {}
    except (OSError, ValueError, AttributeError):
        servers = None
    if servers is not None:
        on = isinstance(servers, dict) and "reason-network" in servers
        line(f"claude code {claude}: on Reason Network" if on else
             f"claude code {claude}: no reason-network MCP server, so cos cannot wake its sessions; "
             "run `reason-network setup` from this shell", problem=not on)
    for text, problem in _launch_lines():
        line(text, problem)
    for text in {**_loop_problems(), **_session_problems(procs), **_machine_problems(procs),
                 **_sweep_problems()}.values():
        line(text, problem=True)
    routed, human = _pr_problems() or ({}, {})
    for text in [text for _, text in routed.values()] + list(human.values()):
        line(text, problem=True)

    on_path("cos", installed, "not the installed cos")
    for sub, name in {**SCRIPTS, **OLD_SCRIPTS}.items():
        if (old := Path(sys.argv[0]).parent / Path(name).stem).exists():
            print(f"warning: {old} is an old cos command; use `cos {sub}`")
    return 1 if problems else 0


def _stale_processes():
    """This install's processes that must not outlive an install: a retired command, or a loop of the
    retired heartbeat (a `--once` run ends by itself). Another install's or checkout's are left alone."""
    python, pkg = os.path.abspath(sys.executable), str(PKG) + os.sep
    stale = []
    for pid, _, argv in _processes():
        if pid == os.getpid():
            continue
        if os.path.abspath(argv[0]) == python:
            rest = argv[3:] if argv[1:3] == ["-m", "cos.cli"] else argv[2:] if argv[1:2] and Path(argv[1]).name == "cos" else []
            if tuple(rest[:2]) in RETIRED_COMMANDS:
                stale.append((pid, argv))
            continue
        # A loop's supervisor; its --owned worker stops with it. --once runs end by themselves.
        script = next((a for a in argv[:2] if Path(a).name in ("cos-heartbeat", "cos-heartbeat-owner.py")), None)
        if script and os.path.realpath(script).startswith(pkg) \
                and not {"--once", "--board", "--owner", "--owned"} & set(argv):
            stale.append((pid, argv))
    return stale


def _stop(procs, wait=5.0):
    """SIGTERM each process and wait for it; return the ones still alive. No SIGKILL: a process
    cut mid-write is worse than one left running and reported."""
    for pid, _ in procs:
        try:
            os.kill(pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass

    def alive(pid):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True

    deadline = time.monotonic() + wait
    while (left := [p for p in procs if alive(p[0])]) and time.monotonic() < deadline:
        time.sleep(0.1)
    return left


def _cos_job(agent, cos):
    """The launchd job at agent if it runs this cos, else None."""
    try:
        job = plistlib.loads(agent.read_bytes())
        argv = job.get("ProgramArguments", [])
    except (OSError, plistlib.InvalidFileException, AttributeError):
        return None
    return job if any(a == str(cos) or f"'{cos}'" in a for a in argv if isinstance(a, str)) else None


def _plist(path):
    try:
        return plistlib.loads(path.read_bytes())
    except (OSError, plistlib.InvalidFileException):
        return None


def _unset_dropped(job):
    """job with its empty environment values dropped: launchd hands a program an empty value as unset, so a staged
    daemon that only adds or drops one is the installed one, and its refresh needs no admin."""
    if not isinstance(job, dict) or not isinstance(job.get("EnvironmentVariables"), dict):
        return job
    return dict(job, EnvironmentVariables={k: v for k, v in job["EnvironmentVariables"].items() if v != ""})


def _daemon(text, home):
    user = pwd.getpwuid(os.getuid()).pw_name
    job = plistlib.loads(text.encode())
    job["UserName"] = user
    job.setdefault("EnvironmentVariables", {}).update(HOME=str(home), USER=user, LOGNAME=user)
    return job


# shortcut: delete once no machine runs restate-server
def _launchd_job(domain, label):
    """True while launchd has label's job loaded in domain, None while it has none (no such job, or no such domain: a
    gui domain with no screen login), else why launchctl did not say."""
    try:
        done = subprocess.run(["launchctl", "print", f"{domain}/{label}"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"`launchctl print {domain}/{label}` failed: {e}"
    if done.returncode in (0, 112, 113):  # 112: no such domain, 113: no such job
        return done.returncode == 0 or None
    return (f"`launchctl print {domain}/{label}` exited {done.returncode} "
            f"({' '.join(done.stderr.split())[-200:] or 'no message'})")


def _unimported_restate(domain):
    """Why domain's restate-server job stays, else None: launchctl did not say whether it is loaded, or it is and
    wakes.db holds no ("Cutover", "restate") row, so retiring it now would leave its state uncarried (`cos update`'s
    refresh runs no cutover)."""
    job = _launchd_job(domain, RESTATE_LABEL)
    if job is not True:
        return job and f"{job}, so whether it runs is unknown; run `cos install-launchd --refresh` again"
    wakes = _wakes()
    try:
        if ("Cutover", "restate") in wakes.read():
            return None
        why = "wakes.db holds no import of its state"
    except wakes.Error as e:
        why = f"{e}, so whether its state was imported is unknown"
    return f"{why}; run `python3 scripts/restate_cutover.py` from a cos checkout, then `cos install-launchd --refresh`"


def install_launchd(args):
    if args not in ([], ["--refresh"]):
        print(usage("install-launchd"), file=sys.stderr)
        return 2
    refresh = bool(args)
    failed = False
    stale = _stale_processes()
    for pid, argv in stale:
        print(f"Stopping pid {pid}: {' '.join(argv)}")
    for pid, argv in _stop(stale):
        print(f"cos install-launchd: pid {pid} did not stop on SIGTERM: {' '.join(argv)}", file=sys.stderr)
        failed = True
    if platform.system() != "Darwin":
        if refresh:
            return int(failed)
        print("cos install-launchd: launchd is macOS only", file=sys.stderr)
        return 1
    home = Path.home()
    cos = Path(sys.argv[0]).absolute()
    agents = home / "Library/LaunchAgents"
    daemons = any(_cos_job(path, cos) for path in LAUNCH_DAEMONS.glob("*.plist"))
    if refresh and not daemons and not any(_cos_job(path, cos) for path in agents.glob("*.plist")):
        return int(failed)
    # With no screen login (the mini: FileVault on, no auto-login) there is no gui domain and no LaunchAgent loads:
    # the jobs are LaunchDaemons that run as this user, which only an admin installs. A machine whose daemons run
    # this cos keeps them when someone logs in at its screen.
    gui = not daemons and \
        subprocess.run(["launchctl", "print", f"gui/{os.getuid()}"], capture_output=True).returncode == 0
    domain, folder = (f"gui/{os.getuid()}", agents) if gui else ("system", LAUNCH_DAEMONS)
    labels = {label for label, _ in JOBS}
    mine = {path.stem: job for path in sorted(folder.glob("*.plist")) if (job := _cos_job(path, cos))}
    # launchd's own PATH finds neither rex nor rex-agents, ledger, gh or reason-network where this shell does, and no
    # job reads ~/.zshenv.
    env = {key: os.environ.get(key, "") for key in ("PATH", "REX_SERVER", "SSH_AUTH_SOCK")}
    # --refresh keeps the installed job's values; a plain install takes this shell's, but not its blanks: a shell
    # with no ssh agent must not stage a daemon that drops the one it has.
    for label in (*RETIRED_LABELS, COS_LABEL):
        saved = (mine.get(label) or {}).get("EnvironmentVariables", {})
        env.update((key, value) for key, value in saved.items() if refresh or not env.get(key))
    # A retired job goes when it runs this cos, as any other; restate-server's, which runs no cos, by its label.
    retired = sorted(set(mine) - labels | ({RESTATE_LABEL} if (folder / f"{RESTATE_LABEL}.plist").exists() else set()))
    kept = RESTATE_LABEL in retired and _unimported_restate(domain)
    if kept:
        retired.remove(RESTATE_LABEL)
        kept = f"kept {domain}/{RESTATE_LABEL}: {kept}"
    if gui:
        for label in retired:
            agent = folder / f"{label}.plist"
            out = subprocess.run(["launchctl", "bootout", domain, str(agent)], capture_output=True)
            if label == RESTATE_LABEL and out.returncode and (job := _launchd_job(domain, RESTATE_LABEL)):
                kept = f"kept {agent}: `launchctl bootout {domain} {agent}` " + (
                    "left it loaded" if job is True else f"ran, then {job}") + "; run `cos install-launchd` again"
                continue
            agent.unlink()
            print(f"Removed {agent}: cos no longer ships it")
    values = {"__HOME__": str(home), "__COS__": str(cos), "__PATH__": env["PATH"], "__REX_SERVER__": env["REX_SERVER"]}
    boot = profile_config.state_root() / "boot"
    admin = []
    (home / ".local/state/cos").mkdir(parents=True, exist_ok=True)
    for label, what in JOBS:
        disabled = subprocess.run(["launchctl", "print-disabled", domain], capture_output=True, text=True).stdout
        if f'"{label}" => disabled' in disabled:
            print(f"Skipped {label}: disabled in launchd (`launchctl enable {domain}/{label}` to run it)")
            continue
        text = (PKG / "launchd" / f"{label}.plist").read_text()
        for key, value in values.items():
            text = text.replace(key, value)
        shown = _output("launchctl", "print", f"{domain}/{label}")
        job = folder / f"{label}.plist"
        if not gui:
            daemon = _daemon(text, home)
            # A daemon starts outside any login, so no ssh agent reaches git over ssh but the one this shell names.
            if label == COS_LABEL and env["SSH_AUTH_SOCK"]:
                daemon["EnvironmentVariables"]["SSH_AUTH_SOCK"] = env["SSH_AUTH_SOCK"]
            boot.mkdir(parents=True, exist_ok=True)
            (boot / f"{label}.plist").write_bytes(plistlib.dumps(daemon))
            if shown is None or _unset_dropped(_plist(job)) != _unset_dropped(daemon):
                admin.append((label, shown is not None))
            elif not (refresh and label == COS_LABEL):
                print(f"Unchanged {job} ({what})")
            else:
                pid = re.search(r"^\s*pid = (\d+)$", shown, re.M)
                try:
                    if pid:
                        os.kill(int(pid[1]), signal.SIGTERM)
                except ProcessLookupError:
                    pass
                except PermissionError:
                    print(f"cos install-launchd: pid {pid[1]} of system/{label} is not yours: as an admin, run "
                          f"`sudo launchctl kickstart -k system/{label}`", file=sys.stderr)
                    failed = True
                    continue
                print(f"Restarted {job} ({what})" + (f": stopped pid {pid[1]}" if pid else ""))
            continue
        if shown is not None and job.exists() and job.read_text() == text:
            if not (refresh and label == COS_LABEL):
                print(f"Unchanged {job} ({what})")
            elif subprocess.run(["launchctl", "kickstart", "-k", f"{domain}/{label}"]).returncode:
                print(f"cos install-launchd: launchctl kickstart -k {domain}/{label} failed", file=sys.stderr)
                failed = True
            else:
                print(f"Restarted {job} ({what})")
            continue
        job.parent.mkdir(parents=True, exist_ok=True)
        job.write_text(text)
        subprocess.run(["launchctl", "bootout", domain, str(job)], capture_output=True)
        if subprocess.run(["launchctl", "bootstrap", domain, str(job)]).returncode:
            print(f"cos install-launchd: launchctl bootstrap {domain} {job} failed", file=sys.stderr)
            failed = True
            continue
        print(f"Loaded {job} ({what})")
    if kept:
        print(f"cos install-launchd: {kept}", file=sys.stderr)
        failed = True
    if gui:
        return int(failed)
    for label in RETIRED_LABELS:
        (boot / f"{label}.plist").unlink(missing_ok=True)
    if retired or admin:
        print("No screen login here, so the jobs are LaunchDaemons; as an admin, run once:")
        for label in retired:  # its file goes only once its job is out, unless launchd says it has none
            gone = f"sudo rm {shlex.quote(str(folder / f'{label}.plist'))}"
            print(f"  {gone}" if _launchd_job("system", label) is None else
                  f"  sudo launchctl bootout system/{label} && {gone}")
        for label, loaded in admin:
            staged, daemon = shlex.quote(str(boot / f"{label}.plist")), shlex.quote(str(folder / f"{label}.plist"))
            if loaded:
                print(f"  sudo launchctl bootout system/{label}")
            print(f"  sudo install -m 644 -o root -g wheel {staged} {daemon}")
            print(f"  sudo launchctl bootstrap system {daemon}")
    return int(failed)


HANDLERS = {"chief": launch_chief, "memory": memory, "directory": directory, "pr": pr,
            "watch": watch, "unwatch": unwatch, "ack": ack, "prompt": prompt, "profile": launch_profile,
            "teammate": teammate, "teammates": teammates, "doctor": doctor,
            "install-launchd": install_launchd, "serve": serve_loop.main, "ledger": ledger_main,
            "update": update}


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    command, rest = (args[0], args[1:]) if args else ("", [])
    if command in COMMANDS and command != "ledger" and len(rest) == 1 and rest[0] in ("-h", "--help"):
        return show_help([command])
    if command in SCRIPTS:
        run(SCRIPTS[command], rest, f"cos {command}")
    if command == "board":
        run("board.py", rest, "cos board")
    if command in ("queue", "decide"):
        run("review_queue.py", [command, *rest], f"cos {command}")
    if command == "restart-me":
        run("restart.py", rest, "cos restart-me")
    if command == "watches":
        run("watches.py", rest, "cos watches")
    if command in ("version", "--version"):
        print(f"{__version__} ({__commit__})" if __commit__ else __version__)
        return 0
    if command in HANDLERS:
        return HANDLERS[command](rest)
    if command in ("help", "-h", "--help"):
        return show_help(rest)
    print(index(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
