#!/usr/bin/env python3
import time

# SessionEnd's and Stop's budgets count from here, before the imports: on a loaded machine
# the hook took 0.5-1 s to send its first request.
STARTED = time.monotonic()

import bisect
import fcntl
import hashlib
import itertools
import json
import os
import re
import shlex
import subprocess
import sys
import threading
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
# Reason wakes, compaction and clearing, and the lines cos types into a chief itself (a reopen's first prompt), which
# all start "cos: ".
MACHINE = ("<task-notification>", "<reason-message", "<command-name>/compact", "<command-name>/clear", "cos: ")
CONTROL = ("/compact", "/clear")
REPO = re.compile(r"[\w-][\w.-]*/[\w.-]+")
GITHUB = re.compile(r"(?:^|[@/.])github\.com[^:/]*(?::\d+)?[:/]([^/:]+)/([^/:]+?)(?:\.git)?/*$")
GIT_VALUE = ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--attr-source",
             "--shallow-file")
PUSH_VALUE = ("-o", "--push-option", "--repo", "--receive-pack", "--exec")
# A comment: a # that starts a word, to the line's end.
COMMENT = r"(?<![^\s;&|()<>])#[^\n]*"
# A backslash-newline, which bash joins, or a comment, which ends at its newline all the same (joined()).
# shortcut: a # after a blank in quotes reads as a comment too, so the guard reads the next line as a command and may
# deny what only names a merge; read quotes here when an agent writes such lines.
CONTINUED = re.compile(COMMENT + r"|(?<!\\)((?:\\\\)*)\\\n")
# Shell commands only the human runs, which the PreToolUse hook denies on every harness: one that only asks is held
# in a Claude Code pane, but Codex runs the command (it does not support ask) and so does agy under
# --dangerously-skip-permissions.
# The guard denies a command whose text names a merge or a deploy (HUMAN_GATED) unless each command it runs, a command
# substitution's included, is inert (INERT): a grep, a commit message or a ledger note that only names one runs.
# shortcut: a file such a command writes (a script, a git hook or config) runs later, by a command that names nothing,
# and a quote the reading gets wrong (bash's $'...') can hide a command; read them when an agent merges that way.
# A command's start: past any blanks, the line's, after ;, &, |, (, a backtick or {, or after a keyword that runs the
# next word (then, do, else, exec, env, time, sudo, eval); or right after a quote (sh -c 'python3 deploy_web.py'), so a
# closing quote's blank does not count (rg "x" deploy_web.py).
STARTS = r"(?:(?:^|[;&|(`{]|\b(?:then|do|else|exec|env|time|sudo|eval)\b)\s*|['\"])"
PYTHON = r"python(?:3(?:\.\d+)?)?"
# A script in run position: run directly, or by python (by its path too) or `uv run`, each with its flags (uv's may
# take a value), from a folder that may be quoted and hold a space.
RUNNER = rf"(?:(?:(?:\S*/)?{PYTHON}|uv\s+run(?:\s+-\S+(?:\s+(?!-)\S+)?)*)(?:\s+-\S+)*\s+(?:{PYTHON}\s+(?:-\S+\s+)*)?)?"
FOLDER = r"(?:\S*/|['\"][^'\"\n]*/)?"
# A merge anywhere in the command, or a deploy script in run position. gh's flags may come before pr and pr's before
# merge (gh -R o/r pr merge, gh pr -R o/r merge); the scan stops at 300 characters, so a long command costs linear
# time, not quadratic. A mergePullRequest mutation counts in a heredoc's body too.
HUMAN_GATED = (re.compile(r"\bgh\b[^;&|\n]{0,300}?\bpr\s+(?:-\S+\s+(?:(?!-)\S+\s+)?)*merge\b"),
               re.compile(r"\bgh\s+api\b(?=.*(?:-X|--method)[\s=]*PUT\b).*\bpulls/\d+/merge\b", re.IGNORECASE),
               re.compile(r"\bmergePullRequest\b"),
               re.compile(STARTS + RUNNER + FOLDER + r"(?:deploy_\w+|update_os|update_ssm|patch_reboot|asg_release)\.py\b",
                          re.M),
               re.compile(STARTS + r"(?:(?:ba|z)?sh\s+)?" + FOLDER + r"all_wave_deployments\.sh\b", re.M))
