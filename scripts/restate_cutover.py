#!/usr/bin/env python3
"""Carries this machine's Restate state into <state root>/wakes.db once, before `cos install-launchd --refresh`
retires restate-server: `make install` runs it first and stops when it exits 1.

It reads restate-server's admin SQL API (COS_RESTATE_ADMIN, default http://127.0.0.1:19070) with one SELECT and
writes through wakes.py in one transaction, ending with the ("Cutover", "restate") row, which holds the counts it
prints. With that row in wakes.db it reads nothing, writes nothing and exits 0.

This machine's entries: an old entry is this machine's when its person, read as ingress.py's UPGRADES read it (its
person, else its address's machine), is machine.json's person, which each hook stamped on the entries it wrote; an
entry that names no machine is not carried. The other old rules hold too: one entry per conversation, the first, and
none without one; owner, which UPGRADES reads as the conversation, is dropped, since wakes keys an entry by it; cwd is
the worktree when unset.

Carried, for each PR not ended that has an entry of this machine (imported: prs, entries): those entries; its last,
no_checks, acks, decisions, ready, delivered, missed, notified (so a missed wake's pop-up is not shown twice) and wake;
its owner when that is one of those entries; due 0, so the first pass reads it; and its pending, while its wake is the
one pending (else skipped: stale, and its key goes from delivered, so the first read offers it again), as:
- offered to one of those entries: offered again by the first pass, its footer naming the next as offer does
  (reoffered);
- delivered to one, or a retry: its timer armed an ack delay from now (armed);
- held by any other session (another machine's, or an earlier build's Owner key): its ack timer due now, so the first
  pass offers it on to this machine's entries (handed_on).
Each Owner's wake and CI round for the PR go to the PR doc's sessions[conv] for each of those entries (sessions); the
reviewers it re-requested and the ready pop-ups it showed, with the PR's own older marks, go to rerequested
({reviewer: sha}, a mark at the PR's head kept over another) and popped, whichever Owner held them.
A PR that ended under a week ago (PRUNE_S) and has an entry of this machine (ends) keeps those entries, its last and
ended, and its told and telling of those entries, unread (no due), and for each entry told, the close its Owner had
not finished (no reply for that told, or unknown before its REAPS-th try) as sessions[conv].close, due now, at the
next try, bound an ack delay after told, with notice missed as a reap that names none (closes).
Each branch keeps its entries of this machine, due 0 (branches), and its pointer to a PR wakes.db holds after the
import (pointers).
A PR or branch doc wakes.db already holds, a hook or the loop of this cos having written it first (merged), keeps
what it holds, its entries first, then gains the entries of other conversations and each field it lacks; but while
it holds a read of its own (last), which is newer, it gains none of a read's fields (READ), and the pending it does
not gain takes its key from delivered as a stale one does.

Skipped: PRs that ended a week ago or more (ended); PRs whose entries are all another machine's or name none, each
named on a line (elsewhere); entries of another machine (other_machine) or naming none (no_machine); a row, key or
entry no rule reads (unreadable); a branch left with neither entries nor pointer (bare_branches); an Owner with no
imported PR (owners). Not carried either: settle (a held wake waits out its settle again), backoff (a session that
missed a wake is offered it at once), an open PR's told and telling (a merged PR still telling its end tells each
entry again, and arms each close), the close of an Owner of an open PR (it belongs to an end the PR no longer reads,
or one the first pass tells again), and its offer, delivery and nudged records, which nothing reads.

With no admin answering it exits 0 with a line only when wakes.db holds the import or Restate never ran here:
launchd has no com.0xjgv.restate-server loaded, and its data dir (RESTATE_BASE_DIR in that job's plist, else
<state root>/.restate) is absent. Else it exits 1 naming why. It never deletes or moves that data dir.

usage: python3 scripts/restate_cutover.py
"""
import http.client
import json
import os
import plistlib
import subprocess
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
import machine  # noqa: E402
import prstate  # noqa: E402
import wakes  # noqa: E402

LABEL = "com.0xjgv.restate-server"
LAUNCH_DAEMONS = Path("/Library/LaunchDaemons")
MARKER = ("Cutover", "restate")
SQL = "SELECT service_name, service_key, key, value_utf8 FROM state WHERE service_name IN ('PR', 'Branch', 'Owner')"
# What ingress.py's DEFAULTS gave an old entry that lacks a field.
OLD_DEFAULTS = {"address": "", "worktree": "", "via": "", "pane": "", "status": "active", "since": "", "push": None,
                "offline": None}
