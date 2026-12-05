#!/usr/bin/env python3
import time

# SessionEnd's and Stop's budgets count from here, before the imports: on a loaded machine
# the hook took 0.5-1 s to send its first request.
STARTED = time.monotonic()

import fcntl
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

try:
    import ingress
    from identities import HARNESSES, conversation, owner_hash
    from prstate import now_iso
except ImportError:
    from . import ingress
    from .identities import HARNESSES, conversation, owner_hash
    from .prstate import now_iso

FRESH_S = 600
END_S = 0.8
# Stop's budget from the hook's start, under Codex's 10 s hook cap; a wake whose reply came too late is named again at
# the next stop.
STOP_S = 5
PROMPT_S = 3
# Prompts no human typed, told apart by their text since no payload field does: Claude Code's background-task and
# Reason wakes, compaction and clearing, and the lines cos types into a chief itself (the doorbell's, a resumed agy
# chief's first), which all start "cos: ".
MACHINE = ("<task-notification>", "<reason-message", "<command-name>/compact", "<command-name>/clear", "cos: ")
CONTROL = ("/compact", "/clear")
REPO = re.compile(r"[\w-][\w.-]*/[\w.-]+")
GITHUB = re.compile(r"(?:^|[@/.])github\.com[^:/]*(?::\d+)?[:/]([^/:]+)/([^/:]+?)(?:\.git)?/*$")
GIT_VALUE = ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--attr-source",
             "--shallow-file")
PUSH_VALUE = ("-o", "--push-option", "--repo", "--receive-pack", "--exec")
CONTINUED = re.compile(r"(?<!\\)((?:\\\\)*)\\\n")
# Shell commands only the human runs, which the PreToolUse hook denies on every harness: one that only asks is held
# in a Claude Code pane, but Codex runs the command (it does not support ask) and so does agy under
# --dangerously-skip-permissions.
# A command's start, past any blanks: the line's, after ;, &, |, (, a backtick or {, or after a keyword that runs the
# next word (then, do, else, exec, env, time, sudo).
STARTS = r"(?:^|[;&|(`{]|\b(?:then|do|else|exec|env|time|sudo)\b)\s*"
PYTHON = r"python(?:3(?:\.\d+)?)?"
# A script in run position: run directly, or by python or `uv run`, each with its flags (uv's may take a value).
RUNNER = rf"(?:(?:{PYTHON}|uv\s+run(?:\s+-\S+(?:\s+(?!-)\S+)?)*)(?:\s+-\S+)*\s+(?:{PYTHON}\s+(?:-\S+\s+)*)?)?"
# A merge anywhere in the command, a quoted `bash -c` or an `if` included: this hook is the only merge gate, so text
# that only names one (a commit message, a grep) is refused too, the safe side.
# gh's flags may come before pr merge (gh -R o/r pr merge); the scan stops at 300 characters, so a long command costs
# linear time, not quadratic.
HUMAN_GATED = (re.compile(r"\bgh\b[^;&|\n]{0,300}?\bpr\s+merge\b"),
               re.compile(r"\bgh\s+api\b(?=.*(?:-X|--method)[\s=]*PUT\b).*\bpulls/\d+/merge\b", re.IGNORECASE),
               re.compile(r"\bgh\s+api\b.*\bmergePullRequest\b"),
               re.compile(STARTS + RUNNER + r"(?:\S*/)?(?:deploy_\w+|update_os|update_ssm|patch_reboot|asg_release)\.py\b",
                          re.M),
               re.compile(STARTS + r"(?:(?:ba|z)?sh\s+)?(?:\S*/)?all_wave_deployments\.sh\b", re.M))
GATED_REASON = "the human merges: cos queue"
# A decide the asker's own model runs, whose tool shells run under the asker: ledger decide --dialog refuses it too
# (no call is answering then), and this says why at once. Named anywhere in the command, as a merge is.
DECIDES = re.compile(r"\b(?:ledger|cos)\s+decide\b")
DECIDES_REASON = "the asker never records a decision: its hook records the human's answers"
# A pattern kill, which the guard denies too: pkill, killall, a kill in a command that runs a pid lookup (pgrep,
# pidof, ps), or a kill of pid -1 (every process the user owns) or 0 (the caller's group).
KILL_REASON = ("a pattern kill reaches every agent session, whose command line carries cos's terms: stop your own "
               "command with your harness's stop for it, or kill -- -<pgid> of the group it started; run a pid "
               "lookup and a kill as separate commands")
# Words that run the words after them, each with its options that take a value (timeout's duration follows them),
# and the shell keywords a command can follow.
RUNS_NEXT = {"env": ("-u", "-C", "-P", "--unset", "--chdir"),
             "sudo": ("-u", "-g", "-p", "-C", "-D", "-h", "-r", "-R", "-t", "-T", "-U", "--user", "--group", "--prompt",
                      "--close-from", "--chdir", "--host", "--role", "--chroot", "--type", "--command-timeout",
                      "--other-user"),
             "doas": ("-a", "-C", "-u"), "exec": ("-a",), "nohup": (), "time": (), "command": (),
             "timeout": ("-s", "-k", "--signal", "--kill-after"), "nice": ("-n", "--adjustment"), "setsid": (),
             "stdbuf": ("-i", "-o", "-e", "--input", "--output", "--error"), "caffeinate": ("-t", "-w"),
             "xargs": ("-a", "-d", "-E", "-I", "-J", "-L", "-n", "-P", "-s", "-R", "-S", "--arg-file", "--delimiter",
                       "--eof", "--replace", "--max-lines", "--max-args", "--max-procs", "--max-chars",
                       "--process-slot-var"),
             **dict.fromkeys(("!", "{", "if", "then", "elif", "else", "do", "while", "until"), ())}
