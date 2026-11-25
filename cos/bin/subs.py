"""PR subscriptions: one locked JSON store of ordered subscribers per PR (docs/pr-subscriptions-plan.md).

Files, in <state root>/.sessions/: subscriptions.json (the data), subscriptions.lock (the lock) and
subscriptions.jsonl (the event log). The lock is its own file because prstate.save swaps the data file's
inode with os.replace, which would drop a lock held on the data file itself.

Every read takes LOCK_SH and every read-modify-write LOCK_EX, polled with LOCK_NB every 50 ms until `wait`
seconds pass, then Busy. A hook passes 5 s (1 s in SessionEnd), the CLI 30 s. Never hold the lock across a
GitHub read or a Reason send: read(), do the network work, then apply the result in one update(), which
loads the file again, so a write made in between survives.

The loader is strict. A missing file reads as empty(). An unreadable or invalid file raises Corrupt and is
never written: no path here replaces a bad store with {}. update() also refuses to save a state its own
function made invalid.

A PR is keyed by its canonical URL (prstate.pr_key); a push with no PR yet by "<repo lower> <branch>" in
"branches". Subscribers keep their order: it is the failover order. A subscriber's fields: conv, address,
address_at, worktree, via (push, pr-create, watch or start), status (active, offline or declined), since,
and, only when set, push {sha, at} and offline {at, why}. A declined subscriber stays declined: set_status,
promote and add_branch never undo it, only add_pr (an explicit watch or start) does.

read() and update() raise Corrupt and Busy, and let an OSError through when the state directory or lock
file cannot be made or opened (a read-only directory): a hook treats it like Busy.

Functions that take a PR URL canonicalize it and raise ValueError for a URL that is no PR. Writers that
target one PR (set_owner, decide) raise KeyError when it is not subscribed; decline, end and set_status do
nothing for one.

Events: log() queues one, update() appends the queue to subscriptions.jsonl after a successful save, one
JSON line each: {"v": 1, "at", "kind", "url", "conv", ...}. A branch entry's url is its tree URL, as in
keys(). Kinds and extra fields: subscribe (via), decline, offline (why), online, owner and failover (from;
failover is an owner change that was not a take), decision (id, verdict, sha), promote (from, the tree
URL), end (state), prune, migrate (source, count).
"""
import contextlib
import fcntl
import json
import os
import time
from pathlib import Path

try:
    from identities import conversation
    from prstate import epoch, now_iso, pr_key, save
except ImportError:
    from .identities import conversation
    from .prstate import epoch, now_iso, pr_key, save

POLL_S = 0.05
KEEP_S = 7 * 24 * 3600
STATUSES = ("active", "offline", "declined")
VIA = ("push", "pr-create", "watch", "start")
LIVE_TASKS = ("review", "active", "blocked")
MANAGED = ("subscribers", "decisions", "owner", "missed", "ended_at")
FINAL = ("approve", "reject")


class Corrupt(Exception):
    """The store is unreadable or invalid: nothing may overwrite it."""


class Busy(Exception):
    """The lock was not acquired within `wait` seconds."""


def _claim():
    # Imported late: claim.py will import this module.
    try:
        import claim
    except ImportError:
        from . import claim
    return claim


def store(root=None):
    return Path(root or _claim().state_root()) / ".sessions" / "subscriptions.json"


def empty():
    return {"v": 1, "prs": {}, "branches": {}, "migrated": {}}


def _invalid(state):
    if not isinstance(state, dict) or state.get("v") != 1:
        return "not a v1 store"
    for name in ("prs", "branches", "migrated"):
        if not isinstance(state.get(name), dict):
            return f"{name} is not an object"
    for name in ("prs", "branches"):
        for key, entry in state[name].items():
            subs = entry.get("subscribers") if isinstance(entry, dict) else None
            if not (isinstance(subs, list) and all(isinstance(s, dict) and conversation(s.get("conv"))
                                                   and s.get("status") in STATUSES for s in subs)):
                return f"{name}[{key!r}] has no valid subscribers"
    for key, entry in state["branches"].items():
        if not all(isinstance(entry.get(field), str) for field in ("repo", "branch")):
            return f"branches[{key!r}] has no repo and branch"
    for key, pr in state["prs"].items():
        if not (isinstance(pr.get("decisions"), list) and all(isinstance(d, dict) for d in pr["decisions"])
                and isinstance(pr.get("owner"), (str, type(None))) and isinstance(pr.get("missed"), (dict, type(None)))):
            return f"prs[{key!r}] has bad decisions, owner or missed"
    return None


