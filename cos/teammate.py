"""Teammates: a repo's teammates/<name>/PROFILE.md, or a global one in ~/.config/cos/teammates/<name>/PROFILE.md,
answering one question per `cos teammate ask`, in the asker's process, with no loop or mailbox.

`ask` finds the nearest teammates/<name> at or above the cwd or its repo's main checkout (a worktree resolves to the
main checkout), else the global one, and answers with a `claude -p` run in the teammate's directory (a scoped
teammate's repo added as a working directory), so its `.claude/settings.json` and `.mcp.json` load and its
auto-memory lives in `memory/` beside PROFILE.md. The run gets the asker's environment without its agent session
variables. `ask` prints the answer, then `thread: <id>`; `ask --thread <id>` within a day of that thread's last
answer resumes its session, and any other question starts clean, so only memory carries over. A question that starts
`lesson:` is logged, never run; `tidy` hands the lessons to one run as the teammate, which checks each before it
changes a note. run.lock keeps two runs from writing memory/ at once.

A teammate whose PROFILE.md names a `machine:` lives on that Reason Network machine only: there it answers as above,
and on any other machine `ask` sends the question to that machine's `teammates` Reason session and prints the reply,
so the teammate's access (an MCP server's credentials, say) never has to leave its machine. `cos teammate host`, run
there by its launchd job, answers those questions one at a time. Without a `machine:` a teammate answers wherever
it is asked, as before. The host also runs the orchestrator's deliver action on this machine's cos-actions session
(cos/bin/deliver.py), in its own thread.
"""
import contextlib
import fcntl
import hashlib
import io
import json
import os
import re
import statistics
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .bin import profiles

CONTRACT = Path(__file__).resolve().parent / "agents" / "teammate.md"
TEMPLATE = CONTRACT.with_name("teammate-profile.md")
TIDY = CONTRACT.with_name("teammate-tidy.md")
INDEX_LINES = 200
STAMP = "%Y-%m-%dT%H:%M:%SZ"
ANSWER_TIMEOUT_S = 900
TOOLS = "Read,Grep,Glob,Edit,Write,Bash,Agent,Skill"
SECRETS = ["Read(~/.config/**)", "Read(~/.ssh/**)", "Read(~/.aws/**)", "Read(~/.reason/**)", "Read(~/.codex/**)",
           "Read(~/.docker/**)", "Read(~/.claude.json)", "Read(~/.netrc)", "Read(**/.credentials.json)",
           "Read(**/auth.json)", "Read(**/.env*)", "Read(**/*.pem)", "Read(**/*.key)"]
# The asker's agent session: a nested claude refuses CLAUDECODE, and the teammate is no lead, chief or child session.
SESSION_ENV = ("CLAUDECODE", "CLAUDE_PID", "CLAUDE_EFFORT", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_EXECPATH",
               "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_BRIDGE_SESSION_ID", "CLAUDE_CODE_SESSION_ATTENDED",
               "CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_MESSAGING_TOKEN", "CLAUDE_CODE_CHILD_SESSION",
               "CLAUDE_CODE_CHILD_NOTES_DIR", "COS_ROLE", "COS_PROFILE", "COS_CHIEF_TOKEN", "LEDGER_AS", "LEDGER_DIR",
               "CODEX_THREAD_ID")
THREAD_DAYS = 1
# Teammates over Reason Network: the envelope tag on questions and replies between machines, the Reason session
# each machine's host listens as, and how long one `reason-network listen` waits before it is run again.
WIRE = "cos-teammate/1"
HOST_SESSION = "teammates"
LISTEN_S = 3600
MESSAGE = re.compile(r'<reason-message from="([^"]+)"[^>]*\bid="([^"]+)"[^>]*>\n(.*?)\n</reason-message>', re.S)


def state(name):
    return profiles.state_root() / "teammates" / name


