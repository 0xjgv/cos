"""PR handlers on an in-memory Restate context: what a shared read sees at each point where a handler awaits, and the
sends each step makes at the time it names. The cases run under the harness's Python, which has restate-sdk (uv when
this one lacks it)."""
import asyncio
import copy
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import durable_harness
from durable_harness import ROOT

from cos.bin import prstate

URL, A, B, C = "https://github.com/o/r/pull/1", "claude-code:c1", "claude-code:c2", "claude-code:c3"
LEGACY = ("delivered", "backoff", "missed", "pending", "wake")


def read(sha="aaaaaaa1", flags=("ci-failed",), pending=False, note="", failed=()):
    """A PR read, its checks pending or not, failed the checks it names; note marks the packet the stub builds from
    it."""
    s = {"state": "OPEN", "number": 1, "title": "t", "url": URL, "branch": "feat", "base": "main", "base_sha": "b" * 40,
         "sha": sha, "flags": list(flags), "threads": [], "comments": [], "note": note,
         "checks": {"failed": [{"name": n, "url": f"{URL}/checks/{n}"} for n in failed],
                    "pending": ["e2e"] if pending else [], "rollup": "PENDING" if pending else "FAILURE"}}
    return dict(s, wake_key=prstate.wake_key(s))


K, L = read()["wake_key"], read(sha="ccccccc3")["wake_key"]


def entry(conv, status="active", why=None):
    return {"conv": conv, "address": f"a/{conv[-2:]}", "person": "me", "pane": f"block:{conv[-2:]}", "cwd": "/w",
            "status": status, "offline": {"why": why, "at": "2026-11-01T00:00:00Z"} if why else None}


def record(**fields):
    return {"packet": "", "phase": "stale", "sent": {}, "read": {}, "backoff": {}, **fields}


def last(s=None, **more):
    return dict(s or read(), read_at="2026-11-01T00:00:00Z", **more)


def due(**wake):
    """PR state whose current key K is due: its read settled, its record wake."""
    return {"last": last(), "settle": {"key": K, "first_seen": 0, "due": True}, "wakes": {K: record(**wake)}}


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


class Sent(Exception):
    """Owner.offer passed its checks and asked a machine (its person) to deliver the request."""


class Ctx:
    """A virtual object's context: its state, the state a shared handler reads at each await, the sends and the
    ctx.run names of each step, and the PR state an Owner's call of a PR handler runs on, with the replies it got."""

    def __init__(self, state, key=URL, pr=None):
        self.state, self.key_, self.pr, self.now, self.id = copy.deepcopy(state), key, pr, 0, "inv_test"
        self.tick, self.ticks = 0, 0
        self.reads, self.sends, self.runs, self.replies = [], [], [], []

    def key(self):
        return self.key_

    def request(self):
        return type("Request", (), {"id": self.id})()

    async def get(self, name, type_hint=None):
        self.reads.append(copy.deepcopy(self.state))
        return copy.deepcopy(self.state.get(name))

    async def state_keys(self):
        return list(self.state)

    async def time(self):
        """now, later by tick at each call, as a journaled clock moves on while a handler runs."""
        self.reads.append(copy.deepcopy(self.state))
        self.ticks += 1
        return self.now + self.tick * (self.ticks - 1)

    def set(self, name, value):
        self.state[name] = copy.deepcopy(value)

    def clear(self, name):
        self.state.pop(name, None)

    def object_send(self, handler, key, arg, send_delay=None, idempotency_key=None):
        self.sends.append({"handler": handler.__name__, "key": key, "arg": copy.deepcopy(arg),
                           "delay": send_delay.total_seconds() if send_delay is not None else None})

    async def run_typed(self, name, fn, options, *args):
        self.runs.append(name)
        if fn.__name__ == "build_packet":
            return f"WAKE {args[0]['wake_key']} {args[0].get('note', '')}".strip()
        if fn.__name__ == "ask":
            raise Sent(*args)
        return True

    async def object_call(self, handler, key, arg):
        got = await handler.__wrapped__(Ctx(self.pr, key), *([] if arg is None else [arg]))
        self.replies.append(copy.deepcopy(got))
        return got

    def awakeable(self, serde=None):
        return "awakeable", None


def drive(spec):
    """PR handlers run in turn on one state: each step [handler, arg, now] or [handler, arg, now, tick], tick the time
    each ctx.time() call adds. The state, sends and runs after each."""
    from cos.durable import objects
    ctx, steps = Ctx(spec["state"]), []
    for i, (name, arg, now, *tick) in enumerate(spec["steps"]):
        ctx.now, ctx.tick, ctx.ticks, ctx.id, ctx.sends, ctx.runs = now, (tick or [0])[0], 0, f"inv_{i}", [], []
        got = asyncio.run(getattr(objects, name).__wrapped__(ctx, arg))
        steps.append({"returned": got, "state": copy.deepcopy(ctx.state), "sends": ctx.sends, "runs": ctx.runs})
    return steps


def shared_reads(spec):
    """objects.load on an earlier build's fields: the records a shared read (PR.get) projects at each await."""
    from cos.bin import ingress
    from cos.durable import objects
    ctx = Ctx(spec["state"])
    wakes = asyncio.run(objects.load(ctx))
    return {"seen": [ingress.wakes_of(seen) for seen in ctx.reads], "wakes": wakes,
            "left": sorted(k for k in LEGACY if k in ctx.state)}


def seen(spec):
    """The PR states a shared read (PR.get) can find while the handler of spec's step runs on spec's state, one at each
    point it awaits."""
    from cos.durable import objects
    ctx = Ctx(spec["state"])
    name, arg, ctx.now = spec["step"]
    asyncio.run(getattr(objects, name).__wrapped__(ctx, arg))
    return ctx.reads


def owner_offer(spec):
    """Owner.offer of arg, the Owner's state state, on the PR state pr: the person it asked to deliver, the request's
    pane, cwd and packet, and the bytes of the PR's replies it read before (read), or None when it asked nothing."""
    from cos.durable import owner
    ctx = Ctx(spec.get("state") or {}, key=spec["me"], pr=spec["pr"])
    try:
        asyncio.run(owner.offer.__wrapped__(ctx, spec["arg"]))
    except Sent as sent:
        person, request = sent.args
        return {"person": person, **{k: request[k] for k in ("pane", "cwd", "packet")},
                "read": len(json.dumps(ctx.replies))}
    return None


