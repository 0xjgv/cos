import os
import subprocess
import sys
from pathlib import Path

from . import __commit__, __version__

_LAZY = {"teammate_loop": ("teammate",), "rule_book": ("bin", "rules")}


def __getattr__(name):
    if name in _LAZY:
        import importlib
        mod = importlib.import_module("." + ".".join(_LAZY[name]), __package__)
        globals()[name] = mod
        return mod
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def _teammate():
    return sys.modules[__name__].teammate_loop


def _rules():
    return sys.modules[__name__].rule_book

PKG = Path(__file__).resolve().parent
SCRIPTS = {"close": "close.py", "start": "cos-start", "verify": "verify.py",
           "evidence": "verify.py", "revive": "revive.py",
           "restart-stale": "restart.py", "watchdog": "watchdog.py",
           "asker": "asker.py",
           "claim-hook": "claim.py", "machine": "machine.py",
           "audit": "audit.py", "terms": "terms.py", "flag": "flag.py", "tell": "tell.py",
           "promises": "promises.py", "handoff": "handoff.py", "wakes": "wakes.py",
           "report": "report.py", "leftovers": "leftovers.py"}
PROMPTS = ("cos", "brief", "lead", "lead-codemode")
COS_LABEL = "com.0xjgv.cos"
JOBS = ((COS_LABEL, "cos serve: the wakes loop, the host and minute loops"),)
LAUNCH_DAEMONS = Path("/Library/LaunchDaemons")
RESTATE_LABEL = "com.0xjgv.restate-server"
RETIRED_LABELS = ("com.0xjgv.distill", "com.0xjgv.cos-heartbeat", "com.0xjgv.cos-teammates", "com.0xjgv.cos-durable",
                  "com.0xjgv.cos-doctor", RESTATE_LABEL)
