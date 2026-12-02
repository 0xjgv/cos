import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cos/bin"))
import human  # noqa: E402

MARKERS = ("LEDGER_AS", "CLAUDECODE", "CODEX_THREAD_ID", "ANTIGRAVITY_CONVERSATION_ID", "COS_ROLE")
# A human's shell in a Rex pane (its server's name holds spaces), under the Claude desktop app, which is no agent CLI.
TERMINAL = """SELF 500 ttys003 /usr/bin/python3
500 400 ttys003 -zsh
400 300 ?? /Applications/Rex Server.app/Contents/MacOS/rex
300 1 ?? /Applications/Claude.app/Contents/MacOS/Claude
1 0 ?? /sbin/launchd
"""


class NotHuman(unittest.TestCase):
    """human.not_human() on the process table a stub ps prints, SELF standing for this process's pid."""

    def check(self, table, code=0, ps=True, **env):
        bin_ = Path(tempfile.mkdtemp())
        (bin_ / "table").write_text(table)
        if ps:
            (bin_ / "ps").write_text(f'#!/bin/sh\nsed "s/SELF/$PPID/g" {bin_ / "table"}\nexit {code}\n')
            (bin_ / "ps").chmod(0o755)
        path = f"{bin_}:{os.environ['PATH']}" if ps else str(bin_)  # no stub: no ps at all
        clean = {k: v for k, v in os.environ.items() if k not in MARKERS}
        with mock.patch.dict(os.environ, dict(clean, PATH=path, **env), clear=True):
            return human.not_human()

    def test_a_humans_terminal_passes(self):
        self.assertIsNone(self.check(TERMINAL))
        # An empty marker is no marker.
        self.assertIsNone(self.check(TERMINAL, CLAUDECODE=""))

    def test_an_agent_marker_refuses(self):
        for key in MARKERS:
            self.assertRegex(self.check(TERMINAL, **{key: "x"}), rf"^{key} is set \(.+\)$")

    def test_an_agent_cli_among_the_parents_refuses_whatever_the_environment_says(self):
        for name in ("claude", "codex", "agy"):
            table = (f"SELF 500 ttys003 python3\n500 400 ttys003 /bin/zsh\n400 300 ttys040 /Users/me/.local/bin/{name}\n"
                     "300 1 ?? rex\n")
            self.assertEqual(self.check(table), f"{name} (pid 400) runs it")

    def test_no_controlling_terminal_refuses(self):
        for tty in ("??", "?"):  # macOS, Linux
            self.assertEqual(self.check(f"SELF 1 {tty} python3\n"), "it has no terminal")

    def test_a_table_it_cannot_read_or_trace_refuses(self):
        for table, code, ps, want in ((TERMINAL, 1, True, "its process table cannot be read"),
                                      ("1 0 ?? launchd\n", 0, True, "its process table cannot be read"),
                                      (TERMINAL, 0, False, "its process table cannot be read ("),
                                      ("SELF 500 ttys003 python3\n", 0, True, "pid 500's parents cannot be traced"),
                                      ("SELF 500 ttys003 python3\n500 SELF ttys003 zsh\n", 0, True,
                                       "'s parents cannot be traced")):
            with self.subTest(table=table, code=code, ps=ps):
                self.assertIn(want, self.check(table, code, ps))


if __name__ == "__main__":
    unittest.main()