def _load(file):
    try:
        state = json.loads(file.read_text())
    except FileNotFoundError:
        return empty()
    except (OSError, ValueError) as err:
        raise Corrupt(f"{file}: {err}") from None
    problem = _invalid(state)
    if problem:
        raise Corrupt(f"{file}: {problem}")
    return state


@contextlib.contextmanager
def _locked(file, mode, wait):
    file.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(file.with_suffix(".lock"), os.O_RDWR | os.O_CREAT, 0o644)
    try:
        deadline = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(fd, mode | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise Busy(f"{file}: lock not acquired within {wait}s") from None
                time.sleep(POLL_S)
        yield
    finally:
        os.close(fd)  # releases the lock


def read(root=None, wait=5.0):
    file = store(root)
    if not file.exists():
        return empty()  # no writer has finished a first save, so no lock is needed
    with _locked(file, fcntl.LOCK_SH, wait):
        return _load(file)


def update(fn, root=None, wait=5.0):
    file = store(root)
    with _locked(file, fcntl.LOCK_EX, wait):
        state = _load(file)
        before = json.dumps(state)
        value = fn(state)
        events = state.pop("_events", [])
        problem = _invalid(state)
        if problem:
            raise ValueError(f"update made the store invalid, nothing saved: {problem}")
        if json.dumps(state) != before:
            save(file, state)
        if events:
            try:
                with open(file.with_suffix(".jsonl"), "a") as f:
                    f.write("".join(json.dumps({"v": 1, **e}, sort_keys=True) + "\n" for e in events))
            except OSError:
                pass  # shortcut: a lost feed line is dropped, the store stays the truth
        return value


def log(state, event):
    state.setdefault("_events", []).append({"at": now_iso(), **event})


def _event(st, kind, url, conv, **more):
    log(st, {"kind": kind, "url": url, "conv": conv, **more})


def _k(url):
    key = pr_key(url)
    if key is None:
        raise ValueError(f"not a GitHub PR URL: {url!r}")
    return key


def _tree(entry):
    return f"https://github.com/{entry['repo']}/tree/{entry['branch']}"


def _pr(state, url):
    if url not in state["prs"]:
        _, _, _, org, repo, _, number = url.split("/")
        state["prs"][url] = {"repo": f"{org}/{repo}", "head_repo": None, "branch": None, "number": int(number),
                             "state": "OPEN", "ended_at": None, "owner": None, "missed": None,
                             "subscribers": [], "decisions": []}
    return state["prs"][url]


def _entries(state, url=None):
    if url is not None:
        url = _k(url)
        return [(url, state["prs"][url])] if url in state["prs"] else []
    return [*state["prs"].items(), *((_tree(e), e) for e in state["branches"].values())]


def _push(sub):
    p = sub.get("push")
    return (p["sha"], p["at"]) if p else None


def _put(entry, sub):
    """Merge `sub` into the entry by conv; True when it was appended. A held subscriber keeps its
    position, status and via, and takes the newer push, worktree and address."""
    held = next((s for s in entry["subscribers"] if s["conv"] == sub["conv"]), None)
    if held is None:
        entry["subscribers"].append(sub)
        return True
    if not _push(sub) or not _push(held) or _push(sub)[1] >= _push(held)[1]:
        if _push(sub):
            held["push"] = sub["push"]
        if sub.get("worktree"):
            held["worktree"] = sub["worktree"]
    if sub.get("address") and (sub.get("address_at") or "") >= (held.get("address_at") or ""):
        held.update(address=sub["address"], address_at=sub.get("address_at"))
    if sub["status"] == "declined":
        held["status"] = "declined"
        held.pop("offline", None)
        if entry.get("owner") == held["conv"]:
            entry["owner"] = None
    return False


def subscriber(conv, address, worktree, via, push=None):
    """push is {"sha", "at"} (at in epoch seconds) or None; both it and offline are absent when unset."""
    if not conversation(conv):
        raise ValueError(f"not a conversation id: {conv!r}")
    if via not in VIA:
        raise ValueError(f"via is one of {', '.join(VIA)}, not {via!r}")
    sub = {"conv": conv, "address": address or None, "address_at": now_iso() if address else None,
           "worktree": worktree, "via": via, "status": "active", "since": now_iso()}
    if push is not None:
        if not (isinstance(push, dict) and isinstance(push.get("sha"), str)
                and isinstance(push.get("at"), (int, float))):
            raise ValueError(f"push is {{'sha': str, 'at': epoch seconds}}, not {push!r}")
        sub["push"] = {"sha": push["sha"], "at": push["at"]}
    return sub


def _bkey(repo, branch):
    return f"{repo.lower()} {branch}"


def _branch(state, repo, branch, sub):
    push = _push(sub)
    if not push:
        raise ValueError("a branch subscriber needs a push")
    entry = state["branches"].setdefault(_bkey(repo, branch), {
        "repo": repo.lower(), "branch": branch, "expires": None, "subscribers": []})
    entry["expires"] = max(entry["expires"] or "", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(push[1] + KEEP_S)))
    return _put(entry, sub)


