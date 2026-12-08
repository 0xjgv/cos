#!/usr/bin/env python3
"""cos promises: each held promise and blocked wait_for in every ledger here, and whether its trigger holds now.

  cos promises          each one, each term and whether it holds now; it writes and sends nothing
  cos promises --auto   fire each whose terms all hold, as `cos serve` does each minute unless machine.json's
                        auto_promises is off; it prints each fire, and each term it could not read

A held promise is a request whose when (when.py) has not fired since it was set: `cos board` reads it held, owned by
cos. Its terms read the ledger's board (a task, a task in another ledger here, leads<N), the PR's object through the
ingress (PR.get on COS_RESTATE_INGRESS, as cos watchdog reads it), cos queue (its ready and stalled items, as cos start
counts them against COS_QUEUE_MAX), the clock and this machine's load average, each at most once per ledger a pass to
find what is due, then afresh for each due one just before it fires. A term that cannot be read does not hold this
pass, and its line says why; one ledger's failure never stops the others.

Firing runs `ledger fire` on the set the pass judged (the board's armed: the seq of the event that set the when),
which files one inbox item on the request for the driver, from cos and keyed fired:<req>, in one ledger write and
only while that set still arms the when, the request is still held, and each term the ledger judges itself (a task
here, by any name that finds this ledger's directory, and leads<N) still holds, so it fires once each time its when is
set, whatever runs. The ledger composes the item's
text from what it holds as it writes; this rings the ledger's live chief with it at its address now
(review_queue.send_chief), once. With no live chief the item waits in the inbox, which the chief reads at its next
start. A blocked
task whose wait_for task is done or dropped fires the same way, keyed fired:<task>. A ledger whose `ledger fire`
fails (its lock held past LEDGER_S) fires nothing more that pass. Nothing of a promise lives outside its ledger, so a
chief restart loses none.

Runs under the system python3 (3.9); stdlib only."""
import json
import os
import sys
import time
from pathlib import Path

import board
import effects
import ingress
import keys
import prstate
import review_queue
import when
from claim import state_root

USAGE = "usage: cos promises [--auto]"
ENDED = ("done", "dropped")
# A ledger command's limit, so a ledger whose lock another process holds waits for the next pass and the others run.
LEDGER_S = 20


class Unread(Exception):
    pass


class Stuck(Exception):
    """ledger fire failed (its lock held past LEDGER_S, say): the ledger's other fires wait for the next pass."""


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
        state = ingress.call("PR", keys.change_key(url), "get", timeout=5)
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
    """One ledger's read(fn, key): fn(key) at most once a sweep, as (its value, None), or (None, why) when unread. Each
    ledger reads afresh, so no ledger fires on what another read before it."""
    done = {}

    def read(fn, key):
        if (fn, key) not in done:
            try:
                done[fn, key] = (fn(key), None)
            except Unread as exc:
                done[fn, key] = (None, str(exc))
        return done[fn, key]
    return read


def judge(term, ledger, here, read):
    """(whether term holds now, what was read); (None, why) when it cannot be read. here is the board of ledger, its
    directory, so <ledger>/<task> naming that directory (by its name, or another a case-insensitive volume finds it by)
    is a task here."""
    kind, value = term.kind, term.value
    if kind == "time":
        left = value - now()
        return left <= 0, "passed" if left <= 0 else f"in {prstate.ago(left)}"
    if kind == "load":
        load = os.getloadavg()[0]
        return load < value, f"load {load:.1f}"
    if kind == "leads":
        return here["leads"] < value, f"{here['leads']} open with a lead"
    if kind == "queue":
        n, why = read(queue_size, None)
        return (None, why) if why else (n < value, f"{n} wait on the human")
    if kind == "pr":
        state, why = read(pr_state, value)
        return (None, why) if why else (state in ("MERGED", "CLOSED"), state.lower())
    name, tid = value
    found, why = (here, None) if name is None or when.own(ledger, name) else read(other_board, name)
    if why:
        return None, why
    t = next((t for t in found["tasks"] if t.get("id") == tid), None)
    if t is None:
        return None, f"no task {tid}" + (f" in {name}" if name else "")
    return t.get("state") in ENDED, t.get("state")


