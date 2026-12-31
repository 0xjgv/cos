#!/usr/bin/env python3
"""The wakes of the PRs and branches this machine's sessions watch, kept in <state root>/wakes.db, and the pass cos
serve runs each minute (tick).

The file's one reader and writer. A PR's doc holds its subscribers, the wake it offers, its last read and the marks
that keep each duty once per head; a branch's doc holds its pushes until a read finds its PR. Each effect runs outside
any transaction, asked for by a field a committed one wrote, and is recorded only while its doc still asks for it.
"""
import contextlib
import fcntl
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import time

try:
    from . import prstate, profiles, rules  # as cos.bin.wakes: its siblings, never a top-level keys module loaded earlier
    from .identities import conversation
    from .keys import change_key, change_ref, is_pr
except ImportError:
    import prstate
    import profiles
    import rules
    from identities import conversation
    from keys import change_key, change_ref, is_pr

PRUNE_S = 7 * 86400
BACKOFF_MAX_S = 3600
POLL = prstate.POLL_S
HOT = min(POLL, max(1, int(os.environ.get("COS_POLL_HOT_S") or 60)))
FRESH_S = 30 * 60
# A pass reads each key due within DRIFT_S of its start (half the hot delay at most): passes start a minute apart give
# or take their process's own start, so a read due HOT after one pass began is the next pass's, not the one after.
DRIFT_S = 5
KEPT = 20
# An ack's question or a reject's message is its cos ack's or cos decide's to send this long after the row that asks
# for it, written as the send begins; then the pass sends it. Past any one send: deliver's resume alone takes 120 s.
CLAIM_S = 600
REAPS = 3  # a close its machine cannot answer is asked this many times, then the human is popped up
BUSY_S = 60  # a close_idle answered busy is asked again this much later, until the bound
WHERE = ("pane", "cwd")
DEFAULTS = {"address": "", "worktree": "", "via": "", "pane": "", "cwd": "", "status": "active", "since": "",
            "push": None, "offline": None}
CLOSE_REPLIES = {"close": ("delivered", "failed", "unknown"), "close_idle": ("delivered", "failed", "unknown", "busy")}
VERDICTS = ("approve", "reject", "note")
OFFERED = ("pending", "missed", "backoff")  # a PR doc's fields that name a wake offered to somebody
ENDS = ("ended", "told", "telling")  # a PR doc's fields of its end, which a reopen clears
REJECTED = ("cos decide: the human rejected {url} @ {sha}: {reason}\n"
            "Treat it as changes requested: fix what it names, push once, end your turn.")
BRANCH_KEY = re.compile(r"([\w-][\w.-]*/[\w.-]+) (\S+)", re.ASCII)
SCHEMA = ("CREATE TABLE IF NOT EXISTS docs (kind TEXT NOT NULL, key TEXT NOT NULL, doc TEXT NOT NULL, "
          "PRIMARY KEY (kind, key)); PRAGMA user_version = 1;")


class Error(Exception):
    """A locked, unwritable or corrupt file: the message names the path and the cause."""


def db_path():
    """This machine's wakes.db, under the state root cos serve locks (profiles.state_root), whatever LEDGER_DIR names."""
    return profiles.state_root() / "wakes.db"


class Tx:
    """One transaction's reads and writes of whole docs; an empty doc deletes its row."""

    def __init__(self, db):
        self.db = db

    def get(self, kind, key):
        row = self.db.execute("SELECT doc FROM docs WHERE kind = ? AND key = ?", (kind, key)).fetchone()
        return json.loads(row[0]) if row else {}

    def put(self, kind, key, doc):
        if doc:
            self.db.execute("INSERT OR REPLACE INTO docs (kind, key, doc) VALUES (?, ?, ?)",
                            (kind, key, json.dumps(doc)))  # in its order: keep evicts the oldest
        else:
            self.db.execute("DELETE FROM docs WHERE kind = ? AND key = ?", (kind, key))

    def all(self, kind):
        return {key: json.loads(doc) for key, doc in self.db.execute("SELECT key, doc FROM docs WHERE kind = ?", (kind,))}


@contextlib.contextmanager
def write(timeout=5, begin="BEGIN IMMEDIATE"):
    """A Tx inside begin, committed when the block ends and rolled back when it raises, on the file made and its shape
    checked first."""
    path = db_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(str(path), timeout=timeout, isolation_level=None)
    except (OSError, sqlite3.Error) as e:
        raise Error(f"{path}: {e}") from None
    try:
        until = time.monotonic() + timeout
        while True:  # a first switch to WAL waits on no busy handler, so a writer making the file beside another retries
            try:
                db.execute("PRAGMA journal_mode=WAL")
                break
            except sqlite3.OperationalError:
                if time.monotonic() >= until:
                    raise
                time.sleep(0.01)
        shape = db.execute("PRAGMA user_version").fetchone()[0]
        if shape == 0:
            db.executescript(SCHEMA)
        elif shape != 1:
            raise sqlite3.DatabaseError(f"shape {shape}, which this cos does not read")
        db.execute(begin)
        yield Tx(db)
        db.execute("COMMIT")
    except sqlite3.Error as e:
        raise Error(f"{path}: {e}") from None
    finally:
        db.close()


def read(timeout=5, only=None):
    """{(kind, key): doc} for every row, or for only's ((kind, key)) alone, from one snapshot of the file, which it
    never makes nor shapes; none before the first write makes the file and its shape (a first create cut short leaves
    none), which a read leaves to the next writer, so cos board and the other readers write nothing. It opens the file
    mode=rw, not ro, and runs no write: a read-only connection leaves the -wal and -shm files that the last connection
    to close removes otherwise."""
    path = db_path()
    if not path.exists():
        return {}
    try:
        db = sqlite3.connect(f"{path.absolute().as_uri()}?mode=rw", uri=True, timeout=timeout, isolation_level=None)
    except sqlite3.Error as e:
        raise Error(f"{path}: {e}") from None
    try:
        shape = db.execute("PRAGMA user_version").fetchone()[0]
        if shape not in (0, 1):
            raise sqlite3.DatabaseError(f"shape {shape}, which this cos does not read")
        rows = db.execute("SELECT kind, key, doc FROM docs" + (" WHERE kind = ? AND key = ?" if only else ""),
                          only or ()).fetchall() if shape else []
    except sqlite3.Error as e:
        raise Error(f"{path}: {e}") from None
    finally:
        db.close()
    return {(kind, key): json.loads(doc) for kind, key, doc in rows}


@contextlib.contextmanager
def editing(kind, key):
    """key's doc in its own write, written back when the block ends."""
    with write() as tx:
        doc = tx.get(kind, key)
        yield doc
        tx.put(kind, key, doc)


def iso(seconds):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds))


def new_id():
    return os.urandom(8).hex()


def need(ok, what):
    if not ok:
        raise ValueError(what)


def pr_key(url):
    need(is_pr(url) and change_key(url) == url, f"{url!r} is not a PR's change key")


def ack_delay():
    """Seconds a delivered wake waits for its answer: COS_ACK_S, else COS_ACK_MIN minutes (15)."""
    try:
        seconds = os.environ.get("COS_ACK_S")
        return float(seconds) if seconds else int(os.environ.get("COS_ACK_MIN") or 15) * 60
    except ValueError:
        return 15 * 60


def subscribers(doc):
    """doc's entries, one per conversation, each with every field."""
    return [dict(DEFAULTS, **s) for s in doc.get("subscribers") or []]


def watched(subs):
    """Whether a cos watch entry of subs has not declined: a ready PR then pops the human up and cos queue lists it."""
    return any(s["via"] == "watch" and s["status"] != "declined" for s in subs)


def subscriber(sub, since):
    """sub, the entry a hook or the CLI sends, as stored; ValueError when a field has the wrong type."""
    push, fields = sub.get("push"), ("address", "worktree", "via", *WHERE)
    need(conversation(sub.get("conv")) and (push is None or isinstance(push, dict) and isinstance(push.get("sha"), str)
                                            and bool(push["sha"]) and isinstance(push.get("at"), int))
         and all(isinstance(sub.get(k) or "", str) for k in fields), f"not a subscriber: {sub!r}")
    return dict(DEFAULTS, conv=sub["conv"], **{k: sub.get(k) or "" for k in fields}, since=since,
                push=push and {"sha": push["sha"], "at": push["at"]})


def sub_of(doc, conv):
    return next((s for s in subscribers(doc) if s["conv"] == conv), None)


def session_of(doc, conv):
    return doc.setdefault("sessions", {}).setdefault(conv, {})