def run(case, spec, **env):
    got = subprocess.run([*durable_harness.python_argv(), __file__, case], cwd=ROOT, capture_output=True, text=True,
                         timeout=120, input=json.dumps(spec), env={**os.environ, **env})
    if got.returncode:
        raise AssertionError(got.stderr)
    return json.loads(got.stdout)


def steps(state, *steps, ack_s="600"):
    return run("drive", {"state": state, "steps": steps}, COS_ACK_S=ack_s, COS_SETTLE_MAX_MIN="10")


def offers(step):
    return [(s["key"], s["arg"]["packet"]) for s in step["sends"] if s["handler"] == "offer"]


def timers(step):
    return [s["delay"] for s in step["sends"] if s["handler"] == "timeout"]


def reported(who, gen, result="delivered", at=0):
    return ["report", {"owner": who, "key": K, "gen": gen, "result": result, "why": "", "address": "",
                       "started": False}, at]


def resumed(who, at):
    return ["session", {"conv": who, "live": True, "person": "me", "pane": f"block:{who[-2:]}", "cwd": "/w"}, at]


def took(who, at):
    return ["subscribe", {"sub": {"conv": who, "via": "watch"}, "take": True}, at]


@unittest.skipUnless(durable_harness.python_argv(), "neither restate-sdk nor uv is installed")
class MigrationTests(unittest.TestCase):
    PENDING = {"key": K, "to": A, "at": "2026-11-01T00:00:00Z", "gen": "inv_old", "phase": "offered", "tried": []}

    def test_a_shared_read_while_an_earlier_builds_fields_are_rebuilt_projects_the_same_records(self):
        got = run("shared_reads", {"state": {"subscribers": [entry(A)], "last": last(), "pending": self.PENDING,
                                             "delivered": {L: B}, "wake": {"key": K, "packet": "WAKE"}}})
        self.assertGreater(len(got["seen"]), 1)
        self.assertEqual(got["seen"], [got["wakes"]] * len(got["seen"]))
        self.assertEqual(got["left"], [])

    def test_an_earlier_builds_offer_of_a_key_a_read_comes_back_to_is_offered_again(self):
        state = {"subscribers": [entry(A)], "last": last(read(sha="ccccccc3")), "pending": self.PENDING,
                 "wake": {"key": K, "packet": "WAKE"}}
        got = steps(state, ["observe", {"s": read(), "cycle": "c1"}, 1000], ["observe", {"s": read(), "cycle": "c2"}, 1060])
        self.assertEqual([[to for to, _ in offers(s)] for s in got], [[], [A]])

    def test_every_handler_but_get_builds_wakes_from_an_earlier_builds_fields(self):
        legacy = {"subscribers": [entry(A)], "last": last(), "missed": {"key": K, "packet": "WAKE"}}
        for name, arg in (("pr_decide", {"sha": "aaaaaaa1", "verdict": "approve", "reason": ""}),
                          ("subscribe", {"sub": {"conv": A, "via": "ledger"}}),
                          ("pr_prune", {"at": "2026-11-01T00:00:00Z"})):
            with self.subTest(handler=name):
                [got] = steps(legacy, [name, arg, 1000])
                self.assertEqual(sorted(k for k in LEGACY if k in got["state"]), [])
                self.assertEqual(got["state"]["wakes"], {K: record(packet="WAKE")})

    def test_an_earlier_builds_pr_closed_with_its_key_due_settles_that_key_anew_on_reopen(self):
        state = {"subscribers": [entry(A)], "last": last(dict(read(), state="CLOSED")), "ended": {"at": iso(0)},
                 "settle": {"key": K, "first_seen": 0, "due": True}}
        got = steps(state, ["observe", {"s": read(pending=True), "cycle": "c1"}, 1000],
                    ["observe", {"s": read(), "cycle": "c2"}, 1060])
        self.assertEqual([[to for to, _ in offers(s)] for s in got], [[], [A]])

    def test_a_pr_reopened_after_its_one_end_notice_went_unknown_offers_its_key_again(self):
        # An earlier build closed the PR; its one end notice reports unknown after the upgrade, which leaves no told,
        # telling or ended, and turns the earlier build's delivered key into an answered record.
        state = {"subscribers": [entry(A)], "last": last(dict(read(), state="CLOSED")), "telling": {A: iso(0)},
                 "delivered": {K: A}}
        got = steps(state, ["report", {"owner": A, "end": iso(0), "ok": False}, 900],
                    ["observe", {"s": read(pending=True), "cycle": "c1"}, 1000],
                    ["observe", {"s": read(), "cycle": "c2"}, 1060])
        self.assertEqual([[to for to, _ in offers(s)] for s in got], [[], [], [A]])

    def test_a_closed_read_of_an_ended_pr_and_an_end_notices_report_leave_no_earlier_builds_field(self):
        legacy = {"subscribers": [entry(A)], "last": last(), "ended": {"at": iso(0)}, "delivered": {K: A}}
        for name, arg in (("observe", {"s": dict(read(), state="CLOSED"), "cycle": "c1"}),
                          ("report", {"owner": A, "end": iso(0), "ok": True})):
            with self.subTest(handler=name):
                [got] = steps(legacy, [name, arg, 1000])
                self.assertEqual(sorted(k for k in LEGACY if k in got["state"]), [])


