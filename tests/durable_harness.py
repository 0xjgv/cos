import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cos.bin import ingress
from cos.bin.ingress import lit
import reaper

# rex and rex-agents too: the endpoint's effects open, read and resume real panes otherwise. On 2026-11-28 a run
# over a copied ledger resumed a real lead through the unstubbed rex-agents.
STUBS = ("gh", "cos-gh", "rex", "rex-agents")
# reason-network as one team's Reason and each machine's `cos teammate host`, from files in the stub directory:
# who-<id>.json the conversation's live session, on the machine of its person (a who read for it here, on the
# orchestrator me, finds it only when that person is me, as Reason resolves a session only on its own machine);
# resume-<id> a gone one that resumes; reply-<id> a reply result that wins (none: no reply; other-id: a delivered
# reply naming another request's id; not-json: a body that is no JSON); who-down every who read failing (deliver:
# unknown); fail-<to> and slow-<to> a send to <to> failing or taking 3 s; close-<id> and close_idle-<id> the reply to
# that close request, "<result>: <why>" (none: delivered). A deliver request to <person>/cos-actions goes to
# deliver.jsonl with its reply and the time it came, and the reply resolves the awakeable the request names at the
# ingress the file ingress names; the rest is logged to reason-network.log. The stub directory is baked in:
# effects.as_reason strips the environment.
REASON = r"""#!/usr/bin/env python3
import json, pathlib, os, sys, time, urllib.request
d, args = pathlib.Path(STUB), sys.argv[1:]
on = lambda name: (d / name).exists()
me = (d / "person").read_text() if on("person") else "me"
cmd = args[0] if args else ""
def log(line):
    with (d / "reason-network.log").open("a") as f:
        f.write(line + "\n")
def send(to, line):
    log(line)
    if on("slow-" + to.replace("/", "_")):
        time.sleep(3)
    return not on("fail-" + to.replace("/", "_"))
def arrive(to, text):
    with (d / "sessions.jsonl").open("a") as f:
        f.write(json.dumps({"to": to, "text": text}) + "\n")
if cmd == "send" and args[1].endswith("/cos-actions") and on("host-" + args[1].split("/")[0]):
    log(" ".join(args))
    inbox = pathlib.Path((d / ("host-" + args[1].split("/")[0])).read_text()) / "inbox-cos-actions"
    inbox.mkdir(exist_ok=True)
    for i in range(2 if on("twice-" + args[1].replace("/", "_")) else 1):
        tmp = inbox / f".{time.time_ns()}-{i}"
        tmp.write_text(json.dumps({"from": me + "/terminal", "body": args[-1]}))
        tmp.rename(inbox / (tmp.name[1:] + ".json"))
    sys.exit(0)
if cmd == "send" and args[1].endswith("/cos-actions"):
    to, req = args[1], json.loads(args[-1])
    native = req["conv"].split(":", 1)[1]
    who = d / f"who-{native}.json"
    live = json.loads(who.read_text()) if who.exists() else None
    kind = next((k for k in ("close", "close_idle") if k in req), None)
    if kind:
        text = (d / f"{kind}-{native}").read_text().strip() if on(f"{kind}-{native}") else "delivered"
        result, _, why = text.partition(": ")
        why = why or "the stub closes nothing"
    elif on(f"reply-{native}"):
        result, why = (d / f"reply-{native}").read_text().strip(), "the reply file"
    elif on("who-down"):
        result, why = "unknown", "Rex or Reason could not be read here"
    elif live and live.get("person") == to.split("/")[0]:
        address = live["sessions"][0]["address"]
        sent = send(address, f"send {address} {req['packet']}")
        if sent:
            arrive(address, req["packet"])
        result, why = ("delivered", f"sent to {address}") if sent else ("failed", "send failed")
    elif live:
        result, why = "failed", "a live Reason session, but not here"
    elif req["resume"] and on(f"resume-{native}"):
        result, why = "resumed", "claude --resume"
    else:
        result, why = "failed", "no transcript here"
    reply = {"id": req["id"], "result": result, "why": why}
    if result == "other-id":
        reply.update(id="other", result="delivered")
    with (d / "deliver.jsonl").open("a") as f:
        f.write(json.dumps({"to": to, "args": args[:-1], "request": req, "reply": reply, "at": time.time()}) + "\n")
    if result != "none":
        urllib.request.urlopen(urllib.request.Request(
            f"{(d / 'ingress').read_text()}/restate/awakeables/{req['reply']}/resolve",
            b"nope" if result == "not-json" else json.dumps(reply).encode(),
            {"content-type": "application/json"}), timeout=10).close()
    sys.exit(0)
if cmd == "send":
    to = args[2] if args[1] == "--fyi" else args[1]
    sent = send(to, " ".join(args))
    if sent and to != "--notify":
        arrive(to, args[-1])
    sys.exit(0 if sent else 1)
log(" ".join(args))
if cmd == "listen":
    inbox, parent = d / ("inbox-" + args[args.index("--as") + 1]), os.getppid()
    until = time.monotonic() + float(args[args.index("--wait") + 1])
    while os.getppid() == parent and time.monotonic() < until:
        for m in sorted(inbox.glob("*.json")):
            msg = json.loads(m.read_text())
            m.unlink()
            print(f'<reason-message from="{msg["from"]}" agent="cli" repo="r" id="{m.stem}">\n{msg["body"]}\n</reason-message>')
            sys.exit(0)
        time.sleep(0.05)
if cmd == "team":
    print((d / "team.json").read_text())
if cmd == "who":
    if on("who-down"):
        sys.exit(1)
    f = d / f"who-{os.environ.get('CLAUDE_CODE_SESSION_ID', '')}.json"
    here = f.exists() and json.loads(f.read_text()).get("person") == me
    print(f.read_text() if here else json.dumps({"person": me, "sessions": []}))
sys.exit(0)
"""
REX = r"""#!/usr/bin/env python3
import json, pathlib, subprocess, sys
d, args = pathlib.Path(STUB), sys.argv[1:]
if args[:1] == ["--autostart=false"]:
    args = args[3:] if args[1:3] == ["--timeout", "8s"] else args[1:]
pane = lambda block: d / f"pane-{block.split(':', 1)[-1]}.json"
if args[:2] == ["session", "inspect"]:
    if not pane(args[2]).exists():
        sys.exit(print(f'Error: session target "{args[2]}" not found', file=sys.stderr) or 3)
    print(json.dumps({"session_id": "session:p"}))
elif args[:2] == ["block", "call"]:
    print(json.dumps(json.loads(pane(args[args.index("-b") + 1]).read_text())[args[-1]]))
elif args[:2] == ["ls", "--json"]:
    print(json.dumps({"sessions": []}))
elif args[:1] in (["new"], ["run"]):
    subprocess.run(args[args.index("--") + 1:], check=True)
    print(json.dumps({"session_id": "session:new"}))
else:
    sys.exit(print(f"stub rex: {args}", file=sys.stderr) or 1)
"""
CLAUDE = r"""#!/usr/bin/env python3
import json, pathlib, sys
args = sys.argv[1:]
with (pathlib.Path(STUB) / "sessions.jsonl").open("a") as f:
    f.write(json.dumps({"to": " ".join(["claude", *args[:args.index("--")]]), "text": args[-1]}) + "\n")
"""
LOGGED = r"""#!/usr/bin/env python3
import pathlib, sys
with (pathlib.Path(STUB) / (pathlib.Path(sys.argv[0]).name + ".log")).open("a") as f:
    f.write(" ".join(sys.argv[1:]) + "\n")
"""


