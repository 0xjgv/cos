import functools
import http.client
import io
import json
import os
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable, List, Literal, NamedTuple, Optional, TypedDict

INGRESS = "http://127.0.0.1:18080"
ADMIN = "http://127.0.0.1:19070"
PORT = 19080


class Error(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def ingress_url():
    return (os.environ.get("COS_RESTATE_INGRESS") or INGRESS).rstrip("/")


def admin_url():
    return (os.environ.get("COS_RESTATE_ADMIN") or ADMIN).rstrip("/")


def deliver_s():
    return int(os.environ.get("COS_DELIVER_S") or 90)


def endpoint(port=PORT):
    return f"http://127.0.0.1:{port}"


class _Deadline:
    """A socket whose every send and read waits only for what is left of one deadline: a socket timeout alone bounds
    each read, so a server that answers a part at a time inside it holds the caller for as long as it likes."""

    def __init__(self, sock, deadline):
        self._sock, self._deadline = sock, deadline

    def _arm(self):
        left = self._deadline - time.monotonic()
        if left <= 0:
            raise socket.timeout("timed out")
        self._sock.settimeout(left)

    def sendall(self, data, *args):
        self._arm()
        return self._sock.sendall(data, *args)

    def recv_into(self, buf, *args):
        self._arm()
        return self._sock.recv_into(buf, *args)

    def makefile(self, mode="r", *args, **kwargs):
        self._sock._io_refs += 1
        return io.BufferedReader(socket.SocketIO(self, "rb"))

    def __getattr__(self, name):
        return getattr(self._sock, name)


def _deadlined(base):
    class Connection(base):
        def __init__(self, *args, deadline, **kwargs):
            super().__init__(*args, **kwargs)
            self._deadline = deadline
            self._create_connection = self._connect

        def _connect(self, address, timeout=None, source_address=None):
            """socket.create_connection, but each address it tries gets what is left of the deadline, not all of it."""
            failed = None
            for family, kind, proto, _, at in socket.getaddrinfo(*address, 0, socket.SOCK_STREAM):
                left = self._deadline - time.monotonic()
                if left <= 0:
                    break
                sock = None
                try:
                    sock = socket.socket(family, kind, proto)
                    sock.settimeout(left)
                    if source_address:
                        sock.bind(source_address)
                    sock.connect(at)
                    return sock
                except OSError as e:
                    failed = e
                    if sock is not None:
                        sock.close()
            raise failed or socket.timeout("timed out")

        def connect(self):
            self.timeout = max(self._deadline - time.monotonic(), 0.001)
            super().connect()
            self.sock = _Deadline(self.sock, self._deadline)
    return Connection


_HTTP, _HTTPS = _deadlined(http.client.HTTPConnection), _deadlined(http.client.HTTPSConnection)


class _HTTPHandler(urllib.request.HTTPHandler):
    def __init__(self, deadline):
        super().__init__()
        self._deadline = deadline

    def http_open(self, req):
        return self.do_open(functools.partial(_HTTP, deadline=self._deadline), req)


class _HTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self, deadline):
        super().__init__()
        self._deadline = deadline

    def https_open(self, req):
        return self.do_open(functools.partial(_HTTPS, deadline=self._deadline), req, context=self._context)


def request(url, body=None, headers=None, method="POST", timeout=5):
    """timeout bounds the whole request, from connect to the last byte of the reply."""
    deadline = time.monotonic() + timeout
    data = None if body is None else json.dumps(body).encode()
    headers = dict(headers or {})
    if data is not None:
        headers["content-type"] = "application/json"
    try:
        with urllib.request.build_opener(_HTTPHandler(deadline), _HTTPSHandler(deadline)).open(
                urllib.request.Request(url, data=data, headers=headers, method=method), timeout=timeout) as done:
            text = done.read().decode()
    except urllib.error.HTTPError as e:
        with e:
            try:
                why = e.read().decode(errors="replace")[:300].strip()
            except (OSError, http.client.HTTPException) as unread:
                why = f"(its body unread: {unread!r})"
        raise Error(f"{method} {url}: HTTP {e.code}: {why}", e.code)
    except (OSError, ValueError, http.client.HTTPException) as e:
        raise Error(f"{method} {url}: {getattr(e, 'reason', None) or e!r}")
    try:
        return json.loads(text) if text.strip() else None
    except ValueError:
        raise Error(f"{method} {url}: not JSON: {text[:300]}")


def target(kind, obj, key, handler):
    return f"{ingress_url()}/restate/{kind}/{obj}/{urllib.parse.quote(key, safe='')}/{handler}"


def send(obj, key, handler, arg=None, idem=None, delay=None, timeout=5):
    url = target("send", obj, key, handler)
    if delay is not None:
        url += f"?delay={int(delay * 1000)}ms"
    return request(url, arg, {"idempotency-key": idem} if idem else None, timeout=timeout)