@unittest.skipUnless(durable_harness.python_argv(), "neither restate-sdk nor uv is installed")
class DeliveryTests(unittest.TestCase):
    def test_a_first_delivery_arms_its_ack_timer_for_the_whole_ack_delay(self):
        wake = record(packet="WAKE", phase="offered", to=A, gen="inv_1", at="2026-11-01T00:00:00Z", tried=[],
                      sent={A: 100})
        [got] = steps({"subscribers": [entry(A)], "last": last(), "wakes": {K: wake}},
                      ["report", {"owner": A, "key": K, "gen": "inv_1", "result": "delivered", "why": "",
                                  "address": "", "started": False}, 100.99], ack_s="0.5")
        self.assertEqual([s["delay"] for s in got["sends"] if s["handler"] == "timeout"], [0.5])

    def test_a_reader_offered_its_wake_again_keeps_the_deadline_its_first_read_set(self):
        wake = record(packet="P", phase="offered", to=A, gen="g1", at=iso(109), tried=[], sent={A: 100}, read={A: 100})
        [got] = steps({"subscribers": [entry(A)], "last": last(), "wakes": {K: wake}},
                      ["report", {"owner": A, "key": K, "gen": "g1", "result": "delivered", "why": "", "address": "",
                                  "started": False}, 111], ack_s="10")
        self.assertEqual([s["delay"] for s in got["sends"] if s["handler"] == "timeout"], [None], "due at once")
        self.assertEqual(got["state"]["wakes"][K]["read"], {A: 100})

    def test_a_reader_offered_its_wake_as_its_ack_delay_runs_out_keeps_that_deadline(self):
        # Each ctx.time() a quarter second after the last: the read picks A at 109.9, inside its delay (to 110).
        state = dict(due(packet="P", sent={A: 100}, read={A: 100}), subscribers=[entry(A), entry(B)])
        got = steps(state, ["observe", {"s": read(), "cycle": "c1"}, 109.4, 0.25], reported(A, "inv_0", at=111),
                    ack_s="10")
        self.assertEqual([to for to, _ in offers(got[0])], [A])
        self.assertEqual(timers(got[1]), [None], "due at once")

    def test_a_take_of_a_wake_its_session_read_keeps_its_ack_and_its_delivery_starts_a_new_ack_delay(self):
        state = dict(due(packet="P", phase="missed", sent={A: 0}, read={A: 0}), subscribers=[entry(A, "offline", "no ack")])
        acked = steps(state, took(A, 1000), ["ack", {"conv": A, "reason": "done", "ask": False}, 1005])
        self.assertEqual(acked[-1]["returned"]["acked"], True)
        delivered = steps(state, took(A, 1000), reported(A, "inv_0", at=1010))
        self.assertEqual(timers(delivered[-1]), [600.0])


@unittest.skipUnless(durable_harness.python_argv(), "neither restate-sdk nor uv is installed")
class SettleTests(unittest.TestCase):
    """A key's settle and packet: a read moving past a wake drops its packet, the read that brings it back settles
    again and builds the packet anew, and nothing hands it out before."""

    def test_a_due_key_an_answered_key_came_between_settles_again(self):
        state = dict(due(packet="P"), subscribers=[entry(A)])
        state["wakes"][L] = record(phase="answered", answered={"by": A, "how": "ack", "at": 1, "sha": "ccccccc3"})
        got = steps(state, ["observe", {"s": read(sha="ccccccc3"), "cycle": "c1"}, 100],
                    ["observe", {"s": read(pending=True), "cycle": "c2"}, 160],
                    ["observe", {"s": read(), "cycle": "c3"}, 220])
        self.assertEqual([[to for to, _ in offers(s)] for s in got], [[], [], [A]])

    def test_a_take_waits_for_a_key_back_to_settle_and_gets_the_packet_of_the_read_that_settled_it(self):
        state = dict(due(packet="WAKE lint", phase="held", to=A, gen="g0", at=iso(0), tried=[], sent={A: 0},
                         read={A: 0}), subscribers=[entry(A), entry(B)], owner=A)
        got = steps(state, ["observe", {"s": read(flags=()), "cycle": "c1"}, 100],
                    ["observe", {"s": read(pending=True, note="unit e2e"), "cycle": "c2"}, 160],
                    ["subscribe", {"sub": {"conv": B, "via": "watch"}, "take": True}, 170],
                    ["observe", {"s": read(note="unit e2e"), "cycle": "c3"}, 230])
        self.assertEqual([offers(s) for s in got], [[], [], [], [(B, f"WAKE {K} unit e2e")]])

    def test_a_sole_subscriber_whose_read_ran_out_takes_a_key_back_settling_and_gets_it(self):
        state = dict(due(packet="WAKE lint", phase="held", to=A, gen="g0", at=iso(0), tried=[], sent={A: 0},
                         read={A: 0}), subscribers=[entry(A)], owner=A)
        got = steps(state, ["observe", {"s": read(flags=()), "cycle": "c1"}, 1000],
                    ["observe", {"s": read(pending=True, note="unit e2e"), "cycle": "c2"}, 1060], took(A, 1070),
                    ["observe", {"s": read(note="unit e2e"), "cycle": "c3"}, 1130])
        self.assertEqual([offers(s) for s in got], [[], [], [], [(A, f"WAKE {K} unit e2e")]])

    def test_a_take_of_an_earlier_builds_wake_waits_for_its_key_to_settle(self):
        state = {"subscribers": [entry(A), entry(B)], "last": last(read(sha="ccccccc3")),
                 "pending": MigrationTests.PENDING, "wake": {"key": K, "packet": "WAKE old"}}
        got = steps(state, ["observe", {"s": read(pending=True, note="new"), "cycle": "c1"}, 1000], took(B, 1010),
                    ["observe", {"s": read(note="new"), "cycle": "c2"}, 1060])
        self.assertEqual([offers(s) for s in got], [[], [], [(B, f"WAKE {K} new")]])

    def test_a_key_settling_when_an_answered_key_came_between_settles_anew(self):
        state = {"subscribers": [entry(A)], "last": last(read(sha="ccccccc3")),
                 "wakes": {L: record(phase="answered", answered={"by": A, "how": "ack", "at": 1, "sha": "ccccccc3"})}}
        got = steps(state, ["observe", {"s": read(pending=True), "cycle": "c1"}, 100],
                    ["observe", {"s": read(sha="ccccccc3"), "cycle": "c2"}, 160],
                    ["observe", {"s": read(), "cycle": "c3"}, 220],
                    ["observe", {"s": read(), "cycle": "c4"}, 280])
        self.assertEqual([[to for to, _ in offers(s)] for s in got], [[], [], [], [A]])

    def test_a_pr_closed_and_reopened_settles_its_key_anew(self):
        state = dict(due(packet="P", phase="held", to=A, gen="g0", at=iso(0), tried=[], sent={A: 0}, read={A: 0}),
                     subscribers=[entry(A)], owner=A)
        got = steps(state, ["observe", {"s": dict(read(), state="CLOSED"), "cycle": "c1"}, 100],
                    ["observe", {"s": read(pending=True), "cycle": "c2"}, 160],
                    ["observe", {"s": read(), "cycle": "c3"}, 220])
        self.assertEqual([[to for to, _ in offers(s)] for s in got], [[], [], [A]])

    def test_a_wake_read_again_with_other_failed_checks_goes_on_with_a_packet_built_from_them(self):
        for why, then in (("unread", [reported(A, "inv_0", "unread", 110)]),
                          ("held past its ack delay", [reported(A, "inv_0", at=110)])):
            with self.subTest(why):
                got = steps(dict(due(), subscribers=[entry(A), entry(B)]),
                            ["observe", {"s": read(failed=("lint",), note="lint"), "cycle": "c1"}, 100], *then,
                            ["observe", {"s": read(failed=("unit",), note="unit"), "cycle": "c2"}, 160],
                            ["timeout", {"key": K, "to": A, "gen": "inv_0"}, 710])
                self.assertEqual([offers(s) for s in got], [[(A, f"WAKE {K} lint")], [], [(B, f"WAKE {K} unit")], []]
                                 if why == "unread" else [[(A, f"WAKE {K} lint")], [], [], [(B, f"WAKE {K} unit")]])

    def test_a_resume_while_a_missed_key_is_back_settling_prints_nothing(self):
        state = dict(due(packet="WAKE lint", phase="missed", sent={A: 0}, read={A: 0}),
                     subscribers=[entry(A, "offline", "no ack")])
        got = steps(state, ["observe", {"s": read(flags=()), "cycle": "c1"}, 100],
                    ["observe", {"s": read(pending=True, note="unit e2e"), "cycle": "c2"}, 160],
                    ["session", {"conv": A, "live": True, "person": "me", "pane": "block:c1", "cwd": "/w"}, 170])
        self.assertIsNone(got[-1]["returned"]["packet"])

    def test_reads_of_a_missed_key_build_its_packet_no_more(self):
        state = dict(due(sent={A: 0}, read={A: 0}), subscribers=[entry(A, "offline", "no ack")],
                     notified={K: True})
        got = steps(state, *(["observe", {"s": read(), "cycle": f"c{t}"}, t] for t in (1000, 1060, 1120)))
        self.assertEqual([(s["runs"], offers(s)) for s in got], [([f"packet:{K}"], [])] + [([], [])] * 2)
        self.assertEqual(got[0]["state"]["wakes"][K]["phase"], "missed")


