import contextlib
import datetime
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
import time
import uuid
import webbrowser
from pathlib import Path

from . import __commit__, __version__, canary
from . import serve as serve_loop
from . import teammate as teammate_loop
from .bin import ingress, prstate, waiting
from .bin import profiles as profile_config
from .bin import identities
from .bin.identities import conversation
from . import memory as chief_memory
from .chief import launch as launch_chief, repo, side_open
from .directory import main as directory
from .ledger.cli import main as ledger_main

PKG = Path(__file__).resolve().parent
SCRIPTS = {"close": "cos-close", "start": "cos-start", "check": "cos-check", "verify": "verify.py",
           "evidence": "cos-evidence", "retro": "retro", "distill": "distill.py", "revive": "revive.py",
           "restart-stale": "restart.py", "watchdog": "watchdog.py", "failover": "failover.py", "doorbell": "doorbell.py",
           "side": "side.py", "asker": "asker.py", "merge-verified": "standing.py",
           "claim-hook": "claim.py", "machine": "machine.py", "cost": "cost.py",
           "improve": "improve.py", "audit": "audit.py", "terms": "terms.py", "flag": "flag.py", "tell": "tell.py",
           "promises": "promises.py"}
PROMPTS = ("cos", "lead", "lead-codemode", "distill")
RESTATE_LABEL = "com.0xjgv.restate-server"
COS_LABEL = "com.0xjgv.cos"
DOCTOR_JOB = ("com.0xjgv.cos-doctor", "cos doctor --alert every 15 minutes, outside cos serve, so a hung or dead cos "
                                      "serve is seen")
JOBS = {"orchestrator": ((RESTATE_LABEL, "restate-server: kept running on 127.0.0.1"), DOCTOR_JOB,
                         (COS_LABEL, "cos serve: the Restate endpoint on 127.0.0.1:19080, the host, doctor, revive and distill")),
        "other": (DOCTOR_JOB, (COS_LABEL, "cos serve --host-only: the host, doctor and revive"))}
LAUNCH_DAEMONS = Path("/Library/LaunchDaemons")
# --alert calls no launchctl, so a hint that restarts cos serve names both domains: a LaunchAgent, or an admin's
# LaunchDaemon.
KICK = (f"`launchctl kickstart -k gui/{os.getuid()}/{COS_LABEL}` "
        f"(a LaunchDaemon: `sudo launchctl kickstart -k system/{COS_LABEL}`)")
