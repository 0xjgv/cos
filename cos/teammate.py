"""Teammates: a repo's teammates/<name>/PROFILE.md, or a global one in ~/.config/cos/teammates/<name>/PROFILE.md,
answering mail as a stateless loop behind a Reason mailbox.

A scoped teammate serves the dir that holds teammates/ (a repo's main checkout, or a plain dir): a session sees it in
`cos teammates`, and `serve` answers it, only when that dir is at or above the session's cwd or its repo's main
checkout, or at or under its cwd; never beside it. A global teammate serves every session. This is a guardrail for honest agents: `reason-network send --from` can borrow a local
session's name.

`serve` listens on `<person>/<name>-inbox` (a name we pick, so restarts keep it, and Reason holds its mail while
nothing listens) and answers each message with a `claude -p` run in the teammate's directory (its repo added as a working
directory), so its `.claude/settings.json` and `.mcp.json` load and its auto-memory lives in `memory/` beside PROFILE.md. A reply to
an answer, from its asker within a day, resumes that answer's session; any other message starts clean, so only
memory carries over. A message that starts `lesson:` is logged, never run or answered; `tidy` hands the lessons
to one run as the teammate, which checks each before it changes a note.

One loop per name on this machine: `serve` holds an flock on serve.lock for its whole life, so a second `serve`
exits, and the kernel frees the lock however the loop dies. `start` and `stop` are idempotent.
"""
import fcntl
import hashlib
import json
import os
import re
import signal
import statistics
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .bin import profiles

CONTRACT = Path(__file__).resolve().parent / "agents" / "teammate.md"
TEMPLATE = CONTRACT.with_name("teammate-profile.md")
TIDY = CONTRACT.with_name("teammate-tidy.md")
INDEX_LINES = 200
REASON = os.environ.get("REASON_NETWORK", str(Path.home() / ".reason/bin/reason-network"))
LISTEN_WAIT_S = 3000
STAMP = "%Y-%m-%dT%H:%M:%SZ"
ANSWER_TIMEOUT_S = 900
TOOLS = "Read,Grep,Glob,Edit,Write,Bash,Agent,Skill"
SECRETS = ["Read(~/.config/**)", "Read(~/.ssh/**)", "Read(~/.aws/**)", "Read(~/.reason/**)", "Read(~/.codex/**)",
           "Read(~/.docker/**)", "Read(~/.claude.json)", "Read(~/.netrc)", "Read(**/.credentials.json)",
           "Read(**/auth.json)", "Read(**/.env*)", "Read(**/*.pem)", "Read(**/*.key)"]

MESSAGE = re.compile(r"<reason-message\b(?P<attrs>[^>]*)>\n?(?P<body>.*?)\n?</reason-message>", re.S)
ATTR = re.compile(r'([\w-]+)="([^"]*)"')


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


def in_scope(scope_dir, cwd):
    """A session at cwd is in scope when scope_dir is at or above cwd or its repo's main checkout (so a worktree
    outside the repo counts), or at or under cwd; never beside it. Paths compare by component."""
    cwd = Path(cwd).expanduser().resolve()
    if scope_dir is None or scope_dir.is_relative_to(cwd) or cwd.is_relative_to(scope_dir):
        return True
    own = main_checkout(cwd) if cwd.is_dir() else None
    return own is not None and own.is_relative_to(scope_dir)


def teammate_home(name, globally=False):
    """~/.config/cos/teammates/<name> when global; else teammates/<name> in this repo's main checkout, or in the cwd
    outside a repo."""
    if not profiles.NAME.fullmatch(name):
        raise profiles.Error(f"bad teammate name '{name}': use lowercase letters, digits and -")
    if globally:
        return global_root() / name
    return (main_checkout() or Path.cwd().resolve()) / "teammates" / name


def locate(name):
    """This repo's (or this dir's) teammate, else the global one of that name."""
    paths = [teammate_home(name) / "PROFILE.md", teammate_home(name, True) / "PROFILE.md"]
    path = next((p for p in paths if p.is_file()), None)
    if path is None:
        raise profiles.Error("no " + " or ".join(map(str, paths)))
    role(path)
    return path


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
    print(f"cos teammate: wrote {path}\nnext: cos teammate start {name}")
    return 0


def parse(output):
    m = MESSAGE.search(output)
    if not m:
        return None
    attrs = dict(ATTR.findall(m["attrs"]))
    if "id" not in attrs or "from" not in attrs:
        return None
    return attrs["id"], attrs["from"], m["body"].strip(), attrs.get("reply_to")


