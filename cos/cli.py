import contextlib
import datetime
import fcntl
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
from .bin import ingress, prstate
from .bin import profiles as profile_config
from .bin import identities
from .bin.identities import conversation
from . import memory as chief_memory
from .chief import launch as launch_chief, repo, side_open
from .directory import main as directory
from .ledger.cli import main as ledger_main

PKG = Path(__file__).resolve().parent
SCRIPTS = {"close": "cos-close", "start": "cos-start", "check": "cos-check",
           "evidence": "cos-evidence", "retro": "retro", "distill": "distill.py", "revive": "revive.py",
           "restart-stale": "restart.py", "watchdog": "watchdog.py", "failover": "failover.py", "doorbell": "doorbell.py",
           "side": "side.py",
           "claim-hook": "claim.py", "machine": "machine.py", "cost": "cost.py",
           "improve": "improve.py", "audit": "audit.py", "terms": "terms.py", "flag": "flag.py", "tell": "tell.py"}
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
            "run it after every install or update",
            "exits 1 on a problem: a missing rex, reason-network or gh login, a Claude Code config with no "
            "reason-network MCP server, an unloaded or retired job, a `cos serve` loop late past its deadline, more "
            "Claude Code or Codex sessions running here than `reason-network who` lists on this machine; on the "
            "orchestrator also a missing restate-server, a Restate admin API or endpoint that does not answer, an "
            "endpoint running another commit than the installed cos, a paused or backing-off Restate invocation, a "
            "`cos distill` that failed or has not run in 8 days, the canary's failing `cos check` on main or no "
            "main fetched for an hour; on "
            "every other machine an orchestrator ingress (COS_RESTATE_INGRESS) that does not answer, or an "
            "orchestrator running another commit than this machine",
            "a session Reason does not list cannot be woken: in it run `/mcp` and reconnect reason-network, or "
            "restart it; `reason-network doctor` checks the daemon",
            "`--alert`, which `cos serve` runs every 15 minutes, checks Restate on the orchestrator (the admin API, "
            "the endpoint and its commit, paused invocations) and distill and the canary there, elsewhere the "
            "orchestrator's ingress and commit, and, "
            "everywhere, the sessions missing from Reason, and pops you up "
            "once per problem, again only once it has cleared and come back",
            "the com.0xjgv.cos-doctor job runs `--alert` every 15 minutes outside `cos serve`, so a hung or dead "
            "`cos serve` is seen: each `cos serve` loop stamps <state root>/.sweeps/<name> at start and after each "
            "pass, and one late past its deadline is a problem, its age on a clock that stops in sleep and restarts "
            "at boot")),
        ("machine", "[--write [--orchestrator|--notify|--stop-gate|--auto-revive|--auto-restart|--auto-watchdog|"
                    "--auto-failover|--auto-canary|--auto-chief-revive <value>]...]",
         "print this machine's name and Rex address", "w",
         ("machine [--write [--orchestrator <person>] [--notify <person>] [--stop-gate block|off] [--auto-revive on|off] "
          "[--auto-restart on|off] [--auto-watchdog on|off] [--auto-failover on|off] [--auto-canary on|off] "
          "[--auto-chief-revive on|off]]",), (
            "`--write` records them, from reason-network who and rex whoami, in <state root>/machine.json, "
            "which the hooks and `cos teammate host` read with no network call",
            "`--orchestrator <person>` names the Reason person whose deliver requests the host runs here (the "
            "mini's); a later `--write` keeps it. With none named, the host refuses every deliver",
            "`--notify <person>` names the Reason person that gets the human's pop-ups and `cos doctor --alert`'s "
            "(the laptop's, on a machine with no screen); a later `--write` keeps it. With none, this machine's own",
            "`--stop-gate block`, on the orchestrator, has the Stop hook refuse a session's stop once while it holds a "
            "wake it has not answered; `off`, as with none, only records it in .sessions/stops.jsonl. A later "
            "`--write` keeps it, and the next stop reads it",
            "`--auto-revive off`, `--auto-restart off`, `--auto-watchdog off` and `--auto-failover off` stop `cos serve` "
            "running `cos revive --auto`, `cos restart-stale --auto`, `cos watchdog --auto` and `cos failover --auto` "
            "here from its next minute, with no restart; `on`, as with none, runs them. COS_AUTO_REVIVE, "
            "COS_AUTO_RESTART, COS_AUTO_WATCHDOG or COS_AUTO_FAILOVER at 1 or 0 in `cos serve`'s environment "
            "overrides its switch",
            "`--auto-canary off`, on the orchestrator, stops `cos serve`'s canary, which runs `make test` on each new "
            "cos main or release; COS_AUTO_CANARY at 1 or 0 overrides it",
            "`--auto-chief-revive off` stops `cos revive --auto` reopening a dead chief that leads wrote to; "
            "`--auto-revive off` stops that too")),
        ("install-launchd", "[--refresh]", "install the launchd jobs: cos serve, its doctor, and restate-server on the orchestrator",
         "w", ("install-launchd [--refresh]",), (
            "macOS only: com.0xjgv.cos keeps `cos serve` running (`--host-only` unless machine.json names this "
            "machine's person as orchestrator), com.0xjgv.cos-doctor runs `cos doctor --alert` every 15 minutes "
            "outside it, and on the orchestrator com.0xjgv.restate-server keeps restate-server",
            "run it again when PATH, REX_SERVER or COS_RESTATE_INGRESS changes: com.0xjgv.cos and "
            "com.0xjgv.cos-doctor keep this shell's values",
            "first stops this install's heartbeat loops and retired commands and removes its retired jobs "
            "(distill, cos-durable, cos-teammates, heartbeat); a job loaded with the same file keeps running",
            "`--refresh` (run by every install and update) does nothing unless a job here runs this cos; then it "
            "installs this role's jobs with their PATH, REX_SERVER, COS_RESTATE_INGRESS and restate-server state dir, "
            "and restarts `cos serve` on the new code",
            "on the orchestrator `--refresh` first waits, at most 2 x COS_DELIVER_S (180 s), until no Restate "
            "invocation is running, ready or suspended, so none replays on the new code; it names each paused or "
            "backing-off one, which never drains, and at the cap says what is still in flight",
            "with no screen login (no gui domain) it writes the jobs as LaunchDaemons that run as you to "
            "<state root>/boot/ and prints the commands an admin runs once; after that, `--refresh` restarts "
            "`cos serve` with no sudo while its daemon file is unchanged")),
        ("serve", "[--host-only]", "run cos's long-running work: what launchd keeps alive", "w",
         ("serve [--host-only]",), (
            "on the orchestrator: the Restate endpoint on 127.0.0.1:19080, `cos teammate host`, `cos doctor --alert` "
            "a minute after start and every 15 minutes, `cos revive --auto`, `cos restart-stale --auto`, "
            "`cos watchdog --auto` and `cos failover --auto` each minute unless switched off (see `cos machine`), "
            "and `cos distill` on Saturday "
            "and Sunday from 10:00, once a day: a failed run is retried an hour after it, 3 runs a day at most, "
            "and `cos doctor` reports the failed day",
            "on the orchestrator also the canary every 15 minutes unless switched off: the installed `cos check` "
            "(`make test`) on a clean clone of the cos repo's main (COS_SRC's origin), once per cos version and main "
            "SHA, in <state root>/.canary/; `cos doctor` reports a failure with its log",
            "`--host-only`, on every other machine: the host, the doctor, `cos revive --auto`, "
            "`cos restart-stale --auto`, `cos watchdog --auto` and `cos failover --auto`",
            "each loop stamps <state root>/.sweeps/<name> at start and after each pass, switched off or on: "
            "`cos doctor` reports one late past its deadline",
            "exits 1 when any part stops, so launchd starts it again; launchd leaves one that hangs alone, so "
            "com.0xjgv.cos-doctor checks the stamps from outside; `cos install-launchd` installs both jobs")),
        ("durable", "serve|register|status|ui", "run the Restate endpoint that holds PR subscriptions", "w",
         ("durable serve [--port N]", "durable register [--port N]", "durable status", "durable ui"), (
            "`cos serve` runs the endpoint on the orchestrator, on 127.0.0.1:19080 beside restate-server",
            "`serve` registers itself with the admin API (COS_RESTATE_ADMIN, default http://127.0.0.1:19070) "
            "on start; `register` does only that",
            "`status` prints whether restate-server answers, the deployment, and how many PR, Branch and Poller "
            "objects hold state; exits 1 on a problem",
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
            "`cos --version` prints the same",
            "`cos doctor` prints it with the install path")),
    )),
    ("RUN", (
        ("chief", "[--harness claude|codex|agy] [<harness args>]", "open a chief of staff session on this repo's ledger",
         "w", ("chief [--harness claude|codex|agy] [<harness args>]",), (
            "run it in the repo: it sets LEDGER_DIR (~/.local/state/cos/cos-<repo dir> when unset) for its session",
            "one chief per ledger: refused while the ledger's recorded chief's process runs, naming it; a chief "
            "that exited does not block, and `cos chief --resume <id>` reopens it",
            "with no conversation named, a Claude Code or Codex chief that exited uncleanly (a crash, a killed or "
            "closed pane: no clean SessionEnd) is resumed, on the Claude account it ran on; `--fresh` starts a new "
            "conversation instead",
            "two chiefs per repo, one per harness: when a chief on another harness recorded cos-<repo dir> first, "
            "this one takes cos-<repo dir>.<harness>",
            "arguments go to claude: `cos chief --resume <id>` reopens a chief",
            "`--harness agy` (first, before agy's own arguments) runs it on Antigravity CLI (experimental): agy with "
            "the chief's terms as its cos-chief agent, skipping permissions as agx does; `--harness codex` runs it "
            "on Codex, gpt-6.2-astra at xhigh effort (README's Harnesses)",
            "COS_CHIEF_FORCE=1 starts a chief anyway; past a live chief it joins that chief's record, and the "
            "ledger stays held until both exit",
            "in Rex it opens `cos side` beside the chief, a third of its tab; `--no-side` skips it")),
        ("memory", "migrate [--config <dir>]...", "fold each Claude Code account's memory of this repo into the chiefs' "
         "shared folder", "w", ("memory migrate [--config <dir>]...",), (
            "every chief of a repo shares ~/.local/state/cos/memory/<owner>-<repo> (its origin remote, else "
            "cos-<repo dir>); run this once in the repo, by hand: nothing migrates on its own",
            "it copies each config dir's projects/<repo path>/memory there ($CLAUDE_CONFIG_DIR, COS_LEAD_CONFIG, ~/.claude and each ~/.claude-<account> "
            "with projects/, or each `--config <dir>`), renames it memory.pre-cos and links its path to the folder",
            "a file that differs from one already there is kept beside it as <name>.<config dir><ext>, and MEMORY.md "
            "gains the lines it lacks; nothing is deleted",
            "a second run prints `nothing to migrate`; exits 1 when a copy fails, leaving that folder as it was")),
        ("start", "<lead> <flags>", "start a lead: task, worktree, terms and launch", "wL", (
            "start <lead> --repo <dir> --branch <branch> --title <title> --brief <file> --done <text> "
            "[--profile <name>] [--harness <spec> --why <reason>] [--account <name>|default] [--requires <skills>] "
            "[--check <cmd>] [--code-mode] [--dry-run]",
            "start --recover <lead> [--dry-run]"), (
            "safe to run again; `--dry-run` shows what a start would do",
            "refused while COS_QUEUE_MAX PRs (5) wait on the human in `cos queue`; it prints the rerun line",
            "`--profile <name>` takes one from `cos profiles`; `--harness <spec> --why <reason>` sets the model and effort, "
            "within the limits in ~/.config/cos/limits.json",
            "no `--profile`: the lead profile, poteto-mode",
            "`--account <name>` runs a Claude lead on ~/.claude-<name>, `default` on ~/.claude; none: $COS_LEAD_CONFIG, "
            "else $CLAUDE_CONFIG_DIR, else default",
            "`--requires a,b` records skills the lead must run on its PR diff and prove in its evidence",
            "`--check <cmd>` records the repo's one CI check, which the lead runs with `cos check` before each push "
            "and `cos evidence` requires at the PR head",
            "`--recover <lead>` relaunches a lead whose conversation is lost")),
        ("profile", "<name> [--harness <spec>]", "open an interactive session with a profile, here", "w",
         ("profile <name> [--harness <spec>]",), (
            "`cos profile lead` opens claude or codex in this directory, as the profile's harness says",
            "`--harness <spec>` runs it on another harness its overlays allow: "
            "`cos profile lead --harness codex:gpt-6.2-sol:high`",
            "no chief and no ledger: lead-only terms (CHIEF, LEDGER_AS) belong in the profile's LEAD.md")),
        ("profiles", "[--json]", "list user and packaged profiles and when to use them", "r",
         ("profiles [--json]",), (
            "your own go in ${XDG_CONFIG_HOME:-~/.config}/cos/profiles/<name>/PROFILE.md and win a name clash",
            "`--json` prints the same list for scripts")),
        ("teammate", "new|ask|tidy <name> | host", "create a teammate, or ask it one question now", "w",
         ("teammate new <name> --description <text> [--harness <spec>] [--global]",
          "teammate ask <name> [--thread <id>] <question>", "teammate tidy <name>", "teammate host"), (
            "`new`, in the repo: writes teammates/<name>/PROFILE.md in the main checkout, from a worktree too "
            "(outside a repo, in this dir), from a template and nothing else; a commit keeps it",
            "`--global` puts it in ${XDG_CONFIG_HOME:-~/.config}/cos/teammates/<name>, for every dir",
            "`ask` runs the nearest teammates/<name> at or above this repo or dir, else the global one, and prints "
            "its answer, then `thread: <id>`; it takes minutes, so run it in the background",
            "`--thread <id>` continues that conversation within a day of its last answer; without it the question "
            "starts clean. A question that starts `lesson:` corrects the thread's answer: logged, never run",
            "`tidy`, from any directory, has the teammate check its lessons and tidy memory/",
            "`machine: <name>` in PROFILE.md keeps a teammate on that Reason Network machine: `ask` from any other "
            "machine sends the question there and prints the reply, so its access never leaves its machine",
            "`host` answers those questions on the teammate's machine; `cos serve` runs it")),
        ("teammates", "[--json|--all|--report]", "list the teammates you can ask from here", "r",
         ("teammates [--json] [--all]", "teammates --report [--since <YYYY-MM-DDTHH:MM:SSZ>]"), (
            "each teammate in teammates/ at or above this repo (or dir), nearest first, then the global ones; "
            "a nearer one hides a farther one of the same name",
            "`--all` lists every teammate that has answered on this machine, with its scope",
            "`--json` prints the same list for scripts",
            "`--report` prints one JSON line per teammate: requests, cost, memory size and lessons, per role version")),
        ("prompt", "<name> [--chief ADDR]", "print a packaged prompt", "r",
         ("prompt <cos|lead|lead-codemode|distill> [--chief ADDR]",), (
            "`cos prompt lead --chief <Reason address>` fills in CHIEF, the lead's parent",
            "without `--chief` it prints the prompt as packaged")),
        ("terms", "lead --parent <addr> [...] | --hook", "print a lead's terms; reload changed terms in a session", "w",
         ("terms lead --parent <addr> [--profile <name>] [--harness <spec>] [--worktree <dir>] [--code-mode]",
          "terms --hook"), (
            "`lead` prints the terms `cos start` writes to <brief>.terms.md: harness preface, lead.md, the profile's "
            "terms and inline files, the Code Mode terms; `--parent ''` names `none`",
            "`--hook` is the SessionStart hook `cos chief` and `cos start` give a Claude Code chief or lead, not a "
            "command to type: when the terms the installed cos renders differ from those the session launched on "
            "(COS_TERMS, their digest), it writes them to <state root>/.sessions/terms/<digest>.md and tells the "
            "session to read that file, since /restart and /compact keep the launch terms",
            "the hook prints nothing and exits 0 on any failure")),
    )),
    ("OBSERVE", (
        ("board", "[--live] [--all]", "print the board from Restate's last reads", "rL",
         ("board [--live] [--all]",), (
            "no GitHub call: each PR as Restate last read it, each lead's pane from Rex; exits 1 when Restate or "
            "Rex does not answer",
            "last, the ledger's open requests by owner, printed even when Restate or Rex does not answer",
            "`--live` reads GitHub and Rex now instead, and writes nothing",
            "`--all` prints one board section per ledger and needs no LEDGER_DIR")),
        ("queue", "[--json] [--serve]", "what needs you across every ledger, ranked", "r",
         ("queue [--json]", "queue --serve [--port N]"), (
            "order: leads waiting on a prompt, asks oldest first, PRs ready to merge (`cos watch` ones from Restate), "
            "stalled PRs; no gh call",
            "each line carries the id `cos decide` takes",
            "`--serve` opens the same queue as a page on 127.0.0.1 (token in its URL); "
            "its decisions are recorded like `cos decide`")),
        ("watches", "[--json] [--serve]", "every PR cos watches, its owner and its wakes", "r",
         ("watches [--json]", "watches --serve [--port N]"), (
            "one row per PR: watched by a ledger task or a Restate subscriber (`cos watch` or a push); "
            "the owner session live, gone or unknown; the last WAKE and its outcome; no gh call",
            "`--serve` opens it as a page on 127.0.0.1 (token in its URL) with the event feed, refreshed every "
            "poll")),
        ("pr", "<lead|number|PR url>", "print one PR's live state", "rL", ("pr <lead|number|PR url>",), (
            "checks, review, open threads and flags from one GraphQL call",
            "a PR URL works without LEDGER_DIR; a lead or a number is looked up in the ledger")),
        ("directory", "[target]", "find a task, PR or lead from recorded ownership", "r",
         ("directory [target] [--all] [--archive] [--json]",), (
            "`cos directory <PR url>` names its owner; the target is a task ID, a lead name or a PR URL",
            "`--all` searches every ledger; `--archive` shows only PRs last confirmed closed or merged")),
    )),
    ("STEER", (
        ("decide", "<id> approve|reject|note", "record your decision on a queue item, then act", "w",
         ("decide <id> approve|reject|note [--reason <text>]",), (
            '`cos decide <id> reject --reason "<why>"`: the id comes from `cos queue`',
            "an ask is answered, a ready PR's approve merges it at the head you saw, and a rejected PR's lead is told")),
        ("watch", "<PR url> [--take]", "have Restate wake this session for its PR", "w",
         ("watch <PR url> [--take]",), (
            "run it from the agent session that owns the PR: it needs no chief",
            "subscribes this session in the PR's Restate object, after any session already there; "
            "`--take` puts it first and makes it the owner")),
        ("unwatch", "<PR url>", "decline the PR's wakes for this session", "w", ("unwatch <PR url>",), (
            "for good: this session's later pushes and watches leave it declined, until `cos watch --take`",
            "outside an agent session it declines every subscriber")),
        ("ack", "[--ask] <PR url> <reason>", "answer this session's wake with no push", "w",
         ("ack [--ask] <PR url> <reason>",), (
            "run it from the session a WAKE reached when the wake needs no push: a review with nothing to fix, a check "
            "main fails too, a thread that waits on your human",
            "the ack timer then marks no session `no ack` and pops nobody up; the same state does not wake it again, "
            "a new one does",
            "`--ask` also pops your human up once with the reason as its question",
            "exits 1 when this session holds no delivered wake on the PR, or Restate does not answer")),
        ("flag", '<ledger|repo> "<issue>"', "file a defect in another repo's chief's inbox and ring that chief", "w",
         ('flag <ledger|repo> "<issue>" [--evidence <path>]... [--key <key>]',), (
            "the target: a ledger's name, `cos-<target>`, a directory (its repo's chief) or owner/repo or a GitHub "
            "URL (the chief whose origin it is); several or none is refused, since a ledger lives on its chief's "
            "machine",
            "files `ledger ask - --to driver` there, naming you (ledger, LEDGER_AS, conversation, repo, branch, "
            "commit) and each evidence path, keyed by `--key` or the ledger and the issue: the same issue flagged "
            "again, by anyone, finds the open item and rings no one",
            "a new item rings the ledger's live chief at its current Reason address, never a session name; with "
            "none it waits in the inbox, which the chief reads at its next start")),
        ("tell", '"<message>"', "send a lead's message to its ledger's inbox and live chief", "wL",
         ('tell "<message>"',), (
            "a lead's every `DONE:`, `FAILED:` and `QUESTION:`, from its own shell: files `ledger ask - "
            "\"$LEDGER_AS: <message>\" --to driver`, which stays open after the lead's task ends",
            "then rings the ledger's live chief at its current Reason address, as `cos flag` does, so a chief that "
            "restarted under a new address still gets it, and Reason names the lead as the sender; with none it "
            "waits in the inbox, which the chief reads at its next start",
            "exits 1 when the ledger refuses the item, 2 with no message or no LEDGER_DIR and LEDGER_AS")),
        ("claim-hook", "[--harness <kind>]", "subscribe this session to each branch it pushes", "w",
         ("claim-hook [--harness claude-code|codex|antigravity]",), (
            "a Claude Code PostToolUse hook on Bash, not a command to type: the README has the settings; "
            "`--harness` names the harness whose payload it reads, as the hooks `cos chief` and `cos start` pass do",
            "as a PreToolUse hook it denies `gh pr merge` and production deploys: the human merges (cos queue)",
            "the branch's PR then wakes this session first; not for a non-GitHub remote or the default branch",
            "as a SessionEnd hook it takes the session off its PRs and hands a waiting wake on; "
            "as a SessionStart resume hook it puts it back and prints a wake it missed",
            "as a Stop hook it records each wake the session leaves unanswered in .sessions/stops.jsonl, and with "
            "`cos machine --write --stop-gate block` on the orchestrator refuses that stop once",
            "when restate-server does not answer it appends one line to .sessions/hook.log and exits 0")),
        ("side", "<ledger> | --open [<ledger>]", "the chief's side pane: what needs you, and the open requests", "w",
         ("side <ledger>", "side --open [<ledger>]"), (
            "opened by `cos chief` in Rex, a third of the chief's tab; run it yourself in any terminal",
            "its keys decide the top item as `cos queue --next`'s do, through the same code",
            "it reads each ledger's events.jsonl once a second, Rex and Restate at most once a minute; no gh call",
            "it refuses inside an agent, as `cos decide` does",
            "`--open`, from any terminal or agent, puts it back beside the ledger's live chief in Rex, unfocused: a "
            "live one is reused, a husk replaced; the ledger is a name under the state root, a directory, else "
            "$LEDGER_DIR, else this repo's; with no live chief or no Rex pane to open beside it refuses, saying how "
            "to fix it")),
        ("doorbell", "<ledger> <agy pid> <Rex block> [<Rex session>]", "ring an idle agy chief when Reason holds its mail",
         "w", ("doorbell <ledger> <agy pid> <Rex block>",), (
            "started by `cos chief --harness agy` in Rex, not a command to type; it exits with the chief",
            "Reason hands an agy session its mail only at its next turn: this types one line into the chief's empty "
            "prompt while it is idle, checked again before Enter, and Reason's hook delivers the mail with that turn",
            "logs each ring to <ledger>/agy/doorbell.log")),
    )),
    ("FINISH", (
        ("check", "[<task>]", "run a lead's check at its worktree's HEAD and log it", "wL", ("check [<task>]",), (
            "runs the task's `check` field (`cos start --check`) from its worktree, by default $LEDGER_AS's; "
            "refuses a dirty worktree: commit first",
            "writes .cos/check/<sha>.log: sha, tree, command, host, start time, the output, then the exit and wall "
            "seconds; `cos evidence` needs a passing one at the PR head",
            "exits with the check's exit, or 1 when the check moved HEAD or left the worktree dirty")),
        ("evidence", "<task>", "check a lead's evidence file against its PR head", "rL", ("evidence <task>",), (
            "run it before you approve: it fails on a stale SHA, a failing criterion or no review place",
            "it fails when the lead's transcript shows no fresh-context Agent call after the evidence SHA was "
            "committed, and prints `unverified: brief check` when the transcript is not on this machine",
            "on a pass it prints the places to review first and what the lead left unproven",
            "with a `check` field it fails unless `cos check` left a passing log for that command at the PR head",
            "the task needs the fields pr, worktree and evidence")),
        ("audit", "<task|transcript.jsonl> <skill>...", "which named skills a lead ran, from its transcripts here",
         "rL", ("audit <task | transcript.jsonl> <skill>...", "audit --agent-after <epoch> <task | transcript.jsonl>"), (
            "per skill, each signal and its file:line: a Skill call, a read of its SKILL.md, or an Agent call to the "
            "agent it spawns (comment-sicko for no-comments); else `none`",
            "a signal shows what the session did, not that it followed the skill",
            "exits 1 when a named skill has no signal, 2 when the transcript is not on this machine",
            "--agent-after prints the lead's first non-fork Agent call after that second, for cos evidence")),
        ("close", "<task>", "close a lead whose PR merged or closed", "wL", ("close <task>",), (
            "sets the task done for a merge, dropped for a close; refuses an open PR or a dirty worktree",
            "safe to run again after a close that failed halfway")),
        ("revive", "[--all] [--dry-run] | --auto", "reopen the leads a Rex kill or restart halted", "wL",
         ("revive [--all] [--dry-run]", "revive --auto"), (
            "`cos revive --dry-run` shows what it would reopen; `--all` covers every ledger",
            "a lead reopens in its playground, Rex session <ledger>-leads: a tab with room, else a new one",
            "never a lead whose PR is merged or closed (it prints the cos close line), that exited cleanly or runs "
            "elsewhere",
            "`--auto`, which `cos serve` runs each minute unless `cos machine --write --auto-revive off`, reopens a no-PR lead that died "
            "uncleanly, with backoff and one pop-up",
            "`--auto` also reopens a ledger's Claude Code chief that died uncleanly once a lead wrote to it since, in "
            "a new Rex session, with the same backoff and pop-up, unless `cos machine --write --auto-chief-revive off`")),
        ("restart-stale", "[--dry-run] [--name <worker>] | --auto", "move idle agent sessions onto the installed Claude Code",
         "wL", ("restart-stale [--dry-run] [--name <worker>]", "restart-stale --auto"), (
            "a rex-agents worker on this machine whose Claude Code is not the version ~/.local/bin/claude links to, and idle 120 s, "
            "gets /restart typed into its prompt: same process, pane and conversation, on the installed version",
            "Remote Control is disconnected first and reconnects by itself, under a new link",
            "a busy, shell or waiting session waits; a chief is told once per version, never restarted",
            "`--auto`, which `cos serve` runs each minute unless `cos machine --write --auto-restart off`, stops after 3 tries per version",
            "each pass first acts on the `cos restart-me` requests, and leaves a session that has one to it")),
        ("restart-me", '[--force] ["<note>"]', "have your own Claude Code session restarted in place, then continue from note",
         "w", ('restart-me [--force] ["<note>"]',), (
            "run it from a Claude Code session in a Rex pane, then end your turn: once the session has been idle 5 s, "
            "the next `cos restart-stale` pass types /restart into its pane, and the pass after sends `cos: restarted "
            "onto <version>; continue: <note>` over Reason, never into the prompt",
            "the same process, pane and conversation, with the installed Claude Code, plugins, skills, settings files "
            "and hook code loaded anew; the appended system prompt (the terms) stays as launched, but a session "
            "`cos chief` or `cos start` launched with `cos terms --hook` is pointed at the installed cos's terms when "
            "they changed; a chief too, on any version",
            "a second while one is pending keeps the first; a prompt that reaches the session first drops it",
            "a lead's Remote Control is disconnected first; a chief's never is: it is asked once to disconnect it",
            "refused (exit 2), with nothing written, outside a Claude Code session in a Rex pane (Codex and agy have no "
            "in-place restart: it names their command), with `cos machine --write --auto-restart off`, and while "
            "nothing its last restart loaded has changed",
            "`--force` skips that last check, after a change it does not see: a hook script, a skill, a local plugin, "
            "a project's .claude/settings",
            "3 failed tries, a launch /restart cannot carry over, or 30 minutes, drop the request and tell the chief "
            "of the task the session leads, else you by pop-up",
            "a keystroke or WAKE landing between the last idle check and the Enter still meets the /restart: "
            "the window is narrowed, not closed")),
        ("watchdog", "[--auto]", "nudge a quiet lead with no PR, then tell its chief, then you", "w",
         ("watchdog [--auto]",), (
            "`cos watchdog` prints each lead it watches, in every ledger here: what its session or pane reads, for how "
            "long, and what `--auto` would do; it writes and sends nothing",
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
            "it until Reason delivers it or finds no live chief",
            "`--auto`, which `cos serve` runs each minute unless `cos machine --write --auto-watchdog off`, keeps its "
            "record in <state root>/.sessions/watchdog.json")),
        ("failover", "[--dry-run] | --auto", "move a lead or chief whose Claude account hit its usage cap to the next one",
         "w", ("failover [--dry-run]", "failover --auto"), (
            "an account is the default (no CLAUDE_CONFIG_DIR) or each ~/.claude-* directory holding .claude.json; a "
            "session is capped when its transcript's last reply is Claude Code's usage-limit error, never a 429 or 529",
            "at a safe point (idle, its prompt empty) it types /exit, copies the transcript to the next account that is "
            "not capped, and resumes the same conversation there: a lead with `rex-agents resume --env "
            "CLAUDE_CONFIG_DIR=...`, a chief with `cos chief --resume` typed into its pane's shell",
            "a session stays on its new account after the reset; with every account capped nothing moves and you get "
            "one pop-up per earliest reset",
            "`--dry-run` prints what it would do; `--auto`, which `cos serve` runs each minute unless "
            "`cos machine --write --auto-failover off`, keeps its record in <state root>/.sessions/failover.json")),
    )),
    ("LEARN", (
        ("retro", "[--since <time>]", "one JSON line per closed task", "r", ("retro [--since <time>]",), (
            "`--since <time>` keeps the tasks closed after it",
            "`cos distill` reads these records")),
        ("distill", "[--dry-run]", "turn the week's retros into draft PRs", "w", ("distill [--dry-run]",), (
            "`cos distill --dry-run` previews the run, the closed tasks retro read first, and opens nothing",
            "fails with a notice, keeping its cursor, when retro reads no closed task while a ledger shows one "
            "closed since the last good run",
            "`cos serve` runs it at the weekend on the orchestrator; it needs the cos source repo at COS_SRC "
            "(~/Code/cos)")),
        ("cost", "[--since <YYYY-MM-DD>] [--json]", "tokens and your touches per PR, from this machine's transcripts",
         "r", ("cost [--since <YYYY-MM-DD>] [--json]",), (
            "charges each API call to the PR of the worktree and branch it ran in; the cohort line counts the calls "
            "on no PR's branch",
            "the summary covers the PRs merged since the date (default 7 days ago): median and p90 units, human "
            "prompts and decisions per PR, and the share spent in wake windows",
            "exits 1 when the Restate admin API or a gh read fails, still printing the rest; it writes nothing")),
        ("improve", "metrics|mine|sample|score", "Phase 0's turn metrics and correction miner, from this machine's "
         "transcripts", "w", ("improve metrics [--weeks <n>]",
                              "improve mine [--days <n>] [--max-budget-usd <usd>] [--batch <n>]",
                              "improve sample [--seed <n>]", "improve score <sample file>"), (
            "metrics writes <state root>/improve/metrics/<ISO week>.json: product and overhead typed turns, merged "
            "product changes, turns per change and the guardrails",
            "mine labels each new typed turn with one `claude -p` on Sonnet per batch, under --max-budget-usd "
            "(default 5); a rerun labels only turns it has not",
            "sample writes 100 turns to label (50 the miner flagged as corrections, 50 not); score prints precision "
            "and recall on corrections",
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
                          COS_ROLE is chief, lead or profile; COS_PROFILE is the profile's name, unset
                          for the chief
  COS_STATE               the state root (default ${XDG_STATE_HOME:-~/.local/state}/cos): the ledgers
                          `cos queue` and `cos board --all` walk, profile memory,
                          each teammate's log (teammates/<name>: profile.json, requests.jsonl)
  XDG_CONFIG_HOME         your profiles live in ${XDG_CONFIG_HOME:-~/.config}/cos/profiles, global teammates
                          in ${XDG_CONFIG_HOME:-~/.config}/cos/teammates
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
    return chief_memory.migrate(*repo(), given or chief_memory.configs())


def launch_profile(args):
    if args in (["-h"], ["--help"]):
        print(usage("profile"))
        return 0
    if len(args) not in (1, 3) or not all(args) or args[0].startswith("-") or args[1:2] not in ([], ["--harness"]):
        print(usage("profile"), file=sys.stderr)
        return 2
    name = args[0]
    try:
        spec = profile_config.resolve(name, args[2] if len(args) == 3 else None, worktree=os.getcwd())
        for file in filter(None, (spec["path"], spec["overlay"])):
            if re.search(r"\b(CHIEF|LEDGER_AS|LEDGER_DIR)\b", profile_config.parse(Path(file))[1]):
                raise profile_config.Error(f"profile {name}: move lead-only instructions from {Path(file).name} to LEAD.md")
        terms = spec["terms"].replace("PLUGIN", spec["plugin_dir"])
        terms += "".join("\n" + Path(file).read_text() for file in spec["inline"])
        kind = spec["kind"]
        env = os.environ.copy()
        for key in ("LEDGER_AS", "LEDGER_DIR", "REX_AGENTS_RECORD"):
            env.pop(key, None)
        env.update(COS_ROLE="profile", COS_PROFILE=spec["name"])
        if "PATH" in env:
            env["PATH"] = os.pathsep.join(part for part in env["PATH"].split(os.pathsep)
                                          if not part.rstrip("/").endswith("/cos/shims"))
        executable = shutil.which(kind, path=env.get("PATH"))
        if executable is None:
            raise profile_config.Error(f"{kind} is required on PATH")
        command = [executable, "--model", spec["model"]]
        if kind == "claude":
            if env.get("COS_LEAD_CONFIG"):
                env["CLAUDE_CONFIG_DIR"] = env["COS_LEAD_CONFIG"]
            settings = spec["settings"]
            Path(settings["autoMemoryDirectory"]).mkdir(parents=True, exist_ok=True)
            command.extend(["--effort", spec["effort"]])
            if spec["permission_mode"]:
                command.extend(["--permission-mode", spec["permission_mode"]])
            command.extend(["--settings", json.dumps(settings), f"--append-system-prompt={terms}"])
        else:
            # TOML basic strings follow JSON escaping and also forbid raw DEL.
            instructions = json.dumps(terms, ensure_ascii=False).replace("\x7f", "\\u007f")
            command.extend(["-c", f'model_reasoning_effort="{spec["effort"]}"',
                            "-c", f"developer_instructions={instructions}"])
        os.execvpe(executable, command, env)
    except (profile_config.Error, OSError, ValueError) as e:
        print(f"cos profile: {e}", file=sys.stderr)
        return 1


def profiles(args):
    if args not in ([], ["--json"]):
        print(usage("profiles"), file=sys.stderr)
        return 2
    found, rc, when = [], 0, ("use_when", "avoid_when")
    for entry in profile_config.listing():
        path = Path(entry["path"])
        try:
            meta, _ = profile_config.parse(path)
            harness = profile_config.parse_harness(meta.get("harness") or profile_config.DEFAULT_HARNESS)["harness"]
            overlays = {kind: profile_config.parse(file)[0] for kind, file in profile_config.overlays(path).items()}
        except (profile_config.Error, OSError, ValueError) as e:
            print(f"cos profiles: {entry['name']}: {e}", file=sys.stderr)
            rc = 1
            continue
        if not meta.get("description"):
            print(f"cos profiles: {entry['name']}: no description in {entry['path']}", file=sys.stderr)
            rc = 1
        found.append({**entry, "description": meta.get("description", ""), "harness": harness,
                      **{key: meta.get(key, "") for key in when},
                      "overlays": {kind: {key: keys.get(key, "") for key in (*when, "gaps")}
                                   for kind, keys in overlays.items()}})
    if args:
        print(json.dumps(found))
        return rc
    for p in found:
        print(f"{p['name']}{' (user)' if p['user'] else ''}: {p['description']}")
        print(f"  harness: {p['harness']}")
        for key in when:
            if p[key]:
                print(f"  {key.replace('_', ' ')}: {p[key]}")
        if p["overlays"]:
            print(f"  runs on: {', '.join(p['overlays'])}")
        for kind, keys in p["overlays"].items():
            for key, text in keys.items():
                if text:
                    print(f"  {kind} {key.replace('_', ' ')}: {text}")
    return rc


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
        if not rest and "--description" in opts:
            return teammate_loop.new(args[1], opts["--description"],
                                     opts.get("--harness", profile_config.DEFAULT_HARNESS), "--global" in opts)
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
    """The canary's state (cos/canary.py) as (text, failed), or None: its last pass for the installed cos failing,
    else no main fetched for canary.UNFETCHED_S, else that pass passing; none yet, or one for another version, which
    the next pass replaces, says nothing."""
    record = canary.result()
    record = record if record and record.get("version") == __version__ else None
    sha = str((record or {}).get("sha"))[:7]
    if record and record.get("exit") != 0:
        return f"the installed cos check ({__version__}) fails on main @ {sha}; log {record.get('log')}", True
    if (unfetched := canary.unfetched()) and time.time() - unfetched[0] > canary.UNFETCHED_S:
        since = time.strftime("%Y-%m-%d %H:%M", time.localtime(unfetched[0]))
        return f"the canary has not fetched main from {canary.src()} since {since}: {unfetched[1]}", True
    return (f"canary: the installed cos check ({__version__}) passes on main @ {sha}", False) if record else None


def _canary_problems():
    found = _canary()
    return {"canary": found[0]} if found and found[1] else {}


def _alert(problems):
    """One line per problem, and one pop-up to the human for each problem not popped up yet, sent to the person
    machine.json names as notify (its cos-actions session), else to this machine's own. .doctor-alerted.json under the state root keeps the
    keys popped up: a problem that clears leaves it, so its return pops up again, and a failed pop-up is never kept,
    so the next run sends it again. cos serve's doctor and the com.0xjgv.cos-doctor job both run this, so a lock
    beside the record holds its read to its write: two runs at once pop a problem up once. A lock it cannot take (an
    unwritable state root) costs one line, not the problems."""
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
        kept = alerted & set(problems)
        for key, text in problems.items():
            print(f"PROBLEM {text}")
            if key in alerted:
                continue
            if isinstance(person, str) and person \
                    and _reason("send", "--notify", person, f"cos doctor: {text}") is not None:
                kept.add(key)
            else:
                print(f"cos doctor --alert: no pop-up for {key}; the next run tries again", file=sys.stderr)
        if kept != alerted:
            tmp = record.with_name(record.name + ".tmp")
            try:
                tmp.write_text(json.dumps(sorted(kept)) + "\n")
                os.replace(tmp, record)
            except OSError as e:
                print(f"cos doctor --alert: {e}", file=sys.stderr)
    return 1 if problems else 0


def _launchd_domain(label):
    """Where launchd has label loaded: gui (a LaunchAgent `cos install-launchd` wrote), system (a LaunchDaemon an
    admin installed, as on a machine that runs cos with no screen login), or None."""
    for domain in (f"gui/{os.getuid()}", "system"):
        if _output("launchctl", "print", f"{domain}/{label}") is not None:
            return domain.split("/")[0]
    return None


CLAIM_HOOK_EVENTS = ("PostToolUse", "SessionStart", "SessionEnd", "Stop")
PSTACK = "pstack@cursor-plugins"  # the plugin of the packaged lead profile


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
               f"no {PSTACK} plugin, so a `cos start` there with no --profile refuses the lead profile; run "
               f"`CLAUDE_CONFIG_DIR={q} claude plugin install {PSTACK}`"))
    return [(f"account {config}: {good if ok else bad}", not ok) for ok, good, bad in checks]


def _launch_lines():
    """(text, problem) per line on what a lead launch needs: its profiles on their default harness and on each other
    harness their overlays allow, rex-agents and the claim hooks."""
    out, resolved = [], []
    entries = {entry["name"]: entry for entry in profile_config.listing()}
    skills = profile_config.config_dir() / "skills"

    def refused(name, e, kind=""):
        prefix = f"profile {name}"
        rest = str(e)[len(prefix):] if str(e).startswith(prefix) else f": {e}"
        return f"{prefix}{f' on {kind}' if kind else ''}{rest}"

    for name in sorted(entries):
        user = entries[name]["user"]
        try:
            spec = profile_config.resolve(name)
        except (profile_config.Error, OSError, ValueError) as e:
            spec, seen, text = None, str(e), refused(name, e)
            if name == profile_config.LEAD:
                out.append((f"{text}; every `cos start` with no --profile runs it, so each refuses", True))
            else:
                out.append((text if user else f"{text} (unavailable here)", user))
        else:
            seen = ""
            resolved.append(name)
            missing = [skill for skill, on in spec["settings"].get("skillOverrides", {}).items()
                       if on == "on" and not (skills / skill / "SKILL.md").is_file()]
            if missing:
                out.append((f"profile {name}: skills_on names no skill in {skills}: {', '.join(missing)}", False))
        # A `cos start --harness` of another kind its overlays allow: what it would refuse. The default harness's own
        # refusal is not repeated.
        for kind in profile_config.overlays(Path(entries[name]["path"])):
            if spec and kind == spec["kind"]:
                continue
            try:
                profile_config.fit(name, kind)
            except (profile_config.Error, OSError, ValueError) as e:
                if str(e) != seen:
                    text = refused(name, e, kind)
                    out.append((text if user else f"{text} (unavailable here)", user))
    if resolved:
        out.insert(0, (f"profiles: {', '.join(resolved)} resolve", False))

    if not shutil.which("rex-agents"):
        out.append(("rex-agents: not on PATH, so `cos start` cannot launch a lead", True))
    else:
        launch = _output("rex-agents", "launch", "--help") or ""
        lacks = {"--settings": "a lead keeps its own memory, skills and plugins, not its profile's",
                 "--append-system-prompt-file": "a lead's terms go at the end of its brief, and a Codex profile "
                                                "with inline files refuses to start"}
        gaps = [flag for flag in lacks if flag not in launch]
        out += [(f"rex-agents launch lacks {flag}: {lacks[flag]}; update rex-agents", True) for flag in gaps]
        if not gaps:
            out.append((f"rex-agents launch: {', '.join(lacks)}", False))

    # Besides this shell's config, each account a lead can run on: COS_LEAD_CONFIG and each of actions.accounts()
    # holding .claude.json, which cos start --account <name> takes.
    sys.path.insert(0, str(PKG / "bin"))
    import actions
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    lead = os.environ.get("COS_LEAD_CONFIG")
    accounts = [Path(d) for d in actions.accounts() if Path(d, ".claude.json").is_file()]
    accounts = ([Path(lead)] if lead else []) + accounts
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
        procs = _processes()
        return _alert({**(_restate_problems(alert=True) if orchestrator else {}), **_session_problems(procs),
                       **_machine_problems(procs), **_sweep_problems(),
                       **(_distill_problems() | _canary_problems() if orchestrator else {})})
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
             **({"auto_canary": "the canary"} if orchestrator else {})}
    for key, what in loops.items():
        on, why = serve_loop.supervised(key, serve_env)
        line(f"cos serve runs {what}: {'on' if on else 'off'} ({why})")
    if orchestrator and (found := _canary()):
        line(*found)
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
            "profiles": profiles, "teammate": teammate, "teammates": teammates, "doctor": doctor,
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