def script(path, text, stubs):
    path.write_text(text.replace("STUB", repr(str(stubs)), 1))
    path.chmod(0o755)


def arrived(stubs):
    try:
        return [(r["to"], r["text"]) for r in map(json.loads, (stubs / "sessions.jsonl").read_text().splitlines())]
    except OSError:
        return []


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def python_argv():
    if importlib.util.find_spec("restate"):
        return [sys.executable]
    uv = shutil.which("uv")
    if not uv:
        return None
    deps = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["dependencies"]
    return [uv, "run", "--quiet", "--no-project", "--python", sys.executable,
            *(arg for dep in deps for arg in ("--with", dep)), "python"]


def skip_reason():
    """Why the durable tests cannot run here, else None; CI sets COS_REQUIRE_DURABLE=1, so a reason raises there."""
    if not shutil.which("restate-server"):
        reason = "restate-server is not on PATH"
    elif not python_argv():
        reason = "neither restate-sdk nor uv is installed"
    else:
        return None
    if os.environ.get("COS_REQUIRE_DURABLE") == "1":
        raise RuntimeError(f"COS_REQUIRE_DURABLE=1, but {reason}")
    return reason


def wait_until(pred, timeout=15, every=0.1):
    deadline = time.monotonic() + timeout
    while True:
        try:
            got = pred()
        except ingress.Error:
            got = None
        if got:
            return got
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out after {timeout}s waiting for {pred}")
        time.sleep(every)