# The help, one entry per command under the stage of work it serves:
# (name, arguments shown in the index, summary, tags, usage lines, hints).
# Tags: r reports only, w changes something, L acts on the ledger LEDGER_DIR names.
HELP = (
    ("SET UP", (
        ("machine", "[--write [--notify|--auto-restart|--auto-watchdog|"
                    "--auto-promises <value>]...]",
         "print this machine's name and Rex address", "w",
         ("machine [--write [--notify <person>] "
          "[--auto-restart on|off] [--auto-watchdog on|off] [--auto-promises on|off]]",), (
            "prints this machine's Reason name, Rex tailnet URL, notify person and auto "
            "switches from <state root>/machine.json, else as probed (reason-network who, rex whoami)",
            "`--write` records the probe in <state root>/machine.json, which cos reads with no network "
            "call, and keeps the notify person and auto switches",
            "`--notify <person>` names the Reason person that gets the human's pop-ups "
            "(the laptop's, on a machine with no screen), sent to that person's cos-actions session since Reason "
            "takes a bare person only as your own name; a later `--write` keeps it. With none, this machine's own",
            "`--auto-restart off`, `--auto-watchdog off` and "
            "`--auto-promises off` (machine.json's auto_restart, auto_watchdog and "
            "auto_promises) stop `cos serve` running `cos restart-stale --auto`, "
            "`cos watchdog --auto` and `cos promises --auto` here from its next minute, with "
            "no restart; `on`, as with none, runs them. COS_AUTO_RESTART, COS_AUTO_WATCHDOG "
            "or COS_AUTO_PROMISES at 1 or 0 in `cos serve`'s environment overrides its switch")),
        ("install-launchd", "[--refresh]", "install the launchd job that runs cos serve",
         "w", ("install-launchd [--refresh]",), (
            "macOS only, the job kept running from login: com.0xjgv.cos keeps `cos serve` running, with this shell's "
            "PATH and REX_SERVER, since its parts run gh, rex and reason-network",
            "run it again when PATH or REX_SERVER changes: com.0xjgv.cos keeps this shell's values",
            "first boots out and removes each job "
            "file that runs this cos and is not this one (com.0xjgv.distill, cos-durable, cos-teammates, "
            "cos-heartbeat and cos-doctor), and restate-server's whatever it runs, whose state dir stays; "
            "a job loaded with the same file keeps running, a disabled one stays off, one that will not stop exits 1",
            "a loaded restate-server stays while <state root>/wakes.db holds no import of its state: the other jobs "
            "are refreshed and it exits 1 naming the fix, `python3 scripts/restate_cutover.py` from a cos checkout, "
            "then `cos install-launchd --refresh`; it stays too, with exit 1 and the cause, while `launchctl` cannot "
            "say whether it runs or its bootout leaves it loaded",
            "`--refresh` (run by every install and update) does nothing unless a job here runs this cos; then it "
            "installs the jobs with their PATH and REX_SERVER (a LaunchDaemon with its SSH_AUTH_SOCK too), not this "
            "shell's, and restarts a `cos serve` that runs another build",
            "with no screen login (no gui/<uid> domain, as on the mini) no LaunchAgent loads, so it writes the jobs "
            "as LaunchDaemons that run as you (UserName, with your HOME) to <state root>/boot/, changes nothing else, "
            "and prints the commands an admin runs once: `launchctl bootout` of each retired daemon joined by `&&` "
            "to the `rm` of its file (the `rm` alone when launchd says it has no such job), then `install` and `launchctl bootstrap` of each new or changed one; after that, "
            "`--refresh` restarts a `cos serve` of another build with no sudo while its daemon file is unchanged")),
        ("serve", "[--host-only]", "run cos's long-running work: what launchd keeps alive", "w",
         ("serve [--host-only]",), (
            "its parts run in threads: `cos teammate host`, and, from a minute after start, `cos wakes` (the "
            "wakes loop, `cos help wakes`) each minute, and "
            "`cos restart-stale --auto`, `cos watchdog --auto` and `cos promises --auto` "
            "each minute unless switched off, a switch read anew each minute (see "
            "`cos machine`; README's Stale sessions, PR tasks and Promise triggers)",
            "`--host-only` is accepted and changes nothing",
            "exits 1 when any part stops, so launchd (com.0xjgv.cos, which `cos install-launchd` installs) starts it "
            "again, at most every 10 s; launchd leaves one that hangs alone",
            "logs to ~/.local/state/cos/cos-launchd.log")),
        ("wakes", "", "run one pass of the loop that wakes sessions for their PRs", "w", ("wakes",), (
            "`cos serve` runs it each minute; by hand it runs one pass and prints each step that fails, naming its "
            "PR or branch",
            "this machine's wakes live in <state root>/wakes.db (SQLite; the state root COS_STATE, else "
            "$XDG_STATE_HOME/cos, else ~/.local/state/cos, whatever LEDGER_DIR names), written by the hooks of the "
            "sessions here, `cos watch`, `cos unwatch`, `cos ack`, `cos decide` and each pass; a pass holds "
            "<state root>/wakes.lock, so a second one at once does nothing and says so",
            "a pass reads from GitHub each PR and pushed branch whose read is due, 20 PRs to a `gh api graphql` "
            "call: every COS_POLL_S seconds (330), or COS_POLL_HOT_S (60) while a PR has checks running, a merge "
            "state GitHub is still computing, a head committed in the last 30 minutes or a wake waiting for its "
            "confirming read, or while a branch was pushed in the last 30 minutes with no PR yet; a failed read moves that key's next read on",
            "a pass also probes the open PRs whose read is not due, 20 to a call that costs 1 point, for when each was "
            "updated and its newest comment and review, and reads in full at once each one that changed since its last "
            "full read; a probe that fails says so on stderr and moves no read",
            "a read that fails is never stored: a PR or branch GitHub's reply names in an error, or whose batch "
            "printed no reply, is left unread for that read with what its doc last read standing; a branch left "
            "unread moves to no PR "
            "that pass; a batch that failed whole is read again one key per call only when GitHub refused the query "
            "before running it, not for a rate limit; a pass that reads no key of a read holding a PR says so on "
            "stderr",
            "a read holds a new wake key until a later read finds it again with no check pending that holds it, so "
            "one burst split across two reads sends one WAKE naming all of it: a failed check, alone or beside review "
            "feedback, waits for every check still running, and feedback alone for any but GitHub Actions' (a review "
            "bot's, a commit status); a conflict alone goes at once, and a held wake goes COS_SETTLE_MAX_MIN minutes "
            "(10) after the hold began however often its key changed, so a hung check or a stream of comments cannot hold it",
            "once bots opened review threads on more than 3 heads since a person last wrote on the PR, a wake leaves out "
            "each open thread no person wrote in; every other kind still wakes (README's Bot rounds)",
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
        ("update", "[vX.Y.Z|main]", "install the latest release, that one, or main's head", "w", ("update [vX.Y.Z|main]",), (
            "`cos update` installs the latest release; `cos update v0.6.0` pins or rolls back",
            "downloads no wheel when that version is already installed; needs a gh login that can read the repo",
            "then runs `cos install-launchd --refresh` and `cos leftovers`, so a second run finishes one cut short",
            "`cos update main` clones main, builds and installs its head as `make install` does, or neither when it is "
            "installed, and runs the same two; it prints `cos version` and the steps left to you: the `cos asker` line of "
            "each ledger whose chief runs without one, and `cos restart-me`; a step that fails exits 1 as `cos update: "
            "<clone|build|install|refresh>: <cause>`, and cos stays as it was unless the install had begun")),
        ("leftovers", "[--remove]", "list what older cos versions left here that no cos code uses now", "w",
         ("leftovers [--remove]",), (
            "lists and writes nothing; an install whose refresh worked runs it last: a `remove` line counts files of "
            "one name cos can prove it made, a `kept` line names one it cannot, or a record no rerun can make again; "
            "the last line counts what cos keeps: verify records, ledgers, and the worktrees and branches of closed "
            "tasks",
            "`--remove` deletes the `remove` lines' files alone, and a second run finds none left; one it cannot read "
            "or delete is named with the cause on stderr, exit 1")),
        ("version", "", "print the cos version and the commit it was built from", "r", ("version",), (
            "as `0.9.0 (16002b9)`; the commit ends in -dirty when the build had uncommitted changes",
            "`cos --version` prints the same")),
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
            "which its chief promotes into it",
            "a folder joined to a remote (`cos memory sync`) syncs before claude starts, warning when it cannot in "
            "15 s, and after each turn from a Stop hook")),
        ("memory", "migrate [--config <dir>]... | sync [--remote <url> | --if-changed]",
         "fold each Claude Code account's memory of this repo into the chiefs' shared folder, or sync it "
         "with the human's other machines", "w",
         ("memory migrate [--config <dir>]...", "memory sync [--remote <url> | --if-changed]"), (
            "every chief of a repo shares ~/.local/state/cos/memory/<owner>-<repo> (its origin remote, else "
            "cos-<main checkout dir>); run this once in the repo, by hand: nothing migrates on its own",
            "it copies each config dir's projects/<main checkout's path, each character but a letter or digit a "
            "dash>/memory there ($CLAUDE_CONFIG_DIR, COS_LEAD_CONFIG, ~/.claude and each ~/.claude-<account> "
            "with projects/, not a backup such as ~/.claude-work.bak, or each `--config <dir>`), renames it "
            "memory.pre-cos and links its path to the folder",
            "a file that differs from one already there is kept beside it as <name>.<config dir><ext>, said in the "
            "output, and MEMORY.md gains the lines it lacks, pointing at that copy; nothing is deleted",
            "a second run prints `nothing to migrate`; exits 1 when a copy fails, leaving that folder as it was",
            "sync, once per machine with `--remote <url>` (a private repo the human made), then bare, commits the "
            "folder, fetches, and pushes, fast-forwards or merges branch main (git 2.38+), its lock wait and git "
            "calls bounded at 15 s, its local git reading none of the human's git setup and its fetch and push all of "
            "it; a merge is pushed before the folder "
            "changes, so a failure exits 1 with git's cause and the files as they were",
            "a note both machines changed keeps ours and theirs as <stem>.<their machine><ext>, said on stdout; "
            "MEMORY.md merges by line, a line living as long as its file; `--if-changed` (the chief's Stop "
            "hook) makes no network call with nothing to commit or push",
            "a folder holding a link or a nested repo, MEMORY.md included, here or on origin, exits 1 naming it",
            "migrate syncs at its end and only warns when that fails; a folder with no origin never syncs")),
        ("start", "<lead> <flags>", "start a lead: task, worktree, terms and launch", "wL", (
            "start <lead> --repo <dir> --branch <branch> --title <title> --brief <file> --done <text> "
            "[--harness <spec> --why <reason>] [--account <name>|default] [--requires <skills>] [--check <cmd>] "
            "[--code-mode] [--dry-run]",
            "start --recover <lead> [--account <name>|default] [--dry-run]"), (
            "task, worktree, terms and launch in one step, safe to run again; `--dry-run` shows what a start would do; a start that launches (not `--dry-run` or `--recover`) ends with the `ledger set <lead> request=<req>` that links it to its request",
            "refused before any change, `--dry-run` included, for a brief without `## Goal`, `## Done criteria` (list "
            "items, each with `proof:` and its text), `## Open choices` (`(none)` alone, or items each with `default:` "
            "and its text and `decides:` lead, chief or human) and `## Scope`, or with a `repairs:` line there naming "
            "no PR URL, two of them or a `review:` line with no reason, fenced or elsewhere: a line per problem, then the template (`--recover` skips this)",
            "unfenced `## Scope` lines `repairs: <PR URL>`, the merged PR the work repairs, and `review: <reason>` go "
            "on the task as `repairs=` and `needs_review=`, the number of done criteria as `done_items=`, each printed",
            "a lead with a live worker of yours is started already: it says so, and sets its task active if a run cut "
            "short left it todo",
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
            "each new launch, including a relaunch under `--recover`, records the package commit as cos_build "
            "and the first 16 hex digits of the terms file's SHA-256 as terms_digest. An unstamped build or "
            "terms embedded in the brief give `unknown` for that field. Resuming a session keeps its record",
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
            "(leads.json's for this repo, else claude:opus:low): its terms for that harness, the files they inline and, on Claude Code, its "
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
        ("teammate", "new|ask|tidy <name> | host | sync",
         "create a teammate, ask it one question now, or sync teammates with your other machines", "w",
         ("teammate new <name> [--description <text>] [--harness <spec>] [--global]",
          "teammate ask <name> [--thread <id>] <question>", "teammate tidy <name>", "teammate host",
          "teammate sync [--remote <url>] [--global]"), (
            "`new`, in the repo: writes teammates/<name>/PROFILE.md in the main checkout, from a worktree too "
            "(outside a repo, in this dir), from the packaged template (cos/agents/teammate-profile.md) and nothing "
            "else; a commit keeps it",
            "with no `--description`, `new` writes the packaged role of that name: design-advisor, optimizer, "
            "reviewer or rsi, `--harness` replacing its own and dropping its `thread_effort`",
            "`cos teammate ask rsi sweep` gives a global teammate named rsi, on Claude Code or Codex and answering here, the "
            "output of `cos report --all` and recent notes of the ledger LEDGER_DIR names. A global rsi "
            "on agy or asked from another machine gets no evidence, and its prompt says why. A ledger that cannot be read stops the ask before the model runs",
            "`--harness` is claude:<model>[:<effort>], codex:<model>[:<effort>] or agy:<model>[:<effort>], within "
            "your limits; a codex or agy teammate cannot keep a .mcp.json or .claude/settings.json",
            "`--global` puts it in ${XDG_CONFIG_HOME:-~/.config}/cos/teammates/<name>, for every dir",
            "`new` refuses, writing nothing, a bad or taken name, a description that is empty, multi-line or does not "
            "read back as given, and a harness it cannot run or that is over your limits",
            "`ask` runs the teammate's harness once as the nearest teammates/<name> at or above this repo or dir, else "
            "the global one, and prints its answer, then `thread: <id>`; it takes minutes, so run it in the "
            "background; a failed run prints one line and exits 1 (README's Teammates); "
            "the question ends with the run's clock (29 minutes, and the UTC time it ends), so it answers by then; a "
            "profile's `thread_effort: <effort>` runs a `--thread` continuation at that effort",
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
            "`sync` syncs the teammates root `new` writes to (`--global`: the global one) with its git origin, as "
            "`cos memory sync` syncs a chief's folder: each teammate's PROFILE.md and memory/, and no other file "
            "there (its .claude/ and .mcp.json stay on this machine); a note or PROFILE.md both machines changed "
            "keeps ours, theirs beside it as <name>.<machine>.md, named on stdout, and each memory/MEMORY.md merges "
            "by line; prints what moved, or `up to date`",
            "`sync --remote <url>` makes the root a git repo with that origin, or repoints it, joining its history to "
            "the remote's; cos never creates the remote. It refuses a root that a repo's own git tracks a file in, "
            "naming it: that git already carries it. A root with no origin does not sync, and `sync` exits 1 saying so",
            "in a root that syncs, `ask`, `tidy` and `host` sync before a run copies memory/ and after its merge, "
            "with no network call when nothing is left to commit or push, and `new` after it writes PROFILE.md, each "
            "within 15 s; a sync that fails, passes that bound or raises is one warning line on stderr, and the "
            "answer is printed as before",
            "`sync` refuses, pushing nothing, an entry in a teammate's PROFILE.md or memory/ that is no regular file, "
            "a link in the root or as a teammate's memory/ (git would push its files as deleted), and a secret or "
            "git checkout in its memory/, naming it; it fails with git's cause and leaves the files as they were",
            "deliver, which the wakes loop (`cos help wakes`) runs here for each wake, end notice and close, finds "
            "the session on this machine and answers delivered, resumed, failed or unknown",
            "deliver: a session whose Rex pane runs a program gets it over Reason (`delivered`); one with no pane "
            "here, or a bare shell there, and no live Reason session is resumed with it when resume is true "
            "(`resumed`): a lead with a rex-agents record by `rex-agents resume` as its ledger task's owner, placed "
            "as `cos start --recover` places it, never one whose task's PR is merged or closed (`failed`, or "
            "`unknown` while the PR cannot be read), any other Claude Code session by `claude --resume <id>` in a "
            "new tab of the Rex session cos-sessions",
            "deliver: a wake to an Antigravity session goes over Reason and then cos types one fixed line and Enter into "
            "its pane, only when its last look showed its conversation, idle, with an empty prompt or only that line, "
            "left by an earlier wake: `delivered` once the turn shows, `unknown` mid-turn, with nothing sent unless the "
            "turn started during the send, else `failed` with the cause (a draft, a menu, a dialog, another "
            "conversation)",
            "deliver: a live Reason session with no pane here is `failed`; so is a pane that runs a program with no "
            "live Reason session for its conversation, after its packet goes to the ledger inbox of the open task "
            "the session leads (`--to` its lead, keyed by the PR and its state, so a retried WAKE reuses the item) and you get "
            "one pop-up a week per conversation: if the pane still runs it, run `/mcp` there and reconnect "
            "reason-network; if it runs another conversation, run `cos watch <PR url>` in it, named only on a WAKE "
            "whose own PR URL cos reads (never on an end notice); a Rex or Reason read that fails is `unknown`, "
            "with nothing done",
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
        ("report", "[--since <days> | --all]", "how leads did, or recurring classes across ledgers", "rL",
         ("report [--since <days> | --all]",), (
            "`--all` counts classes and `intervention` fields across all local ledgers and dates, including open work, "
            "then gives each ledger's last 30 days: merged tasks, outcome coverage, lessons and recurring classes. It "
            "prints no repo name, task ID or note text, counts a PR once per class across ledgers, and counts a "
            "malformed intervention, an unknown merge time or a failed clone read instead of failing",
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
            "(an `outcome: [<class>] <key>` on it naming a defect by commit or task, a defect note anywhere keyed by its PR URL, or a task "
            "whose `repairs` names its PR), `to judge` (a later commit on the clone's default branch that reverts or "
            "names its PR and no `outcome:` note on it keys by that sha), `none found` or `not on main` (`not scanned` when no clone can be read), and each PR "
            "no task holds that a classed note keys by its URL; the scan reads the local clone a task's `repo` "
            "names when its origin is that repo, and never fetches",
            "shows recorded launch builds, terms digests, models and effort for merged tasks in the window. "
            "Use `ledger set <task> intervention=<class>:<baseline>:<candidate>` on the task that changed cos. "
            "Use two distinct, exact clean build IDs from the report. Clear with `ledger set <task> intervention=`",
            "compares the two builds per repo on recorded lessons and escaped defects of that class, all known "
            "escapes, asks to the human and weighted tokens. Check coverage and task mix before drawing conclusions",
            "lists improvement opportunities when a class affected two or more merged tasks in the same repo "
            "during the window. Counts each task once across lessons and confirmed escapes, shows asks and token "
            "use on those tasks, and compares recurrence on each recorded intervention's two builds",
            "calls no model and no network and writes nothing; a source it cannot read is named with its cause and "
            "it exits 1, a usage error 2")),
        ("queue", "[--json] [--next] [--serve]", "what needs you across every ledger, ranked", "w",
         ("queue [--json]", "queue --next", "queue --serve [--port N]"), (
            "every ledger `cos board --all` walks, one ranked line each: leads waiting on a prompt first, then asks "
            "for `human` oldest first, then PRs ready to merge, then stalled PRs",
            "a PR whose task's history cannot be read is listed as stalled, `its history could not be read: ...`, "
            "with a read of the PR or none",
            "a PR whose lead is woken for no more bot review is listed as stalled at once, `<n> bot review rounds, lead "
            "not woken: ...` (README's Bot rounds)",
            "ready to merge: a `cos watch` PR while its PR doc reads it "
            "approved or needing no review, green and mergeable at a head not yet decided, and at least one "
            "`cos watch` subscriber has not declined it, as watch:ready:<o/r#n>; a PR only pushed is not listed",
            "a ready PR whose task has a check, brief, needs_review or done_items is stalled, `not verified at "
            "<sha7>: <its first reason>`, while `cos evidence` refuses its head; one whose base moved over its files "
            "since `cos verify` is not ready, not listed, and its lead gets a `base-moved` wake; any ready PR, as `its "
            "task changed while it was read`, when its task's stored pr changed or it ended between the board's read "
            "and ledger show, or its fields changed while either read gives it one of those; a ready PR carries "
            "its labels (`cos help evidence`) at the end of its ask, each after `; ` and never cut, and in its merge question",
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
            "it, as any read does), and `<n> bot review rounds, lead not woken` while its lead is woken for no more bot "
            "review (README's Bot rounds); "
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
            "a PR whose lead is woken for no more bot review says so, with what starts its wakes again (README's Bot "
            "rounds)",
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
            '`cos decide <id> reject --reason "<why>"`: the id comes from `cos queue`; `reject` and `note` need '
            "`--reason`; an id not in the queue now is refused and nothing is written",
            "records your decision as a decision event in the item's ledger (`ledger decide`: item, verdict, reason, "
            "PR head sha, time, by: human), then acts: an ask is answered with the verdict and reason; a ready PR's "
            "approve merges it first, as the repo owner's gh login when gh holds one, else gh's current one, with the "
            "repo's default merge method and only "
            "at the head the item shows (--match-head-commit; a failed or refused merge, or one GitHub only queued, records nothing); a stalled PR's "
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
        ("merge", "<PR url>", "a chief's merge of a ready PR outside the human's own repos", "wL",
         ("merge <PR url>",), (
            "for a ledger's live chief alone, from its own session: a lead, a teammate, the asker, a session the chief "
            "starts, a command run through any program but a shell and your own terminal, outside the chief, are refused "
            "(exit 3); you merge with `cos decide` or on GitHub",
            "takes a PR `cos queue` lists as ready, not held, for a task of the chief's own ledger; a `watch:ready:` "
            "item or another ledger's PR is yours to merge",
            "never a repo ${XDG_CONFIG_HOME:-~/.config}/cos/merges.json keeps for you: Corgea/* with no file, and a "
            "file it cannot read refuses every merge (README's Who merges); the repo GitHub names counts too, so a "
            "moved repo's old URL does not pass",
            "merges as `cos decide`'s approve does: the repo's default method, only at the head the queue lists "
            "(--match-head-commit), and not once the base changed or moved over the PR's files",
            "checks, review and threads are as `cos serve` last read them, about a minute ago for a busy PR and longer "
            "for a quiet one or with `cos serve` down; only the repo, the PR's state, base and head and its task's hold and "
            "decisions are read right before the merge",
            "a PR GitHub only queued is said to be queued and not merged yet, with no note",
            "then notes `chief merged: <url> @ <sha> (<method>)` on the task, never a decision of yours; exit 1 saying "
            "the merge stands means only that note failed; a refusal merges and writes nothing")),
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
        ("set", "<scope> <key> [<value>]", "set a rule for what wakes carry, which kinds wake nobody, which PRs "
         "are paused and which logins are review bots", "w",
         ("set <scope> <key> [<value>] [--for <duration>]",), (
            "holds from the next pass of the wakes loop, with no restart; `cos rules` lists what is set",
            "<scope>: `'*'` or `'owner/*'` (quoted, or the shell expands it), `owner/repo`, `owner/repo#N` or a PR's "
            "URL; for one PR and one key the narrowest scope's rule holds alone, so a narrower rule replaces a wider one, and "
            "only `pause off` cancels one",
            "`note <text>`: each wake of a PR in scope carries the line `note: <text>`; a changed note sends no wake again",
            "`kinds -review-threads,-pr-comments`: the kinds (conflict, ci-failed, changes-requested, review-threads, "
            "pr-comments, base-moved) that wake nobody and file nothing for the chief; `cos queue`, "
            "`cos board`, `cos watches` and `cos pr` still show them",
            "`bots <login>[,<login>...]`: accounts that count as review bots beside those GitHub types so (README's Bot "
            "rounds): a bot that posts through a user account",
            "`pause on`: cos sends nothing about the PR by itself: no wake, resume, replay, end notice, close, review "
            "re-request, pop-up or item for the chief, but a message already on its way arrives; its reads go on, and "
            "`cos decide`, `cos ack` and `cos watch` work as ever, but a rejection or an `--ask` question whose command "
            "stopped before its send was recorded waits for the pause's end",
            "once a pause ends, the next pass sends what is still due, once each; the session that holds a wake has a "
            "whole ack delay again, from the last pass that ran its timers in the pause: a pause in which none did, one a "
            "few minutes long during a slow pass or one with `cos serve` off, leaves the delay as it was; `pause off` exempts "
            "a narrower scope from a wider pause",
            "with no value it removes the rule; `--for <number>m|h|d` (1 to 99999) ends it by itself; every other word after the key "
            "is the value",
            "once a `kinds` rule ends, a PR that still has the kind open gets its wake at its next read and the one "
            "that confirms it, about 6.5 minutes at most, or up to 10 more while a check that holds "
            "it runs (`cos help wakes`)",
            "any shell or session may run it; a bad argument exits 2, a wakes.db that cannot be written exits 1 with "
            "the cause, and neither writes anything")),
        ("rules", "[<PR url>]", "the rules `cos set` wrote, or those that hold for a PR", "r", ("rules [<PR url>]",), (
            "each rule not expired: its scope, key, value, when it ends, when it was set and by whom (the "
            "conversation, else `shell`)",
            "with a PR's URL, the rule that holds for each key and the scope it came from, so it answers why a session "
            "got no wake for a kind, or none while its PR is paused (a pause holds what cos sends by itself, not "
            "`cos decide`, `cos ack`, `cos watch` or a push; what is still due goes once it ends: `cos help set`)",
            "exits 1 with the cause when wakes.db cannot be read")),
        ("flag", '<ledger|repo> "<issue>"', "file a defect in another repo's chief's inbox and ring that chief", "w",
         ('flag <ledger|repo> "<issue>" [--evidence <path>]... [--key <key>]',), (
            "from any agent on this machine, for a defect it found in another repo's code, cos's own included",
            "the target: a ledger's name under the state root, `cos-<target>`, a directory (the ledger whose chief's "
            "chief.json cwd shares its main checkout) or owner/repo or a GitHub URL (the one whose chief's origin "
            "it is); several or none is refused (exit 2), since a ledger lives on its chief's machine",
            "files `ledger ask - --to driver --as flag --ring` there, an open inbox item naming you (ledger, LEDGER_AS, "
            "conversation, repo, branch, commit) and each evidence path, keyed by `--key`, else flag:<hash of the "
            "ledger and the issue>: the same issue flagged again, by anyone, finds the open item, and sends its ring if still pending",
            "it rings the ledger's live chief at its current Reason address (review_queue.ring_item), never "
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
            "files `ledger request --as handoff --key handoff:<brief stem>` (`handoff#<hash>` for a stem past 112 characters or holding a character no key can) naming the brief, its evidence, you (as "
            "`cos flag` names a sender); a second run finds that request, and sends its ring if still pending",
            "the ring is an inbox item on the request, handoff-ring:<request>, given to the ledger's live chief as "
            "`cos flag` gives its item; with none reached, each `cos watchdog --auto` pass rings again",
            "exits 0 filed or found, 1 when the ledger refuses the write or a second run cannot read its board, 2 refused, 3 when the repo has no ledger on "
            "this machine: then build the change in this session")),
        ("tell", '"<message>"', "send a lead's message to its ledger's inbox and live chief", "wL",
         ('tell "<message>"',), (
            "a lead's every `DONE:`, `FAILED:` and `QUESTION:`, from its own shell: files `ledger ask - "
            "\"$LEDGER_AS: <message>\" --to driver --ring`, open past its task's end; the same words from the same "
            "sender find that item while it is open, and send its ring if still pending",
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
            "a Claude Code PostToolUse and PostToolUseFailure hook on Bash, which writes the push to its branch's row in wakes.db, not a "
            "command to type: the README has the "
            "settings; "
            "`--harness` names the harness whose payload it reads, as the hooks `cos chief` and `cos start` pass do",
            "as a PreToolUse hook it denies `gh pr merge`, a merge API call and production deploys in an agent "
            "session: the human merges (cos queue), or the chief with `cos merge` (README's Who merges)",
            "it denies a pattern kill too (`pkill`, `killall`, a `kill` in a command that runs `pgrep`, `pidof` or "
            "`ps`, a `kill` of pid -1 or 0): every agent session's command line carries cos's terms, so one matches "
            "them all",
            "the branch's PR then wakes this session first (README's Who gets a WAKE); not for a non-GitHub remote "
            "or the default branch",
            "as a SessionEnd hook it takes the session off its PRs and hands a wake it holds on, which the wakes "
            "loop's next pass offers; as a SessionStart resume hook it puts it back and prints a wake it missed, but "
            "not one that waits for a read; both through wakes.db, with no network call, beside the end record below "
            "and a chief's chief.json",
            "SessionEnd records a clean end in .sessions/ended/<conversation> (its reason; a hangup's `other`, from a "
            "closed or killed pane, is not clean), which the next SessionStart removes, so `cos revive` "
            "never resumes it",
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
            "`cos queue` read at the PR head (run it again there once the default branch changed a file of "
            "the PR), with each proof's exit, output tail and wall seconds, at the head and on the base, and `wall_s` "
            "for the whole run (README's Local check)",
            "prints `verify: pass|fail at <sha7> in <n>s: <record>` and each reason, then, when the task's PR head is "
            "that sha, posts the verdict as `cos evidence` does; exits 0 on a pass, 1 on a fail, 2 when it refuses")),
        ("evidence", "<task>",
         "check a lead's evidence file against its PR head",
         "wL", ("evidence <task>",), (
            "run it before you approve: it fails on a stale SHA, a check with no passing `cos verify` record at the "
            "PR head, no red-green proof, too few criteria or no review place, or as `base moved: ...` once the "
            "default branch changed a file of the PR since; the label `base check could not run: <cause>` fails nothing",
            "each criterion is `{criterion, command, tests}` (`tests` optional), a proof `cos verify` runs, or "
            "`{criterion, command, run: false, claimed: {exit, tail}}`, one it cannot run, with the lead's exit and "
            "output; else it fails as `<file> lacks pr, sha, criteria[...], assumptions or open_risks`; on a task `cos "
            "start` did not set `evidence_shape=2` on, the older `{criterion, command, exit_code, output_tail, pass}` "
            "reads as claimed, and one whose pass is false fails as `fails: <criterion> (exit <exit_code>): <command>`",
            "on a pass it prints `ok <task>: <n> criteria at <sha> (<r> run, <g> red-green, <c> on the lead's word)`, "
            "naming only the parts not 0, and after the verify line `ran: <criterion>: <command>` per proof, or "
            "`red-green: <criterion>: exit 0 at the head, exit <code> on the base: <command>`",
            "it prints the labels `cos queue` shows: `1 criterion on the lead's word: <criterion>` or "
            "`<k> criteria on the lead's word: <c1>; <c2>` for each criterion marked `run: false`, or each on a task "
            "with no check; `red-green: none, <reason>` when the brief's reason stands in for a proof; and `red-green: "
            "not required: <task> was started before cos ran proofs` on an older task with a brief and a check and no "
            "red-green proof",
            "on a task with a brief and a check it fails as `red-green: no proof went red on the base and green at the "
            "head; ...` unless one did or a line `red-green: none, <reason>` under the brief's `## Done criteria` "
            "gives the reason; an older task needs neither",
            "with fewer criteria than the task's `done_items`, if set, plus its `requires` skills it fails as "
            "`criteria: <c> in <file>, fewer than the <n> asked: ...`",
            "on a pass it prints the places to review first and what the lead left unproven",
            "with a `check` field it fails unless `cos verify`'s record at the PR head "
            "(<state root>/verify/<head>.json) passed that command and ran the file's criteria, and prints `verify: "
            "<cmd> passed at <sha7> (<record>)` after `ok` (README's Local check)",
            "each entry of the evidence file's optional `consults` list, {teammate, thread, question, outcome}, prints "
            "`consult: <teammate> <thread>: <outcome>`, or `unverified: consult: ... (no answer to <task> on that "
            "thread in this machine's teammate log)` when that teammate's requests.jsonl here has none logged from the "
            "task (`<task> via <sender>` for a teammate hosted here); a malformed list fails",
            "on a task with `needs_review` (`ledger set <task> needs_review=<reason>` adds it later) it fails without "
            "an independent review: a listed consult, answered in that log, of a reviewer (a teammate named reviewer or "
            "reviewer-<x>) of another model family than the task's, at the PR head or at an earlier commit whose diff "
            "on the base has the head's patch id, printed as `independent review: <teammate> <thread> (<model>) at "
            "<sha7>`; git failing on that judgment fails as `independent review: could not judge the answer at <sha7>: "
            "<why>` unless another answer counts (README's Independent review)",
            "without it, no review prints `independent review: not required: no needs_review on the task`",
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
            "lead, unless its push still waits on its branch's doc; a wakes.db that cannot be read prints `<ledger>: PR checks failed: <cause>` and checks none of "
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
            "ledger's live chief once; with none reached, each `cos watchdog --auto` pass rings again",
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
                          harnesses per repo in leads.json and the repos whose
                          PRs you alone merge in merges.json beside it, global
                          teammates in ${XDG_CONFIG_HOME:-~/.config}/cos/teammates
  COS_LEAD_CONFIG         the Claude Code config directory for leads and `cos profile`
                          (default $CLAUDE_CONFIG_DIR, then ~/.claude); `cos start --account` overrides it
  REASON_NETWORK          the reason-network command (default ~/.reason/bin/reason-network)
  REX_SERVER              `cos install-launchd` copies it, with PATH, into the com.0xjgv.cos job
  COS_SOURCE              the git repo `cos update main` clones (https://github.com/0xjgv/cos)
  COS_POLL_S              seconds between the wakes loop's full GitHub reads of a PR nothing changed on (330)
  COS_POLL_HOT_S          the same while a PR has checks running, a merge state GitHub is still computing,
                          a fresh head or a wake to confirm (60)
  COS_SETTLE_MAX_MIN      minutes a wake waits for its confirming read and for checks at most (10)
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
    import textwrap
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
    from . import memory as chief_memory
    from .chief import repo
    given = args[2::2]
    if args[:1] == ["migrate"] and args[1::2] == ["--config"] * len(given):
        return chief_memory.migrate(repo()[0], given or chief_memory.configs())
    if args[:1] == ["sync"] and (args[1:] in ([], ["--if-changed"]) or len(args) == 3 and args[1] == "--remote"
                                 and args[2]):
        root = repo()[0]
        try:
            done = chief_memory.sync(root, args[2] if len(args) == 3 else None, args[1:] == ["--if-changed"])
        except chief_memory.Failed as exc:
            print(f"cos memory sync: {chief_memory.shown(str(exc))}", file=sys.stderr)
            return 1
        if done is None and args[1:] != ["--if-changed"]:
            print(f"cos memory sync: {chief_memory.folder(root)} has no remote: `cos memory sync --remote <url>` "
                  "gives it one", file=sys.stderr)
            return 1
        if done or args[1:] != ["--if-changed"]:
            print(done or "up to date")
        return 0
    print(usage("memory"), file=sys.stderr)
    return 2


def launch_profile(args):
    if args and (len(args) != 2 or args[0] != "--harness" or not args[1]):
        print(usage("profile"), file=sys.stderr)
        return 2
    import json
    import shutil
    from .bin import profiles as profile_config
    try:
        spec = profile_config.resolve(args[1] if args else None, worktree=os.getcwd())
        terms = spec["terms"].replace("PLUGIN", spec["plugin_dir"])
        terms += "".join("\n" + Path(file).read_text() for file in spec["inline"])
        kind = spec["kind"]
        env = os.environ.copy()
        for key in ("LEDGER_AS", "LEDGER_DIR", "REX_AGENTS_RECORD"):
            env.pop(key, None)
        env.update(COS_ROLE="profile", COS_PROFILE="lead")
        _teammate().without_shims(env)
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
    from .bin import profiles as profile_config
    tm = _teammate()
    if args[:1] == ["new"] and len(args) > 1:
        opts, rest = {}, args[2:]
        while rest:
            if rest[0] == "--global" and "--global" not in opts:
                opts["--global"], rest = True, rest[1:]
            elif rest[0] in ("--description", "--harness") and len(rest) > 1 and rest[0] not in opts:
                opts[rest[0]], rest = rest[1], rest[2:]
            else:
                break
        if not rest and ("--description" in opts or args[1] in {p.stem for p in tm.ROLES.glob("*.md")}):
            return tm.new(args[1], opts.get("--description"), opts.get("--harness"), "--global" in opts)
    if args[:1] == ["ask"] and len(args) > 2 and profile_config.NAME.fullmatch(args[1]):
        thread, rest = (args[3], args[4:]) if args[2] == "--thread" and len(args) > 3 else (None, args[2:])
        question = " ".join(rest).strip()
        if question:
            return tm.ask(args[1], question, thread)
    if args == ["host"]:
        return tm.host()
    if args[:1] == ["sync"]:
        opts, rest = {}, args[1:]
        while rest:
            if rest[0] == "--global" and "--global" not in opts:
                opts["--global"], rest = True, rest[1:]
            elif rest[0] == "--remote" and len(rest) > 1 and rest[1] and "--remote" not in opts:
                opts["--remote"], rest = rest[1], rest[2:]
            else:
                break
        if not rest:
            return tm.sync_here(opts.get("--remote"), "--global" in opts)
    if len(args) != 2 or args[0] != "tidy" or not profile_config.NAME.fullmatch(args[1]):
        print(usage("teammate"), file=sys.stderr)
        return 2
    return tm.tidy(args[1])


# What `cos teammates` prints after the teammates this cwd reaches, so the list alone says how to use one.
HOW_TO_ASK = ('ask one: cos teammate ask <name> "<question>" (one self-contained question; an answer takes minutes, '
              "so run it in the background)\n"
              'follow up: cos teammate ask <name> --thread <id> "<question>" (the id its answer printed, within a day)\n'
              'correct it: cos teammate ask <name> --thread <id> "lesson: <what was wrong> -> <what is right>"')


def teammates(args):
    import json
    import re
    tm = _teammate()
    if args[:1] == ["--report"] and (len(args) == 1 or len(args) == 3 and args[1] == "--since"
                                     and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", args[2])):
        found, rc = tm.report(args[2] if args[1:] else "")
        for t in found:
            print(json.dumps(t))
        return rc
    if not set(args) <= {"--json", "--all"} or len(set(args)) != len(args):
        print(usage("teammates"), file=sys.stderr)
        return 2
    found, rc = tm.listing("--all" in args)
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
    import json
    import time
    from .bin import change, keys, prstate
    rule_book = _rules()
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
        docs = wakes.read()
    except wakes.Error as exc:
        docs = {}
        print(f"cos pr: no stored read, so no ack, no-checks wait or bots rule applies: {exc}", file=sys.stderr)
    bots = rule_book.named(docs.get(rule_book.ROW) or {}, url, time.time())
    s = change.read([url], {url: prstate.object_prior(docs.get(("PR", keys.change_key(url))), bots)})[url]
    if s is None:
        print(f"cos pr: gh read of {url} failed", file=sys.stderr)
        return 1
    print(prstate.show(s, task))
    return 0


def _conv():
    from .bin import identities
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
    import re
    from .bin import keys
    if not re.match(r"[A-Za-z]+://", target):
        target = "https://" + target if target.lower().startswith(("github.com/", "www.github.com/")) else ""
    return keys.change_key(target) if keys.is_pr(target) else None


def watch(args):
    url = _pr(args[0]) if args else None
    if len(args) not in (1, 2) or args[1:] not in ([], ["--take"]) or not url:
        print(usage("watch"), file=sys.stderr)
        return 2
    import json
    from .bin import identities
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
    from .bin import keys, prstate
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


def set_rule(args):
    import time
    rule_book = _rules()
    try:
        scope, key, value, seconds = rule_book.parse([*(_pr(a) or a for a in args[:1]), *args[1:]])
    except ValueError as e:
        print(f"cos set: {e}\n{usage('set')}", file=sys.stderr)
        return 2
    wakes = _wakes()
    try:
        with wakes.editing(*rule_book.ROW) as doc:
            now = time.time()
            rule = {"value": value, "expires": wakes.iso(now + seconds) if seconds else None,
                    "by": _conv() or "shell", "at": wakes.iso(now)} if value else None
            was = rule_book.put(doc, scope, key, rule, now)
    except wakes.Error as e:
        print(f"cos set: {e}", file=sys.stderr)
        return 1
    print(f"set {scope} {key}" + (f" until {rule['expires']}" if seconds else "") if rule else
          f"removed {scope} {key}" if was else f"{scope} holds no {key} rule")
    return 0


def show_rules(args):
    url = _pr(args[0]) if args else None
    if len(args) > 1 or args and not url:
        print(usage("rules"), file=sys.stderr)
        return 2
    import time
    rule_book = _rules()
    wakes = _wakes()
    try:
        doc = wakes.read_rules()
    except wakes.Error as e:
        print(f"cos rules: {e}", file=sys.stderr)
        return 1
    print("\n".join(rule_book.listed(doc, url, time.time())))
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
    import re
    head = args == ["main"]
    if len(args) > 1 or (args and not head and not re.fullmatch(r"v?[0-9]+\.[0-9]+\.[0-9]+", args[0])):
        print(usage("update"), file=sys.stderr)
        return 2
    env = dict(os.environ)
    env.pop("COS_VERSION", None)
    if args:
        env["COS_VERSION"] = "main" if head else "v" + args[0].lstrip("v")
    if head:
        sys.path.insert(0, str(PKG / "bin"))
        import asker  # before the install replaces this package's files
        from .bin import profiles as profile_config
        from .chief import alive, asker_line, recorded, shell_word
    code = subprocess.run(["sh", str(PKG / "install.sh")], env=env).returncode
    if code or not head:
        return code
    print("Left to you:")
    for ledger in sorted({p.parent.resolve() for p in profile_config.state_root().glob("*/chief.json")}):
        rec = recorded(ledger)
        chief, its = alive(rec) if rec else [], asker.live(asker.recorded(ledger))
        if chief is None or its is None:
            print(f"cos update: cannot read whether the chief and asker of {shell_word(ledger.name)} run (ps failed)", file=sys.stderr)
        elif chief and not its:
            print(f"  {shell_word(ledger.name)} has a chief and no asker: in a Rex pane on the chief's right, run\n"
                  f"    {asker_line(ledger, rec.get('cwd'), rec.get('config'))}")
    print("  each running session takes the new hooks and prompts once it runs `cos restart-me`")
    return 0


def _output(*command):
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return (done.stdout + done.stderr).strip() if done.returncode == 0 else None


def _cos_job(agent, cos):
    """The launchd job at agent if it runs this cos, else None."""
    import plistlib
    try:
        job = plistlib.loads(agent.read_bytes())
        argv = job.get("ProgramArguments", [])
    except (OSError, plistlib.InvalidFileException, AttributeError):
        return None
    return job if any(a == str(cos) or f"'{cos}'" in a for a in argv if isinstance(a, str)) else None


def _plist(path):
    import plistlib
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
    import plistlib
    import pwd
    user = pwd.getpwuid(os.getuid()).pw_name
    job = plistlib.loads(text.encode())
    job["UserName"] = user
    job.setdefault("EnvironmentVariables", {}).update(HOME=str(home), USER=user, LOGNAME=user)
    return job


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


def _bootout(domain, label, path):
    """Boot label's job, whose file is path, out of domain: whether launchd has it no more, else it prints why it stays."""
    out = subprocess.run(["launchctl", "bootout", f"{domain}/{label}"], capture_output=True)
    if job := out.returncode and _launchd_job(domain, label):
        print(f"cos install-launchd: kept {path}: `launchctl bootout {domain}/{label}` " + (
            f"left it loaded (exit {out.returncode})" if job is True else f"ran, then {job}") + "; run `cos install-launchd` again", file=sys.stderr)
    return not job


# shortcut: delete once no machine runs restate-server
def _unimported_restate(domain):
    """Why domain's restate-server job stays, else None: launchctl did not say whether it is loaded, or it is and
    wakes.db holds no ("Cutover", "restate") row, so retiring it now would leave its state uncarried (`cos update`
    to a release runs no cutover)."""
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


def _current(shown):
    """Whether the cos serve launchctl printed as shown runs this build; a build of uncommitted changes never counts."""
    import re
    from . import serve as serve_loop
    from .bin import profiles as profile_config
    pid = re.search(r"^\s*pid = (\d+)$", shown, re.M)
    try:
        return bool(pid) and (profile_config.state_root() / "serve.lock").read_text() == serve_loop.build(pid[1]) \
            and not __commit__.endswith("-dirty")
    except (OSError, ValueError):
        return False


def install_launchd(args):
    if args not in ([], ["--refresh"]):
        print(usage("install-launchd"), file=sys.stderr)
        return 2
    import fcntl
    import platform
    import plistlib
    import re
    import shlex
    import signal
    from .bin import profiles as profile_config
    refresh = bool(args)
    failed = False
    if platform.system() != "Darwin":
        if refresh:
            return 0
        print("cos install-launchd: launchd is macOS only", file=sys.stderr)
        return 1
    home = Path.home()
    cos = Path(sys.argv[0]).absolute()
    agents = home / "Library/LaunchAgents"
    daemons = any(_cos_job(path, cos) for path in LAUNCH_DAEMONS.glob("*.plist"))
    if refresh and not daemons and not any(_cos_job(path, cos) for path in agents.glob("*.plist")):
        return 0
    (home / ".local/state/cos").mkdir(parents=True, exist_ok=True)
    fcntl.flock(_turn := open(home / ".local/state/cos/install-launchd.lock", "a"), fcntl.LOCK_EX)  # until this returns
    # With no screen login (the mini: FileVault on, no auto-login) there is no gui domain and no LaunchAgent loads:
    # the jobs are LaunchDaemons that run as this user, which only an admin installs. A machine whose daemons run
    # this cos keeps them when someone logs in at its screen.
    gui = not daemons and \
        subprocess.run(["launchctl", "print", f"gui/{os.getuid()}"], capture_output=True).returncode == 0
    domain, folder = (f"gui/{os.getuid()}", agents) if gui else ("system", LAUNCH_DAEMONS)
    labels = {label for label, _ in JOBS}
    # By lower-case name where that is the same file, or a job file in another case reads as a retired one.
    mine = {low.stem if (low := path.with_name(path.name.lower())).exists() and low.samefile(path) else path.stem: job
            for path in sorted(folder.glob("*.plist")) if (job := _cos_job(path, cos))}
    # launchd's own PATH finds neither rex nor rex-agents, ledger, gh or reason-network where this shell does, and no
    # job reads ~/.zshenv.
    env = {key: os.environ.get(key, "") for key in ("PATH", "REX_SERVER", "SSH_AUTH_SOCK")}
    # --refresh keeps the installed job's values, its lack of an ssh agent too: this shell's may be its pane's own. A
    # plain install takes this shell's, but not its blanks, which would stage a daemon that drops the agent it has.
    for label in (*RETIRED_LABELS, COS_LABEL):
        saved = (mine.get(label) or {}).get("EnvironmentVariables", {})
        env.update((key, value) for key, value in saved.items() if refresh or not env.get(key))
    if refresh and COS_LABEL in mine:
        env["SSH_AUTH_SOCK"] = mine[COS_LABEL].get("EnvironmentVariables", {}).get("SSH_AUTH_SOCK", "")
    # A retired job goes when it runs this cos, as any other; restate-server's, which runs no cos, by its label.
    retired = sorted(set(mine) - labels | ({RESTATE_LABEL} if (folder / f"{RESTATE_LABEL}.plist").exists() else set()))
    kept = RESTATE_LABEL in retired and _unimported_restate(domain)
    if kept:
        retired.remove(RESTATE_LABEL)
        kept = f"kept {domain}/{RESTATE_LABEL}: {kept}"
    gone = []
    if gui:
        for label in retired:
            agent = folder / f"{label}.plist"
            if _bootout(domain, (mine.get(label) or {}).get("Label") or label, agent):
                gone.append(agent)
            else:
                failed = True
    values = {"__HOME__": str(home), "__COS__": str(cos), "__PATH__": env["PATH"], "__REX_SERVER__": env["REX_SERVER"]}
    boot = profile_config.state_root() / "boot"
    admin = []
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
            elif not refresh or _current(shown):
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
            if not refresh or _current(shown):
                print(f"Unchanged {job} ({what})")
            elif subprocess.run(["launchctl", "kickstart", "-k", f"{domain}/{label}"]).returncode:
                print(f"cos install-launchd: launchctl kickstart -k {domain}/{label} failed", file=sys.stderr)
                failed = True
            else:
                print(f"Restarted {job} ({what})")
            continue
        # The file lands whole, once its job is out: a run cut here leaves no job, which the next one loads.
        job.parent.mkdir(parents=True, exist_ok=True)
        new = job if job.is_symlink() else job.with_name(f".{label}.new")  # a link you made is written through
        new.write_text(text)
        if not _bootout(domain, label, job):
            if new != job:
                new.unlink()
            failed = True
            continue
        if new != job:
            os.replace(new, job)
        if subprocess.run(["launchctl", "bootstrap", domain, str(job)]).returncode:
            print(f"cos install-launchd: launchctl bootstrap {domain} {job} failed", file=sys.stderr)
            failed = True
            continue
        print(f"Loaded {job} ({what})")
    if kept:
        print(f"cos install-launchd: {kept}", file=sys.stderr)
        failed = True
    for agent in gone:  # last, so a run cut before the new job is in leaves a file --refresh still finds
        agent.unlink()
        print(f"Removed {agent}: cos no longer ships it")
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


def _launch_chief(args):
    from .chief import launch
    return launch(args)


def _directory(args):
    from .directory import main as directory_main
    return directory_main(args)


def _serve(args):
    from . import serve as serve_loop
    return serve_loop.main(args)


def _ledger(args):
    from .ledger.cli import main as ledger_main
    return ledger_main(args)


HANDLERS = {"chief": _launch_chief, "memory": memory, "directory": _directory, "pr": pr,
            "watch": watch, "unwatch": unwatch, "ack": ack, "set": set_rule, "rules": show_rules, "prompt": prompt, "profile": launch_profile,
            "teammate": teammate, "teammates": teammates,
            "install-launchd": install_launchd, "serve": _serve, "ledger": _ledger,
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
    if command in ("queue", "decide", "merge"):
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