SHELLS = ("sh", "bash", "zsh", "dash")
# A redirection operator, whose next word is its target: > >> < << <<< >& &> >|.
REDIRECT = re.compile(r"&?[<>]+[&|]?")
# Programs that look up pids, and one in a kill's quoted or backticked command substitution: kill "$(pgrep -f x)".
FINDERS = {"pgrep", "pidof", "ps"}
FED = re.compile(r"(?:\$\(|`)\s*(?:\S*/)?(?:%s)\b" % "|".join(sorted(FINDERS)))
# A line that does not lex alone is read with these as blanks: bash's $'it\'s', or a quote another line closes.
QUOTING = re.compile(r"[\"'\\]")
HEREDOC = re.compile(r"(?<!<)<<(-?)(?!<)\s*\\?(?:'([^']+)'|\"([^\"]+)\"|([\w.-]+))")
# A question the asker puts to the human for cos queue's item <id> (review_queue.questions) ends with this tag. The
# line's last "[cos " starts it, as the text before it may hold one; its id holds any other character, brackets and
# spaces too, since LEDGER_DIR may name any folder.
TAG = re.compile(r"\[cos ((?:(?!\[cos ).)+)\]\s*$")
ELSEWHERE = ("the ledger's asker (cos asker) puts cos's decisions to the human; do not ask them: "
             "ledger ask --to human files a new one")
FILLED = "a cos decision is the human's to answer: ask it again without answers"
EDITED = "a cos decision goes to the human exactly as cos asker --wait gave it: ask it again with those questions"
UNTAGGED = "the asker asks only the questions cos asker --wait prints, exactly as printed"
UNOWNED = "this session is not the ledger's recorded asker (<ledger>/asker.json); nothing recorded"
# A chief's PreCompact hook prints this, which Claude Code takes as instructions for the compaction summary.
COMPACT = """This is a cos chief's conversation. Write the summary as pointers; the chief rereads everything else.
Keep: each open ask for the human; the action in flight, with its ids; every task, request (req-<n>), PR (number or \
URL), branch and SHA it names, each with a few words on its state; each correction the human gave in this \
conversation, in their words.
Drop: brief text, the chief's terms and standing rules, memory notes, board and inbox listings, file contents, and \
the output of any command the chief can run again (cos board, ledger inbox, cos pr, git, gh).
End with one line: after this summary, run `cos board --delta` (it prints the full board) and `ledger inbox` before \
you act."""


def state_root():
    """LEDGER_DIR's parent as named, never a link's target's (human.merge_repos reads the same machine.json), else
    COS_STATE, else <XDG_STATE_HOME or ~/.local/state>/cos."""
    if os.environ.get("LEDGER_DIR"):
        return os.path.dirname(os.path.abspath(os.environ["LEDGER_DIR"]))
    return os.environ.get("COS_STATE") or str(Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "cos")


def end_mark(conv):
    """The file a clean SessionEnd of conv leaves, holding its reason, and its next SessionStart removes: cos revive
    --auto never resumes a session that exited cleanly. A hangup (a closed or killed pane) ends with reason other,
    which is not clean."""
    return Path(state_root()) / ".sessions" / "ended" / quote(conv, safe=":")