def where(new, old):
    """The session's pane and cwd: new's when its hook read them (it names a cwd), else old's."""
    return {k: (new if new.get("cwd") else old).get(k) or "" for k in WHERE}


def merge(subs, new, take=False):
    """subs with new merged in, or None when that changes nothing. An entry keeps its place (a take moves it first),
    its newest push and its decline until a take; a blank address or worktree keeps the old."""
    i = next((i for i, s in enumerate(subs) if s["conv"] == new["conv"]), None)
    if i is None:
        entry, rest = new, subs
    else:
        old, rest = subs[i], subs[:i] + subs[i + 1:]
        push = new["push"] if new["push"] and (old["push"] or {}).get("at", -1) <= new["push"]["at"] else old["push"]
        declined = old["status"] == "declined" and not take
        entry = dict(old, address=new["address"] or old["address"], worktree=new["worktree"] or old["worktree"],
                     **where(new, old), push=push, status="declined" if declined else "active",
                     via="watch" if new["via"] == "watch" else old["via"], offline=old["offline"] if declined else None)
    merged = [entry, *rest] if take else subs[:i] + [entry] + subs[i + 1:] if i is not None else [*rest, entry]
    return None if merged == subs else merged


def walk(subs, owner, tried=(), first=None):
    """The entries to offer a wake, in order: not declined nor tried, offline ones too, first first, then the owner."""
    found = [s for s in subs if s["conv"] not in tried and s["status"] != "declined"]
    return sorted(found, key=lambda s: (s["conv"] != first, not (s["conv"] == owner and s["status"] == "active")))


def mark(subs, conv, **fields):
    return [dict(s, **fields) if s["conv"] == conv else s for s in subs]


def offline(subs, conv, why, at):
    return [dict(s, status="offline", offline={"why": why, "at": at}) if s["conv"] == conv and s["status"] != "declined"
            else s for s in subs]


def keep(marks, value, *keys):
    """marks with each of keys set to value, newest last, the last KEPT kept."""
    return dict(list({**{k: v for k, v in (marks or {}).items() if k not in keys},
                      **dict.fromkeys(keys, value)}.items())[-KEPT:])


def owes(row):
    """Whether row, of acks or decisions, owes a send: an ack --ask's question or a reject's message not yet sent."""
    return bool(row.get("ask")) and row.get("popped") is None \
        or row.get("verdict") == "reject" and row.get("told") is None


def kept(rows):
    """rows, the last KEPT kept and each older one that owes a send (owes)."""
    return [r for r in rows[:-KEPT] if owes(r)] + rows[-KEPT:]


def appended(rows, row):
    """rows with row last, kept (kept)."""
    return kept([*(rows or []), row])


def footer_next(rest):
    return (rest[0]["address"] or rest[0]["conv"]) if rest else "none"


def wake_text(base, nxt, note=""):
    after = (f"{note}\n" if note else "") + ("" if nxt == "none" else f"next if you don't answer: {nxt}\n")
    return f'{base}\n{after}no push: cos ack <url> "<why>" (--ask asks your human) · stop: cos unwatch <url>'


def packet(url, doc, dropped, fx, ci=None):
    """The text of the wake doc's last read shows under dropped, at CI round ci, with no read of a log."""
    last = prstate.only(doc["last"], dropped)
    return fx.packet(dict(last, key=url, logs=last.get("logs") or {}), ci)


def logs(doc, s, fx):
    """The log tails {url: lines} of s's failed checks, s a read of doc's PR less its dropped kinds: the last read's,
    else, while s wakes for them, read now, as is one gh could not read while s's wake was offered to nobody."""
    have = (doc.get("last") or {}).get("logs") or {}
    have = have if set(have) == {c["url"] for c in (s.get("checks") or {}).get("failed") or ()} else {}
    unread = any(line.startswith(prstate.UNREAD) for tail in have.values() for line in tail)
    offered = s["wake_key"] in {*(doc.get("delivered") or {}), *((doc.get(k) or {}).get("key") for k in OFFERED)}
    if s["state"] != "OPEN" or "ci-failed" not in s["flags"] or have and (offered or not unread):
        return have
    return fx.logs(s)


def held(doc, me):
    """me's entry when it owns the PR, is active and was delivered the pending wake; else None."""
    pending, entry = doc.get("pending") or {}, sub_of(doc, me)
    return entry if entry and entry["status"] == "active" and doc.get("owner") == me and pending.get("to") == me \
        and pending.get("phase") == "delivered" else None


def hurry(doc, at):
    """doc's next read due by at, counted in hurried, so a read already out keeps it (observed)."""
    if "due" in doc:
        doc["due"] = min(doc["due"], at)
        doc["hurried"] = doc.get("hurried", 0) + 1


def back_off(doc, key, who, now):
    """who missed wake key: it is offered that key again no sooner than HOT seconds on, doubling to BACKOFF_MAX_S."""
    b = doc.get("backoff") or {}
    to = b["to"] if b.get("key") == key else {}
    n = (to.get(who) or {}).get("n", 0) + 1
    doc["backoff"] = {"key": key, "to": {**to, who: {"n": n, "until": now + min(HOT * 2 ** min(n - 1, 20),
                                                                              BACKOFF_MAX_S)}}}


def forgive(doc, who):
    """who answered or showed up live: its next offer goes at once."""
    b = doc.get("backoff")
    if b and who in b["to"]:
        del b["to"][who]
        if not b["to"]:
            doc.pop("backoff")


def backed_off(doc, key, who, now):
    b = doc.get("backoff") or {}
    return b.get("key") == key and (b["to"].get(who) or {}).get("until", 0) > now


def offer(doc, key, now, tried=(), failover=False, first=None):
    """Offers wake key to the first of walk, skipping an offline one backed off from it; an active one backed off holds
    it but in a failover, which never holds (no later read would try a delivered key). True when it offered."""
    subs = subscribers(doc)
    doc["wake"] = {"key": key, "packet": "WAKE " + key}  # an older cos's hook or pass reads it, and missed's packet
    found = [s for s in walk(subs, doc.get("owner"), tried, first)
             if s["conv"] == first or s["status"] == "active" or not backed_off(doc, key, s["conv"], now)]
    if not found:
        # No subscriber takes the wake: it is missed, which pops the human up, and the PR has no owner.
        doc.pop("owner", None)
        doc.pop("pending", None)
        if (doc.get("missed") or {}).get("key") != key:
            doc["missed"] = dict(doc["wake"])
        return False
    if not failover and found[0]["conv"] != first and backed_off(doc, key, found[0]["conv"], now):
        doc.pop("pending", None)
        return False
    doc["pending"] = {"key": key, "to": found[0]["conv"], "at": iso(now), "gen": new_id(), "phase": "offered",
                      "tried": list(tried), "next": footer_next(found[1:]), **({"failover": True} if failover else {})}
    return True


def assign(doc, to, pending, now):
    """to holds pending's wake: it owns the PR, the key is delivered to it, and its ack timer is armed."""
    doc["owner"] = to
    doc["delivered"] = keep(doc.get("delivered"), to, pending["key"])
    doc["pending"] = dict(pending, due=now + ack_delay())
    doc.pop("missed", None)


def silenced(wake, dropped):
    """Whether wake, a missed one, names a kind a rule dropped: cos watchdog files nothing for it meanwhile."""
    return bool(wake) and not dropped.isdisjoint(prstate.key_flags(wake["key"]))


def waits(doc, key, dropped):
    """Whether wake key, doc's pending or missed one, is not sent, replayed, timed nor popped up now: doc's last read,
    less the dropped kinds, does not show it, or a rule dropped or gave back a kind that read found open."""
    last = doc.get("last") or {}
    return bool(turned(last, dropped)) or key != prstate.only(last, dropped).get("wake_key")


def turned(last, dropped):
    """The kinds open at last, a PR's last read, less what the bot cap holds, that a rule dropped or gave back since."""
    return (dropped ^ set(last.get("dropped") or ())) & set(prstate.only(last, set()).get("flags") or ())


def rearm(doc, s, dropped):
    """When a kind that doc's last read and the read s both hold is dropped or back since that last read (turned), what
    is left of s less the dropped kinds counts as new, whatever was delivered."""
    if turned(doc.get("last") or {}, dropped) & set(prstate.only(s, set())["flags"]):
        key = prstate.only(s, dropped)["wake_key"]
        for k in ("pending", "missed"):
            if (doc.get(k) or {}).get("key") == key:
                doc.pop(k)
        (doc.get("delivered") or {}).pop(key, None)


