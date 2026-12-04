#!/usr/bin/env python3
"""cos promises: each held promise and blocked wait_for in every ledger here, and whether its trigger holds now.

  cos promises          each one, each term and whether it holds now; it writes and sends nothing
  cos promises --auto   fire each whose terms all hold, as `cos serve` does each minute unless machine.json's
                        auto_promises is off; it prints each fire, and each term it could not read

A held promise is a request whose when (when.py) has not fired since it was set: `cos board` reads it held, owned by
cos. Its terms read the ledger's board (a task, a task in another ledger here, leads<N), the PR's object through the
ingress (PR.get on COS_RESTATE_INGRESS, as cos watchdog reads it), cos queue (its ready and stalled items, as cos start
counts them against COS_QUEUE_MAX), the clock and this machine's load average. A term that cannot be read does not
hold this pass, and its line says why; one ledger's failure never stops the others.

Firing runs `ledger fire`, which files one inbox item on the request for the driver, from cos and keyed fired:<req>,
in one ledger write and only while the request is still held on the when this pass judged and each term the ledger
judges itself (a task here, leads<N) still holds, so it fires once each time its when is set, whatever runs; then it
rings the ledger's live chief at its address now (flag.ring, as cos tell does). With no live chief the item waits in
the inbox, which the chief reads at its next start. A blocked task whose wait_for task is done or dropped fires the
same way, keyed fired:<task>. Nothing of a promise lives outside its ledger, so a chief restart loses none.

Runs under the system python3 (3.9); stdlib only."""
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
# A ledger command's limit, so a ledger whose lock another process holds waits for the next pass and the others run.
LEDGER_S = 20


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


def message(env, tid, field, value, here):
    """The FIRED item's text for tid's field, value: a request's own text, which `ledger show` reads (a req-<n> ID never
    reads as an item's number), or what the chief does about the wait_for task that ended, as here, the board, reads
    it."""
    if field == "wait_for":
        if next((t.get("state") for t in here["tasks"] if t.get("id") == value), None) == "dropped":
            return f"FIRED {tid}: {value} was dropped; decide whether {tid} still applies, and tell its lead."
        return f"FIRED {tid}: {value} is done; set {tid} active, clear wait_for and tell its lead."
    shown = effects.read_json(lambda d: isinstance(d, dict) and isinstance(d.get("fields"), dict),
                              "ledger", "show", tid, "--json", env=env, timeout=LEDGER_S)
    if shown is None:
        raise Unread(f"ledger show {tid} failed")
    text = (shown["fields"].get("text") or "").strip()
    text = text if len(text) <= TEXT_MAX else f"{text[:TEXT_MAX]}… (all of it: ledger show {tid})"
    return f"FIRED {tid}: {text} (when {value})"


def fire(ledger, tid, field, value, text):
    """File text on tid for the driver with `ledger fire`, which files it in one write only while tid still waits on
    field, still value and unfired since it was set, and each term the ledger judges holds (else it refuses with
    not_due); then ring its chief. The line to print, or None when it is no longer due."""
    ok, out, err = effects.run("ledger", "fire", tid, "--field", field, "--value", value, "--as", "cos", "--json",
                               "--", text, env=dict(os.environ, LEDGER_DIR=ledger), timeout=LEDGER_S)
    if not ok:
        try:
            if json.loads(err)["error"] == "not_due":
                return None
        except (ValueError, KeyError, TypeError):
            pass
        return f"ledger fire failed, tried again next pass: {err.strip()}"
    e = json.loads(out)
    return "fired: " + flag.ring(ledger, e["seq"], f"{e['text']} (inbox #{e['seq']})")


def waits(here):
    """Each held promise and each blocked task's wait_for on here, the ledger's board, as (its task, when or wait_for,
    its value, whether it fired since it was set: a held promise has not)."""
    return [(r["id"], "when", r["when"], False) for r in here.get("requests") or [] if r.get("status") == "held"] \
        + [(t["id"], "wait_for", t["fields"]["wait_for"], bool(t.get("fired"))) for t in here["tasks"]
           if (t.get("fields") or {}).get("wait_for") and t.get("state") == "blocked"]


def sweep(ledger, read, auto):
    """One pass over the ledger: with auto, fire each wait whose terms all hold; else print each."""
    label, env = Path(ledger).name, dict(os.environ, LEDGER_DIR=ledger)
    here = effects.read_board(env)
    if here is None:
        print(f"{label}: ledger read failed")
        return
    for tid, field, value, fired in waits(here):
        if fired and auto:
            continue
        try:
            terms = when.parse(value) if field == "when" else [when.Term("task", f"wait_for={value}", (None, value))]
            checks = [(t, *judge(t, here, read)) for t in terms]
            head = f"{label}/{tid}: " + ", ".join(
                f"{t.text} {'unread' if holds is None else 'holds' if holds else 'waits'} ({what})"
                for t, holds, what in checks)
            if fired:
                print(f"{head}; fired already")
            elif not all(holds for _, holds, _ in checks):
                if not auto or any(holds is None for _, holds, _ in checks):
                    print(f"{head}; waits")
            elif not auto:
                print(f"{head}; would fire")
            elif got := fire(ledger, tid, field, value, message(env, tid, field, value, here)):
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
