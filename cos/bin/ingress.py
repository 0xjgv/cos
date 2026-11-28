import http.client
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid

INGRESS = "http://127.0.0.1:18080"
ADMIN = "http://127.0.0.1:19070"
PORT = 19080


class Error(Exception):
    pass


def ingress_url():
    return (os.environ.get("COS_RESTATE_INGRESS") or INGRESS).rstrip("/")


def admin_url():
    return (os.environ.get("COS_RESTATE_ADMIN") or ADMIN).rstrip("/")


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
        raise Error(f"{method} {url}: HTTP {e.code}: {e.read().decode(errors='replace')[:300].strip()}")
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


def query(sql, timeout=5):
    found = request(admin_url() + "/query", {"query": sql}, {"accept": "application/json"}, timeout=timeout)
    if not isinstance(found, dict) or not isinstance(found.get("rows"), list):
        raise Error(f"POST {admin_url()}/query: no rows in {str(found)[:300]}")
    return found["rows"]


def lit(text):
    return "'" + text.replace("'", "''") + "'"


KEYS = ("subscribers", "owner", "pending", "ended", "missed", "ready", "decisions", "last", "leads", "seen", "prs",
        "alerts")


def objects(*names):
    quoted = ", ".join(lit(n) for n in names)
    keys = ", ".join(lit(k) for k in KEYS)
    out = {}
    for row in query("SELECT service_name, service_key, key, value_utf8 FROM state "
                     f"WHERE service_name IN ({quoted}) AND key IN ({keys})"):
        try:
            out.setdefault((row["service_name"], row["service_key"]), {})[row["key"]] = json.loads(row["value_utf8"])
        except (KeyError, TypeError, ValueError):
            continue
    return out


LEAD_KEY = re.compile(r"([\w.-]+)/([\w.-]+)", re.ASCII)
OFFLINE = ("gone", "send failed", "session ended", "resume failed", "no ack")
BACK_BY_ITS_OWN_PUSH_TAKE_OR_RESUME = ("no ack",)
REVIVABLE = tuple(why for why in OFFLINE if why not in BACK_BY_ITS_OWN_PUSH_TAKE_OR_RESUME)


def subscribers(state):
    subs = state.get("subscribers")
    # shortcut: an entry an earlier build wrote with no owner is read as a session's, owner = conv, and the PR marks
    # owner.session_read merges in go with it; delete both once this returns 0 on the mini: SELECT COUNT(*) FROM state
    # WHERE service_name = 'PR' AND key = 'subscribers' AND strpos(value_utf8, '"owner"') = 0
    return [s if "owner" in s else dict(s, owner=s["conv"]) for s in subs if isinstance(s, dict) and (
        isinstance(s.get("owner"), str) and s["owner"] or "owner" not in s and isinstance(s.get("conv"), str)
        and s["conv"])] if isinstance(subs, list) else []


def is_lead(s):
    return bool(LEAD_KEY.fullmatch(s["owner"]))


def walk(subs, owner, tried=(), first=None):
    found = [s for s in subs if s["owner"] not in tried and (s["status"] == "active" or s["status"] == "offline"
                                                            and (s.get("offline") or {}).get("why") in REVIVABLE)]

    def rank(s):
        if is_lead(s):
            return (0,)
        came_back, holds_it = s["owner"] == first, s["owner"] == owner and s["status"] == "active"
        return (1, not came_back, not holds_it)

    return sorted(found, key=rank)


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


def start_ledger(folder, timeout=5):
    """Send Ledger.start for the ledger directory folder, so its durable tick runs."""
    folder = os.path.realpath(folder)
    name = os.path.basename(folder)
    if not re.fullmatch(r"[\w.-]+", name, re.ASCII):
        raise Error(f"{name!r} is not a ledger name")
    return send("Ledger", name, "start", {"dir": folder}, idem=f"start:{name}:{uuid.uuid4().hex}", timeout=timeout)


if __name__ == "__main__":
    # cos start runs it as: python3 ingress.py ledger-start <dir>; a failed send is one line, and exit 0.
    if sys.argv[1:2] != ["ledger-start"] or len(sys.argv) != 3:
        print("usage: ingress.py ledger-start <ledger dir>", file=sys.stderr)
        sys.exit(2)
    try:
        start_ledger(sys.argv[2], timeout=2)
    except Error as e:
        print(f"cos: Ledger.start: {e}", file=sys.stderr)