CARRIED = ("last", "no_checks", "acks", "decisions", "ready", "delivered", "missed", "notified", "wake")
# A read's fields, which a doc that holds a read of its own does not gain.
READ = ("last", "no_checks", "ready", "wake", "pending", "missed", "owner", "ended", "told", "telling")
IMPORTED = ("prs", "entries", "sessions", "reoffered", "armed", "handed_on", "ends", "closes", "branches", "pointers",
            "merged")
SKIPPED = ("ended", "elsewhere", "other_machine", "no_machine", "unreadable", "stale", "bare_branches", "owners")


def shown(text):
    return text if text.isprintable() else json.dumps(text)


def query(admin):
    """(the admin's rows for SQL, None), else (None, why it gave none)."""
    request = urllib.request.Request(f"{admin}/query", data=json.dumps({"query": SQL}).encode(),
                                     headers={"content-type": "application/json", "accept": "application/json"})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=60) as done:
            found = json.loads(done.read())
    except (OSError, ValueError, http.client.HTTPException) as e:
        return None, str(e)
    rows = found.get("rows") if isinstance(found, dict) else None
    return (rows, None) if isinstance(rows, list) else (None, f"no rows in {str(found)[:200]}")


def base_dir(plist):
    try:
        return Path(plistlib.loads(plist.read_bytes())["EnvironmentVariables"]["RESTATE_BASE_DIR"])
    except (OSError, plistlib.InvalidFileException, KeyError, TypeError):
        return None


