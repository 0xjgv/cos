"""Covers install.sh on a wheel built by scripts/package.sh: it installs `cos` and `ledger` at one
version, and it uninstalls a standalone `ledger` uv tool, whose receipt would otherwise still claim
the `ledger` link (a later `uv tool uninstall ledger` would delete cos's link). Every uv call and
install run goes to temp dirs; none touches the live tools."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cos import __version__  # noqa: E402

OLD_LEDGER = """[build-system]
requires = ["setuptools>=61"]
build-backend = "setuptools.build_meta"

[project]
name = "ledger"
version = "0.6.0"

[project.scripts]
ledger = "old_ledger:main"
"""


@unittest.skipUnless(shutil.which("uv"), "the installer needs uv")
class InstallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, tmp)
        cls.dist = tmp / "dist"
        r = subprocess.run(["sh", str(ROOT / "scripts/package.sh"), str(cls.dist)], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"scripts/package.sh failed: {r.stderr}")

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.bin = self.tmp / "bin"
        skip = ("COS_CHIEF_TOKEN", "LEDGER_AS", "LEDGER_DIR", "COS_VERSION")
        self.env = {k: v for k, v in os.environ.items() if k not in skip}
        self.env.update(COS_DOWNLOAD_BASE=str(self.dist), COS_HOME=str(self.tmp / "home"), COS_BIN_DIR=str(self.bin),
                        UV_TOOL_DIR=str(self.tmp / "tools"), UV_TOOL_BIN_DIR=str(self.bin))
        # Guard: uv must act on the temp dirs, never on the live tools in ~/.local.
        for flag, want in (([], "tools"), (["--bin"], "bin")):
            got = self.uv("dir", *flag).stdout.strip()
            self.assertEqual(Path(got).resolve(), (self.tmp / want).resolve())

    def uv(self, *argv):
        return subprocess.run(["uv", "tool", *argv], env=self.env, capture_output=True, text=True)

    def install(self):
        r = subprocess.run(["sh", str(self.dist / "install.sh")], env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def version(self, name):
        return subprocess.run([str(self.bin / name), "version"], capture_output=True, text=True).stdout.strip()

    def tools(self):
        # `uv tool list` prints a tool as `<name> v<version>` and its commands as `- <name>` lines.
        return [line.split()[0] for line in self.uv("list").stdout.splitlines() if line and not line.startswith("-")]

    def test_installs_cos_and_ledger(self):
        self.install()
        self.assertEqual((self.version("cos"), self.version("ledger")), (__version__, __version__))

    def test_removes_the_standalone_ledger_tool(self):
        old = self.tmp / "old-ledger"
        old.mkdir()
        (old / "pyproject.toml").write_text(OLD_LEDGER)
        (old / "old_ledger.py").write_text('def main():\n    print("0.6.0")\n')
        r = self.uv("install", "--quiet", str(old))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.tools(), self.version("ledger")), (["ledger"], "0.6.0"))
        for _ in range(2):  # the second run finds nothing to remove
            self.install()
            self.assertEqual((self.tools(), self.version("ledger")), (["cos"], __version__))
        # The hazard is gone: no tool named ledger is left to uninstall, so cos keeps its link.
        self.assertNotEqual(self.uv("uninstall", "ledger").returncode, 0)
        self.assertEqual(self.version("ledger"), __version__)


if __name__ == "__main__":
    unittest.main()
