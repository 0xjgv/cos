from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REFLOW = Path(__file__).resolve().parents[1] / "scripts" / "reflow.py"

BEFORE = """# A heading. Not split

Wrapped prose ends here. A second
sentence has `code. With a dot` and [a link. With one](http://x.y/a.b) inside. e.g. this stays.
cos starts lowercase? Yes.

**Label.** Stays with this sentence. Then a split.

- An item. Its second
  sentence.
  - Nested. Deeper.

	A tab-indented paragraph. Stays in its item.

10. Ordered. Next.

| a. B | c |
|---|---|
| d. E | f |

```sh
echo one. Two
```

    indented. Code

	tab-indented. Code
	its second. Line

<div>
html. Stays
</div>

> Quoted. Stays

[ref]: http://x.y/ "Title. Here"
"""

AFTER = """# A heading. Not split

Wrapped prose ends here.
A second sentence has `code. With a dot` and [a link. With one](http://x.y/a.b) inside.
e.g. this stays.
cos starts lowercase?
Yes.

**Label.** Stays with this sentence.
Then a split.

- An item.
  Its second sentence.
  - Nested.
    Deeper.

	A tab-indented paragraph.
	Stays in its item.

10. Ordered.
    Next.
""" + BEFORE[BEFORE.index("\n| a. B"):]


class ReflowTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="reflow-test.")
        self.addCleanup(folder.cleanup)
        self.doc = Path(folder.name) / "doc.md"
        self.doc.write_text(BEFORE)

    def reflow(self, *args):
        return subprocess.run([sys.executable, str(REFLOW), *args, str(self.doc)], capture_output=True, text=True)

    def test_check_names_the_file_and_writes_nothing(self):
        run = self.reflow("--check")
        self.assertEqual((run.returncode, run.stdout), (1, ""))
        self.assertIn(f"reflow: {self.doc} is not one sentence per line", run.stderr)
        self.assertEqual(self.doc.read_text(), BEFORE)

    def test_one_sentence_per_line_and_a_second_run_changes_nothing(self):
        self.assertEqual(self.reflow().returncode, 0)
        self.assertEqual(self.doc.read_text(), AFTER)
        self.assertEqual((self.reflow().stdout, self.reflow("--check").returncode), ("", 0))
        self.assertEqual(self.doc.read_text(), AFTER)

    def test_a_long_sentence_breaks_at_its_outermost_clauses(self):
        words = " ".join(["word"] * 40)
        self.doc.write_text(f"First {words}; second (inner, pair) and `code, here`, third {words} {words}.\n"
                            "Short one, stays; whole.\n")
        self.assertEqual(self.reflow().returncode, 0)
        self.assertEqual(self.doc.read_text(), f"First {words};\nsecond (inner, pair) and `code, here`,\n"
                                               f"third {words} {words}.\nShort one, stays; whole.\n")
        self.assertEqual(self.reflow("--check").returncode, 0)


if __name__ == "__main__":
    unittest.main()