@unittest.skipUnless(durable_harness.python_argv(), "neither restate-sdk nor uv is installed")
class OfferTests(unittest.TestCase):
    """Who an offer goes to, and the next it names."""

    def test_a_resume_while_its_key_is_back_settling_gets_the_wake(self):
        state = {"subscribers": [entry(A)], "last": last(read(pending=True)), "settle": {"key": K, "first_seen": 900},
                 "wakes": {K: record(sent={A: 0}, read={A: 0})}}
        got = steps(state, ["session", {"conv": A, "live": True, "person": "me", "pane": "block:c1", "cwd": "/w"}, 1000],
                    ["observe", {"s": read(), "cycle": "c1"}, 1060])
        self.assertEqual([to for to, _ in offers(got[-1])], [A])

    def test_a_reader_whose_delivery_failed_gets_its_wake_again_once_its_backoff_is_up(self):
        state = dict(due(packet="P", sent={A: 900}, read={A: 900}, backoff={A: {"n": 1, "until": 950}}),
                     subscribers=[entry(A, "offline", "deliver failed")])
        [got] = steps(state, ["observe", {"s": read(), "cycle": "c1"}, 1000])
        self.assertEqual([to for to, _ in offers(got)], [A])

    def test_the_footer_names_the_next_the_handoff_would_take(self):
        state = dict(due(packet="P", backoff={A: {"n": 1, "until": 2000}}), subscribers=[entry(A), entry(B), entry(C)])
        [got] = steps(state, ["observe", {"s": read(), "cycle": "c1"}, 1000])
        self.assertEqual([(s["key"], s["arg"]["next"]) for s in got["sends"] if s["handler"] == "offer"], [(B, "a/c3")])

    def test_a_read_offers_the_wake_to_one_that_missed_it_fewer_times_first(self):
        state = dict(due(packet="P", backoff={A: {"n": 1, "until": 900}}), subscribers=[entry(A), entry(B)])
        [got] = steps(state, ["observe", {"s": read(), "cycle": "c1"}, 1000])
        self.assertEqual([to for to, _ in offers(got)], [B])

    def test_a_retry_timer_offers_the_wake_to_one_that_missed_it_fewer_times_first(self):
        state = dict(due(packet="P", phase="retry", to=B, gen="g1", at=iso(400), tried=[A], failover=True,
                         backoff={B: {"n": 1, "until": 900}}),
                     subscribers=[entry(A, "offline", "no ack"), entry(B), entry(C)])
        [got] = steps(state, ["timeout", {"key": K, "to": B, "gen": "g1"}, 1000])
        self.assertEqual([to for to, _ in offers(got)], [C])

    def test_a_handoff_passes_over_a_reader_whose_ack_delay_ran_out(self):
        state = dict(due(packet="P", phase="held", to=B, gen="g1", at=iso(102), tried=[], sent={A: 100, B: 102},
                         read={A: 100, B: 102}), subscribers=[entry(A), entry(B), entry(C)], owner=B)
        [got] = steps(state, ["timeout", {"key": K, "to": B, "gen": "g1"}, 112], ack_s="10")
        self.assertEqual([to for to, _ in offers(got)], [C])
        self.assertEqual([(s["conv"], s["status"], (s["offline"] or {}).get("why"))
                          for s in got["state"]["subscribers"]],
                         [(A, "offline", "no ack"), (B, "offline", "no ack"), (C, "active", None)])

    def test_a_handoff_passes_over_a_reader_that_exited(self):
        state = dict(due(packet="P", phase="held", to=B, gen="g1", at=iso(950), tried=[], sent={A: 900, B: 950},
                         read={A: 900, B: 950}), subscribers=[entry(A, "offline", "session ended"), entry(B), entry(C)],
                     owner=B)
        [got] = steps(state, ["decline", {"conv": B}, 1000])
        self.assertEqual([to for to, _ in offers(got)], [C])

    def test_a_retry_timer_offers_the_wake_to_a_session_it_failed_to_reach_once_back_or_out_of_its_backoff(self):
        H = "claude-code:c4"
        for why, a in (("resumed", entry(A)), ("its backoff up", entry(A, "offline", "deliver failed"))):
            with self.subTest(why):
                state = dict(due(packet="P", phase="retry", to=B, gen="g1", at=iso(400), tried=[H, A], failover=True,
                                 sent={H: 100, A: 300, B: 400}, read={H: 100},
                                 backoff={A: {"n": 1, "until": 950}, B: {"n": 1, "until": 2000}}),
                             subscribers=[entry(H, "offline", "no ack"), a, entry(B)])
                [got] = steps(state, ["timeout", {"key": K, "to": B, "gen": "g1"}, 1000])
                self.assertEqual([to for to, _ in offers(got)], [A])

    def test_a_resumed_holders_footer_names_the_next_its_ack_timer_would_take(self):
        state = dict(due(packet="P", phase="held", to=B, gen="g1", at=iso(900), tried=[C, A],
                         sent={A: 800, B: 900, C: 850}, read={B: 900}, backoff={A: {"n": 1, "until": 950}}),
                     subscribers=[entry(A, "offline", "deliver failed"), entry(B), entry(C, "offline", "session ended")],
                     owner=B)
        got = steps(state, resumed(B, 1000), ["timeout", {"key": K, "to": B, "gen": "inv_0"}, 1600])
        self.assertIn("Next if you don't answer: a/c1.", got[0]["returned"]["packet"])
        self.assertEqual([to for to, _ in offers(got[1])], [A])

    def test_a_resume_that_takes_a_missed_wake_clears_its_backoff_for_good(self):
        state = dict(due(packet="P", phase="missed", sent={A: 0}, read={A: 0}, backoff={A: {"n": 1, "until": 5000}}),
                     subscribers=[entry(A, "offline", "no ack")])
        got = steps(state, resumed(A, 1000), ["observe", {"s": read(flags=()), "cycle": "c1"}, 1060],
                    ["observe", {"s": read(), "cycle": "c2"}, 1120], ["observe", {"s": read(), "cycle": "c3"}, 1180])
        self.assertEqual([to for to, _ in offers(got[-1])], [A])

    def test_an_unread_failover_is_retried_once_the_first_candidate_is_out_of_its_backoff(self):
        H = "claude-code:c4"
        for why, more in (("alone", []), ("another ready", [entry(C)])):
            with self.subTest(why):
                state = dict(due(packet="P", phase="offered", to=B, gen="g1", at=iso(990), tried=[H], failover=True,
                                 sent={H: 100, B: 990}, read={H: 100}),
                             subscribers=[entry(H, "offline", "no ack"), entry(B), *more])
                [got] = steps(state, reported(B, "g1", "unread", 1000), ack_s="0")
                until = got["state"]["wakes"][K]["backoff"][B]["until"]
                self.assertEqual([d or 0 for d in timers(got)], [until - 1000 if why == "alone" else 0])
                self.assertGreater(until, 1000)

    def test_a_session_back_live_while_its_wake_is_held_or_retried_elsewhere_can_take_it_again(self):
        # A read the wake at 100 and timed out; B holds it, or its unread offer waits on a retry timer.
        for phase in ("held", "retry"):
            with self.subTest(phase):
                held = phase == "held"
                state = dict(due(packet="P", phase=phase, to=B, gen="g1", at=iso(400), tried=[A], failover=True,
                                 sent={A: 100, B: 400}, read={A: 100, **({B: 400} if held else {})},
                                 backoff={} if held else {B: {"n": 1, "until": 1060}}),
                             subscribers=[entry(A, "offline", "no ack"), entry(B)], **({"owner": B} if held else {}))
                got = steps(state, resumed(A, 1000), ["timeout", {"key": K, "to": B, "gen": "g1"}, 1060])
                self.assertEqual([to for to, _ in offers(got[1])], [A])
                acked = steps(state, resumed(A, 1000), ["ack", {"conv": A, "reason": "done", "ask": False}, 1010])
                self.assertTrue(acked[-1]["returned"]["acked"], "its read before still lets it ack")

    def test_a_session_back_live_a_second_time_after_its_resume_printed_the_wake_can_take_it_again(self):
        # A's first resume prints the missed wake, so its read and back hold one time; it times out, B's offer goes
        # unread, and A resumes again while B's retry waits.
        state = dict(due(packet="P", phase="missed", sent={A: 0}, read={A: 0}),
                     subscribers=[entry(A, "offline", "no ack")])
        got = steps(state, resumed(A, 1000), ["subscribe", {"sub": {"conv": B, "via": "watch"}}, 1100],
                    ["timeout", {"key": K, "to": A, "gen": "inv_0"}, 1600], reported(B, "inv_2", "unread", 1610),
                    resumed(A, 1700), ["timeout", {"key": K, "to": B, "gen": "inv_2"}, 1760])
        self.assertEqual([[to for to, _ in offers(s)] for s in got], [[A], [], [B], [], [], [A]])

    def test_a_session_restarted_in_another_pane_while_active_can_take_its_wake_again(self):
        # A's resume prints the missed wake; B takes it; A's process restarts in another pane with no clean end, so
        # its hook finds it active.
        state = dict(due(packet="P", phase="missed", sent={A: 0}, read={A: 0}),
                     subscribers=[entry(A, "offline", "no ack")])
        moved = ["session", {"conv": A, "live": True, "person": "me", "pane": "block:n1", "cwd": "/w"}, 1200]
        got = steps(state, resumed(A, 1000), took(B, 1100), reported(B, "inv_1", at=1110), moved,
                    ["timeout", {"key": K, "to": B, "gen": "inv_1"}, 1710])
        self.assertEqual([[to for to, _ in offers(s)] for s in got], [[A], [B], [], [], [A]])

    def test_a_session_restarted_where_its_entry_has_it_after_its_resume_printed_the_wake_can_take_it_again(self):
        # A's resume prints the missed wake; B takes it; A's process restarts with no clean end in its own pane, or in
        # a new pane a subscribe recorded before its hook, so the hook finds it active where it was. Or B exits and the
        # wake's offer back to A goes unread, A restarting in its own pane while that offer is in flight or its retry
        # waits.
        state = dict(due(packet="P", phase="missed", sent={A: 0}, read={A: 0}),
                     subscribers=[entry(A, "offline", "no ack")])
        new = {"conv": A, "via": "watch", "person": "me", "pane": "block:n1", "cwd": "/w"}
        restarted = ["session", resumed(A, 0)[1], 1200]
        exits, back = ["session", {"conv": B, "live": False}, 1150], {"key": K, "to": A, "gen": "inv_3"}
        for where, then, timer in (
                ("its pane", [restarted], {"key": K, "to": B, "gen": "inv_1"}),
                ("a new pane", [["subscribe", {"sub": new}, 1150], ["session", dict(restarted[1], pane=new["pane"]),
                                                                   1200]], {"key": K, "to": B, "gen": "inv_1"}),
                ("its pane, an offer to it in flight", [exits, restarted, reported(A, "inv_3", "unread", 1210)], back),
                ("its pane, its retry pending", [exits, reported(A, "inv_3", "unread", 1160), restarted], back)):
            with self.subTest(where):
                got = steps(state, resumed(A, 1000), took(B, 1100), reported(B, "inv_1", at=1110), *then,
                            ["timeout", timer, 1710])
                self.assertEqual([to for to, _ in offers(got[-1])], [A])

    def test_an_unread_failovers_retry_waits_for_a_candidate_its_offer_could_take(self):
        # A read the wake, then its delivery failed: its backoff is up first, but its ack delay has run out by then.
        # With C's own ack delay out before its backoff, none can take it: the retry goes missed once C's is up.
        for why, a_read, a_until, c_misses, c_read in (
                ("its ack delay ran out", 100, 500, 0, {}),
                ("its ack delay runs out before its backoff", 950, 2000, 5, {}),
                ("and so does the unread one's", 100, 500, 0, {C: 450})):
            with self.subTest(why):
                state = dict(due(packet="P", phase="offered", to=C, gen="g1", at=iso(990), tried=[B, A], failover=True,
                                 sent={A: a_read, B: 200, C: 450}, read={A: a_read, B: 200, **c_read},
                                 backoff={A: {"n": 1, "until": a_until}, C: {"n": c_misses, "until": 0}}),
                             subscribers=[entry(A, "offline", "deliver failed"), entry(B, "offline", "no ack"), entry(C)])
                [got] = steps(state, reported(C, "g1", "unread", 1000))
                self.assertEqual(timers(got), [got["state"]["wakes"][K]["backoff"][C]["until"] - 1000])