# Commands that run no other program, by their first word or two (git's past --no-pager or -P), each to its options
# that run one or open an editor or a prompt (option_in()). Not git grep, whose -O runs one, nor printf, whose -v sets a
# variable a later command runs (EDITOR).
INERT = {"grep": (), "egrep": (), "fgrep": (), "rg": ("--pre", "--hostname-bin"), "ledger": (), "cat": (), "echo": (),
         "head": (), "tail": (), "wc": (), "date": (), "true": (), ":": (), "cd": (), "ls": (),
         "git commit": ("-e", "-p", "--edit", "--patch", "--interactive"), "git log": (), "git show": (), "git diff": (),
         "git status": (),
         "git add": ("-e", "-i", "-p", "--edit", "--interactive", "--patch"), "git blame": ()}
GATED_REASON = ("the human merges: cos queue (a command that only names a merge or deploy runs when every command in it "
                "is one of {} or git {}: run it alone)".format(", ".join(w for w in INERT if " " not in w),
                                                              "/".join(w[4:] for w in INERT if " " in w)))
# A decide the asker's own model runs, whose tool shells run under the asker: ledger decide --dialog refuses it too
# (no call is answering then), and this says why at once. Named anywhere in the command, as a merge is.
DECIDES = re.compile(r"\b(?:ledger|cos)\s+decide\b")
DECIDES_REASON = "the asker never records a decision: its hook records the human's answers"
# A pattern kill, which the guard denies too: pkill, killall, a kill in a command that runs a pid lookup (pgrep,
# pidof, ps), or a kill of pid -1 (every process the user owns) or 0 (the caller's group).
KILL_REASON = ("a pattern kill reaches every agent session, whose command line carries cos's terms: stop your own "
               "command with your harness's stop for it, or kill -- -<pgid> of the group it started; run a pid "
               "lookup and a kill as separate commands")
# The push hold: a lead's git push or gh pr create of a commit cos queue would not read ready, or of one it cannot name
# (a push of SENDS_ALL, or a revision git cannot resolve where the command runs: a variable's, say).
SENDS_ALL = ("--all", "--branches", "--mirror", "--tags")
HOLD_REASON = ("cos holds a lead's push and PR until the head is ready: {why}. Clear each at {sha7} (cos verify; the "
               "brief check, step 3 of your terms), then retry")
UNNAMED_REASON = ("cos holds a lead's push and PR to a commit it can name, and cannot name the one this sends: run "
                  "`git push origin HEAD` or `git push -u origin <branch>`, and `gh pr create` with no --head or a "
                  "local branch's, from the worktree")
# The shell keywords a command can follow.
KEYWORDS = ("!", "{", "if", "then", "elif", "else", "do", "while", "until")
# Words that run the words after them, each with its options that take a value (timeout's duration follows them),
# and the shell keywords.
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
             **dict.fromkeys(KEYWORDS, ())}
SHELLS = ("sh", "bash", "zsh", "dash")
# A redirection operator, whose next word is its target: > >> < << <<< >& &> >|, after the operators shlex lexes into
# its token ((< or ;>), which end the command first.
REDIRECT = re.compile(r"([;&|()\n]*?)(&?[<>]+[&|]?)")
# Programs that look up pids.
FINDERS = {"pgrep", "pidof", "ps"}
# A line that does not lex alone is read with these as blanks: bash's $'it\'s', or a quote another line closes.
QUOTING = re.compile(r"[\"'\\]")
# A heredoc's << and its whole word, to a blank or an operator outside quotes.
HEREDOC = re.compile(r"(?<!<)<<(-?)(?!<)\s*((?:[^\s;&|()<>'\"\\]|\\.|'[^'\n]*'|\"(?:\\.|[^\"\\\n])*\")+)")
# A command substitution's start, $( or a backtick, and what substitutions() reads on its way to one: a backslash and
# the character it escapes, a single-quoted span, a lone quote, a comment.
# A substitution's close is the next backtick or the ) its $( opened, past each escaped character, quoted span and
# comment whole, so a \) or a ( or ) in quotes or a comment does not count.
SUBSTITUTION = re.compile(r"\\.|\$\(|`|'[^']*'|['\"]|" + COMMENT, re.S)
BACKTICK = re.compile(r"(?<!\\)`")
PAREN = re.compile(r"\\.|'[^']*'|\"(?:\\.|[^\"\\])*\"|" + COMMENT + "|[()]")
# What bodies() reads on its way to a heredoc: an arithmetic $((...)) whole (its << shifts), bash's $'...' whole (its \'
# escapes), what substitutions() reads, a ( or ), a newline, and a << with its word.
SYNTAX = re.compile(r"\$\(\(.*?(?:\)\)|\Z)|\$'(?:\\.|[^\\'])*'|" + SUBSTITUTION.pattern + r"|[<>]?\(|[)\n]|" + HEREDOC.pattern,
                    re.S)
