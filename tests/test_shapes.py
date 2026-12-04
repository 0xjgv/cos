import json
import subprocess
import sys
import typing
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import durable_harness
from durable_harness import ROOT, ingress

FIELDS = typing.get_type_hints(ingress.Subscriber)
ENTRY = {"owner": "claude-code:c1", "conv": "claude-code:c1", "address": "far/s1", "worktree": "/w/1", "via": "watch",
         "person": "near", "pane": "block:1", "cwd": "/w/1/sub", "status": "offline", "since": "2026-11-29T00:00:00Z",
         "push": {"sha": "a1", "at": 1}, "offline": {"why": "no ack", "at": "2026-11-29T00:01:00Z"}}


def conforms(value, hint):
    if typing.get_origin(hint) is typing.Literal:
        return value in typing.get_args(hint)
    if typing.get_origin(hint) is typing.Union:
        return any(conforms(value, h) for h in typing.get_args(hint))
    if typing.is_typeddict(hint):
        hints = typing.get_type_hints(hint)
        return isinstance(value, dict) and set(value) == set(hints) and all(conforms(value[k], h) for k, h in hints.items())
    return isinstance(value, hint)


class SubscriberTests(unittest.TestCase):
    def test_a_full_entry_reads_back_as_written(self):
        self.assertTrue(conforms(ENTRY, ingress.Subscriber))
        self.assertEqual(ingress.subscribers({"subscribers": [ENTRY]}), [ENTRY])

    def test_an_entry_lacking_a_field_reads_it_back_at_its_type(self):
        derived = {"owner": "claude-code:c1", "person": "far", "cwd": "/w/1"}
        for field in set(FIELDS) - {"conv"}:
            [got] = ingress.subscribers({"subscribers": [{k: v for k, v in ENTRY.items() if k != field}]})
            self.assertTrue(conforms(got, ingress.Subscriber), (field, got))
            if field in derived:
                self.assertEqual(got[field], derived[field], field)

    @unittest.skipUnless(durable_harness.python_argv(), "neither restate-sdk nor uv is installed")
    def test_the_writer_writes_a_subscriber(self):
        code = ("import json, sys; from cos.durable.objects import subscriber\n"
                "print(json.dumps([subscriber(s, '2026-11-29T00:00:00Z') for s in json.loads(sys.argv[1])]))")
        subs = [{"conv": "claude-code:c1"}, {k: ENTRY[k] for k in ("conv", "address", "worktree", "via", "person",
                                                                    "pane", "cwd", "push")}]
        got = subprocess.run([*durable_harness.python_argv(), "-c", code, json.dumps(subs)], cwd=ROOT,
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(got.returncode, 0, got.stderr)
        for entry in json.loads(got.stdout):
            self.assertEqual(set(entry), set(FIELDS))
            self.assertTrue(conforms(entry, ingress.Subscriber), entry)


KEY, C1, C2 = "aaaaaaa1/ci-failed/", "claude-code:c1", "claude-code:c2"
AT, T = "2026-11-01T00:00:00Z", 1793491200
NOW = T + 100  # the migration's time
SUBS = [{"conv": C1}, {"conv": C2}]
LAST = {"state": "OPEN", "flags": ["ci-failed"], "wake_key": KEY}


def record(**fields):
    return {"packet": "", "phase": "stale", "sent": {}, "read": {}, "backoff": {}, **fields}


class WakeTests(unittest.TestCase):
    """ingress.wakes_of: a PR's `wakes`, or the records an earlier build's fields build, one rule per field. A time an
    earlier build did not keep reads as the migration's for a send, so no push from before it answers, and as 0 for a
    read, whose ack delay has run out."""

    def test_stored_records_read_back_as_written(self):
        stored = {KEY: record(phase="held", to=C1, gen="inv_1", at=AT, tried=[], sent={C1: T}, read={C1: T + 5})}
        self.assertEqual(ingress.wakes_of({"wakes": stored, "missed": {"key": "x", "packet": "y"}}, NOW), stored)
        self.assertEqual(ingress.wakes_of({"subscribers": SUBS}, NOW), {})

    def test_a_delivered_key_reads_answered_by_its_session(self):
        self.assertEqual(ingress.wakes_of({"delivered": {KEY: C1}}, NOW), {KEY: record(
            phase="answered", sent={C1: NOW}, read={C1: 0},
            answered={"by": C1, "how": "legacy", "at": 0, "sha": "aaaaaaa1"})})

    def test_pending_reads_as_its_keys_live_offer_with_the_same_gen(self):
        for phase, want in (("offered", "offered"), ("delivered", "held"), ("retry", "retry"), (None, "held")):
            with self.subTest(phase=phase):
                pending = {"key": KEY, "to": C1, "at": AT, "gen": "inv_1", **({"phase": phase} if phase else {})}
                got = ingress.wakes_of({"subscribers": SUBS, "last": LAST, "pending": dict(pending, failover=True,
                                                                                         started=True),
                                        "delivered": {KEY: C2}, "wake": {"key": KEY, "packet": "WAKE"}}, NOW)
                self.assertEqual(got, {KEY: record(
                    packet="WAKE", phase=want, to=C1, gen="inv_1", at=AT, tried=[], failover=True, started=True,
                    sent={C2: NOW, C1: T}, read={C2: 0, **({C1: T} if want == "held" else {})})})

    def test_a_pendings_tried_sessions_were_sent_the_wake_at_its_at(self):
        pending = {"key": KEY, "to": C1, "at": AT, "gen": "inv_1", "phase": "offered", "tried": [C2]}
        got = ingress.wakes_of({"subscribers": SUBS, "last": LAST, "pending": pending}, NOW)[KEY]
        self.assertEqual((got["phase"], got["tried"], got["sent"]), ("offered", [C2], {C2: T, C1: T}))

    def test_a_pending_of_a_key_the_last_read_moved_past_reads_stale(self):
        pending = {"key": KEY, "to": C1, "at": AT, "gen": "inv_1", "tried": [C2]}
        for last in (dict(LAST, wake_key="bbbbbbb2/ci-failed/"), None):
            with self.subTest(last=last):
                self.assertEqual(ingress.wakes_of({"subscribers": SUBS, "last": last, "pending": pending,
                                                   "wake": {"key": KEY, "packet": "W"}}, NOW),
                                 {KEY: record(packet="W", sent={C2: T, C1: T})})

    def test_a_stored_push_of_another_head_since_the_pendings_send_answers_it(self):
        pending = {"key": KEY, "to": C1, "at": AT, "gen": "inv_1", "phase": "offered", "tried": []}
        for push, answered in (({"sha": "bbbbbbb2", "at": T + 2}, True), ({"sha": "bbbbbbb2", "at": T}, True),
                               ({"sha": "bbbbbbb2", "at": T - 1}, False), ({"sha": "aaaaaaa1", "at": T + 2}, False)):
            with self.subTest(push=push):
                got = ingress.wakes_of({"subscribers": [{"conv": C1, "push": push}, {"conv": C2}], "last": LAST,
                                        "pending": pending}, NOW)[KEY]
                self.assertEqual(got, record(phase="answered", sent={C1: T},
                                             answered={"by": C1, "how": "push", **push}) if answered else
                                 record(phase="offered", to=C1, gen="inv_1", at=AT, tried=[], sent={C1: T}))

    def test_pending_to_no_subscriber_reads_stale_so_the_next_read_offers_it_again(self):
        pending = {"key": KEY, "to": "cos-x/t", "at": AT, "gen": "inv_1", "phase": "offered", "tried": []}
        self.assertEqual(ingress.wakes_of({"subscribers": SUBS, "last": LAST, "pending": pending,
                                           "wake": {"key": KEY, "packet": "W"}}, NOW),
                         {KEY: record(packet="W")})

    def test_missed_reads_missed_with_the_session_it_was_delivered_to_as_its_reader(self):
        missed = {"key": KEY, "packet": "WAKE"}
        self.assertEqual(ingress.wakes_of({"missed": missed, "wake": missed, "delivered": {KEY: C1}}, NOW),
                         {KEY: record(packet="WAKE", phase="missed", sent={C1: NOW}, read={C1: 0})})
        self.assertEqual(ingress.wakes_of({"subscribers": [{"conv": C1, "push": {"sha": "bbbbbbb2", "at": T}}],
                                           "missed": missed, "wake": missed, "delivered": {KEY: C1}}, NOW)[KEY]["phase"],
                         "missed", "a push from before the migration answers nothing")

    def test_backoff_goes_to_its_key_each_session_in_it_sent_the_wake(self):
        to = {C2: {"n": 2, "until": T}}
        self.assertEqual(ingress.wakes_of({"backoff": {"key": KEY, "to": to}, "wake": {"key": KEY, "packet": "W"}}, NOW),
                         {KEY: record(packet="W", backoff=to, sent={C2: NOW})})


if __name__ == "__main__":
    unittest.main()