def acquire(name):
    folder = state(name)
    folder.mkdir(parents=True, exist_ok=True)
    f = (folder / "serve.lock").open("a+")
    for _ in range(20):
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            time.sleep(0.05)
            continue
        f.seek(0)
        dead = f.read().strip()
        if dead and int(dead) != os.getpgrp():
            try:
                os.killpg(int(dead), signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        f.truncate(0)
        f.write(str(os.getpid()))
        f.flush()
        return f
    f.close()
    return None


def pid_of(name):
    for _ in range(20):
        try:
            f = (state(name) / "serve.lock").open()
        except FileNotFoundError:
            return None
        with f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return None
            except BlockingIOError:
                pid = f.read().strip()
        if pid:
            return int(pid)
        time.sleep(0.05)
    raise RuntimeError(f"cos teammate: {name} holds serve.lock without writing its pid")


def serving(name):
    """What `serve` recorded: the profile it serves and its address."""
    return json.loads((state(name) / "serving.json").read_text())


def holder(name):
    try:
        return serving(name).get("profile") or "?"
    except (OSError, ValueError, AttributeError):
        return "?"


def sender_cwd(sender):
    """The cwd of the sender's session on this machine, from `reason-network who`; None when remote or not found.
    A remote session under the same address never hides the local one."""
    who = json.loads(subprocess.run([REASON, "who", "--json"], capture_output=True, text=True, check=True).stdout)
    return next((session.get("cwd") for session in who["sessions"] if session.get("machine") == who["machine"]
                 and sender in (session.get("address"), f"{session.get('address')}@{session.get('machine')}")), None)


def mailbox(name):
    who = json.loads(subprocess.run([REASON, "who", "--json"], capture_output=True, text=True, check=True).stdout)
    return f"{who['person']}/{name}-inbox"


def entries(log):
    return [json.loads(line) for line in log.read_text().splitlines() if line.strip()] if log.exists() else []


def record(log, entry):
    with log.open("a") as f:
        f.write(json.dumps({"time": datetime.now(timezone.utc).strftime(STAMP), **entry}) + "\n")


def handled(log, msg_id):
    return any(e.get("id") == msg_id and e.get("outcome") != "undelivered" for e in entries(log))


def thread(log, sender, reply_to):
    """The session of the answer this message replies to, when that answer went to the same sender within a day."""
    since = (datetime.now(timezone.utc) - timedelta(days=1)).strftime(STAMP)
    return next((e["session"] for e in entries(log) if reply_to and e.get("reply") == reply_to
                 and e.get("from") == sender and e.get("session") and e.get("time", "") > since), None)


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
        done = subprocess.run(
            ["claude", "-p", prompt, "--output-format", "json", "--model", harness["model"], "--effort", harness["effort"],
             *(["--resume", resume] if resume else []), *(["--add-dir", str(scope_dir)] if scope_dir else []),
             f"--append-system-prompt={terms}", "--permission-mode", "dontAsk", "--tools", TOOLS,
             "--strict-mcp-config", *(["--mcp-config", str(home / ".mcp.json")] if (home / ".mcp.json").is_file() else []),
             "--settings", json.dumps({"autoMemoryDirectory": str(home / "memory"),
                                       "permissions": {"allow": ["Edit(./memory/**)"], "deny": denied(home)}})],
            cwd=home, capture_output=True, text=True, timeout=ANSWER_TIMEOUT_S,
        )
    result = json.loads(done.stdout) if done.stdout.strip().startswith("{") else {}
    if done.returncode != 0 or result.get("is_error") or not result.get("result"):
        raise RuntimeError(f"claude -p exit {done.returncode}: {(done.stderr or str(result))[-300:]}")
    return result["result"], result.get("total_cost_usd"), result.get("session_id")


def answer(home, terms, harness, sender, body, resume=None):
    prompt = f"Question from {sender}:\n\n{body}\n\nAnswer it as your role says. Your final message is sent to them verbatim."
    try:
        return run(home, terms, harness, prompt, resume)
    except RuntimeError as err:
        if not resume:
            raise
        print(f"cos teammate: resuming {resume} failed, answering fresh: {err}", file=sys.stderr, flush=True)
        return run(home, terms, harness, prompt)


def send(sender, msg_id, inbox, text):
    return subprocess.run([REASON, "send", sender, "--reply-to", msg_id, "--from", inbox, "-"], input=text,
                          text=True, stdout=subprocess.PIPE)


def allowed(scope_dir, sender):
    """Whether a scoped teammate answers sender: its session is on this machine and in scope. Fails closed."""
    if scope_dir is None:
        return True
    try:
        cwd = sender_cwd(sender)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.CalledProcessError) as e:
        print(f"cos teammate: refusing {sender}: reason-network who failed: {e}", file=sys.stderr, flush=True)
        return False
    try:
        return bool(cwd) and in_scope(scope_dir, cwd)
    except OSError as e:
        # A cwd the loop cannot enter, or no git: refuse rather than end the loop.
        print(f"cos teammate: refusing {sender}: cannot read {cwd}: {e}", file=sys.stderr, flush=True)
        return False