def settled(doc, s, now):
    """Whether s's wake is due (prstate.wake_due), kept due until delivered."""
    settle = doc.get("settle")
    sticky = bool(settle and settle.get("due"))
    if sticky and settle["key"] == s["wake_key"]:
        return True
    due, record = prstate.wake_due(s, None if sticky else settle, now)
    doc["settle"] = dict(record, due=True) if due else record
    return due


def confirming(doc, dropped):
    """Whether the wake doc's last read shows, less the dropped kinds, is held for a later read (settled)."""
    last, settle = doc.get("last") or {}, doc.get("settle") or {}
    return last.get("state") == "OPEN" and bool(settle) and not settle.get("due") \
        and settle["key"] == prstate.only(last, dropped).get("wake_key")


def untold(doc):
    """doc's entries not declined, told nor being told of its end."""
    told = {**(doc.get("told") or {}), **(doc.get("telling") or {})}
    return [s for s in subscribers(doc) if s["status"] != "declined" and s["conv"] not in told]


def end(doc, now):
    """A merged or closed read: each entry not declined nor told is being told, and nothing is pending."""
    telling = {**(doc.get("telling") or {}), **{s["conv"]: iso(now) for s in untold(doc)}}
    if telling:
        doc["telling"] = telling
    for k in ("pending", "missed", "backoff"):
        doc.pop(k, None)
    close(doc, now)


def close(doc, now):
    """The PR ends once no end notice is out and every entry not declined was told, at now, or at the end already
    recorded (the cutover's), and leaves the poll set; it is pruned a week on (fired)."""
    told = doc.get("told") or {}
    if doc.get("telling") or any(s["status"] != "declined" and s["conv"] not in told for s in subscribers(doc)):
        return
    doc.setdefault("ended", {"at": iso(now)})
    doc.pop("due", None)


def hot(s, now):
    """Whether s, a read or a stored last (one an earlier build stored may hold no checks), reads open and busy: a check
    pending, a merge state GitHub is still computing (mergeable UNKNOWN) or a fresh head."""
    return s["state"] == "OPEN" and ("checks" in s and prstate.pending(s) or s.get("mergeable") == "UNKNOWN"
                                     or now - (prstate.epoch(s.get("committed_at")) or 0) < FRESH_S)


def after_end(doc):
    """Whether doc holds an end, or its last read found the PR merged or closed: an open read then reopens it, and
    forgets that end and what was delivered."""
    return any(doc.get(k) for k in ENDS) or (doc.get("last") or {}).get("state") in ("MERGED", "CLOSED")


def observe(doc, s, now, dropped, held):
    """Stores the read s whole, with the dropped kinds, and acts on what they leave of it (prstate.only). A merged or
    closed read takes the PR out of the poll set when its end is recorded, so an entry added after the end is told
    nothing, and else ends it (end). held is whether a pause holds what is offered or missed."""
    if prstate.superseded(doc.get("last"), s):
        return
    reopens, pending, missed = after_end(doc), doc.get("pending"), doc.get("missed")
    unsent = pending and pending["phase"] == "offered" and (held or waits(doc, pending["key"], dropped))
    doc["last"] = dict(s, read_at=iso(now), **({"dropped": sorted(dropped)} if dropped else {}))
    s = prstate.only(s, dropped)
    # The head's no-checks wait: an open read with no checks keeps it (a new head's starts over), one with checks ends
    # it, and a merged or closed read leaves it, so a PR reopened at its head resumes it.
    if s["state"] == "OPEN" and "no_checks_since" in s:
        doc["no_checks"] = {"sha": s["sha"], "no_checks_since": s["no_checks_since"]}
    elif s["state"] == "OPEN":
        doc.pop("no_checks", None)
    if s["state"] == "OPEN" and not s["flags"]:
        doc.pop("settle", None)
    if s["state"] in ("MERGED", "CLOSED"):
        doc.pop("ready", None)
        if doc.get("ended"):
            doc.pop("due", None)
        else:
            end(doc, now)
        return
    if reopens:
        for k in (*ENDS, "delivered"):
            doc.pop(k, None)
        for mine in (doc.get("sessions") or {}).values():  # the closes of that end go with it
            mine.pop("close", None)
    ready(doc, s)
    duty = duty_session(doc)
    mine = (doc.get("sessions") or {}).get(duty["conv"]) if duty else None
    if mine and mine.get("ci") and s["checks"]["rollup"] == "SUCCESS":
        del mine["ci"]
    key, marks = s["wake_key"], doc.get("delivered") or {}
    if unsent and pending["key"] != key and key not in marks:
        marks.pop(pending["key"], None)  # its offer waited and went to nobody: a read that finds it again sends it
    if not s["flags"]:
        if held and missed:
            marks.pop(missed["key"], None)  # nobody may take it since: a read that finds it again sends it
        for k in ("missed", "pending", "backoff"):
            doc.pop(k, None)
        return
    if (doc.get("backoff") or {}).get("key", key) != key:
        doc.pop("backoff")
    if key in marks:
        return
    same = pending is not None and pending["key"] == key
    if same and pending["phase"] == "offered":
        return
    doc.pop("pending", None)
    if settled(doc, s, now):
        offer(doc, key, now, pending["tried"] if same else [], same and pending.get("failover", False))


def ready(doc, s):
    """The ready record cos queue reads, while s reads ready."""
    if s.get("ready") is not True:
        doc.pop("ready", None)
        return
    doc["ready"] = {"sha": s["sha"], "number": s.get("number"), "title": s.get("title") or "",
                    "review": s.get("review") or "", "checks": (s.get("checks") or {}).get("rollup") or "",
                    "at": s.get("committed_at") or s.get("updated_at") or "", "diff": s.get("diff")}


def duty_session(doc):
    """The entry the PR's duties are for: the owner while active, else the first active, else the first not declined."""
    subs = subscribers(doc)
    live = [x for x in subs if x["status"] == "active"]
    return next((x for x in live if x["conv"] == doc.get("owner")), None) or next(iter(live), None) \
        or next((x for x in subs if x["status"] != "declined"), None)


def subscribed(doc, new, take, branch, now):
    """new joins or updates its entry (merge); its push may answer the wake it holds or, forwarded by a branch, a missed
    one of another head; a take hands it the wake. {"changed"}."""
    subs, ended, me = subscribers(doc), doc.get("ended"), new["conv"]
    if branch and (not subs or ended):
        return {"changed": False}
    # cos watchdog's subscribe only fills a gap: its read may be older than the entry's own push or watch.
    if new["via"] == "ledger" and any(s["conv"] == me for s in subs):
        return {"changed": False}
    forgive(doc, me)
    merged, owner, pending, missed = merge(subs, new, take), doc.get("owner"), doc.get("pending"), doc.get("missed")
    owns = take and owner != me
    before = next((s["push"]["at"] for s in subs if s["conv"] == me and s["push"]), -1)
    pushed = bool(new["push"]) and new["push"]["at"] > before
    acks = pushed and owner == me and pending is not None and pending["phase"] != "offered"
    # A push of another head answers the missed wake: its session, unless declined, owns the PR, which is read now.
    # Only the push a hook sends as it happens (a branch's forward) counts; one a promote carries may predate the wake.
    answered = pushed and branch and bool(missed) and missed["key"].split("/", 1)[0] != new["push"]["sha"]
    if merged is not None:
        doc["subscribers"] = merged
    if answered:
        doc.pop("missed")
        hurry(doc, now)
        # An offer of the answered wake to another subscriber goes too, so its answer hands it to nobody.
        if pending is not None and pending["key"] == missed["key"]:
            doc.pop("pending")
            pending = None
        missed = None
    if owns or answered and sub_of(doc, me)["status"] == "active":
        doc["owner"] = me
    if acks or owns and pending is not None and pending["to"] != me:
        doc.pop("pending", None)
    if owns and pending is not None and pending["to"] != me:
        offered = offer(doc, pending["key"], now, first=me)
    else:
        offered = bool(missed) and pending is None and offer(doc, missed["key"], now, first=me)
    # An ended PR left the poll set: a subscribe reads it again, in case it reopened.
    if merged is None and not owns and not acks and not offered and not ended:
        return {"changed": False}
    doc.setdefault("due", 0)
    return {"changed": True}


def declined(doc, conv, now):
    """conv's entry, or every entry for conv None, is declined and gives up the PR; a stranger's adds a declined one.
    Whether doc changed."""
    subs = subscribers(doc)
    out = [dict(s, status="declined") if conv in (None, s["conv"]) else s for s in subs]
    if conv and not any(s["conv"] == conv for s in subs):
        out.append(dict(subscriber({"conv": conv, "via": "unwatch"}, iso(now)), status="declined"))
    if out == subs:
        return False
    doc["subscribers"] = out
    if any(s["conv"] == doc.get("owner") and s["status"] == "declined" for s in out):
        doc.pop("owner")
    return True


