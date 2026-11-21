"""Covers install.sh on a wheel built by scripts/package.sh: it installs `cos` and `ledger` at one
version, and it uninstalls a standalone `ledger` uv tool, whose receipt would otherwise still claim
the `ledger` link (a later `uv tool uninstall ledger` would delete cos's link). Every uv call and
install run goes to temp dirs; none touches the live tools. A release URL is served by stub `curl`
and `gh` from the built dist/: curl fails as on the private repo, gh downloads as the repo owner's
account when the active one cannot read it, a release already installed is not downloaded again,
and `cos update` runs the installer bundled in the wheel."""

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
        skip = ("COS_CHIEF_TOKEN", "LEDGER_AS", "LEDGER_DIR", "COS_VERSION", "GH_TOKEN", "GITHUB_TOKEN")
        self.env = {k: v for k, v in os.environ.items() if k not in skip}
        self.env.update(COS_DOWNLOAD_BASE=str(self.dist), COS_HOME=str(self.tmp / "home"), COS_BIN_DIR=str(self.bin),
                        UV_TOOL_DIR=str(self.tmp / "tools"), UV_TOOL_BIN_DIR=str(self.bin))
        # Guard: uv must act on the temp dirs, never on the live tools in ~/.local.
        for flag, want in (([], "tools"), (["--bin"], "bin")):
            got = self.uv("dir", *flag).stdout.strip()
            self.assertEqual(Path(got).resolve(), (self.tmp / want).resolve())

    def uv(self, *argv):
        return subprocess.run(["uv", "tool", *argv], env=self.env, capture_output=True, text=True)

    def install(self, *command):
        r = subprocess.run(list(command) or ["sh", str(self.dist / "install.sh")], env=self.env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def private_repo(self, login="owner-tok", reads="owner-tok"):
        """Serve dist/ as the private GitHub release: anonymous curl fails. gh has the active account
        and prints `login` as the owner 0xjgv's token (none when empty: not logged in); only the token
        `reads` downloads (the active account, no GH_TOKEN, when empty). Each gh call is logged with
        its GH_TOKEN in brackets."""
        stubs, self.log = self.tmp / "stubs", self.tmp / "calls.log"
        stubs.mkdir()
        for name, body in (("curl", f'echo "curl $*" >> {self.log}; exit 22'),
                           ("gh", f'if [ "$1 $2 $3 $4" = "auth token --user 0xjgv" ]; then\n'
                                  f'  [ -n "{login}" ] && echo "{login}"; exit\n'
                                  'fi\n'
                                  f'echo "gh $* [${{GH_TOKEN:-}}]" >> {self.log}\n'
                                  f'[ "${{GH_TOKEN:-}}" = "{reads}" ] || {{ echo "HTTP 404: Not Found" >&2; exit 1; }}\n'
                                  'while [ $# -gt 0 ]; do case $1 in -p) f=$2; shift;; -O) o=$2; shift;; esac; shift; done\n'
                                  f'cp "{self.dist}/$f" "$o"')):
            (stubs / name).write_text("#!/bin/sh\n" + body + "\n")
            (stubs / name).chmod(0o755)
        self.env.update(COS_DOWNLOAD_BASE="https://github.com/0xjgv/cos/releases", PATH=f"{stubs}:{self.env['PATH']}")

    def version(self, name):
        return subprocess.run([str(self.bin / name), "version"], capture_output=True, text=True).stdout.strip()

    def tools(self):
        # `uv tool list` prints a tool as `<name> v<version>` and its commands as `- <name>` lines.
        return [line.split()[0] for line in self.uv("list").stdout.splitlines() if line and not line.startswith("-")]

    def test_installs_cos_and_ledger(self):
        self.install()
        self.assertEqual((self.version("cos"), self.version("ledger")), (__version__, __version__))
        # cos start puts the packaged shims first on a lead's PATH; git and gh must ship executable,
        # beside the next-path.sh they source and the cos-gh gh runs.
        pkg = list((self.tmp / "tools").glob("cos/lib/python*/site-packages/cos"))
        self.assertEqual(len(pkg), 1, pkg)
        for name in ("shims/git", "shims/gh", "bin/cos-gh"):
            self.assertTrue(os.access(pkg[0] / name, os.X_OK), name)
        self.assertTrue((pkg[0] / "shims/next-path.sh").is_file())

    def test_private_release_through_gh_then_update_is_a_no_op(self):
        self.private_repo()
        wheel = f"cos-{__version__}-py3-none-any.whl"
        self.assertIn(f"Installed {self.bin}/cos and {self.bin}/ledger: {__version__}", self.install())
        self.assertEqual((self.version("cos"), self.version("ledger")), (__version__, __version__))
        calls = self.log.read_text().splitlines()
        self.assertEqual([c.split()[0] for c in calls], ["curl", "gh", "curl", "gh"])
        self.assertTrue(calls[1].startswith("gh release download -R 0xjgv/cos -p checksums.txt -O "), calls)
        # The wheel comes from the release the latest checksums.txt named.
        self.assertTrue(calls[3].startswith(f"gh release download v{__version__} -R 0xjgv/cos -p {wheel} -O "), calls)
        # Installed already: the bundled installer reads checksums.txt and stops before the wheel.
        for args in ([], [f"v{__version__}"]):
            self.log.write_text("")
            out = self.install(str(self.bin / "cos"), "update", *args)
            self.assertEqual(out.strip(), f"{self.bin}/cos is already up to date: {__version__}")
            calls = self.log.read_text().splitlines()
            self.assertEqual(len(calls), 2, calls)
            self.assertTrue(all("checksums.txt" in c for c in calls), calls)
            pin = f"v{__version__} " if args else ""
            self.assertTrue(calls[1].startswith(f"gh release download {pin}-R 0xjgv/cos -p checksums.txt -O "), calls)
        # Not installed: `cos update`, latest and pinned, downloads and installs the wheel as the owner.
        for args in ([], [f"v{__version__}"]):
            (self.bin / "ledger").unlink()
            self.log.write_text("")
            self.assertIn(f"Installed {self.bin}/cos and {self.bin}/ledger: {__version__}",
                          self.install(str(self.bin / "cos"), "update", *args))
            calls = self.log.read_text().splitlines()
            self.assertEqual(calls[-1].split()[:4], ["gh", "release", "download", f"v{__version__}"], calls)
            self.assertIn(wheel, calls[-1])
            self.assertEqual(self.version("ledger"), __version__)

    def private_install(self):
        """Install from the private release; the gh calls as (file, GH_TOKEN) pairs."""
        self.assertIn(f"Installed {self.bin}/cos and {self.bin}/ledger: {__version__}", self.install())
        calls = [c.split() for c in self.log.read_text().splitlines() if c.startswith("gh ")]
        return [(c[c.index("-p") + 1], c[-1]) for c in calls]

    def test_private_release_as_the_active_account_without_the_owner(self):
        self.private_repo(login="", reads="")
        self.assertEqual(self.private_install(), [("checksums.txt", "[]"), (f"cos-{__version__}-py3-none-any.whl", "[]")])

    def test_private_release_as_the_active_account_when_the_owner_token_fails(self):
        self.private_repo(login="stale", reads="")
        wheel = f"cos-{__version__}-py3-none-any.whl"
        self.assertEqual(self.private_install(),
                         [("checksums.txt", "[stale]"), ("checksums.txt", "[]"), (wheel, "[stale]"), (wheel, "[]")])

    def test_private_release_keeps_a_set_gh_token(self):
        self.private_repo(login="owner-tok", reads="pat")
        self.env["GH_TOKEN"] = "pat"
        self.assertEqual(self.private_install(), [("checksums.txt", "[pat]"), (f"cos-{__version__}-py3-none-any.whl", "[pat]")])

    def test_gh_serves_only_the_default_release_url(self):
        self.private_repo()
        self.env["COS_DOWNLOAD_BASE"] = "https://github.com/someone/fork/releases"
        r = subprocess.run(["sh", str(self.dist / "install.sh")], env=self.env, capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("download failed: https://github.com/someone/fork/releases/latest/download/checksums.txt", r.stderr)
        self.assertEqual([c.split()[0] for c in self.log.read_text().splitlines()], ["curl"])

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
