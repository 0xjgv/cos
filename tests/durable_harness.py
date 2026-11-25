"""A real restate-server on free ports in a temp dir and a real `cos durable serve` registered with it, with stub
gh, cos-gh and reason-network first on PATH: each logs its arguments to $STUB/<name>.log, prints $STUB/<name>.out
and fails while $STUB/<name>-down exists."""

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
from cos.bin import ingress  # noqa: E402

STUBS = ("gh", "cos-gh", "reason-network")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def python():
    """The command that runs Python with restate-sdk: this one, else uv with pyproject's dependencies."""
    if importlib.util.find_spec("restate"):
        return [sys.executable]
    uv = shutil.which("uv")
    if not uv:
        return None
    deps = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["dependencies"]
    return [uv, "run", "--quiet", "--no-project", "--python", sys.executable,
            *(arg for dep in deps for arg in ("--with", dep)), "python"]


def missing():
    """Why the harness cannot run here, or None."""
    if not shutil.which("restate-server"):
        return "restate-server is not on PATH"
    if not python():
        return "neither restate-sdk nor uv is installed"
    return None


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


def lit(text):
    return "'" + text.replace("'", "''") + "'"


class Harness:
    def __init__(self, env=None):
        self.dir = Path(tempfile.mkdtemp(prefix="cos-durable-"))
        self.stubs, self.bin = self.dir / "stub", self.dir / "bin"
        self.stubs.mkdir()
        self.bin.mkdir()
        for name in STUBS:
            self.stub(name, f'echo "$*" >>"$STUB/{name}.log"\n[ -e "$STUB/{name}-down" ] && exit 1\n'
                            f'cat "$STUB/{name}.out" 2>/dev/null\nexit 0')
        ingress_port, admin_port, node_port, self.port = (free_port() for _ in range(4))
        self.urls = {"COS_RESTATE_INGRESS": f"http://127.0.0.1:{ingress_port}",
                     "COS_RESTATE_ADMIN": f"http://127.0.0.1:{admin_port}"}
        self.env = dict(os.environ, PATH=f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}", STUB=str(self.stubs),
                        REASON_NETWORK=str(self.bin / "reason-network"), COS_STATE=str(self.dir / "state"),
                        COS_POLL_S="1", COS_ACK_S="2", **self.urls, **(env or {}))
        self.patch = mock.patch.dict(os.environ, self.urls)
        self.patch.start()
        self.procs = []
        try:
            self.server = self.spawn("restate", ["restate-server", "--no-logo"], dict(
                self.env, RESTATE_NODE_NAME="cos", RESTATE_BASE_DIR=str(self.dir / "restate"), RESTATE_LISTEN_MODE="tcp",
                RESTATE_BIND_IP="127.0.0.1", RESTATE_BIND_PORT=str(node_port),
                RESTATE_INGRESS__BIND_PORT=str(ingress_port), RESTATE_ADMIN__BIND_PORT=str(admin_port),
                RESTATE_ROCKSDB_TOTAL_MEMORY_SIZE="256 MiB"))
            wait_until(lambda: ingress.health() is None, timeout=30)
            self.start_endpoint()
        except BaseException:
            self.stop()
            raise

    def spawn(self, name, argv, env, cwd=None):
        log = (self.dir / f"{name}.log").open("ab")
        proc = subprocess.Popen(argv, env=env, cwd=cwd or self.dir, stdout=log, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL)
        log.close()
        self.procs.append(proc)
        return proc

    def start_endpoint(self):
        self.endpoint = self.spawn("durable", [*python(), "-m", "cos.cli", "durable", "serve", "--port", str(self.port)],
                                   self.env, cwd=ROOT)
        wait_until(lambda: self.endpoint.poll() is not None or "registered " in self.log("durable"), timeout=120)
        if self.endpoint.poll() is not None:
            raise AssertionError(f"cos durable serve exited {self.endpoint.returncode}:\n{self.log('durable')}")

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

    def done(self, sent):
        """Waits for the invocation a send accepted to complete; returns its sys_invocation row."""
        sql = f"SELECT status, completion_result FROM sys_invocation WHERE id = {lit(sent['invocationId'])}"
        return wait_until(lambda: next((r for r in ingress.query(sql) if r["status"] == "completed"), None))

    def stop(self):
        for proc in reversed(self.procs):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        self.patch.stop()
        shutil.rmtree(self.dir, ignore_errors=True)