def call(obj, key, handler, arg=None, idem=None, timeout=30):
    return request(target("call", obj, key, handler), arg, {"idempotency-key": idem} if idem else None,
                   timeout=timeout)


def build(timeout=5):
    url = f"{ingress_url()}/restate/call/Cos/version"
    found = request(url, timeout=timeout)
    if not isinstance(found, dict):
        raise Error(f"POST {url}: no build in {str(found)[:300]}")
    return found


def resolve_awakeable(name, value, timeout=10):
    return request(f"{ingress_url()}/restate/awakeables/{urllib.parse.quote(name, safe='')}/resolve", value,
                   timeout=timeout)


def query(sql, timeout=5):
    found = request(admin_url() + "/query", {"query": sql}, {"accept": "application/json"}, timeout=timeout)
    if not isinstance(found, dict) or not isinstance(found.get("rows"), list):
        raise Error(f"POST {admin_url()}/query: no rows in {str(found)[:300]}")
    return found["rows"]


def lit(text):
    return "'" + text.replace("'", "''") + "'"


KEYS = ("subscribers", "owner", "pending", "ended", "missed", "ready", "decisions", "last", "no_checks", "prs", "acks")


def objects(*names, keys=KEYS):
    quoted = ", ".join(lit(n) for n in names)
    keys = ", ".join(lit(k) for k in keys)
    out = {}
    for row in query("SELECT service_name, service_key, key, value_utf8 FROM state "
                     f"WHERE service_name IN ({quoted}) AND key IN ({keys})"):
        try:
            out.setdefault((row["service_name"], row["service_key"]), {})[row["key"]] = json.loads(row["value_utf8"])
        except (KeyError, TypeError, ValueError):
            continue
    return out


class Push(TypedDict):
    sha: str
    at: int


class Offline(TypedDict):
    why: str
    at: str


class Subscriber(TypedDict):
    owner: str
    conv: str
    address: str
    worktree: str
    via: str
    person: str
    pane: str
    cwd: str
    status: Literal["active", "offline", "declined"]
    since: str
    push: Optional[Push]
    offline: Optional[Offline]


DEFAULTS = {"address": "", "worktree": "", "via": "", "pane": "", "status": "active", "since": "", "push": None,
            "offline": None}
# Delete a rule once `cos durable status` on the orchestrator counts no entry that needs it.
class Upgrade(NamedTuple):
    field: str
    earlier_builds_wrote: str
    read: Callable[[dict], object]


UPGRADES = (
    Upgrade("owner", "none, or a lead's <ledger>/<task>, before 8f4de3c: its conversation", lambda s: s["conv"]),
    Upgrade("person", "none before e05414d: its address's machine, as #137 fixed",
            lambda s: s.get("person") or s["address"].partition("/")[0]),
    Upgrade("cwd", "none before e05414d: its worktree", lambda s: s.get("cwd") or s["worktree"]),
)


def upgrade(raw) -> Subscriber:
    s = {**DEFAULTS, **raw}
    for rule in UPGRADES:
        s[rule.field] = rule.read(s)
    return s


def subscribers(state) -> List[Subscriber]:
    """shortcut: one with no conversation (an earlier build's ledger binding) is dropped; the PR marks
    owner.session_read merges in go with it. Delete it once `cos durable status` on the orchestrator counts none."""
    subs, seen, out = state.get("subscribers"), set(), []
    for s in subs if isinstance(subs, list) else []:
        conv = s.get("conv") if isinstance(s, dict) else None
        if isinstance(conv, str) and conv and conv not in seen:
            seen.add(conv)
            out.append(upgrade(s))
    return out


def walk(subs, owner, tried=(), first=None):
    """The subscribers to offer a wake, in order: each not declined and not tried for it, an offline one too (its
    session may be back), first first, then the owner while active."""
    found = [s for s in subs if s["owner"] not in tried and s["status"] != "declined"]
    return sorted(found, key=lambda s: (s["owner"] != first, not (s["owner"] == owner and s["status"] == "active")))


def watched(subs):
    return any(s.get("via") == "watch" and s.get("status") != "declined" for s in subs)


def timeline(obj, key):
    return f"{admin_url()}/ui/virtual-objects/{obj}/{urllib.parse.quote(key, safe='')}"


def register(uri):
    return request(admin_url() + "/deployments", {"uri": uri, "force": True}, timeout=30)


def deployments():
    found = request(admin_url() + "/deployments", method="GET")
    if not isinstance(found, dict) or not isinstance(found.get("deployments"), list):
        raise Error(f"GET {admin_url()}/deployments: no deployments in {str(found)[:300]}")
    return found["deployments"]


def health(timeout=2):
    request(admin_url() + "/health", method="GET", timeout=timeout)