class Exited(AssertionError):
    """restate-server or the endpoint exited while the harness waited on it."""


class Harness:
    def __init__(self, env=None):
        self.dir = Path(tempfile.mkdtemp(prefix="cos-durable-"))
        self.stubs, self.bin = self.dir / "stub", self.dir / "bin"
        self.stubs.mkdir()
        self.bin.mkdir()
        for name in STUBS:
            self.stub(name, f'echo "$*" >>"$STUB/{name}.log"\n[ -e "$STUB/{name}-down" ] && exit 1\n'
                            f'cat "$STUB/{name}.out" 2>/dev/null\nexit 0')
        script(self.bin / "reason-network", REASON, self.stubs)
        self.procs, self.reaper = [], reaper.start()
        self.patch = mock.patch.dict(os.environ)
        self.patch.start()
        try:
            self.start(env)
        except BaseException:
            self.stop()
            raise

    def start(self, env, attempts=3):
        """A parallel run can take a port free_port picked; its server then exits at once, so retry on fresh ports."""
        exits = []
        for _ in range(attempts):
            ingress_port, admin_port, node_port, self.port = (free_port() for _ in range(4))
            self.urls = {"COS_RESTATE_INGRESS": f"http://127.0.0.1:{ingress_port}",
                         "COS_RESTATE_ADMIN": f"http://127.0.0.1:{admin_port}"}
            os.environ.update(self.urls)
            (self.stubs / "ingress").write_text(self.urls["COS_RESTATE_INGRESS"])
            self.env = dict({k: v for k, v in os.environ.items() if k != "LEDGER_DIR"},
                            PATH=f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}", STUB=str(self.stubs),
                            REASON_NETWORK=str(self.bin / "reason-network"), COS_STATE=str(self.dir / "state"),
                            **{"COS_POLL_S": "1", "COS_ACK_S": "2", **self.urls, **(env or {})})
            self.endpoint = None
            self.server = self.spawn("restate", ["restate-server", "--no-logo"], dict(
                self.env, RESTATE_NODE_NAME="cos", RESTATE_BASE_DIR=str(self.dir / "restate"), RESTATE_LISTEN_MODE="tcp",
                RESTATE_BIND_IP="127.0.0.1", RESTATE_BIND_PORT=str(node_port),
                RESTATE_INGRESS__BIND_PORT=str(ingress_port), RESTATE_ADMIN__BIND_PORT=str(admin_port),
                RESTATE_ROCKSDB_TOTAL_MEMORY_SIZE="256 MiB"))
            try:
                # /health answers before every partition runs, and an admin query fails until each does ("node lookup
                # for partition 5 failed", "partition 8 doesn't exist on this node"); a scan of all of them succeeds
                # only once they run.
                wait_until(lambda: self.running() and ingress.query("SELECT count(*) AS n FROM state") is not None,
                           timeout=30)
                self.start_endpoint()
                return
            except Exited as e:
                # macOS and glibc say "Address already in use"; CI's musl restate-server says "Address in use".
                if not any(s in str(e).lower() for s in ("address already in use", "address in use")):
                    raise
                exits.append(str(e))
                self.end()
                shutil.rmtree(self.dir / "restate", ignore_errors=True)
                for name in ("restate", "durable"):
                    (self.dir / f"{name}.log").unlink(missing_ok=True)
        raise AssertionError(f"no start in {attempts} attempts, each on fresh ports:\n" + "\n".join(exits))

    def running(self):
        servers = (("restate-server", "restate", self.server), ("cos durable serve", "durable", self.endpoint))
        for name, log, proc in servers:
            if proc is not None and proc.poll() is not None:
                raise Exited(f"{name} exited {proc.returncode}:\n{self.log(log)}")
        return True

    def spawn(self, name, argv, env, cwd=None):
        log = (self.dir / f"{name}.log").open("ab")
        proc = subprocess.Popen(argv, env=env, cwd=cwd or self.dir, stdout=log, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, process_group=self.reaper.pid)
        log.close()
        self.procs.append(proc)
        return proc

    def start_endpoint(self):
        self.endpoint = self.spawn("durable", [*python_argv(), "-m", "cos.cli", "durable", "serve", "--port", str(self.port)],
                                   self.env, cwd=ROOT)
        wait_until(lambda: self.running() and "registered " in self.log("durable"), timeout=120)

    def restart_endpoint(self):
        self.endpoint.terminate()
        self.endpoint.wait(10)
        (self.dir / "durable.log").write_text("")
        self.start_endpoint()

    def log(self, name):
        try:
            return (self.dir / f"{name}.log").read_text()
        except OSError:
            return ""

    def stub(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)

    def send(self, obj, key, handler, arg=None, idem=None):
        return ingress.send(obj, key, handler, arg, idem)

    def call(self, obj, key, handler, arg=None, idem=None):
        return ingress.call(obj, key, handler, arg, idem)

    def state(self, obj, key):
        rows = ingress.query(f"SELECT key, value_utf8 FROM state WHERE service_name = {lit(obj)} "
                             f"AND service_key = {lit(key)}")
        return {row["key"]: json.loads(row["value_utf8"]) for row in rows}

    def invocations(self, target):
        return ingress.query(f"SELECT id, target, status, completion_result FROM sys_invocation "
                             f"WHERE target LIKE {lit(target + '%')}")

    def wait_completed(self, sent):
        sql = (f"SELECT status, completion_result, completion_failure FROM sys_invocation "
               f"WHERE id = {lit(sent['invocationId'])}")
        return wait_until(lambda: next((r for r in ingress.query(sql) if r["status"] == "completed"), None))

    def wait_undelayed(self, prefix, services=("PR", "Owner")):
        roots = ingress.query(f"SELECT id FROM sys_invocation WHERE target LIKE {lit(prefix + '%')} "
                              "AND status != 'scheduled'")
        todo, seen = [r["id"] for r in roots], set()
        while todo:
            inv = todo.pop()
            if inv in seen:
                continue
            seen.add(inv)
            sql = f"SELECT status FROM sys_invocation WHERE id = {lit(inv)}"
            wait_until(lambda: [r for r in ingress.query(sql) if r["status"] == "completed"])
            for row in ingress.query(f"SELECT entry_lite_json FROM sys_journal WHERE id = {lit(inv)} "
                                     "AND entry_type = 'Command: OneWayCall'"):
                call = json.loads(row["entry_lite_json"])["Command"]["OneWayCall"]
                target = call["invocation_target"].get("VirtualObject") or {}
                if not call.get("invoke_time") and target.get("name") in services:
                    todo.append(call["invocation_id"])

    def end(self):
        for proc in reversed(self.procs):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        self.procs.clear()

    def stop(self):
        self.end()
        reaper.stop(self.reaper)
        self.patch.stop()
        shutil.rmtree(self.dir, ignore_errors=True)