def serve(name):
    try:
        path = locate(name)
    except (profiles.Error, OSError) as e:
        sys.exit(f"cos teammate: {e}")
    contract = CONTRACT.read_text().rstrip("\n")
    address = mailbox(name)
    lock = acquire(name)
    if lock is None:
        sys.exit(f"cos teammate: {name} already serving from {holder(name)}")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    # Written at once, so `cos teammates` lists the loop as soon as `start` sees its lock.
    (state(name) / "serving.json").write_text(json.dumps({"profile": str(path), "address": address}) + "\n")
    log = state(name) / "requests.jsonl"
    inbox = f"{name}-inbox"
    scope_dir = scope(path)
    print(f"cos teammate: serving {path} on {address} to {scope_dir or 'everyone'}", flush=True)
    while True:
        heard = subprocess.run([REASON, "listen", "--as", inbox, "--wait", str(LISTEN_WAIT_S)], capture_output=True, text=True)
        message = parse(heard.stdout)
        if message is None:
            if heard.returncode != 0:
                print(f"cos teammate: listen exit {heard.returncode}: {heard.stderr[-200:]}", file=sys.stderr, flush=True)
                time.sleep(30)
            continue
        msg_id, sender, body, reply_to = message
        if handled(log, msg_id):
            continue
        if not allowed(scope_dir, sender):
            if send(sender, msg_id, inbox, f"REFUSED: {name} serves {scope_dir} only.").returncode:
                print(f"cos teammate: refusal of {msg_id} not sent", file=sys.stderr, flush=True)
            record(log, {"id": msg_id, "from": sender, "outcome": "refused"})
            continue
        if body.startswith("lesson:"):
            record(log, {"id": msg_id, "from": sender, "outcome": "lesson", "lesson": body[len("lesson:"):].strip(),
                         "about": reply_to})
            continue
        began = time.monotonic()
        stopping, version, session = False, None, None
        try:
            # PROFILE.md is read per question, so an edited role needs no restart.
            version = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
            _, terms, harness = role(path)
            reply, cost, session = answer(path.parent, f"{contract}\n\n{terms}", harness, sender, body,
                                          thread(log, sender, reply_to))
            outcome = "answered"
        except BaseException as err:
            stopping = not isinstance(err, Exception)
            why = "it was stopped" if stopping else err
            reply, cost, outcome = f"FAILED: {name} could not answer ({why}). Ask again later.", None, "error"
        sent = send(sender, msg_id, inbox, reply)
        sent_id = re.search(r"^message id (\S+)", sent.stdout, re.M)
        if sent.returncode:
            # Not handled: a redelivery of this id is answered again.
            outcome = "undelivered"
            print(f"cos teammate: reply to {msg_id} not sent: send exit {sent.returncode}", file=sys.stderr, flush=True)
        record(log, {"id": msg_id, "from": sender, "question": " ".join(body.split())[:160], "outcome": outcome,
                     "turnaround_s": round(time.monotonic() - began), "cost_usd": cost, "role": version,
                     "session": session, "reply": sent_id[1] if sent_id and not sent.returncode else None})
        if stopping:
            sys.exit(0)


def tidy(name):
    """One run as the teammate over the lessons since the last tidy, or a MEMORY.md past INDEX_LINES; any cwd."""
    folder = state(name)
    log, cursor = folder / "requests.jsonl", folder / "tidy.json"
    try:
        if not (folder / "serving.json").exists():
            raise profiles.Error(f"{name} has not served on this machine")
        with (folder / "tidy.lock").open("a") as lock:
            # Held from the cursor read to its write: a tidy that overlaps waits, then finds these lessons handled.
            fcntl.flock(lock, fcntl.LOCK_EX)
            path = Path(serving(name)["profile"])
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


def start(name):
    try:
        path = locate(name)
    except (profiles.Error, OSError) as e:
        print(f"cos teammate: {e}", file=sys.stderr)
        return 1
    pid = pid_of(name)
    if pid:
        held = holder(name)
        if held != str(path):
            print(f"cos teammate: {name} already serving from {held} (pid {pid}); stop it first", file=sys.stderr)
            return 1
        print(f"cos teammate: {name} already serving from {held} (pid {pid})")
        return 0
    log = state(name) / "serve.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a") as out:
        # serve locates the same profile from the dir that holds teammates/, a plain dir included.
        child = subprocess.Popen([sys.executable, "-m", "cos.cli", "teammate", "serve", name],
                                 cwd=scope(path) or path.parent,
                                 stdout=out, stderr=out, start_new_session=True)
    for _ in range(50):
        pid = pid_of(name)
        if pid:
            print(f"cos teammate: {name} serving {path} (pid {pid}); log {log}")
            return 0
        if child.poll() is not None:
            break
        time.sleep(0.1)
    print(f"cos teammate: {name} did not start; see {log}", file=sys.stderr)
    return 1