def git(here, *args):
    try:
        done = subprocess.run(["git", "-C", here, *args], capture_output=True, text=True, timeout=10,
                              stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def git_push(words, here):
    i = 0
    while i < len(words) and re.match(r"[A-Za-z_]\w*=", words[i]):
        i += 1
    if i == len(words) or os.path.basename(words[i]) != "git":
        return None
    i += 1
    while i < len(words) and words[i].startswith("-"):
        if words[i] in GIT_VALUE:
            if words[i] == "-C" and i + 1 < len(words):
                here = os.path.join(here, os.path.expanduser(words[i + 1]))
            i += 1
        i += 1
    if words[i:i + 1] != ["push"]:
        return None
    args, value = [], False
    for w in words[i + 1:]:
        if value:
            value = False
        elif w in ("-d", "--delete"):
            return None
        elif w in PUSH_VALUE:
            value = True
        elif not w.startswith("-"):
            args.append(w)
    return here, (args[0] if args else None), args[1:]


class BashLex(shlex.shlex):
    """shlex whose comment starts where bash's does, at a word's start: a#b and $# are words."""
    # read_token() looks in commenters at each character; in a word (its state "a") bash starts no comment.
    commenters = property(lambda self: "" if self.state == "a" else "#", lambda self, value: None)


def tokens(text, lexer=shlex.shlex):
    lex = lexer(text, posix=True, punctuation_chars=";&|()<>\n")
    lex.whitespace, lex.whitespace_split = " \t\r", True
    try:
        return list(lex)
    except ValueError:
        return []


def simple(lexed):
    """Each simple command in lexed (tokens()), as its words: they split at ; & | ( ) and newlines, and a
    redirection (> f, 2>&1, a heredoc's << word) is left out, its target included, while the command goes on."""
    words, target = [], False
    for token in [*lexed, ";"]:
        if not re.fullmatch(r"[;&|()<>\n]+", token):
            if not target:
                words.append(token)
            target = False
            continue
        if REDIRECT.fullmatch(token):  # not <( or >(, whose next word runs
            if words and words[-1].isdigit() and token[0] in "<>":
                words.pop()  # the fd of 2>&1
            target = True
            continue
        target = False
        yield words
        words = []


def scan(lexed, here, found, cd=True):
    for words in simple(lexed):
        if cd and words[:1] == ["cd"] and len(words) > 1:
            here = os.path.join(here, os.path.expanduser(words[1]))
        push = git_push(words, here)
        if push and push not in found:
            found.append(push)
    return here


def bodies(lines):
    """The indexes of lines inside a heredoc, terminator included: a `cd` or `pkill` there is text, not a command.
    A `<< word` whose terminator never comes is not a heredoc (echo "a <<b"), so its lines stay.
    shortcut: a quoted `<< word` whose terminator does come reads as one, which hides the lines between."""
    inside, i = set(), 0
    while i < len(lines):
        line, i = lines[i], i + 1
        for m in HEREDOC.finditer(line):
            if line[:m.start()].count("$((") > line[:m.start()].count("))"):
                continue
            tabs, end = m[1] == "-", m[2] or m[3] or m[4]
            close = next((k for k in range(i, len(lines)) if (lines[k].lstrip("\t") if tabs else lines[k]) == end),
                         None)
            if close is not None:  # a line's heredocs take their bodies in turn
                inside.update(range(i, close + 1))
                i = close + 1
    return inside


def pushes(command, cwd):
    """The command lexes whole, so a quote may span lines, and each line lexes alone, so a heredoc body or a comment
    that breaks the whole costs only its own line; proven() drops a push such text names that did not happen."""
    text, found = CONTINUED.sub(r"\1", command), []
    scan(tokens(text), cwd, found)
    here, lines = cwd, text.split("\n")
    inside = bodies(lines)
    for i, line in enumerate(lines):
        here = scan(tokens(line), here, found, cd=i not in inside)
    return found


def github_repo(here, remote):
    m = GITHUB.search(git(here, "remote", "get-url", "--push", remote) or "")
    repo = f"{m[1]}/{m[2]}".lower() if m else ""
    return repo if REPO.fullmatch(repo) else ""


def defaults(here, remote):
    head = git(here, "symbolic-ref", "-q", f"refs/remotes/{remote}/HEAD") or ""
    return [head[len(f"refs/remotes/{remote}/"):]] if head else ["main", "master"]


def proven(here, remote, refspecs):
    head = git(here, "symbolic-ref", "--short", "-q", "HEAD")
    if remote is None:
        remote = head and git(here, "for-each-ref", "--format=%(push:remotename)", f"refs/heads/{head}")
    repo = remote and github_repo(here, remote)
    if not repo:
        return []
    default = defaults(here, remote)
    found = []
    for spec in refspecs or ["HEAD"]:
        src, _, dst = spec.lstrip("+").partition(":")
        dst = head if (dst or src) == "HEAD" else dst or src
        if dst and dst.startswith("refs/heads/"):
            dst = dst[len("refs/heads/"):]
        if not src or not dst or dst.startswith("refs/") or dst in default:
            continue
        tracking = f"refs/remotes/{remote}/{dst}"
        entry = git(here, "reflog", "show", "-n1", "--date=unix", "--format=%gd%x00%gs", tracking) or ""
        at = re.search(r"@\{(\d+)\}\x00update by push$", entry)
        shas = (at and time.time() - int(at[1]) < FRESH_S
                and (git(here, "rev-parse", tracking, f"{src}^{{commit}}") or "").split())
        if shas and len(shas) == 2 and shas[0] == shas[1]:
            found.append((repo, dst, shas[0], int(at[1])))
    return found


def first(root, repo, branch, sha, pushed):
    seen = Path(root) / ".sessions" / "pushes"
    seen.mkdir(parents=True, exist_ok=True)
    for old in seen.iterdir():
        try:
            if old.stat().st_mtime < time.time() - FRESH_S:
                old.unlink()
        except OSError:
            pass
    try:
        (seen / hashlib.sha256(f"{repo}\n{branch}\n{sha}\n{pushed}".encode()).hexdigest()[:16]).open("x").close()
    except FileExistsError:
        return False
    return True


def log(line):
    path = Path(state_root()) / ".sessions" / "hook.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        f.write(f"{now_iso()} {line}\n")


def person():
    """This machine's Reason person: machine.json's, else reason-network who's, else ""."""
    try:
        found = json.loads((Path(state_root()) / "machine.json").read_text()).get("person")
    except (OSError, ValueError, AttributeError):
        found = None
    if not (isinstance(found, str) and found):
        reason = os.environ.get("REASON_NETWORK") or str(Path.home() / ".reason/bin/reason-network")
        try:
            found = json.loads(subprocess.run([reason, "who", "--json"], capture_output=True, text=True, timeout=10,
                                               stdin=subprocess.DEVNULL).stdout).get("person")
        except (OSError, subprocess.TimeoutExpired, ValueError, AttributeError):
            found = None
    return found if isinstance(found, str) else ""


def where(cwd):
    """This session's machine (its Reason person), its Rex pane (REX_BLOCK) and its real cwd, for its PR entries: the
    orchestrator delivers each wake through that machine's cos-actions."""
    return {"person": person(), "pane": os.environ.get("REX_BLOCK") or "", "cwd": os.path.realpath(cwd)}


def subscribed(conv, statuses, timeout):
    found = []
    for row in ingress.query("SELECT service_key, value_utf8 FROM state WHERE service_name = 'PR' AND key = 'subscribers' "
                             f"AND strpos(value_utf8, {ingress.lit(json.dumps(conv))}) > 0", timeout=timeout):
        try:
            subs = json.loads(row["value_utf8"])
        except (KeyError, TypeError, ValueError):
            continue
        if any(s["conv"] == conv and s["status"] in statuses for s in ingress.subscribers({"subscribers": subs})):
            found.append(row["service_key"])
    return found


def ended(conv):
    stop = STARTED + END_S
    left = lambda: max(stop - time.monotonic(), 0.01)
    for key in subscribed(conv, ("active",), left()):
        ingress.send("PR", key, "session", {"conv": conv, "live": False}, timeout=left())


def antigravity(hook):
    """An Antigravity hook payload (camelCase, the conversation in conversationId) in the shape main reads.
    Its Stop fires on every loop end: one the human canceled or a hook already continued is not a stop to gate.
    agy 1.5.21 sends the stop after a continued one with continuationActive false; its executionNum, the stops a
    hook continued this turn (0 again at the next turn), says so. Its cwd is where its commands run: its first
    workspace folder in path order."""
    call = hook.get("toolCall") if isinstance(hook.get("toolCall"), dict) else {}
    args = call.get("args") if isinstance(call.get("args"), dict) else {}
    continued = hook.get("executionNum")
    continued = isinstance(continued, int) and not isinstance(continued, bool) and continued > 0
    event = hook.get("hookEventName")
    # agy has no UserPromptSubmit: a turn's first model call, invocation 0, carries the human's input.
    if event == "PreInvocation" and hook.get("invocationNum") == 0:
        event = "UserPromptSubmit"
    return {"hook_event_name": event, "session_id": hook.get("conversationId"),
            "cwd": hook.get("cwd"), "tool_name": call.get("name"), "tool_input": {"command": args.get("CommandLine")},
            "stop_hook_active": bool(hook.get("continuationActive")) or continued
            or hook.get("terminationReason") not in (None, "NO_TOOL_CALL"),
            "prompt": hook.get("lastUserInput"), "turn_id": hook.get("initialNumSteps")}


def program(words):
    """words from the program they run on: past variable assignments and each word that runs the next (RUNS_NEXT),
    with its options; none for `command -v`, which runs nothing, and env itself for `env -S`, which runs a script."""
    while words:
        name = os.path.basename(words[0])
        if re.match(r"[A-Za-z_]\w*=", words[0]):
            words = words[1:]
            continue
        if name not in RUNS_NEXT:
            return words
        words = words[1:]
        while words and words[0].startswith("-"):
            if name == "command" and re.fullmatch(r"-\w*[vV]\w*", words[0]):
                return []
            if name == "env" and re.match(r"-S|--split-string", words[0]):
                return [name, *words]
            words = words[2 if words[0] in RUNS_NEXT[name] else 1:]
        if name == "timeout":
            words = words[1:]
    return words


def script(words):
    """The script a command's words run, else None: a shell's first word past its options when they hold -c (one
    holding o takes the next word: bash -o pipefail -c), eval's words, or env -S's string and the words after it."""
    name = os.path.basename(words[0])
    if name == "eval":
        return " ".join(words[1:])
    if name == "env":
        return " ".join([re.sub(r"^(?:-S|--split-string=?)", "", words[1]), *words[2:]])
    if name not in SHELLS:
        return None
    i, runs = 1, False
    while i < len(words) and words[i].startswith(("-", "+")):
        runs = runs or bool(re.fullmatch(r"-\w*c\w*", words[i]))
        i += 2 if re.fullmatch(r"[-+]\w*[oO]\w*", words[i]) else 1
    return words[i] if runs and i < len(words) else None


def everyone(args):
    """Whether kill's args signal pid -1 (every process the user owns) or 0 (the caller's group): kill -9 -1."""
    if args[:1] in (["-s"], ["-n"]):
        args = args[2:]
    elif len(args) > 1 and args[0].startswith("-") and args[0] != "--":
        args = args[1:]  # the signal: kill -9 or -TERM
    return bool({"-1", "0"} & set(args[1:] if args[:1] == ["--"] else args))


def commands(text):
    """Each command text runs, as its words from its program on: a quote spanning lines stays one word, a heredoc's
    body is text and left out, and a command's script (script()) is read the same way. Text that does not lex whole
    is read a line at a time, and a line that does not lex alone with its quoting as blanks (QUOTING)."""
    lines = CONTINUED.sub(r"\1", text).split("\n")
    inside = bodies(lines)
    kept = [line for i, line in enumerate(lines) if i not in inside]
    # Two newlines between lines: a comment's skip takes one, and the other still ends the command.
    lexed = tokens("\n\n".join(kept), BashLex) or [
        token for line in kept
        for token in [*(tokens(line, BashLex) or tokens(QUOTING.sub(" ", line), BashLex)), "\n"]]
    for words in map(program, simple(lexed)):
        if not words:
            continue
        yield words
        run = script(words)
        if run:
            yield from commands(run)


def gated(command):
    """The PreToolUse guard's reason to deny command, else None."""
    if not isinstance(command, str):
        return None
    if any(p.search(command) for p in HUMAN_GATED):
        return GATED_REASON
    if "kill" not in command:  # pkill, killall and kill all hold it: most commands skip the lex
        return None
    found = list(commands(command))
    names = {os.path.basename(words[0]) for words in found}
    kills = [words[1:] for words in found if os.path.basename(words[0]) == "kill"]
    fed = names & FINDERS or any(FED.search(w) for args in kills for w in args)
    if names & {"pkill", "killall"} or kills and (fed or any(map(everyone, kills))):
        return KILL_REASON
    return None


def ancestors():
    """This process's ancestors' pids, by ps."""
    found, pid = set(), os.getppid()
    while pid > 1 and pid not in found and len(found) < 64:
        found.add(pid)
        try:
            pid = int(subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)], capture_output=True, text=True,
                                     timeout=5).stdout.strip() or 0)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            break
    return found