class Machine:
    def __init__(self, h, person, machine="laptop"):
        root = h.dir / person
        self.stubs, self.home, self.cwd = root / "stub", root / "home", root / "wt"
        bin_dir, state = root / "bin", root / "state"
        for d in (self.stubs, self.home, self.cwd, bin_dir, state):
            d.mkdir(parents=True)
        for cmd, text in (("reason-network", REASON), ("rex", REX), ("claude", CLAUDE), ("rex-agents", LOGGED)):
            script(bin_dir / cmd, text, self.stubs)
        (self.stubs / "person").write_text(person)
        (self.stubs / "team.json").write_text(json.dumps({"machine": machine, "members": []}))
        (state / "machine.json").write_text(json.dumps({"reason": machine, "person": person, "rex": None,
                                                        "orchestrator": "me"}))
        self.env = {"PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}", "HOME": str(self.home),
                    "XDG_STATE_HOME": str(root / "xdg"), "COS_STATE": str(state),
                    "REASON_NETWORK": str(bin_dir / "reason-network"), **h.urls}
        host = h.spawn(f"host-{person}", [sys.executable, "-m", "cos.cli", "teammate", "host"], self.env, cwd=ROOT)
        log = self.stubs / "reason-network.log"
        # Ends at the host's first listen or its exit; as start_endpoint's, the deadline only bounds a hang: on a loaded
        # machine the host can take over 15 s to start.
        wait_until(lambda: host.poll() is not None or log.exists() and "listen --as cos-actions" in log.read_text(),
                   timeout=120)
        if host.poll() is not None:
            raise AssertionError(f"cos teammate host exited {host.returncode}:\n{h.log(f'host-{person}')}")
        (h.stubs / f"host-{person}").write_text(str(self.stubs))
        self.hands_each_request_twice = f"twice-{person}_cos-actions"

    def rex_shows(self, block, pane):
        (self.stubs / f"pane-{block}.json").write_text(json.dumps(pane))
