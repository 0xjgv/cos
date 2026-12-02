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
                # The writer stores "" for one a subscribe left out: an earlier build's hook sends no person or cwd.
                [got] = ingress.subscribers({"subscribers": [dict(ENTRY, **{field: ""})]})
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


if __name__ == "__main__":
    unittest.main()