def role(path):
    """PROFILE.md's description, terms and harness; a teammate needs a description and runs on claude."""
    meta, body = profiles.parse(path)
    if not meta.get("description"):
        raise profiles.Error(f"no description in {path}")
    harness = profiles.parse_harness(meta.get("harness") or profiles.DEFAULT_HARNESS)
    if harness["kind"] != "claude":
        raise profiles.Error(f"{path}: teammates run on claude only, not {harness['harness']}")
    return meta["description"], body, harness


def main_checkout(cwd=None):
    """The main checkout of the git repo at cwd, so every worktree serves one role and one memory; None outside one."""
    done = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=cwd,
                          capture_output=True, text=True)
    return None if done.returncode else Path(done.stdout.strip()).resolve().parent


def global_root():
    return (profiles.user_config() / "teammates").resolve()


def scope(profile):
    """The dir a teammate serves: <dir> for <dir>/teammates/<name>/PROFILE.md; None for a global one."""
    home = Path(profile).resolve().parent
    return None if home.parent == global_root() else home.parent.parent


def teammate_home(name, globally=False):
    """~/.config/cos/teammates/<name> when global; else teammates/<name> in this repo's main checkout, or in the cwd
    outside a repo."""
    if not profiles.NAME.fullmatch(name):
        raise profiles.Error(f"bad teammate name '{name}': use lowercase letters, digits and -")
    if globally:
        return global_root() / name
    return (main_checkout() or Path.cwd().resolve()) / "teammates" / name


def reach():
    """The dirs whose teammates/ an asker here reaches, nearest first: this dir's repo main checkout (outside a repo,
    the dir) and each dir above it."""
    start = main_checkout() or Path.cwd().resolve()
    return [start, *start.parents]


def locate(name):
    """The nearest teammates/<name> at or above this repo (or dir), else the global one of that name."""
    paths = [d / "teammates" / name / "PROFILE.md" for d in reach()] + [teammate_home(name, True) / "PROFILE.md"]
    path = next((p for p in paths if p.is_file()), None)
    if path is None:
        raise profiles.Error(f"no teammate {name} at or above {reach()[0]}, and no {paths[-1]}")
    role(path)
    return path


def reason_network():
    return os.environ.get("REASON_NETWORK") or str(Path.home() / ".reason/bin/reason-network")


def reason(*args, timeout=60):
    return subprocess.run([reason_network(), *args], capture_output=True, text=True, timeout=timeout)


def home_machine(path):
    """The Reason Network machine a teammate lives on (`machine:` in its PROFILE.md); None when it answers anywhere."""
    return profiles.parse(path)[0].get("machine") or None


def team():
    """This machine's Reason Network name and the team's machines, as {machine: person}."""
    done = reason("team", "--json")
    if done.returncode:
        raise profiles.Error(f"reason-network team failed: {' '.join((done.stderr or done.stdout).split())[-200:]}")
    data = json.loads(done.stdout)
    return data["machine"], {m["machine"]: m["person"] for m in data.get("members", [])}


def received(text):
    """(from, id, body) of the message `reason-network listen` printed, or None when it printed none."""
    found = MESSAGE.search(text or "")
    return found.groups() if found else None


def new(name, description, harness, globally=False):
    """Write teammates/<name>/PROFILE.md, in this repo or the global root, from the packaged template, and nothing else."""
    try:
        if not description.strip() or len(description.splitlines()) != 1:
            raise profiles.Error("the description must be one non-empty line")
        home = teammate_home(name, globally)
        fresh = not home.parent.exists()
        try:
            home.mkdir(parents=True)
        except FileExistsError:
            raise profiles.Error(f"{home} already exists") from None
        path = home / "PROFILE.md"
        try:
            # The description goes in last, so a placeholder inside it stays as typed.
            path.write_text(TEMPLATE.read_text().replace("<name>", name).replace("<harness>", harness)
                            .replace("<description>", description))
            if role(path)[0] != description:
                raise profiles.Error(f"the description {description!r} does not read back from PROFILE.md as given")
        except (profiles.Error, OSError):
            path.unlink(missing_ok=True)
            home.rmdir()
            if fresh:
                home.parent.rmdir()
            raise
    except (profiles.Error, OSError) as e:
        print(f"cos teammate: {e}", file=sys.stderr)
        return 1
    print(f"cos teammate: wrote {path}\nnext: cos teammate ask {name} \"<question>\"")
    return 0