# Long-running commands cos no longer ships, as their first two arguments. Retiring one, add it
# here so `cos install-launchd` (every install and update runs it) stops what an old install left running.
RETIRED_COMMANDS = (("teammate", "serve"),)
RETIRED_LABELS = ("com.0xjgv.distill", "com.0xjgv.cos-heartbeat", "com.0xjgv.cos-teammates", "com.0xjgv.cos-durable")
# The help, one entry per command under the stage of work it serves:
# (name, arguments shown in the index, summary, tags, usage lines, hints).
# Tags: r reports only, w changes something, L acts on the ledger LEDGER_DIR names.
HELP = (
    ("SET UP", (
        ("doctor", "[--alert]", "check this machine's cos setup", "r", ("doctor [--alert]",), (
            "run it after every install or update; it prints the cos and s1r versions, and whether `cos serve` runs "
            "`cos revive --auto`, `cos restart-stale --auto`, `cos watchdog --auto`, `cos failover --auto`, "
            "`cos promises --auto` and, on the orchestrator, the canary and `cos merge-verified --auto`, and why: "
            "COS_AUTO_REVIVE, COS_AUTO_RESTART, COS_AUTO_WATCHDOG, COS_AUTO_FAILOVER, COS_AUTO_PROMISES, "
            "COS_AUTO_CANARY or COS_AUTO_MERGE in its installed com.0xjgv.cos "
            "job, else machine.json, else on",
            "exits 1 on a problem: a missing rex, reason-network or gh login, a Claude Code config with no "
            "reason-network MCP server, an unloaded or retired job, a `cos serve` loop late past its deadline, more "
            "Claude Code or Codex sessions running here than `reason-network who` lists on this machine; on the "
            "orchestrator also a missing restate-server, a Restate admin API or endpoint that does not answer, an "
            "endpoint running another commit than the installed cos, a paused or backing-off Restate invocation, a "
            "`cos distill` that failed or has not run in 8 days, the canary's failing `cos check` on main or no "
            "main fetched for an hour, an open task's PR the Poller has not read for two of its reads, a PR whose "
            "flags have stood with no push past its bound; on "
            "every other machine an orchestrator ingress (COS_RESTATE_INGRESS) that does not answer, or an "
            "orchestrator running another commit than this machine",
            "gh: an account whose login gh reports as anything but `success` on a host is a problem naming the host, "
            "`gh auth status` and `gh auth login`",
            "jobs: com.0xjgv.cos everywhere and com.0xjgv.restate-server on the orchestrator, loaded as LaunchAgents "
            "or LaunchDaemons; a retired job still loaded names its removal: `cos install-launchd --refresh` for a "
            "LaunchAgent, the admin's `sudo launchctl bootout` for a LaunchDaemon",
            "on the orchestrator: restate-server on PATH, its admin API, the registered endpoint's /health and its "
            "commit (its Cos.version handler); a `cos serve` that kept its old code after an update, as one under a "
            "LaunchDaemon whose file changed does until the admin's commands run, names "
            "`cos install-launchd --refresh`",
            "each paused or backing-off invocation is a problem line with its target, attempts, last failure and the "
            "`restate inv resume` and `kill` lines: it holds its object's key, so later calls to that PR or branch "
            "wait behind it",
            "<state root>/.distill-failed names a failed distill's day, attempts and log, .distill-ran the last good "
            "run; the canary's last pass for this version: a failure names main's SHA, what rerunning each failed "
            "unit alone up to 3 times found (a unit that fails alone 3 of 3 times is a defect, shown with the end of "
            "its output and the `make test UNITS=` line to reproduce it; each passing alone once is load or a flake, "
            "with the loads) and the log, a pass is a plain line",
            "on the orchestrator, every ledger's open tasks with a PR against their PR objects: PRs not read in full "
            "for two of the Poller's reads (2 × COS_POLL_S) are one poller-lag problem naming the stalest and the "
            "load on the cores (at or over them: shed load; under: look at the Poller); a PR read on time whose flags "
            "have stood with no push for 2 × COS_POLL_S plus the wall time of the `cos verify` run at its head is "
            "stuck, named with its lead's pane and what to do, unless its lead has waited under an hour on a `cos "
            "teammate ask`",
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
            "on every other machine: the orchestrator's ingress answering /restate/health, since the host resolves "
            "each reply there and the hooks subscribe there (set COS_RESTATE_INGRESS in the shell profile and rerun "
            "`cos install-launchd`), and the orchestrator's endpoint on this install's commit, since a wake between "
            "two builds can fail with no error: update the orchestrator first; an ingress that does not answer is not "
            "reported as another build",
            "`--alert`, which `cos serve` runs every 15 minutes, checks Restate on the orchestrator (the admin API, "
            "the endpoint and its commit, paused invocations but not backing-off ones) and distill and the canary "
            "there, and the GitHub owners whose open PRs read CI blocked: billing (ci-blocked:<owner>, one per "
            "owner, however many PRs), elsewhere the orchestrator's ingress and commit, and, "
            "everywhere, the sessions missing from Reason, and pops you up (`reason-network send --notify` to "
            "machine.json's notify person, else this machine's) "
            "once per problem, again only once it has cleared and come back",
            "the canary, poller lag and stuck PRs are a chief's to act on, so `--alert` files each once, with `cos "
            "flag`, in a chief's inbox (the cos ledger's, `cos flag cos`, for the canary and the Poller, the task's "
            "ledger's for a stuck PR), keyed canary:<sha7>:<verdict> (defect, load or unknown), poller-lag or "
            "stuck:<hash of the PR and head>, instead of popping you up; a failed Restate admin read keeps the "
            "poller-lag, stuck and ci-blocked keys",
            "`--alert` writes only <state root>/.doctor-alerted.json, under a lock beside it, since "
            "com.0xjgv.cos-doctor runs it too, and those inbox items",
            "the com.0xjgv.cos-doctor job runs `--alert` every 15 minutes outside `cos serve`, so a hung or dead "
            "`cos serve` is seen: each `cos serve` loop stamps <state root>/.sweeps/<name> at start and after each "
            "pass, and one older than the deadline it holds is a problem, its age on a clock that stops in sleep and "
            "restarts at boot (counted from the boot when the machine booted since)",
            "both forms report the late loops as one problem naming the `launchctl kickstart -k` line for both "
            "domains, so one hung `cos serve` pops up once")),
        ("machine", "[--write [--orchestrator|--notify|--stop-gate|--auto-revive|--auto-restart|--auto-watchdog|"
                    "--auto-failover|--auto-promises|--auto-canary|--auto-merge|--auto-chief-revive|"
                    "--merge-repos <value>]...]",
         "print this machine's name and Rex address", "w",
         ("machine [--write [--orchestrator <person>] [--notify <person>] [--stop-gate block|off] [--auto-revive on|off] "
          "[--auto-restart on|off] [--auto-watchdog on|off] [--auto-failover on|off] [--auto-promises on|off] "
          "[--auto-canary on|off] [--auto-merge on|off] [--auto-chief-revive on|off] "
          "[--merge-repos <owner>/<repo>,...|off]]",), (
            "prints this machine's Reason name, Rex tailnet URL, orchestrator, notify person, stop gate and auto "
            "switches from <state root>/machine.json, else as probed (reason-network who, rex whoami)",
            "`--write` records the probe in <state root>/machine.json, which the hooks and `cos teammate host` read "
            "with no network call, and keeps the orchestrator, notify person, stop gate and auto switches",
            "`--orchestrator <person>` names the Reason person whose deliver requests the host runs here (the "
            "mini's); a later `--write` keeps it. With none named, the host refuses every deliver",
            "`--notify <person>` names the Reason person that gets the human's pop-ups and `cos doctor --alert`'s "
            "(the laptop's, on a machine with no screen), sent to that person's cos-actions session since Reason "
            "takes a bare person only as your own name; a later `--write` keeps it. With none, this machine's own",
            "`--stop-gate block`, on the orchestrator, has the Stop hook refuse a session's stop once while it holds a "
            "wake it has not answered; `off`, as with none, only records it in .sessions/stops.jsonl. A later "
            "`--write` keeps it, and the next stop reads it, with no restart (README's Stop gate)",
            "`--auto-revive off`, `--auto-restart off`, `--auto-watchdog off`, `--auto-failover off` and "
            "`--auto-promises off` (machine.json's auto_revive, auto_restart, auto_watchdog, auto_failover and "
            "auto_promises) stop `cos serve` running `cos revive --auto`, `cos restart-stale --auto`, "
            "`cos watchdog --auto`, `cos failover --auto` and `cos promises --auto` here from its next minute, with "
            "no restart; `on`, as with none, runs them. COS_AUTO_REVIVE, COS_AUTO_RESTART, COS_AUTO_WATCHDOG, "
            "COS_AUTO_FAILOVER or COS_AUTO_PROMISES at 1 or 0 in `cos serve`'s environment overrides its switch",
            "`--auto-canary off` (auto_canary), on the orchestrator, stops `cos serve`'s canary (`make test` on each "
            "new cos main or release) the same way, from its next minute; COS_AUTO_CANARY at 1 or 0 overrides it "
            "(README's Canary)",
            "`--auto-merge off` (auto_merge), on the orchestrator, stops `cos serve` running `cos merge-verified "
            "--auto` the same way, so a standing approval waits until it is on again or you run it; COS_AUTO_MERGE "
            "at 1 or 0 overrides it",
            "`--auto-chief-revive off` stops `cos revive --auto` reopening a dead chief that leads wrote to; "
            "`--auto-revive off` stops that too",
            "`--merge-repos <owner>/<repo>,...` (merge_repos) lists the repos whose PRs you may approve to merge "
            "when verified (`cos merge-verified`); `off`, as with none, lists none; a write naming a Corgea repo, "
            "which never counts, is refused and writes nothing; a later `--write` keeps it, and each read takes it, "
            "with no restart. Only the human adds a repo: a write that adds one passes the human check of `ledger decide` and, inside an agent, "
            "is refused and writes nothing; anyone may remove one or write `off`")),
        ("install-launchd", "[--refresh]", "install the launchd jobs: cos serve, its doctor, and restate-server on the orchestrator",
         "w", ("install-launchd [--refresh]",), (
            "macOS only, each job kept running from login: com.0xjgv.cos keeps `cos serve` running (`--host-only` "
            "unless machine.json names this machine's own Reason person as orchestrator), with this shell's PATH and "
            "REX_SERVER, since its parts run gh, rex and reason-network; com.0xjgv.cos-doctor runs "
            "`cos doctor --alert` every 15 minutes outside it, with the same environment, logging to "
            "~/.local/state/cos/doctor-launchd.log",
            "on the orchestrator com.0xjgv.restate-server keeps the restate-server on PATH running: state in "
            "<state root>/.restate, or where the installed job keeps it, RocksDB capped at 256 MiB, ingress "
            "127.0.0.1:18080, admin :19070, node :15122; without restate-server on PATH it skips that job and exits 1",
            "run it again when PATH, REX_SERVER or COS_RESTATE_INGRESS changes: com.0xjgv.cos and "
            "com.0xjgv.cos-doctor keep this shell's values",
            "first stops this install's heartbeat loops and retired commands, and boots out and removes each job "
            "file that runs this cos and is not one of these (com.0xjgv.distill, cos-durable, cos-teammates and "
            "cos-heartbeat among them); a job loaded with the same file keeps running, a disabled one stays off",
            "`--refresh` (run by every install and update) does nothing unless a job here runs this cos; then it "
            "installs this role's jobs with their PATH, REX_SERVER, COS_RESTATE_INGRESS and restate-server state dir, "
            "and restarts `cos serve` on the new code",
            "on the orchestrator `--refresh` first waits, at most 2 x COS_DELIVER_S (180 s), until no Restate "
            "invocation is running, ready or suspended, so none replays on the new code; it names each paused or "
            "backing-off one, which never drains, and at the cap says what is still in flight",
            "with no screen login (no gui/<uid> domain, as on the mini) no LaunchAgent loads, so it writes the jobs "
            "as LaunchDaemons that run as you (UserName, with your HOME) to <state root>/boot/, changes nothing else, "
            "and prints the commands an admin runs once: `launchctl bootout` and `rm` of each retired daemon that "
            "runs this cos, then `install` and `launchctl bootstrap` of each new or changed one; after that, "
            "`--refresh` restarts `cos serve` with no sudo while its daemon file is unchanged")),
        ("serve", "[--host-only]", "run cos's long-running work: what launchd keeps alive", "w",
         ("serve [--host-only]",), (
            "its parts run in threads; on the orchestrator: the Restate endpoint (`cos durable serve`) on "
            "127.0.0.1:19080, `cos teammate host`, `cos doctor --alert` "
            "a minute after start, once its other parts are up, and every 15 minutes, `cos revive --auto`, "
            "`cos restart-stale --auto`, `cos watchdog --auto`, `cos failover --auto` and `cos promises --auto` "
            "each minute after that first wait unless switched off, a switch read anew each minute (see "
            "`cos machine`; README's Revive on demand, Stale sessions, Lead watchdog, Account failover and Promise "
            "triggers), "
            "and `cos distill` on Saturday "
            "and Sunday from 10:00, once a day: a failed run is retried an hour after it, 3 runs a day at most",
            "<state root>/.distill-ran holds the day of a good distill; a failed one writes its day and attempts to "
            ".distill-failed, which `cos doctor` reports",
            "on the orchestrator also the canary every 15 minutes unless switched off: the installed `cos check` "
            "(`make test`) on a clean clone of the cos repo's main (COS_SRC's origin), once per cos version and main "
            "SHA, in <state root>/.canary/; `cos doctor` reports a failure with its log (README's Canary)",
            "on the orchestrator also `cos merge-verified --auto` each minute unless switched off (see "
            "`cos merge-verified`)",
            "`--host-only`, on every other machine: the host, the doctor, `cos revive --auto`, "
            "`cos restart-stale --auto`, `cos watchdog --auto`, `cos failover --auto` and `cos promises --auto`",
            "each loop stamps <state root>/.sweeps/<name> at start and after each pass, switched off or on: its "
            "deadline in seconds (900; the doctor's 2700, the canary's 5400) and the uptime at the pass, on a clock "
            "that stops in sleep and restarts at boot (macOS CLOCK_UPTIME_RAW, else CLOCK_MONOTONIC); "
            "`cos doctor` reports one late past its deadline",
            "exits 1 when any part stops, so launchd (com.0xjgv.cos) starts it again, at most every 10 s; launchd "
            "leaves one that "
            "hangs alone, so com.0xjgv.cos-doctor checks the stamps from outside; `cos install-launchd` installs "
            "both jobs",
            "logs to ~/.local/state/cos/cos-launchd.log")),
        ("durable", "serve|register|status|ui", "run the Restate endpoint that holds PR subscriptions", "w",
         ("durable serve [--port N]", "durable register [--port N]", "durable status", "durable ui"), (
            "`cos serve` runs the endpoint (cos/durable/) on the orchestrator, on 127.0.0.1:19080 beside "
            "restate-server: the PR, Branch, Poller and Owner objects that route PR wakes, and the stateless Cos "
            "service, whose Cos.version returns the build it runs ({version, commit}) for `cos doctor` in one "
            "attempt, so a probe while the endpoint is down fails at once",
            "`serve` registers itself with the admin API (COS_RESTATE_ADMIN, default http://127.0.0.1:19070) "
            "on start, retried for 60 s, else exit 1, then sends Poller.start to each owner it knows; `register` "
            "only registers, and exits 1 when the server refuses or does not answer",
            "PR.observe holds a new wake key until a later read finds it again with no checks pending, so one burst "
            "split across two reads sends one WAKE naming all of it and a failed check waits for the checks still "
            "running; a conflict alone goes at once, and a held wake goes COS_SETTLE_MAX_MIN minutes (10) after the "
            "hold began however often its key changed, so a hung check or a stream of comments cannot hold it",
            "PR alone picks who gets each WAKE and each subscriber's own Owner (key: its conversation) reaches it: PR "
            "offers the wake to one subscriber at a time (Owner.offer: the owner while active, then the rest in "
            "order, an offline one included unless it declined, and one that did not ack only from the next wake "
            "key on); the Owner sends the packet "
            "(`round <k>` from the second CI round on the same checks), naming the next subscriber, to the "
            "`cos teammate host` of the session's machine, which finds the session there (`cos help teammate`), "
            "and answers PR.report from its reply: delivered (for a host reply of delivered or resumed); "
            "failed (`deliver failed`), which marks the subscriber offline and offers the wake to the next; "
            "or unread (`unknown`, or no reply in COS_DELIVER_S seconds), which leaves it to the next read",
            "a read offers a wake to a subscriber whose offer of it went failed or unread again no sooner than "
            "COS_POLL_HOT_S seconds later, doubling with each miss up to an hour (the PR's `backoff`): meanwhile the "
            "walk passes over one whose offer failed and holds the wake for one whose offer went unread (a failover "
            "does not hold), and the pop-up is tried at each read until it goes out; that subscriber's push, "
            "`cos watch`, live session start, delivery or ack, or a new wake key, starts it over, and failover at "
            "the ack timeout, the next subscriber and the pop-up never wait on it",
            "a delivered wake fails over when its owner does not ack within COS_ACK_MIN minutes (15; COS_ACK_S "
            "seconds overrides it) or its session ends",
            "a merged or closed PR gets one end notice per non-declined subscriber, sent by its Owner through the "
            "cos-actions session of the subscriber's machine as a wake is, but never resuming a gone session; a "
            "notice that machine replies `unknown` to or never answers goes again at the next read",
            "once every such subscriber is told, the PR leaves its owner's Poller, and a read of an ended PR removes "
            "it again: a push re-adds it through its branch and `cos watch` reads it again, so a reopened PR wakes "
            "again, but a reopen with neither goes unseen",
            "the PR's duty Owner (its owner while active, else the first active subscriber) gets each read, "
            "re-requests a reviewer (README's Re-request) and pops up a ready head while a `cos watch` subscriber has "
            "not declined the PR; PR.prune retires each subscriber's entry for that PR (Owner.retire), so an Owner "
            "holding no PR holds nothing",
            "each owner's Poller reads its subscribed PRs and pushed branches from GitHub every COS_POLL_S seconds "
            "(330), or COS_POLL_HOT_S (60) while it holds a branch pushed in the last 30 minutes with no PR yet, a "
            "PR with checks running or a head committed in the last 30 minutes, or a PR holding a wake for its "
            "confirming read (PR.observe sends Poller.hurry); 20 PRs to a `gh api graphql` call, on a durable timer "
            "that a failed read never stops",
            "it hands each PR's state to PR.observe and moves a branch's subscribers onto the PR at their newest "
            "push, else its open PR, never an older merged one; a PR that merged or closed before a read saw it "
            "open is matched at that push when the poller already reads it",
            "the branch then keeps that PR's URL and sends each later push straight to PR.subscribe, so the owner's "
            "push acks its wake with no poll between; the push still waits on the branch for the poller to match "
            "to the PR at its sha, so a branch reused after a merge no read has seen yet finds its new PR; a branch "
            "is dropped 7 days after its last push",
            "`status` prints whether restate-server's admin API answers, the deployment that serves PR, and how many "
            "PR, Branch and Poller objects hold state, from the admin SQL API; exits 1 on a problem",
            "it also prints, per rule cos reads an earlier build's stored values through, how many values still need "
            "it (`stale <rule>: <count>`); a rule at 0 on the orchestrator can be deleted",
            "`ui` opens the Restate UI (the admin URL) in the browser and prints the URL; each PR's invocation "
            "timeline is there, linked from `cos watches`; exits 1 when the admin API does not answer, "
            "opening nothing")),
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
        ("chief", "[--harness claude|codex|agy] [<harness args>]", "open a chief of staff session on this repo's ledger",
         "w", ("chief [--harness claude|codex|agy] [<harness args>]",), (
            "run it in the repo: it sets LEDGER_DIR (~/.local/state/cos/cos-<repo dir> when unset), LEDGER_AS=driver "
            "and COS_ROLE=chief for its session",
            "one chief per ledger: <ledger>/chief.json records the chief's processes (pid and start time), "
            "conversation, Rex pane, directory and its own flags; a second is refused while that process runs, "
            "printing its conversation (as Claude Code's own session record has it, after any /clear), Reason "
            "address, Rex session and pane and the resume lines; a chief that exited does not block (it prints "
            "`cos chief --resume <id>` to reopen it), nor does `--resume` of the recorded chief",
            "with no conversation named, the ledger's last Claude Code or Codex chief is resumed once it has exited, "
            "cleanly or not, on the Claude account it ran on, saying so when that is not the caller's; `--fresh` "
            "starts a new conversation instead; an agy chief starts anew",
            "the chief's SessionStart hook keeps chief.json's conversation current after a /clear or /resume; a "
            "session the chief starts from its shell (`claude -p`, `claude --resume`) leaves it as it was",
            "two chiefs per repo, one per harness: when a chief on another harness recorded cos-<repo dir> first, "
            "this one takes cos-<repo dir>.<harness> (README's Two chiefs for one repo)",
            "arguments go to claude: `cos chief --resume <id>` reopens a chief",
            "`--harness agy` (first, before agy's own arguments) runs it on Antigravity CLI (experimental): agy with "
            "the chief's terms as its cos-chief agent, skipping permissions as agx does; `--harness codex` runs it "
            "on Codex, gpt-6.2-astra at xhigh effort (README's Harnesses)",
            "COS_CHIEF_FORCE=1 starts a chief anyway; past a live chief it joins that chief's record, and the "
            "ledger stays held until both exit",
            "in Rex it opens `cos side` beside the chief, a third of its tab (`--no-side` skips it), and `cos asker` "
            "below the side pane, half its rows (with no side pane, on the chief's right), unless the ledger's asker "
            "runs; a pane Rex cannot open costs a warning, never the chief",
            "its memory is the repo's ~/.local/state/cos/memory/<owner>-<repo> (its origin remote, else "
            "cos-<main checkout dir>, so a chief in any worktree of the repo and its leads share it), shared by "
            "every chief of the repo on any Claude Code account or harness: a Claude chief gets it as its "
            "autoMemoryDirectory, a Codex or agy chief in its prompt, with the format and MEMORY.md as it stands",
            "chiefs alone write it: a lead reads it at the end of its terms and sends a lesson as a `lesson:` line, "
            "which its chief promotes into it")),
        ("memory", "migrate [--config <dir>]...", "fold each Claude Code account's memory of this repo into the chiefs' "
         "shared folder", "w", ("memory migrate [--config <dir>]...",), (
            "every chief of a repo shares ~/.local/state/cos/memory/<owner>-<repo> (its origin remote, else "
            "cos-<main checkout dir>); run this once in the repo, by hand: nothing migrates on its own",
            "it copies each config dir's projects/<main checkout's path, each character but a letter or digit a "
            "dash>/memory there ($CLAUDE_CONFIG_DIR, COS_LEAD_CONFIG, ~/.claude and each ~/.claude-<account> "
            "with projects/, not a backup such as ~/.claude-work.bak, or each `--config <dir>`), renames it "
            "memory.pre-cos and links its path to the folder",
            "a file that differs from one already there is kept beside it as <name>.<config dir><ext>, said in the "
            "output, and MEMORY.md gains the lines it lacks, pointing at that copy; nothing is deleted",
            "a second run prints `nothing to migrate`; exits 1 when a copy fails, leaving that folder as it was")),
        ("start", "<lead> <flags>", "start a lead: task, worktree, terms and launch", "wL", (
            "start <lead> --repo <dir> --branch <branch> --title <title> --brief <file> --done <text> "
            "[--harness <spec> --why <reason>] [--account <name>|default] [--requires <skills>] [--check <cmd>] "
            "[--code-mode] [--dry-run]",
            "start --recover <lead> [--dry-run]"), (
            "task, worktree, terms and launch in one step, safe to run again; `--dry-run` shows what a start would do",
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
            "relaunch runs bypassPermissions, for `cos retro` to split out",
            "`--harness <harness:model[:effort]> --why <reason>` overrides the model and effort for one launch and "
            "picks the lead's terms for its harness kind, within the limits in ~/.config/cos/limits.json: "
            "harness=<spec> on the task, kept by `--recover`, split out by `cos retro`, and the reason, one line, as "
            "why=<reason>; refused with `--recover`",
            "a Codex lead (`--harness codex:<gpt-*>`) builds only when the human asks for another model family, never "
            "by default, since no Codex lead has run on a real ledger (docs/experiments/harness-conformance.md); it "
            "lacks part of the lead contract, each with the chief's workaround: `cos evidence` reports its brief "
            "check unverified (run the brief check yourself), `cos revive --auto` skips it (revive it by hand: `cos "
            "revive`, or `cos start --recover` once its conversation is lost), and it runs on the account in `cos "
            "start`'s CODEX_HOME (export CODEX_HOME for the personal account before `cos start`)",
            "every start records the resolved model ID and effort as model= and effort= on the task, and `--recover` "
            "relaunches on them rather than on the harness's alias, which may since name another model (a task with "
            "none recorded relaunches on its harness, and records them)",
            "a launch over the limits is refused before any change; a retired recorded model stops `--recover` before "
            "the refresh and any resume; a rex-agents record on another model or effort than the task's is "
            "relaunched on the task's, never resumed (README's Model limits)",
            "`--account <name>` runs a Claude lead on ~/.claude-<name>, `default` on ~/.claude; none: $COS_LEAD_CONFIG, "
            "else $CLAUDE_CONFIG_DIR, else default; account=<dir> or account=default on the task, which "
            "`cos failover` updates and `--recover` keeps (README's Lead accounts)",
            "`--requires a,b` records skills the lead must run on its PR diff (requires=<skills> on the task, kept by "
            "a rerun without the flag, refused when malformed and with `--recover`); the lead terms tell it to read "
            "the field, run each skill and add a `skill <name>` criterion to its evidence",
            "`--check <cmd>` records the repo's one CI check (check=<cmd> on the task, refused empty and with "
            "`--recover`), which the lead runs with `cos verify` before each push "
            "and `cos evidence` requires at the PR head (README's Local check)",
            "`--code-mode` pilots Claude Code's Code Mode on one lead: mode=codemode on the task, kept by "
            "`--recover`, split out by `cos retro`; `--recover --code-mode` is refused",
            "`--recover <lead>` relaunches a lead whose conversation is lost, after rerunning `wt-impl <branch>` from "
            "the root to refresh its worktree's include files (a failure only warns), as the poteto lead whatever "
            "`profile` field an older task records",
            "`--recover` writes the brief <brief>.recover-<n>.md and says `recovered: <that brief>` on the task once "
            "launched; a rerun before that line rewrites the same brief",
            "a failed step says `start failed: <step>: <error>` on the task (`recover failed:` under `--recover`); "
            "with an older rex-agents that lacks --settings the lead keeps its own skills and plugins and writes "
            "Claude Code's own memory, and `cos start` says so",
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
        ("profile", "[--harness <spec>]", "open an interactive session as the poteto lead, here", "w",
         ("profile [--harness <spec>]",), (
            "`cos profile` opens claude or codex in this directory, as the poteto lead on its default harness "
            "(claude:opus:medium): its terms for that harness, the files they inline and, on Claude Code, its "
            "settings, but no chief, no ledger and none of the lead-only terms (lead.md, LEAD.md)",
            "`--harness <spec>` runs it on another harness: `cos profile --harness codex:gpt-6.2-sol:high` for "
            "GPT-6.2 Sol at high effort, within the model limits (README's Model limits)",
            "the poteto lead's files are cos/agents/poteto/: on-claude.md and on-codex.md, each `key: value` "
            "frontmatter then that harness's terms, and LEAD.md, the lead-only terms `cos start` adds after them; "
            "cos fills in PLUGIN in them, and CHIEF in LEAD.md",
            "on Claude Code it works in poteto-mode from the pstack plugin (`claude plugin marketplace add "
            "cursor/plugins`, then `claude plugin install pstack@cursor-plugins`): every other installed plugin "
            "turned off, bypassPermissions, poteto-mode's SKILL.md and its Claude Code adapter inlined after the "
            "terms, and how, why, blast-radius and benchmark-checklist turned on, user skills that wrap the pstack "
            "skills of those names, so a user who keeps them off in skillOverrides has them in lead sessions and "
            "leads alone",
            "on Codex it uses the installed and enabled pstack@pstack-claude plugin, inlines its Codex adapter after "
            "the skill, and delegates to its own model at medium effort, or high for the hardest work")),
        ("teammate", "new|ask|tidy <name> | host", "create a teammate, or ask it one question now", "w",
         ("teammate new <name> [--description <text>] [--harness <spec>] [--global]",
          "teammate ask <name> [--thread <id>] <question>", "teammate tidy <name>", "teammate host"), (
            "`new`, in the repo: writes teammates/<name>/PROFILE.md in the main checkout, from a worktree too "
            "(outside a repo, in this dir), from the packaged template (cos/agents/teammate-profile.md) and nothing "
            "else; a commit keeps it",
            "with no `--description`, `new` writes the packaged role of that name: design-advisor, optimizer or "
            "reviewer, `--harness` replacing its own",
            "`--harness` is claude:<model>[:<effort>], codex:<model>[:<effort>] or agy:<model>[:<effort>], within "
            "your limits; a codex or agy teammate cannot keep a .mcp.json or .claude/settings.json",
            "`--global` puts it in ${XDG_CONFIG_HOME:-~/.config}/cos/teammates/<name>, for every dir",
            "`new` refuses, writing nothing, a bad or taken name, a description that is empty, multi-line or does not "
            "read back as given, and a harness it cannot run or that is over your limits",
            "`ask` runs the teammate's harness once as the nearest teammates/<name> at or above this repo or dir, "
            "else the global one, and prints its answer, then `thread: <id>`; it takes minutes, so run it in the "
            "background; a failed run prints one line and exits 1 (README's Teammates)",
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
            "`host` answers those questions on the teammate's machine, sent to its `teammates` session, one at a "
            "time, as each teammate whose PROFILE.md names this machine, and replies to each sender; `cos serve` "
            "runs it, and com.0xjgv.cos keeps that running with PATH and REX_SERVER",
            "`host` also listens as cos-actions in its own thread and runs one action, deliver, for the "
            "orchestrator's Reason person alone (`cos machine --write --orchestrator <person>`; anyone else is "
            "refused with one log line and no reply): a packet for a session here, {id, conv, pane, cwd, packet, "
            "resume, reply}, reply a Restate awakeable id",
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
            "deliver's reply {id, result, why} resolves that awakeable through the orchestrator's ingress; a "
            "repeated id acts once and gets the same "
            "reply (<state root>/deliveries.json, kept a week)")),
        ("teammates", "[--json|--all|--report]", "list the teammates you can ask from here", "r",
         ("teammates [--json] [--all]", "teammates --report [--since <YYYY-MM-DDTHH:MM:SSZ>]"), (
            "each teammate `cos teammate ask` reaches: those in teammates/ at or above this repo (or dir), nearest "
            "first, then the global ones; a nearer one hides a farther one of the same name; name, description, "
            "scope (global or its dir)",
            "`--all` lists every teammate that has answered on this machine, with its scope",
            "`--json` prints the same list for scripts; exits 1 when a record or its profile cannot be read",
            "`--report` prints one JSON line per teammate that has answered on this machine, from its requests.jsonl "
            "at or after `--since` (all without it): requests, answered, errors, senders, cost_usd (tidy runs "
            "included), cost_per_answer, median_s, memory_lines, index_lines, versions (per role: requests, errors, "
            "lessons), lessons (each with the role of the answer it corrects) and skipped (the log's non-blank lines, in any "
            "window, that hold no JSON object, such as a record a killed ask cut short); `cos distill` reads it; exits "
            "1 when a profile, a log or a memory file cannot be read")),
        ("prompt", "<name> [--chief ADDR]", "print a packaged prompt", "r",
         ("prompt <cos|lead|lead-codemode|distill> [--chief ADDR]",), (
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
        ("board", "[--live] [--all] [--delta]", "print the board from Restate's last reads", "rL",
         ("board [--live] [--all] [--delta]",), (
            "no GitHub call and no write but --delta's cursor: each PR as its PR object last read it, in one admin "
            "SQL query, each lead's pane from Rex",
            "`--delta` prints the header lines and needs the human in full, then only the rows that changed since "
            "this conversation's last --delta read, the ids no longer open and a count of the rows left out; it "
            "writes that conversation's cursor, <ledger>/board-cursor/<hash>.json, and its first read prints the "
            "whole board, as does a read with no single conversation id in the shell, which writes none",
            "last, the ledger's open requests by owner (README's Requests), from the ledger alone, printed even when "
            "Restate or Rex does not answer",
            "exits 1 when the ledger read or Rex fails, or when Restate does not answer (one line, after the "
            "requests; `--live` still prints the board)",
            "`--live` reads the open tasks' PRs from GitHub and Rex now instead, and writes nothing",
            "`--all` prints one board section per ledger beside $LEDGER_DIR (else under ~/.local/state/cos), from "
            "the same one query, and needs no LEDGER_DIR; with `--live` it reads GitHub for each ledger")),
        ("queue", "[--json] [--next] [--serve]", "what needs you across every ledger, ranked", "w",
         ("queue [--json]", "queue --next", "queue --serve [--port N]"), (
            "every ledger `cos board --all` walks, one ranked line each: leads waiting on a prompt first, then asks "
            "for `human` oldest first, then PRs ready to merge, then stalled PRs, then PRs `cos merge-verified` "
            "merges (a live standing approval, its repo on the merge list), ready or not, as `merging when "
            "verified: waits on "
            "<why>`, its latest note of what it waits on at that head, else `not judged at <sha7> yet`; one takes "
            "no approve, a reject sends it back, and the asker never asks it",
            "a PR whose standing approval lapsed is listed, ready or not, with `approval lapsed: <why>` on its own "
            "line under it, until you approve or reject that PR after the lapse; a PR whose task's history cannot "
            "be read is listed as stalled, `its history could not be read: ...`, with a read of the PR or none",
            "ready to merge: not one held by its `after` field; a `cos watch` PR while its PR object reads it "
            "approved or needing no review, green and mergeable at a head not yet decided, and at least one "
            "`cos watch` subscriber has not declined it, as watch:ready:<o/r#n>; a PR only pushed is not listed",
            "each line: rank, id (<ledger>:<kind>:<task or #n>, the id `cos decide` takes), age, task, PR, the ask",
            "reads the ledgers, Rex and, in one query, restate-server's admin SQL API (COS_RESTATE_ADMIN): each "
            "task's PR as its PR object last read it, and the `cos watch` PRs; when it does not answer, the ready, "
            "stalled and `cos watch` items are left out, but for a PR whose standing approval lapsed, listed stalled "
            "from its ledger alone, and it exits 1; no gh call; plain and `--json` write "
            "nothing; the solo ledger is not read",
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
            "refused (409, nothing recorded) when the item's head has moved since")),
        ("watches", "[--json] [--serve]", "every PR cos watches, its owner and its wakes", "r",
         ("watches [--json]", "watches --serve [--port N]"), (
            "one row per PR, and why: a ledger task, or a subscriber in its PR object, or its Branch object before "
            "the PR opens (restate:<how it subscribed>, from `cos watch` or a push), from the admin SQL API at "
            "COS_RESTATE_ADMIN; it marks the owner, shows each subscriber's subscription status, session liveness "
            "and the pending wake, and links the object's invocation timeline in the Restate UI",
            "an admin API that does not answer leaves those rows out, sets the JSON restate field to "
            "`unreachable: <reason>` and exits 1, as any failed read does",
            "each watcher's session: conversation, Reason address, live, gone or unknown (from "
            "`rex-agents status --all` for a lead's pane and `reason-network who` for the conversation; a failed "
            "read is unknown, never an error), worktree",
            "the PR's checks, review, mergeable, flags and threads from its PR object's last read (none before the "
            "first read); the last push; the last WAKE in wakes.jsonl and its outcome, and open alerts, both left "
            "by earlier builds",
            "a row is flagged when a session woken for its PR, open or unread, is gone or unknown, or is a lead whose "
            "pane is live with no Reason session, and `never read` or `not read <age>` when a ledger task or a "
            "subscriber that has not declined follows it and its PR object's last read is missing or two polls "
            "(COS_POLL_S, 330 s) old (an earlier build's lifecycle-only read that found it merged or closed ends "
            "it, as any read does); "
            "a pushed branch with no PR wakes no one, so its row is never flagged; a PR Restate holds ended is left "
            "out; no gh call, no write",
            "claim files, the heartbeat's old watch: marks and its old .sessions/pr-state.json and "
            ".sessions/wakes.jsonl are not read",
            "`--serve` opens the same rows as a read-only page on 127.0.0.1, flagged rows first, with a feed of "
            "events newest first (wakes and outcomes from every wakes.jsonl and the inbox items cos opened as "
            "heartbeat, both left by earlier builds), filtered by PR, with each Restate PR's timeline linked; it "
            "refreshes every COS_POLL_S seconds (330) and on its button",
            "`--serve`: every request needs the random token printed in its URL and a local Host, else 403; it "
            "takes no POST")),
        ("pr", "<lead|number|PR url>", "print one PR's live state", "rL", ("pr <lead|number|PR url>",), (
            "head, mergeable, checks, review, open threads, ledger fields and flags from one GraphQL call",
            "a PR URL works without LEDGER_DIR; a lead or a number is looked up in the ledger")),
        ("directory", "[target]", "find a task, PR or lead from recorded ownership", "r",
         ("directory [target] [--all] [--archive] [--json]",), (
            "task and PR owners and assignment history, from local records, with addresses resolved through Reason",
            "`cos directory <PR url>` names its owner; the target is a task ID, a lead name or a PR URL",
            "`--all` searches every ledger; `--archive` shows only PRs last confirmed closed or merged",
            "it also lists the subscribers of the matched PRs' Restate PR objects (all of them with no target), the "
            "owner marked; an admin API that does not answer shows as an `unreachable` error and leaves the exit "
            "status alone")),
    )),
    ("STEER", (
        ("decide", "<id> approve|reject|note | --standing <id>@<sha>...",
         "record your decision on a queue item, then act",
         "w", ("decide <id> approve|reject|note [--reason <text>]", "decide --standing <id>@<sha>...",
               "decide --standing --sha <sha> <id>"), (
            "`--standing` approves each ready PR named to merge when verified, at the whole head you saw, 40 hex "
            "digits (`<id>@<sha>`, or `--sha <sha>` with one id; a prefix is refused), recording it with the PR's URL "
            "and base, and nothing when the PR's head is another now: it "
            "merges nothing now, lists the PR as merging when verified in `cos queue`, where it takes no approve, "
            "and `cos merge-verified` merges it at that head or a "
            "later one that only merges its base, once it is verified, else lapses it and asks you again; the "
            "ledger refuses one whose repo is off the merge list (`cos machine --write --merge-repos`); an after= PR "
            "(its question names the task it waits for) takes no other approve",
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
            "PR's is its task's lead",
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
            "a watch:ready: item writes no ledger: its approve merges the same way, then every verdict goes to the "
            "PR object's PR.decide (keyed decide:<url>:<sha>:<verdict>, a note's key ending in its reason's digest), "
            "which records it once per head (one approve or reject, each distinct note; a repeat changes nothing) "
            "and sends a reject's reason to the owner, else the next active subscriber (at the address Reason "
            "resolves, else the one stored); with none reached it exits 1 so you tell it",
            "only the human decides: it refuses unless you run it in your own terminal (README's Only the human "
            "decides)")),
        ("watch", "<PR url> [--take]", "have Restate wake this session for its PR", "w",
         ("watch <PR url> [--take]",), (
            "run it from the agent session that owns the PR: it needs no chief",
            "subscribes this session (conversation, Reason address, cwd) in the PR's Restate object (PR.subscribe, "
            "keyed watch:<url>:<conv>:<take>:<id>, a fresh id per run), after any session already there; "
            "`cos durable serve` wakes it when the PR needs work; "
            "`--take` puts it first and makes it the owner",
            "refused for a session that declined the PR, until `--take`; exits 1 with the reason when "
            "restate-server fails")),
        ("unwatch", "<PR url>", "decline the PR's wakes for this session", "w", ("unwatch <PR url>",), (
            "for good (PR.decline, keyed decline:<url>:<conv>:<id>): this session's later pushes and watches leave it "
            "declined, until `cos watch --take`",
            "outside an agent session it declines every subscriber, those still on the PR's pushed branch too (one "
            "gh read finds the branch)",
            "exits 1 with the reason when restate-server or that read fails (README's Who gets a WAKE)")),
        ("ack", "[--ask] <PR url> <reason>", "answer this session's wake with no push", "w",
         ("ack [--ask] <PR url> <reason>",), (
            "run it from the session a WAKE reached when the wake needs no push: a review with nothing to fix, a check "
            "main fails too, a thread that waits on your human",
            "it answers the wake (PR.ack, keyed ack:<url>:<conv>:<id>); the reason is every word after the URL",
            "the ack timer then marks no session `no ack` and pops nobody up; the session stays the owner, and the "
            "same state does not wake it again, a new one does",
            "`--ask` also pops your human up once with the reason as its question and the session's resume line",
            "exits 1 when this session holds no delivered wake on the PR, or Restate does not answer, and outside an "
            "agent session, where it sends nothing (README's Answering without a push)")),
        ("flag", '<ledger|repo> "<issue>"', "file a defect in another repo's chief's inbox and ring that chief", "w",
         ('flag <ledger|repo> "<issue>" [--evidence <path>]... [--key <key>]',
          'flag <ledger|repo> "<idea>" --idea [--problem "<what you observed>"] [--evidence <path>]...'), (
            "from any agent on this machine, for a defect it found in another repo's code, cos's own included",
            "the target: a ledger's name under the state root, `cos-<target>`, a directory (the ledger whose chief's "
            "chief.json cwd shares its main checkout) or owner/repo or a GitHub URL (the one whose chief's origin "
            "it is); several or none is refused (exit 2), since a ledger lives on its chief's machine",
            "files `ledger ask - --to driver --as flag` there, an open inbox item naming you (ledger, LEDGER_AS, "
            "conversation, repo, branch, commit) and each evidence path, keyed by `--key`, else flag:<hash of the "
            "ledger and the issue>: the same issue flagged again, by anyone, finds the open item and rings no one",
            "a new item rings the ledger's live chief at its current Reason address (review_queue.send_chief), never "
            "a session name; with none it waits in the inbox, which the chief reads at its next start",
            "`--idea` files an improvement idea in the repo's suggestion box instead, `ledger ask - --to ideas`, "
            "keyed idea:<hash>, and rings no one: the weekly `cos distill` folds the ideas by cause and asks you about "
            "the top 3 at most a week in `cos queue`; it needs `--problem`, what you observed, or `--evidence`, and "
            "`--problem` needs `--idea` (exit 2)",
            "exits 1 when the ledger refuses the write")),
        ("tell", '"<message>"', "send a lead's message to its ledger's inbox and live chief", "wL",
         ('tell "<message>"',), (
            "a lead's every `DONE:`, `FAILED:` and `QUESTION:`, from its own shell: files `ledger ask - "
            "\"$LEDGER_AS: <message>\" --to driver`, which stays open after the lead's task ends",
            "then rings the ledger's live chief at its current Reason address, as `cos flag` does, so a chief that "
            "restarted under a new address still gets it, and Reason names the lead as the sender; with none it "
            "waits in the inbox, which the chief reads at its next start",
            "prints `no live chief reached` when no chief took it, a send Reason only queued for an offline chief "
            "included; the lead terms then also send it to the human",
            "exits 1 when the ledger refuses the item, 2 with no message or no LEDGER_DIR and LEDGER_AS")),
        ("claim-hook", "[--harness <kind>]", "subscribe this session to each branch it pushes", "w",
         ("claim-hook [--harness claude-code|codex|antigravity]",), (
            "a Claude Code PostToolUse hook on Bash (Branch.subscribe), not a command to type: the README has the "
            "settings; "
            "`--harness` names the harness whose payload it reads, as the hooks `cos chief` and `cos start` pass do",
            "as a PreToolUse hook it denies `gh pr merge`, a merge API call and production deploys in an agent "
            "session: the human merges (cos queue; README's Harnesses)",
            "it denies a pattern kill too (`pkill`, `killall`, a `kill` in a command that runs `pgrep`, `pidof` or "
            "`ps`, a `kill` of pid -1 or 0): every agent session's command line carries cos's terms, so one matches "
            "them all",
            "the branch's PR then wakes this session first (README's Who gets a WAKE); not for a non-GitHub remote "
            "or the default branch",
            "as a SessionEnd hook it takes the session off its PRs (PR.session) and hands a waiting wake on; "
            "as a SessionStart resume hook it puts it back and prints a wake it missed",
            "SessionEnd records a clean end in .sessions/ended/<conversation> (its reason; a hangup's `other`, from a "
            "closed or killed pane, is not clean), which the next SessionStart removes, so `cos revive --auto` "
            "never resumes it",
            "as a Stop hook it records each wake the session leaves unanswered in .sessions/stops.jsonl, and with "
            "`cos machine --write --stop-gate block` on the orchestrator refuses that stop once (Owner.stop; "
            "README's Stop gate)",
            "as a chief's UserPromptSubmit hook (agy's PreInvocation, invocation 0) it files the human's prompt as a "
            "ledger request (README's Requests)",
            "as the asker's AskUserQuestion hooks it lets a cos question through only as `cos asker --wait` gave it "
            "and records your answers; in any other session it denies a cos question (README's The asker)",
            "when restate-server does not answer it appends one line to .sessions/hook.log and exits 0, and when it "
            "raises it appends the traceback there and exits 0")),
        ("side", "<ledger> | --open [<ledger>]", "the chief's side pane: what needs you, and the open requests", "w",
         ("side <ledger>", "side --open [<ledger>]"), (
            "opened by `cos chief` in Rex, a third of the chief's tab; run it yourself in any terminal; README's The "
            "side pane has its layout",
            "its keys decide the selected item (j/k or the arrows move it) as `cos queue --next`'s do, through the "
            "same code, while the ledger's asker runs too (README's The asker)",
            "it reads each ledger's events.jsonl once a second, Rex and Restate at most once a minute; no gh call",
            "it refuses inside an agent, as `cos decide` does",
            "`--open`, from any terminal or agent, puts it back beside the ledger's live chief in Rex, unfocused: a "
            "live one is reused, a husk replaced; the ledger is a name under the state root, a directory, else "
            "$LEDGER_DIR, else this repo's; with no live chief or no Rex pane to open beside it refuses, saying how "
            "to fix it")),
        ("asker", "[--wait]", "the session that puts your decisions to you, on your phone too", "wL",
         ("asker [--wait]",), (
            "opened by `cos chief` in Rex beside the chief, below its side pane, and reopened there by "
            "`cos revive --auto` while the chief runs; run it yourself with LEDGER_DIR set: a Claude Code session "
            "on Sonnet with Remote Control on, named `<ledger> decisions`, so you answer from the Claude app too",
            "one per ledger: <ledger>/asker.json records its pid and start time, conversation, Rex pane and directory; "
            "a second is refused while that process runs, saying where it runs",
            "it asks one decision at a time (an ask, or a ready PR not held) in Claude Code's question dialog, with "
            "no timeout; the chief never asks and never waits on you (README's The asker)",
            "`--wait`, run by the asker itself, blocks until a decision waits that it has not asked, then prints its "
            "question; it stats events.jsonl every 2 s and reads Restate at most once a minute, with no model turn")),
        ("doorbell", "<ledger> <agy pid> <Rex block> [<Rex session>]", "ring an idle agy chief when Reason holds its mail",
         "w", ("doorbell <ledger> <agy pid> <Rex block>",), (
            "started by `cos chief --harness agy` in Rex, not a command to type; it exits with the chief",
            "Reason hands an agy session its mail only at its next turn: this types one line into the chief's empty "
            "prompt while it is idle, checked again before Enter, and Reason's hook delivers the mail with that turn",
            "logs each ring to <ledger>/agy/doorbell.log")),
    )),
    ("FINISH", (
        ("check", "[<task>]", "run a lead's check at its worktree's HEAD and log it", "wL", ("check [<task>]",), (
            "runs the task's `check` field (`cos start --check`) from its worktree root as "
            "`bash -o pipefail -c \"<check>\"`, by default $LEDGER_AS's; "
            "refuses a done or dropped task, and a dirty worktree: commit first",
            "writes .cos/check/<sha>.log: sha, tree, command, host, start time, the output, then the exit and wall "
            "seconds; for development and the canary: `cos evidence` reads `cos verify`'s record instead",
            "adds .cos/ to the repo's info/exclude; the log goes through a temp file, so a killed run writes none "
            "and leaves an earlier log at the SHA as it was",
            "exits with the check's exit, or 1 when the check moved HEAD or left the worktree dirty")),
        ("verify", "[<task>]", "run a lead's check on its HEAD merged onto the default branch and record the verdict",
         "wL",
         ("verify [<task>]",), (
            "runs the task's `check` field as `cos check` does, by default $LEDGER_AS's, on its worktree's HEAD "
            "merged onto the tip of origin's default branch, fetched as the base, checked out under "
            "<state root>/verify/work/; a merge that conflicts fails with no check run; "
            "refuses a done or dropped task, one with no check field, and a dirty worktree: commit first",
            "the default branch tip's scripts/test.py --list names the units the head must run, before the check "
            "runs: it fails on a unit with no `ok` line, a unit dropped whose file neither the head's diff nor the "
            "tip's touches, no unit run, or a tree it cannot list; one whose file the head's diff changes is "
            "removed in diff, which passes; a check that exits non-zero, moves HEAD, changes tracked files or leaves "
            "a HEAD git cannot read fails too",
            "writes <state root>/verify/<sha>.json (and its log, <sha>.<attempt>.log): the verdict `cos evidence`, "
            "`cos queue` and `cos merge-verified` read at the PR head (README's Local check)",
            "prints `verify: pass|fail at <sha7> in <n>s: <record>` and each reason; exits 0 on a pass, 1 on a "
            "fail, 2 when it refuses")),
        ("evidence", "[--strict <40-hex head> <PR URL> <40-hex base>] <task>",
         "check a lead's evidence file against its PR head",
         "rL", ("evidence [--strict <40-hex head> <PR URL> <40-hex base>] <task>",), (
            "run it before you approve: it fails on a stale SHA, a failing criterion or no review place",
            "it fails when the lead's own Claude Code transcript, not a subagent's, shows no fresh-context Agent call "
            "(any subagent_type but fork) after the second the evidence SHA was committed: the brief check",
            "it prints `unverified: brief check: <why>` and does not fail when the transcript is not on this machine "
            "(a lead on another machine, or a Codex lead), the lead runs Code Mode, the SHA is not in the worktree "
            "or `cos audit` fails",
            "it fails unless the brief check's file at the PR head (.cos/brief-check/<head>.md: a `# sha: <head>` "
            "line, then `## Rules` as the one Rules heading and the first, `## Writers` and `## Deleting paths`; UTF-8) "
            "gives its Rules as `(none)` or lines `- R<n>: "
            "<rule> | asked by: \"<line>\"` or `- R<n>: <rule> | UNASKED`, each id once, and the evidence file's "
            "`rules` list, {id, rule, decision} with decision `asked <item>`, `assumption` or `removed`, each id once, "
            "carries each UNASKED id; on a pass it prints `rules: <n> asked, <m> unasked` and `unasked: <id> "
            "(<decision>): <rule>` per UNASKED rule",
            "a lead whose terms file (<brief>.terms.md) predates the rules list prints `unverified: rules: <task>'s "
            "terms predate the rules list` and does not fail, whatever its evidence's `rules` hold",
            "on a pass it prints the places to review first and what the lead left unproven",
            "with a `check` field it fails unless `cos verify`'s record at the PR head "
            "(<state root>/verify/<head>.json) passed that command, and prints `verify: <cmd> passed at <sha7> "
            "(<record>)` after `ok` (README's Local check)",
            "each entry of the evidence file's optional `consults` list, {teammate, thread, question, outcome}, prints "
            "`consult: <teammate> <thread>: <outcome>`, or `unverified: consult: <teammate> <thread>: <outcome> (no "
            "answer to <task> on that thread in this machine's teammate log)` when that teammate's requests.jsonl "
            "here has no answer on that thread logged from the task (`<task> via <sender>` for a teammate hosted "
            "here), so a lead cannot cite another lead's thread (a teammate on another machine logs there); a "
            "malformed list fails",
            "it fails without an independent review: a consult of a reviewer (a teammate named reviewer or "
            "reviewer-<x>) whose answer that log holds from the task, by another model family (claude, gpt or gemini) "
            "than the task's `model`, else its `harness`'s, at the PR head or at an earlier commit H followed only by "
            "merges of the base, the head landing on the PR's base commit as git's merge of H with it (`cos "
            "merge-verified --covers`, in COS_VERIFY_REPO when set, else the worktree), printed "
            "as `independent review: <teammate> <thread> (<model>) at <sha7>` (README's Independent review); git "
            "failing on that judgment fails as `independent review: could not judge the answer at <sha7>: <why>`",
            "or the chief's waiver, `ledger set <task> review_waived=\"<reason>\"`, printed as `review waived by "
            "driver: <reason>`; a waiver an actor other than driver set last, or a blank one, fails",
            "`--strict <head> <PR URL> <base>`, as `cos merge-verified` runs it, takes no waiver: only a reviewer's "
            "answer passes the independent review, one at an earlier head judged against <base>, the base tip the "
            "merger fetched, not GitHub's baseRefOid; it fails first when GitHub reads another head or the task names "
            "another PR (`<task>: head: ...`, `<task>: pr: ...`), and on evidence whose sha is short of that whole "
            "head (`<task>: sha: ...`)",
            "the task needs the fields pr, worktree and evidence; it reads the evidence file once, judging every "
            "field from that read")),
        ("audit", "<task|transcript.jsonl> <skill>...", "which named skills a lead ran, from its transcripts here",
         "rL", ("audit <task | transcript.jsonl> <skill>...", "audit --agent-after <epoch> <task | transcript.jsonl>"), (
            "reads the task's lead conversation, found as `cos cost` finds transcripts, and its subagents' "
            "transcripts",
            "per skill, each signal and its file:line: a Skill call naming it, a Read of (or a Bash command naming) "
            "a path ending <name>/SKILL.md, or an Agent call to the "
            "agent it spawns (comment-sicko for no-comments); else `none`",
            "a signal shows what the session did, not that it followed the skill",
            "exits 1 when a named skill has no signal, so a caller can gate on it, 2 when the transcript is not on "
            "this machine",
            "--agent-after prints the lead's first non-fork Agent call in the main transcript after that second, as "
            "`<subagent_type> <file>:<line>`, else `none in <transcript>` and exit 1; cos evidence asks it for the "
            "brief check")),
        ("close", "<task>", "close a lead whose PR merged or closed", "wL", ("close <task>",), (
            "the poller runs it on the lead's machine an ack delay after the lead's end notice (README's Auto-close)",
            "sets the task done for a merge, dropped for a close; refuses an open PR or a dirty worktree, and when "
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
        ("revive", "[--all] [--dry-run] | --auto", "reopen the leads a Rex kill or restart halted", "wL",
         ("revive [--all] [--dry-run]", "revive --auto"), (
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
            "exits 1 when any action failed; resuming a lead by hand lifts `--auto`'s stop on it",
            "`--auto`, which `cos serve` runs each minute on every machine, over every ledger here, unless "
            "`cos machine --write --auto-revive off` or COS_AUTO_REVIVE=0 in its environment, reopens an active "
            "no-PR lead that died uncleanly, with backoff, a cap and one pop-up; <state root>/.sessions/revives.json "
            "is its record",
            "`--auto` also reopens a ledger's Claude Code chief that died uncleanly once a lead wrote to it since, in "
            "a new Rex session, with the same backoff and pop-up, unless `cos machine --write --auto-chief-revive off`; "
            "<state root>/.sessions/chief-revives.json is its record",
            "`--auto` also reopens a ledger's asker beside its chief, on any harness, while the chief runs in a Rex "
            "pane and the asker's process is gone (a pane closed by hand included), with the same backoff and pop-up; "
            "<state root>/.sessions/asker-revives.json is its record")),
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
        ("restart-me", '[--force] ["<note>"]', "have your own Claude Code session restarted in place, then continue from note",
         "w", ('restart-me [--force] ["<note>"]',), (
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
            "3 failed tries, a launch /restart cannot carry over, or 30 minutes, drop the request and tell the chief "
            "of the task the session leads, else you by pop-up",
            "a keystroke or WAKE landing between the last idle check and the Enter still meets the /restart: "
            "the window is narrowed, not closed")),
        ("merge-verified", "[--auto] [--dry-run]", "merge each PR you approved to merge when verified, once it is",
         "w", ("merge-verified [--auto] [--dry-run]", "merge-verified --covers <H> <H'> [--base <ref>]"), (
            "a standing approval is yours alone, given at the PR, its base and the head shown, for a PR whose repo "
            "is on the merge list (`cos machine --write --merge-repos`, never a Corgea repo) and whose URL is exactly "
            "https://github.com/<owner>/<repo>/pull/<n>: `cos decide --standing <id>@<sha>...` (or `--sha <sha>` with "
            "one id; the whole head, 40 hex digits), `cos queue --serve`'s Merge when verified, or that option in the "
            "asker's question, each refused "
            "unless the PR, base and head shown are the item's still; it records `ledger decide --standing --sha "
            "<head> --pr <url> --base <branch>`, and `cos queue` lists the PR as merging when verified, where it "
            "takes no approve, until it lapses, you reject the PR (its ready or stalled row) or its repo leaves the "
            "list; to withdraw it meanwhile, have the chief send the PR back (`ledger set <lead> held=<its head "
            "sha>`), which lapses it",
            "for each open task with one, at its PR's head H' as Restate last read it, after fetching the PR's head "
            "and base branch from GitHub's own repo (https://github.com/<owner>/<repo>.git, never the lead's origin) "
            "into a bare repo of its own (<state root>/.verify/<owner>/<repo>.git, no hooks, no system or global "
            "config), it merges at H' (`--squash --match-head-commit`) once the PR is ready and MERGEABLE, its after= "
            "PR merged (an after= naming no task, `-` among them, waits, as `cos queue` and the asker's question "
            "hold it), its check log at H' passes (of the check field and of H') and `cos evidence --strict <H'> <url> "
            "<B>` passes, which judges that head and PR alone, takes a reviewer's answer, at an earlier head judged "
            "against B, and never the chief's review_waived, and H' keeps the approval at H: each commit on H''s "
            "first-parent line back to H a merge whose second parent is in the base branch's tip B, and what H' lands "
            "on B (its tree when it holds B, else git's merge of H' with B; one that conflicts waits) git's merge of "
            "H with B (`--covers`)",
            "right before it merges it reads GitHub (the PR open, ready and at H' in the repo approved, its base's tip "
            "at B, no merge queue on its base, neither GitHub's merge queue nor auto-merge holding it, a squash merge "
            "allowed, review threads resolved on every page, a page at a time, at most 11), then the check log at H', "
            "then `cos evidence --strict` (run there alone, unless another wait has it run in the judgment), both "
            "judged before GitHub's readiness once GitHub reads H' and B, so their lapse wins, then the ledger last "
            "(its board for the task's after=, then the task's fields and history from one `ledger show`: the task "
            "open, its held, pr, after, worktree, evidence, check, model, harness, review_waived, mode and "
            "lead_conversation, and the approval), and waits on any change but another base, an open review thread "
            "or changes requested, more review thread pages than it reads, GitHub naming the PR in another repo, a "
            "merge queue or auto-merge, a repo with no squash merge, a check log at H' now failed or of another "
            "command or head, or failing evidence, which lapse it; open risk: a base moved or retargeted between that "
            "read and the merge is not judged",
            "it merges by squash alone, which lands git's merge of H' with B as one commit: a repo that allows no "
            "squash merge lapses the approval, telling you `the repo allows no squash merge, and cos merges by squash "
            "alone, never by a merge commit; merge it yourself` (or `never by rebase`), naming its default method",
            "a merge is recorded and told once GitHub reads the PR merged at H'; one GitHub took but has not made (a "
            "merge queue's) lapses the approval at once, telling you `GitHub queued #<n> to merge at <sha7>; watch it "
            "or dequeue it`: no run waits on it or submits it again",
            "a lapse notes standing-lapsed:<seq>: <why> on the task first, which ends the approval, then asks you why, "
            "naming the approved PR (key standing-lapsed:<seq>), and notes standing-told:<seq>; a failed ask is asked "
            "again by the next run, which merges nothing, from the ledger alone with no read of the PR or Restate "
            "down; the PR returns to `cos queue`, ready or not, read or not, with `approval lapsed: <why>` under its "
            "row until you decide that PR after the lapse; it lapses when the task names another PR, GitHub another "
            "repo, the PR another base, on a commit of the lead's own, a merge of anything but the base or anything "
            "landing but git's merge of H with B, a committed merge attribute on a path the merge touches, an empty "
            "directory anywhere in what lands (a squash may drop it), no check field or a check log of another "
            "command or head, the check or `cos evidence` failing at H' (evidence at a SHA short of H' among it), "
            "evidence on a waiver alone, held= at H', open review threads or changes requested, more review threads "
            "than it reads, a merge queue or auto-merge, a repo with no squash merge, or a PR closed, or merged by "
            "another, as Restate or GitHub reads it right before the merge; anything else waits, a git or gh failure "
            "with one stderr line, and a fault of its own judging one PR waits that PR alone, with one stderr line, "
            "the sweep going on to the next and the run exiting 1",
            "each wait notes on the task what it waits on, standing-waits:<seq>@<sha7>: <why> (a failed call's why "
            "without its own words), when that changed since its latest such note; `cos queue` and `cos board` show "
            "it; `--dry-run` notes nothing",
            "a merge tells the lead and you, naming both heads and the merge method; it reads the evidence and the "
            "check log, never reruns them",
            "`--covers <H> <H'>` runs that rule alone in this directory's repo, from git alone (no restate-server, "
            "ledger or human check), its base B `--base` (a ref or oid), else origin/HEAD: no merge attribute "
            "committed in H, B or what H' lands on B applies to a path H or H' does not hold as B does (GitHub's "
            "merge reads it, the verifier none), what lands holds "
            "each path `git merge-tree --write-tree H B` merges cleanly as merge-tree writes it (blob and mode, no "
            "path more or fewer), its root tree is git's merge's with the conflicted paths as it holds them (no "
            "empty directory more or fewer), and each it reports conflicted is a text file of one regular mode in H "
            "and B's one merge-base, H, B and what lands, holding both sides' line edits from that merge-base, which "
            "may not "
            "overlap (one base line changed by both, or an insertion by both at one place; edits to adjacent lines, "
            "which git calls a conflict, are both applied, unless a line with no newline at its end would run into "
            "the next); a conflict git reports of any other kind than one in a file's lines (`git merge-tree -z "
            "--messages`; a directory renamed to more than one place, say) voids, beside a text conflict or alone, "
            "as does anything else, naming what lands and the path; git judges it in a bare repo of the verifier's "
            "own, reading no system, global or lead config, no system attributes file and no info/attributes; it "
            "prints `keep: ...` and exits 0, or `void: <why>` and exits 1, or 2 on bad usage, a git failure or a "
            "merge of H' with B that conflicts, and writes nothing in that repo; `cos evidence` takes a review at an "
            "earlier head by it, failing as `could not judge` on its exit 2, which this waits on",
            "`--dry-run` reads all a run reads, the reads right before the merge included, prints each verdict and "
            "writes and merges nothing; `--auto`, which `cos serve` runs each minute on the orchestrator unless `cos "
            "machine --write --auto-merge off` or COS_AUTO_MERGE=0 in its environment, prints only what it did; it "
            "refuses unless you run it, as `ledger decide` checks (no agent marker, no agent CLI above it, a "
            "terminal), and `--auto`, which has no terminal, skips that alone")),
        ("watchdog", "[--auto]", "nudge a quiet lead with no PR, then tell its chief, then you", "w",
         ("watchdog [--auto]",), (
            "`cos watchdog` prints each lead it watches, in every ledger here: what its session or pane reads, for how "
            "long, and what `--auto` would do, then each PR task's subscribe or item for its chief that `--auto` "
            "would send; it writes and sends nothing (README's Lead watchdog)",
            "it watches a lead whose task is active with no pr and no wait_for, with no open inbox item on its task, "
            "from it or to it, that runs in one live pane here",
            "idle 4 minutes nudges the lead once; waiting on a prompt or a Rex pane in error 150 s, or busy or shell "
            "with no status change, transcript or subagent write for COS_HUNG_MIN minutes (30), tells its chief",
            "15 minutes with no progress after a delivery goes to the next rung: its chief, then a pop-up to you; a "
            "send queued for an offline session is not a delivery, and a Reason failure tries the same rung next "
            "minute",
            "a task with a PR its Restate PR object does not list the lead of (an unseen push) subscribes its lead; "
            "a PR read open whose wake no live session takes (missed, or a flagged or ready head with its lead's "
            "pane gone and no other active owner) files one orphan:<hash> item per wake key for the chief and rings "
            "it until Reason delivers it or finds no live chief (README's PR tasks)",
            "`--auto`, which `cos serve` runs each minute on every machine unless "
            "`cos machine --write --auto-watchdog off` or COS_AUTO_WATCHDOG=0 in its environment, keeps its "
            "record in <state root>/.sessions/watchdog.json")),
        ("failover", "[--dry-run] | --auto",
         "move a lead, chief or asker whose Claude account hit its usage cap to the next one",
         "w", ("failover [--dry-run]", "failover --auto"), (
            "one pass over this machine's leads, chiefs and askers, a lead or chief moved in the same conversation "
            "(README's Account failover)",
            "an account is the default (no CLAUDE_CONFIG_DIR) or each ~/.claude-* directory holding .claude.json; a "
            "session is capped when its transcript's last reply is Claude Code's usage-limit error, never a 429 or 529",
            "at a safe point (idle by its registry, its prompt empty) it sends its process SIGTERM, typing nothing, so "
            "no dialog that opens meanwhile takes it, only while its prompt, read again first, is still empty and then "
            "that process is its pane's foreground, still the one found and registered idle with that conversation, "
            "and once strong evidence shows its end within 30 s (ps reading its pid gone, or, ps unread, its registry "
            "entry absent, its stat raising FileNotFoundError, and its pane on its shell or its block one Rex itself "
            "no longer finds, by a not-found naming that block (any other error or reply tells nothing), whatever its "
            "role, never by a listing, together; ps reading it still there, read once more just before the mark, shows it "
            "runs and vetoes the move, a registry entry stat fails on "
            "otherwise says nothing, ps gets only what is left of the 30 s, its last read too, the 30 s checked again "
            "just before the mark, a sign read "
            "later counts for nothing, and with weak, unknown or no evidence you get one pop-up, nothing moves and its "
            "cap stays recorded) only then marks its conversation, as a clean exit's hook does (so `cos "
            "revive --auto` leaves it), tells its PRs nothing, as after an unclean exit, so a wake it holds waits for "
            "the resumed session, whose SessionStart hook gets it again in the same conversation unless an earlier "
            "delivery already marked it started (it resumed a session, or a session start printed it): then "
            "nothing prints and it keeps that delivery's ack timer, or for a copy's "
            "take, which is offered it, else its ack timeout hands it on, copies the transcript to the next account "
            "that is not capped, and "
            "resumes the same conversation there: a lead with `rex-agents resume --env CLAUDE_CONFIG_DIR=...`, as "
            "`cos revive --auto` resumes one, cos closing its old pane only when it is a husk (a bare shell with no "
            "agent status records), as `cos revive` does (any other pane Rex still has once its process ended stays "
            "as it is, with one pop-up naming it as Rex's own read of that block once the resume ran, failed or not, "
            "finds it, still open, a husk its placement left included, or unreadable; a resume rex-agents refuses "
            "while a pane it lists runs the lead counts only once cos finds the lead's new pane, never the one it "
            "left, else it fails with the pop-up), "
            "a chief with `cos chief --resume` run as the command "
            "of a new Rex session (as `cos revive --auto` reopens one), its pane read only in that session, from the "
            "one live process chief.json "
            "records there (its blocks read in one inspection of it, so one recorded outside it never counts, and "
            "one that does not list its windows, layers and blocks as lists, each block with an id, decides "
            "nothing), "
            "once it runs on that account and Claude Code there registers it with its conversation, "
            "while that process is in front, its old pane left as it is; a prompt holding text (a draft, "
            "or a `continue` Claude Code left) or one cos cannot read gets no SIGTERM and one pop-up per cap naming "
            "its pane, never what it holds",
            "a dialog is read only as the complete menu its pane's screen ends with, one ❯ at most (an earlier menu "
            "above it or a wrapped heading reads as none); a capped session on Claude Code's usage-cap dialog gets Esc "
            "alone, its cancel, which stops and waits as `1. Stop and wait for limit to reset` does and picks no row, "
            "from any cursor row and in any row order (Claude Code 2.1.337's bundle binds Esc there to the dialog's "
            "cancel, as a probe saw on the copy dialog, built the same way; not run live on that dialog; no digit, "
            "which picks whatever row holds its number, no Enter), only with its own process in front and registered "
            "with the conversation cos found, waiting for no permission prompt, then waits out the idle window; "
            "another registration gets no key, and a dialog still showing, or a pane no capture reads, 30 s after the "
            "Esc no further key, the pass saying which (it says it answered only once a capture shows the dialog "
            "gone); SIGTERM goes only while that process still registers that conversation",
            "a conversation in more than one pane, counted across every session found, is not moved, with one pop-up "
            "per cap naming its panes; nor is a lead or chief whose copy would overwrite a file there that holds what "
            "the original lacks (an earlier copy, its first bytes, is overwritten), or whose transcript or the "
            "directory beside it holds a link, which cos never follows, or whose transcript is gone or no regular file "
            "(a file named as that directory is never copied): no SIGTERM, and one pop-up per cap naming the file or "
            "link; the copy puts each file in place only while that place is as its check found it (absent, or the "
            "same size and still the original's first bytes), so a file written there meanwhile stops it",
            "a session is pending from just before its resume launches until the Claude Code cos pinned in its pane "
            "(by pid and start, once ps reads it and Claude Code there registers it with the conversation moved, a "
            "lead's in the one pane rex-agents lists for it, never the one it left, its Claude Code registering that "
            "conversation or a copy's branch, so a worker that only shares its label and owner is never taken) runs "
            "there, its registry idle, busy or shell, never "
            "waiting, with its prompt the last thing on screen, below it only its footer, each line blank or indented, "
            "one numbered status line included (a ❯ row, two numbered rows or a menu's footer is a menu, there and in "
            "the draft check before the stop), read so again after the ledger writes the move, and again, the same "
            "conversation running, after any transcript that read names was read, never while either copy dialog "
            "shows, and is not moved again meanwhile; a pane Rex or ps cannot read, or that runs none yet or a shell "
            "in front of that process, decides nothing, and one that runs another Claude Code is left alone after one "
            "pop-up; on Claude Code's account-copy dialog or its confirmation it waits on one ask to the human per "
            "ledger (key failover-copy:<hash of each session's id, accounts and cap>, options wait then copy, so the "
            "recommended one is wait), once a lead's PR can be read and Claude Code there registers the pinned process "
            "with the conversation moved, waiting for a dialog open, and only while a lead's task, read again just "
            "before, has the lead and owner of its move, else it is dropped, with a pop-up each pass, until one went, "
            "while the asker is down, cannot be read or is capped; cos presses no key for a copy: on copy, each "
            "session named gets one pop-up while Claude Code registers the pinned process there with the conversation "
            "moved and then a fresh read shows either dialog, the copy it asks for saved as expected only then, and "
            "both read so again just before, naming it, its task and the PR its ask named, its ledger, its new "
            "account, the ask, its pane and the rows to pick there (`Copy to ... and continue`, then `Continue`), one "
            "that fails tried again next pass, and it is moved once it runs there, decided or not; any other decision "
            "of the human's (a bare approve too) gets Esc alone from any row on each pass either dialog shows, on the "
            "confirmation and then on the copy dialog, which never copies, each Esc only once a read shows its dialog "
            "(30 s at most, a screen cos cannot read showing nothing), the pinned process checked in front and "
            "registered with the conversation moved, waiting for a dialog open (a permission prompt behind a stale "
            "screen gets no key), and a last screen read, one that stops short tried again next pass; `cos revive "
            "--auto` resumes it on the account it left at its reset (a lead's held_until, written only while its task "
            "has the lead and owner of its move, a chief's chief.json held, only while that names its conversation; no "
            "resume path resumes it earlier, and a new lead or owner drops the hold); an ask anyone else closed is "
            "filed once more for its sessions alone and acts on nothing, and one then running on its new account is "
            "still moved",
            "a failed ledger set of account= or held_until keeps the session pending for the next pass, past its day "
            "too (moved is said only once account= is set, written only while the task has the lead and owner of its "
            "move, and a read after it still finds the session running there, and only then is a lead's task's "
            "failover: line queued, in the save that ends its pending entry), and a failover: line or an answer to an "
            "ask the ledger refused is sent again each pass, a line the ledger's events hold from failover with its "
            "move's key not again, nor any while those events cannot be read",
            "a session still pending a day after its resume pops you up once and cos stops watching it",
            "a copied lead is moved once its pane's Claude Code registers the copy's id (or keeps the old one 2 "
            "minutes from that copy's first run, each dialog its pane shows starting that over); whenever the id it "
            "registers differs from the one moved or its rex-agents record's, that conversation, the first the pinned "
            "process registers past the one moved, pinned then, takes, once its rex-agents record names it, the wakes "
            "of the PR its lead has, recorded or found from its branch (PR.subscribe with take, its owner read back; "
            "no PR.decline), and its task's lead_conversation, its process's registry read again just before and "
            "showing it running that conversation (no entry read: no write that pass); a "
            "conversation other than the one moved "
            "counts only as a copy's branch, its transcript (the one regular file of that name, by device and inode, "
            "in any project directory under the new account; two or more wait, a link to it or a directory of that "
            "name none) holding the move's cap record (a record with the cap's uuid that reads "
            "as a cap, not a line that quotes it), and never one with a transcript there before the move or pinned "
            "before, so a /resume of another task's conversation or of an earlier copy takes nothing (project "
            "directories cos cannot list hold a lead's SIGTERM back), and one whose transcript does not tell yet "
            "(none, empty, its last line unfinished, or a cap uuid that is no string) holds the move, with no write, "
            "and the rebind; the pin and its rebind are set up at the first confirmed move, or on the pass that first "
            "sees a copy's branch run, its ledger read or not, saved before account=, so neither a retry of account= "
            "nor a pass after one that died there sets one up for a conversation run since, and the read after "
            "account= pins again, so a copy registered during that write counts, and counts a copy dialog it shows as "
            "an opening; a later branch replaces it only once per opening of the moved conversation's own copy dialog, "
            "registered so (never a usage-cap menu), and a move that ends with one opened since its last branch leaves "
            "its rebind to take the next branch, which waits, with no take and no drop, while the registry cannot be "
            "read or names the one moved or the branch pinned; while the move is pending a rebind waits on any change, "
            "and while a later move of that session expects a copy an earlier rebind takes nothing while the registry "
            "cannot be read or names the branch pinned, and after it another conversation, or a first one that is no "
            "copy, stops it, with no write, no take and one pop-up; a later wait whose Esc went stops it before its "
            "hold, on the pass that holds it too; each pass retries what is left, its transcript read again before "
            "each write (a second file of its id: no write), and a day after the move pops you up "
            "once if it is stale; a task given to another lead, read again just before each take, drops it",
            "a capped asker idle or shell (its background `cos asker --wait`) gets SIGTERM only while asker.json still "
            "records the asker found, its pid, start and conversation, and that process is its pane's foreground, read "
            "again just before the signal (a failed signal records no move), and a fresh one opens beside its chief "
            "(on any harness) on the next account, said moved once asker.json records it there and Claude Code there "
            "registers it, unless asker.json records another that runs: no copy, no ask",
            "a session stays on its new account after the reset; with every account capped nothing moves and you get "
            "one pop-up per earliest reset",
            "`--dry-run` prints what it would do, the pending sessions' next steps by their asks (on a copy, the "
            "pop-up it would send, or that it waits for the human's copy) and the rebinds, the answers no pending "
            "session waits on and the failover: lines its ledger's events lack (or that one waits while those cannot "
            "be read) included, and changes nothing; while rex-agents cannot be read a pass reads no pane but still "
            "pops up about asks and sends the answers and failover: lines it keeps; `--auto`, which `cos serve` runs "
            "each minute on every machine unless `cos machine --write --auto-failover off` or COS_AUTO_FAILOVER=0 in "
            "its environment, keeps its record in <state root>/.sessions/failover.json",
            "known limits: another writer or a link on the copy's files while it runs -> turns lost or a file never "
            "compared copied, and a copy's transcript replaced or a second one added between the rebind's read and its "
            "write -> that write (PR take, lead_conversation) goes through; the usage cap's Esc rests on Claude Code's "
            "bundle, not a live run -> one another live prompt takes first leaves the dialog up, and a stale frame of "
            "it gives a live prompt the Esc, which cancels what Esc cancels there (an automatic continue, say); a copy "
            "made entirely within the account= write, after an earlier copy's branch was pinned -> its task and PR do "
            "not follow it; a copy that drops the cap record's uuid, which the branch test assumes Claude Code keeps, "
            "or one read while it ends on a whole line before that record -> moved, its task and PR left behind; a "
            "reopened chief whose cos chief records no live process for it in chief.json on its new account in the Rex "
            "session its launch named, or two there (one ps cannot read, or one that runs recorded with no start, counting), whose "
            "process Claude Code there "
            "never registers with its conversation, or whose launch reply Rex lost -> no pane read, pending until its "
            "day's pop-up; a chief brought up by hand after Rex refused its rex new -> not adopted, its copy dialog "
            "unasked, pending until its day's pop-up; an ask whose committed reply was lost, retried once its task "
            "names another PR -> the copy pop-up names the later PR; a cap record with no uuid or a non-string one -> "
            "a copy of its session never confirmed, pending until its day's pop-up; two moves of one session on cap "
            "records with no uuid -> one failover: line for both; a session no strong evidence shows ended within 30 s "
            "of its SIGTERM -> never signalled again for that cap, one pop-up, and a lead or chief that ended later "
            "resumes on the account it hit and moves on its next cap there, an asker that ended later reopening on the "
            "next account not capped; `cos machine --write --auto-revive off` -> a session held after the human's "
            "wait, or one whose end showed only after its 30 s, stays closed until you run `cos revive --auto`, "
            "through which both resume (plain `cos revive` reopens no chief, and refuses a held lead until "
            "its reset), save a chief whose end showed late, which it reopens only once a lead wrote to it: run "
            "`cos chief` in its repo; `--auto-chief-revive off` -> `cos revive --auto` reopens no chief, held or "
            "not: run `cos chief` in its repo for one whose end showed late, and for one held after the human's "
            "wait, once its reset passed, `CLAUDE_CONFIG_DIR=<dir> cos chief --resume <id>` there, <dir> its "
            "chief.json's held config (`env -u CLAUDE_CONFIG_DIR cos chief --resume <id>` when null, the default), "
            "since bare `cos chief` resumes on the account chief.json last recorded; a Rex read of its end still "
            "running when its 30 s are up -> "
            "the pass waits "
            "until Rex answers or its call times out, its answer counting for nothing (ps gets only what is "
            "left); text typed into its prompt between cos's last read and its SIGTERM -> "
            "lost with the session; a lead's old pane Rex still has once it ended that is no husk -> not closed, "
            "rex-agents "
            "refusing the resume while that pane carries the lead's label, so one pop-up naming it with the line to "
            "run once it is closed, a resume read as live by that pane alone included, and no pass takes that pane "
            "for the one it resumed in; a program that takes over a lead's husk pane between cos's husk read and its "
            "close inside rex-agents' placement -> closed with it, as `cos revive --auto` closes a husk, since "
            "passing no pane would fail every move whose old pane Rex left a husk; a resume whose reply rex-agents "
            "lost, read as live, whose new pane the listing right after does not show -> the failure pop-up though "
            "it runs, and a later pass moves it; a copy whose lead's rex-agents record is rewritten late, or never -> "
            "the PR's wakes and its task stay with the conversation it left until that record names the copy, one "
            "pop-up a day after the move; a fork made after the move sharing the lead's label and owner, its history "
            "carrying the move's cap record, while the lead sits unlisted on its copy dialog -> the fork can get "
            "account= and moved while the real lead waits on that dialog, its PR and lead_conversation waiting for "
            "rex-agents' record; a /resume in the copy's process while the rebind's take looks up the copy's Reason "
            "address -> the take and the task go to the conversation it left, and a rex-agents record rewritten "
            "while the rebind looks up its PR -> the PR moves while lead_conversation does not; a pending entry an "
            "earlier build of this branch wrote with no old (no machine ran those builds) -> no step on it, but its "
            "saved rebind can still take the PR and write lead_conversation and an open ask still gets its pop-up; a "
            "Rex reply for the chief's pane that is JSON but no object ([42], say) as a capped asker moves -> the "
            "asker stopped, no fresh one, the pass ended with no pop-up; `cos revive --auto` reopens it once Rex "
            "reads that pane again, or run `cos asker` there")),
        ("promises", "[--auto]", "fire each held promise and wait_for whose trigger holds, once, to its chief", "w",
         ("promises [--auto]",), (
            "`cos promises` prints each held promise (a request filed with `ledger request --when`, or given one with "
            "`ledger set <req> when=`) and each task's wait_for, in every ledger here, with each term and whether it "
            "holds now; it writes and sends nothing (README's Promise triggers)",
            "terms, all of which must hold: <task> or <ledger>/<task> done or dropped, a PR URL its PR object reads "
            "merged or closed (PR.get on the ingress), a UTC time passed, queue<N (cos queue's ready and stalled "
            "items), leads<N (open tasks with a lead in the ledger), load<N (this machine's 1-minute load average); "
            "one it cannot read does not hold this pass",
            "`--auto` files one `FIRED` inbox item for the driver, keyed fired:<req> (fired:<task>), with `ledger "
            "fire`, which writes it only while the trigger is still due and unfired since it was set, then rings the "
            "ledger's live chief as `cos tell` does; with none it waits in the inbox",
            "`--auto` runs in `cos serve` each minute on every machine unless `cos machine --write --auto-promises "
            "off` or COS_AUTO_PROMISES=0 in its environment")),
    )),
    ("LEARN", (
        ("retro", "[--since <time>]", "one JSON line per closed task", "r", ("retro [--since <time>]",), (
            "`--since <time>` keeps the tasks closed after it",
            "`cos distill` reads these records")),
        ("distill", "[--dry-run]", "turn the week's retros into draft PRs", "w", ("distill [--dry-run]",), (
            "`cos distill --dry-run` previews the run, the suggestion box's triage and the closed tasks retro read "
            "first, and opens and files nothing",
            "triages the suggestion box (`cos flag --idea`) each run, an empty week included: folds the ideas by "
            "cause, writes the ranked backlog to <state root>/distill/<date>.suggestions.md, and asks you about the "
            "top 3 at most a week in `cos queue`, none while it holds COS_QUEUE_MAX items (5)",
            "fails with a notice, keeping its cursor, when retro reads no closed task while a ledger shows one "
            "closed since the last good run",
            "`cos serve` runs it at the weekend on the orchestrator; it needs the cos source repo at COS_SRC "
            "(~/Code/cos)")),
        ("cost", "[--since <YYYY-MM-DD>] [--json]", "tokens and your touches per PR, from this machine's transcripts",
         "r", ("cost [--since <YYYY-MM-DD>] [--json]",), (
            "run it where the transcripts are (the laptop, not the mini): it reads each transcript changed since the "
            "date (default 7 days ago) under CLAUDE_CONFIG_DIR (else ~/.claude), COS_LEAD_CONFIG, ~/.claude and each "
            "~/.claude-<account> holding .claude.json (not a backup such as ~/.claude-work.bak), subagents included",
            "charges each API call once to the PR of the worktree and branch it ran in: a ledger task's worktree on "
            "its branch, the default branch or none, a PR subscriber's worktree on the PR's branch, else the PR "
            "GitHub names for that repository and branch (never a detached HEAD; a fork's PR is not one)",
            "a call recorded on the default branch or none in a worktree under .worktrees/ is looked up by the "
            "worktree's own branch, since Claude Code keeps the branch a session started on; elsewhere the default "
            "branch is not looked up",
            "of the PRs that place a call, it goes to the first opened that had not ended when it ran, else to the "
            "last that ended within a day before it; a later call is on no PR's branch",
            "per PR: its state, its tokens before and after the PR opened and inside wake windows, in units (input "
            "1, cache write 1.25, cache read 0.1, output 5), human and peer prompts and WAKE receipts (each counted "
            "once across a forked transcript's copies), your decisions, Stop-hook nudges and would-nudges from "
            "stops.jsonl, and acks",
            "the summary covers the PRs merged since the date: median and p90 units, human "
            "prompts and decisions per PR, and the share spent in wake windows; then the units on PRs closed "
            "unmerged; the cohort line (calls read = charged to a PR + on no PR's branch, then the unreadable "
            "transcripts and Codex sessions it cannot count); and the five places (repository root, else cwd, and "
            "branch) with the most units on no PR's branch",
            "one admin SQL query and one GraphQL call per owner and 50 PRs or branches; it writes nothing",
            "a failed read (the Restate admin API, gh) is one stderr line and exit 1, with the rest still printed "
            "and the text report ending in an `incomplete:` line; a repository or PR GitHub says does not exist is "
            "an answer with no PR, not a failed read")),
        ("improve", "metrics|mine|sample|score|decisions", "Phase 0's turn metrics and correction miner, from this "
         "machine's transcripts, and how often the human takes the chief's recommendation", "w",
         ("improve metrics [--weeks <n>]", "improve mine [--days <n>] [--max-budget-usd <usd>] [--batch <n>]",
          "improve sample [--seed <n>]", "improve score <sample file>", "improve decisions [--weeks <n>]"), (
            "Phase 0's instruments from docs/recursive-self-improvement.md (README's Self-improvement), by hand; it "
            "reads this machine's Claude Code transcripts only, as `cos cost` does, so run it where they are",
            "it writes under $COS_STATE/improve/ only (default ~/.local/state/cos/improve/, never beside a "
            "LEDGER_DIR): the directory 0700 and turn-quoting files 0600, since turns quote customer code",
            "metrics writes <state root>/improve/metrics/<ISO week>.json: product and overhead typed turns, merged "
            "product changes, turns per change and the guardrails",
            "mine labels each new typed turn with one `claude -p` on Sonnet per batch, under --max-budget-usd "
            "(default 5); a rerun labels only turns it has not",
            "sample writes 100 turns to label (50 the miner flagged as corrections, 50 not); score prints precision "
            "and recall on corrections",
            "decisions reads the ledgers under the state root and writes <state root>/improve/decisions/: per ISO "
            "week, kind and ledger, how often the human took the chief's recommendation (Wilson 95%), a holdout of a "
            "baseline and a bucket predictor, and the bucket's shadow guesses, which nothing acts on; `cos serve` runs it before each weekend distill",
            "product repos: ${XDG_CONFIG_HOME:-~/.config}/cos/improve.json, {\"product\": [\"<owner>/<repo>\", ...]}")),
    )),
    ("RECORDS", (
        ("ledger", "<verb> [args]", "run ledger: the same command as `ledger <verb>`", "wL",
         ("ledger <verb> [args]",), (
            "`cos ledger -h` lists the verbs: new request set say ask answer decide inbox board show stats recall",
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
                          each teammate's log (teammates/<name>: profile.json, requests.jsonl)
  XDG_CONFIG_HOME         your model limits live in ${XDG_CONFIG_HOME:-~/.config}/cos/limits.json, global
                          teammates in ${XDG_CONFIG_HOME:-~/.config}/cos/teammates
  COS_LEAD_CONFIG         the Claude Code config directory for leads and `cos profile`
                          (default $CLAUDE_CONFIG_DIR, then ~/.claude); `cos start --account` overrides it
  REASON_NETWORK          the reason-network command (default ~/.reason/bin/reason-network)
  REX_SERVER              `cos install-launchd` copies it, with PATH, into the com.0xjgv.cos and cos-doctor jobs
  COS_RESTATE_INGRESS     restate-server's ingress (default http://127.0.0.1:18080); `cos install-launchd`
                          copies it into com.0xjgv.cos, whose host replies to the orchestrator's there
  COS_RESTATE_ADMIN       restate-server's admin API (default http://127.0.0.1:19070)
  COS_SRC                 the cos source repo `cos distill` works in (default ~/Code/cos)
  COS_POLL_S              seconds between `cos durable serve`'s GitHub reads per owner (330)
  COS_POLL_HOT_S          the same while a PR has checks running, a fresh head or a wake to confirm (60)
  COS_SETTLE_MAX_MIN      minutes a durable wake waits for its confirming read at most (10)
  COS_QUEUE_MAX           `cos start` refuses a new lead while this many PRs (5) wait on you in `cos queue`
  COS_LOAD_MAX            `cos start` refuses a new lead while the 1-minute load is at or over this much a core (3)
  COS_CHIEF_FORCE         1: `cos chief` starts even while the ledger's recorded chief is live
  COS_HUNG_MIN            minutes with no Rex status update before `cos board` calls a working pane hung (30),
                          and with no write before `cos watchdog` tells a busy lead's chief
  COS_STALLED_MIN         minutes with no GitHub activity before `cos queue` lists an open PR stalled (120)"""


def tags(marks):
    return ["[read]" if "r" in marks else "[writes]"] + ["[LEDGER_DIR]"] * ("L" in marks)


def usage(name):
    return "usage: cos " + "\n       cos ".join(COMMANDS[name][4])


def index():
    width = max(len(f"{name} {args}") for name, args, *_ in COMMANDS.values()) + 2
    lines = ["usage: cos <command> [args]",
             "       cos help <command>   its usage and hints",
             "       cos help env         the environment cos reads",
             "",
             "[read]        reports only, or refreshes its own snapshot",
             "[writes]      changes a ledger, a file, a session or GitHub",
             "[LEDGER_DIR]  acts on the ledger $LEDGER_DIR names: run it in a chief's or a lead's shell"]
    for stage, group in HELP:
        lines += ["", stage]
        for name, args, summary, marks, _, _ in group:
            access, *ledger = tags(marks)
            lines.append("  ".join([f"  {f'{name} {args}'.rstrip():<{width}}{access:<8}", summary, *ledger]))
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
    if len(args) == 3:
        text = text.replace("CHIEF", args[2])
    sys.stdout.write(text)
    return 0


def memory(args):
    given = args[2::2]
    if args[:1] != ["migrate"] or args[1::2] != ["--config"] * len(given):
        print(usage("memory"), file=sys.stderr)
        return 2
    return chief_memory.migrate(repo()[0], given or chief_memory.configs())


def launch_profile(args):
    if args in (["-h"], ["--help"]):
        print(usage("profile"))
        return 0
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
    return rc


def pr(args):
    if len(args) != 1:
        print(usage("pr"), file=sys.stderr)
        return 2
    target, task, url = args[0], None, ""
    if prstate.URL.search(target):
        url = target
    ledger_dir = os.environ.get("LEDGER_DIR")
    if ledger_dir:
        try:
            done = subprocess.run(["ledger", "board", "--all", "--json"], capture_output=True, text=True, timeout=20)
            tasks = json.loads(done.stdout)["tasks"] if done.returncode == 0 else []
        except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
            tasks = []
        pr_of = lambda t: (t.get("fields") or {}).get("pr") or ""
        found = [t for t in tasks if (url and pr_of(t) == url) or (not url and (
            target in (t.get("id"), t.get("lead")) or (target.isdigit() and pr_of(t).endswith(f"/pull/{target}"))))]
        if len(found) > 1 and not url:
            print(f"cos pr: {target} matches {', '.join(t['id'] for t in found)}; pass the PR URL", file=sys.stderr)
            return 2
        if found:
            task, url = found[0], url or pr_of(found[0])
    if not url:
        where = f"no task {target} with a PR in {ledger_dir}" if ledger_dir else "LEDGER_DIR is not set"
        print(f"cos pr: {where}; pass the PR URL", file=sys.stderr)
        return 2
    s = prstate.state(url)
    if s is None:
        print(f"cos pr: gh read of {url} failed", file=sys.stderr)
        return 1
    print(prstate.show(s, task))
    return 0


def _conv():
    return identities.current()


def _pr(target):
    m = prstate.URL.search(target)
    return m and prstate.pr_key("https://github.com/{}/{}/pull/{}".format(*m.groups()))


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
    # Where the session runs: cos-actions on its machine (person, its address's first part) delivers each wake to it.
    sub = {"conv": conv, "address": address, "worktree": os.getcwd(), "via": "watch", "person": address.split("/")[0],
           "pane": os.environ.get("REX_BLOCK") or "", "cwd": os.path.realpath(os.getcwd())}
    try:
        ingress.call("PR", url, "subscribe", {"sub": sub, "take": take},
                     idem=f"watch:{url}:{conv}:{str(take).lower()}:{uuid.uuid4().hex[:12]}", timeout=300)
        state = ingress.call("PR", url, "get")
    except ingress.Error as e:
        print(f"cos watch: {e}", file=sys.stderr)
        return 1
    subs = ingress.subscribers(state)
    if any(s["owner"] == conv and s.get("status") == "declined" for s in subs):
        print(f"cos watch: this session declined {url} with cos unwatch; cos watch {url} --take watches it again",
              file=sys.stderr)
        return 1
    first = next(iter(ingress.walk(subs, state.get("owner"))), {"owner": conv})
    print(f"watching {url}: " + ("this session gets its wakes" if first["owner"] == conv else
                                f"{first.get('address') or first['owner']} gets its wakes first, this session when "
                                "it does not answer; --take puts this session first"))
    return 0


def unwatch(args):
    url = _pr(args[0]) if len(args) == 1 else None
    if not url:
        print(usage("unwatch"), file=sys.stderr)
        return 2
    conv, run = _conv() or None, uuid.uuid4().hex[:12]
    s = None if conv else prstate.state(url)
    if not (conv or s):
        print(f"cos unwatch: gh read of {url} failed, so its pushed branch's subscribers stay; nothing declined",
              file=sys.stderr)
        return 1
    branch = s and f"{(s.get('head_repo') or '/'.join(url.split('/')[3:5])).lower()} {s['branch']}"
    try:
        pending = [x["conv"] for x in ingress.subscribers(ingress.call("Branch", branch, "get")) if x.get("conv")] \
            if branch else []
        changed = [ingress.call("PR", url, "decline", {"conv": c}, idem=f"decline:{url}:{c or '*'}:{run}")["changed"]
                   for c in [*pending, conv]]
    except ingress.Error as e:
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
    try:
        got = ingress.call("PR", url, "ack", {"conv": conv, "reason": reason, "ask": "--ask" in args},
                           idem=f"ack:{url}:{conv}:{uuid.uuid4().hex[:12]}", timeout=300)
    except ingress.Error as e:
        print(f"cos ack: {e}", file=sys.stderr)
        return 1
    if not got.get("acked"):
        print(f"cos ack: this session holds no delivered wake on {url}, so nothing was acked; most often a newer state "
              "of the PR replaced that wake, and a new WAKE follows if it needs this session", file=sys.stderr)
        return 1
    asked = {True: "; your human got the question",
             False: "; the pop-up to your human failed, so ask them another way"}.get(got.get("popped"), "")
    print(f"acked the wake on {url}: the same state does not wake this session again{asked}")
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


def _stale(objects):
    subs = [s for st in objects.values() if isinstance(st.get("subscribers"), list) for s in st["subscribers"]]
    kept = sum(len(ingress.subscribers(st)) for st in objects.values())
    read = [s for s in subs if isinstance(s, dict) and s.get("conv")]
    prs = [st for (kind, _), st in objects.items() if kind == "PR"]
    pendings = [st["pending"] for st in prs if isinstance(st.get("pending"), dict)]
    stale = [(f"subscriber {rule.field}", rule.earlier_builds_wrote,
              sum(ingress.upgrade(s)[rule.field] != s.get(rule.field) for s in read)) for rule in ingress.UPGRADES]
    stale.append(("subscriber dropped", "no conversation, a ledger's binding before 8f4de3c, or a conversation's "
                                        "second entry", len(subs) - kept))
    for mark in ("popped", "rerequested"):
        stale.append((f"PR {mark}", "kept on PR before 3a9ba54: its duty Owner's at the next read",
                      sum(mark in st for st in prs)))
    stale.append(("pending phase", "none before 3a9ba54: delivered", sum("phase" not in p for p in pendings)))
    stale.append(("pending tried", "none before 3a9ba54: nobody tried", sum("tried" not in p for p in pendings)))
    stale.append(("pending to", "a lead Owner's <ledger>/<task>, before 8f4de3c: offered again at the next read",
                  sum(not conversation(p.get("to")) for p in pendings)))
    return stale


def durable(args):
    sub, rest = (args[0], args[1:]) if args else ("", [])
    port = rest[1] if len(rest) == 2 and rest[0] == "--port" and rest[1].isdigit() and 0 < int(rest[1]) < 65536 \
        else None
    if not (sub in ("serve", "register") and (not rest or port) or sub in ("status", "ui") and not rest):
        print(usage("durable"), file=sys.stderr)
        return 2
    port = int(port or ingress.PORT)
    if sub == "serve":
        from .durable.app import serve
        return serve(port)
    if sub == "register":
        try:
            ingress.register(ingress.endpoint(port))
        except ingress.Error as e:
            print(f"cos durable register: {e}", file=sys.stderr)
            return 1
        print(f"registered {ingress.endpoint(port)}")
        return 0
    if sub == "ui":
        try:
            ingress.health()
        except ingress.Error as e:
            print(f"cos durable ui: {e}", file=sys.stderr)
            return 1
        print(ingress.admin_url())
        if not webbrowser.open(ingress.admin_url()):
            print("cos durable ui: no browser opened", file=sys.stderr)
            return 1
        return 0
    try:
        ingress.health()
        print(f"restate admin {ingress.admin_url()}: up")
        served = [d for d in ingress.deployments() if any(s.get("name") == "PR" for s in d.get("services") or [])]
        rows = ingress.query("SELECT service_name, COUNT(DISTINCT service_key) AS n FROM state "
                             "WHERE service_name IN ('PR', 'Branch', 'Poller') GROUP BY service_name")
        stale = _stale(ingress.objects("PR", "Branch", keys=("subscribers", "pending", "popped", "rerequested")))
    except ingress.Error as e:
        print(f"PROBLEM {e}")
        return 1
    for d in served:
        print(f"deployment {d.get('uri')}: {d.get('id')}")
    if not served:
        print("PROBLEM no deployment serves PR: run `cos durable register`")
    counts = {row.get("service_name"): row.get("n") for row in rows}
    for name in ("PR", "Branch", "Poller"):
        print(f"{name} objects: {counts.get(name, 0)}")
    for rule, why, n in stale:
        print(f"stale {rule}: {n} ({why})")
    return 0 if served else 1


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


def _build(version, commit):
    return f"{version} ({commit})" if commit else version


def _same_commit(a, b):
    """git abbreviates a hash by its clone's object count, so one build's commit can be a prefix of the other's."""
    (a, a_dirty), (b, b_dirty) = ((c.removesuffix("-dirty"), c.endswith("-dirty")) for c in (a, b))
    return a_dirty == b_dirty and (a == b or bool(a and b) and (a.startswith(b) or b.startswith(a)))


def _skew():
    try:
        running = ingress.build()
    except ingress.Error as e:
        no_probe = e.status == 404
        return "a cos older than the version probe" if no_probe else None
    if _same_commit(str(running.get("commit") or ""), __commit__):
        return None
    return f"cos {_build(running.get('version'), running.get('commit'))}"


def _restate_problems(alert=False):
    """The Restate checks `cos doctor` and `cos doctor --alert` share, as {key: text}; --alert pops up each key once.
    They are the admin API not answering, no registered `cos durable serve` answering its /health, each paused
    invocation (it holds its object's key), and, but for --alert, each backing-off one, which retries by itself."""
    try:
        ingress.health()
        served = [d for d in ingress.deployments() if any(s.get("name") == "PR" for s in d.get("services") or [])]
        stuck = ingress.query("SELECT id, target, status, retry_count, last_failure FROM sys_invocation "
                              "WHERE status IN ('paused', 'backing-off')")
    except ingress.Error as e:
        return {"admin": f"restate admin: {e}"}
    problems = {}
    # restate-server calls the endpoint it registered; while that is down, no handler runs.
    for d in served:
        uri = str(d.get("uri") or "").rstrip("/")
        try:
            ingress.request(f"{uri}/health", method="GET", timeout=5)
        except ingress.Error as e:
            problems["endpoint"] = f"the Restate endpoint does not answer ({e}): no Restate handler runs: {KICK}"
    if not served:
        problems["endpoint"] = "no deployment serves PR: run `cos durable register`, or " + KICK
    if "endpoint" not in problems and (running := _skew()):
        problems["build"] = (f"the Restate endpoint runs {running}, but cos {_build(__version__, __commit__)} is "
                             "installed: cos serve kept the code it started with; run `cos install-launchd --refresh` "
                             "and any admin commands it prints")
    inv_cli = f"RESTATE_ADMIN_URL={ingress.admin_url()} restate inv"
    for inv in stuck:
        if alert and inv.get("status") != "paused":
            continue
        problems[f"invocation:{inv.get('id')}"] = (
            f"restate invocation {inv.get('id')} {inv.get('target')} {inv.get('status')} after "
            f"{inv.get('retry_count')} attempts ({inv.get('last_failure') or 'no failure recorded'}): later calls "
            f"to its object wait behind it; fix the cause, then `{inv_cli} resume {inv.get('id')}`, "
            f"or drop it with `{inv_cli} kill {inv.get('id')}`")
    return problems


def _reason(*command):
    """reason-network's stdout, or None when it fails."""
    reason = os.environ.get("REASON_NETWORK") or str(Path.home() / ".reason/bin/reason-network")
    try:
        done = subprocess.run([reason, *command], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


# Each agent command's Reason kind, its subcommands that start no session, and its flags that start none: Claude's
# `-p`/`--print` (cos's teammate asks and distill among them); Codex's `-p` is `--profile`, an interactive session.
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


def _machine():
    return serve_loop.machine().read() or {}


def _notify_to():
    return serve_loop.machine().notify_to()


def _role():
    m = _machine()
    return "orchestrator" if m.get("person") and m["person"] == m.get("orchestrator") else "other"


def _machine_problems(procs):
    """What keeps the orchestrator's wakes from this machine's sessions, as {key: text}. Each wake comes through
    `cos teammate host`'s cos-actions Reason session, which serves only machine.json's orchestrator: machine.json
    naming none, no `reason-network listen --as cos-actions` running, and, on another machine than the
    orchestrator, the orchestrator's ingress not answering: the host resolves each reply there."""
    problems = {}
    if _role() != "orchestrator":
        try:
            ingress.request(ingress.ingress_url() + "/restate/health", method="GET", timeout=5)
        except ingress.Error as e:
            problems["ingress"] = (f"the orchestrator's Restate ingress does not answer ({e}), so the host's replies "
                                   "and the hooks' subscribes fail and wakes repeat: set COS_RESTATE_INGRESS to the "
                                   "orchestrator's ingress in the shell profile, then run `cos install-launchd`")
        if "ingress" not in problems and (running := _skew()):
            problems["build"] = (f"this machine runs cos {_build(__version__, __commit__)} and the orchestrator "
                                 f"{running}: a deliver request or reply that changed between two builds can fail "
                                 "with no error, so wakes stop; install one build on both, the orchestrator first")
    if not _machine().get("orchestrator"):
        problems["machine"] = ("machine.json names no orchestrator, so this machine's sessions get no WAKE: run "
                               "`cos machine --write --orchestrator <the orchestrator machine's Reason person>`")
    if not any(Path(argv[0]).name == "reason-network" and argv[1:4] == ["listen", "--as", "cos-actions"]
               for _, _, argv in procs):
        problems["cos-actions"] = ("no `reason-network listen --as cos-actions` runs here, so this machine's sessions "
                                   "get no WAKE: `cos serve` runs it; `cos install-launchd` loads its job, and "
                                   f"`launchctl kickstart -k gui/{os.getuid()}/{COS_LABEL}` restarts it")
    return problems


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


def _distill_problems():
    """cos serve's weekend distill on the orchestrator failed or late, as one problem {"distill": text}: a failed day
    in .distill-failed (cleared by the next good run), else a last good run in .distill-ran over DISTILL_STALE_DAYS
    ago. Neither file (distill never ran here) is no problem."""
    last, failed = serve_loop.distill_record()
    if failed:
        day, attempts, _ = failed
        return {"distill": f"cos distill failed on {day} ({attempts} {'attempt' if attempts == 1 else 'attempts'}); "
                           f"see {profile_config.state_root()}/distill/{day}.log"}
    try:
        age = (datetime.date.today() - datetime.date.fromisoformat(last)).days
    except ValueError:
        return {}
    if age <= serve_loop.DISTILL_STALE_DAYS:
        return {}
    return {"distill": f"cos distill last ran on {last}, over {serve_loop.DISTILL_STALE_DAYS} days ago; see cos "
                       "serve's log ~/.local/state/cos/cos-launchd.log"}


def _canary():
    """The canary's state (cos/canary.py) as (key, text, log), or None: its last pass for the installed cos failing
    (canary:<sha7>:<verdict>, so a new verdict at one SHA is a new problem), else no main fetched for
    canary.UNFETCHED_S (canary:unfetched, no log), else that pass passing (key None); none yet, or one for another
    version, which the next pass replaces, says nothing."""
    record = canary.result()
    record = record if record and record.get("version") == __version__ else None
    sha = str((record or {}).get("sha"))[:7]
    if record and record.get("exit") != 0:
        verdict, text = _canary_failure(record, sha)
        return f"canary:{sha}:{verdict}", text, record.get("log")
    if (unfetched := canary.unfetched()) and time.time() - unfetched[0] > canary.UNFETCHED_S:
        since = time.strftime("%Y-%m-%d %H:%M", time.localtime(unfetched[0]))
        return ("canary:unfetched", f"the canary has not fetched main from {canary.src()} since {since}: "
                                    f"{unfetched[1]}", None)
    return (None, f"canary: the installed cos check ({__version__}) passes on main @ {sha}", record.get("log")) \
        if record else None


def _canary_failure(record, sha):
    """A failed pass's verdict and text, by its triage (canary.triage, each failed unit rerun alone up to
    canary.RERUNS times): defect, a unit whose exits hold canary.RERUNS completed failing reruns, shown with the end of
    its last; load, every one passing a rerun (a flake too); unknown, no triage (the pass's log), a unit with no
    verdict, one that failed fewer reruns (an entry from before RERUNS, with no exits, too), or the check
    interrupted."""
    head, log = f"the installed cos check ({__version__}) fails on main @ {sha}", record.get("log")
    reruns = [e for e in record.get("triage") or [] if isinstance(e, dict)]
    alone = [e for e in reruns if isinstance(e.get("exits"), list) and len(e["exits"]) == canary.RERUNS
             and all(isinstance(x, int) and x != 0 for x in e["exits"])]
    passed = [e for e in reruns if e.get("exit") == 0]
    left = [str(e.get("unit")) for e in reruns if e not in alone and e.get("exit") != 0]
    if alone:
        first = alone[0]
        try:
            tail = Path(first["log"]).read_text(errors="replace").splitlines()[-20:]
        except (OSError, TypeError):
            tail = []
        return "defect", (
            f"{head}: a defect: {', '.join(str(e.get('unit')) for e in alone)} "
            f"fail{'s' if len(alone) == 1 else ''} run alone {canary.RERUNS} of {canary.RERUNS} times; reproduce it "
            f"with `make test UNITS={first['unit']}` in a cos checkout at {sha} and fix it on main; its rerun's log "
            f"{first['log']}, the pass's {log}; its rerun ends:" + "".join(f"\n  {line}" for line in tail))
    if not reruns:
        return "unknown", f"{head}; log {log}"
    rerun = f"`rm {canary.home() / 'result.json'}` reruns the pass; log {log}"
    try:
        interrupted = bool(canary.INTERRUPTED.search(Path(log).read_text(errors="replace")))
    except (OSError, TypeError):
        interrupted = False
    if left or interrupted:
        was = "was" if len(left) == 1 else "were"
        why = (f"{', '.join(left)} {was} not run alone to the end {canary.RERUNS} times" if left
               else "the check was interrupted before it ran every unit")
        return "unknown", (
            f"{head}; {len(passed)} of its {len(reruns)} failed units {'passes' if len(passed) == 1 else 'pass'} "
            f"run alone ({', '.join(str(e.get('unit')) for e in passed) or 'none'}), and {why}, so it may still be a "
            f"defect; load {record.get('load')} on {os.cpu_count()} cores when the check started; {rerun}, and a unit "
            f"that fails again run alone is the defect")
    return "load", (
        f"{head}, but load or a flake, not a defect: each of its {len(passed)} failed units passes run alone; "
        f"load {record.get('load')} on {os.cpu_count()} cores when the check started, "
        f"{', '.join(str(e.get('load')) for e in passed)} before each rerun; nothing to fix in cos: if it recurs, "
        f"shed load (fewer leads or checks) on this machine; {rerun}")


def _canary_problems():
    """The canary's problem, filed for the cos ledger's chief: {key: ("cos", text, its log or None)}. `cos flag
    cos` names the ledger cos or cos-cos; it refuses a repo two ledgers share, as the cos repo may be."""
    found = _canary()
    if not (found and found[0]):
        return {}
    key, text, log = found
    return {key: ("cos", text, log if log and os.path.isfile(log) else None)}


def _pr_problems():
    """What the PR objects (board.read: PR.last and its subscribers) say about the open tasks' PRs in every ledger
    here, as (problems for a chief, problems for the human): {key: (flag target, text, None)} for the Poller behind
    (poller-lag, for the cos ledger's chief) and each PR whose flags stand with no push past its bound, its lead not
    waiting on a teammate's answer (stuck:<hash of the PR and head>, for its task's chief), and {key: text} for GitHub
    Actions starting no job on an owner's PRs (ci-blocked:<owner>). None when Restate does not answer, which
    _restate_problems names: this run read no PR."""
    sys.path.insert(0, str(PKG / "bin"))
    import board
    import effects
    tasks = []
    for ledger in effects.ledgers()[1]:
        found = effects.read_board(dict(os.environ, LEDGER_DIR=ledger))
        for t, *_ in effects.open_rows(found) if found else []:
            if prstate.pr_key((t.get("fields") or {}).get("pr")):
                tasks.append((ledger, t))
    try:
        objects = board.read() if tasks else {}
    except board.ingress.Error:
        return None
    reads, now = [(ledger, t, board.last(objects, t["fields"]["pr"])) for ledger, t in tasks], time.time()
    return {**_poller_lag(reads, now), **_stuck(reads, objects, now)}, _ci_blocked(reads)


def _ci_blocked(reads):
    """One problem per GitHub owner whose open PRs' last reads hold a check GitHub never started for the account's
    billing (prstate.BILLING), keyed ci-blocked:<owner>: the account is the human's to fix, and no lead can."""
    owners = {}
    for _, t, s in reads:
        if (s or {}).get("state") == "OPEN" and prstate.blocked(s):
            url = prstate.pr_key(s.get("url")) or prstate.pr_key(t["fields"]["pr"])
            urls = owners.setdefault(prstate.URL.search(url)[1], [])
            urls += [] if url in urls else [url]
    return {f"ci-blocked:{owner}": (
        f"GitHub Actions starts no job on {owner}'s PRs (CI blocked: billing, \"recent account payments have failed or "
        f"your spending limit needs to be increased\"); {len(urls)} open PR{'s' if len(urls) > 1 else ''} read it, "
        f"first {urls[0]}; cos wakes no lead for it, and `cos merge-verified` merges them only once `cos verify` and "
        f"`cos evidence` pass; fix {owner}'s billing on GitHub (Billing & plans) to run CI again")
        for owner, urls in sorted(owners.items())}


def _poller_lag(reads, now):
    """The Poller behind, as one problem for the cos ledger's chief: each open task's PR read in full but not for two
    of the Poller's reads (prstate.stale), the stalest named, and why by the load: over the cores, the machine; else
    the Poller. A PR never read in full is not counted: no one has subscribed it yet."""
    late = {}
    for _, t, s in reads:
        at = prstate.epoch((s or {}).get("read_at") or "")
        if at is not None and prstate.stale(s, now):
            late[prstate.pr_key(t["fields"]["pr"])] = at
    if not late:
        return {}
    url, at = min(late.items(), key=lambda read: read[1])
    load, cores = canary.load(), os.cpu_count() or 1
    why = (f"the machine is overloaded (load {load} on {cores} cores): reads queue behind it; shed load (fewer "
           "leads or checks) first; reads still behind once load is under the cores are the Poller's: look for a paused "
           "or backing-off Poller invocation (`cos doctor`)" if load >= cores else "the Poller is not reading: look for a paused or "
           "backing-off Poller invocation (`cos doctor`) and fix or kill it; with none, `cos install-launchd --refresh` "
           f"restarts it (load {load} on {cores} cores)")
    many = len(late) > 1
    return {"poller-lag": ("cos", (
        f"the Poller is behind: {len(late)} open PR{'s' if many else ''} unread for two of its reads "
        f"({prstate.ago(2 * prstate.POLL_S)}: 2 × COS_POLL_S {prstate.POLL_S} s) or more; the stalest, {url}, was "
        f"read {prstate.ago(now - at)} ago; {why}"), None)}


def _check_seconds(sha):
    """The wall seconds of the `cos verify` run at sha (its record's wall_s), else 0."""
    import verify
    wall = (verify.read(sha) or {}).get("wall_s")
    return wall if isinstance(wall, int) and wall > 0 else 0


def _stuck(reads, objects, now):
    """Each open task's PR read open whose flags have stood, with no push since (its subscribers' newest), past two of
    the Poller's reads plus the wall time of the `cos verify` run at its head, as a problem for its ledger's chief
    naming the lead's pane (Rex, read once and only for a stuck PR, as `cos board` reads it) and what to do. A read
    that is not current (prstate.stale) is none: the Poller's lag says so, and only a fresh read past the bound
    confirms the flags. Nor is a PR whose lead has a `cos teammate ask` in flight under waiting.WAIT_S: it sits in that
    ask, as many minutes as the teammate's queue takes."""
    import board
    import effects
    found, workers = {}, False
    for ledger, t, s in reads:
        since = prstate.epoch((s or {}).get("flags_since") or "")
        if not s or s.get("state") != "OPEN" or not s.get("flags") or since is None or prstate.stale(s, now):
            continue
        url = t["fields"]["pr"]
        pushes = [p["push"]["at"] for p in ingress.subscribers(objects.get(("PR", prstate.pr_key(url))) or {})
                  if isinstance(p["push"], dict) and isinstance(p["push"].get("at"), int)]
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
            f"bound of {prstate.ago(bound)} (2 Poller reads of {prstate.POLL_S} s {measured}); "
            + (f"lead {t['lead']}'s pane: {pane}; do: {do}" if prstate.has_lead(t) else
               f"no lead, the chief owns it; do: {todo}, then push")), None)
    return found


def _stuck_key(url, sha):
    """stuck:<hash of the PR and its head>: an item key holds 128 characters, which a long owner and repo outgrow."""
    return "stuck:" + hashlib.sha256(f"{prstate.pr_key(url)} {sha}".encode()).hexdigest()[:16]


def _flag(target, text, key, evidence):
    """`cos flag` of text, keyed key, into the inbox of target's chief, as cos-doctor, run in / so target names a
    ledger, never a directory in this cwd (the cos repo holds cos/); LEDGER_DIR stays, so flag finds ledgers under the
    state root doctor read them from: None once the item is filed or found open, else why not."""
    argv = [str(PKG / "bin" / "flag.py"), target, text, "--key", key, *(("--evidence", evidence) if evidence else ())]
    try:
        done = subprocess.run(argv, env=dict(os.environ, LEDGER_AS="cos-doctor"), capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=120, cwd="/")
    except (OSError, subprocess.TimeoutExpired) as e:
        return str(e)
    return None if done.returncode == 0 else done.stderr.strip() or f"exit {done.returncode}"


def _alert(problems, routed, unread=()):
    """One line per problem. A problem the chief owns (routed: {key: (target, text, evidence path or None)}) is filed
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
        for key, (target, text, evidence) in routed.items():
            print(f"PROBLEM {text}")
            if key in alerted:
                continue
            why = _flag(target, text, key, evidence)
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
    out, seen = [], ""
    skills = profile_config.config_dir() / "skills"
    try:
        spec = profile_config.resolve()
    except (profile_config.Error, OSError, ValueError) as e:
        spec, seen = None, str(e)
        out.append((f"lead on {profile_config.DEFAULT_HARNESS}: {e}; every `cos start` without --harness runs it, so "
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
        if missing == ["Stop"] and _machine().get("stop_gate") != "block":
            out.append((f"claim hooks {settings}: {', '.join(CLAIM_HOOK_EVENTS[:3])}; none on Stop, so the stop gate "
                        "and `cos cost`'s stop rows miss sessions there", False))
            continue
        then = "a push from a session there subscribes it to nothing" if "PostToolUse" in missing else \
            "cos does not see them from sessions there"
        out.append((f"claim hooks {settings}: no `cos claim-hook` on {', '.join(missing)}, so {then}; README's hooks "
                    "block lists them", True))
    return out


def doctor(args):
    if args not in ([], ["--alert"]):
        print(usage("doctor"), file=sys.stderr)
        return 2
    orchestrator = _role() == "orchestrator"
    if args:
        procs, prs = _processes(), _pr_problems() if orchestrator else ({}, {})
        routed, human = prs or ({}, {})
        return _alert({**(_restate_problems(alert=True) if orchestrator else {}), **_session_problems(procs),
                       **_machine_problems(procs), **_sweep_problems(),
                       **(_distill_problems() if orchestrator else {}), **human},
                      {**_canary_problems(), **routed} if orchestrator else {},
                      ("poller-lag", "stuck:", "ci-blocked:") if prs is None else ())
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

    names = set(SCRIPTS.values()) | {"distill"}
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
        for label, _ in JOBS["orchestrator" if orchestrator else "other"]:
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
                line(f"launchd {label}: loaded as a LaunchDaemon, but cos no longer ships it; as an admin, run "
                     f"`sudo launchctl bootout system/{label}` and remove /Library/LaunchDaemons/{label}.plist",
                     problem=True)
        if orchestrator:
            restate = shutil.which("restate-server")
            line(f"restate-server: {restate}" if restate else
                 "restate-server: not on PATH; brew install restatedev/tap/restate-server", problem=not restate)
            found = _restate_problems()
            if "admin" not in found:
                line(f"restate admin {ingress.admin_url()}: up")
            for text in found.values():
                line(text, problem=True)
    # cos serve's environment is its installed job's, not this shell's.
    job = _plist(Path.home() / f"Library/LaunchAgents/{COS_LABEL}.plist") or _plist(LAUNCH_DAEMONS / f"{COS_LABEL}.plist")
    serve_env = (job or {}).get("EnvironmentVariables") or {}
    loops = {"auto_revive": "cos revive --auto", "auto_restart": "cos restart-stale --auto",
             "auto_watchdog": "cos watchdog --auto", "auto_failover": "cos failover --auto",
             "auto_promises": "cos promises --auto",
             **({"auto_canary": "the canary", "auto_merge": "cos merge-verified --auto"} if orchestrator else {})}
    for key, what in loops.items():
        on, why = serve_loop.supervised(key, serve_env)
        line(f"cos serve runs {what}: {'on' if on else 'off'} ({why})")
    if orchestrator and (found := _canary()):
        line(found[1], problem=bool(found[0]))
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
    for text in {**_session_problems(procs), **_machine_problems(procs), **_sweep_problems(),
                 **(_distill_problems() if orchestrator else {})}.values():
        line(text, problem=True)
    routed, human = (_pr_problems() if orchestrator else None) or ({}, {})
    for text in [text for _, text, _ in routed.values()] + list(human.values()):
        line(text, problem=True)

    on_path("cos", installed, "not the installed cos")
    for sub, name in SCRIPTS.items():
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


IN_FLIGHT = ("running", "ready", "suspended", "backing-off")
NEVER_DRAINS = ("paused",)


def _drain():
    """Before `cos serve` restarts on new code: wait, at most 2 x COS_DELIVER_S, until no Restate invocation is in
    flight, since one replayed on code whose handler changed its ctx calls meets other commands in its journal and
    holds its object (#133). A backing-off one retries by itself, so it counts as in flight. A paused one never
    drains, so it is named and not waited for."""
    cap, start, slept = 2 * ingress.deliver_s(), time.monotonic(), False
    sql = ("SELECT id, target, status FROM sys_invocation WHERE status IN ("
           + ", ".join(ingress.lit(s) for s in (*IN_FLIGHT, *NEVER_DRAINS)) + ")")
    while True:
        try:
            rows, error = ingress.query(sql), None
        except ingress.Error as e:
            rows, error = [], e
        flight = [r for r in rows if r.get("status") in IN_FLIGHT]
        if not (error or flight) or time.monotonic() - start >= cap:
            break
        time.sleep(1)
        slept = True
    for r in rows:
        if r.get("status") in NEVER_DRAINS:
            print(f"cos install-launchd: Restate invocation {r.get('id')} {r.get('target')} is {r.get('status')} and "
                  "never drains; `cos doctor` names its resume and kill commands", file=sys.stderr)
    if error:
        print(f"cos install-launchd: {error} for {cap} s; restarting cos serve with no drain", file=sys.stderr)
    elif flight:
        print(f"cos install-launchd: after {cap} s, still in flight: "
              + "; ".join(f"{r.get('id')} {r.get('target')} {r.get('status')}" for r in flight)
              + "; restarting cos serve, which replays them on the new code", file=sys.stderr)
    elif slept:
        print(f"Waited {time.monotonic() - start:.0f} s for the Restate invocations in flight to finish")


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
    role = _role()
    labels = {label for label, _ in JOBS[role]}
    mine = {path.stem: job for path in sorted(folder.glob("*.plist")) if (job := _cos_job(path, cos))}
    # launchd's own PATH finds neither rex nor rex-agents, ledger, gh or reason-network where this shell does, and no
    # job reads ~/.zshenv.
    env = {key: os.environ.get(key, "") for key in ("PATH", "REX_SERVER", "COS_RESTATE_INGRESS", "SSH_AUTH_SOCK")}
    # --refresh keeps the installed job's values; a plain install takes this shell's, but not its blanks: a shell
    # with no ssh agent must not stage a daemon that drops the one it has.
    for label in (*RETIRED_LABELS, COS_LABEL):
        saved = (mine.get(label) or {}).get("EnvironmentVariables", {})
        env.update((key, value) for key, value in saved.items() if refresh or not env.get(key))
    try:
        state = Path((_plist(folder / f"{RESTATE_LABEL}.plist") or {})["EnvironmentVariables"]["RESTATE_BASE_DIR"]).parent
    except (KeyError, TypeError):
        state = profile_config.state_root()
    retired = sorted(set(mine) - labels)
    if gui:
        for label in retired:
            agent = folder / f"{label}.plist"
            subprocess.run(["launchctl", "bootout", domain, str(agent)], capture_output=True)
            agent.unlink()
            print(f"Removed {agent}: cos no longer ships it")
    values = {"__HOME__": str(home), "__COS__": str(cos), "__PATH__": env["PATH"],
              "__REX_SERVER__": env["REX_SERVER"], "__RESTATE_INGRESS__": env["COS_RESTATE_INGRESS"],
              "__STATE__": str(state),
              "__RESTATE_SERVER__": shutil.which("restate-server", path=env["PATH"]) or "",
              "__HOST_ONLY__": "" if role == "orchestrator" else "\n    <string>--host-only</string>"}
    boot = profile_config.state_root() / "boot"
    admin = []
    (home / ".local/state/cos").mkdir(parents=True, exist_ok=True)
    for label, what in JOBS[role]:
        if label == RESTATE_LABEL and not values["__RESTATE_SERVER__"]:
            print("cos install-launchd: restate-server is not on PATH: brew install restatedev/tap/restate-server",
                  file=sys.stderr)
            failed = True
            continue
        disabled = subprocess.run(["launchctl", "print-disabled", domain], capture_output=True, text=True).stdout
        if f'"{label}" => disabled' in disabled:
            print(f"Skipped {label}: disabled in launchd (`launchctl enable {domain}/{label}` to run it)")
            continue
        text = (PKG / "launchd" / f"{label}.plist").read_text()
        for key, value in values.items():
            text = text.replace(key, value)
        shown = _output("launchctl", "print", f"{domain}/{label}")
        job = folder / f"{label}.plist"
        if label == RESTATE_LABEL:
            (state / ".restate").mkdir(parents=True, exist_ok=True)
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
                if role == "orchestrator":
                    _drain()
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
        if refresh and label == COS_LABEL and role == "orchestrator" and shown is not None:
            _drain()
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
    if gui:
        return int(failed)
    for label in RETIRED_LABELS:
        (boot / f"{label}.plist").unlink(missing_ok=True)
    if retired or admin:
        print("No screen login here, so the jobs are LaunchDaemons; as an admin, run once:")
        for label in retired:
            if _output("launchctl", "print", f"system/{label}") is not None:
                print(f"  sudo launchctl bootout system/{label}")
            print(f"  sudo rm {shlex.quote(str(folder / f'{label}.plist'))}")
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
            "install-launchd": install_launchd, "serve": serve_loop.main, "durable": durable, "ledger": ledger_main,
            "update": update}


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    command, rest = (args[0], args[1:]) if args else ("", [])
    if command == "side" and rest[:1] == ["--open"]:
        return side_open(rest[1:])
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
        print(_build(__version__, __commit__))
        return 0
    if command in HANDLERS:
        return HANDLERS[command](rest)
    if command in ("help", "-h", "--help"):
        return show_help(rest)
    print(index(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