def add_branch(state, repo, branch, sub):
    """Record a push that has no PR yet. A push, keyed by (sha, at), is counted once: False, and nothing
    changes, when any subscriber on this branch (in branches, or already promoted to its PR) holds it, so
    a session that runs a no-op `git push` right after another's push adds no one. A new push by a
    subscriber that is already listed updates it in place; a declined one stays declined."""
    repo, push = repo.lower(), _push(sub)
    mine = [state["branches"].get(_bkey(repo, branch))] + [
        p for p in state["prs"].values()
        if p.get("branch") == branch and (p.get("head_repo") or "").lower() == repo]
    if push and any(_push(s) == push for e in mine if e for s in e["subscribers"]):
        return False
    if _branch(state, repo, branch, sub):
        _event(state, "subscribe", f"https://github.com/{repo}/tree/{branch}", sub["conv"], via=sub["via"])
    return True


def _own(state, url, conv, take=False):
    pr = state["prs"][url]
    if conv is not None and not any(s["conv"] == conv and s["status"] != "declined" for s in pr["subscribers"]):
        raise ValueError(f"{conv} is not a subscriber of {url}, or declined it")
    prev, pr["owner"] = pr.get("owner"), conv
    if prev != conv:
        _event(state, "failover" if prev and conv and not take else "owner", url, conv, **{"from": prev})


def add_pr(state, url, sub, take=False):
    """Subscribe `sub` to a PR; True when appended. A conv already listed keeps its place, is refreshed
    and, as an explicit watch, becomes active again even from declined. take moves it to the front and
    makes it owner. Watching an ended PR opens it again, so the heartbeat reads it (a reopened PR, or a
    merged one, whose end notice then goes out once more)."""
    url = _k(url)
    pr = _pr(state, url)
    if pr.get("ended_at"):
        pr.update(state="OPEN", ended_at=None)
    new = _put(pr, sub)
    held = next(s for s in pr["subscribers"] if s["conv"] == sub["conv"])
    if new or held["status"] != "active":
        held["status"] = "active"
        held.pop("offline", None)
        _event(state, "subscribe", url, held["conv"], via=held["via"])
    if take:
        pr["subscribers"].remove(held)
        pr["subscribers"].insert(0, held)
        _own(state, url, held["conv"], take=True)
    return new


def promote(state, repo, branch, url, fields):
    """Merge the branch entry's subscribers into prs[url] (made if absent) and drop the entry. fields
    (head_repo, number, state, ...) update the PR, except what the store itself manages."""
    url = _k(url)
    pr = _pr(state, url)
    pr.update({"branch": branch, "head_repo": repo.lower(),
               **{k: v for k, v in fields.items() if k not in MANAGED}})
    entry = state["branches"].pop(_bkey(repo, branch), None)
    for sub in (entry or {}).get("subscribers", []):
        _put(pr, sub)
    if entry:
        _event(state, "promote", url, None, **{"from": _tree(entry)})


def owner(state, url):
    return (state["prs"].get(_k(url)) or {}).get("owner")


def set_owner(state, url, conv):
    """conv must be subscribed to the PR, or None to clear the owner."""
    _own(state, _k(url), conv)


def _mark(state, url, entry, sub, status, why):
    if sub["status"] in (status, "declined"):  # a declined subscriber stays declined
        return
    sub["status"] = status
    sub.pop("offline", None)
    if status == "offline":
        sub["offline"] = {"at": now_iso(), "why": why}
    if status == "declined" and entry.get("owner") == sub["conv"]:
        entry["owner"] = None
    _event(state, {"offline": "offline", "active": "online", "declined": "decline"}[status], url, sub["conv"],
           **({"why": why} if why else {}))


