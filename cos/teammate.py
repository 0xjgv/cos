"""Teammates: a repo's teammates/<name>/PROFILE.md, answering mail as a stateless loop behind a Reason mailbox.

`serve` listens on `<person>/<name>-inbox` (a name we pick, so restarts keep it, and Reason holds its mail while
nothing listens) and answers each message with a fresh `claude -p` run in the teammate's directory, so its
`.claude/settings.json` and `.mcp.json` load and its auto-memory lives in `memory/` beside PROFILE.md. Every
question starts with a clean context; anything worth keeping goes into memory.

One loop per name on this machine: `serve` holds an flock on serve.lock for its whole life, so a second `serve`
exits, and the kernel frees the lock however the loop dies. `start` and `stop` are idempotent.
"""
import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from .bin import profiles

CONTRACT = Path(__file__).resolve().parent / "agents" / "teammate.md"
TEMPLATE = CONTRACT.with_name("teammate-profile.md")
REASON = os.environ.get("REASON_NETWORK", str(Path.home() / ".reason/bin/reason-network"))
LISTEN_WAIT_S = 3000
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


def folder(name):
    """teammates/<name> in this repo's main checkout, so every worktree serves one role and one memory."""
    if not profiles.NAME.fullmatch(name):
        raise profiles.Error(f"bad teammate name '{name}': use lowercase letters, digits and -")
    done = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                          capture_output=True, text=True)
    if done.returncode:
        raise profiles.Error("not in a git repo: run it in the teammate's repo")
    return Path(done.stdout.strip()).resolve().parent / "teammates" / name


def locate(name):
    path = folder(name) / "PROFILE.md"
    if not path.is_file():
        raise profiles.Error(f"no {path}")
    role(path)
    return path


def new(name, description, harness):
    """Write teammates/<name>/PROFILE.md from the packaged template, and nothing else."""
    try:
        if not description.strip() or len(description.splitlines()) != 1:
            raise profiles.Error("the description must be one non-empty line")
        home = folder(name)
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
    return attrs["id"], attrs["from"], m["body"].strip()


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


def mailbox(name):
    who = json.loads(subprocess.run([REASON, "who", "--json"], capture_output=True, text=True, check=True).stdout)
    return f"{who['person']}/{name}-inbox"


def handled(log, msg_id):
    if not log.exists():
        return False
    entries = (json.loads(line) for line in log.read_text().splitlines() if line.strip())
    return any(e.get("id") == msg_id and e.get("outcome") != "undelivered" for e in entries)


def answer(home, terms, harness, sender, body):
    prompt = f"Question from {sender}:\n\n{body}\n\nAnswer it as your role says. Your final message is sent to them verbatim."
    run = subprocess.run(
        ["claude", "-p", prompt, "--output-format", "json", "--model", harness["model"], "--effort", harness["effort"],
         f"--append-system-prompt={terms}", "--permission-mode", "dontAsk", "--tools", TOOLS,
         "--strict-mcp-config", *(["--mcp-config", str(home / ".mcp.json")] if (home / ".mcp.json").is_file() else []),
         "--settings", json.dumps({"autoMemoryDirectory": str(home / "memory"),
                                   "permissions": {"allow": ["Edit(./memory/**)"], "deny": SECRETS}})],
        cwd=home, capture_output=True, text=True, timeout=ANSWER_TIMEOUT_S,
    )
    result = json.loads(run.stdout) if run.stdout.strip().startswith("{") else {}
    if run.returncode != 0 or result.get("is_error") or not result.get("result"):
        raise RuntimeError(f"claude -p exit {run.returncode}: {(run.stderr or str(result))[-300:]}")
    return result["result"], result.get("total_cost_usd")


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
    print(f"cos teammate: serving {path} on {address}", flush=True)
    while True:
        heard = subprocess.run([REASON, "listen", "--as", inbox, "--wait", str(LISTEN_WAIT_S)], capture_output=True, text=True)
        message = parse(heard.stdout)
        if message is None:
            if heard.returncode != 0:
                print(f"cos teammate: listen exit {heard.returncode}: {heard.stderr[-200:]}", file=sys.stderr, flush=True)
                time.sleep(30)
            continue
        msg_id, sender, body = message
        if handled(log, msg_id):
            continue
        began = time.monotonic()
        stopping = False
        try:
            # PROFILE.md is read per question, so an edited role needs no restart.
            _, terms, harness = role(path)
            reply, cost = answer(path.parent, f"{contract}\n\n{terms}", harness, sender, body)
            outcome = "answered"
        except BaseException as err:
            stopping = not isinstance(err, Exception)
            why = "it was stopped" if stopping else err
            reply, cost, outcome = f"FAILED: {name} could not answer ({why}). Ask again later.", None, "error"
        sent = subprocess.run([REASON, "send", sender, "--reply-to", msg_id, "--from", inbox, "-"], input=reply, text=True)
        if sent.returncode:
            # Not handled: a redelivery of this id is answered again.
            outcome = "undelivered"
            print(f"cos teammate: reply to {msg_id} not sent: send exit {sent.returncode}", file=sys.stderr, flush=True)
        entry = {
            "time": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "id": msg_id, "from": sender,
            "question": " ".join(body.split())[:160], "outcome": outcome,
            "turnaround_s": round(time.monotonic() - began), "cost_usd": cost,
        }
        with log.open("a") as f:
            f.write(json.dumps(entry) + "\n")
        if stopping:
            sys.exit(0)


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
        child = subprocess.Popen([sys.executable, "-m", "cos.cli", "teammate", "serve", name], cwd=path.parent,
                                 stdout=out, stderr=out, start_new_session=True)
    for _ in range(50):
        pid = pid_of(name)
        if pid:
            print(f"cos teammate: {name} serving (pid {pid}); log {log}")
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


def listing():
    """Each teammate that has served on this machine, and whether it serves now; rc 1 when a record is unreadable."""
    found, rc = [], 0
    root = profiles.state_root() / "teammates"
    for folder in sorted(root.iterdir()) if root.is_dir() else ():
        name = folder.name
        if not profiles.NAME.fullmatch(name) or not (folder / "serving.json").exists():
            continue
        try:
            record = serving(name)
            description, _, _ = role(Path(record["profile"]))
        except (profiles.Error, OSError, ValueError, KeyError, TypeError) as e:
            print(f"cos teammates: {name}: {e}", file=sys.stderr)
            rc = 1
            continue
        found.append({"name": name, "description": description, "address": record.get("address", ""),
                      "profile": record["profile"], "status": "serving" if pid_of(name) else "down"})
    return found, rc