def report(doc, who, key, gen, result, why, started, now):
    """Applies who's answer to offer gen of wake key: delivered assigns it, failed marks it offline (deliver failed:
    why) and offers the next, unread backs off (a failover is retried at an ack delay). An answer to any other offer
    changes nothing."""
    pending = doc.get("pending")
    if not pending or (pending["key"], pending["gen"], pending["to"], pending["phase"]) != (key, gen, who, "offered"):
        return
    subs, entry = subscribers(doc), sub_of(doc, who)
    tried, failover = [*pending["tried"], who], pending.get("failover", False)
    if entry is None or entry["status"] == "declined":
        offer(doc, key, now, tried, failover)
    elif result == "delivered":
        doc["subscribers"] = mark(subs, who, status="active", offline=None)
        forgive(doc, who)
        assign(doc, who, dict(pending, phase="delivered", **({"started": True} if started else {})), now)
    elif result == "failed":
        doc["subscribers"] = offline(subs, who, f"deliver failed: {why}", iso(now))
        back_off(doc, key, who, now)
        offer(doc, key, now, tried, failover)
    else:
        back_off(doc, key, who, now)
        if failover:
            doc["pending"] = dict(pending, phase="retry", due=now + ack_delay())
        else:
            doc.pop("pending")


def end_report(doc, who, at, ok, notice, now):
    """Applies the answer to who's end notice of the end at, notice how it went: ok makes it told at at, the close's
    identity (deliver keeps a close's result by it), and arms its reap at once, bound an ack delay on, whether or not
    who declined since; not ok retires it, and the PR's next read that finds it merged or closed tells who again (end),
    but a notice to an entry told already (the cutover's, of a close the import carried unfinished), which no read
    tells again, stays out at at, for the next pass; a notice never sent (notice None: its entry declined, or gone,
    before it went) is retired, telling nobody and closed by none."""
    telling = dict(doc.get("telling") or {})
    if telling.get(who) != at or notice and not ok and who in (doc.get("told") or {}):
        return
    del telling[who]
    doc["telling"] = telling
    if not telling:
        doc.pop("telling")
    if ok:
        doc["told"] = {**(doc.get("told") or {}), who: at}
        session_of(doc, who)["close"] = {"told": at, "notice": notice, "by": now + ack_delay(), "due": now, "try": 1,
                                         "busy": 0}
    close(doc, now)


def timeout(doc, now):
    """An ack timer sets its holder offline (no ack) and offers the wake on; a retry timer offers it again, target
    first."""
    pending = doc["pending"]
    tried = pending["tried"]
    if pending["phase"] == "delivered":
        doc["subscribers"] = offline(subscribers(doc), pending["to"], "no ack", iso(now))
        tried = [*tried, pending["to"]]
    offer(doc, pending["key"], now, tried, failover=True, first=pending["to"] if pending["phase"] == "retry" else None)


def gone(doc, conv, now):
    """A clean SessionEnd: conv's entry goes offline, gives up the PR and hands on a wake it holds."""
    entry = sub_of(doc, conv)
    if not entry or entry["status"] == "declined":
        return
    pending = doc.get("pending")
    if entry["status"] == "active":
        doc["subscribers"] = offline(subscribers(doc), conv, "session ended", iso(now))
    if doc.get("owner") == conv:
        doc.pop("owner")
    if pending and pending["to"] == conv:
        offer(doc, pending["key"], now, [*pending["tried"], conv], failover=True)


def back(url, doc, conv, at, now, table):
    """A SessionStart resume at at's pane and cwd: conv is active again there and takes a missed wake nobody owns, or
    again the unacked one it holds, its last process having maybe died unread. The packet its hook prints, with the note
    table, the rules' doc, holds for url; None when there is none, or when url is paused or it waits (waits): it then
    counts as not delivered, so a read that finds it again sends it."""
    entry = sub_of(doc, conv)
    if not entry or entry["status"] not in ("active", "offline"):
        return None
    forgive(doc, conv)
    at, subs = where(at, entry), subscribers(doc)
    if entry["status"] == "offline" or any(at[k] != entry[k] for k in WHERE):
        doc["subscribers"] = subs = mark(subs, conv, status="active", offline=None, **at)
    missed, pending = doc.get("missed"), doc.get("pending")
    again = bool(held(doc, conv)) and not pending.get("started")
    if not again and (not missed or doc.get("owner")):
        return None
    nxt, key = footer_next(walk(subs, conv, tried=[conv])), (pending if again else missed)["key"]
    drops = rules.dropped(table, url, now)
    paused = rules.paused(table, url, now)
    if paused or waits(doc, key, drops):
        (doc.get("delivered") or {}).pop(key, None)
        if again:
            del doc["pending"]
        elif paused and not pending:  # sent once the pause ends, before the miss pops up
            offer(doc, key, now, first=conv)
        return None
    doc["wake"] = {"key": key, "packet": "WAKE " + key}  # as offer does: an older cos hands on only a wake it matches
    assign(doc, conv, dict(pending, at=iso(now), gen=new_id(), started=True) if again else {
        "key": key, "to": conv, "at": iso(now), "gen": new_id(), "phase": "delivered", "tried": [],
        "started": True}, now)
    session_of(doc, conv)["wake"] = {"key": key, "at": int(now)}
    import effects
    return wake_text(packet(url, doc, drops, effects), nxt, rules.note_line(table, url, now))


def subscribe(url, sub, take=False, now=None, branch=False):
    """A hook's or the CLI's subscribe of sub to the PR url (subscribed)."""
    now = time.time() if now is None else now
    pr_key(url)
    new = subscriber(sub, iso(now))
    with editing("PR", url) as doc:
        return subscribed(doc, new, take, branch, now)


def push(repo, branch, sub, now=None, timeout=5):
    """sub's push of branch in repo, kept on the branch (newest per conversation) for the read that finds its PR, and
    forwarded to that PR once found until it ends, waiting at most timeout seconds for the file's lock. {"changed"}."""
    now = time.time() if now is None else now
    key = f"{repo} {branch}"
    need(BRANCH_KEY.fullmatch(key) and repo == repo.lower(), f"{key!r} is not 'owner/repo branch' in lowercase")
    new = subscriber(sub, iso(now))
    need(new["push"], f"{sub!r} has no push")
    with write(timeout) as tx:
        b, forwarded = tx.get("Branch", key), False
        promoted = b.get("pr")
        if promoted:
            doc = tx.get("PR", promoted["url"])
            got = subscribed(doc, new, False, True, now)
            tx.put("PR", promoted["url"], doc)
            forwarded = got["changed"]
            if new["push"]["at"] > promoted["at"]:
                b["pr"] = dict(promoted, at=new["push"]["at"])
        subs = subscribers(b)
        old = next((s["push"] for s in subs if s["conv"] == new["conv"] and s["push"]), None)
        merged = None if old and (old == new["push"] or old["at"] > new["push"]["at"]) else merge(subs, new)
        if merged is not None:
            b["subscribers"] = merged
            b.setdefault("due", 0)
        tx.put("Branch", key, b)
    return {"changed": forwarded or merged is not None}


def decline(url, conv, now=None):
    """cos unwatch (declined): {"changed"}."""
    now = time.time() if now is None else now
    pr_key(url)
    need(conv is None or conversation(conv), f"{conv!r} is no conversation")
    with editing("PR", url) as doc:
        return {"changed": declined(doc, conv, now)}


def session(conv, live, pane="", cwd="", now=None, timeout=5):
    """A session's SessionEnd (live False, gone) on each PR it is listed on, in one write, or its SessionStart resume
    (back), in one write per PR, each waiting at most timeout seconds for the file's lock. Yields (url, packet) for each
    packet its hook prints once that PR's write is in, so a hook stopped as it prints loses that packet alone."""
    clock = (lambda: now) if now is not None else time.time
    need(conversation(conv) and isinstance(live, bool), f"{conv!r} is no conversation or {live!r} no bool")
    if not live:
        with write(timeout) as tx:
            for url, doc in tx.all("PR").items():
                if sub_of(doc, conv):
                    gone(doc, conv, clock())
                    tx.put("PR", url, doc)
        return
    for url in sorted(url for (kind, url), doc in read(timeout).items() if kind == "PR" and sub_of(doc, conv)):
        with write(timeout) as tx:
            doc = tx.get("PR", url)
            text = back(url, doc, conv, {"pane": pane, "cwd": cwd}, clock(), tx.get(*rules.ROW))
            tx.put("PR", url, doc)
        if text:
            yield url, text