@unittest.skipUnless(durable_harness.python_argv(), "neither restate-sdk nor uv is installed")
class LimitTests(unittest.TestCase):
    """README's known limits on a take and a promoted push: the wake still reaches a live session, or goes missed and
    pops up the human."""

    def test_a_take_by_a_retrys_target_whose_read_ran_out_goes_missed_and_pops_up_the_human(self):
        state = dict(due(packet="P", phase="retry", to=B, gen="g1", at=iso(400), tried=[A], failover=True,
                         sent={A: 50, B: 100}, read={A: 50, B: 100}, backoff={B: {"n": 1, "until": 1060}}),
                     subscribers=[entry(A, "offline", "no ack"), entry(B)])
        got = steps(state, took(B, 500), ["timeout", {"key": K, "to": B, "gen": "g1"}, 1060])
        self.assertEqual([offers(s) for s in got], [[], []])
        self.assertEqual((got[-1]["state"]["wakes"][K]["phase"], got[-1]["runs"]), ("missed", [f"popup:{K}"]))

    def test_a_wake_two_sessions_took_goes_to_the_earlier_taker_then_the_later_one_an_ack_delay_on(self):
        state = {"subscribers": [entry(A), entry(B)], "last": last(read(flags=())),
                 "wakes": {K: record(packet="P", taker=A, sent={A: 0}, read={A: 0})}}
        got = steps(state, took(B, 100), ["observe", {"s": read(pending=True), "cycle": "c1"}, 160],
                    ["observe", {"s": read(), "cycle": "c2"}, 220], reported(A, "inv_2", at=230),
                    ["timeout", {"key": K, "to": A, "gen": "inv_2"}, 830])
        self.assertEqual([[to for to, _ in offers(s)] for s in got], [[], [], [A], [], [B]])
        self.assertEqual(timers(got[3]), [600.0])

    def test_a_promoted_push_back_to_the_wakes_head_answers_nothing_so_the_wake_fails_over(self):
        # A pushed J, then H, the wake's head, again: promotion carries only H.
        state = dict(due(packet="P", phase="held", to=A, gen="g1", at=iso(100), tried=[], sent={A: 100},
                         read={A: 100}), subscribers=[entry(A), entry(B)], owner=A)
        for why, sha, then in (("J alone", "bbbbbbb2", ("answered", [])), ("H last", "aaaaaaa1", ("held", [B]))):
            with self.subTest(why):
                got = steps(state, ["subscribe", {"sub": {"conv": A, "via": "push", "push": {"sha": sha, "at": 300}},
                                                  "take": False}, 300],
                            ["timeout", {"key": K, "to": A, "gen": "g1"}, 700])
                self.assertEqual((got[0]["state"]["wakes"][K]["phase"], [to for to, _ in offers(got[1])]), then)

    def test_a_take_first_after_the_upgrade_gets_the_earlier_builds_packet_and_the_next_the_rebuilt_one(self):
        state = {"subscribers": [entry(A), entry(B)], "last": last(read(failed=("unit",), note="unit")),
                 "settle": {"key": K, "first_seen": 0, "due": True}, "pending": MigrationTests.PENDING,
                 "wake": {"key": K, "packet": "WAKE lint"}}
        got = steps(state, took(B, 1000), reported(B, "inv_0", at=1010),
                    ["observe", {"s": read(failed=("unit",), note="unit"), "cycle": "c1"}, 1060],
                    ["timeout", {"key": K, "to": B, "gen": "inv_0"}, 1610])
        self.assertEqual([offers(s) for s in got], [[(B, "WAKE lint")], [], [], [(A, f"WAKE {K} unit")]])