def entries(log):
    return [json.loads(line) for line in log.read_text().splitlines() if line.strip()] if log.exists() else []


def record(log, entry):
    with log.open("a") as f:
        f.write(json.dumps({"time": datetime.now(timezone.utc).strftime(STAMP), **entry}) + "\n")


def thread(log, thread_id):
    """thread_id when it is the session of an answer logged here within THREAD_DAYS; else None. The id is a session
    uuid only ask printed, so holding it is what lets an asker continue."""
    since = (datetime.now(timezone.utc) - timedelta(days=THREAD_DAYS)).strftime(STAMP)
    return thread_id if thread_id and any(e.get("session") == thread_id and e.get("outcome") == "answered"
                                          and e.get("time", "") > since for e in entries(log)) else None


def profile_of(name):
    """The profile this teammate last answered from on this machine, as ask recorded it."""
    return Path(json.loads((state(name) / "profile.json").read_text())["profile"])


def denied(home):
    """SECRETS; a global teammate lives under ~/.config, so the ~/.config deny becomes one per entry beside its path."""
    config = Path.home() / ".config"
    if scope(home / "PROFILE.md") or not home.is_relative_to(config):
        return SECRETS
    rules, folder = [s for s in SECRETS if s != "Read(~/.config/**)"], config
    for part in home.relative_to(config).parts:
        for entry in sorted(folder.iterdir()):
            if entry.name != part:
                rules += [f"Read(~/{entry.relative_to(Path.home())})", f"Read(~/{entry.relative_to(Path.home())}/**)"]
        folder = folder / part
    return rules


def run(home, terms, harness, prompt, resume=None):
    """One `claude -p` as the teammate in its directory, under run.lock so two runs never write memory/ at once."""
    folder = state(home.name)
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        # A repo teammate's repo is a working directory, so the teammate reads it under dontAsk and the
        # SECRETS denies reach it; a Read allow rule instead would let the repo's .env through.
        scope_dir = scope(home / "PROFILE.md")
        # The teammate's own settings ride --settings: Claude Code ignores a project's .claude/settings.json in a dir
        # nobody trusted, as a global teammate's is.
        own = json.loads((home / ".claude/settings.json").read_text()) if (home / ".claude/settings.json").is_file() else {}
        grants = own.get("permissions", {})
        settings = {**own, "autoMemoryDirectory": str(home / "memory"),
                    "permissions": {**grants, "allow": ["Edit(./memory/**)", *grants.get("allow", [])],
                                    "deny": [*denied(home), *grants.get("deny", [])]}}
        done = subprocess.run(
            ["claude", "-p", prompt, "--output-format", "json", "--model", harness["model"], "--effort", harness["effort"],
             *(["--resume", resume] if resume else []), *(["--add-dir", str(scope_dir)] if scope_dir else []),
             f"--append-system-prompt={terms}", "--permission-mode", "dontAsk", "--tools", TOOLS,
             "--strict-mcp-config", *(["--mcp-config", str(home / ".mcp.json")] if (home / ".mcp.json").is_file() else []),
             "--settings", json.dumps(settings)],
            cwd=home, capture_output=True, text=True, timeout=ANSWER_TIMEOUT_S,
            env={k: v for k, v in os.environ.items() if k not in SESSION_ENV},
        )
    result = json.loads(done.stdout) if done.stdout.strip().startswith("{") else {}
    if done.returncode != 0 or result.get("is_error") or not result.get("result"):
        raise RuntimeError(f"claude -p exit {done.returncode}: {(done.stderr or str(result))[-300:]}")
    return result["result"], result.get("total_cost_usd"), result.get("session_id")


