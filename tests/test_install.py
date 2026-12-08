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
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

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
        cls.cos_version = Path(r.stdout.strip()).name.removeprefix("cos-").removesuffix("-py3-none-any.whl")
        commit = subprocess.run(["git", "-C", str(ROOT), "describe", "--always", "--dirty", "--exclude", "*"],
                                capture_output=True, text=True, check=True).stdout.strip()
        cls.cos_shows = f"{cls.cos_version} ({commit})"
        # The install links skills into ~/.claude and each ~/.claude-<account>, so HOME is a temp dir; uv keeps
        # the machine's cache and Pythons.
        cls.uv_dirs = {name: subprocess.run(["uv", *argv], capture_output=True, text=True, check=True).stdout.strip()
                       for name, argv in (("UV_CACHE_DIR", ["cache", "dir"]),
                                          ("UV_PYTHON_INSTALL_DIR", ["python", "dir"]))}

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.bin = self.tmp / "bin"
        skip = ("LEDGER_AS", "LEDGER_DIR", "COS_VERSION", "GH_TOKEN", "GITHUB_TOKEN")
        self.env = {k: v for k, v in os.environ.items() if k not in skip}
        self.env.update(COS_DOWNLOAD_BASE=str(self.dist), COS_HOME=str(self.tmp / "home"), COS_BIN_DIR=str(self.bin),
                        UV_TOOL_DIR=str(self.tmp / "tools"), UV_TOOL_BIN_DIR=str(self.bin),
                        CLAUDE_CONFIG_DIR=str(self.tmp / "claude"), HOME=str(self.tmp / "user"), **self.uv_dirs)
        # The refresh reads the machine's own launchd jobs, which run another cos, under HOME.
        (self.tmp / "user/Library").mkdir(parents=True)
        agents = Path.home() / "Library/LaunchAgents"
        if agents.is_dir():
            (self.tmp / "user/Library/LaunchAgents").symlink_to(agents)
        self.env.pop("COS_LEAD_CONFIG", None)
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
        stubs = self.tmp / "stubs"
        stubs.mkdir()
        (stubs / "launchctl").write_text(f'#!/bin/sh\necho "$*" >> {self.tmp}/launchctl.log\n')
        (stubs / "launchctl").chmod(0o755)
        self.env["PATH"] = f"{stubs}:{self.env['PATH']}"
        self.install()
        # The refresh ran and left the machine's own jobs, which run another cos, alone.
        self.assertFalse((self.tmp / "launchctl.log").exists())
        self.assertEqual((self.version("cos"), self.version("ledger")), (self.cos_shows, self.cos_version))
        pkg = list((self.tmp / "tools").glob("cos/lib/python*/site-packages/cos"))
        self.assertEqual(len(pkg), 1, pkg)
        for name in ("shims/git", "shims/gh", "bin/cos-gh"):
            self.assertTrue(os.access(pkg[0] / name, os.X_OK), name)
        # What the shims run: a gh shim without its checker lets every PR through unheld.
        for name in ("shims/next-path.sh", "bin/prhold.py"):
            self.assertTrue((pkg[0] / name).is_file(), name)

    def test_links_each_packaged_skill_only_where_none_of_the_users_own_is(self):
        link = self.tmp / "claude/skills/teammates"
        self.install()
        pkg = next((self.tmp / "tools").glob("cos/lib/python*/site-packages/cos"))
        ours = str(pkg / "skills/teammates")
        self.assertEqual(os.readlink(link), ours)
        self.assertTrue((link / "SKILL.md").is_file())
        shipped = sorted(p.parent.name for p in (pkg / "skills").glob("*/SKILL.md"))
        self.assertIn("teammates", shipped)
        for name in shipped:
            self.assertEqual(os.readlink(self.tmp / "claude/skills" / name), str(pkg / "skills" / name))

        def again(target=None, own_dir=False):
            """Put `target` (a link) or a user's directory at the link, then install again."""
            link.unlink() if link.is_symlink() else shutil.rmtree(link)
            if own_dir:
                link.mkdir()
                (link / "SKILL.md").write_text("mine")
            else:
                link.symlink_to(target)
            (self.bin / "ledger").unlink()  # not up to date, so it installs again
            self.install()

        # A link into an older cos install, or a dangling one (a moved checkout), is renewed.
        old = self.tmp / "old/lib/python3.12/site-packages/cos/skills/teammates"
        old.mkdir(parents=True)
        for target in (old, self.tmp / "gone/skills/teammates"):
            again(target)
            self.assertEqual(os.readlink(link), ours)
        # The user's own link (a checkout) or directory is left alone.
        checkout = self.tmp / "Code/cos/skills/teammates"
        checkout.mkdir(parents=True)
        again(checkout)
        self.assertEqual(os.readlink(link), str(checkout))
        again(own_dir=True)
        self.assertEqual((link / "SKILL.md").read_text(), "mine")
        # An up-to-date run puts back a missing link.
        shutil.rmtree(link)
        self.install()
        self.assertEqual(os.readlink(link), ours)
        # A lead config dir gets its own link; one that cannot be written warns and the install goes on.
        leads, blocked = self.tmp / "leads", self.tmp / "blocked"
        blocked.write_text("")
        self.env.update(COS_LEAD_CONFIG=str(leads), CLAUDE_CONFIG_DIR=str(blocked))
        (self.bin / "ledger").unlink()
        r = subprocess.run(["sh", str(self.dist / "install.sh")], env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(os.readlink(leads / "skills/teammates"), ours)
        self.assertIn(f"cos install: could not link the teammates skill at {blocked}/skills/teammates", r.stderr)
        self.assertEqual(self.version("ledger"), self.cos_version)

    def test_links_into_every_claude_config_cos_launches_from_once(self):
        home = self.tmp / "user"
        # An account is a ~/.claude-<name> holding .claude.json; a copy (.bak) or a folder with none is not.
        for name, account in (("work", True), ("Ops_2", True), ("work.bak", True), ("plain", False)):
            (home / f".claude-{name}").mkdir()
            if account:
                (home / f".claude-{name}/.claude.json").write_text("{}")
        leads = self.tmp / "leads"
        self.env["COS_LEAD_CONFIG"] = str(leads)
        self.install()
        pkg = next((self.tmp / "tools").glob("cos/lib/python*/site-packages/cos"))
        for config in (self.tmp / "claude", home / ".claude", leads, home / ".claude-work", home / ".claude-Ops_2"):
            self.assertEqual(os.readlink(config / "skills/handoff"), str(pkg / "skills/handoff"), config)
        for name in ("work.bak", "plain"):
            self.assertFalse(os.path.lexists(home / f".claude-{name}/skills"), name)
        # One config named twice, a trailing slash included, is linked once: one warning for an unwritable one.
        blocked = self.tmp / "blocked"
        blocked.write_text("")
        self.env.update(CLAUDE_CONFIG_DIR=f"{blocked}/", COS_LEAD_CONFIG=str(blocked))
        (self.bin / "ledger").unlink()
        r = subprocess.run(["sh", str(self.dist / "install.sh")], env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stderr.count(f"could not link the handoff skill at {blocked}/skills/handoff"), 1, r.stderr)

    def test_links_into_the_agent_skills_dir_codex_and_agy_read(self):
        # ~/.agents/skills is no Claude Code config: CLAUDE_CONFIG_DIR stays at its own temp dir.
        agents = self.tmp / "user/.agents/skills"
        self.assertFalse(os.path.lexists(agents.parent))
        self.install()
        pkg = next((self.tmp / "tools").glob("cos/lib/python*/site-packages/cos"))
        shipped = sorted(p.parent.name for p in (pkg / "skills").glob("*/SKILL.md"))
        self.assertEqual(sorted(os.listdir(agents)), shipped)
        for name in shipped:
            self.assertEqual(os.readlink(agents / name), str(pkg / "skills" / name))
        # A dangling link into an older cos install (one on another Python) is renewed; the user's own directory
        # or link is left alone, while each Claude config still gets ours.
        (agents / "teammates").unlink()
        (agents / "teammates").symlink_to(self.tmp / "tools/cos/lib/python3.9/site-packages/cos/skills/teammates")
        (agents / "handoff").unlink()
        (agents / "handoff").mkdir()
        (agents / "handoff/SKILL.md").write_text("mine")
        (self.bin / "ledger").unlink()  # not up to date, so it installs again
        self.install()
        self.assertEqual(os.readlink(agents / "teammates"), str(pkg / "skills/teammates"))
        self.assertEqual((agents / "handoff/SKILL.md").read_text(), "mine")
        self.assertEqual(os.listdir(agents / "handoff"), ["SKILL.md"])
        checkout = self.tmp / "Code/cos/skills/teammates"
        checkout.mkdir(parents=True)
        (agents / "teammates").unlink()
        (agents / "teammates").symlink_to(checkout)
        (self.bin / "ledger").unlink()
        self.install()
        self.assertEqual(os.readlink(agents / "teammates"), str(checkout))
        for config in (self.tmp / "claude", self.tmp / "user/.claude"):
            self.assertEqual(os.readlink(config / "skills/handoff"), str(pkg / "skills/handoff"), config)
            self.assertEqual(os.readlink(config / "skills/teammates"), str(pkg / "skills/teammates"), config)

    def test_an_up_to_date_run_links_a_second_skill_of_the_package(self):
        self.private_repo()  # a release URL, so the second run finds cos up to date and installs nothing
        self.install()
        pkg = next((self.tmp / "tools").glob("cos/lib/python*/site-packages/cos"))
        extra = pkg / "skills/extra"
        extra.mkdir()
        (extra / "SKILL.md").write_text("extra")
        (pkg / "skills/notes").mkdir()  # a folder with no SKILL.md is no skill
        self.assertIn("is already up to date", self.install())
        skills = self.tmp / "claude/skills"
        self.assertEqual((os.readlink(skills / "teammates"), os.readlink(skills / "extra")),
                         (str(pkg / "skills/teammates"), str(extra)))
        self.assertFalse(os.path.lexists(skills / "notes"))

    def test_private_release_through_gh_then_update_is_a_no_op(self):
        self.private_repo()
        wheel = f"cos-{self.cos_version}-py3-none-any.whl"
        self.assertIn(f"Installed {self.bin}/cos and {self.bin}/ledger: {self.cos_version}", self.install())
        self.assertEqual((self.version("cos"), self.version("ledger")), (self.cos_shows, self.cos_version))
        calls = self.log.read_text().splitlines()
        self.assertEqual([c.split()[0] for c in calls], ["curl", "gh", "curl", "gh"])
        self.assertTrue(calls[1].startswith("gh release download -R 0xjgv/cos -p checksums.txt -O "), calls)
        self.assertTrue(calls[3].startswith(f"gh release download v{self.cos_version} -R 0xjgv/cos -p {wheel} -O "), calls)
        for args in ([], [f"v{self.cos_version}"]):
            self.log.write_text("")
            out = self.install(str(self.bin / "cos"), "update", *args)
            self.assertEqual(out.strip(), f"{self.bin}/cos is already up to date: {self.cos_version}")
            calls = self.log.read_text().splitlines()
            self.assertEqual(len(calls), 2, calls)
            self.assertTrue(all("checksums.txt" in c for c in calls), calls)
            pin = f"v{self.cos_version} " if args else ""
            self.assertTrue(calls[1].startswith(f"gh release download {pin}-R 0xjgv/cos -p checksums.txt -O "), calls)
        for args in ([], [f"v{self.cos_version}"]):
            (self.bin / "ledger").unlink()
            self.log.write_text("")
            self.assertIn(f"Installed {self.bin}/cos and {self.bin}/ledger: {self.cos_version}",
                          self.install(str(self.bin / "cos"), "update", *args))
            calls = self.log.read_text().splitlines()
            self.assertEqual(calls[-1].split()[:4], ["gh", "release", "download", f"v{self.cos_version}"], calls)
            self.assertIn(wheel, calls[-1])
            self.assertEqual(self.version("ledger"), self.cos_version)

    def private_install(self):
        """Install from the private release; the gh calls as (file, GH_TOKEN) pairs."""
        self.assertIn(f"Installed {self.bin}/cos and {self.bin}/ledger: {self.cos_version}", self.install())
        calls = [c.split() for c in self.log.read_text().splitlines() if c.startswith("gh ")]
        return [(c[c.index("-p") + 1], c[-1]) for c in calls]

    def test_private_release_as_the_active_account_without_the_owner(self):
        self.private_repo(login="", reads="")
        self.assertEqual(self.private_install(), [("checksums.txt", "[]"), (f"cos-{self.cos_version}-py3-none-any.whl", "[]")])

    def test_private_release_as_the_active_account_when_the_owner_token_fails(self):
        self.private_repo(login="stale", reads="")
        wheel = f"cos-{self.cos_version}-py3-none-any.whl"
        self.assertEqual(self.private_install(),
                         [("checksums.txt", "[stale]"), ("checksums.txt", "[]"), (wheel, "[stale]"), (wheel, "[]")])

    def test_private_release_keeps_a_set_gh_token(self):
        self.private_repo(login="owner-tok", reads="pat")
        self.env["GH_TOKEN"] = "pat"
        self.assertEqual(self.private_install(), [("checksums.txt", "[pat]"), (f"cos-{self.cos_version}-py3-none-any.whl", "[pat]")])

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
            self.assertEqual((self.tools(), self.version("ledger")), (["cos"], self.cos_version))
        self.assertNotEqual(self.uv("uninstall", "ledger").returncode, 0)
        self.assertEqual(self.version("ledger"), self.cos_version)


if __name__ == "__main__":
    unittest.main()