@unittest.skipUnless(durable_harness.python_argv(), "neither restate-sdk nor uv is installed")
class PushTests(unittest.TestCase):
    def test_a_push_answers_a_wake_only_in_a_second_after_its_send(self):
        # The offer went at 100.9, kept as 100; a push at 100.1 reads 100 too, since reflog times are whole seconds.
        state = dict(due(packet="P", phase="offered", to=A, gen="g1", at=iso(100), tried=[], sent={A: 100}),
                     subscribers=[entry(A), entry(B)], owner=A)
        for at, phase in ((100, "offered"), (101, "answered")):
            with self.subTest(at=at):
                push = {"conv": A, "via": "push", "push": {"sha": "bbbbbbb2", "at": at}}
                [got] = steps(state, ["subscribe", {"sub": push, "take": False}, 101])
                self.assertEqual(got["state"]["wakes"][K]["phase"], phase)


def failed(who, key, gen, at):
    return ["report", {"owner": who, "key": key, "gen": gen, "result": "failed", "why": "deliver failed", "address": "",
                       "started": False}, at]


def popups(step):
    return [r for r in step["runs"] if r.startswith("popup")]


@unittest.skipUnless(durable_harness.python_argv(), "neither restate-sdk nor uv is installed")
class PopupTests(unittest.TestCase):
    """The human's pop-up for a wake no session can take, or none has read while its offers go unread: once per wake
    key in each lifetime of the PR."""

    def test_a_wake_key_no_session_takes_pops_up_once_however_its_head_and_the_prs_close_went(self):
        # A's session is gone and each delivery to it fails, so each wake key goes missed.
        conflict = read(flags=("conflict",))
        kc = conflict["wake_key"]
        state = {"subscribers": [entry(A, "offline", "no ack")], "last": last(read(flags=()))}
        missed = [["observe", {"s": conflict, "cycle": "c1"}, 1000], failed(A, kc, "inv_0", 1010)]
        other_key = [["observe", {"s": read(), "cycle": "c2"}, 1100], ["observe", {"s": read(), "cycle": "c3"}, 1160],
                     failed(A, K, "inv_3", 1170)]
        reopened = [["observe", {"s": dict(conflict, state="CLOSED"), "cycle": "c2"}, 1100],
                    ["observe", {"s": conflict, "cycle": "c3"}, 1200], failed(A, kc, "inv_3", 1210)]
        for why, then in (("another key at that head", other_key), ("its key after a close and reopen", reopened)):
            with self.subTest(why):
                got = steps(state, *missed, *then)
                self.assertEqual([bool(popups(s)) for s in got], [False, True, False, False, True])

    def test_a_wake_no_session_read_pops_up_once_when_an_unread_offer_reaches_the_backoff_cap_and_goes_on(self):
        # A declined; B is left alone, and its host replies unknown before typing, so each offer to it goes unread.
        # The seventh unread offer backs B off for the hour BACKOFF_MAX caps it at (COS_POLL_HOT_S 60).
        retry = ["timeout", {"key": K, "to": B, "gen": "g1"}, 4600]
        reread = ["observe", {"s": read(), "cycle": "c1"}, 4600]
        for why, failover, again, read_by in (("in a failover", True, retry, {}), ("at a read", False, reread, {}),
                                              ("a wake A read", True, retry, {A: 50})):
            with self.subTest(why):
                offer = {"tried": [A], "failover": True} if failover else {"tried": []}
                state = dict(due(packet="P", phase="offered", to=B, gen="g1", at=iso(990), **offer,
                                 sent={A: 50, B: 100}, read=read_by, backoff={B: {"n": 6, "until": 0}}),
                             subscribers=[entry(A, "declined"), entry(B)])
                got = steps(state, reported(B, "g1", "unread", 1000), again, reported(B, "inv_1", "unread", 4610))
                self.assertEqual([(bool(popups(s)), [to for to, _ in offers(s)]) for s in got],
                                 [(not read_by, []), (False, [B]), (False, [])])