def stop(name):
    pid = pid_of(name)
    if not pid:
        print(f"cos teammate: {name} not running")
        return 0
    group = os.getpgid(pid)
    os.kill(pid, signal.SIGTERM)
    how = "killed after 10 s"
    for _ in range(100):
        if not pid_of(name):
            how = "stopped"
            break
        time.sleep(0.1)
    # Claude's tool processes outlive it in the loop's group: end them however the loop went.
    try:
        if group != os.getpgrp():
            os.killpg(group, signal.SIGKILL)
        else:
            os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    print(f"cos teammate: {name} {how} (pid {pid})")
    return 0


def served():
    """The teammates that have served on this machine: those with a serving.json."""
    root = profiles.state_root() / "teammates"
    return [f.name for f in sorted(root.iterdir()) if profiles.NAME.fullmatch(f.name) and (f / "serving.json").exists()
            ] if root.is_dir() else []


def listing(everyone=False):
    """Each teammate that has served on this machine and serves this cwd (every one with everyone), its scope, and
    whether it serves now; rc 1 when a record is unreadable."""
    found, rc = [], 0
    for name in served():
        try:
            record = serving(name)
            description, _, _ = role(Path(record["profile"]))
            scope_dir = scope(record["profile"])
        except (profiles.Error, OSError, ValueError, KeyError, TypeError) as e:
            print(f"cos teammates: {name}: {e}", file=sys.stderr)
            rc = 1
            continue
        if everyone or in_scope(scope_dir, Path.cwd()):
            found.append({"name": name, "description": description, "address": record.get("address", ""),
                          "profile": record["profile"], "scope": str(scope_dir or "global"),
                          "status": "serving" if pid_of(name) else "down"})
    return found, rc


def report(since=""):
    """Per teammate that has served here, its requests.jsonl entries at or after since, counted; rc 1 when a record
    is unreadable. A lesson takes the role of the answer it replies to, which may predate the window."""
    found, rc = [], 0
    for name in served():
        try:
            profile = Path(serving(name)["profile"])
            log = entries(state(name) / "requests.jsonl")
            memory = profile.parent / "memory"
            notes = {p.name: len(p.read_text().splitlines()) for p in memory.glob("*.md")}
        except (OSError, ValueError, KeyError, TypeError) as e:
            print(f"cos teammates: {name}: {e}", file=sys.stderr)
            rc = 1
            continue
        roles = {e["reply"]: e.get("role") for e in log if e.get("reply")}
        window = [e for e in log if e.get("time", "") >= since]
        asked = [e for e in window if e.get("outcome") in ("answered", "error", "undelivered")]
        answered = [e for e in asked if e["outcome"] == "answered"]
        lessons = [{"time": e.get("time"), "from": e.get("from"), "about": e.get("about"), "text": e.get("lesson"),
                    "role": roles.get(e.get("about"))} for e in window if e.get("outcome") == "lesson"]
        versions = {}
        for version, key in ([(e.get("role"), "requests") for e in asked]
                             + [(e.get("role"), "errors") for e in asked if e["outcome"] == "error"]
                             + [(lesson["role"], "lessons") for lesson in lessons]):
            versions.setdefault(version, {"role": version, "requests": 0, "errors": 0, "lessons": 0})[key] += 1
        cost = round(sum(e.get("cost_usd") or 0 for e in window), 4)
        turnarounds = [e["turnaround_s"] for e in answered if e.get("turnaround_s") is not None]
        found.append({
            "name": name, "profile": str(profile), "status": "serving" if pid_of(name) else "down",
            "requests": len(asked), "answered": len(answered), "errors": sum(e["outcome"] == "error" for e in asked),
            "undelivered": sum(e["outcome"] == "undelivered" for e in asked),
            "refused": sum(e.get("outcome") == "refused" for e in window),
            "senders": len({e.get("from") for e in asked}), "cost_usd": cost,
            "cost_per_answer": round(cost / len(answered), 4) if answered else None,
            "median_s": statistics.median(turnarounds) if turnarounds else None,
            "memory_lines": sum(notes.values()), "index_lines": notes.get("MEMORY.md", 0),
            "versions": list(versions.values()), "lessons": lessons})
    return found, rc