def ack(url, conv, reason, ask, fx=None, now=None):
    """cos ack: conv answers the wake it holds, or the one its ack timer set missed, with no push; it stays the owner
    and the row in acks answers the comments the key names. ask pops the human up after the row is written (question),
    holding the row's send lock (sending), and records whether it went out in the row's popped. An Error after the
    commit leaves the question owed, for a pass to pop up: unsent holds it when it came before the pop-up was tried,
    and unmarked when that record failed after it."""
    now = time.time() if now is None else now
    pr_key(url)
    need(conversation(conv) and isinstance(reason, str) and reason.strip() and isinstance(ask, bool),
         f"{conv!r} is no conversation, {reason!r} no non-blank text or {ask!r} no bool")
    with editing("PR", url) as doc:
        pending, entry = doc.get("pending"), held(doc, conv)
        missed = None if entry or pending else doc.get("missed")
        if missed and (doc.get("delivered") or {}).get(missed["key"]) == conv:
            entry = next((s for s in subscribers(doc) if s["conv"] == conv and s["status"] != "declined"), None)
        if not entry:
            return {"acked": False}
        if missed:
            doc["subscribers"] = mark(subscribers(doc), conv, status="active", offline=None)
            doc["owner"] = conv
            doc.pop("missed")
        else:
            doc.pop("pending")
        forgive(doc, conv)
        row = {"key": (missed or pending)["key"], "conv": conv, "reason": reason, "ask": ask, "popped": None,
               "at": iso(now), **({"late": True} if missed else {})}
        doc["acks"] = appended(doc.get("acks"), row)
        hurry(doc, now + HOT)
    got = {"acked": True, "key": row["key"], "popped": None}
    if ask:
        try:
            with sending(url, "acks", row) as current:
                if owes(current or {}):
                    got["popped"] = question(url, doc, row, fx or Effects())
                    receipt(url, "acks", row, popped=got["popped"])
                else:  # a pass popped it up while this call waited for the lock; only a pop-up that went settles the
                    # row, and only a settled row leaves acks (kept)
                    got["popped"] = current["popped"] if current else True
        except Error as e:
            got["unsent" if got["popped"] is None else "unmarked"] = str(e)
    return got


def decide(url, sha, verdict, reason, fx=None, now=None):
    """cos decide: the human's verdict on the PR at head sha, one per head (a note once per reason), recorded with told
    null before a reject goes out (reach), so a decide at once finds it made and sends nothing, and a pass sends it
    CLAIM_S on if this call stops first (tell_reject), sent holding the row's send lock (sending); then told names who
    got it, "" for none; gone when the row left the doc before this call held the lock, which only a row another sender
    settled does, so who it told is unknown here. An Error after the commit leaves the reject recorded: unsent holds it
    when it came before the send went, which a pass then sends, and unmarked when the receipt was not written after the
    send was tried, which leaves it owed too."""
    now, fx = time.time() if now is None else now, fx or Effects()
    pr_key(url)
    need(isinstance(sha, str) and sha and verdict in VERDICTS and isinstance(reason, str)
         and (verdict == "approve" or reason.strip()), f"{(sha, verdict, reason)!r} is no verdict (reject and note need a reason)")
    row = {"sha": sha, "verdict": verdict, "reason": reason, "at": iso(now), "told": None}
    with editing("PR", url) as doc:
        decided = next((d for d in doc.get("decisions") or [] if d["sha"] == sha and (
            d["verdict"] != "note" and verdict != "note" or (d["verdict"], d["reason"]) == (verdict, reason))), None)
        if not decided:
            doc["decisions"] = appended(doc.get("decisions"), row)
    if decided:
        return {"recorded": False, "decided": decided}
    if verdict != "reject":
        return {"recorded": True, "told": None}
    told = None
    try:
        with sending(url, "decisions", row) as current:
            if current is None:
                return {"recorded": True, "told": None, "gone": True}
            if not owes(current):  # a pass sent it while this call waited for the lock
                return {"recorded": True, "told": current.get("told") or None}
            told = reach(url, doc, row, fx)
            receipt(url, "decisions", row, told=told)
    except Error as e:
        return {"recorded": True, "told": told or None, ("unsent" if told is None else "unmarked"): str(e)}
    return {"recorded": True, "told": told or None}


def tick(clock=time.time, fx=None, github=prstate.read, probe=prstate.marks):
    """One pass of cos serve's loop on every key that is due and each PR probe (prstate.marks) finds changed, read with one
    github call (prstate.read's facts and causes). False when another pass runs: one pass at a time holds
    <state root>/wakes.lock."""
    root = db_path().parent
    root.mkdir(parents=True, exist_ok=True)
    with open(root / "wakes.lock", "a") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        start = clock()
        got, why, seen = due_reads(start, github, probe)
        apply(got, why, clock, fx or Effects(), seen, start)
    return True


def tree(key):
    """A Branch doc's key (owner/repo branch) as the tree URL its read asks GitHub for."""
    return "https://github.com/{}/tree/{}".format(*key.split(" ", 1))


def changed(docs, due, probe):
    """The keys of the PRs in docs, last read open and not in due, whose mark probe finds other than the one their last
    read stored, so what came after that read's answer counts however many probes missed it. A PR that
    probe could not read counts as unchanged; one stderr line counts them and names their most frequent cause."""
    quiet = {key: doc["last"].get("mark") for (kind, key), doc in docs.items()
             if kind == "PR" and "due" in doc and key not in due and (doc.get("last") or {}).get("state") == "OPEN"}
    got, why = probe(list(quiet)) if quiet else ({}, {})
    if why:
        print(f"cos wakes: the probe could not read {len(why)} of {len(quiet)} PRs ({common(why.values())}); each is "
              "read at its delay", file=sys.stderr, flush=True)
    return [key for key, was in quiet.items() if got.get(key) and got[key] != was]


def common(causes):
    """The most frequent of causes, on one line."""
    causes = list(causes)
    return prstate.one_line(max(sorted(set(causes)), key=causes.count))


def within(now):
    """The latest due a pass begun at now reads."""
    return now + min(DRIFT_S, HOT / 2)


def due_reads(now, github, probe):
    """({key: facts or None}, {key: why its read failed}, {PR key: its hurried count as read}) for each PR and pushed
    branch due a read by now (DRIFT_S on), each PR changed since its last read (changed), and each pushed branch of a
    repo with one of those PRs (so a push at its head is promoted before its read can end it), from github; when no key
    of a read that holds a PR was read, a line on stderr naming the cause most of its PRs share."""
    docs, soon = read(), within(now)
    seen = {key: doc.get("hurried", 0) for (kind, key), doc in docs.items()
            if kind == "PR" and doc.get("due", soon + 1) <= soon}
    seen.update((key, docs["PR", key].get("hurried", 0)) for key in changed(docs, seen, probe))
    repos = {prstate.repo_of(key).lower() for key in seen}
    keys = [*seen, *(tree(key) for (kind, key), doc in docs.items() if kind == "Branch" and doc.get("subscribers")
                     and (doc.get("due", soon + 1) <= soon or key.split(" ", 1)[0] in repos))]
    got, why = github(keys) if keys else ({}, {})
    prs = [k for k in keys if is_pr(k)]
    if prs and all(k in why for k in keys):
        print(f"cos wakes: GitHub answered none of {len(prs)} PR reads ({common(why[k] for k in prs)}); nothing "
              "observed, each is read again at its delay", file=sys.stderr, flush=True)
    return got, why, seen