def ran_here():
    """Why Restate counts as having run here, or None: launchd has its job loaded, or its data dir is present."""
    for domain in (f"gui/{os.getuid()}", "system"):
        try:
            done = subprocess.run(["launchctl", "print", f"{domain}/{LABEL}"], capture_output=True, timeout=20,
                                  stdin=subprocess.DEVNULL)
        except OSError:  # no launchctl, so no launchd ran it
            break
        except subprocess.TimeoutExpired:
            return f"launchctl print {domain}/{LABEL} did not answer in 20 s"
        if done.returncode == 0:
            return f"launchd has {domain}/{LABEL} loaded"
    plists = [Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist", LAUNCH_DAEMONS / f"{LABEL}.plist"]
    for data in [*filter(None, map(base_dir, plists)), wakes.db_path().parent / ".restate"]:
        if data.exists():
            return f"its data dir {data} is present"
    return None


def entries(raw, me, tally):
    """(the entries of this machine in raw, an old PR's or branch's subscribers, in wakes' shape; the persons of the
    others), by the rules the module docstring names; tally counts the entries left out."""
    mine, others, seen = [], [], set()
    for s in raw if isinstance(raw, list) else []:
        conv = s.get("conv") if isinstance(s, dict) else None
        if not isinstance(conv, str) or not conv:
            tally["unreadable"] += 1
            continue
        if conv in seen:
            continue
        seen.add(conv)
        s = {**OLD_DEFAULTS, **s}
        person = s.get("person") or s["address"].partition("/")[0]
        if person != me:
            tally["other_machine" if person else "no_machine"] += 1
            others.append(person)
            continue
        try:
            entry = wakes.subscriber(dict(s, cwd=s.get("cwd") or s["worktree"]), s["since"])
        except ValueError:
            tally["unreadable"] += 1
            continue
        mine.append(dict(entry, status=s["status"], offline=s["offline"]))
    return mine, others


def carried(old, subs, owner, now, tally):
    """old's pending as wakes keeps it, or None: see the module docstring. A pending an earlier build wrote with no
    phase was delivered, and one with no tried had tried none."""
    pending, wake = old.get("pending"), old.get("wake")
    if not pending:
        return None
    if (wake or {}).get("key") != pending.get("key"):
        tally["stale"] += 1
        return None
    p = {"phase": "delivered", "tried": [], **pending}
    if p["to"] not in {s["conv"] for s in subs}:
        tally["handed_on"] += 1
        return dict(p, phase="delivered", due=now)
    if p["phase"] == "offered":
        tally["reoffered"] += 1
        return dict(p, next=wakes.footer_next([s for s in wakes.walk(subs, owner, p["tried"]) if s["conv"] != p["to"]]))
    tally["armed"] += 1
    return dict(p, due=now + wakes.ack_delay())


def marks(old, held, head):
    """The PR's rerequested and popped, from its own older marks and held, its Owners' entries for it."""
    rerequested, popped = {}, {}
    for e in [{"rerequested": old.get("rerequested"), "ready": old.get("popped")}, *held]:
        for who, sha in (e.get("rerequested") or {}).items():
            if rerequested.get(who) != head:
                rerequested[who] = sha
        popped.update(e.get("ready") or {})
    return (dict(list(rerequested.items())[-wakes.KEPT:]),
            dict(sorted(popped.items(), key=lambda kv: str(kv[1]))[-wakes.KEPT:]))


def closes(url, old, owned, convs, now):
    """{conv: {"close": ...}} for each of convs the ended PR old told whose close its Owner had not finished: see the
    module docstring."""
    found, records = {}, dict(owned.get(url, []))
    for conv, told in (old.get("told") or {}).items():
        done = (records.get(conv) or {}).get("close") or {}
        done = done if done.get("told") == told else {}  # a reply to an earlier end of the PR is none to this one
        if conv in convs and isinstance(told, str) and done.get("result") not in ("delivered", "failed") \
                and done.get("try", 0) < wakes.REAPS:
            found[conv] = {"close": {"told": told, "notice": "missed", "by": (prstate.epoch(told) or now)
                                     + wakes.ack_delay(), "due": now, "try": done.get("try", 0) + 1, "busy": 0}}
    return found


def merged(had, doc):
    """(doc, as converted, over had, the doc wakes.db holds for its key, as the module docstring says; how many entries
    it gained)."""
    mine = had.get("subscribers") or []
    new = [s for s in doc.get("subscribers") or [] if s["conv"] not in {x.get("conv") for x in mine}]
    fields = {k: v for k, v in doc.items() if not (had.get("last") and k in READ)}
    return {**fields, **had, **({"subscribers": mine + new} if mine or new else {})}, len(new)


def convert(objects, me, now, held):
    """({(kind, key): doc} to write, the tally, [(url, persons)] for each PR left to another machine) from objects,
    {(service, key): state}, merging into held, {(kind, key): doc} wakes.db holds."""
    tally, docs, elsewhere, owned = Counter(), {}, [], {}
    for (service, key), state in sorted(objects.items()):
        if service == "Owner" and isinstance(state.get("prs"), dict):
            for url, e in state["prs"].items():
                if isinstance(e, dict):
                    owned.setdefault(url, []).append((key, e))
    for (service, url), old in sorted(objects.items()):
        if service != "PR":
            continue
        try:
            wakes.pr_key(url)
        except ValueError:
            tally["unreadable"] += 1
            continue
        end = prstate.epoch((old.get("ended") or {}).get("at") or "") if old.get("ended") else None
        if old.get("ended") and not (end and now - end < wakes.PRUNE_S):
            tally["ended"] += 1
            continue
        subs, others = entries(old.get("subscribers"), me, tally)
        if not subs:
            tally["elsewhere"] += 1
            elsewhere.append((url, others))
            continue
        convs, had = {s["conv"] for s in subs}, held.get(("PR", url)) or {}
        if end:
            doc = {"subscribers": subs, **{k: old[k] for k in ("last", "ended") if old.get(k)}}
            for name in ("told", "telling"):  # this machine's sessions alone: another machine tells and closes its own
                mine = {c: at for c, at in (old.get(name) or {}).items() if c in convs}
                if mine:
                    doc[name] = mine
            sessions = closes(url, old, owned, convs, now)
            if sessions:
                doc["sessions"] = sessions
            tally.update(ends=1, closes=len(sessions))
        else:
            owner = old.get("owner") if old.get("owner") in convs else None
            doc = {"subscribers": subs, "due": 0, **{k: old[k] for k in CARRIED if old.get(k)}}
            if owner:
                doc["owner"] = owner
            # A doc wakes.db holds with its own read gains no pending; one not carried, as a stale one, frees its key.
            pending = None if had.get("last") else carried(old, subs, owner, now, tally)
            if pending:
                doc["pending"] = pending
            elif old.get("pending") and isinstance(doc.get("delivered"), dict):
                doc["delivered"] = {k: v for k, v in doc["delivered"].items() if k != old["pending"].get("key")}
            sessions = {}
            for conv, e in owned.get(url, []):
                kept = {k: e[k] for k in ("wake", "ci") if e.get(k)}
                if conv in convs and kept:
                    sessions[conv] = kept
            if sessions:
                doc["sessions"] = sessions
            for name, value in zip(("rerequested", "popped"),
                                   marks(old, [e for _, e in owned.get(url, [])], (old.get("last") or {}).get("sha"))):
                if value:
                    doc[name] = value
            tally.update(prs=1, sessions=len(sessions))
        added = len(subs)
        if had:
            doc, added = merged(had, doc)
            tally["merged"] += 1
        docs[("PR", url)] = doc
        tally["entries"] += added
    tally["owners"] = sum(1 for (service, _), state in objects.items() if service == "Owner"
                          and not any(("PR", url) in docs for url in state.get("prs") or {}))
    for (service, key), old in sorted(objects.items()):
        if service != "Branch":
            continue
        repo = key.partition(" ")[0]
        if not wakes.BRANCH_KEY.fullmatch(key) or repo != repo.lower():
            tally["unreadable"] += 1
            continue
        subs, _ = entries(old.get("subscribers"), me, tally)
        doc = {"subscribers": subs, "due": 0} if subs else {}
        pr, had = old.get("pr"), held.get(("Branch", key))
        if isinstance(pr, dict) and (("PR", pr.get("url")) in docs or ("PR", pr.get("url")) in held):
            doc["pr"] = pr
            if "pr" not in (had or {}):  # a branch wakes.db holds keeps its own pointer
                tally["pointers"] += 1
        if not doc:
            tally["bare_branches"] += 1
            continue
        if had:
            doc = merged(had, doc)[0]
            tally["merged"] += 1
        docs[("Branch", key)] = doc
        tally["branches"] += 1
    return docs, tally, elsewhere


def parse(rows):
    """{(service, key): {state key: value}} from the admin's rows, and how many held no JSON value."""
    objects, bad = {}, 0
    for row in rows:
        try:
            objects.setdefault((row["service_name"], row["service_key"]), {})[row["key"]] = json.loads(row["value_utf8"])
        except (KeyError, TypeError, ValueError):
            bad += 1
    return objects, bad


def cutover():
    db = wakes.db_path()
    done = db.exists() and wakes.read().get(MARKER)
    if done:
        print(f"restate_cutover: {db} holds the Restate import of {done['at']}; nothing to do")
        return 0
    admin = (os.environ.get("COS_RESTATE_ADMIN") or "http://127.0.0.1:19070").rstrip("/")
    rows, why = query(admin)
    if rows is None:
        ran = ran_here()
        if ran is None:
            print(f"restate_cutover: no Restate ran here ({admin}/query: {shown(why)}); nothing to import")
            return 0
        print(f"restate_cutover: {admin}/query gave no state ({shown(why)}), yet Restate ran here ({ran}) and {db} "
              "holds no import: start restate-server on its data dir, then run make install again", file=sys.stderr)
        return 1
    me = (machine.read() or {}).get("person")
    if not me:
        print(f"restate_cutover: {machine.path()} names no Reason person, so this machine's entries cannot be told "
              "apart: run cos machine --write, then make install again", file=sys.stderr)
        return 1
    objects, bad = parse(rows)
    now = time.time()
    with wakes.write() as tx:
        raced = tx.get(*MARKER)
        if not raced:
            held = {(kind, key): doc for kind in ("PR", "Branch") for key, doc in tx.all(kind).items()}
            docs, tally, elsewhere = convert(objects, me, now, held)
            tally["unreadable"] += bad
            for (kind, key), doc in docs.items():
                tx.put(kind, key, doc)
            imported, skipped = ({k: tally[k] for k in names} for names in (IMPORTED, SKIPPED))
            tx.put(*MARKER, {"at": wakes.iso(now), "admin": admin, "person": me, "imported": imported,
                             "skipped": skipped})
    if raced:
        print(f"restate_cutover: {db} holds the Restate import of {raced['at']}; nothing to do")
        return 0
    read = Counter(service for service, _ in objects)
    print(f"restate_cutover: read {read['PR']} PR, {read['Branch']} Branch and {read['Owner']} Owner objects from "
          f"{admin}")
    print(f"restate_cutover: imported into {db}: " + " ".join(f"{k}={v}" for k, v in imported.items()))
    print("restate_cutover: skipped: " + " ".join(f"{k}={v}" for k, v in skipped.items()))
    for url, others in elsewhere:
        print(f"restate_cutover: not carried, no entry of this machine: {url} "
              f"({', '.join(shown(p) or 'none' for p in others) or 'no entry'})")
    return 0


def main(argv):
    if argv:
        print("usage: python3 scripts/restate_cutover.py", file=sys.stderr)
        return 2
    try:
        return cutover()
    except wakes.Error as e:
        print(f"restate_cutover: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