# A question the asker puts to the human for cos queue's item <id> (review_queue.questions) ends with this tag. The
# line's last "[cos " starts it, as the text before it may hold one; its id holds any other character, brackets and
# spaces too, since LEDGER_DIR may name any folder.
TAG = re.compile(r"\[cos ((?:(?!\[cos ).)+)\]\s*$")
ELSEWHERE = ("the ledger's asker (cos asker) puts cos's decisions to the human; do not ask them: "
             "ledger ask --to human files a new one")
FILLED = "a cos decision is the human's to answer: ask it again without answers"
EDITED = "a cos decision goes to the human exactly as cos asker --wait gave it: ask it again with those questions"
UNTAGGED = "the asker asks only the questions cos asker --wait prints, exactly as printed"
RING_S = 30  # the longest a refused asker question waits on ringing the chief
UNOWNED = "this session is not the ledger's recorded asker (<ledger>/asker.json); nothing recorded"
# A chief's PreCompact hook prints this, which Claude Code takes as instructions for the compaction summary.
COMPACT = """This is a cos chief's conversation. Write the summary as pointers; the chief rereads everything else.
Keep: each open ask for the human; the action in flight, with its ids; every task, request (req-<n>), PR (number or \
URL), branch and SHA it names, each with a few words on its state; each correction the human gave in this \
conversation, in their words.
Drop: brief text, the chief's terms and standing rules, memory notes, board and inbox listings, file contents, and \
the output of any command the chief can run again (cos board, ledger inbox, cos pr, git, gh). List each user message \
in one line naming its ids; quote only the human's corrections.
End with one line: after this summary, run `cos board` and `ledger inbox` before you act."""


def state_root():
    """LEDGER_DIR's parent as named, never a link's target's, else COS_STATE, else <XDG_STATE_HOME or
    ~/.local/state>/cos."""
    if os.environ.get("LEDGER_DIR"):
        return os.path.dirname(os.path.abspath(os.environ["LEDGER_DIR"]))
    return os.environ.get("COS_STATE") or str(Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "cos")


