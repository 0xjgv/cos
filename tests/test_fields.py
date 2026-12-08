import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
import fields  # noqa: E402


class Fields(unittest.TestCase):
    def test_values_read_as_jq_raw_output_cut_by_the_shell(self):
        for value, default, want in ((None, "", ""), (False, "", ""), (None, "id", "id"), ("", "id", ""),
                                     ("a\n\n", "", "a"), (7, "", "7"), (True, "", "true"),
                                     ({"a": "café\x7f"}, "", '{\n  "a": "café\\u007f"\n}'),
                                     ("x\udcff", "", "x�")):
            self.assertEqual(fields.text(value, default), want, (value, default))
        self.assertEqual(fields.raw(None), "null")


if __name__ == "__main__":
    unittest.main()