def fire(ledger, tid, field, armed):
    """File tid's FIRED item for the driver with `ledger fire`, which composes its text and files it in one write only
    while the set event armed still arms tid's field, tid still waits on it, and each term the ledger judges holds
    (else it refuses with not_due), and no item on another task holds its key (else key_conflict, which that item's
    answer ends); then ring its chief with that text. The line to print, or None when it is no longer due; Stuck when
    ledger fire failed otherwise."""
    ok, out, err = effects.run("ledger", "fire", tid, "--field", field, "--armed", str(armed), "--as", "cos", "--json",
                               env=dict(os.environ, LEDGER_DIR=ledger), timeout=LEDGER_S)
    if not ok:
        try:
            refused = json.loads(err)
            code, why = refused["error"], refused["message"]
        except (ValueError, KeyError, TypeError):
            code = why = None
        if code == "not_due":
            return None
        if code == "key_conflict":  # this task's alone: the ledger's other fires run
            return f"not fired: {why}"
        raise Stuck(f"ledger fire failed, so {Path(ledger).name}'s other fires wait for the next pass: {err.strip()}")
    e, name = json.loads(out), Path(ledger).name
    reached, _ = review_queue.send_chief(ledger, f"{e['text']} (inbox #{e['seq']})")
    return f"fired: filed #{e['seq']} in {name}; " + (
        "rang its chief" if reached else f"no live chief reached, so it waits in {name}'s inbox, which its chief reads "
                                         f"at its next start")


def waits(here):
    """Each held promise and each blocked task's wait_for on here, the ledger's board, as (its task, when or wait_for,
    its value, the seq of the set that armed it: None once it fired since; a held promise has not)."""
    return [(r["id"], "when", r["when"], r["armed"]) for r in here.get("requests") or [] if r.get("status") == "held"] \
        + [(t["id"], "wait_for", t["fields"]["wait_for"], t.get("armed")) for t in here["tasks"]
           if (t.get("fields") or {}).get("wait_for") and t.get("state") == "blocked"]


def sweep(ledger, auto):
    """One pass over the ledger: with auto, fire each wait whose terms all hold; else print each."""
    label, env, read = Path(ledger).name, dict(os.environ, LEDGER_DIR=ledger), reader()
    here = effects.read_board(env)
    if here is None:
        print(f"{label}: ledger read failed")
        return
    for tid, field, value, armed in waits(here):
        if armed is None and auto:
            continue
        try:
            terms = when.parse(value) if field == "when" else [when.Term("task", f"wait_for={value}", (None, value))]
            checks = [(t, *judge(t, ledger, here, read)) for t in terms]
            if auto and armed is not None and all(holds for _, holds, _ in checks):
                # Due on the pass's reads, which an earlier fire's wait may have aged: judge it on fresh ones.
                fresh = reader()
                checks = [(t, *judge(t, ledger, here, fresh)) for t in terms]
            head = f"{label}/{tid}: " + ", ".join(
                f"{t.text} {'unread' if holds is None else 'holds' if holds else 'waits'} ({what})"
                for t, holds, what in checks)
            if armed is None:
                print(f"{head}; fired already")
            elif not all(holds for _, holds, _ in checks):
                if not auto or any(holds is None for _, holds, _ in checks):
                    print(f"{head}; waits")
            elif not auto:
                print(f"{head}; would fire")
            elif got := fire(ledger, tid, field, armed):
                print(f"{head}; {got}")
        except Stuck as exc:  # one wait on a stuck ledger a pass, not one per due item
            print(f"{head}; {exc}")
            return
        except Exception as exc:  # the ledger's other waits run
            print(f"{label}/{tid}: check failed: {type(exc).__name__}: {exc}")


def main(argv):
    if argv not in ([], ["--auto"]):
        print(USAGE, file=sys.stderr)
        return 2
    for ledger in effects.ledgers()[1]:
        try:
            sweep(ledger, argv == ["--auto"])
        except Exception as exc:  # the next ledgers run
            print(f"{Path(ledger).name}: cos promises failed: {type(exc).__name__}: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
