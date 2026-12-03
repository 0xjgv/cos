#!/usr/bin/env python3
"""cos promises: each held promise and blocked wait_for in every ledger here, and whether its trigger holds now.

  cos promises          each one, each term and whether it holds now; it writes and sends nothing
  cos promises --auto   fire each whose terms all hold, as `cos serve` does each minute unless machine.json's
                        auto_promises is off; it prints each fire, and each term it could not read

A held promise is a request whose when (when.py) has not fired: `cos board` reads it held, owned by cos. Its terms
read the ledger's board (a task, a task in another ledger here, leads<N), the PR's object through the ingress (PR.get
on COS_RESTATE_INGRESS, as cos watchdog reads it), cos queue (its ready and stalled items, as cos start counts them
against COS_QUEUE_MAX), the clock and this machine's load average. A term that cannot be read does not hold this pass,
and its line says why; one ledger's failure never stops the others.

Firing files one inbox item on the request for the driver, from cos and keyed fired:<req>, under the ledger's
deliver.lock and only while no item in the request's history has that key, so it fires once whatever runs; then it
rings the ledger's live chief at its address now (flag.ring, as cos tell does). With no live chief the item waits in
the inbox, which the chief reads at its next start. A blocked task whose wait_for task is done or dropped fires the
same way, keyed fired:<task>:<the first 12 hex digits of wait_for's SHA-256> (two task names can outrun the 128
characters a key holds). Nothing of a promise lives outside its ledger, so a chief restart loses none.

Runs under the system python3 (3.9); stdlib only."""
import fcntl
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import board
import effects
import flag
import ingress
import prstate
import review_queue
import when
from claim import state_root

USAGE = "usage: cos promises [--auto]"
ENDED = ("done", "dropped")
# A pasted log can be a request's text: an item and its ring carry this much of it, then point at `ledger show`.
TEXT_MAX = 2000


class Unread(Exception):
    pass


def now():
    return time.time()


def other_board(name):
    ledger = Path(state_root()) / name
    if not (ledger / "events.jsonl").is_file():
        raise Unread(f"no ledger {name} here")
    found = effects.read_board(dict(os.environ, LEDGER_DIR=str(ledger)))
    if found is None:
        raise Unread(f"{name}: ledger read failed")
    return found


def pr_state(url):
    """The PR's state as its PR object last read it. The poller reads only a PR some session subscribed to, and its
    object is pruned days after the PR ends, so with no read state the term is unread until someone runs cos watch."""
    try:
        state = ingress.call("PR", prstate.pr_key(url), "get", timeout=5)
    except ingress.Error as exc:
        raise Unread(f"restate: {exc}") from None
    last = state.get("last") if isinstance(state, dict) else None
    if not (isinstance(last, dict) and last.get("state")):
        raise Unread(f"no PR object: run cos watch {url} so cos reads it")
    return last["state"]


def queue_size(_):
    try:
        objects = board.read()
    except ingress.Error as exc:
        raise Unread(f"restate: {exc}") from None
    items, problems, _, _ = review_queue.queue(read=([], objects))
    if problems:
        raise Unread("; ".join(problems))
    return sum(i["kind"] in ("ready", "stalled") for i in items)


def reader():
    """One pass's read(fn, key): fn(key) at most once a pass, as (its value, None), or (None, why) when unread."""
    done = {}

    def read(fn, key):
        if (fn, key) not in done:
            try:
                done[fn, key] = (fn(key), None)
            except Unread as exc:
                done[fn, key] = (None, str(exc))
        return done[fn, key]
    return read


def judge(term, here, read):
    """(whether term holds now, what was read); (None, why) when it cannot be read. here is its ledger's board."""
    kind, value = term.kind, term.value
    if kind == "time":
        left = value - now()
        return left <= 0, "passed" if left <= 0 else f"in {prstate.ago(left)}"
    if kind == "load":
        load = os.getloadavg()[0]
        return load < value, f"load {load:.1f}"
    if kind == "leads":
        n = sum(1 for t in here["tasks"] if t.get("lead") and t.get("state") not in ENDED)
        return n < value, f"{n} open with a lead"
    if kind == "queue":
        n, why = read(queue_size, None)
        return (None, why) if why else (n < value, f"{n} wait on the human")
    if kind == "pr":
        state, why = read(pr_state, value)
        return (None, why) if why else (state in ("MERGED", "CLOSED"), state.lower())
    ledger, tid = value
    found, why = (here, None) if ledger is None else read(other_board, ledger)
    if why:
        return None, why
    t = next((t for t in found["tasks"] if t.get("id") == tid), None)
    if t is None:
        return None, f"no task {tid}" + (f" in {ledger}" if ledger else "")
    return t.get("state") in ENDED, t.get("state")


