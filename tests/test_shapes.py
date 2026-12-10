import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
import wakes  # noqa: E402

FIELDS = {"conv", *wakes.DEFAULTS}
ENTRY = {"conv": "claude-code:c1", "address": "far/s1", "worktree": "/w/1", "via": "watch", "pane": "block:1",
         "cwd": "/w/1/sub", "status": "offline", "since": "2026-11-29T00:00:00Z", "push": {"sha": "a1", "at": 1},
         "offline": {"why": "no ack", "at": "2026-11-29T00:01:00Z"}}


class SubscriberTests(unittest.TestCase):
    def test_a_full_entry_reads_back_as_written(self):
        self.assertEqual(set(ENTRY), FIELDS)
        self.assertEqual(wakes.subscribers({"subscribers": [ENTRY]}), [ENTRY])

    def test_an_entry_lacking_a_field_reads_it_back_at_its_default(self):
        for field in FIELDS - {"conv"}:
            [got] = wakes.subscribers({"subscribers": [{k: v for k, v in ENTRY.items() if k != field}]})
            self.assertEqual(got, dict(ENTRY, **{field: wakes.DEFAULTS[field]}), field)

    def test_the_writer_writes_exactly_the_fields_the_reader_defaults(self):
        subs = [{"conv": "claude-code:c1"}, {k: ENTRY[k] for k in ("conv", "address", "worktree", "via", "pane", "cwd",
                                                                    "push")}]
        for sub in subs:
            entry = wakes.subscriber(sub, "2026-11-29T00:00:00Z")
            self.assertEqual(set(entry), FIELDS, sub)
            self.assertEqual(wakes.subscribers({"subscribers": [entry]}), [entry])
        self.assertEqual(wakes.subscriber(subs[1], "2026-11-29T00:00:00Z"),
                         dict(ENTRY, status="active", offline=None))


if __name__ == "__main__":
    unittest.main()