def end_mark(conv):
    """The file a clean SessionEnd of conv leaves, holding its reason, and its next SessionStart removes: cos revive
    never resumes a session that exited cleanly. A hangup (a closed or killed pane) ends with reason other,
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


def joined(text):
    """text with each backslash-newline removed, as bash joins its lines, but in a comment."""
    return CONTINUED.sub(lambda m: m[0] if m[1] is None else m[1], text)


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
        redirect = REDIRECT.fullmatch(token)  # not <( or >(, whose next word runs
        if not redirect or redirect[1]:
            yield words
            words = []
        elif words and words[-1].isdigit() and token[0] in "<>":
            words.pop()  # the fd of 2>&1
        target = bool(redirect)


def scan(lexed, here, found, cd=True):
    for words in simple(lexed):
        if cd and words[:1] == ["cd"] and len(words) > 1:
            here = os.path.join(here, os.path.expanduser(words[1]))
        push = git_push(words, here)
        if push and push not in found:
            found.append(push)
    return here


def bodies(lines, openers=None):
    """The indexes of lines inside a heredoc, terminator included, each to whether bash expands it (an unquoted word):
    a `cd` or `pkill` there is text, not a command, though a command substitution in one that expands runs.
    A << counts where bash reads one, outside quotes, comments and $((...)), in a command substitution too (echo "a <<b"
    holds none). Its body starts on the line after the next newline outside quotes in its own command or process
    substitution, and a << whose terminator never comes is not a heredoc, so its lines stay. openers, a list, gets
    each heredoc's << span in "\n".join(lines).
    shortcut: a ) that ends a case pattern closes a command substitution here, and a comment in backticks runs past
    their close; read them when an agent merges that way."""
    text, inside, stack, ends, i = "\n".join(lines), {}, [("", 0)], [], 0
    starts = [*itertools.accumulate((len(line) + 1 for line in lines), initial=0)]  # each line's offset in text
    # The command or process substitution a << or a newline is in, by the order it opened (0 for none).
    owner = lambda: next(n for opener, n in reversed(stack) if opener in ("", "$(", "`", "<(", ">("))
    while True:
        m = SYNTAX.search(text, i)
        if not m:
            return inside
        i, top = m.end(), stack[-1][0]
        if top == '"' and m[0] not in ('"', "`", "$(") and m[0][0] != "\\":
            i = m.start() + 1  # text in double quotes: read on past its first character
        elif m[0] in ('"', "`") and m[0] == top or m[0] == ")" and top in ("(", "$(", "<(", ">("):
            stack.pop()
        elif m[0] in ('"', "`", "$(", "(", "<(", ">("):
            stack.append((m[0], m.start() + 1))
        elif m[0].startswith("<<"):
            ends.append((m[1] == "-", "".join(shlex.split(m[2])), not re.search(r"['\"\\]", m[2]), owner(),
                         m.span()))
        elif m[0] == "\n" and any(e[3] == owner() for e in ends):
            # A << takes its body after the next newline in its own substitution, as bash reads it: lines in
            # another (echo <<A "$(<newline>cmd<newline>)") still run.
            k, here = bisect.bisect(starts, m.start()), owner()  # the next line
            for tabs, end, expands, _, span in [e for e in ends if e[3] == here]:  # a line's heredocs take bodies in turn
                close = next((c for c in range(k, len(lines)) if (lines[c].lstrip("\t") if tabs else lines[c]) == end),
                             None)
                if close is not None:
                    inside.update(dict.fromkeys(range(k, close + 1), expands))
                    if openers is not None:
                        openers.append(span)
                    k = close + 1
            ends, i = [e for e in ends if e[3] != here], starts[k]


def pushes(command, cwd):
    """The command lexes whole, so a quote may span lines, and each line lexes alone, so a heredoc body or a comment
    that breaks the whole costs only its own line; proven() drops a push such text names that did not happen."""
    text, found = joined(command), []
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
    name = os.path.basename(words[0]) if words else ""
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


def substitutions(text, quotes=True):
    """text with each command substitution in it, $(...) or `...` to its close (else to text's end), as the word $_
    (a value cos cannot know, as a variable's), and the script of each. A backslash escapes the next character. With
    quotes, as bash reads a command (not a heredoc's body), a single-quoted span or a comment runs nothing, while a
    substitution in double quotes runs; a quote that never closes is a character."""
    outer, runs, start, i, double = [], [], 0, 0, False
    while True:
        m = SUBSTITUTION.search(text, i)
        if not m:
            return "".join(outer) + text[start:], runs
        i = m.end()
        if m[0][0] in "'#" and (double or not quotes):  # a ' or # is a character here: read on past it
            i = m.start() + 1
        elif m[0] == '"' and quotes:
            double = not double
        elif m[0] in ("`", "$("):
            depth, end = 1, len(text)
            for p in (BACKTICK if m[0] == "`" else PAREN).finditer(text, i):
                depth += {"(": 1, ")": -1, "`": -1}.get(p[0], 0)
                if not depth:
                    end = p.start()
                    break
            # bash drops a backslash before $, ` or \ in backticks (" too in double quotes) before it runs them
            runs.append(re.sub(r'\\([$`\\"])' if double else r"\\([$`\\])", r"\1", text[i:end]) if m[0] == "`"
                        else text[i:end])
            outer += [text[start:m.start()], "$_"]
            start = i = end + 1


def commands(text):
    """Each command text runs, as its words, variable assignments and wrappers (env, sudo) included: a quote spanning
    lines stays one word, a heredoc's body is text and left out, a command substitution is the word $_, and a command's
    script (script()) and a command substitution's (substitutions(), in a heredoc's body too when bash expands it) are
    read the same way. Text that does not lex whole is read a line at a time, and a line that does not lex alone with
    its quoting as blanks (QUOTING)."""
    lines, openers = joined(text).split("\n"), []
    inside = bodies(lines, openers)
    # Each << goes with its body, so a command substitution's script, read again, has neither.
    source = "\n".join(lines)
    for a, b in reversed(openers):
        source = source[:a] + re.sub(r"[^\n]", " ", source[a:b]) + source[b:]
    lines = source.split("\n")
    # Two newlines between lines: a comment's skip takes one, and the other still ends the command.
    kept, runs = substitutions("\n\n".join(line for i, line in enumerate(lines) if i not in inside))
    lexed = tokens(kept, BashLex) or [
        token for line in kept.split("\n")
        for token in [*(tokens(line, BashLex) or tokens(QUOTING.sub(" ", line), BashLex)), "\n"]]
    for words in filter(None, simple(lexed)):
        yield words
        run = script(program(words))
        if run:
            yield from commands(run)
    for run in runs + substitutions("\n".join(lines[i] for i in inside if inside[i]), quotes=False)[1]:
        yield from commands(run)


def option_in(word, options):
    """Whether word is one of options: a long one by any prefix of it (git takes --ed for --edit), a short one in a
    cluster (-em)."""
    if word.startswith("--") and word != "--":
        return any(o.startswith(word.split("=", 1)[0]) for o in options if o.startswith("--"))
    return word.startswith("-") and any(o[1] in word[1:] for o in options if len(o) == 2)


def inert(words):
    """Whether words run a command INERT holds, as they stand (no assignment or wrapper first, past shell keywords),
    with none of its options; a lone fi, done, esac or } runs nothing."""
    while words[:1] and words[0] in KEYWORDS:
        words = words[1:]
    if words in ([], ["fi"], ["done"], ["esac"], ["}"]):
        return True
    while words[0] == "git" and words[1:2] in (["--no-pager"], ["-P"]):
        words = words[:1] + words[2:]
    name = words[0] if words[0] in INERT else " ".join(words[:2])
    args = words[len(name.split()):]
    return name in INERT and not any(option_in(w, INERT[name]) for w in args)


def gated(command):
    """The PreToolUse guard's reason to deny command, else None."""
    if not isinstance(command, str):
        return None
    text = joined(command)
    named = any(p.search(command) or p.search(text) for p in HUMAN_GATED)  # bash keeps a \ newline in quotes
    if not named and "kill" not in command:  # pkill, killall and kill all hold it: most commands skip the lex
        return None
    try:
        found = list(commands(command))
    except Exception:  # text it cannot read (nested too deep, say): deny, the safe side
        return GATED_REASON
    if named and not (found and all(map(inert, found))):
        return GATED_REASON
    found = list(filter(None, map(program, found)))
    names = {os.path.basename(words[0]) for words in found}
    kills = [words[1:] for words in found if os.path.basename(words[0]) == "kill"]
    if names & {"pkill", "killall"} or kills and (names & FINDERS or any(map(everyone, kills))):
        return KILL_REASON
    return None


def pr_create(words):
    """The branch a `gh pr create` in words opens its PR from: its --head, "" for none; else None."""
    if not words or os.path.basename(words[0]) != "gh":
        return None
    plain, head, i = [], "", 1
    while i < len(words):
        w, after = words[i], words[i + 1] if i + 1 < len(words) else ""
        if w in ("-H", "--head"):
            head, i = after, i + 1
        elif w in ("-R", "--repo"):
            i += 1
        elif w.startswith(("--head=", "-H")):
            head = w.split("=", 1)[1] if w.startswith("--head=") else w[2:]
        elif not w.startswith("-"):
            plain.append(w)
        i += 1
    return head if plain[:2] == ["pr", "create"] else None


def sent(command, cwd):
    """Each commit a git push or gh pr create in command sends, in order, as (where it runs, the revision that names
    it): a push's refspec sources (HEAD with none, nothing for a delete), None for a push of SENDS_ALL; a gh pr
    create's --head, else HEAD."""
    found, here = [], cwd
    for words in map(program, commands(command)):
        if words[:1] == ["cd"] and len(words) > 1:
            here = os.path.join(here, os.path.expanduser(words[1]))
        push, head = git_push(words, here), pr_create(words)
        if push and any(option_in(w, SENDS_ALL) for w in words):
            found.append((push[0], None))
        elif push:
            # shortcut: a push with no refspec counts as HEAD's, though push.default=matching or a remote.<name>.push
            # refspec sends other branches; read the config when a lead pushes that way.
            sources = [refspec.lstrip("+").split(":")[0] for refspec in push[2]] or ["HEAD"]
            found += [(push[0], src) for src in sources if src]
        elif head is not None:
            found.append((here, head or "HEAD"))
    return found


def task_fields(name):
    """The fields of ledger task name, {} when the ledger holds no such task (a chief's LEDGER_AS), None when it cannot
    be read."""
    try:
        done = subprocess.run(["ledger", "show", "--json", name], capture_output=True, text=True, timeout=10,
                              stdin=subprocess.DEVNULL)
        t = json.loads(done.stdout if done.returncode == 0 else done.stderr)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    if not isinstance(t, dict):
        return None
    if done.returncode:
        return {} if t.get("error") == "unknown_task" else None
    return t["fields"] if t.get("id") == name and isinstance(t.get("fields"), dict) else None


def hold(command, cwd):
    """The push hold's reason to deny command, else None: in a lead's session (LEDGER_DIR, and LEDGER_AS naming a task
    with a brief or a check field) each commit a git push or gh pr create in it sends must be one cos queue reads ready
    (review_queue.readiness)."""
    lead = os.environ.get("LEDGER_AS")
    if not (lead and os.environ.get("LEDGER_DIR") and isinstance(command, str)
            and ("push" in command or "create" in command)):
        return None
    found = sent(command, cwd or os.getcwd())
    if not found:
        return None
    fields = task_fields(lead)
    if fields is None:
        return f"cos holds a lead's push and PR while it cannot read task {lead} (ledger show --json {lead})"
    if not (fields.get("brief") or fields.get("check")):
        return None
    import review_queue  # here, not at the top: it imports most of cos/bin
    for here, rev in found:
        sha = rev and git(here, "rev-parse", "--verify", "-q", f"{rev}^{{commit}}")
        if not sha:
            return UNNAMED_REASON
        why = review_queue.readiness(fields, sha)[0]
        if why:
            return HOLD_REASON.format(why="; ".join(why), sha7=sha[:7])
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


def chiefs_own(pids, rows=None):
    """Whether this hook runs in the session of the chief or asker that runs as one of pids: a session it starts from
    its shell (`claude -p`, `claude --resume`) runs its hooks under its process too, but under its own agent process
    first. A process of pids not named as an agent (an npm install's node) may wrap its harness's own process, so for
    it any agent between counts as its own. rows: a process table already read (human.table), else one is read."""
    import human
    if rows is None:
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


def labels(given, question):
    """The option labels question offered in an AskUserQuestion input."""
    found = given.get("questions") if isinstance(given, dict) else None
    q = next((q for q in found if isinstance(q, dict) and q.get("question") == question), {}) \
        if isinstance(found, list) else {}
    return [o["label"] for o in q.get("options") or [] if isinstance(o, dict) and isinstance(o.get("label"), str)]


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
    why, rec = own(ledger, conv)
    if why:
        n = told(ledger, conv, why, rec)
        return UNOWNED + (f"; told the chief (inbox #{n})" if n else "")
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
    """(None, the record) when this hook runs in the asker <ledger>/asker.json records (chiefs_own), pointing the record
    at conv: /clear starts a new conversation in the same asker, and ledger decide --dialog reads only the recorded
    one's state. Else (why it is refused, the record or None). Under cos asker's lock, so a late hook never writes an
    old asker's record over a new one's."""
    import human
    record = Path(ledger) / "asker.json"
    with open(record.with_name("asker.json.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            rec = json.loads(record.read_text())
            pids = {p["pid"] for p in rec["procs"]}
            if not all(isinstance(p, int) for p in pids):
                raise TypeError("a pid that is no number")
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return "cos cannot read <ledger>/asker.json", None
        try:
            rows = human.table()
        except (OSError, subprocess.TimeoutExpired, UnicodeError):
            rows = None
        if not rows:
            return "cos cannot read the process table (ps)", rec
        if not chiefs_own(pids, rows):
            return "this session is not the process <ledger>/asker.json records", rec
        sid = conv.split(":", 1)[1]
        if rec.get("conv") != sid:
            tmp = record.with_name("asker.json.tmp")
            tmp.write_text(json.dumps(dict(rec, conv=sid)))
            tmp.replace(record)
        return None, rec


def told(ledger, conv, why, rec):
    """The open inbox item that tells the ledger's chief cos refused conv's question as not the recorded asker, for why
    (own's reason), with rec the asker.json own read: one per conversation (keyed asker-unowned:<conv>), rung when new.
    Its number, or None when it could not be filed. A failure to file, or a ring that reaches no chief within RING_S,
    is logged; neither changes the refusal."""
    n = None
    try:
        import effects
        import review_queue  # here, not at the top: it imports most of cos/bin
        pids = ", ".join(str(p.get("pid")) for p in (rec or {}).get("procs") or []) or "none"
        text = (f"cos asker: cos refused a decision dialog in the asker session with conversation "
                f"{conv.split(':', 1)[1]}, since {why} (pid {pids}, conversation {(rec or {}).get('conv') or 'none'} "
                f"in {ledger}/asker.json), so that session's decisions do not reach the human; if the asker's pane "
                "asks nothing, restart the asker as README's The asker says (`cos asker` refuses while the recorded "
                "process runs)")
        ok, out, err = effects.run("ledger", "ask", "-", text, "--to", "driver", "--as", "asker", "--json", "--key",
                                   effects.ledger_key(f"asker-unowned:{conv}"), env=dict(os.environ, LEDGER_DIR=ledger),
                                   timeout=30)
        if not ok:
            raise OSError(f"ledger ask: {err.strip()[:300]}")
        item = json.loads(out)
        n = item["seq"]
        if not item.get("existing"):
            ring = f"{text} (inbox #{n}). Once the asker asks again, close it with `ledger answer {n} \"<what you did>\"`."
            got = []

            def send():
                try:
                    got.append(review_queue.send_chief(ledger, ring)[0])
                except Exception as exc:
                    got.append(exc)
            # The chief lookup's ps calls have no timeout of their own: the deny waits RING_S at most.
            rang = threading.Thread(target=send, daemon=True)
            rang.start()
            rang.join(RING_S)
            outcome = got[0] if got else None
            if outcome is not True:
                cause = (f"took over {RING_S}s" if outcome is None else "reached no live chief" if outcome is False
                         else f"{type(outcome).__name__}: {outcome}")
                log(f"{conv} PreToolUse: ringing the chief for #{n} {cause}; it waits in the inbox")
    except Exception as exc:
        try:
            log(f"{conv} PreToolUse: telling the chief this session is not its asker: {type(exc).__name__}: {exc}")
        except OSError:
            pass
    return n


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
                code, said = review_queue.dialog(qid, answers.get(question), tid, question,
                                                 labels(hook.get("tool_input"), question))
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
        if kind == "claude-code" and os.environ.get("COS_ROLE") == "chief" and os.environ.get("LEDGER_DIR"):
            print(COMPACT)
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
        try:
            why = why or hold(command, hook.get("cwd"))
        except Exception as exc:  # a hold that raises denies: no lead's push leaves unchecked
            why = f"cos holds a lead's push and PR: cannot check this command ({type(exc).__name__}: {exc})"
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
        # restart sends first, or a closed pane) hands no wake on, as a SIGKILL sends no SessionEnd: a resume (cos revive
        # by hand, or deliver for its next wake) gets the wake again at its SessionStart, and else its ack timer hands
        # it on.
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
        except Exception:  # noqa: S110 - log() itself failed, and the hook has nowhere left to report it
            pass
    sys.exit(0)