@unittest.skipUnless(durable_harness.python_argv(), "neither restate-sdk nor uv is installed")
class ReopenTests(unittest.TestCase):
    """A PR closed and reopened: its wake records go at the close, and the reopened PR's records start anew."""

    CLOSE, REOPEN = [["observe", {"s": dict(read(), state="CLOSED"), "cycle": "c1"}, 200]], \
        [["observe", {"s": read(pending=True), "cycle": "c2"}, 300], ["observe", {"s": read(), "cycle": "c3"}, 360]]

    def test_a_delivered_report_from_before_a_close_lets_no_one_ack_the_wake_the_reopened_pr_offers(self):
        # A's Owner took the offer up at 100; its delivered report comes after the close, and again after the reopen
        # offered the key to A anew, before that offer's own report.
        state = dict(due(packet="P", phase="offered", to=A, gen="g1", at=iso(100), tried=[], sent={A: 100}),
                     subscribers=[entry(A), entry(B)], owner=A)
        late = {"owner": A, "key": K, "gen": "g1", "result": "delivered", "why": "", "address": "", "started": False,
                "at": 100}
        got = steps(state, *self.CLOSE, ["report", late, 210], *self.REOPEN, ["report", late, 370],
                    ["ack", {"conv": A, "reason": "done", "ask": False}, 380])
        self.assertEqual(["wakes" in s["state"] for s in got[:2]], [False, False])
        self.assertEqual([to for to, _ in offers(got[3])], [A])
        self.assertEqual((got[4]["state"]["wakes"][K]["read"], got[5]["returned"]["acked"]), ({}, False))

    def test_a_delivered_report_from_before_a_close_in_the_second_of_the_reopened_offer_lets_no_one_ack_it(self):
        # A's Owner took the offer up at 100.1 (100 from a build that sent whole seconds); the PR closes, reopens and
        # offers the key to A anew, all by 100.85; the old report comes after, before that offer's own.
        state = dict(due(packet="P", phase="offered", to=A, gen="g1", at=iso(100), tried=[], sent={A: 100.05}),
                     subscribers=[entry(A), entry(B)], owner=A)
        steps_ = [["observe", {"s": dict(read(), state="CLOSED"), "cycle": "c1"}, 100.3],
                  ["observe", {"s": read(pending=True), "cycle": "c2"}, 100.5],
                  ["observe", {"s": read(failed=("lint",)), "cycle": "c3"}, 100.85]]
        for at in (100.1, 100):
            with self.subTest(at=at):
                late = {"owner": A, "key": K, "gen": "g1", "result": "delivered", "why": "", "address": "",
                        "started": False, "at": at}
                got = steps(state, *steps_, ["report", late, 101], ["ack", {"conv": A, "reason": "done", "ask": False},
                                                                     102])
                self.assertEqual([to for to, _ in offers(got[2])], [A])
                self.assertEqual((got[3]["state"]["wakes"][K]["read"], got[4]["returned"]["acked"]), ({}, False))

    def test_a_wake_reopened_inside_its_ack_delay_and_not_typed_again_goes_on_at_its_ack_timer(self):
        # A read the wake at 100. Its host typed that packet inside the ack delay, so for the reopened PR's offer it
        # replies delivered and types nothing; A's ack timer hands the wake on, or with no one left pops up the human.
        for why, more, then in (("to the next session", [entry(B)], ([B], [])),
                                ("missed", [], ([], [f"popup:{K}"]))):
            with self.subTest(why):
                state = dict(due(packet="P", phase="held", to=A, gen="g1", at=iso(100), tried=[], sent={A: 100},
                                 read={A: 100}), subscribers=[entry(A), *more], owner=A)
                got = steps(state, *self.CLOSE, *self.REOPEN, reported(A, "inv_2", at=370),
                            ["timeout", {"key": K, "to": A, "gen": "inv_2"}, 970])
                self.assertEqual(timers(got[3]), [600.0])
                self.assertEqual(([to for to, _ in offers(got[4])], popups(got[4])), then)


