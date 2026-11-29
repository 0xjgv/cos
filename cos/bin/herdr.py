"""Herdr's Unix-socket API for cos-managed terminals and wakes."""
import hashlib
import json
import os
import re
import socket
import sqlite3
import subprocess
import time
from contextlib import closing, contextmanager
from pathlib import Path

if __package__:
    from .identities import conversation
else:
    from identities import conversation

CORE_ID = re.compile(r"[0-9a-f]{32}")
TERMINAL_ID = re.compile(r"t[1-9][0123456789bcdfghjkmnpqrstvwxyz]*")
NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,31}")
LAUNCH = re.compile(r"[0-9a-f]{32}")
HC_LOCATION = {"hc_name": NAME, "hc_terminal": TERMINAL_ID, "hc_machine": CORE_ID, "hc_launch": LAUNCH}
SESSION = re.compile(r'[^\x00-\x1f\x7f/\\:*?"<>|]+')
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
GONE = ("not_found", "finished", "identity")
READ_S = 5
SEND_S = 75
FOREGROUND_SETTLE_S = 0.55
MAX_REPLY = 16 * 1024 * 1024
KEEP_S = 8 * 86400
HARNESSES = {"claude-code": "claude", "codex": "codex"}


class HerdrError(Exception):
    def __init__(self, kind, message, *, rpc_message=None):
        self.kind = kind
        self.rpc_message = rpc_message
        super().__init__(message)


def valid_hc_location(location):
    return all(isinstance(location.get(field), str) and pattern.fullmatch(location[field])
               for field, pattern in HC_LOCATION.items()) and not TERMINAL_ID.fullmatch(location["hc_name"])


def socket_path():
    """Upstream's Unix default. Set HC_SOCKET when using a custom socket in config.toml."""
    if os.environ.get("HC_SOCKET"):
        return Path(os.environ["HC_SOCKET"]).absolute()
    session = (os.environ.get("HC_SESSION") or "").strip() or "default"
    if session in (".", "..") or not SESSION.fullmatch(session):
        raise HerdrError("config", "invalid HC_SESSION")
    runtime = Path(f"/run/user/{os.getuid()}")
    if os.environ.get("XDG_RUNTIME_DIR"):
        runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    elif not runtime.is_dir():
        state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
        return (state / "herdr-core" / session / f"{session}.sock").absolute()
    return (runtime / "herdr-core" / f"{session}.sock").absolute()


def hc_env():
    """Environment for an hc process that needs the same endpoint as the socket client."""
    return dict(os.environ, HC_SOCKET=str(socket_path()))