def armed(field, state):
    """Whether a task in state still waits on its field: a request's when until it ends, a task's wait_for only while
    it is blocked (a wait_for on a task in any other state is stale)."""
    return state == "blocked" if field == "wait_for" else state not in ENDED


def due(env, tid, field, value, key):
    """tid's `ledger show` while it waits to fire: armed, its field still value, and no item keyed key in its history
    (it fired before); else None."""
    shown = effects.read_json(lambda d: isinstance(d, dict) and isinstance(d.get("history"), list),
                              "ledger", "show", tid, "--json", env=env)
    if shown is None:
        raise Unread(f"ledger show {tid} failed")
    still = armed(field, shown.get("state")) and (shown.get("fields") or {}).get(field) == value
    return shown if still and all(e.get("key") != key for e in shown["history"]) else None


def fire(ledger, tid, field, value, key, text):
    """File text(shown) on tid for the driver, keyed key, while `due`, under the ledger's deliver.lock, so two passes
    never both file it; then ring its chief. The line to print, or None when it is no longer due."""
    env = dict(os.environ, LEDGER_DIR=ledger)
    with open(Path(ledger) / "deliver.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        shown = due(env, tid, field, value, key)
        if shown is None:
            return None
        message = text(shown)
        ok, out, err = effects.run("ledger", "ask", tid, message, "--to", "driver", "--as", "cos", "--json",
                                   "--key", key, env=env)
    if not ok:
        return f"ledger ask failed, tried again next pass: {err.strip()}"
    n = json.loads(out)["seq"]
    return "fired: " + flag.ring(ledger, n, f"{message} (inbox #{n})")


def request_text(tid, shown):
    text = ((shown.get("fields") or {}).get("text") or "").strip()
    return text if len(text) <= TEXT_MAX else f"{text[:TEXT_MAX]}… (all of it: ledger show {tid})"


def waits(here):
    """Each held promise and each blocked task's wait_for on here, the ledger's board, as (its task, when or wait_for,
    its value)."""
    return [(r["id"], "when", r["when"]) for r in here.get("requests") or [] if r.get("status") == "held"] \
        + [(t["id"], "wait_for", t["fields"]["wait_for"]) for t in here["tasks"]
           if (t.get("fields") or {}).get("wait_for") and armed("wait_for", t.get("state"))]


def plan(tid, field, value, here):
    """(the fired key, the terms, the item's text from tid's `ledger show`) of tid's when or wait_for, value."""
    if field == "when":
        return f"fired:{tid}", when.parse(value), \
            lambda shown: f"FIRED {tid}: {request_text(tid, shown)} (when {value})"
    state = next((t.get("state") for t in here["tasks"] if t.get("id") == value), None)
    digest = hashlib.sha256(value.encode()).hexdigest()[:12]
    return f"fired:{tid}:{digest}", [when.Term("task", f"wait_for={value}", (None, value))], \
        lambda shown: f"FIRED {tid}: {value} is {state}; set {tid} active, clear wait_for and tell its lead."


def sweep(ledger, read, auto):
    """One pass over the ledger: with auto, fire each wait whose terms all hold; else print each."""
    label, env = Path(ledger).name, dict(os.environ, LEDGER_DIR=ledger)
    here = effects.read_board(env)
    if here is None:
        print(f"{label}: ledger read failed")
        return
    for tid, field, value in waits(here):
        try:
            key, terms, text = plan(tid, field, value, here)
            checks = [(t, *judge(t, here, read)) for t in terms]
            head = f"{label}/{tid}: " + ", ".join(
                f"{t.text} {'unread' if holds is None else 'holds' if holds else 'waits'} ({what})"
                for t, holds, what in checks)
            if not all(holds for _, holds, _ in checks):
                if not auto or any(holds is None for _, holds, _ in checks):
                    print(f"{head}; waits")
            elif not auto:
                print(f"{head}; {'would fire' if due(env, tid, field, value, key) else 'fired already'}")
            elif got := fire(ledger, tid, field, value, key, text):
                print(f"{head}; {got}")
        except Exception as exc:  # the ledger's other waits run
            print(f"{label}/{tid}: check failed: {type(exc).__name__}: {exc}")


def main(argv):
    if argv not in ([], ["--auto"]):
        print(USAGE, file=sys.stderr)
        return 2
    read = reader()
    for ledger in effects.ledgers()[1]:
        try:
            sweep(ledger, read, argv == ["--auto"])
        except Exception as exc:  # the next ledgers run
            print(f"{Path(ledger).name}: cos promises failed: {type(exc).__name__}: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