def set_status(state, conv, status, why=None, url=None):
    """Set the status of every subscriber with this conv, in PR `url` only, or everywhere (branches too)."""
    if status not in STATUSES:
        raise ValueError(f"status is one of {', '.join(STATUSES)}, not {status!r}")
    for u, entry in _entries(state, url):
        for sub in entry["subscribers"]:
            if sub["conv"] == conv:
                _mark(state, u, entry, sub, status, why)


def decline(state, url, conv=None):
    """Decline conv, or everyone, on a PR. A decline clears the owner if it was the owner.
    shortcut: only prs[url] is reached; a conv still waiting in branches is declined by running it
    again once the heartbeat has promoted the push."""
    for u, entry in _entries(state, url):
        for sub in entry["subscribers"]:
            if conv in (None, sub["conv"]):
                _mark(state, u, entry, sub, "declined", None)


def decide(state, url, record):
    """Append a decision (id, verdict, reason, sha, kind, at, by). False, and nothing changes, when an
    approve or reject is already recorded at record["sha"]; a note is never refused."""
    url = _k(url)
    pr = state["prs"][url]
    if record["verdict"] in FINAL and any(
            d.get("sha") == record["sha"] and d.get("verdict") in FINAL for d in pr["decisions"]):
        return False
    pr["decisions"].append(dict(record))
    _event(state, "decision", url, None, id=record.get("id"), verdict=record["verdict"], sha=record["sha"])
    return True


def decisions(state, url):
    return list((state["prs"].get(_k(url)) or {}).get("decisions", []))


def end(state, url, pr_state):
    """Mark a PR ended (state MERGED or CLOSED); the first call wins. It has no owner or missed packet after."""
    url = _k(url)
    pr = state["prs"].get(url)
    if pr is None or pr.get("ended_at"):
        return
    pr.update(state=pr_state, ended_at=now_iso(), owner=None, missed=None)
    _event(state, "end", url, None, state=pr_state)


def _epoch(now):
    return now if isinstance(now, (int, float)) else epoch(now)  # epoch seconds or an ISO string


def prune(state, now):
    """Drop PRs ended 7 days ago and branch entries past their expires."""
    now = _epoch(now)
    for url, pr in list(state["prs"].items()):
        ended = epoch(pr["ended_at"]) if pr.get("ended_at") else None
        if ended is not None and now - ended >= KEEP_S:
            del state["prs"][url]
            _event(state, "prune", url, None)
    for key, entry in list(state["branches"].items()):
        expires = epoch(entry.get("expires") or "")
        if expires is not None and now >= expires:
            del state["branches"][key]
            _event(state, "prune", _tree(entry), None)


def keys(state):
    """What the heartbeat reads: open PR URLs, then a tree URL per branch entry."""
    return [u for u, pr in state["prs"].items() if not pr.get("ended_at")] + [
        _tree(e) for e in state["branches"].values()]


def migrate_claims(state, root):
    """Import .sessions/claims/*.json as branch entries, once. A declined claim is a declined subscriber.
    The files stay where they are. A claim with no usable sha or push time is skipped."""
    if "claims" in state["migrated"]:
        return
    count = 0
    for (repo, branch), c in _claim().read_claims(root).items():
        try:
            sub = subscriber(c["conv"], None, c.get("worktree"), "push", {"sha": c.get("sha"), "at": c.get("pushed")})
        except ValueError:
            continue
        sub["since"] = c.get("at") or sub["since"]
        if c.get("declined"):
            sub["status"] = "declined"
        count += _branch(state, repo, branch, sub)
    state["migrated"]["claims"] = now_iso()
    log(state, {"kind": "migrate", "source": "claims", "count": count})


def migrate_solo(state, tasks):
    """Import open solo ledger tasks (state review, active or blocked, with fields pr and owner) as
    prs[url] subscribers, via watch, once. The address stays empty until the heartbeat looks it up, and
    no owner is set: the first wake starts at the head of the array."""
    if "solo" in state["migrated"]:
        return
    count = 0
    for t in tasks:
        f = t.get("fields") or {}
        url = pr_key(f.get("pr"))
        if t.get("state") in LIVE_TASKS and url and conversation(f.get("owner")):
            count += _put(_pr(state, url), subscriber(f["owner"], None, f.get("cwd"), "watch"))
    state["migrated"]["solo"] = now_iso()
    log(state, {"kind": "migrate", "source": "solo", "count": count})
