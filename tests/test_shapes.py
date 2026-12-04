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
AT = "2026-11-01T00:00:00Z"
SUBS = [{"conv": C1, "push": {"sha": "bbbbbbb2", "at": 1793491300}}, {"conv": C2}]
LAST = {"state": "OPEN", "flags": ["ci-failed"], "wake_key": KEY}


def record(**fields):
    return {"packet": "", "phase": "stale", "sent": {}, "read": {}, "backoff": {}, **fields}


class WakeTests(unittest.TestCase):
    """ingress.wakes_of: a PR's `wakes`, or the records an earlier build's fields build, the same whatever the time,
    the last read or the subscribers' pushes: a delivered key answered (legacy), a pending or missed key stale with its
    packet and nothing else, so the next read offers it again."""

    def test_stored_records_read_back_as_written(self):
        stored = {KEY: record(phase="held", to=C1, gen="inv_1", at=AT, tried=[], sent={C1: 1}, read={C1: 5})}
        self.assertEqual(ingress.wakes_of({"wakes": stored, "missed": {"key": "x", "packet": "y"}}), stored)
        self.assertEqual(ingress.wakes_of({"subscribers": SUBS}), {})

    def test_a_delivered_key_reads_answered_by_its_session(self):
        self.assertEqual(ingress.wakes_of({"delivered": {KEY: C1}, "subscribers": SUBS}), {KEY: record(
            phase="answered", answered={"by": C1, "how": "legacy", "at": 0, "sha": "aaaaaaa1"})})

    def test_a_pending_key_reads_stale_with_the_wake_packet_whatever_its_offer(self):
        for phase in ("offered", "delivered", "retry", None):
            for to, last in ((C1, LAST), (C1, dict(LAST, wake_key="bbbbbbb2/ci-failed/")), ("cos-x/t", LAST)):
                with self.subTest(phase=phase, to=to, last=last):
                    pending = {"key": KEY, "to": to, "at": AT, "gen": "inv_1", "tried": [C2], "failover": True,
                               **({"phase": phase} if phase else {})}
                    self.assertEqual(ingress.wakes_of({
                        "subscribers": SUBS, "last": last, "pending": pending, "delivered": {KEY: C1},
                        "wake": {"key": KEY, "packet": "WAKE"}}), {KEY: record(packet="WAKE")})

    def test_a_missed_key_reads_stale_with_its_packet(self):
        missed = {"key": KEY, "packet": "WAKE"}
        self.assertEqual(ingress.wakes_of({"subscribers": SUBS, "last": LAST, "missed": missed,
                                           "wake": {"key": KEY, "packet": "older"}, "delivered": {KEY: C1}}),
                         {KEY: record(packet="WAKE")})

    def test_a_wake_packet_goes_only_to_its_own_key_and_backoff_goes(self):
        self.assertEqual(ingress.wakes_of({"pending": {"key": KEY, "to": C1, "at": AT, "gen": "inv_1"},
                                           "wake": {"key": "bbbbbbb2/ci-failed/", "packet": "W"},
                                           "backoff": {"key": KEY, "to": {C2: {"n": 2, "until": 1}}}}),
                         {KEY: record()})


if __name__ == "__main__":
    unittest.main()