def guarded(kind, key, clock, step, *args):
    """step(*args)'s value; an exception costs that step alone: a stderr line naming key, whose next read moves on, and
    None. An Error (wakes.db locked or unwritable), from step or from that write, ends the pass, before another
    effect."""
    try:
        return step(*args)
    except Error:
        raise
    except Exception as exc:
        print(f"cos wakes: {kind} {key}: {step.__name__}: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        with editing(kind, key) as doc:
            if "due" in doc:
                doc["due"] = clock() + POLL


def apply(reads, why, clock, fx, seen, start):
    """The effects a killed pass left asked for, so a newer read supersedes none unsent, but the end notices and closes
    of a PR read here, which wait for its read; then reads applied, PRs then branches (each picking its PR among this
    pass's PR reads and its own), each with the cause of its failed read in why, read from start and, in seen, a PR's
    hurried count as read, then the timers due, the effects asked for, none the first drain tried, and the duties,
    those of a read for each PR whose read this pass stored."""
    ran, held = set(), set()
    drain(clock, fx, ran, reads, held)
    prs = [facts for key, facts in reads.items() if is_pr(key) and facts]
    stored = {key for key, facts in reads.items() if is_pr(key) and guarded(
        "PR", key, clock, observed, key, facts, seen.get(key), start, clock, fx, key in held)}
    for url, facts in reads.items():
        m = not is_pr(url) and prstate.TREE.fullmatch(url)
        if m:
            key = f"{m[1]}/{m[2]}".lower() + f" {m[3]}"
            guarded("Branch", key, clock, branch_read, key, facts, why.get(url), start, clock, prs)
    docs = read()
    for (kind, key), doc in docs.items():
        if fired(kind, key, doc, clock(), docs.get(rules.ROW) or {}):
            guarded(kind, key, clock, fire, kind, key, clock)
    drain(clock, fx, ran, (), set())
    for kind, url in read():
        if kind == "PR":
            guarded("PR", url, clock, duties, url, url in stored, clock, fx)


def observed(key, facts, seen, start, clock, fx, held=False):
    """Applies a read of PR key begun at start (observe), the logs of its failed checks (logs) and, each time it reads
    ready, whether its base moved over its files (fx.moved) read first, outside the transaction; its next read is due
    HOT after start while it is busy (hot) or its wake is held (confirming), else POLL, facts None (a failed read) too.
    An earlier due stands when it was asked for since the read began (hurry: a hurried count other than seen, the one it
    was read at), or when the read failed ahead of it. held is whether a pause held it in the pass's first
    drain, though it may be over by now. True when it stored a read."""
    def derived(doc, now, table):
        prior = dict(prstate.object_prior(doc, rules.named(table, key, now)), moved=moved)
        return facts and prstate.derive(prstate.check_facts(facts), prior, now)

    def unasked(s):
        return moved is None and s and s["state"] == "OPEN" and s["ready"]
    moved = None  # fx.moved's answer, {} for none, once asked
    while True:
        doc, table, now = read_pr(key), read_rules(), clock()
        s = derived(doc, now, table)
        if unasked(s):
            moved = fx.moved(s) or {}
            s = derived(doc, now, table)
        tails = s and logs(doc, prstate.only(s, rules.dropped(table, key, now)), fx)
        with write() as tx:
            doc, now = tx.get("PR", key), clock()
            table = tx.get(*rules.ROW)
            s, dropped = derived(doc, now, table), rules.dropped(table, key, now)
            if unasked(s):  # an ack since the first derive left it ready
                continue
            if s and "viewer" in facts:
                s["viewer"] = facts["viewer"]
            if tails:
                s["logs"] = tails
            asked, hurried = doc.get("due"), doc.get("hurried", 0)
            if s:
                rearm(doc, s, dropped)
                observe(doc, s, now, dropped, held or rules.paused(table, key, now))
            if "due" in doc:
                last = s or doc.get("last") or {}
                busy = last.get("state") and hot(last, now) or confirming(doc, dropped)
                doc["due"] = start + (HOT if busy else POLL)
                if asked is not None and (seen is not None and hurried != seen or not s and asked > within(start)):
                    doc["due"] = min(doc["due"], asked)
            tx.put("PR", key, doc)
            return bool(s)


def branch_read(key, facts, why, start, clock, prs):
    """A read of the branch key ("owner/repo branch"; facts: its first open PR's head, or None), begun at start,
    promotes the branch to the PR of its repo find_pr picks at its newest push among prs, this pass's PR reads, and
    facts; a read that failed (why) promotes nothing, so no branch moves on what an earlier read
    left. It adds the branch's entries to that PR and leaves it due, and changes no end: the PR's own next read tells
    them an end not yet recorded, or reopens it (observe)."""
    (repo, branch), now = key.split(" ", 1), clock()
    with write() as tx:
        b = tx.get("Branch", key)
        subs = subscribers(b)
        if not subs:
            return
        newest = max((s["push"] for s in subs if s["push"]), key=lambda p: p["at"], default=None)
        b["due"] = start + (HOT if now - (newest["at"] if newest else 0) < FRESH_S else POLL)
        # A PR of another repo whose head is this branch (a fork's) is no PR of this branch.
        mine = [p for p in [*prs, facts] if p and is_pr(p.get("url")) and prstate.repo_of(p["url"]).lower() == repo]
        found = why is None and prstate.find_pr(mine, repo, branch, newest and newest["sha"])
        if found:
            url = change_key(found["url"])
            doc = tx.get("PR", url)
            for s in subs:
                subscribed(doc, subscriber(s, iso(now)), False, False, now)
                if s["status"] == "declined":
                    declined(doc, s["conv"], now)
            doc.setdefault("due", 0)
            tx.put("PR", url, doc)
            # Later pushes go straight to this PR until it ends (push); the branch is pruned a week after the last.
            b = {"pr": {"url": url, "at": max(s["push"]["at"] for s in subs)}}
        tx.put("Branch", key, b)


def fired(kind, key, doc, now, table):
    """Whether doc has a timer due at now: an ack or retry timer of a wake that does not wait (waits), or a prune a week
    after a PR's end, whatever its reads, once it owes no notice, no send (owes) and no close (one due, or its pop-up:
    close_popup), or a week after a branch's last push. While the PR is paused its ack timer is due at each pass,
    which moves it an ack delay on (fire)."""
    if kind == "Branch":
        ats = [s["push"]["at"] for s in subscribers(doc) if s["push"]] + ([doc["pr"]["at"]] if doc.get("pr") else [])
        return bool(ats) and max(ats) + PRUNE_S <= now
    pending = doc.get("pending") or {}
    timed = pending.get("phase") == "delivered" if rules.paused(table, key, now) else \
        pending.get("phase") in ("delivered", "retry") and pending["due"] <= now \
        and not waits(doc, pending["key"], rules.dropped(table, key, now))
    return timed or \
        bool(doc.get("ended")) and not doc.get("telling") and prstate.epoch(doc["ended"]["at"]) + PRUNE_S <= now \
        and not any(owes(r) for rows in ("acks", "decisions") for r in doc.get(rows) or []) \
        and not any((mine.get("close") or {}).get("due") is not None or close_popup(doc, who)
                    for who, mine in (doc.get("sessions") or {}).items())


def fire(kind, key, clock):
    with write() as tx:
        doc, now, table = tx.get(kind, key), clock(), tx.get(*rules.ROW)
        if fired(kind, key, doc, now, table):
            if kind == "Branch" or doc.get("ended"):
                doc.clear()
            elif rules.paused(table, key, now):
                doc["pending"]["due"] = now + ack_delay()
            else:
                timeout(doc, now)
            tx.put(kind, key, doc)
    if kind == "PR" and not doc:
        shutil.rmtree(sends(key), ignore_errors=True)  # its rows' send locks, none of which a row owes now


def drain(clock, fx, ran, reads, held):
    """Runs each effect a PR doc asks for (asked) and not in ran, the effects this pass already tried (an end notice by
    its PR and recipient alone, so a new read's end does not ask it again), adding it there, until none is left, but
    an end notice or close of a PR in reads: each on its doc read again just before, and only while that doc still
    asks for it, so one that fails goes again at the next pass. Each PR it finds paused, listing or running its effects
    or as an effect's own check refuses its send, goes in the set held, and an effect a pause kept from going is asked
    for again in the next round."""
    while True:
        todo, docs, now = {}, read(), clock()
        table = docs.get(rules.ROW) or {}
        for (kind, url), doc in docs.items():
            if kind == "PR" and rules.paused(table, url, now):
                held.add(url)
            for job in asked(url, doc, now, table) if kind == "PR" else ():
                name = json.dumps([url, job[0].__name__, *job[1:]], sort_keys=True)
                if name not in ran and not (url in reads and job[0] in (tell_end, reap)):
                    todo[name] = (url, job)
        if not todo:
            return
        for name, (url, job) in todo.items():
            doc, table, now = read_pr(url), read_rules(), clock()
            if rules.paused(table, url, now):
                held.add(url)
                continue
            ran.add(name)
            if job in asked(url, doc, now, table) and \
                    guarded("PR", url, clock, job[0], url, doc, *job[1:], clock, fx) == "paused":
                held.add(url)
                ran.discard(name)


def reoffered(doc):
    """Whether doc's missed wake is on offer to a session, so nobody is told yet that none can take it."""
    pending, missed = doc.get("pending") or {}, doc.get("missed") or {}
    return pending.get("phase") == "offered" and pending["key"] == missed.get("key")


def owed(doc, dropped=frozenset()):
    """(what, due, job) for each effect doc asks for, job its step and the step's arguments: the offer pending, each end
    notice being told, each close not answered, each question an ack --ask and each rejection a decide recorded and
    did not send (owes; due CLAIM_S after its record, so the call that wrote it sends it first), and the pop-up of a
    missed wake an offline entry could take, none while it is on offer (reoffered); no offer nor pop-up of a wake that
    waits (waits)."""
    pending = doc.get("pending") or {}
    if pending.get("phase") == "offered" and not waits(doc, pending["key"], dropped):
        yield "offer", prstate.epoch(pending["at"]) or 0, (offer_wake, pending)
    for who, at in (doc.get("telling") or {}).items():
        yield "end notice", prstate.epoch(at) or 0, (tell_end, who)
    for who, mine in (doc.get("sessions") or {}).items():
        if (mine.get("close") or {}).get("due") is not None:
            yield "close", mine["close"]["due"], (reap, who, mine["close"])
    for rows, what, step in (("acks", "question", ask_human), ("decisions", "rejection", tell_reject)):
        for row in doc.get(rows) or []:
            if owes(row):
                yield what, (prstate.epoch(row["at"]) or 0) + CLAIM_S, (step, row)
    missed = doc.get("missed")
    if missed and not reoffered(doc) and not waits(doc, missed["key"], dropped) \
            and missed["key"].split("/")[0] not in (doc.get("notified") or {}) \
            and any(s["status"] == "offline" for s in subscribers(doc)):
        yield "missed pop-up", 0, (pop_missed, missed)


def asked(url, doc, now, table):
    """The job of each effect url's doc owes that is due at now, under the rules' doc table; none while url is paused."""
    return [] if rules.paused(table, url, now) else [
        job for _, due, job in owed(doc, rules.dropped(table, url, now)) if due <= now]


def offer_wake(url, doc, pending, clock, fx):
    """Delivers the offered wake (resuming a gone session), its CI round from 2, its PR's note and its footer naming the
    next, and reports the answer: one to an entry gone or declined since is reported unsent, which offers the wake on.
    The rules are read here, just before the send: a wake that waits (waits), or that a hook took since, is left as it
    is, and one its PR's pause holds too, which returns "paused"."""
    import effects
    result, why = None, ""
    to, key = pending["to"], pending["key"]
    doc, table, now = read_pr(url), read_rules(), clock()
    dropped, offered, paused = rules.dropped(table, url, now), doc.get("pending") or {}, rules.paused(table, url, now)
    if (offered.get("gen"), offered.get("phase")) != (pending["gen"], "offered"):
        return
    if paused or waits(doc, key, dropped):
        return "paused" if paused else None
    last = prstate.only(doc.get("last") or {}, dropped)
    entry, mine = sub_of(doc, to) or {}, (doc.get("sessions") or {}).get(to) or {}
    ci = effects.ci_round(mine.get("ci"), url, to, last) if last.get("wake_key") == key else None
    if entry.get("status", "declined") != "declined":
        note, text = rules.note_line(table, url, now), (packet(url, doc, dropped, fx, ci), pending["next"])
        result, why, *_ = delivered(url, fx, "wake", {
            "conv": to, "pane": entry.get("pane") or None, "cwd": entry.get("cwd") or "", "resume": True,
            "packet": wake_text(*text, note), "same": f"{url} {key}"})
    got = {"delivered": "delivered", "resumed": "delivered", "failed": "failed"}.get(result, "unread")
    with editing("PR", url) as doc:
        now = clock()
        if doc:
            if got == "delivered":
                session_of(doc, to).update(wake={"key": key, "at": int(now)}, **({"ci": ci} if ci else {}))
            report(doc, to, key, pending["gen"], got, why, result == "resumed", now)


def delivered(url, fx, what, request):
    """fx's answer to request, the what of PR url, after a stderr line (cos serve's log) naming the session and the
    cause when it did not deliver."""
    got = fx.deliver(request)
    if got[0] not in ("delivered", "resumed"):
        print(f"cos wakes: PR {url}: the {what} to {request['conv']} went {got[0]}: {prstate.one_line(got[1])}",
              file=sys.stderr, flush=True)
    return got


def tell_end(url, doc, who, clock, fx):
    """Tells who its PR ended, never resuming it, and reports the answer to that end (its telling at): failed (gone or
    elsewhere) is given up, unknown goes again (end_report), and an entry declined or gone before it goes is told
    nothing, its notice retired, but one told already (the cutover's notice, which arms the close the import
    carried unfinished), which goes whatever its entry did since, as that close would have gone on."""
    at, entry, result, notice = doc["telling"][who], sub_of(doc, who) or {}, "declined", None
    if entry.get("status", "declined") != "declined" or who in (doc.get("told") or {}):
        text = f"cos: {url} {doc['last']['state'].lower()}; nothing more comes. Carry on with what waited on it, if anything."
        result, _, *more = delivered(url, fx, "end notice", {"conv": who, "pane": entry.get("pane") or None,
                                                             "cwd": entry.get("cwd") or "", "packet": text,
                                                             "resume": False, "fyi": url})
        notice = "delivered" if result == "delivered" else "gone" if more and more[0].get("gone") is True else "missed"
    with editing("PR", url) as doc:
        end_report(doc, who, at, result in ("delivered", "resumed", "failed"), notice, clock())


def asks_close(doc, who, close):
    """Whether doc still asks for who's close: it reads merged or closed and counts who told at close's told."""
    return (doc.get("last") or {}).get("state") in ("MERGED", "CLOSED") \
        and (doc.get("told") or {}).get(who) == close["told"]


def close_popup(doc, who):
    """who's close while the pop-up that asks the human for it by hand is owed: its last try answered unknown, nothing
    popped it up and doc still asks for it (asks_close), whether or not who declined; else None."""
    c = ((doc.get("sessions") or {}).get(who) or {}).get("close") or {}
    return c if c.get("result") == "unknown" and c.get("due") is None and not c.get("popped") \
        and asks_close(doc, who, c) else None


def reap(url, doc, who, close, clock, fx):
    """Closes the task who leads on the ended PR, while it reads ended and who told (asks_close), whether or not who
    declined since: close_idle before the bound (busy asks again BUSY_S on), close from it; an unknown answer asks
    again, REAPS times in all. A close its doc no longer asks for (a reopen, a new end), before it goes or once an
    answer that would ask again comes, is cancelled, which pops nobody up."""
    idle, result, entry = clock() < close["by"], None, sub_of(doc, who) or {}
    if asks_close(doc, who, close):
        kind = "close_idle" if idle else "close"
        result, why, *_ = delivered(url, fx, kind, {"conv": who, kind: url, "notice": close["notice"],
                                                    "pane": entry.get("pane") or None, "end": close["told"]})
        result = result if result in CLOSE_REPLIES[kind] else "unknown"
    with editing("PR", url) as doc:
        now, mine = clock(), (doc.get("sessions") or {}).get(who) or {}
        if mine.get("close") != close:
            return
        if result is None or result in ("unknown", "busy") and not asks_close(doc, who, close):
            mine["close"] = dict(close, due=None, result="cancelled")
        elif idle and result == "busy":
            mine["close"] = dict(close, busy=close["busy"] + 1, due=min(now + BUSY_S, close["by"]))
        else:
            again = result == "unknown" and close["try"] < REAPS
            mine["close"] = dict(close, result=result, why=why, at=int(now), **{"try": close["try"] + again},
                                 due=(close["by"] if idle else now + ack_delay()) if again else None)


def duties(url, read, clock, fx):
    """The once-per-head effects url's doc asks for, each sent while the doc, read again just before it, still asks for
    it, and marked in its own write: for a PR whose read this pass stored (read), re-request reviewers past the head (a
    failure pops up while the PR still has an entry to do it for, and is marked only once it did, so a later read asks
    again) and pop up a ready watched PR; for any, pop up a close left unknown that the doc still asks for
    (close_popup). A pause holds each, checked just before it."""
    def unpaused():
        return {} if rules.paused(read_rules(), url, clock()) else read_pr(url)
    label, doc = "{}/{}#{}".format(*change_ref(url)[1]), unpaused()
    last = doc.get("last") or {}
    if read and last.get("state") == "OPEN" and duty_session(doc):
        who = [r for r in last.get("rerequest") or [] if (doc.get("rerequested") or {}).get(r) != last["sha"]]
        if who:
            if fx.rerequest(url, last["number"], who) or duty_session(unpaused()) and fx.popup(
                    f"cos {label}: re-requesting review from {', '.join(who)} on {url} failed; request it yourself"):
                marked(url, lambda d: d.update(rerequested=keep(d.get("rerequested"), last["sha"], *who)))
    doc = unpaused()
    last = doc.get("last") or {}
    if read and last.get("state") == "OPEN" and last.get("ready") is True and watched(subscribers(doc)) \
            and last["sha"] not in (doc.get("popped") or {}):
        checks = (last.get("checks") or {}).get("rollup") or ""
        if fx.popup(f"cos {label}: {last.get('title') or ''} {url} is ready to merge (review "
                    f"{last.get('review') or ''}, {'no checks' if checks == 'NONE' else prstate.blocked(last) or 'checks green'}"
                    "); cos queue lists it"):
            marked(url, lambda d: d.update(popped=keep(d.get("popped"), iso(clock()), last["sha"])))
    for who in list(doc.get("sessions") or {}):
        c = close_popup(unpaused(), who)
        if c and fx.popup(f"cos {label}: {url} ended, and the task {who} leads on it was not closed here: {c['why']}; "
                          "run cos close <task> by hand"):
            marked(url, lambda d, who=who, c=c: ((d.get("sessions") or {}).get(who) or {}).get("close") == c
                   and d["sessions"][who]["close"].update(popped=True))


def read_pr(url):
    """url's PR doc, read by its key alone; {} for none."""
    return read(only=("PR", url)).get(("PR", url)) or {}


def read_rules():
    """The rules' doc (rules.py); {} for none."""
    return read(only=rules.ROW).get(rules.ROW) or {}


def question(url, doc, row, fx):
    """Pops the human up with row's question, an ack --ask, and its session's resume line; whether it went out."""
    import effects
    entry = sub_of(doc, row["conv"]) or {}
    hint = effects.resume_hint({"fields": {"owner": row["conv"], "cwd": entry.get("worktree") or ""}})
    return fx.popup(f"cos {url}: {entry.get('address') or row['conv']} asks you: {row['reason']} (its session: {hint})")


def ask_human(url, doc, row, clock, fx):
    """Pops the human up with row's question, one its cos ack did not record (question), while it holds the row's send
    lock and the row still owes it (sending), and records it popped once it went; one that did not go stays owed, for
    the next pass."""
    with sending(url, "acks", row, wait=False) as current:
        if owes(current or {}) and question(url, doc, row, fx):
            receipt(url, "acks", row, popped=True)


def reach(url, doc, row, fx):
    """The address of the first active entry of doc, the owner first, Reason reaches with row's rejection, each sent
    only while the PR's doc, read again once Reason named its address, has it active, to that address, else the one
    the doc holds now; once each is tried, the same for each active entry of the doc read again that none tried, until
    none is left; "" for none."""
    text, tried = REJECTED.format(url=url, sha=row["sha"][:7], reason=row["reason"]), set()
    while True:
        todo = sorted((s for s in subscribers(doc) if s["status"] == "active" and s["conv"] not in tried),
                      key=lambda s: s["conv"] != doc.get("owner"))
        if not todo:
            return ""
        for target in todo:
            tried.add(target["conv"])
            found = fx.address(target["conv"])
            entry = sub_of(read_pr(url), target["conv"]) or {}
            address = found or entry.get("address")
            if entry.get("status") == "active" and address and fx.send(address, text):
                return address
        doc = read_pr(url)


def tell_reject(url, doc, row, clock, fx):
    """Sends row, a reject its cos decide did not record (reach), while it holds the row's send lock and the row still
    owes it (sending), and records who got it in the row's told, "" when the PR has no active entry left; one that
    reached none of its active entries stays owed, for the next pass."""
    with sending(url, "decisions", row, wait=False) as current:
        if owes(current or {}):
            told = reach(url, doc, row, fx)
            if told or not any(s["status"] == "active" for s in subscribers(read_pr(url))):
                receipt(url, "decisions", row, told=told)


def pop_missed(url, doc, missed, clock, fx):
    """Pops the human up with the missed wake and each offline entry's resume line, newest push first, an Antigravity
    one's with the cause, or the cause alone when its pane is open, and marks its head notified once it went."""
    import agy
    import effects
    gone = sorted((s for s in subscribers(doc) if s["status"] == "offline"), key=lambda s: -((s["push"] or {}).get("at") or 0))
    sha, flags = missed["key"].split("/")[0], " ".join(prstate.key_flags(missed["key"]))
    reopen, still = [], ""
    for s in gone:
        hint = effects.resume_hint({"fields": {"owner": s["conv"], "cwd": s["worktree"]}})
        cause = ((s.get("offline") or {}).get("why") or "").replace("deliver failed: ", "", 1) \
            if s["conv"].startswith("antigravity:") else ""
        if cause.startswith(agy.OPEN):  # nothing to reopen: the cause says what to do in the pane
            still += f" {s['conv']} in {rules.shown(s['worktree'] or '~')}: {rules.shown(cause)}."
        else:
            reopen.append(hint + (f" ({rules.shown(cause)})" if cause else ""))
    hints = (f" Reopen one: {'; '.join(reopen)}" + ("." if still else "") if reopen else "") + still
    if fx.popup(f"cos {url} needs {flags} and no subscriber can take it.{hints}"):
        marked(url, lambda d: d.update(notified=keep(d.get("notified"), True, sha)))


def sends(url):
    """The folder of url's send locks (sending), pruned with its doc."""
    return db_path().parent / "sends" / hashlib.sha256(url.encode()).hexdigest()[:32]


def send_lock(url, rows, row):
    """The send lock of row, of url's doc's rows (acks or decisions) as written (sending)."""
    return sends(url) / (hashlib.sha256(json.dumps([rows, row], sort_keys=True).encode()).hexdigest()[:32] + ".lock")


@contextlib.contextmanager
def sending(url, rows, row, wait=True):
    """Holds the send lock of row, of url's doc's rows (acks or decisions) as written, which each sender of its
    question or rejection holds while it sends, so one sends at a time; the lock goes when the block ends or its
    process exits. Yields row as the doc holds it once the lock is held, its receipt maybe set by another sender since,
    else None: the row is gone, or, without wait, another sender holds the lock."""
    receipt_of, path = "popped" if rows == "acks" else "told", send_lock(url, rows, row)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(path, "a")
    except OSError as e:
        raise Error(f"{path}: {e}") from None
    with fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            yield None
            return
        yield next((r for r in read_pr(url).get(rows) or [] if dict(r, **{receipt_of: None}) == row), None)


def receipt(url, rows, row, **fields):
    """fields set on the row of url's doc's rows (acks or decisions) that is row, while it is, and those rows kept
    again (kept), so a row older than the last KEPT that no longer owes a send leaves them."""
    def settle(d):
        found = [r for r in d.get(rows) or [] if r == row]
        for r in found:
            r.update(fields)
        if found:
            d[rows] = kept(d[rows])
    marked(url, settle)


def marked(url, change):
    """change applied to url's doc in its own write, unless the doc is gone."""
    with editing("PR", url) as doc:
        if doc:
            change(doc)


class Effects:
    """The outside a pass reaches: this machine's deliver, the human's pop-up, GitHub's reviewers, the WAKE packet,
    Reason, and the verify records and clones verify.moved reads."""

    def __init__(self):
        import deliver
        import effects
        self.host, self.effects, self.popup = deliver, effects, deliver.popup
        self.packet, self.logs = effects.packet, prstate.logs

    def deliver(self, request):
        try:
            return self.host.act(request)
        except Exception as e:  # as cos teammate host answered: unknown now, and the pass goes on
            return "unknown", f"deliver failed here: {type(e).__name__}: {e}"

    def rerequest(self, url, number, who):
        return self.effects.request_reviewers(url, number, who, timeout=60)

    def moved(self, s):
        import verify
        return verify.moved(verify.read(s["sha"]) or {}, s, fetch=True)

    def address(self, conv):
        found = self.effects.conversation_address(conv, timeout=60)
        return found if isinstance(found, str) else ""

    def send(self, address, text):
        return self.effects.run(self.effects.REASON, "send", address, text, timeout=60)[0]


def main(argv):
    """cos wakes: one pass, as cos serve runs each minute."""
    if argv:
        print("usage: cos wakes", file=sys.stderr)
        return 2
    try:
        if not tick():
            print("cos wakes: another pass holds wakes.lock", file=sys.stderr)
    except Error as e:
        print(f"cos wakes: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