@contextmanager
def client():
    """One plain JSON-RPC connection. Connecting directly never starts a core."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        try:
            conn.settimeout(READ_S)
            conn.connect(str(socket_path()))
        except OSError as exc:
            raise HerdrError("unavailable", f"Herdr core could not be reached: {exc}") from exc
        with conn.makefile("rb") as reader:
            seq = 0

            def call(method, *, timeout=READ_S, **params):
                nonlocal seq
                seq += 1
                req = {"jsonrpc": "2.0", "id": seq, "method": method, "params": params}
                conn.settimeout(timeout)
                try:
                    conn.sendall(json.dumps(req).encode() + b"\n")
                    raw = reader.readline(MAX_REPLY + 1)
                    reply = json.loads(raw) if len(raw) <= MAX_REPLY and raw.endswith(b"\n") else None
                except (OSError, ValueError) as exc:
                    raise HerdrError("unavailable", f"Herdr {method} did not answer") from exc
                if not isinstance(reply, dict) or reply.get("id") != seq or reply.get("jsonrpc") != "2.0":
                    raise HerdrError("unavailable", f"Herdr {method} returned no matching reply")
                if isinstance(reply.get("result"), dict):
                    return reply["result"]
                error = reply.get("error")
                data = error.get("data") if isinstance(error, dict) else None
                kind = data.get("kind") if isinstance(data, dict) else None
                if isinstance(kind, str):
                    raise HerdrError(kind, f"Herdr {method}: {kind}", rpc_message=error.get("message"))
                raise HerdrError("unavailable", f"Herdr {method} returned an invalid reply")

            yield call


def rpc(method, *, timeout=READ_S, **params):
    with client() as call:
        return call(method, timeout=timeout, **params)


def _core(call):
    info = call("server.status").get("core")
    key = info.get("id") if isinstance(info, dict) else None
    if not isinstance(key, str) or not CORE_ID.fullmatch(key):
        raise HerdrError("unavailable", "Herdr returned no core ID")
    return info


def core_id(*, call=None):
    if call is not None:
        return _core(call)["id"]
    with client() as call:
        return _core(call)["id"]


def _address(call, machine, terminal):
    if not isinstance(machine, str) or not CORE_ID.fullmatch(machine) \
            or not isinstance(terminal, str) or not TERMINAL_ID.fullmatch(terminal):
        raise HerdrError("invalid_params", "invalid Herdr core or terminal ID")
    local = _core(call)
    if machine == local["id"]:
        return terminal
    if machine == local.get("name"):
        raise HerdrError("machine_unknown", f"Herdr core ID {machine} conflicts with this core's name")
    machines = call("machine.list").get("machines")
    if not isinstance(machines, list):
        raise HerdrError("unavailable", "Herdr returned no machine list")
    if any(isinstance(row, dict) and row.get("name") == machine and row.get("id") != machine for row in machines):
        raise HerdrError("machine_unknown", f"Herdr core ID {machine} conflicts with another machine's name")
    if not any(isinstance(row, dict) and row.get("id") == machine and row.get("state") == "connected"
               for row in machines):
        raise HerdrError("machine_unknown", f"Herdr core {machine} is not connected")
    return f"{machine}/{terminal}"


def terminal_address(core, terminal, *, call=None):
    """Resolve a connected terminal using the permanent core ID rather than its renameable alias."""
    if call is not None:
        return _address(call, core, terminal)
    with client() as call:
        return _address(call, core, terminal)


def _bound_terminal(call, request, *, local=False, label=False):
    native = conversation(request.get("conv"))
    if not native or not valid_hc_location(request):
        raise HerdrError("invalid_params", "invalid Herdr name, launch or conversation")
    name, launch = request["hc_name"], request["hc_launch"]
    terminal = request.get("hc_terminal")
    if local and request["hc_machine"] != core_id(call=call):
        raise HerdrError("identity", "a hook can only label its local Herdr terminal")
    address = terminal if local else _address(call, request["hc_machine"], terminal)
    row = call("terminal.get", terminal=address)
    if row.get("state") == "finished":
        raise HerdrError("finished", f"Herdr terminal {address} has finished")
    if row.get("state") != "live":
        raise HerdrError("unavailable", f"Herdr terminal {address} has no live status")
    labels, observed = row.get("labels"), row.get("address")
    if not isinstance(labels, dict) or not isinstance(observed, str):
        raise HerdrError("unavailable", f"Herdr terminal {address} has no identity record")
    parts = observed.split("/")
    if parts[-1] != terminal or len(parts) != (2 if "/" in address else 1) \
            or row.get("name") != name or labels.get("cos.launch") != launch \
            or (not label and labels.get("cos.conv") != request["conv"]):
        raise HerdrError("identity", f"Herdr terminal {address} does not match its registered conversation")
    if row.get("keep") is not False:
        raise HerdrError("identity", f"Herdr terminal {address} can restart as a shell")
    return address, row, native[1]


def _root_caller(pid):
    """Whether the hook descends from the terminal's harness without another harness in between."""
    try:
        result = subprocess.run(["/bin/ps", "-ax", "-o", "pid=,ppid=,comm="], check=True,
                                capture_output=True, text=True, timeout=2)
        rows = (line.split(None, 2) for line in result.stdout.splitlines())
        processes = {int(row[0]): (int(row[1]), Path(row[2]).name) for row in rows if len(row) == 3}
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise HerdrError("unavailable", "Herdr could not verify the hook's process ancestry") from exc
    seen = set()
    current = os.getppid()
    while current != pid and current in processes and current not in seen:
        seen.add(current)
        current, comm = processes[current]
        if comm in HARNESSES.values():
            return False
    return current == pid


def label_conversation(route, conv, *, session_start=False):
    """Record the harness hook's conversation on its current cos-managed terminal."""
    with client() as call:
        request = dict(route, conv=conv)
        address, row, kind = _bound_terminal(call, request, local=True, label=True)
        try:
            _foreground_agent(address, row, kind)
        except HerdrError:
            if not session_start:
                raise
            # SessionStart can run before the first foreground sample after exec.
            time.sleep(FOREGROUND_SETTLE_S)
            address, row, kind = _bound_terminal(call, request, local=True, label=True)
            _foreground_agent(address, row, kind)
        previous = row["labels"].get("cos.conv")
        if previous == conv:
            return
        if previous and not session_start:
            raise HerdrError("identity", f"Herdr terminal {address} already has another conversation")
        if not _root_caller(row["pid"]):
            raise HerdrError("identity", f"this hook does not belong to the root agent at Herdr terminal {address}")
        call("terminal.label", terminal=address, labels={"cos.conv": conv})


