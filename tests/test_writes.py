import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
import actions  # noqa: E402
import heartbeat  # noqa: E402
import pace  # noqa: E402
import prstate  # noqa: E402

real_replace = os.replace


def replace_then_stop(src, dst):
    # The heartbeat's SIGTERM handler raises SystemExit at the first bytecode after the rename returns.
    real_replace(src, dst)
    raise SystemExit(143)


class StopDuringWrite(unittest.TestCase):
    def check(self, write, path):
        with mock.patch("os.replace", replace_then_stop), self.assertRaises(SystemExit):
            write()
        self.assertTrue(path.exists())
        self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])

    def test_a_stop_just_after_the_rename_still_stops(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.check(lambda: prstate.save(root / "s" / "pr-state.json", {"a": 1}), root / "s" / "pr-state.json")
            (root / "p").mkdir()
            self.check(lambda: pace.write(root / "p", {"until": 1}), root / "p" / pace.NAME)
            log = root / "w" / "actions.jsonl"
            log.parent.mkdir()
            log.write_text('{"at": "2020-01-01T00:00:00Z"}\n{"at": "2026-01-01T00:00:00Z"}\n')
            self.check(lambda: actions.prune(str(log), 1767225600), log)
            wakes = root / "k" / "wakes.jsonl"
            wakes.parent.mkdir()
            wakes.write_text('{"at": "2020-01-01T00:00:00Z"}\n{"at": "2099-01-01T00:00:00Z"}\n')
            self.check(lambda: heartbeat.Cycle.prune_wakes(types.SimpleNamespace(wakes_path=wakes)), wakes)


if __name__ == "__main__":
    unittest.main()