def record_chief(kind, native):
    """A chief's SessionStart names its conversation in <ledger>/chief.json, when this hook runs in the chief's own
    session (chiefs_own): the first one for a harness that takes no conversation id at launch (Codex, agy), and a
    claude /clear or /resume's new one, so the record names the conversation `cos chief` resumes after a crash."""
    ledger = os.environ.get("LEDGER_DIR")
    if os.environ.get("COS_ROLE") != "chief" or not ledger:
        return
    path = Path(ledger) / "chief.json"
    with open(path.with_name("chief.json.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            rec = json.loads(path.read_text())
            pids = {p.get("pid") for p in rec["procs"]}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return
        if rec.get("harness", "claude") != HARNESSES[kind]["cli"] or rec.get("conv") == native \
                or not chiefs_own(pids):
            return
        tmp = path.with_name("chief.json.tmp")
        tmp.write_text(json.dumps(dict(rec, conv=native, previous=rec.get("conv") or rec.get("previous"))))
        tmp.replace(path)


def chiefs_own(pids):
    """Whether this hook runs in the session of the chief or asker that runs as one of pids: a session it starts from
    its shell (`claude -p`, `claude --resume`) runs its hooks under its process too, but under its own agent process
    first. A process of pids not named as an agent (an npm install's node) may wrap its harness's own process, so for
    it any agent between counts as its own."""
    import human
    try:
        rows = human.table()
    except (OSError, subprocess.TimeoutExpired):
        return False
    chain, _ = human.lineage(rows or {}, os.getpid())
    between = False
    for p in chain[1:]:
        if p in pids:
            return not (between and rows[p][2] in human.AGENTS)
        between = between or rows[p][2] in human.AGENTS
    return False


def stopped(conv, decision="block"):
    """Owner.stop names each wake the session leaves unanswered and its stops.jsonl rows do not: one row each, written
    once its reason is out, and with that reason the stop is refused. A hook that gave up waiting writes no row, so the
    next stop names the wake again; the session's lock makes a second hook on the same stop wait for the first one's
    rows, within its own budget."""
    left = lambda: STARTED + STOP_S - time.monotonic()
    path = Path(state_root()) / ".sessions" / "stops.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_name(f"stops-{owner_hash(conv)}.lock"), "a") as lock:
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                wait = left()
                if wait <= 0:
                    raise ingress.Error("another Stop hook of this session held its lock past the budget")
                time.sleep(min(0.05, wait))
        seen = named(path, conv)
        if left() <= 0:
            raise ingress.Error("the hook's budget ran out before Owner.stop")
        got = ingress.call("Owner", conv, "stop", {"seen": seen}, timeout=left())
        owed = got.get("owed") if isinstance(got, dict) else None
        if not isinstance(owed, list):
            raise ingress.Error(f"Owner.stop answered {str(got)[:300]}")
        reason = got["reason"] if isinstance(got.get("reason"), str) else None
        if reason:
            print(json.dumps({"decision": decision, "reason": reason}), flush=True)
        if owed:
            torn = False
            try:  # a row a killed hook cut short would swallow the next one
                with open(path, "rb") as f:
                    f.seek(-1, os.SEEK_END)
                    torn = f.read(1) != b"\n"
            except OSError:  # no file, or an empty one
                pass
            with open(path, "a") as f:
                f.write(("\n" if torn else "") + "".join(json.dumps(
                    {"v": 1, "at": now_iso(), "conv": conv, "pr": o["pr"], "key": o["key"], "flags": o["flags"],
                     "blocked": bool(reason)}) + "\n" for o in owed))


def named(path, conv):
    """The wakes ({pr, key}) stops.jsonl records as named to the session conv."""
    try:
        lines = path.read_bytes().decode(errors="replace").splitlines()
    except FileNotFoundError:
        return []
    seen = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        wake = {"pr": row.get("pr"), "key": row.get("key")} if isinstance(row, dict) and row.get("conv") == conv else {}
        if all(isinstance(v, str) for v in wake.values()) and wake and wake not in seen:
            seen.append(wake)
    return seen


def typed(prompt):
    text = prompt.strip() if isinstance(prompt, str) else ""
    return bool(text) and not text.startswith(MACHINE) and text.split()[0] not in CONTROL


def requested(kind, conv, hook):
    """A chief's human prompt, filed in its ledger as a request keyed by its turn, so a second run of this hook for
    the turn files nothing. Only Claude Code is known to read a prompt hook's output: its chief's note naming the id
    is returned."""
    if os.environ.get("COS_ROLE") != "chief" or not os.environ.get("LEDGER_DIR") or not typed(hook.get("prompt")):
        return
    turn = hook.get("prompt_id") or hook.get("turn_id")
    key = ["--key", f"{conv}:{turn}"] if conversation(conv) and turn not in (None, "") else []
    try:
        # On stdin: a pasted log can pass the argv limit (Linux's 128 KiB per argument).
        done = subprocess.run(["ledger", "request", "--json", *key, "--", "-"], input=hook["prompt"],
                              capture_output=True, text=True,
                              timeout=max(STARTED + PROMPT_S - time.monotonic(), 0.01))
    except subprocess.TimeoutExpired:
        log(f"{conv} UserPromptSubmit: ledger request timed out")
        return
    except OSError as e:
        log(f"{conv} UserPromptSubmit: ledger request: {e}")
        return
    if done.returncode != 0:
        log(f"{conv} UserPromptSubmit: ledger request: {done.stderr.strip()[:300]}")
        return
    try:
        got = json.loads(done.stdout)
        task = got["task"]
    except (ValueError, KeyError, TypeError) as e:
        # The error, not the reply: a reply holds the prompt.
        log(f"{conv} UserPromptSubmit: ledger request: bad reply: {type(e).__name__}: {e}")
        return
    if kind == "claude-code" and not got.get("existing"):
        return f"cos: filed {task}; ledger set <task> request={task} links the work it starts."


def asker(kind, conv):
    """The ledger of the Claude Code asker (cos asker) this hook runs in, else None: only its questions to the human
    carry cos's decisions."""
    ledger = os.environ.get("LEDGER_DIR")
    ok = kind == "claude-code" and os.environ.get("COS_ROLE") == "asker" and ledger and conversation(conv)
    return ledger if ok else None


def asks_path(ledger, conv):
    return Path(ledger) / "asks" / f"{quote(conv.split(':', 1)[1], safe='')}.json"


@contextmanager
def asks(ledger, conv):
    """The asker conversation's question state, <ledger>/asks/<session id>.json, written whole after the caller
    changes it: asked, the questions put to the human this session that still wait, each from the moment its
    PreToolUse let it through, answered or not, since a dismissed dialog may end with no PostToolUse, until an answer
    to it fails to record: cos asker --wait skips them; cleared, the tool_use_id of each tagged AskUserQuestion its
    PreToolUse let through and its PostToolUse has not finished recording; answering, each cleared call whose
    PostToolUse records it now, while the model can run no tool, so until the next PreToolUse at most; ids, the queue
    ids each cleared call asks (ledger decide --dialog reads all three, and records only a call both cleared and
    answering)."""
    path = asks_path(ledger, conv)
    path.parent.mkdir(exist_ok=True)
    # Locked: where the user's own Claude Code settings run cos's hook too, the two runs of one event overlap.
    with open(path.with_name(f"{path.name}.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            state = json.loads(path.read_text())
        except (OSError, ValueError):
            state = None
        if not (isinstance(state, dict) and isinstance(state.get("cleared"), list)):
            state = {"cleared": []}
        for key, empty in (("asked", []), ("answering", []), ("ids", {})):
            state.setdefault(key, empty)
        yield state
        tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(state))
        tmp.replace(path)


def tags(given):
    """[(question, queue id)] for each question of an AskUserQuestion input tagged [cos <id>]."""
    found = given.get("questions") if isinstance(given, dict) else None
    return [(q["question"], m[1]) for q in found if isinstance(q, dict) and isinstance(q.get("question"), str)
            and (m := TAG.search(q["question"]))] if isinstance(found, list) else []


def cleared(kind, conv, hook):
    """An AskUserQuestion that carries a tagged question goes to the human only from the asker asker.json records,
    with no answer the model filled in, and each of its questions exactly one of the decisions waiting now; the asker
    asks no other, whose answer nothing records. The reason it is denied, else None, its tool_use_id cleared for
    PostToolUse to record."""
    given, ledger = hook.get("tool_input"), asker(kind, conv)
    if not tags(given):
        return UNTAGGED if ledger else None
    if not ledger:
        return ELSEWHERE
    if given.get("answers"):
        return FILLED
    import review_queue  # here, not at the top: the hook's other events, and effects, which imports this file, skip it
    # Whole: a swapped description or a multiSelect would show the human another question than cos's. A ledger read
    # that failed (None) lists none, so each is denied before asked below is pruned.
    objects = review_queue.restate()
    live = [q for i in review_queue.waiting(ledger, objects) or [] for q in review_queue.questions([i])]
    if any(q not in live for q in given["questions"]):
        return EDITED
    if not own(ledger, conv):
        return UNOWNED
    tid = hook.get("tool_use_id")
    with asks(ledger, conv) as state:
        # One dialog at a time: a dismissed one may end with no PostToolUse, and stays cleared only until the next.
        # No PostToolUse runs now (the model runs no tool during one): one still answering was killed.
        state["cleared"], state["ids"], state["answering"] = [tid], {tid: [qid for _, qid in tags(given)]}, []
        state["asked"] = still_asked(state["asked"], live, objects) \
            + [q for q in given["questions"] if q not in state["asked"]]
    return None


def still_asked(asked, live, objects):
    """Each of asked that still waits (in live, the questions waiting by objects, review_queue.restate's), so the asker
    hands every one before any again, and one that left the queue and came back is asked again; with Restate down
    (None), which hides the ready PRs, every one."""
    return [q for q in asked if objects is None or q in live]


def own(ledger, conv):
    """Whether this hook runs in the asker <ledger>/asker.json records (chiefs_own), pointing the record at conv when
    it does: /clear starts a new conversation in the same asker, and ledger decide --dialog reads only the recorded
    one's state. Under cos asker's lock, so a late hook never writes an old asker's record over a new one's."""
    record = Path(ledger) / "asker.json"
    with open(record.with_name("asker.json.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            rec = json.loads(record.read_text())
            pids = {p.get("pid") for p in rec["procs"]}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return False
        if not chiefs_own(pids):
            return False
        sid = conv.split(":", 1)[1]
        if rec.get("conv") != sid:
            tmp = record.with_name("asker.json.tmp")
            tmp.write_text(json.dumps(dict(rec, conv=sid)))
            tmp.replace(record)
        return True


def answered(kind, conv, hook):
    """The human's answers to the asker's AskUserQuestion its PreToolUse cleared, as Claude Code recorded them, each
    tagged question's decided through review_queue.dialog: the lines saying what was recorded, or None."""
    ledger, tid = asker(kind, conv), hook.get("tool_use_id")
    if not ledger or not tid:
        return None
    with asks(ledger, conv) as state:
        # A second run on the call (cos's hook installed twice) records nothing: the first records it, and only its
        # finally ends the call's clearance.
        if tid not in state["cleared"] or tid in state["answering"]:
            return None
        state["answering"].append(tid)
    import review_queue
    answers = (hook.get("tool_response") or {}).get("answers") or {}
    lines, failed = [], set()
    try:
        for question, qid in tags(hook.get("tool_input")):
            if qid.split(":", 1)[0] != Path(ledger).name:
                lines.append(f"cos: {qid} is not this asker's ledger's; nothing recorded")
                continue
            try:
                code, said = review_queue.dialog(qid, answers.get(question), tid, question)
            except Exception as exc:  # a ledger read or, past the record, a delivery failing
                code, said = 1, f"cos: {qid}: {type(exc).__name__}: {exc}; asked again while it still waits"
            lines.append(said)
            if code:
                failed.add(question)
    finally:
        # Cleared and answering until now: ledger decide --dialog records only while it is both.
        with asks(ledger, conv) as state:
            for key in ("cleared", "answering"):
                if tid in state[key]:
                    state[key].remove(tid)
            state["ids"].pop(tid, None)
            # An answer that failed to record (a merge gh refused, a ledger write) is asked again while it waits.
            state["asked"] = [q for q in state["asked"] if not (isinstance(q, dict) and q.get("question") in failed)]
    return "\n".join(lines) or None


def resumed(conv, cwd):
    at = where(cwd)
    for key in subscribed(conv, ("active", "offline"), 5):
        got = ingress.call("PR", key, "session", {"conv": conv, "live": True, **at})
        if isinstance(got, dict) and isinstance(got.get("packet"), str):
            print(f"cos: a WAKE for {key} came while this session was closed:\n{got['packet']}")


def main(kind=None):
    """kind: the harness that runs this hook, as --harness names it; a bare `cos claim-hook` (the user's own Claude
    Code settings, an agy chief from before --harness) reads it from the payload."""
    hook = json.load(sys.stdin)
    kind = kind or ("antigravity" if "conversationId" in hook else "claude-code")
    if kind == "antigravity":
        hook = antigravity(hook)
    harness = HARNESSES[kind]
    conv = f"{kind}:{hook.get('session_id') or os.environ.get(harness['env']) or ''}"
    event = hook.get("hook_event_name")
    if event == "PreCompact":
        ledger = os.environ.get("LEDGER_DIR")
        if os.environ.get("COS_ROLE") == "chief" and ledger and conversation(conv):
            import board  # here: board imports effects, which imports this module
            print(COMPACT)
            # The summary drops the board: the next --delta read prints it whole.
            board.cursor(ledger, conv).unlink(missing_ok=True)
        return
    if event == "UserPromptSubmit":
        note = requested(kind, conv, hook)
        if note:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": note}}))
        return
    if event in ("PreToolUse", "PostToolUse") and hook.get("tool_name") == "AskUserQuestion":
        if event == "PreToolUse":
            # A check that raises (a queue read, asker.json.lock, the state's write) denies: let through, the dialog's
            # answer could not record.
            try:
                why = cleared(kind, conv, hook)
            except Exception as exc:
                why = f"cos: cannot check this question ({type(exc).__name__}: {exc}); nothing recorded"
            out = why and {"permissionDecision": "deny", "permissionDecisionReason": why}
        else:
            lines = answered(kind, conv, hook)
            out = lines and {"additionalContext": lines}
        if out:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": event, **out}}))
        return
    if event == "PreToolUse":
        command = (hook.get("tool_input") or {}).get("command")
        why = gated(command) or (DECIDES_REASON if asker(kind, conv) and isinstance(command, str)
                                 and DECIDES.search(command) else None)
        if kind == "antigravity":
            # agy denies a tool on any other answer, {} included.
            print(json.dumps({"decision": "deny", "reason": why} if why else {"decision": "allow"}))
        elif why:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                     "permissionDecisionReason": why}}))
        return
    if event == "SessionStart" and conversation(conv):
        record_chief(kind, hook["session_id"])
    if event in ("SessionStart", "SessionEnd", "Stop"):
        # A stop the gate refused comes back with stop_hook_active: it stands. An unclean end (a SIGTERM, which a
        # restart sends first, or a closed pane) hands no wake on, as a SIGKILL sends no SessionEnd: cos revive --auto
        # resumes the session, whose SessionStart gets the wake again, and else its ack timer hands it on.
        clean = hook.get("reason") not in harness["unclean_end"]
        wanted = {"SessionStart": hook.get("source") == "resume", "SessionEnd": clean,
                  "Stop": not hook.get("stop_hook_active")}[event]
        if conversation(conv) and event != "Stop":
            mark = end_mark(conv)
            try:
                if event == "SessionEnd" and clean:
                    mark.parent.mkdir(parents=True, exist_ok=True)
                    mark.write_text(str(hook.get("reason") or ""))
                elif mark.exists():
                    mark.unlink()
            except OSError as e:
                log(f"{conv} {event}: {e}")
        if conversation(conv) and wanted:
            try:
                if event == "Stop":
                    stopped(conv, harness["stop"])
                elif event == "SessionEnd":
                    ended(conv)
                else:
                    resumed(conv, hook.get("cwd") or os.getcwd())
            except (ingress.Error, OSError) as e:
                log(f"{conv} {event}: {e}")
        return
    if kind == "antigravity" and (event != "PostToolUse" or hook.get("tool_name") != "run_command"):
        return
    command, cwd = (hook.get("tool_input") or {}).get("command"), hook.get("cwd")
    if not (isinstance(command, str) and "push" in command and isinstance(cwd, str)):
        return
    if not conversation(conv):
        return
    root, at = state_root(), None
    for here, remote, refspecs in pushes(command, cwd):
        worktree = git(here, "rev-parse", "--show-toplevel")
        for repo, branch, sha, pushed in proven(here, remote, refspecs) if worktree else []:
            # shortcut: the first hook to see a push owns it, so a pusher with no hook installed loses
            # its push to the next session that runs `git push` here within FRESH_S; snapshot the
            # reflog in a PreToolUse hook if that happens.
            if not first(root, repo, branch, sha, pushed):
                continue
            at = at or where(cwd)
            sub = {"conv": conv, "worktree": worktree, "via": "push", "push": {"sha": sha, "at": pushed}, **at}
            try:
                ingress.send("Branch", f"{repo} {branch}", "subscribe", {"sub": sub},
                             idem=f"sub:{repo}:{branch}:{conv}:{sha}:{pushed}")
            except ingress.Error as e:
                log(f"{conv} {repo} {branch} {sha}: {e}")


if __name__ == "__main__":
    if not (sys.argv[1:] == [] or len(sys.argv) == 3 and sys.argv[1] == "--harness" and sys.argv[2] in HARNESSES):
        print("usage: cos claim-hook [--harness claude-code|codex|antigravity]", file=sys.stderr)
        sys.exit(2)
    try:
        main(sys.argv[2] if sys.argv[1:] else None)
    except Exception:
        # A hook never fails its session's turn, but a failure it hides would refuse nothing and leave no trace.
        try:
            import traceback
            log(f"cos claim-hook: {traceback.format_exc().rstrip()}")
        except Exception:
            pass
    sys.exit(0)