def read_terminal(request, *, call=None):
    """Read a live terminal bound to this conversation. The returned address uses Herdr's display alias."""
    if call is None:
        with client() as call:
            return read_terminal(request, call=call)
    address, row, _ = _bound_terminal(call, request)
    return dict(row, routed_address=address)


def _foreground_agent(address, row, kind):
    foreground = row.get("foreground")
    expected = HARNESSES[kind]
    if not isinstance(foreground, dict) or not isinstance(row.get("pid"), int) \
            or row["pid"] != foreground.get("pid"):
        raise HerdrError("unavailable", f"Herdr terminal {address} has no verified foreground agent")
    argv = foreground.get("argv")
    commands = (foreground.get("name"), argv[0] if isinstance(argv, list) and argv else None)
    if not any(isinstance(cmd, str) and Path(cmd).name == expected for cmd in commands):
        raise HerdrError("unavailable", f"Herdr terminal {address} is not running {expected} in the foreground")


def _send(request):
    # PR comments and check logs may contain terminal escapes. Send their visible spelling with the text.
    packet = CONTROL.sub(lambda m: repr(m[0])[1:-1], request["packet"])
    try:
        with client() as call:
            address, row, kind = _bound_terminal(call, request)
            _foreground_agent(address, row, kind)
            status = row.get("status")
            state = status.get("state") if isinstance(status, dict) else None
            if state not in ("idle", "done", "working"):
                raise HerdrError("unavailable", f"Herdr terminal {address} is not ready for a message ({state})")
            # Herdr validates idle/working atomically before typing. Its send guard has no done option.
            guard = {"if": state} if state != "done" else {}
            sent = call("terminal.send", terminal=address, text=packet, timeout=SEND_S, **guard)
    except HerdrError as exc:
        return ("failed" if exc.kind in (*GONE, "invalid_params") else "unknown"), str(exc), exc.kind
    if type(sent.get("turn")) is not int:
        return "unknown", f"Herdr did not confirm sending to {address}", None
    why = f"sent to {address}"
    if sent.get("started") is not True:
        why += ". Herdr did not observe a new agent turn"
    return "delivered", why, None


def _receipt_path():
    # Import here because claim's hook also uses Herdr to bind a conversation.
    if __package__:
        from .claim import state_root
    else:
        from claim import state_root
    return Path(state_root()) / "hc-deliveries.sqlite3"


def _reserve_receipt(db, key, fingerprint):
    """Commit ownership of the send before it can reach the terminal."""
    with db:
        db.execute("CREATE TABLE IF NOT EXISTS receipt (id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, "
                   "at INTEGER NOT NULL, result TEXT, why TEXT, kind TEXT)")
        now = int(time.time())
        db.execute("DELETE FROM receipt WHERE at < ?", (now - KEEP_S,))
        change = db.execute("INSERT OR IGNORE INTO receipt (id, fingerprint, at) VALUES (?, ?, ?)",
                            (key, fingerprint, now))
        if change.rowcount == 1:
            return None
        return db.execute("SELECT fingerprint, result, why, kind FROM receipt WHERE id = ?", (key,)).fetchone()


def once(request, action, *, operation):
    """Return the receipt for a send or resume even when Restate replays the step."""
    key, packet = request.get("id"), request.get("packet")
    result, why = "failed", "Herdr delivery needs a request ID and message"
    kind = None
    if isinstance(key, str) and key and isinstance(packet, str) and packet.strip():
        receipt = f"{operation}:{key}"
        fields = ("hc_machine", "hc_terminal", "hc_name", "hc_launch", "conv", "packet")
        fingerprint = hashlib.sha256(json.dumps([request.get(field) for field in fields]).encode()).hexdigest()
        try:
            db_path = _receipt_path()
            db_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            db_path.touch(mode=0o600)
            with closing(sqlite3.connect(db_path, timeout=READ_S)) as db:
                prior = _reserve_receipt(db, receipt, fingerprint)
                if prior is None:
                    result, why, kind = action(request)
                    with db:
                        db.execute("UPDATE receipt SET result = ?, why = ?, kind = ? WHERE id = ?",
                                   (result, why, kind, receipt))
                elif prior[0] != fingerprint:
                    result, why = "failed", "Herdr request ID has a different destination or message"
                else:
                    result, why, kind = prior[1:] if prior[1] else (
                        "unknown", "a previous Herdr send reserved this request", None)
        except (OSError, sqlite3.Error) as exc:
            result, why = "unknown", f"Herdr delivery receipt unavailable: {exc}"
            kind = None
    reply = {"id": key, "result": result, "why": why}
    return dict(reply, kind=kind) if kind else reply


def deliver_hc(request):
    """Deliver to the bound terminal once per request ID."""
    return once(request, _send, operation="send")