def answer(home, terms, harness, asker, body, resume=None):
    prompt = f"Question from {asker}:\n\n{body}\n\nAnswer it as your role says. Your final message is printed to them verbatim."
    try:
        return run(home, terms, harness, prompt, resume)
    except RuntimeError as err:
        if not resume:
            raise
        print(f"cos teammate: resuming {resume} failed, answering fresh: {err}", file=sys.stderr, flush=True)
        return run(home, terms, harness, prompt)


def ask(name, question, thread_id=None):
    """Answer one question as the teammate now: print the answer, then `thread: <id>` to continue it; a teammate
    that lives on another machine answers there, over Reason Network. rc 1 when there is no such teammate, its
    machine cannot be asked, or the run fails. A teammate with a machine never runs anywhere else: when Reason
    cannot say which machine this is, the question is refused."""
    try:
        path = locate(name)
        machine = home_machine(path)
        if machine:
            me, machines = team()
            if machine != me:
                return ask_remote(name, machine, machines, question, thread_id)
    except (profiles.Error, OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.TimeoutExpired) as e:
        print(f"cos teammate: {' '.join(str(e).split())[:300]}", file=sys.stderr)
        return 1
    return answer_here(name, path, question, thread_id, os.environ.get("LEDGER_AS") or str(Path.cwd()))