@unittest.skipUnless(durable_harness.python_argv(), "neither restate-sdk nor uv is installed")
class OwnerOfferTests(unittest.TestCase):
    PR = {"subscribers": [entry(A), entry(B)], "last": last(),
          "wakes": {K: record(packet="P", phase="offered", to=A, gen="g1", at=iso(0), tried=[], sent={A: 0})}}
    ARG = {"pr": URL, "key": K, "gen": "g1", "packet": "P", "next": "none", "s": None, "person": "me",
           "pane": "block:c1", "cwd": "/w"}

    def test_an_offer_goes_only_while_its_key_is_current_offered_to_its_session_and_not_declined(self):
        declined = copy.deepcopy(self.PR)
        declined["subscribers"][0]["status"] = "declined"
        flagless, other = copy.deepcopy(self.PR), copy.deepcopy(self.PR)
        flagless["last"]["flags"] = []
        other["wakes"][K]["to"] = B
        for why, pr, sent in (("live", self.PR, True), ("a read with no flags", flagless, False),
                              ("its session declined", declined, False), ("offered to another", other, False)):
            with self.subTest(why):
                self.assertEqual(run("owner_offer", {"me": A, "pr": pr, "arg": self.ARG}) is not None, sent)

    def test_an_offer_sends_the_packet_read_and_place_the_pr_holds_as_it_goes(self):
        # Queued with the lint packet for pane c1; since, a read of its key found unit failing and rebuilt the packet,
        # and the session resumed on another machine, in another pane.
        pr = copy.deepcopy(self.PR)
        pr["last"], pr["wakes"][K]["packet"] = last(read(failed=("unit",))), "WAKE unit"
        pr["subscribers"][0].update(person="mini", pane="block:n1", cwd="/n")
        arg = dict(self.ARG, packet="WAKE lint", s=last(read(failed=("lint",))))
        ci = {"pr": URL, "owner": A, "sha": "0000000", "failed": ["unit"], "round": 1}
        got = run("owner_offer", {"me": A, "pr": pr, "arg": arg, "state": {"prs": {URL: {"ci": ci}}}})
        self.assertEqual((got["person"], got["pane"], got["cwd"]), ("mini", "block:n1", "/n"))
        self.assertEqual(got["packet"].split("\n")[:2], ["WAKE unit", prstate.round_line(2)])

    def test_a_shared_read_finds_a_read_of_the_live_offers_key_only_with_the_packet_built_from_it(self):
        lint, unit = read(failed=("lint",), note="lint"), read(failed=("unit",), note="unit")
        pr = dict(due(packet=f"WAKE {K} lint", source=prstate.packet_source(lint), phase="offered", to=A, gen="g1",
                      at=iso(0), tried=[], sent={A: 0}), last=last(lint), subscribers=[entry(A)])
        found = run("seen", {"state": pr, "step": ["observe", {"s": unit, "cycle": "c1"}, 100]})
        self.assertEqual({s["wakes"][K]["packet"] for s in found if s["last"]["note"] == "unit"}, {f"WAKE {K} unit"})

    def test_an_offers_read_of_the_pr_does_not_grow_with_the_rest_of_the_pr(self):
        # Restate caps a message at 32 MiB, and a reply past it strands the offer: the read carries what the offer
        # sends, not the PR's other wakes, decisions or acks.
        pr = copy.deepcopy(self.PR)
        pr["wakes"][L] = record(packet="x" * 1_000_000, phase="answered",
                                answered={"by": B, "how": "ack", "at": 1, "sha": "ccccccc3"})
        pr["decisions"] = [{"sha": "aaaaaaa1", "verdict": "note", "reason": "y" * 100_000, "at": iso(0), "told": None}]
        got = run("owner_offer", {"me": A, "pr": pr, "arg": self.ARG})
        self.assertEqual((got["packet"].split("\n")[0], got["pane"]), ("P", "block:c1"))
        self.assertLess(got["read"], 10_000)


if __name__ == "__main__":
    if sys.argv[1:2] in (["drive"], ["shared_reads"], ["seen"], ["owner_offer"]):
        sys.path.insert(0, str(ROOT))
        print(json.dumps(globals()[sys.argv[1]](json.load(sys.stdin))))
    else:
        unittest.main()
