import http.client
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import List, Literal, Optional, TypedDict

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
    """How long an Owner.offer waits for its deliver reply (COS_DELIVER_S)."""
    return int(os.environ.get("COS_DELIVER_S") or 90)


def endpoint(port=PORT):
    return f"http://127.0.0.1:{port}"


def request(url, body=None, headers=None, method="POST", timeout=5):
    data = None if body is None else json.dumps(body).encode()
    headers = dict(headers or {})
    if data is not None:
        headers["content-type"] = "application/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers, method=method),
                                    timeout=timeout) as done:
            text = done.read().decode()
    except urllib.error.HTTPError as e:
        raise Error(f"{method} {url}: HTTP {e.code}: {e.read().decode(errors='replace')[:300].strip()}", e.code)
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
    """{version, commit} of the cos the endpoint behind the ingress runs (its Cos.version handler), or None for a build
    older than that handler, which the ingress answers with 404."""
    url = f"{ingress_url()}/restate/call/Cos/version"
    try:
        found = request(url, timeout=timeout)
    except Error as e:
        if e.status == 404:
            return None
        raise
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


KEYS = ("subscribers", "owner", "pending", "ended", "missed", "ready", "decisions", "last", "prs", "acks")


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


OFFLINE = ("deliver failed", "gone", "send failed", "session ended", "resume failed", "no ack")
BACK_BY_ITS_OWN_PUSH_TAKE_OR_RESUME = ("no ack",)
REVIVABLE = tuple(why for why in OFFLINE if why not in BACK_BY_ITS_OWN_PUSH_TAKE_OR_RESUME)


class Push(TypedDict):
    sha: str
    at: int


class Offline(TypedDict):
    why: str
    at: str


class Subscriber(TypedDict):
    """A session subscribed to a PR or a branch: what objects.subscriber() writes and subscribers() reads."""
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


# The writer's own value for a field every build wrote, for an entry that lacks it.
DEFAULTS = {"address": "", "worktree": "", "via": "", "pane": "", "status": "active", "since": "", "push": None,
            "offline": None}
# A field an earlier build wrote otherwise, or not at all: (field, what it wrote and reads as, the reading).
# Delete a rule once `cos durable status` on the orchestrator counts no entry that needs it.
UPGRADES = (
    ("owner", "none, or a lead's <ledger>/<task>, before 8f4de3c: its conversation", lambda s: s["conv"]),
    ("person", "none before e05414d: its address's machine, as #137 fixed",
     lambda s: s.get("person") or s["address"].partition("/")[0]),
    ("cwd", "none before e05414d: its worktree", lambda s: s.get("cwd") or s["worktree"]),
)


def upgrade(raw) -> Subscriber:
    s = {**DEFAULTS, **raw}
    for field, _, value in UPGRADES:
        s[field] = value(s)
    return s


def subscribers(state) -> List[Subscriber]:
    """Each stored entry as a Subscriber (upgrade()), the first entry of a conversation alone.
    shortcut: one with no conversation (an earlier build's ledger binding) is dropped; the PR marks
    owner.session_read merges in go with it. Delete it once `cos durable status` on the orchestrator counts none."""
    subs, seen, out = state.get("subscribers"), set(), []
    for s in subs if isinstance(subs, list) else []:
        conv = s.get("conv") if isinstance(s, dict) else None
        if isinstance(conv, str) and conv and conv not in seen:
            seen.add(conv)
            out.append(upgrade(s))
    return out


def walk(subs, owner, tried=(), first=None):
    found = [s for s in subs if s["owner"] not in tried and (s["status"] == "active" or s["status"] == "offline"
                                                            and (s.get("offline") or {}).get("why") in REVIVABLE)]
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