def ask_remote(name, machine, machines, question, thread_id):
    """Send the question to the teammates session on machine and print its reply: the answer and thread on stdout,
    its notes on stderr. Raises when the machine is not on the team, the send fails or no reply comes."""
    person = machines.get(machine)
    if not person:
        raise profiles.Error(f"{name} lives on {machine}, which is not on this Reason Network team")
    to, reply_as = f"{person}/{HOST_SESSION}", f"teammate-reply-{uuid.uuid4().hex[:12]}"
    request = json.dumps({"wire": WIRE, "teammate": name, "question": question, "thread": thread_id,
                          "asker": os.environ.get("LEDGER_AS") or str(Path.cwd())})
    # The reply session exists once its listen runs, so the send names it as the sender and the reply lands here.
    # Popen's exit closes the listener's pipes and waits for it, a killed one included.
    with subprocess.Popen([reason_network(), "listen", "--as", reply_as, "--wait", str(ANSWER_TIMEOUT_S + 120)],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as listener:
        try:
            for _ in range(5):
                sent = reason("send", to, "--from", reply_as, "--purpose", "question", request)
                if not sent.returncode:
                    break
                time.sleep(1)
            else:
                raise RuntimeError(f"reason-network send to {to} failed: "
                                   f"{' '.join((sent.stderr or sent.stdout).split())[-200:]}")
            out, _ = listener.communicate(timeout=ANSWER_TIMEOUT_S + 180)
        finally:
            if listener.poll() is None:
                listener.kill()
    got = received(out)
    if not got:
        raise RuntimeError(f"no answer from {to} within {ANSWER_TIMEOUT_S + 120} s; is cos teammate host running on {machine}?")
    reply = json.loads(got[2])
    if not isinstance(reply, dict) or reply.get("wire") != WIRE or not isinstance(reply.get("rc"), int):
        raise RuntimeError(f"{to} replied with something other than a cos teammate answer")
    sys.stdout.write(reply.get("out") or "")
    sys.stderr.write(reply.get("err") or "")
    return reply["rc"]


def answer_here(name, path, question, thread_id, asker):
    """ask's work on this machine: the teammate at path answers as itself, logged under asker."""
    try:
        before = profile_of(name)
    except (OSError, ValueError, KeyError, TypeError):
        before = None
    # State is keyed by name: two live profiles under one name would share a log, lessons and the tidy cursor.
    # A recorded profile that is gone moved, so its log follows the one found now.
    if before and before != path and before.is_file():
        print(f"cos teammate: {name} answers from {before} on this machine, not {path}; rename one of them",
              file=sys.stderr)
        return 1
    folder = state(name)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "profile.json").write_text(json.dumps({"profile": str(path)}) + "\n")
    log = folder / "requests.jsonl"
    if question.startswith("lesson:"):
        record(log, {"from": asker, "outcome": "lesson", "lesson": question[len("lesson:"):].strip(), "about": thread_id})
        print(f"cos teammate: lesson logged for {name}; cos teammate tidy {name} checks it")
        return 0
    resume = thread(log, thread_id)
    if thread_id and not resume:
        print(f"cos teammate: thread {thread_id} is unknown or older than {THREAD_DAYS} day; answering fresh",
              file=sys.stderr)
    began, reply, cost, session, err = time.monotonic(), None, None, None, "no session returned"
    # PROFILE.md is read per question, so an edited role takes effect at the next ask.
    version = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    try:
        _, terms, harness = role(path)
        reply, cost, session = answer(path.parent, f"{CONTRACT.read_text().rstrip()}\n\n{terms}", harness, asker,
                                      question, resume)
    except (profiles.Error, OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as e:
        err = e
    outcome = "answered" if session else "error"
    record(log, {"from": asker, "question": " ".join(question.split())[:160], "outcome": outcome,
                 "turnaround_s": round(time.monotonic() - began), "cost_usd": cost, "role": version,
                 "session": session, "thread": resume})
    if not session:
        print(f"cos teammate: {name} could not answer: {' '.join(str(err).split())[:300]}", file=sys.stderr)
        return 1
    print(f"{reply}\n\nthread: {session}")
    return 0


def host(once=False):
    """Answer questions that the team's other machines send to this machine's teammates session, one at a time,
    as the teammates whose PROFILE.md names this machine and that answered here before (their profile.json). Each
    reply goes back to its sender with the answer's stdout, stderr and rc. With once, after one message.

    Beside it, in its own thread so no answer holds it up, the cos-actions session runs deliver (actions)."""
    try:
        me, _ = team()
    except (profiles.Error, OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as e:
        print(f"cos teammate host: {' '.join(str(e).split())[:300]}", file=sys.stderr)
        return 1
    if not once:
        threading.Thread(target=actions, daemon=True).start()
    return listen(HOST_SESSION, lambda *got: serve(me, *got), once)


def listen(session, handle, once=False):
    """handle(sender, id, body) for each message to this machine's Reason session `session`, one at a time."""
    while True:
        try:
            done = subprocess.run([reason_network(), "listen", "--as", session, "--wait", str(LISTEN_S)],
                                  capture_output=True, text=True, timeout=LISTEN_S + 60)
            got = received(done.stdout)
            if got:
                handle(*got)
            elif done.returncode:
                print(f"cos teammate host: reason-network listen --as {session} exit {done.returncode}: "
                      f"{' '.join((done.stderr or done.stdout).split())[-200:]}", file=sys.stderr, flush=True)
                time.sleep(10)
        except (OSError, subprocess.TimeoutExpired) as e:
            print(f"cos teammate host: {e}", file=sys.stderr, flush=True)
            time.sleep(10)
        if once:
            return 0


def actions(once=False):
    """Run cos/bin/deliver.py's deliver for each message to this machine's cos-actions session, and reply to its
    sender with --reply-to; a sender deliver refuses gets no reply. With once, after one message."""
    sys.path.append(str(Path(__file__).resolve().parent / "bin"))
    import deliver

    def handle(sender, message_id, body):
        try:
            reply = deliver.serve(sender, body)
        except Exception as e:  # the thread outlives any one request
            print(f"cos deliver: {sender}: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
            reply = {"id": None, "result": "unknown", "why": f"deliver failed here: {type(e).__name__}"}
        if reply is None:
            return
        sent = reason("send", sender, "--from", deliver.SESSION, "--reply-to", message_id, json.dumps(reply))
        if sent.returncode:
            print(f"cos deliver: reply to {sender} failed: {' '.join((sent.stderr or sent.stdout).split())[-200:]}",
                  file=sys.stderr, flush=True)
    return listen(deliver.SESSION, handle, once)


def serve(me, sender, message_id, body):
    """Answer one request from sender as its teammate on this machine, and send the reply back."""
    try:
        try:
            request = json.loads(body)
        except ValueError:
            request = None
        if not isinstance(request, dict) or request.get("wire") != WIRE:
            raise ValueError("not a cos teammate request")
        name, question = request.get("teammate"), request.get("question")
        if not isinstance(name, str) or not profiles.NAME.fullmatch(name) or not isinstance(question, str) \
                or not question.strip():
            raise ValueError("a cos teammate request needs a teammate name and a question")
    except ValueError as e:
        reason("send", sender, "--from", HOST_SESSION, "--reply-to", message_id,
               f"cos teammate host on {me}: {e}; ask with: cos teammate ask <name> <question>")
        return
    thread_id = request.get("thread") if isinstance(request.get("thread"), str) else None
    asker = f"{request['asker']} via {sender}" if isinstance(request.get("asker"), str) else sender
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            path = profile_of(name)
            if home_machine(path) != me:
                raise profiles.Error(f"{name} does not live on {me}")
            rc = answer_here(name, path, question, thread_id, asker)
        except (profiles.Error, OSError, ValueError, KeyError, TypeError) as e:
            print(f"cos teammate: {name} is not hosted on {me}: {' '.join(str(e).split())[:200]}", file=sys.stderr)
            rc = 1
    reply = json.dumps({"wire": WIRE, "rc": rc, "out": out.getvalue(), "err": err.getvalue()})
    sent = reason("send", sender, "--from", HOST_SESSION, "--reply-to", message_id, reply)
    if sent.returncode:
        print(f"cos teammate host: reply to {sender} failed: {' '.join((sent.stderr or sent.stdout).split())[-200:]}",
              file=sys.stderr, flush=True)


def tidy(name):
    """One run as the teammate over the lessons since the last tidy, or a MEMORY.md past INDEX_LINES; any cwd."""
    folder = state(name)
    log, cursor = folder / "requests.jsonl", folder / "tidy.json"
    try:
        if not (folder / "profile.json").exists():
            raise profiles.Error(f"{name} has not answered on this machine")
        with (folder / "tidy.lock").open("a") as lock:
            # Held from the cursor read to its write: a tidy that overlaps waits, then finds these lessons handled.
            fcntl.flock(lock, fcntl.LOCK_EX)
            path = profile_of(name)
            done = json.loads(cursor.read_text())["lessons"] if cursor.exists() else 0
            lessons = [e for e in entries(log) if e.get("outcome") == "lesson"]
            index = path.parent / "memory" / "MEMORY.md"
            if len(lessons) <= done and (not index.is_file() or len(index.read_text().splitlines()) <= INDEX_LINES):
                print("nothing to tidy")
                return 0
            _, terms, harness = role(path)
            contract = CONTRACT.read_text().rstrip("\n")
            pending = "".join(json.dumps({"time": e.get("time"), "from": e.get("from"), "text": e.get("lesson")}) + "\n"
                              for e in lessons[done:])
            summary, cost, _ = run(path.parent, f"{contract}\n\n{terms}", harness,
                                   TIDY.read_text() + (pending or "none\n"))
            tmp = cursor.with_suffix(".tmp")
            tmp.write_text(json.dumps({"lessons": len(lessons),
                                       "time": datetime.now(timezone.utc).strftime(STAMP)}) + "\n")
            os.replace(tmp, cursor)
            record(log, {"outcome": "tidy", "cost_usd": cost})
    except (profiles.Error, OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.TimeoutExpired) as e:
        print(f"cos teammate: tidy {name}: {' '.join(str(e).split())}", file=sys.stderr)
        return 1
    print(summary)
    return 0


def answered_here():
    """The teammates that have answered on this machine: those with a profile.json."""
    root = profiles.state_root() / "teammates"
    return [f.name for f in sorted(root.iterdir()) if profiles.NAME.fullmatch(f.name) and (f / "profile.json").exists()
            ] if root.is_dir() else []


def listing(everyone=False):
    """Each teammate ask reaches from this cwd, nearest first and a name once (the global ones last); with everyone,
    each that has answered on this machine. rc 1 when a profile is unreadable."""
    paths, found, names, rc = [], [], set(), 0
    if everyone:
        for name in answered_here():
            try:
                paths.append(profile_of(name))
            except (OSError, ValueError, KeyError, TypeError) as e:
                print(f"cos teammates: {name}: {e}", file=sys.stderr)
                rc = 1
    else:
        paths = [p for d in [*reach(), global_root().parent] for p in sorted((d / "teammates").glob("*/PROFILE.md"))]
    for path in paths:
        name = path.parent.name
        if name in names:
            continue
        try:
            description, _, _ = role(path)
        except (profiles.Error, OSError) as e:
            print(f"cos teammates: {name}: {e}", file=sys.stderr)
            rc = 1
            continue
        names.add(name)
        found.append({"name": name, "description": description, "profile": str(path),
                      "scope": str(scope(path) or "global"), "machine": home_machine(path)})
    return found, rc


def report(since=""):
    """Per teammate that has answered here, its requests.jsonl entries at or after since, counted; rc 1 when a record
    is unreadable. A lesson takes the role of its thread's latest answer before it, which may predate the window."""
    found, rc = [], 0
    for name in answered_here():
        try:
            profile = profile_of(name)
            log = entries(state(name) / "requests.jsonl")
            memory = profile.parent / "memory"
            notes = {p.name: len(p.read_text().splitlines()) for p in memory.glob("*.md")}
        except (OSError, ValueError, KeyError, TypeError) as e:
            print(f"cos teammates: {name}: {e}", file=sys.stderr)
            rc = 1
            continue
        window = [e for e in log if e.get("time", "") >= since]
        asked = [e for e in window if e.get("outcome") in ("answered", "error")]
        answered = [e for e in asked if e["outcome"] == "answered"]
        # In log order: a resumed thread keeps its session id, so a lesson takes the role of the answer before it.
        roles, lessons = {}, []
        for e in log:
            if e.get("session"):
                roles[e["session"]] = e.get("role")
            if e.get("outcome") == "lesson" and e.get("time", "") >= since:
                lessons.append({"time": e.get("time"), "from": e.get("from"), "about": e.get("about"),
                                "text": e.get("lesson"), "role": roles.get(e.get("about"))})
        versions = {}
        for version, key in ([(e.get("role"), "requests") for e in asked]
                             + [(e.get("role"), "errors") for e in asked if e["outcome"] == "error"]
                             + [(lesson["role"], "lessons") for lesson in lessons]):
            versions.setdefault(version, {"role": version, "requests": 0, "errors": 0, "lessons": 0})[key] += 1
        cost = round(sum(e.get("cost_usd") or 0 for e in window), 4)
        turnarounds = [e["turnaround_s"] for e in answered if e.get("turnaround_s") is not None]
        found.append({
            "name": name, "profile": str(profile),
            "requests": len(asked), "answered": len(answered), "errors": sum(e["outcome"] == "error" for e in asked),
            "senders": len({e.get("from") for e in asked}), "cost_usd": cost,
            "cost_per_answer": round(cost / len(answered), 4) if answered else None,
            "median_s": statistics.median(turnarounds) if turnarounds else None,
            "memory_lines": sum(notes.values()), "index_lines": notes.get("MEMORY.md", 0),
            "versions": list(versions.values()), "lessons": lessons})
    return found, rc
