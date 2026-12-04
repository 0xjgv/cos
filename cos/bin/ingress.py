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


def ack_s():
    """The ack delay, in seconds: COS_ACK_S, else COS_ACK_MIN minutes (15)."""
    try:
        seconds = os.environ.get("COS_ACK_S")
        return float(seconds) if seconds else 60 * int(os.environ.get("COS_ACK_MIN") or 15)
    except ValueError:
        return 15 * 60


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


# What an earlier build kept the wakes in: wakes_of() builds the records from it, and the PR's next handler clears it.
# Delete them once `cos durable status` on the orchestrator counts no PR that holds one.
LEGACY = ("delivered", "backoff", "missed", "pending", "wake")
KEYS = ("subscribers", "owner", "wakes", "ended", "ready", "decisions", "last", "prs", "acks", *LEGACY)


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


# A PR's wakes, its state `wakes`: one record per wake key, the last 20 but the current key's and the live one's,
# oldest first. {packet, source, phase, sent: {conv: epoch}, read: {conv: epoch}, back: {conv: epoch},
# backoff: {conv: {n, until}}, taker}, where source is the digest of the read the packet was built from
# (prstate.packet_source), sent is when the PR first offered the wake to each session, read when its ack delay began
# there (delivered, or printed at its SessionStart), back when a session that read it came back live (its SessionStart
# resume), so a read before no longer keeps the wake from it, and taker the session that asked for it (cos watch
# --take, or a subscribe while it was missed), offered it first until one of its offers reports. phase is offered,
# held or retry for the live offer (with to, gen, at, tried, failover, started), missed when no session could take it,
# answered (with answered: {by, how: push | ack | legacy, at, sha}), or stale: unanswered and not offered, so the next
# read of its key offers it again.
LIVE = ("offered", "held", "retry")
OFFER = ("to", "gen", "at", "tried", "failover", "started")


def answers(key, rec, conv, push):
    """Whether conv's push answers the wake key's record rec: a push of another head than the key's, made in a second
    after the one the wake was first sent to conv in (a push's at is whole seconds, so a push in that second may have
    come before the send). Every wake key holds its head, so the push left that state behind."""
    return bool(push) and rec["phase"] != "answered" and key.split("/", 1)[0] != push["sha"] \
        and conv in rec["sent"] and rec["sent"][conv] < push["at"]


def answered_by(rec, by, how, at, sha):
    """rec answered by the session by: its live offer ends with it."""
    return {**{k: v for k, v in rec.items() if k not in OFFER}, "phase": "answered",
            "answered": {"by": by, "how": how, "at": at, "sha": sha}}


def wakes_of(state):
    """The PR's wake records: its `wakes`, else built from what an earlier build kept, the same at any time. It loses
    on purpose what it cannot rebuild exactly: a delivered key is answered (legacy) by the session it reached, and a
    pending or missed key is stale, with the missed or wake packet and no send, read or backoff, so the next read of
    it offers it again and an earlier build's offer or timer matches nothing."""
    if isinstance(state.get("wakes"), dict):
        return dict(state["wakes"])
    out = {key: {"packet": "", "phase": "answered", "sent": {}, "read": {}, "backoff": {},
                 "answered": {"by": conv, "how": "legacy", "at": 0, "sha": key.split("/", 1)[0]}}
           for key, conv in (state.get("delivered") or {}).items()}
    wake = state.get("wake") or {}
    for live in (state.get("pending"), state.get("missed")):
        if live:
            packet = live.get("packet") or (wake.get("packet") if wake.get("key") == live["key"] else "")
            out[live["key"]] = {"packet": packet or "", "phase": "stale", "sent": {}, "read": {}, "backoff": {}}
    return out


def current(state):
    """The key of the wake the PR's last read stands at, while it reads open with flags and keeps that key's record."""
    last = state.get("last") or {}
    key = last.get("wake_key")
    return key if last.get("state") == "OPEN" and last.get("flags") and key in wakes_of(state) else None


def missed(state):
    """The current wake's key while it is missed: no session could take it."""
    key = current(state)
    return key if key and wakes_of(state)[key]["phase"] == "missed" else None


def shown(state):
    """The current wake as cos watches and cos directory show it, {key, phase, to}, to null but for its live offer; or
    None."""
    key = current(state)
    return {"key": key, "phase": wakes_of(state)[key]["phase"], "to": wakes_of(state)[key].get("to")} if key else None


def held(state, me):
    """me's subscriber entry while it holds the current wake: delivered to it, the PR's owner, active on it. Else
    None."""
    key = current(state)
    rec = wakes_of(state)[key] if key else {}
    entry = next((s for s in subscribers(state) if s["owner"] == me), None)
    return entry if rec.get("phase") == "held" and rec.get("to") == me and state.get("owner") == me and entry \
        and entry["status"] == "active" else None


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
